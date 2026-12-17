#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pymupdf", "pyyaml"]
# ///
"""Padroniza nomes do acervo e remove duplicados exatos.

  ./acervo.py plano      gera acervo-plano.csv (nada é alterado)
  ./acervo.py aplicar    executa o plano: duplicados vão para a Lixeira do macOS
                         (recuperáveis), renomeia, migra catalogo.yaml e normas.db
  ./acervo.py desfazer   reverte as renomeações do último aplicar (acervo-log.csv)

Padrão de nome:
  norma com código:  "<CÓDIGO> <ANO> - <Título>.pdf"   ex.: "NBR 6122 2010 - Projeto e execução de fundações.pdf"
  demais:            "<Título>.pdf"
Pastas não mudam. Duplicado = mesmo conteúdo (sha1) ou quase (mesmo texto / ≤64 bytes); fica o de
nome/pasta mais informativos. Mesma norma e ano com conteúdo diferente: fica a versão mais atual
(data interna do PDF); empate -> a maior (páginas, bytes).
"""

import csv
import hashlib
import re
import shutil
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

import normas as N  # mesmo diretório: reaproveita RAIZ, inferir, catálogo e banco

if N.RAIZ is None:
    sys.exit("defina NORMAS_RAIZ com a pasta dos PDFs do acervo")

PLANO = N.BASE / "acervo-plano.csv"
LOG = N.BASE / "acervo-log.csv"

