import json
from pathlib import Path

import pytest

from tcc_a11y.municipios import linhas_municipios
from tcc_a11y.util import escrever_csv, ler_csv


FIXTURE = Path(__file__).parent / "fixtures" / "ibge_municipios_amostra.json"


def test_linhas_amostra():
    dados = json.loads(FIXTURE.read_text(encoding="utf-8"))
    linhas = linhas_municipios(dados, esperado=3)
    assert linhas[0] == {
        "codigo_ibge": "4300034", "nome": "Aceguá",
        "nome_normalizado": "acegua",
    }
    assert [linha["codigo_ibge"] for linha in linhas] == [
        "4300034", "4300059", "4300109",
    ]


def test_linhas_contagem_errada():
    dados = json.loads(FIXTURE.read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match=r"3.*497|497.*3"):
        linhas_municipios(dados)


def test_csv_utf8_roundtrip():
    dados = json.loads(FIXTURE.read_text(encoding="utf-8"))
    linhas = linhas_municipios(dados, esperado=3)
    caminho = Path(__file__).parent / ".municipios-roundtrip.csv"
    colunas = ["codigo_ibge", "nome", "nome_normalizado"]
    try:
        escrever_csv(caminho, linhas, colunas)
        assert ler_csv(caminho) == linhas
        assert "Aceguá" in caminho.read_text(encoding="utf-8")
    finally:
        caminho.unlink(missing_ok=True)


@pytest.mark.rede
def test_ibge_real_497(tmp_path):
    from tcc_a11y.municipios import baixar_municipios

    dados = baixar_municipios(tmp_path)
    assert len(linhas_municipios(dados)) == 497
