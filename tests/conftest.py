import pytest
from gerar_pdfs import gerar

import normas


@pytest.fixture(scope="session")
def indice(tmp_path_factory):
    """Acervo sintético -> PDFs -> ingest em diretório temporário. Devolve o módulo apontado para ele."""
    base = tmp_path_factory.mktemp("acervo")
    raiz = base / "pdfs"
    gerar(raiz)
    originais = {k: getattr(normas, k) for k in ("RAIZ", "DB", "CATALOGO")}
    normas.RAIZ, normas.DB, normas.CATALOGO = raiz, base / "normas.db", base / "catalogo.yaml"
    normas.ingest()
    yield normas
    for k, v in originais.items():
        setattr(normas, k, v)
