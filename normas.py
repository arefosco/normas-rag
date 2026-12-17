#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pymupdf", "pyyaml", "mcp>=1.2,<2"]
# ///
"""Índice de normas, leis e manuais para o time de agentes (MVP: chunking por item + FTS5).

uso:
  ./normas.py ingest                         indexa/atualiza (incremental) e regrava catalogo.yaml
  ./normas.py buscar "pergunta" [-d disciplina] [-a abrangencia] [--revogadas]
  ./normas.py item "NBR 6122" 9.2.2.1 [--ano 2010]
  ./normas.py eval                           hit@5 das perguntas em perguntas.yaml
  ./normas.py serve                          servidor MCP (stdio): buscar_norma, ler_item
  ./normas.py teste                          autoteste do chunking/inferência

O acervo (NORMAS_RAIZ) é só leitura. Correções de metadados (norma, ano, disciplina,
abrangência, vigente, substituída por, data de coleta) se fazem em catalogo.yaml e valem
no próximo ingest.
"""

import argparse
import hashlib
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import unicodedata
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parent
# Pasta (só leitura) com os PDFs do acervo. Obrigatória para `ingest` e para acervo.py.
RAIZ = Path(os.environ["NORMAS_RAIZ"]) if os.environ.get("NORMAS_RAIZ") else None
DB = Path(os.environ.get("NORMAS_DB", BASE / "normas.db"))
CATALOGO = Path(os.environ.get("NORMAS_CATALOGO", BASE / "catalogo.yaml"))
PERGUNTAS = Path(os.environ.get("NORMAS_PERGUNTAS", BASE / "perguntas.yaml"))
OCR_DIR = Path(os.environ.get("NORMAS_OCR", BASE / "ocr"))  # cache das cópias com OCR
MAX_CHUNK = 4000  # caracteres; itens maiores viram várias partes com o mesmo item


def nfc(s):
    return unicodedata.normalize("NFC", s)


def sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))


def cod(s):
    return re.sub(r"[\s_:.-]+", "", sem_acento(str(s)).upper())


# ---------------------------------------------------------------- metadados
CODIGO = re.compile(
    r"(?<![A-Za-z])(ABNT\s*NBR\s*ISO|NBR\s*ISO|ABNT\s*NBR|DIN\s*EN[_\s]*ISO|NBR|ISO|NPT|NPA)"
    r"[\s_-]*(\d{1,5}(?:-\d{1,2}(?!\d))?)",
    re.I,
)
PASTAS = [  # trecho do caminho (maiúsculas, sem acento) -> padrões
    ("LEGISLACAO TOLEDO", dict(tipo="lei", disciplina="legislacao", abrangencia="municipal-Toledo-PR")),
    ("PREVENCAO DE INCENDIOS", dict(tipo="norma", disciplina="incendio", abrangencia="estadual-PR")),
    ("MATERIAIS DE ESTUDO", dict(tipo="material_estudo", disciplina="referencia", abrangencia="referencia")),
    ("BIM-ABDI", dict(tipo="guia", disciplina="bim", abrangencia="nacional")),
    ("BUILDINGSMART", dict(tipo="guia", disciplina="bim", abrangencia="internacional")),
]
DISC_CODIGO = {
    "6118": "estrutural",
    "6122": "estrutural",
    "8681": "estrutural",
    "6120": "estrutural",
    "15575": "geral",
    "5674": "geral",
    "9050": "geral",
    "8545": "arquitetonico",
    "14653": "avaliacao",
    "12721": "orcamento",
    "5410": "mep",
    "5626": "mep",
    "8160": "mep",
    "10844": "mep",
    "7198": "mep",
    "5419": "mep",
    "16401": "hvac",
    "15220": "hvac",
    "9077": "incendio",
    "12655": "estrutural",
    "8800": "estrutural",
    "6123": "estrutural",
    "8036": "estrutural",
    "6484": "estrutural",
}
BIM_CODIGOS = {"15965", "19650", "16739", "12006", "29481", "23386"}


