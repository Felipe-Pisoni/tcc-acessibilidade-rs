from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest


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
