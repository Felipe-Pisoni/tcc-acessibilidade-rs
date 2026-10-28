"""Proteção da limpeza de processos pela pasta exclusiva da execução."""

import os
from unittest.mock import MagicMock

import pytest

from tcc_a11y.coleta import lighthouse_cli


def test_apaga_caminho_longo(tmp_path):
    pasta = tmp_path / "trabalho"
    profunda = pasta
    while len(str(profunda)) <= 300:
        profunda /= "subpasta_com_nome_longo"
    caminho = "\\\\?\\" + str(profunda) if os.name == "nt" else str(profunda)
    os.makedirs(caminho)
    with open(os.path.join(caminho, "dados.txt"), "w", encoding="utf-8") as arquivo:
        arquivo.write("teste")
    assert lighthouse_cli.apagar_com_retentativas(pasta)
    assert not pasta.exists()


@pytest.fixture
def encerramento_simulado(monkeypatch):
    processo = MagicMock()
    processo.__enter__.return_value = processo
    processo.pid = 1234
    processo.poll.return_value = None
    interrupcao = KeyboardInterrupt("Interrupção de teste")
    processo.communicate.side_effect = interrupcao
    matar = MagicMock()
    rede = MagicMock()
    monkeypatch.setattr(lighthouse_cli.subprocess, "Popen", MagicMock(return_value=processo))
    monkeypatch.setattr(lighthouse_cli, "matar_arvore", matar)
    monkeypatch.setattr(lighthouse_cli, "_matar_processos_temporarios", rede)
    monkeypatch.setenv("TEMP", r"C:\temporarios_sistema")
    return interrupcao, matar, rede


def _interromper(env, encerramento_simulado):
    interrupcao, matar, rede = encerramento_simulado
    with pytest.raises(KeyboardInterrupt) as capturada:
        lighthouse_cli.rodar(["node"], 10, env)
    assert capturada.value is interrupcao
    matar.assert_called_once_with(1234)
    return rede


@pytest.mark.parametrize("marcador", [None, "", r"C:\outra_execucao"])
def test_rede_seguranca_exige_marcador(encerramento_simulado, marcador):
    env = {"TEMP": r"C:\execucao\temporarios"}
    if marcador is not None:
        env["TCC_PASTA_EXECUCAO"] = marcador
    rede = _interromper(env, encerramento_simulado)
    rede.assert_not_called()


@pytest.mark.parametrize("pasta", [r"C:\temporarios_sistema", "c:/TEMPORARIOS_SISTEMA/"])
def test_rede_seguranca_recusa_temp_do_sistema(encerramento_simulado, pasta):
    env = {"TEMP": pasta, "TCC_PASTA_EXECUCAO": pasta}
    rede = _interromper(env, encerramento_simulado)
    rede.assert_not_called()


def test_rede_seguranca_aceita_pasta_da_execucao(encerramento_simulado):
    pasta = r"C:\execucao\temporarios"
    env = {"TEMP": pasta, "TCC_PASTA_EXECUCAO": pasta}
    rede = _interromper(env, encerramento_simulado)
    rede.assert_called_once_with(pasta)