def inferir(rel: str) -> dict:
    nome, chave = Path(rel).stem, sem_acento(rel).upper()
    meta = dict(
        norma=nome,
        ano=None,
        tipo="norma",
        disciplina="geral",
        abrangencia="nacional",
        vigente=True,
        substituida_por=None,
    )
    for trecho, padrao in PASTAS:
        if trecho in chave:
            meta.update(padrao)
            break
    m = CODIGO.search(nome)
    if m and meta["tipo"] != "lei":
        pref = re.sub(r"\s+", " ", m[1].upper().replace("_", " ")).replace("ABNT ", "")
        num, _, parte = m[2].partition("-")
        numero = f"{int(num):03d}" if pref in ("NPT", "NPA") else str(int(num))
        norma = f"{pref} {numero}" + (f"-{parte}" if parte else "")
        p = re.search(r"parte[_\s]*0*(\d+)", nome, re.I)
        if p and not parte:  # "15965-4 ... Parte 4": a parte já está no código
            norma += f" Parte {p[1]}"
        anos = re.findall(r"(?<!\d)(19[5-9]\d|20[0-4]\d)(?!\d)", nome[m.end() :])
        meta.update(norma=norma, ano=int(anos[0]) if anos else None, tipo="norma")
        base = str(int(num))
        if base in BIM_CODIGOS:
            meta["disciplina"] = "bim"
        elif base in DISC_CODIGO and meta["disciplina"] in ("geral", "referencia"):
            meta["disciplina"] = DISC_CODIGO[base]
        if pref.startswith(("ISO", "DIN")):
            meta["abrangencia"] = "internacional"
        elif meta["abrangencia"] == "referencia":
            meta["abrangencia"] = "nacional"
    return meta


# ---------------------------------------------------------------- chunking
ITEM = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,3}){0,5})\.?\s+([A-Za-zÀ-ÿ].*)$")
ITEM_SO = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,3}){1,5})\.?\s*$")  # número sozinho na linha
ART = re.compile(r"^\s*Art(?:igo)?\.?\s*(\d{1,4})\s*[º°o]?\s*\.?\s*[-–—]?\s*(.*)$", re.I)
INVISIVEIS = re.compile(r"[​-‏⁠﻿­ ]")  # NPT/NPA do CBMPR usam "1​ OBJETIVO"
SUMARIO = re.compile(r"(\.{4,}|…{2,}|_{4,})\s*\d+\s*$")


def sucessor(prev, cand):
    """cand é um próximo item plausível depois de prev? (filtra números soltos e tabelas)"""
    if not prev:  # NPT em partes começa no item 6, 11...
        return len(cand) == 1
    if cand == prev + [1] or cand == [1]:  # [1] reinicia se um número solto abriu a sequência
        return True
    return any(
        len(cand) == k + 1 and cand[:k] == prev[:k] and 1 <= cand[k] - prev[k] <= 2
        for k in range(min(len(prev), len(cand)))
    )


def cabecalhos(linhas):
    """[(indice_linha, item, titulo)] no modo norma (7.4.2) ou lei (Art. 12), o que render mais."""
    itens, arts, prev, ult_art = [], [], [], 0
    for i, (_, l) in enumerate(linhas):
        if SUMARIO.search(l):
            continue
        m = ITEM.match(l)
        titulo = m[2].strip() if m else None
        if not m and (m := ITEM_SO.match(l)):
            titulo = next((t.strip() for _, t in linhas[i + 1 : i + 3] if t.strip()), "")
        if m:
            cand = [int(x) for x in m[1].split(".")]
            if sucessor(prev, cand):
                itens.append((i, m[1], titulo[:150]))
                prev = cand
            continue
        if (a := ART.match(l)) and 1 <= int(a[1]) - ult_art <= 2:
            arts.append((i, f"Art. {a[1]}", a[2].strip()[:150]))
            ult_art = int(a[1])
    return arts if len(arts) > len(itens) else itens


