from datetime import datetime, timezone
import json

import pytest
import requests

from tcc_a11y import __main__ as cli, fontes_municipais, util
from tcc_a11y.fontes_municipais import (
    baixar_receitas, carregar_idese, carregar_receitas, receita_corrente_liquida,
)


def linha_receita(coluna, valor, **alteracoes):
    return dict(anexo="DCA-Anexo I-C", cod_conta="RO1.0.0.0.00.0.0",
                coluna=coluna, valor=valor, **alteracoes)


def test_receita_liquida(cfg):
    bruta = linha_receita("Receitas Brutas Realizadas", 61716506.21)
    fundeb = linha_receita("Deduções - FUNDEB", 7870245.07)
    outras = linha_receita("Outras Deduções da Receita", 207642.53)
    assert receita_corrente_liquida([bruta, fundeb, outras], cfg) == pytest.approx(53638618.61)
    assert receita_corrente_liquida([fundeb, outras], cfg) is None
    assert receita_corrente_liquida([bruta], cfg) == bruta["valor"]
    assert receita_corrente_liquida([bruta, bruta, {**bruta, "cod_conta": "outra"}], cfg) == 2 * bruta["valor"]


def test_baixar_receitas_paginacao(cfg, tmp_path, monkeypatch):
    bruta = linha_receita("Receitas Brutas Realizadas", 100)
    deducao = linha_receita("Deduções - FUNDEB", 10)
    paginas = [
        dict(items=[bruta, {**bruta, "anexo": "DCA-Anexo I-AB"}], hasMore=True, limit=2),
        dict(items=[deducao], hasMore=False, limit=2),
        dict(items=[], hasMore=False, offset=0, limit=2),
    ]
    chamadas = []
    eventos = []

    class Sessao:
        def get(self, url, **kwargs):
            eventos.append("get")
            chamadas.append((url, kwargs))
            resposta = requests.Response()
            resposta.status_code = 200
            resposta._content = json.dumps(paginas[len(chamadas) - 1]).encode("utf-8")
            return resposta

    monkeypatch.setattr(fontes_municipais.time, "sleep", lambda intervalo: eventos.append(intervalo))
    caminho = baixar_receitas(cfg, ["4300034", "4300059"], tmp_path / "fontes", Sessao())
    data = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    assert caminho.name == f"siconfi_dca_2024_{data}.json"
    assert json.loads(caminho.read_text(encoding="utf-8")) == {"4300034": [bruta, deducao], "4300059": []}
    assert [chamada[1]["params"] for chamada in chamadas] == [
        {"an_exercicio": 2024, "id_ente": "4300034"},
        {"an_exercicio": 2024, "id_ente": "4300034", "offset": 2},
        {"an_exercicio": 2024, "id_ente": "4300059"},
    ]
    assert eventos == ["get", 1, "get", 1, "get"]
    for url, opcoes in chamadas:
        assert url == cfg["fontes"]["siconfi"]["url"]
        assert opcoes["headers"]["User-Agent"] == f"tcc-a11y-rs/0.1 ({cfg['contato_user_agent']})"
        assert opcoes["timeout"] == (cfg["descoberta"]["timeout_conexao_s"], cfg["descoberta"]["timeout_leitura_s"])


def test_carregar_receitas_retrato_antigo(cfg, tmp_path):
    for data, valor in [("2026-10-29", 200), ("2026-10-28", 100)]:
        (tmp_path / f"siconfi_dca_2024_{data}.json").write_text(json.dumps({
            "4300034": [linha_receita("Receitas Brutas Realizadas", valor)], "4300059": [],
        }), encoding="utf-8")
    assert carregar_receitas(cfg, tmp_path) == {"4300034": 100.0, "4300059": None}


def test_carregar_receitas_sem_retrato(cfg, tmp_path):
    with pytest.raises(FileNotFoundError, match="python -m tcc_a11y fontes-receita"):
        carregar_receitas(cfg, tmp_path)


def test_carregar_idese(cfg, tmp_path):
    texto = (
        '\"\",\"TIPO_UNID\",\"COD\",\"NOME\",\"Cod_Variavel\",\"Categoria_Variavel\",\"Nome_Variavel\",\"Ano\",\"VALOR\"\n'
        '\"1\",\"Municipio\",\"4310207\",\"Ijuí\",\"Idese\",\"Geral\",\"Idese\",2024,0.75\n'
        '\"2\",\"Municipio\",\"4310207\",\"Ijuí\",\"Idese\",\"Geral\",\"Idese\",2023,0.70\n'
        '\"3\",\"Corede\",\"1\",\"Região\",\"Idese\",\"Geral\",\"Idese\",2024,0.80\n'
        '\"4\",\"Municipio\",\"4310207\",\"Ijuí\",\"Educacao\",\"Geral\",\"Educação\",2024,0.90\n'
    )
    (tmp_path / "base_idese.csv").write_bytes(texto.encode("latin-1"))
    assert carregar_idese(cfg, tmp_path, esperado=1) == {"4310207": 0.75}
    with pytest.raises(ValueError, match=r"1.*2"):
        carregar_idese(cfg, tmp_path, esperado=2)


def test_cli_fontes_receita(cfg, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    util.escrever_csv(tmp_path / "data/municipios.csv", [{"codigo_ibge": "4300034"}], ["codigo_ibge"])
    monkeypatch.setattr(cli, "carregar_config", lambda: cfg)
    chamadas = []

    def baixar(configuracao, codigos, pasta):
        chamadas.append((configuracao, codigos, pasta))
        return pasta / "retrato.json"

    monkeypatch.setattr(cli, "baixar_receitas", baixar)
    monkeypatch.setattr("sys.argv", ["tcc_a11y", "fontes-receita"])
    cli.main()
    assert chamadas == [(cfg, ["4300034"], cli.Path("data/fontes"))]
    assert "retrato.json" in capsys.readouterr().out
