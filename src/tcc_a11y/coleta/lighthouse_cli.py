"""Execução isolada do Lighthouse e leitura dos artefatos brutos."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

import psutil

from tcc_a11y import ambiente


@dataclass
class ProcessoResultado:
    returncode: int | None
    stdout: str
    stderr: str
    expirou: bool


def arquivos_config() -> list[Path]:
    return [
        Path("lighthouse/config.mjs"),
        Path("lighthouse/contagem-dom-gatherer.mjs"),
        Path("lighthouse/contagem-dom-audit.mjs"),
    ]


def montar_comando(url: str, saida_json: Path, pasta_artefatos: Path, cfg: dict) -> list[str]:
    return [
        "node", "node_modules/lighthouse/cli/index.js", url,
        f"--config-path={arquivos_config()[0].as_posix()}",
        f"--output-path={saida_json}",
        f"--max-wait-for-load={cfg['coleta']['max_wait_for_load_ms']}",
        *cfg["lighthouse"]["flags"],
        "--chrome-flags=" + " ".join(cfg["lighthouse"]["chrome_flags"]),
        f"-GA={pasta_artefatos}",
    ]


def ambiente_processo(cfg: dict, pasta_tmp: Path) -> dict[str, str]:
    pasta_tmp.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["CHROME_PATH"] = str(ambiente.caminho_chrome(cfg).resolve())
    env["TEMP"] = env["TMP"] = str(pasta_tmp.resolve())
    env["TCC_PASTA_EXECUCAO"] = env["TEMP"]
    env["TCC_TEXTO_INICIO_CHARS"] = str(cfg["coleta"]["texto_inicio_chars"])
    return env


def _aguardar(proc: subprocess.Popen, timeout_s: float) -> tuple[str, str]:
    return proc.communicate(timeout=timeout_s)


def rodar(comando: list[str], timeout_s: float, env: dict[str, str]) -> ProcessoResultado:
    expirou = False
    erro_original = None
    with subprocess.Popen(
        comando, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        encoding="utf-8", errors="replace", shell=False,
    ) as proc:
        try:
            try:
                stdout, stderr = _aguardar(proc, timeout_s)
            except subprocess.TimeoutExpired:
                expirou = True
        except BaseException as erro:
            erro_original = erro
            raise
        finally:
            try:
                try:
                    if proc.poll() is None:
                        matar_arvore(proc.pid)
                finally:
                    pasta_execucao = _pasta_execucao_segura(env)
                    if pasta_execucao:
                        _matar_processos_temporarios(pasta_execucao)
            except BaseException as erro:
                if erro_original is None:
                    raise
                erro_original.add_note(f"Falha ao encerrar processos da execução: {erro}")
        if expirou:
            stdout, stderr = proc.communicate()
        return ProcessoResultado(None if expirou else proc.returncode, stdout, stderr, expirou)


def matar_arvore(pid: int) -> None:
    processos = []
    try:
        processo = psutil.Process(pid)
        processos.append(processo)
        processos.extend(processo.children(recursive=True))
    except psutil.NoSuchProcess:
        pass
    try:
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(pid)],
            capture_output=True, encoding="utf-8", errors="replace", check=False,
        )
    finally:
        _esperar_processos(processos)


def _esperar_processos(processos: list[psutil.Process]) -> None:
    if not processos:
        return
    _, vivos = psutil.wait_procs(processos, timeout=10)
    if not vivos:
        return
    for processo in vivos:
        try:
            processo.kill()
        except psutil.NoSuchProcess:
            pass
    _, vivos = psutil.wait_procs(vivos, timeout=5)
    if vivos:
        raise RuntimeError(f"Processos não encerrados: {[processo.pid for processo in vivos]}")


def _pasta_execucao_segura(env: dict[str, str]) -> str | None:
    marcador = env.get("TCC_PASTA_EXECUCAO")
    pasta_tmp = env.get("TEMP")
    if not marcador or not pasta_tmp:
        return None
    pasta = os.path.normcase(os.path.abspath(marcador))
    if pasta != os.path.normcase(os.path.abspath(pasta_tmp)):
        return None
    pasta_sistema = os.environ.get("TEMP")
    if pasta_sistema and pasta == os.path.normcase(os.path.abspath(pasta_sistema)):
        return None
    return marcador


def _matar_processos_temporarios(pasta_tmp: str | None) -> None:
    if not pasta_tmp:
        return
    pasta_absoluta = os.path.abspath(pasta_tmp)
    pasta = os.path.normcase(pasta_absoluta).rstrip(os.sep)
    try:
        relativa = os.path.normcase(os.path.relpath(pasta_absoluta))
    except ValueError:
        relativa = None
    if relativa is not None and (relativa == "." or relativa.startswith("..")):
        relativa = None
    processos = []
    for processo in psutil.process_iter(["cmdline"]):
        try:
            argumentos = [
                os.path.normcase(argumento).rstrip(os.sep)
                for argumento in processo.info["cmdline"] or []
            ]
            if any(
                pasta + os.sep in argumento or argumento == pasta
                or argumento.endswith("=" + pasta)
                or relativa is not None and (valor == relativa or valor.startswith(relativa + os.sep))
                for argumento in argumentos
                for valor in [
                    argumento.split("=", 1)[1]
                    if argumento.startswith("-") and "=" in argumento else argumento
                ]
            ):
                processos.append(processo)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    try:
        for processo in processos:
            try:
                processo.kill()
            except psutil.NoSuchProcess:
                pass
    finally:
        _esperar_processos(processos)


def apagar_com_retentativas(pasta: Path, tentativas: int = 5, espera_s: float = 2) -> bool:
    caminho = "\\\\?\\" + str(pasta.resolve()) if os.name == "nt" else str(pasta)
    for tentativa in range(tentativas):
        try:
            shutil.rmtree(caminho)
            break
        except OSError:
            if not pasta.exists():
                break
            if tentativa + 1 < tentativas:
                time.sleep(espera_s)
    return not pasta.exists()


def ler_artefatos(pasta_artefatos: Path) -> dict:
    def ler_json(nome: str, tipo: type, padrao):
        try:
            with (pasta_artefatos / nome).open(encoding="utf-8") as arquivo:
                valor = json.load(arquivo)
            return valor if isinstance(valor, tipo) else padrao
        except (OSError, ValueError):
            return padrao

    artifacts = ler_json("artifacts.json", dict, {})
    devtoolslog = ler_json("devtoolslog.json", list, None)
    return {"artifacts": artifacts, "devtoolslog": devtoolslog}