def chunkar(paginas):
    """paginas: lista de textos -> [(item, titulo, contexto, pagina, texto)]"""
    linhas = [
        (n + 1, INVISIVEIS.sub(" ", unicodedata.normalize("NFKC", l)))  # NFKC: "ﬁ" -> "fi"
        for n, t in enumerate(paginas)
        for l in t.splitlines()
    ]
    heads = cabecalhos(linhas)
    if len(heads) < 5:  # ponytail: livro/guia sem numeração confiável -> 1 chunk por página
        return [
            (f"p.{n + 1}", "", "", n + 1, unicodedata.normalize("NFKC", t).strip())
            for n, t in enumerate(paginas)
            if t.strip()
        ]
    titulos, out = {}, []
    limites = [(0, "preambulo", "")] + heads
    for j, (ini, item, titulo) in enumerate(limites):
        fim = limites[j + 1][0] if j + 1 < len(limites) else len(linhas)
        texto = "\n".join(l for _, l in linhas[ini:fim]).strip()
        if not texto:
            continue
        titulos[item] = titulo
        partes = item.split(".")
        ctx = " > ".join(
            f"{p} {titulos[p]}" for p in (".".join(partes[:k]) for k in range(1, len(partes))) if p in titulos
        )
        pagina = linhas[ini][0] if linhas else 1
        while texto:  # divide itens longos em parágrafos, mesmo item
            corte = texto.rfind("\n\n", 0, MAX_CHUNK) if len(texto) > MAX_CHUNK else len(texto)
            corte = corte if corte > MAX_CHUNK // 2 else min(len(texto), MAX_CHUNK)
            out.append((item, titulo, ctx, pagina, texto[:corte].strip()))
            texto = texto[corte:].strip()
    return out


# ---------------------------------------------------------------- banco
ESQUEMA = """
CREATE TABLE IF NOT EXISTS docs(arquivo TEXT PRIMARY KEY, sha1 TEXT, mtime REAL, size INT,
  norma TEXT, ano INT, tipo TEXT, disciplina TEXT, abrangencia TEXT, vigente INT,
  substituida_por TEXT, coletado_em TEXT, paginas INT, status TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(texto, titulo, contexto,
  norma UNINDEXED, item UNINDEXED, pagina UNINDEXED, arquivo UNINDEXED,
  tokenize="unicode61 remove_diacritics 2");
"""


def conectar(ro=False):
    if ro:
        return sqlite3.connect(f"file:{DB}?mode=ro", uri=True, check_same_thread=False)
    c = sqlite3.connect(DB)
    c.executescript(ESQUEMA)
    return c


def sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def escaneado(paginas):
    return not paginas or sum(len(t.strip()) < 80 for t in paginas) / len(paginas) > 0.5


def ocr(pdf, h):
    """PDF escaneado -> cópia com camada de texto em ocr/<sha1>.pdf (cache). None se não der."""
    if not shutil.which("ocrmypdf"):
        return None
    saida = OCR_DIR / f"{h}.pdf"
    if not saida.exists():
        saida.parent.mkdir(parents=True, exist_ok=True)
        print(f"   OCR: {pdf.name}", file=sys.stderr, flush=True)
        # --force-ocr: --skip-text pulava páginas com só cabeçalho/marca d'água e deixava o PDF vazio
        r = subprocess.run(
            [
                "ocrmypdf",
                "-l",
                "por+eng",
                "--force-ocr",
                "--optimize",
                "0",
                "--output-type",
                "pdf",
                "-q",
                str(pdf),
                str(saida),
            ],
            capture_output=True,
            text=True,
        )
        if r.returncode not in (0, 6):  # 6 = já tinha texto
            print(f"   OCR falhou ({r.returncode}): {r.stderr.strip()[-200:]}", file=sys.stderr)
            return None
    return saida


def carregar_catalogo():
    import yaml

    if not CATALOGO.exists():
        return {}
    return {e["arquivo"]: e for e in (yaml.safe_load(CATALOGO.read_text()) or [])}


def salvar_catalogo(cat):
    import yaml

    cab = (
        "# Catálogo do acervo de normas. Edite norma/ano/tipo/disciplina/abrangencia/vigente/\n"
        "# substituida_por/coletado_em à mão; o próximo `./normas.py ingest` aplica as mudanças.\n"
        "# paginas e status são calculados (status: ok | ocr_pendente | duplicado:<arquivo> |\n"
        "# nao_suportado | erro:<msg>).\n"
    )
    CATALOGO.write_text(
        cab + yaml.safe_dump([cat[k] for k in sorted(cat)], allow_unicode=True, sort_keys=False, width=200)
    )


