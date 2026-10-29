"""Proteção da limpeza de processos pela pasta exclusiva da execução."""

import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from tcc_a11y.coleta import lighthouse_cli


def test_mata_processo_por_caminho_relativo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    relativa = Path("data/raw/piloto/4310207/_trabalho/piloto_4310207_r1_t1")
    pasta = tmp_path / relativa
    pasta.mkdir(parents=True)
    argumentos = ["node", "node_modules/lighthouse/cli/index.js", "https://ijui.rs.gov.br/",
                  f"--output-path={relativa / 'lhr.json'}", f"-GA={relativa / 'artefatos'}"]
    alvo, vizinho, absoluto, alheio = [MagicMock() for _ in range(4)]
    alvo.info = {"cmdline": argumentos}
    vizinho.info = {"cmdline": [a.replace("piloto_4310207_r1_t1", "piloto_4310207_r1_t12")
                               for a in argumentos]}
    absoluto.info = {"cmdline": ["chrome.exe", f"--user-data-dir={pasta / 'tmp' / 'lighthouse.1'}"]}
    alheio.info = {"cmdline": ["node", "outro.js", "--output-path=lhr.json"]}
    monkeypatch.setattr(lighthouse_cli.psutil, "process_iter", lambda *args: [alvo, vizinho, absoluto, alheio])
    esperados = []
    monkeypatch.setattr(lighthouse_cli, "_esperar_processos", esperados.append)
    lighthouse_cli._matar_processos_temporarios(str(pasta.resolve()))
    alvo.kill.assert_called_once_with()
    absoluto.kill.assert_called_once_with()
    vizinho.kill.assert_not_called()
    alheio.kill.assert_not_called()
    assert esperados == [[alvo, absoluto]]


def test_apagar_some_no_meio_retenta(tmp_path, monkeypatch):
    pasta = tmp_path / "trabalho"
    pasta.mkdir()
    (pasta / "dados.txt").write_text("teste", encoding="utf-8")
    original = lighthouse_cli.shutil.rmtree
    chamadas = []
    esperas = []

    def apagar(caminho):
        chamadas.append(caminho)
        if len(chamadas) == 1:
            raise FileNotFoundError
        original(caminho)

    monkeypatch.setattr(lighthouse_cli.shutil, "rmtree", apagar)
    monkeypatch.setattr(lighthouse_cli.time, "sleep", esperas.append)
    assert lighthouse_cli.apagar_com_retentativas(pasta, tentativas=3, espera_s=0.5)
    assert len(chamadas) == 2
    assert esperas == [0.5]


def test_apagar_pasta_sumida_nao_espera(tmp_path, monkeypatch):
    pasta = tmp_path / "trabalho"
    pasta.mkdir()
    original = lighthouse_cli.shutil.rmtree
    chamadas = []
    esperas = []

    def apagar(caminho):
        chamadas.append(caminho)
        original(caminho)
        raise FileNotFoundError

    monkeypatch.setattr(lighthouse_cli.shutil, "rmtree", apagar)
    monkeypatch.setattr(lighthouse_cli.time, "sleep", esperas.append)
    assert lighthouse_cli.apagar_com_retentativas(pasta, tentativas=3, espera_s=0.5)
    assert len(chamadas) == 1
    assert esperas == []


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
