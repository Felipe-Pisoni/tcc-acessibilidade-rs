from fractions import Fraction
from math import sqrt
import sys

import pytest

from tcc_a11y import piloto_relatorio
from tcc_a11y.__main__ import main
from tcc_a11y.extracao import COLUNAS_AUDITORIAS, COLUNAS_EXECUCOES
from tcc_a11y.util import escrever_csv, ler_csv


def test_estatisticas_municipios_e_auditorias():
    execucoes = [dict(codigo_ibge="4314902", score_a11y=score, dom_body_antes=dom)
                 for score, dom in (("0.3", "100"), ("0.5", "200"), ("0.9", "300"))]
    municipio = piloto_relatorio._municipios(execucoes)[0]
    assert municipio["score_mediana"] == 0.5
    assert municipio["score_amplitude"] == pytest.approx(0.6)
    assert municipio["score_desvio"] == pytest.approx(sqrt(7 / 75))
    assert municipio["dom_body_cv"] == 0.5
    assert municipio["dom_body_minimo"] == 100 and municipio["dom_body_maximo"] == 300
    auditorias = [dict(codigo_ibge="4314902", auditoria="image-alt", resultado=status, n_elementos=n)
                  for status, n in (("fail", "1"), ("pass", "0"), ("fail", "5"), ("not_applicable", ""))]
    auditorias.append(dict(codigo_ibge="4300001", auditoria="image-alt", resultado="not_applicable", n_elementos=""))
    resumo, pares = piloto_relatorio._auditorias(auditorias)
    assert resumo == [dict(auditoria="image-alt", n_municipios=2, n_municipios_resultado_mudou=1,
                           amplitude_elementos_mediana=5, amplitude_elementos_maxima=5)]
    assert pares[0]["n_elementos_mediana"] is None
    assert pares[1]["n_elementos_mediana"] == 1
    assert pares[1]["n_elementos_amplitude"] == 5


def test_distribuicoes_vazios_e_formatacao():
    distribuicoes = piloto_relatorio._distribuicoes([])
    assert all(linha["n"] == 0 and linha["mediana"] is None for linha in distribuicoes)
    unica = piloto_relatorio._distribuicoes([dict(dom_variacao="0.25")])[0]
    assert unica["q25"] == unica["mediana"] == unica["q75"] == 0.25
    assert piloto_relatorio._texto(Fraction(1, 3)) == "0.333333"
    assert piloto_relatorio._texto(Fraction(1, 3), 4) == "0.3333"


@pytest.fixture
def piloto(tmp_path):
    pasta = tmp_path / "data/processed/piloto"
    pasta.mkdir(parents=True)
    execucoes, auditorias = [], []
    for m in range(10):
        for r in range(1, 11):
            codigo = str(4300000 + m)
            identificador = f"{codigo}_{r}"
            execucao = dict.fromkeys(COLUNAS_EXECUCOES, "")
            execucao.update(codigo_ibge=codigo, rodada=str(r), id_execucao=identificador,
                            status="sucesso", score_a11y="0.8", dom_body_antes="100",
                            dom_variacao="0.05", dom_instavel="0", area_iframes_viewport="0.5",
                            iframe_dominante="1", cobertura_ok="0", duracao_s="20", tentativa="2")
            execucoes.append(execucao)
            auditoria = dict.fromkeys(COLUNAS_AUDITORIAS, "")
            auditoria.update(codigo_ibge=codigo, rodada=str(r), id_execucao=identificador,
                             auditoria="image-alt", resultado="fail", n_elementos="5")
            auditorias.append(auditoria)
    for status in ("falha", "divergente"):
        execucao = dict.fromkeys(COLUNAS_EXECUCOES, "")
        execucao.update(codigo_ibge="4300000", rodada="1", id_execucao=status,
                        status=status, tentativa="1", mensagem_erro="motivo de teste", duracao_s="10")
        execucoes.append(execucao)
    escrever_csv(pasta / "execucoes.csv", execucoes, COLUNAS_EXECUCOES)
    escrever_csv(pasta / "auditorias.csv", auditorias, COLUNAS_AUDITORIAS)
    return tmp_path / "data"


def test_relatorio_secoes(piloto, cfg):
    caminho = piloto_relatorio.gerar_relatorio(cfg, piloto)
    assert caminho == piloto / "processed/piloto/relatorio.md"
    texto = caminho.read_text(encoding="utf-8")
    assert "Status:" not in texto
    for trecho in ("R recomendado para o censo: 3", "(a)", "(b)", "0.0000", "1.0000",
                   "Sensibilidade", "Tempos", "Auditorias", "Municípios", "cobertura_ok=0",
                   "dom_instavel", "iframe_dominante", "Erros", "Divergências", "Tentativas"):
        assert trecho in texto
    pasta = caminho.parent
    sensibilidade = ler_csv(pasta / "relatorio_sensibilidade.csv")
    dom = [linha for linha in sensibilidade if linha["medida"] == "dom_variacao"]
    iframe = [linha for linha in sensibilidade if linha["medida"] == "area_iframes_viewport"]
    assert [linha["n_marcadas"] for linha in dom] == ["100", "0", "0"]
    assert [linha["n_marcadas"] for linha in iframe] == ["100", "100", "0"]
    regra = ler_csv(pasta / "relatorio_regra.csv")
    assert regra[0]["concordancia"] == "1.000000"
    estimativas = ler_csv(pasta / "relatorio_estimativas.csv")
    assert [(int(linha["R"]), float(linha["estimativa_s"])) for linha in estimativas] == [
        (R, 497 * R * (20 + cfg["coleta"]["intervalo_s"])) for R in (3, 5, 10)
    ]
    assert len(ler_csv(pasta / "relatorio_cobertura_divergente.csv")) == 100
    assert len(ler_csv(pasta / "relatorio_erros.csv")) == 1
    assert len(ler_csv(pasta / "relatorio_divergencias.csv")) == 1
    assert len(ler_csv(pasta / "relatorio_tentativas.csv")) == 102


def test_relatorio_titulo_diferente(piloto, cfg):
    pasta = piloto / "processed/piloto"
    execucoes = ler_csv(pasta / "execucoes.csv")
    execucoes[0].update(titulo_mudou="1", titulo_capturado="Prefeitura renovada")
    escrever_csv(pasta / "execucoes.csv", execucoes, COLUNAS_EXECUCOES)
    texto = piloto_relatorio.gerar_relatorio(cfg, piloto).read_text(encoding="utf-8")
    secao = texto.split("## Título diferente da descoberta (1)")[1].split("## ")[0]
    assert "4300000" in secao and "Prefeitura renovada" in secao


def test_cli_piloto_relatorio(piloto, monkeypatch, cfg, capsys):
    monkeypatch.chdir(piloto.parent)
    monkeypatch.setattr("tcc_a11y.__main__.carregar_config", lambda: cfg)
    monkeypatch.setattr(sys, "argv", ["tcc_a11y", "piloto-relatorio"])
    main()
    assert "relatorio.md" in capsys.readouterr().out
    assert (piloto / "processed/piloto/relatorio.md").exists()


def test_relatorio_vazio(tmp_path, cfg):
    pasta = tmp_path / "processed/piloto"
    pasta.mkdir(parents=True)
    escrever_csv(pasta / "execucoes.csv", [], COLUNAS_EXECUCOES)
    escrever_csv(pasta / "auditorias.csv", [], COLUNAS_AUDITORIAS)
    caminho = piloto_relatorio.gerar_relatorio(cfg, tmp_path)
    assert "R recomendado para o censo: 10" in caminho.read_text(encoding="utf-8")
