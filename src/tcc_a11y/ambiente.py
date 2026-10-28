"""Localização e conferência das ferramentas de coleta."""

import json
from pathlib import Path
import subprocess


class AmbienteDivergente(Exception):
    """As ferramentas instaladas divergem da configuração."""


def caminho_chrome(cfg: dict) -> Path:
    versao = cfg["lighthouse"]["chrome_versao"]
    caminho = Path(".cache/chrome/chrome") / f"win64-{versao}" / "chrome-win64/chrome.exe"
    if not versao or not caminho.is_file():
        raise AmbienteDivergente(f"Chrome configurado não instalado: {versao!r}")
    return caminho


def versoes_instaladas(cfg: dict) -> dict[str, str]:
    versoes = {}
    for chave, pacote in (("lighthouse", "lighthouse"), ("axe", "axe-core")):
        with (Path("node_modules") / pacote / "package.json").open(encoding="utf-8") as arquivo:
            versoes[chave] = json.load(arquivo)["version"]
    try:
        chrome = caminho_chrome(cfg)
    except AmbienteDivergente:
        instalados = sorted(Path(".cache/chrome/chrome").glob("win64-*/chrome-win64/chrome.exe"))
        if len(instalados) != 1:
            raise AmbienteDivergente("Não foi possível identificar uma instalação única do Chrome")
        chrome = instalados[0]
    versoes["chrome"] = chrome.parent.parent.name.removeprefix("win64-")
    resultado = subprocess.run(
        ["node", "--version"], check=True, capture_output=True, encoding="utf-8"
    )
    versoes["node"] = resultado.stdout.strip().removeprefix("v")
    return versoes


def conferir_versoes(cfg: dict) -> dict[str, str]:
    esperadas = cfg["lighthouse"]
    if not esperadas["chrome_versao"]:
        raise AmbienteDivergente("lighthouse.chrome_versao está vazio")
    versoes = versoes_instaladas(cfg)
    for chave, esperado in (("lighthouse", esperadas["versao"]), ("chrome", esperadas["chrome_versao"])):
        if versoes[chave] != esperado:
            raise AmbienteDivergente(
                f"Versão divergente de {chave}: instalada {versoes[chave]}, esperada {esperado}"
            )
    return versoes
