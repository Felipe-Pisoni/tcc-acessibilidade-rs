from copy import deepcopy
from functools import partial
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import ssl
from threading import Thread
import time

import pytest
import trustme

from tcc_a11y.config import carregar_config


@pytest.fixture
def cfg():
    copia = deepcopy(carregar_config())
    copia["descoberta"]["permitir_destino_privado"] = True
    return copia


class Servidor:
    def __init__(self):
        self.rotas = {}
        self.recebidas = []
        self.cabecalhos_recebidos = []
        controle = self

        class Tratador(BaseHTTPRequestHandler):
            def do_GET(self):
                controle.recebidas.append(self.path)
                controle.cabecalhos_recebidos.append(dict(self.headers))
                status, corpo, content_type, headers, atraso_s = controle.rotas.get(
                    self.path, (404, b"", "text/html; charset=utf-8", {}, 0),
                )
                time.sleep(atraso_s)
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(corpo)))
                    for nome, valor in headers.items():
                        self.send_header(nome, valor)
                    self.end_headers()
                    self.wfile.write(corpo)
                except (BrokenPipeError, ConnectionResetError, ssl.SSLError):
                    pass

            def log_message(self, formato, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Tratador)
        self.https = ThreadingHTTPServer(("127.0.0.1", 0), Tratador)
        ca = trustme.CA()
        self.ca = ca
        certificado = ca.issue_cert("localhost", "127.0.0.1")
        contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        certificado.configure_cert(contexto)
        self.https.socket = contexto.wrap_socket(self.https.socket, server_side=True)
        self.porta_https = self.https.server_port
        self.tarefas = [
            Thread(target=servidor.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            for servidor in (self.http, self.https)
        ]
        for tarefa in self.tarefas:
            tarefa.start()

    def adicionar(self, caminho: str, status: int = 200, corpo: bytes = b"",
                  content_type: str = "text/html; charset=utf-8",
                  headers: dict | None = None, atraso_s: float = 0):
        self.rotas[caminho] = (status, corpo, content_type, headers or {}, atraso_s)

    def url_http(self, caminho):
        return f"http://localhost:{self.http.server_port}{caminho}"

    def url_https(self, caminho):
        return f"https://localhost:{self.porta_https}{caminho}"

    def url_http_ip(self, caminho):
        return f"http://127.0.0.1:{self.http.server_port}{caminho}"

    def fechar(self):
        for servidor in (self.http, self.https):
            servidor.shutdown()
            servidor.server_close()
        for tarefa in self.tarefas:
            tarefa.join()


@pytest.fixture
def servidor():
    instancia = Servidor()
    try:
        yield instancia
    finally:
        instancia.fechar()


@pytest.fixture
def pagina_local():
    pasta = Path(__file__).parent / "fixtures" / "paginas"
    servidor = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(pasta))
    )
    tarefa = Thread(target=servidor.serve_forever, daemon=True)
    tarefa.start()
    try:
        yield f"http://127.0.0.1:{servidor.server_port}/simples.html"
    finally:
        servidor.shutdown()
        servidor.server_close()
        tarefa.join()