def marcar_substituidas(cat, novos):
    """Entre versões da mesma norma (mesmo código, anos diferentes), as antigas novas no catálogo
    viram vigente: false. Entradas já existentes não são tocadas (podem ter edição manual)."""
    grupos = {}
    for e in cat.values():
        if e["tipo"] in ("norma", "lei") and e.get("ano") and not str(e["status"]).startswith("duplicado"):
            grupos.setdefault(cod(e["norma"]), []).append(e)
    for g in grupos.values():
        mais_novo = max(g, key=lambda e: e["ano"])
        for e in g:
            if e["arquivo"] in novos and e["ano"] < mais_novo["ano"]:
                e.update(vigente=False, substituida_por=f"{mais_novo['norma']}:{mais_novo['ano']}")


def ingest():
    if RAIZ is None:
        sys.exit("defina NORMAS_RAIZ com a pasta dos PDFs do acervo")
    import pymupdf

    pymupdf.TOOLS.mupdf_display_errors(False)
    c, cat = conectar(), carregar_catalogo()
    vistos, novos, por_hash = set(), set(), {}
    arquivos = sorted(p for p in RAIZ.rglob("*") if p.is_file() and not p.name.startswith("."))
    for n, f in enumerate(arquivos, 1):
        rel, st = nfc(str(f.relative_to(RAIZ))), f.stat()
        vistos.add(rel)
        if rel not in cat:
            cat[rel] = {
                "arquivo": rel,
                **inferir(rel),
                "coletado_em": date.fromtimestamp(st.st_mtime).isoformat(),
                "paginas": None,
                "status": None,
            }
            novos.add(rel)
        e = cat[rel]
        if f.suffix.lower() != ".pdf":
            e["status"] = "nao_suportado"
            c.execute("INSERT OR IGNORE INTO docs(arquivo) VALUES (?)", (rel,))
            continue
        row = c.execute("SELECT mtime,size,sha1,status FROM docs WHERE arquivo=?", (rel,)).fetchone()
        refazer_ocr = row and row[3] == "ocr_pendente" and shutil.which("ocrmypdf")
        orfao = row and str(row[3]).startswith("duplicado:") and not (RAIZ / row[3][10:]).exists()
        if row and row[0] == st.st_mtime and row[1] == st.st_size and not refazer_ocr and not orfao:
            if row[2]:
                por_hash.setdefault(row[2], rel)
            continue  # texto inalterado; metadados do catálogo são reaplicados abaixo
        print(f"[{n}/{len(arquivos)}] {rel}", file=sys.stderr, flush=True)
        c.execute("DELETE FROM chunks WHERE arquivo=?", (rel,))
        h = None
        try:
            h = sha1(f)
            if h in por_hash:
                e.update(status=f"duplicado:{por_hash[h]}", paginas=None)
                chunks = []
            else:
                por_hash[h] = rel
                with pymupdf.open(f) as d:
                    paginas = [pg.get_text("text", sort=True) for pg in d]
                e["paginas"], status = len(paginas), "ok"
                if escaneado(paginas) and (pdf_ocr := ocr(f, h)):
                    with pymupdf.open(pdf_ocr) as d:
                        paginas = [pg.get_text("text", sort=True) for pg in d]
                    status = "ok_ocr"
                if escaneado(paginas):
                    e["status"], chunks = "ocr_pendente", []
                else:
                    e["status"], chunks = status, chunkar(paginas)
        except Exception as ex:  # arquivo só na nuvem sem rede, PDF corrompido etc.
            e["status"], chunks, h = f"erro:{type(ex).__name__}: {ex}"[:200], [], None
        ctx_norma = f"{e['norma']}{':' + str(e['ano']) if e.get('ano') else ''}"
        c.executemany(
            "INSERT INTO chunks VALUES (?,?,?,?,?,?,?)",
            [
                (t, tit, f"{ctx_norma} > {ctx}" if ctx else ctx_norma, e["norma"], it, pg, rel)
                for it, tit, ctx, pg, t in chunks
            ],
        )
        c.execute(
            "INSERT OR REPLACE INTO docs(arquivo,sha1,mtime,size) VALUES (?,?,?,?)",
            (rel, h, st.st_mtime if h else None, st.st_size),
        )
        c.commit()
    for rel in set(cat) - vistos:  # removidos do acervo
        del cat[rel]
    marcar_substituidas(cat, novos)
    ph = ",".join("?" * len(vistos))
    c.execute(f"DELETE FROM docs WHERE arquivo NOT IN ({ph})", list(vistos))
    c.execute(f"DELETE FROM chunks WHERE arquivo NOT IN ({ph})", list(vistos))
    for e in cat.values():
        c.execute(
            """UPDATE docs SET norma=?,ano=?,tipo=?,disciplina=?,abrangencia=?,vigente=?,
                     substituida_por=?,coletado_em=?,paginas=?,status=? WHERE arquivo=?""",
            (
                e["norma"],
                e.get("ano"),
                e["tipo"],
                e["disciplina"],
                e["abrangencia"],
                int(bool(e.get("vigente", True))),
                e.get("substituida_por"),
                str(e.get("coletado_em")),
                e.get("paginas"),
                e["status"],
                e["arquivo"],
            ),
        )
        c.execute("UPDATE chunks SET norma=? WHERE arquivo=? AND norma<>?", (e["norma"], e["arquivo"], e["norma"]))
    c.commit()
    salvar_catalogo(cat)
    resumo = {}
    for e in cat.values():
        k = str(e["status"]).split(":")[0]
        resumo[k] = resumo.get(k, 0) + 1
    total = c.execute("SELECT count(*) FROM chunks").fetchone()[0]
    print(f"arquivos: {resumo} | chunks: {total}", file=sys.stderr)


