"""Interface de linha de comando do pipeline."""

import argparse
import os
import subprocess

from tcc_a11y.ambiente import AmbienteDivergente, caminho_chrome, conferir_versoes
from tcc_a11y.config import ConfigInvalida, carregar_config


def main() -> None:
    parser = argparse.ArgumentParser(description="Coleta de acessibilidade dos portais municipais do RS")
    subcomandos = parser.add_subparsers(dest="subcomando", required=True)
    ambiente = subcomandos.add_parser("ambiente", help="Preparar e conferir ferramentas")
    ambiente.add_argument("--instalar-chrome", action="store_true", help="Instalar o Chrome configurado")
    ambiente.add_argument("--conferir", action="store_true", help="Conferir versões instaladas")
    argumentos = parser.parse_args()
    try:
        cfg = carregar_config()
        if argumentos.instalar_chrome:
            versao = cfg["lighthouse"]["chrome_versao"]
            if not versao:
                raise AmbienteDivergente("lighthouse.chrome_versao está vazio")
            try:
                chrome = caminho_chrome(cfg)
            except AmbienteDivergente:
                subprocess.run([
                    "npx.cmd" if os.name == "nt" else "npx", "@puppeteer/browsers",
                    "install", f"chrome@{versao}", "--path", ".cache/chrome",
                ], check=True)
                chrome = caminho_chrome(cfg)
            print(f"Chrome disponível: {chrome}")
        if argumentos.conferir:
            for nome, versao in conferir_versoes(cfg).items():
                print(f"{nome}: {versao}")
        if not argumentos.instalar_chrome and not argumentos.conferir:
            ambiente.print_help()
    except (ConfigInvalida, AmbienteDivergente, OSError, subprocess.CalledProcessError) as erro:
        parser.exit(1, f"Erro: {erro}\n")


if __name__ == "__main__":
    main()
