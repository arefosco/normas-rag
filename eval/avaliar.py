"""Avaliação ampliada do normas-rag sobre eval/perguntas.jsonl.

uso: NORMAS_DB=/caminho/normas.db python eval/avaliar.py [--saida eval/resultado_bruto.json]

Métricas (busca sem filtro de disciplina, top 10):
- hit@1, hit@3, hit@5: fração das perguntas respondíveis com um item esperado entre os k primeiros;
- MRR@10: média de 1/posição do primeiro item esperado (0 se não aparece no top 10);
- falso positivo: fração das perguntas sem resposta em que a busca devolve algum resultado
  (a regra do MCP é "sem resultado -> declarar lacuna"; qualquer resultado induz o agente a citar).

Acerto = mesma norma (código normalizado) e item igual ao esperado ou subitem dele (como em `normas.py eval`).
A busca e o índice não são alterados por este script.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import normas  # noqa: E402

AQUI = Path(__file__).resolve().parent
K = 10


def acerta(row, esperados):
    return any(
        normas.cod(row[0]) == normas.cod(e["norma"]) and (row[2] == e["item"] or row[2].startswith(e["item"] + "."))
        for e in esperados
    )


def validar(perguntas, c):
    """Cada item esperado precisa existir no índice (versão vigente)."""
    faltando = []
    for p in perguntas:
        for e in p["esperados"]:
            rows = c.execute(
                """SELECT 1 FROM chunks ch JOIN docs d ON d.arquivo = ch.arquivo
                   WHERE d.vigente = 1 AND (ch.item = ? OR ch.item LIKE ?) AND ch.norma = ?""",
                (e["item"], e["item"] + ".%", e["norma"]),
            ).fetchone()
            if not rows:
                faltando.append(f"{p['id']}: {e['norma']} {e['item']}")
    return faltando


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--perguntas", default=AQUI / "perguntas.jsonl", type=Path)
    ap.add_argument("--saida", type=Path)
    a = ap.parse_args()
    perguntas = [json.loads(linha) for linha in a.perguntas.read_text(encoding="utf-8").splitlines() if linha.strip()]
    c = normas.conectar(ro=True)
    if faltando := validar(perguntas, c):
        sys.exit("itens esperados ausentes do índice:\n" + "\n".join(faltando))

    detalhes, ranks, fp = [], [], []
    for p in perguntas:
        rows = normas.buscar(p["pergunta"], limite=K, c=c)
        top = [f"{r[0]} {r[2]}" for r in rows]
        if p["esperados"]:
            rank = next((i + 1 for i, r in enumerate(rows) if acerta(r, p["esperados"])), None)
            ranks.append(rank)
        else:
            rank = None
            fp.append(bool(rows))
        detalhes.append({**p, "rank": rank, "n_resultados": len(rows), "top5": top[:5]})

    n = len(ranks)

    def hit(k):
        return sum(r is not None and r <= k for r in ranks)

    metricas = {
        "perguntas": len(perguntas),
        "respondiveis": n,
        "sem_resposta": len(fp),
        "hit@1": hit(1),
        "hit@3": hit(3),
        "hit@5": hit(5),
        "hit@10": hit(10),
        "mrr@10": round(sum(1 / r for r in ranks if r) / n, 3),
        "falso_positivo": sum(fp),
    }
    por_tipo = {}
    for d in detalhes:
        if d["esperados"]:
            t = por_tipo.setdefault(d["tipo"], {"n": 0, "hit@5": 0})
            t["n"] += 1
            t["hit@5"] += d["rank"] is not None and d["rank"] <= 5
    metricas["hit@5_por_tipo"] = por_tipo

    print(json.dumps(metricas, ensure_ascii=False, indent=2))
    for d in detalhes:
        if d["esperados"] and (d["rank"] is None or d["rank"] > 5):
            esp = "; ".join(f"{e['norma']} {e['item']}" for e in d["esperados"])
            print(f"FALHA {d['id']} rank={d['rank']} esperado={esp} | top5: {'; '.join(d['top5']) or 'nada'}")
    if a.saida:
        a.saida.write_text(
            json.dumps({"metricas": metricas, "detalhes": detalhes}, ensure_ascii=False, indent=1), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
