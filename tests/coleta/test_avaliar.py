from dataclasses import FrozenInstanceError, replace
import json
from pathlib import Path

import pytest

from tcc_a11y.coleta import execucao, suspensao
from tcc_a11y.coleta.lighthouse_cli import ProcessoResultado


@pytest.fixture
def lhr():
    with (Path(__file__).parents[1] / "fixtures/lhr/valido.json").open(encoding="utf-8") as arquivo:
        return json.load(arquivo)


@pytest.fixture
def item():
    return execucao.ItemColeta(
        "piloto", "4310207", 1, 2, "https://ijui.rs.gov.br/", "ijui.rs.gov.br",
        "Prefeitura de Ijuí", "ijui", frozenset({"ijui.rs.gov.br"}), frozenset({"ijui"}),
    )


def _avaliar(lhr, item, cfg, *, rc=0, expirou=False, pacote_ok=True, suspensao_s=0):
    return execucao.avaliar(
        lhr, ProcessoResultado(rc, "", "diagnóstico", expirou), item, cfg,
        pacote_ok=pacote_ok, suspensao_s=suspensao_s,
    )


def test_item_imutavel(item):
    assert item.id_execucao == "piloto_4310207_r1_t2"
    with pytest.raises(FrozenInstanceError):
        item.rodada = 2


def test_timeout(lhr, item, cfg):
    assert _avaliar(lhr, item, cfg, expirou=True).codigo_erro == "TIMEOUT"


def test_exit_1_sem_lhr(item, cfg):
    avaliacao = _avaliar(None, item, cfg, rc=1)
    assert (avaliacao.status, avaliacao.codigo_erro) == ("falha", "EXIT_1")


@pytest.mark.parametrize(("mensagem", "codigo"), [
    ("Status code: 429", "HTTP_429"),
    ("Status code: 503", "HTTP_503"),
    ("Navegação falhou", "ERRO_REDE"),
], ids=["http_429", "http_503", "runtime_generico"])
def test_runtime_error(lhr, item, cfg, mensagem, codigo):
    lhr["runtimeError"] = {"code": "ERRO_REDE", "message": mensagem}
    avaliacao = _avaliar(lhr, item, cfg, rc=1, pacote_ok=False)
    assert (avaliacao.status, avaliacao.codigo_erro) == ("falha", codigo)
    assert avaliacao.mensagem_erro == mensagem


def test_lhr_valido_rc1(lhr, item, cfg):
    avaliacao = _avaliar(lhr, item, cfg, rc=1)
    assert (avaliacao.status, avaliacao.codigo_erro) == ("falha", "EXIT_1")


def test_score_nulo(lhr, item, cfg):
    lhr["categories"]["accessibility"]["score"] = None
    assert _avaliar(lhr, item, cfg, pacote_ok=False).codigo_erro == "SCORE_NULO"


def test_pacote_invalido(lhr, item, cfg):
    lhr["audits"]["tcc-contagem-dom"] = {"scoreDisplayMode": "error"}
    avaliacao = _avaliar(lhr, item, cfg, pacote_ok=False)
    assert (avaliacao.status, avaliacao.codigo_erro) == ("falha", "PACOTE_INVALIDO")
    linha = execucao.linha_manifesto(item, avaliacao, lhr, {}, {}, {}, cfg)
    assert linha["conta_tentativa"] == 1
    assert linha["cobertura_ok"] == 0


def test_host_divergente(lhr, item, cfg):
    lhr["finalDisplayedUrl"] = "https://outro.rs.gov.br/"
    avaliacao = _avaliar(lhr, item, cfg)
    assert (avaliacao.status, avaliacao.motivo) == ("divergente", "host_divergente")


def test_bloqueio(lhr, item, cfg):
    lhr["audits"]["tcc-contagem-dom"]["details"]["antes"]["titulo"] = "Just a moment..."
    avaliacao = _avaliar(lhr, item, cfg)
    assert (avaliacao.status, avaliacao.motivo) == ("divergente", "bloqueio")


def test_sucesso(lhr, item, cfg):
    lhr["categories"]["accessibility"]["score"] = 0
    avaliacao = _avaliar(lhr, item, cfg)
    assert (avaliacao.status, avaliacao.codigo_erro) == ("sucesso", "")
    assert avaliacao.titulo_capturado == "Prefeitura de Ijuí"


def test_titulo_mudou(lhr, item, cfg):
    assert not _avaliar(lhr, replace(item, titulo_descoberta=" PREFEITURA DE IJUI "), cfg).titulo_mudou
    assert not _avaliar(lhr, replace(item, titulo_descoberta=""), cfg).titulo_mudou
    avaliacao = _avaliar(lhr, replace(item, titulo_descoberta="Portal municipal"), cfg)
    assert avaliacao.titulo_mudou
    assert avaliacao.status == "sucesso"


@pytest.mark.parametrize("expirou", [False, True])
def test_suspensao_por_cima_de_tudo(lhr, item, cfg, expirou):
    avaliacao = _avaliar(lhr, item, cfg, expirou=expirou, suspensao_s=10)
    assert (avaliacao.status, avaliacao.codigo_erro) == ("falha", "SUSPENSAO")
    linha = execucao.linha_manifesto(item, avaliacao, lhr, {}, {}, {}, cfg)
    assert linha["conta_tentativa"] == 0


def test_suspensao_abaixo(lhr, item, cfg):
    assert _avaliar(lhr, item, cfg, suspensao_s=3).status == "sucesso"
    assert _avaliar(lhr, item, cfg, suspensao_s=cfg["coleta"]["limite_suspensao_s"]).status == "sucesso"


def test_segundos_suspenso():
    assert suspensao.segundos_suspenso((100_000, 90_000), (130_000, 110_000)) == 10.0
    assert suspensao.segundos_suspenso((100, 100), (200, 201)) == 0.0


def test_relogios():
    antes = suspensao.relogios()
    depois = suspensao.relogios()
    assert all(isinstance(valor, int) and valor >= 0 for valor in antes + depois)
    assert depois[0] >= antes[0]
    assert depois[1] >= antes[1]


def test_relogios_64_bits(monkeypatch):
    from types import SimpleNamespace

    def decorrido():
        return 2**40 + 5000

    def imparcial(ponteiro):
        ponteiro._obj.value = (2**40 + 3000) * 10_000
        return 1

    kernel = SimpleNamespace(GetTickCount64=decorrido, QueryUnbiasedInterruptTime=imparcial)
    monkeypatch.setattr(suspensao.ctypes, "WinDLL", lambda *args, **kwargs: kernel)
    assert suspensao.relogios() == (2**40 + 5000, 2**40 + 3000)
    assert kernel.GetTickCount64.restype is suspensao.ctypes.c_ulonglong


def test_relogio_indisponivel(monkeypatch):
    from types import SimpleNamespace

    def decorrido():
        return 100

    def imparcial(ponteiro):
        return 0

    kernel = SimpleNamespace(GetTickCount64=decorrido, QueryUnbiasedInterruptTime=imparcial)
    monkeypatch.setattr(suspensao.ctypes, "WinDLL", lambda *args, **kwargs: kernel)
    with pytest.raises(OSError):
        suspensao.relogios()