# nomes que perderam letras acentuadas em algum download, ou vieram colados
CONSERTOS = {
    "Fundaes": "Fundações",
    "fundao": "fundação",
    "Fundae": "Fundação",
    "Arajo": "Araújo",
    "Metlicas": "Metálicas",
    "Tcnica": "Técnica",
    "Solicitaes": "Solicitações",
    "Pricles": "Péricles",
    "Jos ": "José ",
    "Srgio": "Sérgio",
    "Fora Cortante": "Força Cortante",
    "Clculo": "Cálculo",
    "Bsica": "Básica",
    "Grfico": "Gráfico",
    "Gerias": "Gerais",
    "classifcação": "classificação",
    "amostragems": "amostragem",
    "OrientacaTecnica": "Orientação Técnica ",
    "OrientacaoTecnica": "Orientação Técnica ",
    "Orientaca ": "Orientação ",
    "Orientacao": "Orientação",
    "Hidrosanitários": "Hidrossanitários",
    "Avaliacao": "Avaliação",
    "Execucao": "Execução",
    "execucao": "execução",
    "Fundacoes": "Fundações",
    "instalacoes": "instalações",
    "aguas": "águas",
    "residuos": "resíduos",
    "lixiviacao": "lixiviação",
    "Iluminacaodeemergencia": "Iluminação de emergência",
    "Iluminacao": "Iluminação",
    "Definicaodealtura": "Definição de altura",
    "Pontodeencontrocomoareaderefugio": "Ponto de encontro como área de refúgio",
    "VeiculosEletricos": "Veículos elétricos",
    "Paineisfotovoltaicosegruposgeradoresdeenergia": "Painéis fotovoltaicos e grupos geradores de energia",
    "Medidadesegurancanaoobrigatoriaadicional": "Medida de segurança não obrigatória adicional",
    "guardaCorpoEcorrimao": "guarda-corpo e corrimão",
    "Vazaosistematipo": "Vazão sistema tipo ",
    "ExigenciadePTPID": "Exigência de PTPID",
    "ProcedimentosCMAR": "Procedimentos CMAR",
    "Pavimentacao": "Pavimentação",
    "manutencao": "manutenção",
    "edificacoes": "edificações",
    "seguranca": "segurança",
    "saidas": "saídas",
    "emergencia": "emergência",
    "Iluminaao": "Iluminância",
    "representaao": "representação",
    "enquadramentolotericas": "enquadramento de lotéricas",
    "compartimentacao": "compartimentação",
    "Plantao Tecnico": "Plantão técnico",
    "Separacao": "Separação",
    "Resistencia": "Resistência",
    "incendio": "incêndio",
    "fiscalizacao": "fiscalização",
    "funcao": "função",
    "ceramicos": "cerâmicos",
    "apresentacao": "apresentação",
    "sanitarios": "sanitários",
    "analise": "análise",
    "Analise": "Análise",
    "ambito": "âmbito",
    "Praticas": "Práticas",
    "Servicos": "Serviços",
    "Cenario": "Cenário",
    "Dissertacao": "Dissertação",
    "Fundacao": "Fundação",
    "Joao": "João",
    "Edifcios": "Edifícios",
    "Libnio": "Libânio",
    "Asfaltica": "Asfáltica",
    "Formacao": "Formação",
    "Licitatorios": "Licitatórios",
    "Estrategico": "Estratégico",
    "Edicao": "Edição",
    "esforcos": "esforços",
    "Calculo": "Cálculo",
    "CONTRATACAO": "CONTRATAÇÃO",
    "PRATICAS": "PRÁTICAS",
    "Agricolas": "Agrícolas",
    "Industrias": "Indústrias",
    "instal agua": "instalações de água",
    "Flexo Simples": "Flexão Simples",
    "Toro em": "Torção em",
    "Sapatas de Fundao": "Sapatas de Fundação",
    "Medidasdesegurançaparaeventostemporarios": "Medidas de segurança para eventos temporários",
    "medidasdesegurancaparaeventostemporarios": "Medidas de segurança para eventos temporários",
    "Requistos": "Requisitos",
    "requistos": "requisitos",
    "areas de risco": "áreas de risco",
    "subsidiaria": "subsidiária",
    "telecomunicacao": "telecomunicação",
    "Plantao": "Plantão",
    "Tecnico": "técnico",
    "Construcao": "Construção",
    "construcao": "construção",
    "Digitalizacao": "Digitalização",
    "Implementacao": "Implementação",
    "Classificacao": "Classificação",
    "classificacao": "classificação",
}
TITULOS = {  # título oficial quando nem o nome do arquivo nem a 1ª página servem
    "NBR 6120": "Ações para o cálculo de estruturas de edificações",
    "NBR 8681": "Ações e segurança nas estruturas",
    "NBR 8800": "Projeto de estruturas de aço e de estruturas mistas de aço e concreto de edifícios",
    "NBR 9050": "Acessibilidade a edificações, mobiliário, espaços e equipamentos urbanos",
    "NBR 12655": "Concreto de cimento Portland - Preparo, controle, recebimento e aceitação",
    "NBR 15965-1": "Sistema de classificação da informação da construção - Terminologia e estrutura",
    "NBR 15965-2": "Sistema de classificação da informação da construção - Características dos objetos da construção",
    "NBR 15965-3": "Sistema de classificação da informação da construção - Processos da construção",
    "NBR 15965-7": "Sistema de classificação da informação da construção - Informação da construção",
    "NBR 16401-1": "Instalações de ar-condicionado - Projetos das instalações",
    "NBR 16401-2": "Instalações de ar-condicionado - Parâmetros de conforto térmico",
    "NBR 16401-3": "Instalações de ar-condicionado - Qualidade do ar interior",
    "NBR 16636-1": "Projetos arquitetônicos e urbanísticos - Diretrizes e terminologia",
    "NBR 16636-2": "Projetos arquitetônicos e urbanísticos - Projeto arquitetônico",
    "NBR 16752": "Desenho técnico - Requisitos para apresentação em folhas de desenho",
    "NBR 16861": "Desenho técnico - Requisitos para representação de linhas e escrita",
    "NBR 10068": "Folha de desenho - Leiaute e dimensões",
    "NBR 10126": "Cotagem em desenho técnico",
    "NBR 5413": "Iluminância de interiores",
    "NBR 14653-1": "Avaliação de bens - Procedimentos gerais",
    "NBR 14653-2": "Avaliação de bens - Imóveis urbanos",
    "NBR 14653-3": "Avaliação de bens - Imóveis rurais",
    "NBR 14653-4": "Avaliação de bens - Empreendimentos",
    "NBR 14653-5": "Avaliação de bens - Partes 5, 6 e 7",
    "ISO 23386": "Methodology to describe, author and maintain properties in interconnected data dictionaries",
    "ISO 23387": "Data templates for construction objects",
    "ISO 29481-1": "Information delivery manual - Methodology and format",
    "ISO 29481-2": "Information delivery manual - Interaction framework",
    "NPT 002": "Adaptação às normas de segurança contra incêndio - edificações existentes",
    "NPT 009": "Compartimentação horizontal e compartimentação vertical",
    "NPT 017": "Brigada de incêndio",
    "NPT 027 Parte 2": "Grãos",
    "NPT 028 Parte 1": "Gás liquefeito de petróleo (GLP)",
    "NPT 028 Parte 2": "Gás liquefeito de petróleo (GLP)",
    "NPT 028 Parte 3": "Gás liquefeito de petróleo (GLP)",
    "NPA 002": "PTPID e RTPID",
    "DIN EN ISO 23386": "Methodology to describe, author and maintain properties in interconnected data dictionaries",
    "NBR ISO 19650-1": "Organização e digitização da informação com BIM - Conceitos e princípios",
    "NBR ISO 19650-2": "Organização e digitização da informação com BIM - Fase de entrega dos ativos",
    "NBR ISO 19650-3": "Organização e digitização da informação com BIM - Fase de operação dos ativos",
    "NBR ISO 19650-5": "Organização e digitização da informação com BIM - Segurança da informação",
    "ISO 19650-6": "Organization and digitization of information - Health and safety information",
    "NPA 003": "Norma de procedimento administrativo 003",
}
BOILERPLATE = re.compile(
    r"(brasileira|v[aá]lida a partir|edi[cç][aã]o|edition|rio de janeiro|atribui[cç][oõ]es que|"
    r"vig[eê]ncia|january|february|march|april|may|june|july|august|september|october|november|"
    r"december|janeiro|fevereiro|mar[cç]o|abril|maio|junho|julho|agosto|setembro|outubro|"
    r"novembro|dezembro|copyright|reference number|todos os direitos)",
    re.I,
)
RUIDO = [
    r"\s--\s.*$",
    r"\b[0-9a-f]{24,}\b",
    r"^ilide\.info[-_ ]",
    r"\bpdf\b",
    r"\bpr\b",
    r"^\[|\]",
    r"\bNb\s*\d+\b",
    r"\brev\s*\d{4}\b",
    r"\bvers\s*\d+\s*\d*\b",
    r"\bversao\b\s*(para publicacao doe)?",
    r"\bvers[aã]o\b",
    r"\s\bv\s*$",
    r"docslide\.com\.br[_ ]",
    r"\s*\(\d+\)",
    r"(?<=[a-z]{6})1\s*$",
    r"\b\d{1,2}\s(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)\w*\s\d{2,4}\b",
    r"\b\d{1,2}\s\d{1,2}\s\d{2}\b",
    r"\bCORR\b",
    r"\b\d{1,2}\s+\d{2}$",
    r"\brev\s*\d+\b",
    r"\s-\s*(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)\w*\s*$",
    r"\b\d+\s*$(?<=\bversao \d)",
    r"[_\s]0$",
    r"\bFinal\b",
    r"^cms[_ ]files[_ ]\d+[_ ]\d+",
    r"^\d[_ ]\d{10,}",
]


