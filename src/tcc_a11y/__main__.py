"""Interface de linha de comando do pipeline."""

import argparse
import os
import subprocess
from pathlib import Path

from tcc_a11y.ambiente import AmbienteDivergente, caminho_chrome, conferir_versoes
from tcc_a11y.config import ConfigInvalida, carregar_config
from tcc_a11y.descoberta import executar
from tcc_a11y.municipios import baixar_municipios, linhas_municipios
from tcc_a11y.util import escrever_csv


def main() -> None:
    parser = argparse.ArgumentParser(description="Coleta de acessibilidade dos portais municipais do RS")
    subcomandos = parser.add_subparsers(dest="subcomando", required=True)
    ambiente = subcomandos.add_parser("ambiente", help="Preparar e conferir ferramentas")
    ambiente.add_argument("--instalar-chrome", action="store_true", help="Instalar o Chrome configurado")
    ambiente.add_argument("--conferir", action="store_true", help="Conferir versões instaladas")
    subcomandos.add_parser("municipios", help="Baixar a lista de municípios do IBGE")
    descoberta = subcomandos.add_parser("descobrir", help="Sondar candidatos a portais municipais")
    modos = descoberta.add_mutually_exclusive_group()
    modos.add_argument("--ressondar", action="store_true", help="Repetir sondagens inconclusivas elegíveis")
    modos.add_argument("--revisadas", action="store_true", help="Sondar URLs indicadas na revisão manual")
    subcomandos.add_parser("portais", help="Regerar portais e a fila de revisão")
    argumentos = parser.parse_args()
    try:
        if argumentos.subcomando == "municipios":
            dados = baixar_municipios(Path("data/fontes"))
            linhas = linhas_municipios(dados)
            escrever_csv(
                Path("data/municipios.csv"), linhas,
                ["codigo_ibge", "nome", "nome_normalizado"],
            )
            print(f"Municípios gravados: {len(linhas)}")
            return
        cfg = carregar_config()
        if argumentos.subcomando == "descobrir":
            modo = "ressondar" if argumentos.ressondar else "revisadas" if argumentos.revisadas else "inicial"
            totais = executar.descobrir(cfg, modo=modo)
            print(f"Municípios sondados: {totais['municipios']}; linhas gravadas: {totais['linhas']}")
            return
        if argumentos.subcomando == "portais":
            portais = executar.atualizar_portais(cfg)
            print(f"Portais gravados: {len(portais)}")
            return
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
