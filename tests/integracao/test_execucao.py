import gzip
import json
from pathlib import Path
from urllib.parse import urlsplit

import psutil
import pytest

from tcc_a11y.coleta import execucao, manifesto


pytestmark = pytest.mark.integracao
PAGINAS = Path(__file__).parents[1] / "fixtures/paginas"


@pytest.fixture
def coletar(servidor, tmp_path, cfg):
    servidor.adicionar("/portal", corpo=(PAGINAS / "simples.html").read_bytes())
    trabalhos = []

    def executar(url=None):
        url = url or servidor.url_http("/portal")
        item = execucao.ItemColeta(
            "piloto", "4310207", 1, 1, url, urlsplit(url).netloc,
            "", "ijui", frozenset(), frozenset({"ijui"}),
        )
        raiz_raw = tmp_path / "raw"
        trabalho = execucao.pasta_trabalho(raiz_raw, item)
        trabalhos.append(trabalho)
        linha = execucao.executar_item(item, cfg, raiz_raw, tmp_path / "manifest.csv", {
            "semente_ordem": 20261029, "sha256_portais": "abc", "esperadas": frozenset(),
        })
        assert manifesto.ler(tmp_path / "manifest.csv")[0]["status"] == linha["status"]
        return linha

    yield executar
    for trabalho in trabalhos:
        assert not trabalho.exists()
        vivos = []
        for processo in psutil.process_iter(["cmdline"]):
            try:
                if any(str(trabalho).lower() in argumento.lower() for argumento in processo.info["cmdline"] or []):
                    vivos.append(processo.pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        assert not vivos, f"Processos da execução permaneceram vivos: {vivos}"


def test_autoassinado_sucesso(coletar, servidor):
    linha = coletar(servidor.url_https("/portal"))
    assert (linha["status"], linha["tls_status"]) == ("sucesso", "invalido")


def test_emoji_no_corte(coletar, servidor, tmp_path, cfg):
    cfg["coleta"]["texto_inicio_chars"] = 2000
    servidor.adicionar("/emoji", corpo=(PAGINAS / "emoji_no_corte.html").read_bytes())
    linha = coletar(servidor.url_http("/emoji"))
    assert linha["status"] == "sucesso"
    with gzip.open(tmp_path / linha["arquivo_axe"], "rt", encoding="utf-8") as arquivo:
        antes = json.load(arquivo)["ContagemDomAntes"]
    assert antes["texto_inicio"] == "a" * 1999 + "😀"
    assert antes["texto_tamanho"] == 1999 + 1 + len("mais texto")


def test_redirecionamento_mesmo_host(coletar, servidor):
    servidor.adicionar("/inicio", 301, headers={"Location": "/meio"})
    servidor.adicionar("/meio", 302, headers={"Location": "/portal"})
    linha = coletar(servidor.url_http("/inicio"))
    assert linha["status"] == "sucesso"
    assert linha["url_final"] == servidor.url_http("/portal")


def test_redirecionamento_outro_host(coletar, servidor):
    servidor.adicionar("/inicio", 302, headers={"Location": servidor.url_http_ip("/portal")})
    linha = coletar(servidor.url_http("/inicio"))
    assert (linha["status"], linha["motivo"]) == ("divergente", "host_divergente")


def test_429(coletar, servidor):
    servidor.adicionar("/limite", 429, corpo=b"<html><body>Muitas consultas</body></html>")
    assert coletar(servidor.url_http("/limite"))["codigo_erro"] == "HTTP_429"


def test_503(coletar, servidor):
    servidor.adicionar("/indisponivel", 503, corpo=b"<html><body>Indisponivel</body></html>")
    assert coletar(servidor.url_http("/indisponivel"))["codigo_erro"] == "HTTP_503"


def test_desafio(coletar, servidor):
    servidor.adicionar("/desafio", corpo=b"<html><title>Just a moment...</title><body>Just a moment...</body></html>")
    linha = coletar(servidor.url_http("/desafio"))
    assert (linha["status"], linha["motivo"]) == ("divergente", "bloqueio")


def test_manutencao_curta(coletar, servidor):
    servidor.adicionar("/manutencao", corpo="<html><title>Portal</title><body>Em manutenção</body></html>".encode("utf-8"))
    linha = coletar(servidor.url_http("/manutencao"))
    assert (linha["status"], linha["motivo"]) == ("divergente", "pagina_erro")


def test_trava(coletar, servidor, cfg):
    servidor.adicionar("/trava", corpo=(PAGINAS / "trava.html").read_bytes())
    cfg["coleta"]["timeout_processo_s"] = 20
    assert coletar(servidor.url_http("/trava"))["codigo_erro"] == "TIMEOUT"


def test_hosts_requisitados_no_pacote(coletar, servidor, tmp_path):
    servidor.adicionar("/portal", corpo=(
        '<html lang="pt-BR"><title>Portal</title><body><h1>Portal</h1>'
        f'<script src="{servidor.url_http_ip("/script.js")}"></script></body></html>'
    ).encode("utf-8"))
    servidor.adicionar("/script.js", corpo=b"console.log('portal');", content_type="text/javascript")
    linha = coletar()
    assert linha["status"] == "sucesso"
    with gzip.open(tmp_path / linha["arquivo_axe"], "rt", encoding="utf-8") as arquivo:
        pacote = json.load(arquivo)
    hosts = {entrada["host"]: entrada["tipos"] for entrada in pacote["hosts_requisitados"]}
    assert "Document" in hosts["localhost"]
    assert "Script" in hosts["127.0.0.1"]
