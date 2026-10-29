"""Tabelas descritivas das violações e das medidas municipais."""

from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import numpy as np
from scipy.stats import spearmanr

from tcc_a11y import util
from tcc_a11y.analise.medidas import Medidas, ORDEM_IMPACTO


PRINCIPIOS = {"1": "Perceptível", "2": "Operável", "3": "Compreensível", "4": "Robusto"}
MEDIDAS_RESUMO = (
    "m1_nota", "m2_regras_wcag", "m2b_regras_boa_pratica",
    "m3b_ocorrencias_wcag", "m3_densidade_wcag",
)
COLUNAS_REGRAS = [
    "regra", "classe", "criterios", "nivel", "versao_wcag", "impacto_predominante",
    "n_municipios", "pct_municipios", "nos_soma", "nos_mediana",
]
COLUNAS_CRITERIOS = [
    "criterio", "principio", "nivel", "versao_wcag", "observacao", "regras",
    "n_municipios", "pct_municipios",
]
COLUNAS_PRINCIPIOS = ["principio", "n_municipios", "pct_municipios", "n_criterios_violados"]
COLUNAS_IMPACTOS = ["impacto", "n_municipios", "pct_municipios", "n_regras", "nos_soma"]
COLUNAS_INCOMPLETAS = ["regra", "n_municipios", "pct_municipios"]
COLUNAS_RESUMO = [
    "medida", "n", "minimo", "p10", "q1", "mediana", "q3", "p90", "maximo", "media", "dp", "n_zero",
]
COLUNAS_COMPARACAO = ["par", "n", "rho"]
COLUNAS_GRUPOS = ["grupo", "valor", "n", "mediana_m1", "mediana_m2", "mediana_m3"]


def _analisados(medidas: Medidas) -> list[dict]:
    return [m for m in medidas.municipios if m["categoria"] == "analisado"]


def _filtrar(linhas: list[dict], municipios: list[dict]) -> list[dict]:
    codigos = {m["codigo_ibge"] for m in municipios}
    return [linha for linha in linhas if linha["codigo_ibge"] in codigos]


def _percentual(n: int, total: int) -> float | None:
    return round(100 * n / total, 1) if total else None


def _distintos(linhas: list[dict], campo: str) -> str:
    return "; ".join(sorted({l[campo] for l in linhas if l[campo]}))


def _mediana(valores: list) -> float | None:
    presentes = [v for v in valores if v is not None]
    return float(median(presentes)) if presentes else None


def tabela_regras(medidas: Medidas, mapeamento: dict) -> list[dict]:
    municipios = _analisados(medidas)
    por_regra = defaultdict(list)
    for linha in _filtrar(medidas.regras, municipios):
        por_regra[linha["regra"]].append(linha)
    resultado = []
    for regra, linhas in por_regra.items():
        correspondencias = mapeamento.get(regra, [])
        impactos = Counter(l["impacto"] for l in linhas)
        predominante = min(impactos, key=lambda i: (-impactos[i], ORDEM_IMPACTO.index(i)))
        n = len({l["codigo_ibge"] for l in linhas})
        resultado.append(dict(
            regra=regra, classe=linhas[0]["classe"],
            criterios=_distintos(correspondencias, "criterio"),
            nivel=_distintos(correspondencias, "nivel"),
            versao_wcag=_distintos(correspondencias, "versao_wcag"),
            impacto_predominante=predominante, n_municipios=n,
            pct_municipios=_percentual(n, len(municipios)),
            nos_soma=sum(l["n_nos"] for l in linhas),
            nos_mediana=_mediana([l["n_nos"] for l in linhas]),
        ))
    return sorted(resultado, key=lambda l: (-l["n_municipios"], l["regra"]))


def _agrupar_criterios(medidas: Medidas, mapeamento: dict) -> dict:
    criterios = {}
    for regra in _filtrar(medidas.regras, _analisados(medidas)):
        if regra["classe"] != "wcag":
            continue
        for linha in mapeamento.get(regra["regra"], []):
            if linha["classe"] != "wcag" or not linha["criterio"]:
                continue
            grupo = criterios.setdefault(linha["criterio"], dict(
                municipios=set(), regras=set(), correspondencias=[]))
            grupo["municipios"].add(regra["codigo_ibge"])
            grupo["regras"].add(regra["regra"])
            grupo["correspondencias"].append(linha)
    return criterios


def tabela_criterios(medidas: Medidas, mapeamento: dict) -> list[dict]:
    total = len(_analisados(medidas))
    resultado = []
    for criterio, grupo in _agrupar_criterios(medidas, mapeamento).items():
        versao = _distintos(grupo["correspondencias"], "versao_wcag")
        observacao = ""
        if criterio == "4.1.1":
            observacao = "obsoleto na WCAG 2.2"
        elif versao == "2.2":
            observacao = "novo na WCAG 2.2"
        n = len(grupo["municipios"])
        resultado.append(dict(
            criterio=criterio, principio=PRINCIPIOS[criterio[0]],
            nivel=_distintos(grupo["correspondencias"], "nivel"), versao_wcag=versao,
            observacao=observacao, regras="; ".join(sorted(grupo["regras"])),
            n_municipios=n, pct_municipios=_percentual(n, total),
        ))
    return sorted(resultado, key=lambda l: (-l["n_municipios"], l["criterio"]))


