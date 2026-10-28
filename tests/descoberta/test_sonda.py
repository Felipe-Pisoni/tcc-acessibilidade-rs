import io
import socket
import ssl
from urllib.parse import urlsplit

import pytest
import requests
from urllib3.response import HTTPResponse

from tcc_a11y.config import ConfigInvalida
from tcc_a11y.descoberta import sonda


def test_user_agent(cfg):
    assert sonda.user_agent(cfg) == (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/156.0.8078.73 Safari/537.36 "
        f"tcc-a11y-rs ({cfg['contato_user_agent']})"
    )


def test_user_agent_contato_vazio(cfg):
    cfg["contato_user_agent"] = " "
    with pytest.raises(ConfigInvalida, match="contato_user_agent"):
        sonda.user_agent(cfg)


def test_sondar_https_valido(cfg, monkeypatch):
    def obter(url, **opcoes):
        assert opcoes["verify"] is True
        assert opcoes["allow_redirects"] is False
        assert opcoes["stream"] is True
        assert opcoes["timeout"] == (10, 20)
        resposta = requests.Response()
        resposta.status_code = 200
        resposta.headers["Content-Type"] = "text/html"
        resposta.raw = HTTPResponse(body=io.BytesIO(b"<html>ok</html>"), preload_content=False)
        return resposta

    monkeypatch.setattr(sonda, "resolver_ips", lambda host: ["93.184.216.34"])
    monkeypatch.setattr(sonda.requests, "get", obter)
    resultado, = sonda.sondar("https://PORTAL.example/", cfg)
    assert resultado.tls_status == "valido"
    assert resultado.host_final == "portal.example"
    assert resultado.html == b"<html>ok</html>"


