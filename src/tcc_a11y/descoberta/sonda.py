"""Sondagem HTTP com controle de TLS e de destinos dos redirecionamentos."""

from dataclasses import dataclass
import ipaddress
import socket
import ssl
from urllib.parse import urljoin, urlsplit, urlunsplit
import warnings

import requests
from urllib3.exceptions import HTTPError, InsecureRequestWarning, ReadTimeoutError

from tcc_a11y.config import ConfigInvalida


@dataclass
class ResultadoSonda:
    url_tentada: str
    status_http: int | None
    url_final: str | None
    host_final: str | None
    tls_status: str
    erro: str | None
    html: bytes | None
    content_type: str | None


def user_agent(cfg: dict) -> str:
    contato = cfg.get("contato_user_agent")
    if not isinstance(contato, str) or not contato.strip():
        raise ConfigInvalida("contato_user_agent vazio ou inválido")
    versao = cfg["lighthouse"]["chrome_versao"]
    return (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        f"(KHTML, like Gecko) Chrome/{versao} Safari/537.36 tcc-a11y-rs ({contato})"
    )


def resolver_ips(host: str) -> list[str]:
    try:
        enderecos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        return sorted({endereco[4][0] for endereco in enderecos})
    except Exception:
        return []


def resolver_dns(host: str) -> bool:
    return bool(resolver_ips(host))


def _destino_privado(ips: list[str]) -> bool:
    for ip in ips:
        endereco = ipaddress.ip_address(ip)
        if (endereco.is_loopback or endereco.is_private or endereco.is_link_local
                or endereco.is_reserved or endereco.is_multicast or endereco.is_unspecified):
            return True
    return False


def _requisitar(url: str, cfg: dict, agente: str, verificar: bool) -> requests.Response:
    descoberta = cfg["descoberta"]
    with warnings.catch_warnings():
        if not verificar:
            warnings.simplefilter("ignore", InsecureRequestWarning)
        return requests.get(
            url, headers={"User-Agent": agente}, allow_redirects=False, stream=True,
            timeout=(descoberta["timeout_conexao_s"], descoberta["timeout_leitura_s"]),
            verify=verificar,
        )


def _sondar_uma(url: str, cfg: dict, agente: str) -> ResultadoSonda:
    descoberta = cfg["descoberta"]
    atual = url
    saltos = 0
    while True:
        partes = urlsplit(atual)
        https = partes.scheme.lower() == "https"
        resultado = ResultadoSonda(
            url, None, None, None, "sem_conexao" if https else "nao_https", None, None, None,
        )
        ips = resolver_ips(partes.hostname or "")
        if not descoberta["permitir_destino_privado"] and _destino_privado(ips):
            resultado.erro = "destino_privado"
            return resultado

        try:
            try:
                resposta = _requisitar(atual, cfg, agente, verificar=True)
                resultado.tls_status = "valido" if https else "nao_https"
            except requests.exceptions.SSLError:
                try:
                    resposta = _requisitar(atual, cfg, agente, verificar=False)
                    resultado.tls_status = "invalido"
                except requests.exceptions.SSLError:
                    resultado.tls_status = "obsoleto"
                    resultado.erro = "tls"
                    return resultado

            with resposta:
                resultado.status_http = resposta.status_code
                resultado.url_final = atual
                resultado.host_final = partes.netloc.lower()
                resultado.content_type = resposta.headers.get("Content-Type")
                if resposta.is_redirect:
                    if saltos >= descoberta["max_redirecionamentos"]:
                        resultado.erro = "redirecionamentos"
                        return resultado
                    atual = urljoin(atual, resposta.headers["Location"])
                    saltos += 1
                    continue
                if (resposta.status_code == 200
                        and "html" in (resultado.content_type or "").lower()):
                    resultado.html = resposta.raw.read(
                        descoberta["max_corpo_bytes"], decode_content=True,
                    )
                return resultado
        except (requests.exceptions.Timeout, ReadTimeoutError):
            resultado.erro = "timeout"
        except requests.exceptions.ConnectionError as erro:
            resultado.erro = (
                "timeout" if erro.args and isinstance(erro.args[0], ReadTimeoutError) else "conexao"
            )
        except (requests.exceptions.RequestException, HTTPError):
            resultado.erro = "conexao"
        if https:
            resultado.tls_status = "sem_conexao"
        return resultado


def sondar(url: str, cfg: dict) -> list[ResultadoSonda]:
    agente = user_agent(cfg)
    resultado = _sondar_uma(url, cfg, agente)
    resultados = [resultado]
    partes = urlsplit(url)
    if (partes.scheme.lower() == "https" and resultado.tls_status == "sem_conexao"
            and resultado.erro in ("conexao", "timeout")):
        alternativa = urlunsplit(("http", partes.netloc, partes.path, partes.query, partes.fragment))
        resultados.append(_sondar_uma(alternativa, cfg, agente))
    return resultados


def checar_tls(host: str, porta: int = 443, timeout_s: float = 10) -> str:
    contexto = ssl.create_default_context()
    try:
        with socket.create_connection((host, porta), timeout=timeout_s) as conexao:
            with contexto.wrap_socket(conexao, server_hostname=host):
                return "valido"
    except ssl.SSLError:
        contexto.check_hostname = False
        contexto.verify_mode = ssl.CERT_NONE
        try:
            with socket.create_connection((host, porta), timeout=timeout_s) as conexao:
                with contexto.wrap_socket(conexao, server_hostname=host):
                    return "invalido"
        except ssl.SSLError:
            return "obsoleto"
        except OSError:
            return "sem_conexao"
    except OSError:
        return "sem_conexao"