# ---------------------------------------------------------------- consulta
STOP = set(
    sem_acento("""a o as os de da do das dos e em no na nos nas um uma uns umas para por pelo pela
com sem que qual quais como ao aos se ser ou onde quando deve devem é são há ter tem sobre entre
segundo conforme norma item""").split()
)


def fts_query(pergunta):
    toks = [t for t in re.findall(r"\w+", sem_acento(pergunta.lower())) if t not in STOP and len(t) > 1]
    # ponytail: "stem" por prefixo (fundacoes -> fundac*); trocar por stemmer RSLP se o eval pedir
    return " OR ".join(f'"{t[:6]}"*' if len(t) > 6 and not t.isdigit() else f'"{t}"' for t in toks)


DISCIPLINAS = {
    "arquitetonico",
    "estrutural",
    "mep",
    "hvac",
    "incendio",
    "bim",
    "avaliacao",
    "orcamento",
    "legislacao",
    "geral",
    "referencia",
}
ALIAS_DISC = {
    "arquitetura": "arquitetonico",
    "arq": "arquitetonico",
    "estrutura": "estrutural",
    "fundacoes": "estrutural",
    "eletrica": "mep",
    "hidraulica": "mep",
    "hidrossanitario": "mep",
    "climatizacao": "hvac",
    "ar-condicionado": "hvac",
    "incendios": "incendio",
    "prevencao": "incendio",
    "lei": "legislacao",
    "leis": "legislacao",
    "urbanismo": "legislacao",
}


def disciplina_valida(d):
    if not d:
        return None
    d = sem_acento(d.strip().lower())
    d = ALIAS_DISC.get(d, d)
    if d not in DISCIPLINAS:
        raise ValueError(f"disciplina '{d}' desconhecida; use: {', '.join(sorted(DISCIPLINAS))}")
    return d


TIPOS = {"norma", "lei", "guia", "material_estudo"}
ALIAS_TIPO = {
    "livro": "material_estudo",
    "livros": "material_estudo",
    "literatura": "material_estudo",
    "material": "material_estudo",
    "apostila": "material_estudo",
    "estudo": "material_estudo",
    "manual": "guia",
    "manuais": "guia",
    "guias": "guia",
    "legislacao": "lei",
    "leis": "lei",
    "normas": "norma",
}
ROTULO = {
    "material_estudo": "LITERATURA — apoio técnico, não substitui norma na citação",
    "guia": "GUIA/MANUAL — referência",
    "lei": "LEI",
    "norma": "",
}


def tipo_valido(t):
    if not t:
        return None
    t = ALIAS_TIPO.get(sem_acento(t.strip().lower()), sem_acento(t.strip().lower()))
    if t not in TIPOS:
        raise ValueError(f"tipo '{t}' desconhecido; use: {', '.join(sorted(TIPOS))}")
    return t