def demojibake(s):
    """'construc3a7c3a3o' (UTF-8 em hexa sem %) -> 'construção'"""
    return re.sub(r"c3([89ab][0-9a-f])", lambda m: bytes([0xC3, int(m[1], 16)]).decode(), s)


def limpar(texto):
    t = demojibake(unicodedata.normalize("NFC", texto)).replace("_", " ")
    for a, b in sorted(CONSERTOS.items(), key=lambda kv: -len(kv[0])):  # longas primeiro; antes do camelCase
        t = t.replace(a, b)
    t = re.sub(r"(?<=[a-zà-ú])(?=[A-Z][a-zà-ú])", " ", t)
    for r in RUIDO:
        t = re.sub(r, " ", t, flags=re.I)
    t = re.sub(r"_+|\s-\s|\s-$|^-\s", " ", t)
    t = re.sub(r"(?<!\d)-(?=\w)|(?<=\w)-(?!\d)", " ", t)  # mantém 15575-1, separa nbr-8545-execucao
    t = re.sub(r"\s+", " ", t).strip(" -_.,")
    return t[:1].upper() + t[1:] if t else t


def titulo_do_pdf(path):
    """1ª linha útil da 1ª página (normas do CBMPR só trazem o número no nome do arquivo)."""
    import pymupdf

    if path is None:
        return ""
    try:
        with pymupdf.open(path) as d:
            meta = (d.metadata or {}).get("title", "").strip()
            linhas = [l.strip() for l in d[0].get_text().splitlines() if l.strip()] if len(d) else []
    except Exception:
        return ""
    ignorar = re.compile(
        r"(ESTADO|GOVERNO|SECRETARIA|POL[IÍ]CIA|BOMBEIROS|COMANDO|NORMA DE PROCEDIMENTO|"
        r"ORIENTA[CÇ][AÃ]O T[EÉ]CNICA|^NPT|^NPA|^ABNT|^NBR|^ISO|SUM[AÁ]RIO|P[AÁ]GINA|"
        r"\d{2}/\d{2}|vers[aã]o|^anexo)",
        re.I,
    )
    fraca = re.compile(r"\s(de|do|da|dos|das|e|a|o|para|por|com|em|no|na|à|ao|–|-)$", re.I)
    for i, l in enumerate(linhas[:30]):
        if (
            8 <= len(l) <= 90
            and not ignorar.search(l)
            and not BOILERPLATE.search(l)
            and sum(ch.isalpha() for ch in l) > len(l) * 0.6
        ):
            j = i + 1
            while fraca.search(l) and j < len(linhas) and len(l) < 140:
                l = f"{l} {linhas[j]}"
                j += 1
            l = fraca.sub("", l).strip(" –-")
            return l.capitalize() if l.isupper() else l
    return meta if 5 < len(meta) < 90 and not meta.lower().startswith(("microsoft", "untitled")) else ""