def tabela_principios(medidas: Medidas, mapeamento: dict) -> list[dict]:
    criterios = _agrupar_criterios(medidas, mapeamento)
    total = len(_analisados(medidas))
    resultado = []
    for digito, principio in PRINCIPIOS.items():
        grupos = [grupo for criterio, grupo in criterios.items() if criterio[0] == digito]
        codigos = set().union(*(g["municipios"] for g in grupos))
        resultado.append(dict(principio=principio, n_municipios=len(codigos),
                              pct_municipios=_percentual(len(codigos), total),
                              n_criterios_violados=len(grupos)))
    return resultado


def tabela_impactos(medidas: Medidas) -> list[dict]:
    municipios = _analisados(medidas)
    regras = [r for r in _filtrar(medidas.regras, municipios) if r["classe"] == "wcag"]
    resultado = []
    for impacto in ORDEM_IMPACTO:
        linhas = [r for r in regras if r["impacto"] == impacto]
        n = len({r["codigo_ibge"] for r in linhas})
        resultado.append(dict(
            impacto=impacto, n_municipios=n, pct_municipios=_percentual(n, len(municipios)),
            n_regras=len({r["regra"] for r in linhas}), nos_soma=sum(r["n_nos"] for r in linhas),
        ))
    return resultado


def tabela_incompletas(medidas: Medidas) -> list[dict]:
    municipios = _analisados(medidas)
    por_regra = defaultdict(set)
    for linha in _filtrar(medidas.incompletas, municipios):
        por_regra[linha["regra"]].add(linha["codigo_ibge"])
    resultado = [dict(regra=regra, n_municipios=len(codigos),
                      pct_municipios=_percentual(len(codigos), len(municipios)))
                 for regra, codigos in por_regra.items()]
    return sorted(resultado, key=lambda l: (-l["n_municipios"], l["regra"]))


def resumo_medidas(medidas: Medidas) -> list[dict]:
    municipios = _analisados(medidas)
    resultado = []
    estatisticas = ["minimo", "p10", "q1", "mediana", "q3", "p90", "maximo"]
    for medida in MEDIDAS_RESUMO:
        valores = np.array([m[medida] for m in municipios if m[medida] is not None], dtype=float)
        linha = dict(medida=medida, n=len(valores), **dict.fromkeys(estatisticas),
                     media=None, dp=None, n_zero=int(np.count_nonzero(valores == 0)))
        if len(valores):
            quantis = np.percentile(valores, [0, 10, 25, 50, 75, 90, 100], method="linear")
            linha.update(zip(estatisticas, map(float, quantis)))
            linha["media"] = float(np.mean(valores))
        if len(valores) > 1:
            linha["dp"] = float(np.std(valores, ddof=1))
        resultado.append(linha)
    return resultado


def comparacao_bruto_densidade(medidas: Medidas) -> list[dict]:
    municipios = _analisados(medidas)
    resultado = []
    for par, campo_a, campo_b in (
        ("m3b×m3", "m3b_ocorrencias_wcag", "m3_densidade_wcag"),
        ("m3×dom_body", "m3_densidade_wcag", "dom_body"),
        ("m3b×dom_body", "m3b_ocorrencias_wcag", "dom_body"),
    ):
        pares = [(m[campo_a], m[campo_b]) for m in municipios
                 if m[campo_a] is not None and m[campo_b] is not None]
        rho = None
        if len(pares) > 1:
            valores_a, valores_b = zip(*pares)
            if len(set(valores_a)) > 1 and len(set(valores_b)) > 1:
                rho = float(spearmanr(valores_a, valores_b).statistic)
        resultado.append(dict(par=par, n=len(pares), rho=rho))
    return resultado


def tabela_grupos(medidas: Medidas) -> list[dict]:
    municipios = _analisados(medidas)
    resultado = []
    for grupo in ("tradutor_libras", "overlay"):
        for valor in (1, 0, "sem_indicio"):
            linhas = [m for m in municipios
                      if ("sem_indicio" if m[grupo] is None else m[grupo]) == valor]
            resultado.append(dict(
                grupo=grupo, valor=valor, n=len(linhas),
                mediana_m1=_mediana([m["m1_nota"] for m in linhas]),
                mediana_m2=_mediana([m["m2_regras_wcag"] for m in linhas]),
                mediana_m3=_mediana([m["m3_densidade_wcag"] for m in linhas]),
            ))
    return resultado


def gravar_descritiva(medidas: Medidas, mapeamento: dict, pasta: Path) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    tabelas = (
        ("regras.csv", tabela_regras(medidas, mapeamento), COLUNAS_REGRAS),
        ("criterios_wcag.csv", tabela_criterios(medidas, mapeamento), COLUNAS_CRITERIOS),
        ("principios.csv", tabela_principios(medidas, mapeamento), COLUNAS_PRINCIPIOS),
        ("impactos.csv", tabela_impactos(medidas), COLUNAS_IMPACTOS),
        ("incompletas.csv", tabela_incompletas(medidas), COLUNAS_INCOMPLETAS),
        ("resumo_medidas.csv", resumo_medidas(medidas), COLUNAS_RESUMO),
        ("bruto_densidade.csv", comparacao_bruto_densidade(medidas), COLUNAS_COMPARACAO),
        ("grupos_recursos.csv", tabela_grupos(medidas), COLUNAS_GRUPOS),
    )
    for nome, linhas, colunas in tabelas:
        util.escrever_csv(pasta / nome, linhas, colunas)