def buscar(pergunta, disciplina=None, abrangencia=None, revogadas=False, limite=8, c=None, tipo=None):
    """disciplina só prioriza (×1.5 no ranking), nunca exclui: norma de outra disciplina
    que responde à pergunta (ex.: NBR 16401 para 'qualidade do ar' no arquitetônico) continua aparecendo.
    tipo filtra (norma | lei | guia | material_estudo); sem tipo, livros e guias pesam menos que normas."""
    disciplina, tipo = disciplina_valida(disciplina), tipo_valido(tipo)
    q = fts_query(pergunta)
    if not q:
        return []
    c = c or conectar(ro=True)
    sql = """SELECT chunks.norma, d.ano, chunks.item, chunks.titulo, chunks.contexto, chunks.pagina,
                    chunks.arquivo, snippet(chunks,0,'«','»','…',48), d.vigente, d.substituida_por, d.tipo
             FROM chunks JOIN docs d ON d.arquivo = chunks.arquivo
             WHERE chunks MATCH ? AND (? OR d.vigente = 1)
               AND (? IS NULL OR d.abrangencia LIKE ?)
               AND (? IS NULL OR d.tipo = ?)
             ORDER BY bm25(chunks, 1.0, 4.0, 2.0, 0, 0, 0, 0)
                      * CASE WHEN ? IS NOT NULL THEN 1
                             WHEN d.tipo = 'material_estudo' THEN 0.6 WHEN d.tipo = 'guia' THEN 0.8 ELSE 1 END
                      * CASE WHEN d.disciplina = ? THEN 1.5 ELSE 1 END
             LIMIT ?"""
    rows, vistos = [], set()
    for r in c.execute(
        sql,
        (
            q,
            int(revogadas),
            abrangencia,
            f"%{abrangencia}%" if abrangencia else None,
            tipo,
            tipo,
            tipo,
            disciplina,
            limite * 3,
        ),
    ):
        if (r[6], r[2]) not in vistos:  # partes do mesmo item longo -> 1 resultado
            vistos.add((r[6], r[2]))
            rows.append(r)
    return rows[:limite]


def citar(norma, ano, item, pagina):
    return f"{norma}{':' + str(ano) if ano else ''}, {'item ' if item[0].isdigit() else ''}{item} (p. {pagina})"


def formatar(rows):
    if not rows:
        return "Nenhum resultado. Declare lacuna normativa; não responda de memória."
    out = []
    for norma, ano, item, titulo, ctx, pg, arq, trecho, vig, subst, tipo in rows:
        aviso = (f" [REVOGADA → {subst}]" if not vig else "") + (f" [{ROTULO[tipo]}]" if ROTULO.get(tipo) else "")
        out.append(f"### {citar(norma, ano, item, pg)}{aviso}\n{ctx}\n{titulo}\n{trecho}\n(arquivo: {arq})")
    return "\n\n".join(out)


def ler(norma, item, ano=None, c=None):
    c = c or conectar(ro=True)
    docs = c.execute("""SELECT arquivo, norma, ano, vigente FROM docs WHERE status LIKE 'ok%'
                        ORDER BY vigente DESC, ano DESC""").fetchall()
    docs = [d for d in docs if cod(d[1]) == cod(norma) and (ano is None or d[2] == ano)]
    if not docs:
        return f"Norma '{norma}' não encontrada no acervo."
    arq, nome, a, vig = docs[0]
    item = item.strip()
    rows = c.execute(
        """SELECT item, pagina, texto FROM chunks WHERE arquivo=? AND (item=? OR item LIKE ?)
                        ORDER BY rowid""",
        (arq, item, item + ".%"),
    ).fetchall()
    if not rows:
        return f"Item {item} não encontrado em {nome}{':' + str(a) if a else ''} ({arq})."
    cab = citar(nome, a, item, rows[0][1]) + ("" if vig else " [REVOGADA]")
    return f"### {cab}\n(arquivo: {arq})\n\n" + "\n\n".join(t for _, _, t in rows)


