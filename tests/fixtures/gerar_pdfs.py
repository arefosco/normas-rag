"""Converte os .txt de tests/fixtures/acervo em PDFs (uma página por bloco ---PAGINA---).

uso: python tests/fixtures/gerar_pdfs.py <pasta_destino>
"""

import sys
from pathlib import Path

ORIGEM = Path(__file__).resolve().parent / "acervo"


def gerar(destino: Path) -> list[Path]:
    import pymupdf

    saida = []
    for txt in sorted(ORIGEM.rglob("*.txt")):
        pdf = destino / txt.relative_to(ORIGEM).with_suffix(".pdf")
        pdf.parent.mkdir(parents=True, exist_ok=True)
        doc = pymupdf.open()
        for bloco in txt.read_text(encoding="utf-8").split("---PAGINA---"):
            pagina = doc.new_page()
            pagina.insert_textbox(pymupdf.Rect(50, 50, 560, 800), bloco.strip(), fontsize=10)
        doc.save(pdf)
        doc.close()
        saida.append(pdf)
    return saida


if __name__ == "__main__":
    for p in gerar(Path(sys.argv[1])):
        print(p)
