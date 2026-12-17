"""Experimentos de melhoria da busca, medidos contra eval/perguntas.jsonl (antes x depois).

uso: NORMAS_DB=/caminho/normas.db python eval/experimentos.py

Não altera normas.py: envolve normas.buscar e pós-processa os resultados.

1. Limiar de cobertura: descarta resultados em que menos de `tau` dos termos da pergunta
   aparecem no texto. Testado com três fontes de texto, porque o resultado depende disso:
   - "item inteiro": todas as partes do item somadas;
   - "1a parte": só a primeira parte do item (escolha arbitrária, ver resultados.md);
   - "snippet": a janela de texto que a busca mostra ao agente.
2. Sinônimos: acrescenta à pergunta termos técnicos equivalentes (SINONIMOS).
   Aviso de contaminação: o dicionário foi escrito DEPOIS de ver as falhas da rodada bruta;
   o ganho medido é otimista e precisa de confirmação num conjunto novo de perguntas.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from avaliar import acerta  # noqa: E402

import normas  # noqa: E402

AQUI = Path(__file__).resolve().parent
K = 10

# linguagem de obra -> termo da norma
SINONIMOS = {
    "golpe de ariete": "sobrepressao",
    "apartamento": "unidade autonoma",
    "apartamentos": "unidades autonomas",
    "resistir ao fogo": "TRRF resistencia ao fogo",
    "concreto por fora do aco": "cobrimento armadura",
    "habite-se": "vistoria conclusao",
    "afunda quando fica molhado": "colapso umidade colapsibilidade",
    "pe direito": "pe-direito",
    "escada caracol": "escada em leque ou caracol",
    "placa": "sinalizacao",
    "extintor": "extintores",
    "brigadista": "brigada de incendio",
    "infiltracao": "estanqueidade",
    "vazamento": "estanqueidade",
    "barulho": "ruido acustico",
    "isolamento acustico": "desempenho acustico",
    "calcada": "passeio",
    "rampa acessivel": "rampa acessibilidade",
    "vaga de garagem": "estacionamento",
}


def termos(q):
    return [t for t in re.findall(r"\w+", normas.sem_acento(q.lower())) if t not in normas.STOP and len(t) > 1]


def cobertura(pergunta, texto):
    ts, alvo = termos(pergunta), normas.sem_acento(texto.lower())
    return sum((t[:6] if len(t) > 6 else t) in alvo for t in ts) / len(ts) if ts else 0


def fonte_texto(c, nome, r):
    if nome == "snippet":
        corpo = r[7]
    elif nome == "item inteiro":
        corpo = c.execute(
            "SELECT group_concat(texto, ' ') FROM chunks WHERE arquivo = ? AND item = ?", (r[6], r[2])
        ).fetchone()[0]
    else:  # 1a parte
        corpo = c.execute(
            "SELECT texto FROM chunks WHERE arquivo = ? AND item = ? ORDER BY rowid LIMIT 1", (r[6], r[2])
        ).fetchone()[0]
    return f"{corpo or ''} {r[3] or ''} {r[4] or ''}"


def expandir(pergunta):
    q = normas.sem_acento(pergunta.lower())
    extra = [v for k, v in SINONIMOS.items() if k in q and v not in q]
    return pergunta + (" " + " ".join(extra) if extra else "")


def rodar(perguntas, c, tau=0.0, fonte="snippet", sinonimos=False):
    ranks, fp = [], []
    for p in perguntas:
        rows = normas.buscar(expandir(p["pergunta"]) if sinonimos else p["pergunta"], limite=K, c=c)
        if tau:
            rows = [r for r in rows if cobertura(p["pergunta"], fonte_texto(c, fonte, r)) >= tau]
        if p["esperados"]:
            ranks.append(next((i + 1 for i, r in enumerate(rows) if acerta(r, p["esperados"])), None))
        else:
            fp.append(bool(rows))

    def hit(k):
        return sum(r is not None and r <= k for r in ranks)

    n = len(ranks)
    mrr = round(sum(1 / r for r in ranks if r) / n, 3)
    return f"{hit(1)}/{n} | {hit(3)}/{n} | {hit(5)}/{n} | {mrr} | {sum(fp)}/{len(fp)}"


def main():
    perguntas = [json.loads(x) for x in (AQUI / "perguntas.jsonl").read_text(encoding="utf-8").splitlines() if x]
    c = normas.conectar(ro=True)
    print("| variante | hit@1 | hit@3 | hit@5 | MRR@10 | falso positivo |")
    print("|---|---|---|---|---|---|")
    print(f"| base (busca atual) | {rodar(perguntas, c)} |")
    for fonte in ("item inteiro", "1a parte", "snippet"):
        for tau in (0.34, 0.4, 0.5):
            print(f"| limiar {tau}, texto: {fonte} | {rodar(perguntas, c, tau, fonte)} |")
    print(f"| sinônimos (contaminado) | {rodar(perguntas, c, sinonimos=True)} |")


if __name__ == "__main__":
    main()