def listar(tipo=None, disciplina=None, termo=None, c=None):
    """Inventário do acervo indexado: o que existe, para o agente saber o que pode consultar."""
    tipo, disciplina = tipo_valido(tipo), disciplina_valida(disciplina)
    c = c or conectar(ro=True)
    rows = c.execute(
        """SELECT norma, ano, tipo, disciplina, vigente, paginas, arquivo FROM docs
                        WHERE status LIKE 'ok%' AND (? IS NULL OR tipo = ?) AND (? IS NULL OR disciplina = ?)
                        ORDER BY tipo, disciplina, norma, ano""",
        (tipo, tipo, disciplina, disciplina),
    ).fetchall()
    if termo:
        t = sem_acento(termo.lower())
        rows = [r for r in rows if t in sem_acento(f"{r[0]} {r[6]}".lower())]
    if not rows:
        return "Nada no acervo com esses filtros."
    return f"{len(rows)} documentos:\n" + "\n".join(
        f"- [{r[2]}/{r[3]}] {r[0]}{':' + str(r[1]) if r[1] else ''}{'' if r[4] else ' (revogada)'}"
        f" — {r[5] or '?'} p. — {r[6]}"
        for r in rows
    )


def avaliar():
    import yaml

    perguntas = [p for p in (yaml.safe_load(PERGUNTAS.read_text()) or []) if p.get("item")]
    if not perguntas:
        sys.exit("perguntas.yaml sem perguntas com item preenchido.")
    c, acertos = conectar(ro=True), 0
    for p in perguntas:
        rows = buscar(p["pergunta"], p.get("disciplina"), limite=5, c=c)
        alvo = str(p["item"])
        ok = any(cod(r[0]) == cod(p["norma"]) and (r[2] == alvo or r[2].startswith(alvo + ".")) for r in rows)
        acertos += ok
        if not ok:
            achou = "; ".join(f"{r[0]} {r[2]}" for r in rows) or "nada"
            print(f"FALHA: {p['pergunta']!r} esperado {p['norma']} {alvo} | top5: {achou}")
    print(f"hit@5 = {acertos}/{len(perguntas)} = {acertos / len(perguntas):.0%}")


def servir():
    from mcp.server.fastmcp import FastMCP

    mcp, c = FastMCP("normas"), conectar(ro=True)

    @mcp.tool()
    def buscar_norma(
        pergunta: str,
        disciplina: str | None = None,
        abrangencia: str | None = None,
        incluir_revogadas: bool = False,
        limite: int = 8,
        tipo: str | None = None,
    ) -> str:
        """Busca no acervo de normas, leis e manuais (busca por palavras, FTS5).
        disciplina: estrutural | mep | hvac | incendio | arquitetonico | bim | avaliacao | orcamento
        (aceita também 'arquitetura', 'eletrica', 'hidraulica'...). Só prioriza, não exclui outras.
        abrangencia: ex. 'estadual-PR', 'municipal-Toledo', 'nacional'.
        tipo: norma | lei | guia | material_estudo (aceita 'livro', 'literatura', 'manual'). Sem tipo,
        normas vêm antes de guias e livros; para literatura técnica (livros, apostilas, dimensionamento,
        exemplos de cálculo, ergonomia, mobiliário) chame de novo com tipo='material_estudo'.
        Regra: toda afirmação normativa deve citar norma, ano e item exatamente como retornado aqui;
        literatura apoia o raciocínio (citar autor/título e página), mas não substitui norma.
        Se nada relevante voltar, declare lacuna em vez de responder de memória."""
        return formatar(buscar(pergunta, disciplina, abrangencia, incluir_revogadas, min(limite, 20), c, tipo))

    @mcp.tool()
    def listar_acervo(tipo: str | None = None, disciplina: str | None = None, termo: str | None = None) -> str:
        """Lista o que existe no acervo indexado (normas, leis, guias, livros), com tipo, disciplina,
        edição e arquivo. Use para descobrir livros/manuais disponíveis antes de buscar,
        ex.: listar_acervo(tipo='material_estudo') ou listar_acervo(termo='concreto')."""
        return listar(tipo, disciplina, termo, c)

    @mcp.tool()
    def ler_item(norma: str, item: str, ano: int | None = None) -> str:
        """Texto integral de um item (e subitens) de uma norma, ex. norma='NBR 6122', item='9.2.2.1';
        para leis, item='Art. 12'. Sem ano, usa a versão vigente mais recente."""
        return ler(norma, item, ano, c)

    mcp.run()