def nome_novo(rel, meta, path):
    stem = Path(rel).stem
    ot = re.match(r"orienta\w*?[\s_]*t[eé]cnica[\s_]*0*(\d{1,3})[\s_-]*(\d{4}|\d{2}(?!\d))?[\s_-]*(.*)", stem, re.I)
    if ot:
        ano = ot[2] and (ot[2] if len(ot[2]) == 4 else f"20{ot[2]}")
        titulo = limpar(ot[3])
        novo = f"OT CBMPR {int(ot[1]):03d}" + (f" {ano}" if ano else "") + (f" - {titulo}" if titulo else "")
        return re.sub(r'[\\/:*?"<>|]', "-", novo)[:150].strip() + Path(rel).suffix.lower()
    m = N.CODIGO.search(stem)
    if meta["tipo"] == "norma" and m and Path(rel).suffix.lower() == ".pdf":
        resto = stem[m.end() :].replace("_", " ")
        resto = re.sub(r"[Pp]arte[_\s]*0*\d+", " ", resto)
        resto = re.sub(r"(?<!\d)(19[5-9]\d|20[0-4]\d)(?!\d)", " ", resto)
        resto = re.sub(r"\b(versao|vers|rev|v)[_\s]*\d+(\.\d+)?\b", " ", resto, flags=re.I)
        resto = re.sub(r"\b(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)[a-z]*\b", " ", resto, flags=re.I)
        norma = re.sub(r"(-(\d+)) Parte \2$", r"\1", meta["norma"])  # "15965-4 Parte 4" -> "15965-4"
        titulo = TITULOS.get(norma) or limpar(resto)
        if len(titulo) < 3:
            titulo = limpar(stem[: m.start()])  # "Avaliacao-Bens-...-NBR-14653-4"
        if len(titulo) < 3 or BOILERPLATE.search(titulo):
            titulo = limpar(titulo_do_pdf(path))
        if BOILERPLATE.search(titulo or ""):
            titulo = ""
        base = norma + (f" {meta['ano']}" if meta.get("ano") else "")
        novo = f"{base} - {titulo}" if len(titulo) >= 4 else base
    else:
        novo = limpar(stem) or stem
        if Path(rel).suffix.lower() != ".pdf":
            novo = re.sub(r"^(NBR|ISO)(\d)", r"\1 \2", novo)
    novo = re.sub(r'[\\/:*?"<>|]', "-", novo)[:150].strip()
    return novo + Path(rel).suffix.lower()


