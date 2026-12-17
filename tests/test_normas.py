from pathlib import Path

import pytest

import normas

FIXTURES = Path(__file__).parent / "fixtures"


def test_autoteste_embutido(monkeypatch, tmp_path):
    normas.teste()
    # acervo.py exige um acervo configurado já no import; o autoteste dele não lê a pasta
    monkeypatch.setattr(normas, "RAIZ", tmp_path)
    import acervo

    acervo.teste()


def test_ingest_indexa_por_item(indice):
    c = indice.conectar(ro=True)
    status = dict(c.execute("SELECT arquivo, status FROM docs").fetchall())
    assert len(status) == 3 and all(s == "ok" for s in status.values()), status
    itens = {r[0] for r in c.execute("SELECT item FROM chunks WHERE norma = 'NBR 9901'")}
    assert {"1", "2.1", "3.1", "3.2", "3.2.1"} <= itens
    arts = {r[0] for r in c.execute("SELECT item FROM chunks WHERE norma = 'CODIGO FICTICIO DE OBRAS'")}
    assert {"Art. 1", "Art. 4", "Art. 6"} <= arts


def test_edicao_antiga_vira_revogada(indice):
    c = indice.conectar(ro=True)
    vig = dict(c.execute("SELECT ano, vigente FROM docs WHERE norma = 'NBR 9901'").fetchall())
    assert vig == {2010: 0, 2020: 1}


def test_busca_retorna_trecho_esperado(indice):
    rows = indice.buscar("largura minima da escada", limite=5)
    norma, ano, item, *_, trecho = rows[0][:8]
    assert (norma, ano, item) == ("NBR 9901", 2020, "3.1")
    assert "1200 mm" in indice.formatar(rows[:1])


def test_revogada_so_aparece_quando_pedida(indice):
    def anos(**kw):
        return {r[1] for r in indice.buscar("largura minima da escada", limite=10, **kw) if r[0] == "NBR 9901"}

    assert anos() == {2020}
    assert anos(revogadas=True) == {2010, 2020}


def test_busca_sem_resultado(indice):
    rows = indice.buscar("dimensionamento de turbina eolica offshore", limite=5)
    assert rows == []
    assert indice.formatar(rows).startswith("Nenhum resultado")
    assert indice.buscar("de da o a", limite=5) == []  # só stopwords


def test_ler_item_e_lei(indice):
    txt = indice.ler("NBR 9901", "3.2")
    assert "3.2.1" in txt and "920 mm" in txt and "2020" in txt
    assert "3,00 m" in indice.ler("CODIGO FICTICIO DE OBRAS", "Art. 4")
    assert "não encontrada" in indice.ler("NBR 0000", "1")


def test_disciplina_invalida(indice):
    with pytest.raises(ValueError):
        indice.buscar("escada", disciplina="xyz")


def test_eval_sintetico(indice, monkeypatch, capsys):
    monkeypatch.setattr(indice, "PERGUNTAS", FIXTURES / "perguntas.yaml")
    indice.avaliar()
    assert "hit@5 = 3/3" in capsys.readouterr().out