def teste():
    m = inferir("NORMAS/NBR-6122-2010-Projeto-e-Execucao-de-Fundacoes.pdf")
    assert (m["norma"], m["ano"], m["disciplina"]) == ("NBR 6122", 2010, "estrutural"), m
    m = inferir("NORMAS/PREVENÇÃO DE INCENDIOS/NORMAS-PREV-INCENDIO-PR/NPT_015_Parte_7.pdf")
    assert (m["norma"], m["disciplina"], m["abrangencia"]) == ("NPT 015 Parte 7", "incendio", "estadual-PR"), m
    assert inferir("NORMAS/ABNT NBR 15965-2_2012.pdf")["norma"] == "NBR 15965-2"
    assert inferir("NORMAS/NBR ISO 19650-1 2022 CORR 2025 x.pdf")["ano"] == 2022
    assert inferir("MATERIAIS DE ESTUDO/NBR 06122 1996 Fundacoes.pdf")["tipo"] == "norma"
    assert inferir("LEGISLAÇÃO TOLEDO/CODIGO DE OBRAS TOLEDO.pdf")["tipo"] == "lei"
    assert disciplina_valida("Arquitetura") == "arquitetonico" and disciplina_valida(None) is None
    try:
        disciplina_valida("xyz")
        raise AssertionError("aceitou disciplina inválida")
    except ValueError:
        pass
    assert tipo_valido("Livros") == "material_estudo" and tipo_valido(None) is None
    assert sucessor([7, 4, 2], [7, 4, 2, 1]) and sucessor([7, 4, 2, 1], [7, 5]) and not sucessor([7, 4], [3])
    pag = [
        "Sumário\n1 Escopo ........ 3\n2 Termos ....... 4\n",
        "1 Escopo\nEsta Norma estabelece.\n2 Termos\n2.1 Estaca\nElemento de fundação.\n"
        "Tabela 1\n10 kN 20 kN\n2.2 Sapata\nElemento raso.\n3 Requisitos\n3.1 Geral\nTexto.\n",
    ]
    ch = chunkar(pag)
    assert [x[0] for x in ch] == ["preambulo", "1", "2", "2.1", "2.2", "3", "3.1"], ch
    assert ch[3][2] == "2 Termos" and "10 kN" in ch[3][4]
    leis = chunkar(["Art. 1º Esta lei.\nArt. 2º Zona.\nArt. 3 Uso.\nArt. 4º - Lote.\nArt. 5º Recuo.\n"])
    assert [x[0] for x in leis] == ["Art. 1", "Art. 2", "Art. 3", "Art. 4", "Art. 5"], leis
    zw = chunkar(["1​ OBJETIVO\nx\n2​ APLICAÇÃO\ny\n2.1 A\nz\n2.2 B\nw\n3 C\nv\n"])
    assert [x[0] for x in zw] == ["1", "2", "2.1", "2.2", "3"], zw
    cont = chunkar(["11 Controle\nx\n11.1 A\ny\n11.2 B\nz\n11.3 C\nw\n11.3.1 D\nv\n"])
    assert [x[0] for x in cont] == ["11", "11.1", "11.2", "11.3", "11.3.1"], cont
    assert fts_query("cobrimento mínimo das fundações") == '"cobrim"* OR "minimo" OR "fundac"*'
    print("ok")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    for nome in ("ingest", "eval", "serve", "teste"):
        sp.add_parser(nome)
    b = sp.add_parser("buscar")
    b.add_argument("pergunta")
    b.add_argument("-d", "--disciplina")
    b.add_argument("-a", "--abrangencia")
    b.add_argument("--revogadas", action="store_true")
    b.add_argument("-n", "--limite", type=int, default=8)
    b.add_argument("-t", "--tipo")
    li = sp.add_parser("listar")
    li.add_argument("-t", "--tipo")
    li.add_argument("-d", "--disciplina")
    li.add_argument("termo", nargs="?")
    i = sp.add_parser("item")
    i.add_argument("norma")
    i.add_argument("item")
    i.add_argument("--ano", type=int)
    a = ap.parse_args()
    if a.cmd == "ingest":
        ingest()
    elif a.cmd == "buscar":
        print(formatar(buscar(a.pergunta, a.disciplina, a.abrangencia, a.revogadas, a.limite, tipo=a.tipo)))
    elif a.cmd == "listar":
        print(listar(a.tipo, a.disciplina, a.termo))
    elif a.cmd == "item":
        print(ler(a.norma, a.item, a.ano))
    elif a.cmd == "eval":
        avaliar()
    elif a.cmd == "serve":
        servir()
    else:
        teste()
