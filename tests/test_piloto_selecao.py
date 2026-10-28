import sys

import pytest

from tcc_a11y.__main__ import main
from tcc_a11y.piloto_selecao import candidatos_piloto, validar_piloto
from tcc_a11y.util import ler_csv, escrever_csv


@pytest.fixture
def selecao():
    codigos = [f"{4300000+i}" for i in range(49)] + ["4314902"]
    populacao = {c: i * 100 for i, c in enumerate(codigos)}
    portais = [dict(codigo_ibge=c, nome=c, status_validacao="auto", motivo="",
                    url_coleta=f"https://{c}.rs.gov.br/", n_sondagens="1") for c in codigos]
    indices = [0, 1, 10, 11, 20, 21, 30, 31, 40, 49]
    piloto = [dict(codigo_ibge=codigos[i], quintil_populacao=str(q // 2 + 1),
                   populacao=str(i * 100), justificativa="Diversidade") for q, i in enumerate(indices)]
    return portais, populacao, piloto


def test_validar_piloto_ok(cfg, selecao):
    portais, populacao, piloto = selecao
    assert validar_piloto(piloto, portais, populacao, cfg) == []


def test_validar_inconclusivo_restante(cfg, selecao):
    portais, populacao, piloto = selecao
    portais[2]["status_validacao"] = "inconclusivo"
    assert "1 municípios inconclusivos" in validar_piloto(piloto, portais, populacao, cfg)


def test_validar_codigo_repetido(cfg, selecao):
    portais, populacao, piloto = selecao
    piloto[1] = piloto[0].copy()
    assert "códigos repetidos: 4300000" in validar_piloto(piloto, portais, populacao, cfg)


def test_validar_piloto_quantidade(cfg, selecao):
    portais, populacao, piloto = selecao
    assert any("10" in erro for erro in validar_piloto(piloto[:-1], portais, populacao, cfg))


def test_validar_piloto_quintis(cfg, selecao):
    portais, populacao, piloto = selecao
    piloto[2]["codigo_ibge"] = "4300002"
    assert any("quintil" in erro for erro in validar_piloto(piloto, portais, populacao, cfg))


def test_validar_piloto_sem_porto_alegre(cfg, selecao):
    portais, populacao, piloto = selecao
    piloto[-1]["codigo_ibge"] = "4300048"
    assert any("4314902" in erro for erro in validar_piloto(piloto, portais, populacao, cfg))


def test_validar_piloto_sem_menores(cfg, selecao):
    portais, populacao, piloto = selecao
    piloto[0]["codigo_ibge"] = "4300022"
    piloto[1]["codigo_ibge"] = "4300023"
    piloto[2]["codigo_ibge"] = "4300024"
    piloto[3]["codigo_ibge"] = "4300025"
    assert any("20" in erro for erro in validar_piloto(piloto, portais, populacao, cfg))
    for portal in portais[:20]:
        portal["status_validacao"] = "sem_site"
    assert not any("20" in erro for erro in validar_piloto(piloto, portais, populacao, cfg))


@pytest.mark.parametrize("codigo", ["4300000", "9999999"])
def test_validar_piloto_nao_elegivel(cfg, selecao, codigo):
    portais, populacao, piloto = selecao
    portais[0]["status_validacao"] = "sem_site"
    piloto[0]["codigo_ibge"] = codigo
    assert any("elegível" in erro for erro in validar_piloto(piloto, portais, populacao, cfg))


def test_validar_fila_nao_vazia(cfg, selecao):
    portais, populacao, piloto = selecao
    portais[2].update(status_validacao="manual", motivo="dominio_terceiro")
    assert "fila de revisão com 1 casos" in validar_piloto(piloto, portais, populacao, cfg)


def test_candidatos_so_elegiveis(selecao, tmp_path):
    portais, populacao, _ = selecao
    portais[1].update(status_validacao="manual", motivo="revisado")
    portais[2]["status_validacao"] = "sem_site"
    indicios = [dict(codigo_ibge="4300000", meta_generator="CMS", credito_rodape="empresa",
                    tradutores_libras="handtalk|vlibras", overlays="", fonte_html="descoberta")]
    resultado = candidatos_piloto(list(reversed(portais)), populacao, indicios, tmp_path)
    assert len(resultado) == 49
    assert [r["codigo_ibge"] for r in resultado[:3]] == ["4300000", "4300001", "4300003"]
    gravadas = ler_csv(tmp_path / "processed/candidatos_piloto.csv")
    assert gravadas[0] == dict(codigo_ibge="4300000", nome="4300000", populacao="0", quintil="1",
                             entre_20_menores="1", status_validacao="auto", url_coleta="https://4300000.rs.gov.br/",
                             meta_generator="CMS", credito_rodape="empresa", tradutores_libras="handtalk|vlibras",
                             overlays="", fonte_html="descoberta")
    assert gravadas[-1]["quintil"] == "5"
    assert gravadas[-1]["entre_20_menores"] == "0"


@pytest.mark.parametrize("comando", ["piloto-candidatos", "piloto-validar"])
def test_subcomandos_piloto(cfg, selecao, tmp_path, monkeypatch, capsys, comando):
    portais, populacao, piloto = selecao
    raiz = tmp_path / "data"
    raiz.mkdir()
    escrever_csv(raiz / "portais.csv", portais, list(portais[0]))
    escrever_csv(raiz / "piloto.csv", piloto, list(piloto[0]))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("tcc_a11y.__main__.carregar_config", lambda: cfg)
    monkeypatch.setattr("tcc_a11y.__main__.carregar_populacao", lambda *args: populacao)
    monkeypatch.setattr("tcc_a11y.__main__.gerar_indicios", lambda *args: [])
    monkeypatch.setattr(sys, "argv", ["tcc_a11y", comando])
    main()
    assert capsys.readouterr().out
    if comando == "piloto-candidatos":
        assert len(ler_csv(raiz / "processed/candidatos_piloto.csv")) == 50
