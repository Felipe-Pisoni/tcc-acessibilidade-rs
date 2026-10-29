"""Interface de linha de comando do pipeline."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

from tcc_a11y.agregacao import agregar_arquivos
from tcc_a11y.analise.executar import executar_analise
from tcc_a11y.ambiente import AmbienteDivergente, caminho_chrome, conferir_versoes
from tcc_a11y.config import ConfigInvalida, carregar_config
from tcc_a11y.cobertura import CoberturaDivergente, gerar_esperadas, validar_cobertura
from tcc_a11y.coleta import orquestrador
from tcc_a11y.descoberta import executar
from tcc_a11y.extracao import extrair
from tcc_a11y.fontes_municipais import baixar_receitas
from tcc_a11y.indicios import gerar_indicios
from tcc_a11y.municipios import baixar_municipios, linhas_municipios
from tcc_a11y.mapeamento import gerar_mapeamentos
from tcc_a11y.piloto_selecao import candidatos_piloto, validar_piloto
from tcc_a11y.piloto_relatorio import gerar_relatorio
from tcc_a11y.populacao import carregar_populacao
from tcc_a11y.util import escrever_csv, ler_csv, ler_csv_pesquisador


def main() -> None:
    for fluxo in (sys.stdout, sys.stderr):
        if hasattr(fluxo, "reconfigure"):
            fluxo.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Coleta de acessibilidade dos portais municipais do RS")
    subcomandos = parser.add_subparsers(dest="subcomando", required=True)
    ambiente = subcomandos.add_parser("ambiente", help="Preparar e conferir ferramentas")
    ambiente.add_argument("--instalar-chrome", action="store_true", help="Instalar o Chrome configurado")
    ambiente.add_argument("--conferir", action="store_true", help="Conferir versões instaladas")
    subcomandos.add_parser("municipios", help="Baixar a lista de municípios do IBGE")
    subcomandos.add_parser("fontes-receita", help="Baixar receitas municipais do Siconfi")
    descoberta = subcomandos.add_parser("descobrir", help="Sondar candidatos a portais municipais")
    modos = descoberta.add_mutually_exclusive_group()
    modos.add_argument("--ressondar", action="store_true", help="Repetir sondagens inconclusivas elegíveis")
    modos.add_argument("--revisadas", action="store_true", help="Sondar URLs indicadas na revisão manual")
    modos.add_argument("--reavaliar", action="store_true", help="Reavaliar os HTMLs salvos sem rede")
    subcomandos.add_parser("portais", help="Regerar portais e a fila de revisão")
    subcomandos.add_parser("indicios", help="Extrair indícios do HTML e dos pacotes de coleta")
    subcomandos.add_parser("piloto-candidatos", help="Gerar candidatos elegíveis ao piloto")
    subcomandos.add_parser("piloto-validar", help="Validar a seleção manual do piloto")
    cobertura = subcomandos.add_parser("cobertura", help="Gerar ou validar a cobertura das regras")
    modos_cobertura = cobertura.add_mutually_exclusive_group(required=True)
    modos_cobertura.add_argument("--gerar", action="store_true")
    modos_cobertura.add_argument("--validar", action="store_true")
    subcomandos.add_parser("mapear", help="Gerar inventário de regras e mapeamento WCAG")
    coleta = subcomandos.add_parser("coletar", help="Coletar acessibilidade com retomada")
    fases = coleta.add_mutually_exclusive_group(required=True)
    fases.add_argument("--piloto", action="store_true")
    fases.add_argument("--censo", action="store_true")
    extracao = subcomandos.add_parser("extrair", help="Extrair tabelas dos relatórios brutos")
    extracao.add_argument("--fase", choices=("piloto", "censo"), required=True)
    agregacao = subcomandos.add_parser("agregar", help="Agregar tabelas de execuções e auditorias")
    agregacao.add_argument("--fase", choices=("piloto", "censo"), required=True)
    analise = subcomandos.add_parser("analisar", help="Gerar tabelas e figuras da análise municipal")
    analise.add_argument("--fase", choices=("piloto", "censo"), required=True)
    subcomandos.add_parser("piloto-relatorio", help="Gerar relatório e recomendação do piloto")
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
        if argumentos.subcomando == "analisar":
            print(executar_analise(argumentos.fase, cfg))
            return
        if argumentos.subcomando == "fontes-receita":
            raiz = Path("data")
            codigos = [linha["codigo_ibge"] for linha in ler_csv(raiz / "municipios.csv")]
            print(f"Receitas gravadas: {baixar_receitas(cfg, codigos, raiz / 'fontes')}")
            return
        if argumentos.subcomando == "agregar":
            totais = agregar_arquivos(argumentos.fase, cfg)
            print(f"Municípios agregados: {totais['municipios']}; auditorias agregadas: {totais['auditorias']}")
            print(f"Municípios insuficientes: {', '.join(totais['insuficientes'])}")
            return
        if argumentos.subcomando == "piloto-relatorio":
            print(f"Relatório gravado: {gerar_relatorio(cfg)}")
            return
        if argumentos.subcomando == "extrair":
            totais = extrair(argumentos.fase, cfg)
            print(f"Execuções gravadas: {totais['execucoes']}; auditorias gravadas: {totais['auditorias']}")
            return
        if argumentos.subcomando == "coletar":
            fase = "piloto" if argumentos.piloto else "censo"
            totais = orquestrador.coletar(fase, cfg)
            print(f"Sucesso: {totais['sucesso']}; falha: {totais['falha']}; divergente: {totais['divergente']}")
            print(f"Pendentes: {', '.join(totais['pendentes'])}; abaixo de R: {', '.join(totais['abaixo_de_R'])}")
            return
        if argumentos.subcomando == "cobertura":
            if argumentos.gerar:
                esperado = gerar_esperadas(cfg)
                print(f"Regras esperadas gravadas: {len(esperado['executadas'])}")
            else:
                validar_cobertura(cfg)
                print("Cobertura válida")
            return
        if argumentos.subcomando == "mapear":
            mapeamentos = gerar_mapeamentos(cfg)
            print(f"Regras mapeadas: {len(mapeamentos['cobertura_regras'])}")
            return
        if argumentos.subcomando == "descobrir":
            modo = "reavaliar" if argumentos.reavaliar else "ressondar" if argumentos.ressondar else "revisadas" if argumentos.revisadas else "inicial"
            totais = executar.descobrir(cfg, modo=modo)
            print(f"Municípios sondados: {totais['municipios']}; linhas gravadas: {totais['linhas']}")
            return
        if argumentos.subcomando == "portais":
            portais = executar.atualizar_portais(cfg)
            print(f"Portais gravados: {len(portais)}")
            return
        if argumentos.subcomando in ("indicios", "piloto-candidatos", "piloto-validar"):
            raiz = Path("data")
            portais = ler_csv(raiz / "portais.csv")
            if argumentos.subcomando in ("indicios", "piloto-candidatos"):
                indicios = gerar_indicios(cfg, raiz)
                por_codigo = {portal["codigo_ibge"]: portal for portal in portais}
                for linha in indicios:
                    if linha["fonte_html"] == "ausente":
                        codigo = linha["codigo_ibge"]
                        print(f"HTML ausente: {codigo} — {por_codigo[codigo]['nome']}")
                if argumentos.subcomando == "indicios":
                    print(f"Indícios gravados: {len(indicios)}")
                    return
            populacao = carregar_populacao(cfg, raiz / "fontes")
            if argumentos.subcomando == "piloto-candidatos":
                candidatos = candidatos_piloto(portais, populacao, indicios, raiz)
                print(f"Candidatos gravados: {len(candidatos)}")
                return
            erros = validar_piloto(ler_csv_pesquisador(raiz / "piloto.csv", ["codigo_ibge"]), portais, populacao, cfg)
            if erros:
                parser.exit(1, "\n".join(erros) + "\n")
            print("Piloto válido")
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
    except (ConfigInvalida, AmbienteDivergente, CoberturaDivergente, ValueError, OSError, subprocess.CalledProcessError) as erro:
        parser.exit(1, f"Erro: {erro}\n")


if __name__ == "__main__":
    main()
