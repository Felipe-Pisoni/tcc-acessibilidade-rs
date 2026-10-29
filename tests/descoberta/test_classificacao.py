from copy import deepcopy

import pytest

from tcc_a11y.descoberta.classificacao import (
    COLUNAS_PORTAIS, COLUNAS_SONDAGENS, aplicar_revisao, classificar,
    elegivel_coleta, fila_revisao, gerar_portais,
)


MUNICIPIO = {"codigo_ibge": "4310207", "nome": "Ijuí", "nome_normalizado": "ijui"}


def sondagem(**alteracoes):
    linha = {
        "codigo_ibge": "4310207", "data_utc": "2026-10-28T12:00:00Z",
        "sondagem_n": "1", "ordem": "1", "candidato_url": "https://ijui.rs.gov.br/",
        "url_tentada": "https://ijui.rs.gov.br/", "origem": "padrao_junto",
        "dns_ok": "1", "status_http": "200", "url_final": "https://ijui.rs.gov.br/inicio",
        "host_final": "www.ijui.rs.gov.br", "tls_status": "valido", "erro": "",
        "content_type": "text/html", "titulo": "Prefeitura Municipal de Ijuí",
        "tamanho_bytes": "128", "arquivo_html": "data/raw/descoberta/4310207/abc.html.gz",
        "identidade_ok": "1", "motivo": "identidade_ok",
    }
    linha.update(alteracoes)
    return linha


def classificar_linhas(cfg, *linhas, hosts=frozenset()):
    return classificar(MUNICIPIO, list(linhas), hosts, cfg)


def test_classificar_auto(cfg):
    linhas = [
        sondagem(url_final="http://ijui.rs.gov.br/", origem="wikidata", tls_status="nao_https"),
        sondagem(ordem="2", origem="wikidata+padrao_hifen"),
        sondagem(ordem="3", identidade_ok="0", motivo="pagina_erro"),
    ]
    resultado = classificar_linhas(cfg, *linhas)
    assert resultado == {
        "codigo_ibge": "4310207", "nome": "Ijuí", "url_coleta": "https://ijui.rs.gov.br/inicio",
        "host_esperado": "ijui.rs.gov.br", "titulo_descoberta": "Prefeitura Municipal de Ijuí",
        "status_validacao": "auto", "motivo": "identidade_ok", "origem": "ambos",
        "tls_status": "valido", "primeira_sondagem_utc": "2026-10-28T12:00:00Z",
        "n_sondagens": "1",
    }
    assert list(resultado) == COLUNAS_PORTAIS
    assert list(linhas[0]) == COLUNAS_SONDAGENS


def test_classificar_multiplos_hosts(cfg):
    resultado = classificar_linhas(cfg, sondagem(), sondagem(ordem="2", host_final="outro.rs.gov.br"))
    assert resultado["status_validacao"] == "manual"
    assert resultado["motivo"] == "multiplos_hosts"


def test_classificar_dominio_terceiro(cfg):
    resultado = classificar_linhas(cfg, sondagem(host_final="portal.exemplo.com.br"))
    assert resultado["status_validacao"] == "manual"
    assert resultado["motivo"] == "dominio_terceiro"


def test_classificar_poa_nao_e_terceiro(cfg):
    assert classificar_linhas(cfg, sondagem(host_final="www.prefeitura.poa.br"))["status_validacao"] == "auto"


def test_classificar_segunda_p856_nao_e_terceiro(cfg):
    resultado = classificar_linhas(cfg, sondagem(host_final="www.segundo.com.br"), hosts=frozenset({"primeiro.com.br", "www.segundo.com.br"}))
    assert resultado["status_validacao"] == "auto"


def test_dominio_nao_confunde_sufixo(cfg):
    assert classificar_linhas(cfg, sondagem(host_final="falso-rs.gov.br"))["motivo"] == "dominio_terceiro"


def test_inconclusivo_sem_dns(cfg):
    resultado = classificar_linhas(cfg, sondagem(dns_ok="0", status_http="", arquivo_html=""))
    assert resultado["status_validacao"] == "inconclusivo"
    assert resultado["motivo"] == "sem_dns"
    assert resultado["url_coleta"] == ""
    assert resultado["origem"] == ""


def test_inconclusivo_http_503(cfg):
    resultado = classificar_linhas(cfg,
        sondagem(sondagem_n="2", status_http="503", arquivo_html=""),
        sondagem(status_http="404", arquivo_html=""),
        sondagem(sondagem_n="3", status_http="", arquivo_html=""),
    )
    assert resultado["status_validacao"] == "inconclusivo"
    assert resultado["motivo"] == "http_503"


