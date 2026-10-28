import json
from collections import Counter
from pathlib import Path

import pytest
import requests

from tcc_a11y.populacao import (
    baixar_populacao_2022, carregar_populacao, quintis, url_populacao,
)


FIXTURE = Path(__file__).parent / "fixtures" / "sidra_4709_amostra.json"


def test_populacao_amostra(cfg, tmp_path):
    (tmp_path / "ibge_populacao_2022_2026-10-28.json").write_bytes(FIXTURE.read_bytes())
    assert carregar_populacao(cfg, tmp_path, esperado=3) == {
        "4300034": 4394, "4300059": 4371, "4314902": 1332845,
    }


def test_url_populacao_do_config(cfg):
    assert url_populacao(cfg) == (
        "https://servicodados.ibge.gov.br/api/v3/agregados/4709/periodos/2022/"
        "variaveis/93?localidades=N6[N3[43]]"
    )
    cfg["fontes"]["populacao"] = {"tabela": 1, "periodo": 2000, "variavel": 2}
    assert "/1/periodos/2000/variaveis/2?" in url_populacao(cfg)


def test_carregar_populacao_sem_rede(cfg, tmp_path, monkeypatch):
    def proibido(*args, **kwargs):
        pytest.fail("GET não deveria ocorrer com retrato salvo")

    monkeypatch.setattr(requests, "get", proibido)
    (tmp_path / "ibge_populacao_2022_2026-10-28.json").write_bytes(FIXTURE.read_bytes())
    (tmp_path / "ibge_populacao_2022_2026-10-29.json").write_text("[]", encoding="utf-8")
    assert carregar_populacao(cfg, tmp_path, esperado=3)["4314902"] == 1332845


@pytest.mark.parametrize("quantidade,esperado", [(3, 497), (497, 497), (3, 3)])
def test_baixar_populacao_preserva_resposta(cfg, tmp_path, monkeypatch, quantidade, esperado):
    dados = json.loads(FIXTURE.read_text(encoding="utf-8"))
    modelo = dados[0]["resultados"][0]["series"][0]
    dados[0]["resultados"][0]["series"] = [
        {**modelo, "localidade": {**modelo["localidade"], "id": f"{4300000 + i:07d}"}}
        for i in range(quantidade)
    ]
    bruto = json.dumps(dados, ensure_ascii=False).encode("utf-8")
    resposta = requests.Response()
    resposta.status_code = 200
    resposta._content = bruto

    def obter(url, **kwargs):
        assert url == url_populacao(cfg)
        return resposta

    monkeypatch.setattr(requests, "get", obter)
    if quantidade == esperado:
        assert len(carregar_populacao(cfg, tmp_path, esperado=esperado)) == esperado
    else:
        with pytest.raises(ValueError, match="497"):
            baixar_populacao_2022(cfg, tmp_path)
    arquivos = list(tmp_path.glob("ibge_populacao_2022_*.json"))
    assert len(arquivos) == 1
    assert arquivos[0].read_bytes() == bruto
    assert arquivos[0].name.endswith(".invalido.json") == (quantidade != esperado)


def test_resposta_invalida_vira_evidencia(cfg, tmp_path, monkeypatch):
    bruto = FIXTURE.read_bytes()
    resposta = requests.Response()
    resposta.status_code = 200
    resposta._content = bruto
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: resposta)
    with pytest.raises(ValueError, match=r"3.*497"):
        baixar_populacao_2022(cfg, tmp_path)
    arquivos = list(tmp_path.iterdir())
    assert len(arquivos) == 1
    assert arquivos[0].name.endswith(".invalido.json")
    assert arquivos[0].read_bytes() == bruto


def test_carregar_ignora_invalido(cfg, tmp_path, monkeypatch):
    def proibido(*args, **kwargs):
        pytest.fail("GET não deveria ocorrer com retrato válido salvo")

    monkeypatch.setattr(requests, "get", proibido)
    (tmp_path / "ibge_populacao_2022_2026-10-27.invalido.json").write_text("[]", encoding="utf-8")
    (tmp_path / "ibge_populacao_2022_2026-10-28.json").write_bytes(FIXTURE.read_bytes())
    assert carregar_populacao(cfg, tmp_path, esperado=3) == {
        "4300034": 4394, "4300059": 4371, "4314902": 1332845,
    }


def test_carregar_retrato_com_contagem_errada(cfg, tmp_path, monkeypatch):
    def proibido(*args, **kwargs):
        pytest.fail("Retrato inválido deve causar erro sem novo download")

    monkeypatch.setattr(requests, "get", proibido)
    caminho = tmp_path / "ibge_populacao_2022_2026-10-28.json"
    caminho.write_bytes(FIXTURE.read_bytes())
    with pytest.raises(ValueError) as erro:
        carregar_populacao(cfg, tmp_path)
    assert str(caminho) in str(erro.value)
    assert "3" in str(erro.value) and "497" in str(erro.value)


def test_quintis_10():
    assert quintis({str(i): i for i in range(10)}) == {
        "0": 1, "1": 1, "2": 2, "3": 2, "4": 3,
        "5": 3, "6": 4, "7": 4, "8": 5, "9": 5,
    }


def test_quintis_497_tamanhos():
    contagem = Counter(quintis({f"{4300000+i}": i for i in range(497)}).values())
    assert [contagem[i] for i in range(1, 6)] == [100, 99, 100, 99, 99]


def test_quintis_empate_por_codigo():
    assert quintis({"4300002": 1, "4300001": 1}) == {"4300001": 1, "4300002": 3}
    assert quintis({}) == {}


@pytest.mark.rede
def test_sidra_real_497(cfg, tmp_path):
    populacao = baixar_populacao_2022(cfg, tmp_path)
    assert len(populacao) == 497
    assert populacao["4314902"] == 1332845
