import codecs

import pytest

from tcc_a11y.normalizacao import forma_comparacao

from tcc_a11y.descoberta.candidatos import hosts_variantes
from tcc_a11y.identidade import (
    Identidade, charset_de_content_type, decodificar_html,
    extrair_titulo_e_texto, nomes_maximos, verificar_identidade,
)


def test_charset_declarado_com_bytes_invalidos(cfg):
    titulo = "Início | Prefeitura de Porto Alegre"
    html = (f"<title>{titulo}</title><body>" + "a" * 25000).encode("utf-8") + b"\xff" + b"a" * 25000 + b"</body>"
    texto = decodificar_html(html, "utf-8", max_substituicoes=cfg["descoberta"]["charset_max_substituicoes"])
    assert extrair_titulo_e_texto(texto, 2000)[0] == titulo


def test_charset_acima_do_limite_cai_para_o_proximo(cfg):
    html = '<meta charset="windows-1252"><title>Início</title><body>áéíóú</body>'.encode("cp1252")
    texto = decodificar_html(html, "utf-8", max_substituicoes=cfg["descoberta"]["charset_max_substituicoes"])
    assert "Início" in texto and "áéíóú" in texto


def test_iso_8859_1_como_cp1252(cfg):
    assert decodificar_html(b"\x93", "iso-8859-1", max_substituicoes=cfg["descoberta"]["charset_max_substituicoes"]) == "“"


NOMES = frozenset(map(forma_comparacao, (
    "Estrela", "Estrela Velha", "Gramado", "Gramado Xavier", "Santa Maria",
    "Santa Maria do Herval", "Dois Irmãos", "Dois Irmãos das Missões",
    "Ijuí", "Entre-Ijuís", "Não-Me-Toque",
)))
TITULO = "Prefeitura Municipal de Ijuí"


def verificar(cfg, **alteracoes):
    parametros = {
        "titulo": TITULO, "texto": "Portal da Prefeitura", "texto_tamanho": 18,
        "host_final": "portal.exemplo.com.br", "nome_normalizado": "ijui",
        "hosts_variantes": hosts_variantes("ijui"), "nomes_forma": NOMES,
        "cfg": cfg,
    }
    modo = alteracoes.pop("modo", "descoberta")
    parametros.update(alteracoes)
    return verificar_identidade(modo, **parametros)


def conferir_titulo(dados, charset=None):
    from tcc_a11y.config import carregar_config
    texto = decodificar_html(dados, charset, max_substituicoes=carregar_config()["descoberta"]["charset_max_substituicoes"])
    assert extrair_titulo_e_texto(texto, 2000)[0] == TITULO


def test_charset_so_cabecalho():
    conferir_titulo(f"<title>{TITULO}</title>".encode("latin-1"), "iso-8859-1")


def test_charset_so_meta():
    conferir_titulo(
        f'<meta charset="windows-1252"><title>{TITULO}</title>'.encode("windows-1252")
    )


def test_charset_nao_declarado_latin1():
    conferir_titulo(f"<title>{TITULO}</title>".encode("latin-1"))


def test_charset_utf8_sem_declaracao():
    conferir_titulo(f"<title>{TITULO}</title>".encode("utf-8"))


def test_charset_bom_utf8():
    conferir_titulo(
        codecs.BOM_UTF8 + f"<title>{TITULO}</title>".encode("utf-8"), "windows-1252"
    )


@pytest.mark.parametrize("content_type, esperado", [
    (None, None), ("", None), ("text/html", None),
    ('text/html; charset="UTF-8"', "utf-8"),
    ("text/html; Charset = 'ISO-8859-1'; outro=sim", "iso-8859-1"),
])
def test_charset_de_content_type(content_type, esperado):
    assert charset_de_content_type(content_type) == esperado


def test_charset_cabecalho_precede_meta():
    conferir_titulo(
        f'<meta charset="utf-8"><title>{TITULO}</title>'.encode("latin-1"),
        "iso-8859-1",
    )


@pytest.mark.parametrize("charset", ["utf-8", "charset-inexistente"])
def test_charset_cabecalho_invalido_tenta_meta(charset):
    conferir_titulo(
        f'<meta http-equiv="Content-Type" content="text/html; charset=windows-1252">'
        f'<title>{TITULO}</title><body>áéíóú</body>'.encode("windows-1252"), charset,
    )


def test_charset_meta_invalido_tenta_deteccao():
    conferir_titulo(f'<meta charset="charset-inexistente"><title>{TITULO}</title>'.encode("utf-8"))


@pytest.mark.parametrize("codificacao", ["utf-16", "utf-32"])
def test_charset_outros_bom(codificacao):
    conferir_titulo(f"<title>{TITULO}</title>".encode(codificacao), "windows-1252")


def test_extrair_titulo_e_texto():
    html = """<html><head><title> Prefeitura  de\n Ijuí </title></head>
    <body><p> Olá &amp; bem-vindo </p><script>erro</script><style>erro</style>
    <div> Município de Ijuí </div><!-- erro --></body></html>"""
    assert extrair_titulo_e_texto(html, 8) == (
        "Prefeitura de Ijuí", "Olá & be", 33,
    )


def test_extrair_sem_titulo_ou_body():
    assert extrair_titulo_e_texto("<html><head></head></html>", 10) == ("", "", 0)


def test_estrela_velha_nao_vale_para_estrela(cfg):
    assert verificar(cfg, titulo="Prefeitura de Estrela Velha", nome_normalizado="estrela") == Identidade(False, "titulo_sem_nome")