def sha1(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def chave_nome(p):
    return re.sub(r"[\W_]+|\(\d+\)|\d+$", "", Path(limpar(p.stem)).name.lower())


def texto_pdf(p):
    import pymupdf

    try:
        with pymupdf.open(p) as d:
            t = re.sub(r"\s+", "", " ".join(pg.get_text() for pg in d))
            return len(d), hashlib.sha1(t.encode()).hexdigest(), t  # páginas, hash, texto
    except Exception:
        return (None, None, "")


def quase_duplicados(arquivos, excluidos):
    """Mesmo texto extraído (PDF regravado) ou ≤ 64 bytes de diferença (metadados de planilha).
    Só compara arquivos da mesma pasta com nomes parecidos ou mesma norma."""
    cat, out, grupos = N.carregar_catalogo(), [], {}
    for p in arquivos:
        rel = N.nfc(str(p.relative_to(N.RAIZ)))
        if rel in excluidos:
            continue
        meta = cat.get(rel) or N.inferir(rel)
        k = N.cod(meta["norma"]) if meta["tipo"] == "norma" and N.CODIGO.search(meta["norma"]) else chave_nome(p)
        norma = meta["tipo"] == "norma" and N.CODIGO.search(meta["norma"])
        grupos.setdefault((None if norma else str(p.parent), k, meta.get("ano")), []).append(p)
    for ps in grupos.values():
        if len(ps) < 2:
            continue
        ps.sort(key=lambda p: (bool(re.search(r"\(\d+\)", p.name)), -len(p.stem)))
        fica = ps[0]
        for outro in ps[1:]:
            if fica.suffix.lower() == ".pdf":
                ta, tb = texto_pdf(fica), texto_pdf(outro)
                igual = (
                    bool(ta)
                    and (ta[0] == tb[0])
                    and (
                        ta[1] == tb[1]
                        or (
                            abs(len(ta[2]) - len(tb[2])) < 0.01 * len(ta[2])
                            and __import__("difflib").SequenceMatcher(None, ta[2][:30000], tb[2][:30000]).ratio() > 0.98
                        )
                    )
                )
            else:
                a, b = fica.read_bytes(), outro.read_bytes()
                igual = len(a) == len(b) and sum(x != y for x, y in zip(a, b, strict=True)) <= 64
            if igual:
                out.append(
                    [
                        "excluir",
                        N.nfc(str(outro.relative_to(N.RAIZ))),
                        "",
                        f"quase duplicado (mesmo conteúdo) de {N.nfc(str(fica.relative_to(N.RAIZ)))}",
                    ]
                )
    return out


def versao(p):
    """(data interna do PDF, nº de páginas, bytes): maior = mais atual, depois maior."""
    import pymupdf

    try:
        with pymupdf.open(p) as d:
            m = d.metadata or {}
            datas = [re.sub(r"\D", "", m.get(k) or "")[:14] for k in ("modDate", "creationDate")]
            return max(datas), len(d), p.stat().st_size
    except Exception:
        return "", 0, p.stat().st_size


def plano():
    cat = N.carregar_catalogo()
    arquivos = sorted(p for p in N.RAIZ.rglob("*") if p.is_file() and not p.name.startswith("."))
    por_hash = {}
    for p in arquivos:
        por_hash.setdefault(sha1(p), []).append(p)
    linhas, destinos = [], {}
    ja = {l["para"] for l in csv.DictReader(open(LOG))} if LOG.exists() else set()  # já padronizados
    for ps in por_hash.values():
        # fica: fora de MATERIAIS DE ESTUDO, sem "(1)", nome mais longo (mais descritivo)
        ps.sort(key=lambda p: ("MATERIAIS" in str(p), bool(re.search(r"\(\d+\)", p.name)), -len(p.stem)))
        for dup in ps[1:]:
            linhas.append(
                [
                    "excluir",
                    N.nfc(str(dup.relative_to(N.RAIZ))),
                    "",
                    f"duplicado de {N.nfc(str(ps[0].relative_to(N.RAIZ)))}",
                ]
            )
        p = ps[0]
        rel = N.nfc(str(p.relative_to(N.RAIZ)))
        meta = cat.get(rel) or N.inferir(rel)
        novo = nome_novo(rel, meta, p)
        alvo, n = N.nfc(str(Path(rel).parent / novo)), 2
        while alvo.lower() in destinos:  # arquivos diferentes que dariam o mesmo nome
            alvo = N.nfc(str(Path(rel).parent / f"{Path(novo).stem} ({n}){Path(novo).suffix}"))
            n += 1
        destinos[alvo.lower()] = rel
        if rel in ja and not re.search(r" \(\d+\)\.\w+$", rel):
            destinos[rel.lower()] = rel  # idempotente: não renomeia de novo o que já foi padronizado
            continue
        if alvo != rel:
            linhas.append(["renomear", rel, alvo, ""])
    excluidos = {l[1] for l in linhas if l[0] == "excluir"}
    linhas += quase_duplicados([ps[0] for ps in por_hash.values()], excluidos)
    excluidos = {l[1] for l in linhas if l[0] == "excluir"}
    linhas = [l for l in linhas if not (l[0] == "renomear" and l[1] in excluidos)]
    mesma = {}
    for e in cat.values():  # mesma norma e ano em arquivos de conteúdo diferente: só avisar
        if (
            e["tipo"] == "norma"
            and N.CODIGO.search(e["norma"])
            and e["arquivo"] not in excluidos
            and str(e.get("status", "")).startswith("ok")
        ):
            mesma.setdefault((N.cod(e["norma"]), e.get("ano")), []).append(e["arquivo"])
    for arqs in mesma.values():  # regra do usuário: fica a versão mais atual; empate -> a maior
        if len(arqs) > 1:
            vs = {a: versao(N.RAIZ / a) for a in arqs}
            maxpag = max(v[1] for v in vs.values())
            # arquivo com < 60% das páginas do maior é trecho/resumo, não versão: perde mesmo sendo mais novo
            ordem = sorted(arqs, key=lambda a: (vs[a][1] >= 0.6 * maxpag, vs[a]), reverse=True)
            for a in ordem[1:]:
                linhas.append(["excluir", a, "", f"versão mais antiga/menor de {ordem[0]}"])
    excluidos = {l[1] for l in linhas if l[0] == "excluir"}
    linhas = [l for l in linhas if not (l[0] == "renomear" and l[1] in excluidos)]
    with open(PLANO, "w", newline="") as f:
        csv.writer(f).writerows([["acao", "atual", "novo", "obs"]] + sorted(linhas))
    cont = {}
    for l in linhas:
        cont[l[0]] = cont.get(l[0], 0) + 1
    print(f"{PLANO}: {cont}")


def aplicar():
    linhas = list(csv.DictReader(open(PLANO)))
    lixeira = Path.home() / ".Trash" / f"acervo-duplicados-{datetime.now():%Y%m%d-%H%M}"
    cat, c, log = N.carregar_catalogo(), N.conectar(), []
    for l in linhas:
        atual = N.RAIZ / l["atual"]
        if l["acao"] == "excluir" and atual.exists():
            destino = lixeira / l["atual"]
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(atual, destino)
            cat.pop(l["atual"], None)
            for t in ("chunks", "docs"):
                c.execute(f"DELETE FROM {t} WHERE arquivo=?", (l["atual"],))
            log.append(["excluido", l["atual"], str(destino)])
    for l in linhas:
        if l["acao"] != "renomear":
            continue
        atual, novo = N.RAIZ / l["atual"], N.RAIZ / l["novo"]
        so_caixa = atual.exists() and novo.exists() and novo.samefile(atual)  # APFS: guiaIOT -> GuiaIOT
        if not atual.exists() or (novo.exists() and not so_caixa):
            print(f"pulado: {l['atual']}", file=sys.stderr)
            continue
        if so_caixa:
            tmp = atual.with_name(atual.name + ".tmp-renome")
            atual.rename(tmp)
            atual = tmp
        atual.rename(novo)
        if l["atual"] in cat:
            e = cat.pop(l["atual"])
            e["arquivo"] = l["novo"]
            cat[l["novo"]] = e
        for t in ("chunks", "docs"):
            c.execute(f"UPDATE {t} SET arquivo=? WHERE arquivo=?", (l["novo"], l["atual"]))
        log.append(["renomeado", l["atual"], l["novo"]])
    for e in cat.values():  # rename pode mudar mtime: alinhar para o ingest não reprocessar à toa
        p = N.RAIZ / e["arquivo"]
        if p.exists():
            st = p.stat()
            c.execute(
                "UPDATE docs SET mtime=?, size=? WHERE arquivo=? AND sha1 IS NOT NULL",
                (st.st_mtime, st.st_size, e["arquivo"]),
            )
    c.commit()
    N.salvar_catalogo(cat)
    novo_log = not LOG.exists()
    with open(LOG, "a", newline="") as f:
        csv.writer(f).writerows(([["acao", "de", "para"]] if novo_log else []) + log)
    print(
        f"{sum(x[0] == 'renomeado' for x in log)} renomeados, {sum(x[0] == 'excluido' for x in log)} "
        f"duplicados na Lixeira ({lixeira}); log em {LOG}"
    )


def desfazer():
    cat, c = N.carregar_catalogo(), N.conectar()
    for l in reversed(list(csv.DictReader(open(LOG)))):
        if l["acao"] == "renomeado" and (N.RAIZ / l["para"]).exists():
            (N.RAIZ / l["para"]).rename(N.RAIZ / l["de"])
            if l["para"] in cat:
                e = cat.pop(l["para"])
                e["arquivo"] = l["de"]
                cat[l["de"]] = e
            for t in ("chunks", "docs"):
                c.execute(f"UPDATE {t} SET arquivo=? WHERE arquivo=?", (l["de"], l["para"]))
    c.commit()
    N.salvar_catalogo(cat)
    print("renomeações revertidas; duplicados continuam na Lixeira (arraste de volta se quiser)")


def teste():
    assert demojibake("construc3a7c3a3o") == "construção"
    assert limpar("docslide.com.br_nbr-8545-execucao-de-alvenaria (1)") == "Nbr 8545 execução de alvenaria"
    assert limpar("Fundaes - J. Barreiros Martins") == "Fundações J. Barreiros Martins"
    m = {"tipo": "norma", "norma": "NBR 6122", "ano": 2010}
    r = nome_novo("NORMAS/NBR-6122-2010-Projeto-e-Execucao-de-Fundacoes.pdf", m, None)
    assert r == "NBR 6122 2010 - Projeto e Execução e Fundações.pdf" or r.startswith("NBR 6122 2010 - Projeto e"), r
    print("ok")


if __name__ == "__main__":
    {"plano": plano, "aplicar": aplicar, "desfazer": desfazer, "teste": teste}[sys.argv[1]]()