def test_inconclusivo_sem_resposta(cfg):
    assert classificar_linhas(cfg, sondagem(status_http="", arquivo_html=""))["motivo"] == "sem_resposta"


def test_sem_linhas(cfg):
    resultado = classificar_linhas(cfg)
    assert resultado["status_validacao"] == "inconclusivo"
    assert resultado["motivo"] == "sem_dns"
    assert resultado["n_sondagens"] == "0"
    assert resultado["primeira_sondagem_utc"] == ""


def test_manual_primeira_reprovacao_em_ordem_numerica(cfg):
    resultado = classificar_linhas(cfg,
        sondagem(ordem="10", identidade_ok="0", motivo="bloqueio"),
        sondagem(ordem="2", identidade_ok="0", motivo="titulo_sem_nome"),
    )
    assert resultado["status_validacao"] == "manual"
    assert resultado["motivo"] == "titulo_sem_nome"
    assert resultado["url_coleta"] == "https://ijui.rs.gov.br/inicio"
    assert resultado["titulo_descoberta"] == "Prefeitura Municipal de Ijuí"


def test_metadados_e_origem(cfg):
    resultado = classificar_linhas(cfg,
        sondagem(sondagem_n="10", origem="revisao", identidade_ok="0", data_utc="2026-10-29T12:00:00Z"),
        sondagem(sondagem_n="3", origem="wikidata", data_utc="2026-10-28T11:00:00Z"),
        sondagem(sondagem_n="2", origem="padrao_junto", identidade_ok="0"),
    )
    assert resultado["origem"] == "wikidata"
    assert resultado["n_sondagens"] == "3"
    assert resultado["primeira_sondagem_utc"] == "2026-10-28T11:00:00Z"
    assert classificar_linhas(cfg, sondagem())["origem"] == "padrao"


def test_revisao_sem_site(cfg):
    portal = classificar_linhas(cfg, sondagem())
    resultado = aplicar_revisao(portal, {"decisao": "sem_site"}, [])
    assert resultado["url_coleta"] == ""
    assert resultado["status_validacao"] == "sem_site"
    assert resultado["motivo"] == "revisado"
    assert portal["status_validacao"] == "auto"


def test_revisao_url_usa_url_final(cfg):
    portal = classificar_linhas(cfg, sondagem())
    revisao = {"decisao": "url", "url": "HTTPS://PROPOSTA.COM.BR:443"}
    linha = sondagem(origem="revisao", candidato_url="https://proposta.com.br/",
        url_final="https://destino.com.br/portal", host_final="www.destino.com.br",
        titulo="Portal revisado", tls_status="invalido", identidade_ok="0")
    resultado = aplicar_revisao(portal, revisao, [
        sondagem(candidato_url="https://proposta.com.br/"), linha,
    ])
    assert resultado["url_coleta"] == "https://destino.com.br/portal"
    assert resultado["host_esperado"] == "destino.com.br"
    assert resultado["titulo_descoberta"] == "Portal revisado"
    assert resultado["tls_status"] == "invalido"
    assert resultado["status_validacao"] == "manual"
    assert resultado["motivo"] == "revisado"
    assert elegivel_coleta(resultado)


def test_revisao_url_sem_sondagem(cfg):
    revisao = {"decisao": "url", "url": "https://proposta.com.br/"}
    resultado = aplicar_revisao(classificar_linhas(cfg, sondagem()), revisao, [sondagem()])
    assert resultado["url_coleta"] == revisao["url"]
    assert resultado["status_validacao"] == "manual"
    assert resultado["motivo"] == "revisado_sem_sondagem"
    assert not elegivel_coleta(resultado)
    assert fila_revisao([resultado], cfg) == [resultado]


@pytest.mark.parametrize("status, arquivo", [("503", ""), ("200", "")])
def test_revisao_url_sem_resposta(cfg, status, arquivo):
    revisao = {"decisao": "url", "url": "https://ijui.rs.gov.br/"}
    linha = sondagem(origem="revisao", status_http=status, arquivo_html=arquivo)
    resultado = aplicar_revisao(classificar_linhas(cfg, sondagem()), revisao, [linha])
    assert resultado["status_validacao"] == "manual"
    assert resultado["motivo"] == "revisado_sem_resposta"
    assert not elegivel_coleta(resultado)
    assert fila_revisao([resultado], cfg) == [resultado]