def test_estrela_vale_para_estrela_velha(cfg):
    assert verificar(cfg, titulo="Prefeitura de Estrela Velha", nome_normalizado="estrela velha").ok


@pytest.mark.parametrize("nome, nome_curto, titulo", [
    ("gramado xavier", "gramado", "Prefeitura de Gramado Xavier"),
])
def test_gramado_xavier(cfg, nome, nome_curto, titulo):
    assert verificar(cfg, titulo=titulo, nome_normalizado=nome).ok
    assert verificar(cfg, titulo=titulo, nome_normalizado=nome_curto).motivo == "titulo_sem_nome"


def test_santa_maria_do_herval(cfg):
    titulo = "Prefeitura de Santa Maria do Herval"
    assert verificar(cfg, titulo=titulo, nome_normalizado="santa maria do herval").ok
    assert verificar(cfg, titulo=titulo, nome_normalizado="santa maria").motivo == "titulo_sem_nome"


def test_dois_irmaos_das_missoes(cfg):
    titulo = "Prefeitura de Dois Irmãos das Missões"
    assert verificar(cfg, titulo=titulo, nome_normalizado="dois irmaos das missoes").ok
    assert verificar(cfg, titulo=titulo, nome_normalizado="dois irmaos").motivo == "titulo_sem_nome"


def test_entre_ijuis_nao_vale_para_ijui(cfg):
    assert verificar(cfg, titulo="Prefeitura de Entre-Ijuís").motivo == "titulo_sem_nome"


def test_nao_me_toque_titulo_com_espacos(cfg):
    assert verificar(cfg, titulo="Prefeitura de Não Me Toque", nome_normalizado="nao-me-toque").ok


def test_nomes_maximos():
    assert nomes_maximos("Estrela Velha e Gramado Xavier", NOMES) == {
        "estrela velha", "gramado xavier",
    }


def test_aprovado_pelo_host(cfg):
    assert verificar(cfg, titulo="Prefeitura Municipal", host_final="www.ijui.rs.gov.br").ok


def test_camara_rodape_aprovado(cfg):
    assert verificar(cfg, texto="Câmara Municipal de Ijuí").ok


def test_camara_titulo(cfg):
    assert verificar(cfg, titulo="Câmara de Ijuí").motivo == "camara"


def test_camara_host(cfg):
    assert verificar(cfg, host_final="camara.ijui.rs.gov.br").motivo == "camara"


def test_erro_titulo(cfg):
    assert verificar(cfg, titulo="Prefeitura de Ijuí - página não encontrada").motivo == "pagina_erro"


def test_bloqueio(cfg):
    assert verificar(cfg, titulo="Just a moment - 404").motivo == "bloqueio"


def test_manutencao_em_noticia_nao_reprova(cfg):
    texto = "Manutenção " + "x" * 4989
    assert len(texto) == 5000
    assert verificar(cfg, texto=texto, texto_tamanho=5000).ok


def test_manutencao_pagina_curta(cfg):
    assert verificar(cfg, texto="Em manutenção").motivo == "pagina_erro"


def test_404_telefone_nao_reprova(cfg):
    assert verificar(cfg, texto="(55) 3404-1234").ok
    assert verificar(cfg, texto="Erro 404").ok


def test_padroes_casam_por_palavra(cfg):
    assert verificar(cfg, titulo="Prefeitura de Ijuí 4040", texto="captchador").ok


def test_padroes_e_limite_configuraveis(cfg):
    cfg["descoberta"].update({
        "padroes_erro": ["Fora-do-Ar"], "padroes_bloqueio": ["Aguarde!"],
        "padroes_so_titulo": ["AGUARDE"], "texto_curto_max": 20,
    })
    assert verificar(cfg, texto="fora do ar", texto_tamanho=19).motivo == "pagina_erro"
    assert verificar(cfg, texto="fora do ar", texto_tamanho=20).ok
    assert verificar(cfg, texto="Aguarde!").ok
    assert verificar(cfg, titulo="Aguarde!").motivo == "bloqueio"


def test_sem_prefeitura(cfg):
    assert verificar(cfg, titulo="Ijuí", texto="Portal institucional").motivo == "sem_prefeitura"
    assert verificar(cfg, titulo="Ijuí", texto="Municipalidade").motivo == "sem_prefeitura"
    assert verificar(cfg, titulo="Ijuí", texto="Município").ok


def test_nome_sem_prefeitura_prioriza_nome(cfg):
    assert verificar(cfg, titulo="Portal", texto="").motivo == "titulo_sem_nome"


def test_coleta_www_ignorado(cfg):
    assert verificar(cfg, modo="coleta", host_final="www.ijui.rs.gov.br", host_esperado="ijui.rs.gov.br", titulo="Portal", texto="").ok


def test_coleta_outro_host(cfg):
    assert verificar(cfg, modo="coleta", host_esperado="ijui.rs.gov.br", titulo="Just a moment").motivo == "host_divergente"


@pytest.mark.parametrize("titulo, motivo", [("404", "pagina_erro"), ("Captcha", "bloqueio"), ("Making sure you're not a bot!", "bloqueio"), ("Um momento…", "bloqueio")])
def test_coleta_verifica_padroes(cfg, titulo, motivo):
    assert verificar(cfg, modo="coleta", host_esperado="portal.exemplo.com.br", titulo=titulo).motivo == motivo
