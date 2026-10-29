"""Figuras da análise municipal, em PDF vetorial e PNG."""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

from matplotlib import pyplot as plt
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter
import numpy as np

from tcc_a11y.analise.tabelas_tex import numero


CORES_IMPACTO = {"critical": "#8c2d04", "serious": "#d94801",
                 "moderate": "#fd8d3c", "minor": "#fdd0a2"}
IMPACTOS = {"critical": "Crítico", "serious": "Sério", "moderate": "Moderado", "minor": "Menor"}
MEDIDAS = {"m1_nota": "M1 — Nota do Lighthouse", "m2_regras_wcag": "M2 — Regras WCAG violadas",
           "m3_densidade_wcag": "M3 — Ocorrências por 1.000 elementos"}


def gerar_figuras(
    pasta: Path, municipios: list[dict], regras: list[dict], criterios: list[dict],
    variaveis: dict, quintis: dict[str, int],
) -> list[Path]:
    destino = pasta / "figuras"
    destino.mkdir(parents=True, exist_ok=True)
    caminhos = []
    analisados = [m for m in municipios if m["categoria"] == "analisado"]

    def salvar(figura, nome, categorico=None):
        for eixo in figura.axes:
            for coordenada, eixo_numerico in (("x", eixo.xaxis), ("y", eixo.yaxis)):
                if categorico != coordenada:
                    eixo_numerico.set_major_formatter(FuncFormatter(
                        lambda v, _: numero(v, 2).rstrip("0").rstrip(",")))
        figura.tight_layout()
        try:
            for extensao in ("pdf", "png"):
                caminho = destino / f"{nome}.{extensao}"
                opcoes = {"metadata": {"CreationDate": None}} if extensao == "pdf" else {"dpi": 300}
                figura.savefig(caminho, **opcoes)
                caminhos.append(caminho)
        finally:
            plt.close(figura)

    fig, ax = plt.subplots(figsize=(7, 4.5))
    notas = np.sort([m["m1_nota"] for m in analisados if m["m1_nota"] is not None])
    if len(notas):
        ax.step(np.r_[notas[0], notas], np.r_[0, np.arange(1, len(notas) + 1) / len(notas)], where="post")
        ax.axvline(np.median(notas), color="#d94801", linestyle="--", label="Mediana")
        ax.legend()
    ax.set(xlabel=MEDIDAS["m1_nota"], ylabel="Proporção acumulada", ylim=(0, 1))
    salvar(fig, "f1_ecdf_nota")

    fig, ax = plt.subplots(figsize=(8, 6))
    maiores = sorted(regras, key=lambda r: (-r["pct_municipios"], r["regra"]))[:15]
    barras = ax.barh([r["regra"] for r in maiores], [r["pct_municipios"] for r in maiores],
                    color=[CORES_IMPACTO[r["impacto_predominante"]] for r in maiores])
    for barra, regra in zip(barras, maiores):
        if regra["classe"] != "wcag":
            barra.set_hatch("//")
    ax.invert_yaxis()
    ax.set(xlabel="Municípios com violação (%)", ylabel="Regra")
    ax.legend(handles=[Patch(facecolor=cor, label=IMPACTOS[i]) for i, cor in CORES_IMPACTO.items()]
              + [Patch(facecolor="white", hatch="//", label="boa prática (não WCAG)")],
              title="Impacto", loc="lower right")
    salvar(fig, "f2_regras", "y")

    fig, ax = plt.subplots(figsize=(10, 5))
    ordenados = sorted(criterios, key=lambda c: tuple(map(int, c["criterio"].split("."))))
    principios = list(dict.fromkeys(c["principio"] for c in ordenados))
    cores = dict(zip(principios, ("#2166ac", "#67a9cf", "#d6604d", "#b2182b")))
    ax.bar(range(len(ordenados)), [c["pct_municipios"] for c in ordenados],
           color=[cores[c["principio"]] for c in ordenados])
    ax.set_xticks(range(len(ordenados)), [c["criterio"] for c in ordenados], rotation=90)
    ax.set(xlabel="Critério WCAG", ylabel="Municípios com violação (%)")
    if principios:
        ax.legend(handles=[Patch(facecolor=cores[p], label=p) for p in principios], title="Princípio")
    salvar(fig, "f3_criterios", "x")

    populacao = variaveis["populacao"]
    presentes = [m for m in analisados if populacao.get(m["codigo_ibge"], 0) > 0]
    pares = sorted((populacao[m["codigo_ibge"]], m["codigo_ibge"], m["m1_nota"])
                   for m in presentes if m["m1_nota"] is not None)
    fig, ax = plt.subplots(figsize=(7, 4.5))
    x = np.log10([p[0] for p in pares])
    y = np.array([p[2] for p in pares])
    ax.scatter(x, y, alpha=0.5, s=16)
    if pares:
        decis = np.arange(len(pares)) * 10 // len(pares)
        grupos = [decis == d for d in sorted(set(decis))]
        ax.plot([np.median(x[g]) for g in grupos], [np.median(y[g]) for g in grupos],
                color="#d94801", marker="o", label="Medianas por decil")
        ax.legend()
    ax.set(xlabel="log10 da população residente (2022)", ylabel=MEDIDAS["m1_nota"])
    salvar(fig, "f4_populacao_nota")

    fig, eixos = plt.subplots(1, 3, figsize=(13, 4.5))
    for ax, (medida, titulo) in zip(eixos, MEDIDAS.items()):
        caixas = [[m[medida] for m in presentes if quintis.get(m["codigo_ibge"]) == q
                   and m[medida] is not None] for q in range(1, 6)]
        ax.boxplot(caixas, tick_labels=[str(q) for q in range(1, 6)])
        ax.set(xlabel="Quintil de população", ylabel=titulo)
    salvar(fig, "f5_quintis", "x")

    fig, ax = plt.subplots(figsize=(7, 4.5))
    pares = [(m["m3b_ocorrencias_wcag"], m["m3_densidade_wcag"]) for m in analisados
             if m["m3b_ocorrencias_wcag"] is not None and m["m3_densidade_wcag"] is not None]
    if pares:
        x, y = zip(*pares)
        ax.scatter(x, y, alpha=0.5, s=16)
    ax.set(xlabel="M3b — Ocorrências WCAG", ylabel=MEDIDAS["m3_densidade_wcag"])
    salvar(fig, "f6_bruto_densidade")
    return caminhos