def test_revisao_confirmado_inconclusivo(cfg):
    portal = classificar_linhas(cfg)
    original = portal.copy()
    revisao = {"decisao": "confirmado", "url": "https://www.Ijui.rs.gov.br/"}
    resultado = aplicar_revisao(portal, revisao, [])
    assert resultado["url_coleta"] == "https://www.Ijui.rs.gov.br/"
    assert resultado["host_esperado"] == "ijui.rs.gov.br"
    assert resultado["status_validacao"] == "manual"
    assert resultado["motivo"] == "revisado_confirmado"
    assert resultado["titulo_descoberta"] == ""
    assert resultado["tls_status"] == ""
    assert elegivel_coleta(resultado) is True
    assert fila_revisao([resultado], cfg) == []
    assert portal == original
    assert resultado is not portal


def test_revisao_confirmado_ignora_sondagens(cfg):
    portal = classificar_linhas(cfg, sondagem())
    revisao = {"decisao": "confirmado", "url": "https://www.Ijui.rs.gov.br/"}
    linha = sondagem(origem="revisao", candidato_url="https://www.Ijui.rs.gov.br/")
    resultado = aplicar_revisao(portal, revisao, [linha])
    assert resultado["url_coleta"] == "https://www.Ijui.rs.gov.br/"
    assert resultado["host_esperado"] == "ijui.rs.gov.br"
    assert resultado["status_validacao"] == "manual"
    assert resultado["motivo"] == "revisado_confirmado"
    assert resultado["titulo_descoberta"] == ""
    assert resultado["tls_status"] == ""
    assert elegivel_coleta(resultado) is True
    assert fila_revisao([resultado], cfg) == []


def test_revisao_aceitar_inconclusivo_falha(cfg):
    portal = classificar_linhas(cfg)
    with pytest.raises(ValueError, match="4310207"):
        aplicar_revisao(portal, {"decisao": "aceitar"}, [])


def test_revisao_aceitar(cfg):
    portal = classificar_linhas(cfg, sondagem(identidade_ok="0", motivo="titulo_sem_nome"))
    resultado = aplicar_revisao(portal, {"decisao": "aceitar"}, [])
    assert resultado["status_validacao"] == "manual"
    assert resultado["motivo"] == "revisado"
    assert resultado["url_coleta"] == portal["url_coleta"]
    assert aplicar_revisao(portal, None, []) == portal


def test_fila_revisao(cfg):
    cfg["descoberta"]["max_sondagens"] = 2
    portais = [
        {"status_validacao": "manual", "motivo": "titulo_sem_nome", "n_sondagens": "1"},
        {"status_validacao": "manual", "motivo": "revisado", "n_sondagens": "3"},
        {"status_validacao": "inconclusivo", "motivo": "sem_dns", "n_sondagens": "2"},
        {"status_validacao": "inconclusivo", "motivo": "sem_dns", "n_sondagens": "1"},
        {"status_validacao": "auto", "motivo": "identidade_ok", "n_sondagens": "3"},
        {"status_validacao": "sem_site", "motivo": "revisado", "n_sondagens": "3"},
        {"status_validacao": "manual", "motivo": "revisado_confirmado", "n_sondagens": "1"},
    ]
    assert fila_revisao(portais, cfg) == [portais[0], portais[2]]


@pytest.mark.parametrize("status, motivo, esperado", [
    ("auto", "identidade_ok", True), ("manual", "revisado", True),
    ("manual", "revisado_confirmado", True),
    ("manual", "revisado_sem_sondagem", False), ("manual", "revisado_sem_resposta", False),
    ("manual", "bloqueio", False), ("inconclusivo", "sem_dns", False),
    ("sem_site", "revisado", False),
])
def test_elegivel_coleta(status, motivo, esperado):
    assert elegivel_coleta({"status_validacao": status, "motivo": motivo}) is esperado


def test_gerar_portais(cfg):
    outro = {"codigo_ibge": "4314902", "nome": "Porto Alegre", "nome_normalizado": "porto alegre"}
    municipios = [MUNICIPIO, outro]
    linhas = [sondagem(host_final="ijui.com.br", origem="wikidata"),
        sondagem(codigo_ibge="4314902", host_final="prefeitura.poa.br")]
    revisoes = [{"codigo_ibge": "4314902", "decisao": "sem_site"}]
    originais = deepcopy((municipios, linhas, revisoes))
    resultado = gerar_portais(municipios, linhas, revisoes, {
        "4310207": ["https://primeiro.com.br/", "https://www.ijui.com.br/"],
    }, cfg)
    assert [portal["codigo_ibge"] for portal in resultado] == ["4310207", "4314902"]
    assert [portal["status_validacao"] for portal in resultado] == ["auto", "sem_site"]
    assert all(list(portal) == COLUNAS_PORTAIS for portal in resultado)
    assert (municipios, linhas, revisoes) == originais