def test_dns(monkeypatch):
    assert sonda.resolver_dns("localhost") is True
    assert "127.0.0.1" in sonda.resolver_ips("localhost")
    resolver = socket.getaddrinfo

    def resolver_controlado(host, *args, **kwargs):
        if host == "nao-existe.invalid":
            raise socket.gaierror("Nome inexistente")
        return resolver(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", resolver_controlado)
    assert sonda.resolver_dns("nao-existe.invalid") is False
    assert sonda.resolver_ips("nao-existe.invalid") == []


def test_dns_excecao(monkeypatch):
    def falhar(*args, **kwargs):
        raise RuntimeError("Falha no resolvedor")

    monkeypatch.setattr(socket, "getaddrinfo", falhar)
    assert sonda.resolver_dns("localhost") is False


@pytest.fixture
def porta_fechada():
    with socket.socket() as conexao:
        conexao.bind(("127.0.0.1", 0))
        yield conexao.getsockname()[1]


@pytest.mark.integracao
def test_sondar_https_autoassinado(servidor, cfg):
    servidor.adicionar("/ok", corpo=b"<html>Prefeitura</html>")
    url = servidor.url_https("/ok")
    resultados = sonda.sondar(url, cfg)
    assert len(resultados) == 1
    resultado = resultados[0]
    assert resultado.url_tentada == url
    assert resultado.status_http == 200
    assert resultado.url_final == url
    assert resultado.tls_status == "invalido"
    assert resultado.host_final == f"localhost:{servidor.porta_https}"
    assert resultado.erro is None
    assert resultado.html == b"<html>Prefeitura</html>"
    assert resultado.content_type == "text/html; charset=utf-8"
    assert servidor.cabecalhos_recebidos[0]["User-Agent"] == sonda.user_agent(cfg)


@pytest.mark.integracao
def test_sondar_redirecionamentos(servidor, cfg):
    servidor.adicionar("/r1", status=301, headers={"Location": "/r2"})
    servidor.adicionar("/r2", status=302, headers={"Location": "/ok"})
    servidor.adicionar("/ok", corpo=b"<html>ok</html>")
    resultado, = sonda.sondar(servidor.url_http("/r1"), cfg)
    assert resultado.url_final == servidor.url_http("/ok")
    assert resultado.status_http == 200
    assert resultado.tls_status == "nao_https"
    assert resultado.html == b"<html>ok</html>"
    assert servidor.recebidas == ["/r1", "/r2", "/ok"]


@pytest.mark.integracao
@pytest.mark.parametrize("limite, erro, recebidas", [
    (0, "redirecionamentos", ["/r1"]),
    (1, "redirecionamentos", ["/r1", "/r2"]),
    (2, None, ["/r1", "/r2", "/ok"]),
])
def test_limite_redirecionamentos(servidor, cfg, limite, erro, recebidas):
    cfg["descoberta"]["max_redirecionamentos"] = limite
    servidor.adicionar("/r1", status=301, headers={"Location": "/r2"})
    servidor.adicionar("/r2", status=302, headers={"Location": "/ok"})
    servidor.adicionar("/ok")
    resultado, = sonda.sondar(servidor.url_http("/r1"), cfg)
    assert resultado.erro == erro
    assert servidor.recebidas == recebidas


@pytest.mark.integracao
def test_sondar_404(servidor, cfg):
    servidor.adicionar("/ausente", status=404, corpo=b"<html>ausente</html>")
    resultado, = sonda.sondar(servidor.url_http("/ausente"), cfg)
    assert resultado.status_http == 404
    assert resultado.erro is None
    assert resultado.html is None


@pytest.mark.integracao
def test_sondar_lento(servidor, cfg):
    cfg["descoberta"]["timeout_leitura_s"] = 1
    servidor.adicionar("/lento", atraso_s=3)
    resultado, = sonda.sondar(servidor.url_http("/lento"), cfg)
    assert resultado.erro == "timeout"
    assert resultado.tls_status == "nao_https"
    assert resultado.html is None


@pytest.mark.integracao
def test_sondar_texto_plano(servidor, cfg):
    servidor.adicionar("/texto", corpo=b"texto", content_type="text/plain")
    resultado, = sonda.sondar(servidor.url_http("/texto"), cfg)
    assert resultado.status_http == 200
    assert resultado.content_type == "text/plain"
    assert resultado.html is None


@pytest.mark.integracao
def test_sondar_corpo_grande(servidor, cfg):
    servidor.adicionar("/grande", corpo=b"x" * 6_000_000)
    resultado, = sonda.sondar(servidor.url_http("/grande"), cfg)
    assert resultado.status_http == 200
    assert resultado.html == b"x" * 5_000_000


@pytest.mark.integracao
def test_sondar_limite_corpo_configuravel(servidor, cfg):
    cfg["descoberta"]["max_corpo_bytes"] = 17
    servidor.adicionar("/grande", corpo=b"x" * 100)
    resultado, = sonda.sondar(servidor.url_http("/grande"), cfg)
    assert resultado.html == b"x" * 17


@pytest.mark.integracao
def test_fallback_duas_linhas(porta_fechada, cfg):
    url = f"https://127.0.0.1:{porta_fechada}/prefeitura?pagina=inicio"
    resultados = sonda.sondar(url, cfg)
    assert len(resultados) == 2
    assert resultados[0].url_tentada == url
    assert resultados[0].erro == "conexao"
    assert resultados[0].tls_status == "sem_conexao"
    assert resultados[1].url_tentada == url.replace("https://", "http://", 1)
    assert resultados[1].erro == "conexao"
    assert resultados[1].tls_status == "nao_https"


def test_fallback_timeout(cfg, monkeypatch):
    def obter(url, **opcoes):
        if url.startswith("https://"):
            raise requests.exceptions.ConnectTimeout()
        resposta = requests.Response()
        resposta.url = url
        resposta.status_code = 200
        resposta.headers["Content-Type"] = "text/html"
        resposta.raw = HTTPResponse(body=io.BytesIO(b"<html>ok</html>"), preload_content=False)
        return resposta

    monkeypatch.setattr(sonda, "resolver_ips", lambda host: ["93.184.216.34"])
    monkeypatch.setattr(sonda.requests, "get", obter)
    resultados = sonda.sondar("https://portal.example/prefeitura", cfg)
    assert len(resultados) == 2
    assert resultados[0].erro == "timeout"
    assert resultados[0].tls_status == "sem_conexao"
    assert resultados[1].url_tentada == "http://portal.example/prefeitura"
    assert resultados[1].status_http == 200
    assert resultados[1].html == b"<html>ok</html>"


@pytest.mark.integracao
def test_tls_obsoleto(servidor, cfg):
    url = servidor.url_http("/ok").replace("http://", "https://", 1)
    resultado, = sonda.sondar(url, cfg)
    assert resultado.tls_status == "obsoleto"
    assert resultado.erro == "tls"
    assert resultado.html is None


@pytest.mark.integracao
def test_destino_privado(servidor, cfg):
    cfg["descoberta"]["permitir_destino_privado"] = False
    servidor.adicionar("/ok")
    resultado, = sonda.sondar(servidor.url_http_ip("/ok"), cfg)
    assert resultado.erro == "destino_privado"
    assert servidor.recebidas == []


@pytest.mark.integracao
def test_redirecionamento_para_privado(servidor, cfg, monkeypatch):
    cfg["descoberta"]["permitir_destino_privado"] = False
    servidor.adicionar("/r1", status=302, headers={
        "Location": servidor.url_http_ip("/ok"),
    })
    servidor.adicionar("/ok")
    resolver = sonda.resolver_ips

    def resolver_controlado(host):
        return ["93.184.216.34"] if host == "localhost" else resolver(host)

    monkeypatch.setattr(sonda, "resolver_ips", resolver_controlado)
    resultado, = sonda.sondar(servidor.url_http("/r1"), cfg)
    assert resultado.erro == "destino_privado"
    assert servidor.recebidas == ["/r1"]


@pytest.mark.parametrize("ip", [
    "127.0.0.1", "10.0.0.1", "169.254.1.1", "240.0.0.1", "224.0.0.1", "0.0.0.0",
    "::1", "fc00::1", "fe80::1", "ff02::1", "::",
])
def test_bloqueia_qualquer_ip_nao_publico(cfg, monkeypatch, ip):
    cfg["descoberta"]["permitir_destino_privado"] = False
    monkeypatch.setattr(sonda, "resolver_ips", lambda host: ["93.184.216.34", ip])

    def falhar(*args, **kwargs):
        pytest.fail("Destino privado não deve receber requisição")

    monkeypatch.setattr(sonda.requests, "get", falhar)
    resultado, = sonda.sondar("https://portal.example/", cfg)
    assert resultado.erro == "destino_privado"


@pytest.mark.integracao
def test_checar_tls_invalido(servidor):
    assert sonda.checar_tls("localhost", servidor.porta_https) == "invalido"


@pytest.mark.integracao
def test_checar_tls_valido(servidor, monkeypatch):
    contexto = ssl.create_default_context()
    servidor.ca.configure_trust(contexto)
    monkeypatch.setattr(ssl, "create_default_context", lambda: contexto)
    assert sonda.checar_tls("localhost", servidor.porta_https) == "valido"


@pytest.mark.integracao
def test_checar_tls_sem_conexao(porta_fechada):
    assert sonda.checar_tls("localhost", porta_fechada, timeout_s=1) == "sem_conexao"


@pytest.mark.integracao
def test_checar_tls_obsoleto(servidor):
    porta = urlsplit(servidor.url_http("/")).port
    assert sonda.checar_tls("localhost", porta) == "obsoleto"
