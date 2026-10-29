"""Associações municipais por Spearman e cenários de sensibilidade."""

from itertools import combinations
import math
from pathlib import Path
import warnings

import numpy as np
from scipy.stats import ConstantInputWarning, spearmanr

from tcc_a11y import util
from tcc_a11y.analise.medidas import Medidas
from tcc_a11y.fontes_municipais import carregar_idese, carregar_receitas
from tcc_a11y.populacao import carregar_populacao


COLUNAS_FAMILIA = [
    "variavel", "desfecho", "n", "rho", "ic_inf", "ic_sup", "p", "p_holm",
    "intensidade", "hipotese_principal",
]
DESFECHOS = ("m1_nota", "m2_regras_wcag", "m3_densidade_wcag")


def holm(pvalores: list[float]) -> list[float]:
    ajustados = [math.nan] * len(pvalores)
    ordem = sorted((i for i, p in enumerate(pvalores) if not math.isnan(p)),
                   key=lambda i: pvalores[i])
    acumulado = 0.0
    for j, i in enumerate(ordem):
        acumulado = max(acumulado, min(1.0, (len(pvalores) - j) * pvalores[i]))
        ajustados[i] = acumulado
    return ajustados


def classificar_rho(rho: float, limites: list[float]) -> str:
    for limite, classe in zip(limites, ("desprezivel", "fraca", "moderada")):
        if abs(rho) < limite:
            return classe
    return "forte"


def _pares_validos(x: list, y: list) -> tuple[np.ndarray, np.ndarray]:
    pares = [(a, b) for a, b in zip(x, y)
             if a is not None and b is not None and not math.isnan(a) and not math.isnan(b)]
    if not pares:
        return np.array([]), np.array([])
    a, b = zip(*pares)
    return np.asarray(a, dtype=float), np.asarray(b, dtype=float)


def _spearman(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    if len(x) < 2:
        return math.nan, math.nan
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ConstantInputWarning)
        resultado = spearmanr(x, y)
    return float(resultado.statistic), float(resultado.pvalue)


def spearman_bootstrap(
    x: list[float | None], y: list[float | None], semente: int, n_boot: int,
) -> dict:
    a, b = _pares_validos(x, y)
    n = len(a)
    rho, p = _spearman(a, b)
    rhos = []
    rng = np.random.default_rng(semente)
    if n >= 2:
        for _ in range(n_boot):
            indices = rng.integers(0, n, n)
            reamostrado, _ = _spearman(a[indices], b[indices])
            if not math.isnan(reamostrado):
                rhos.append(reamostrado)
    ic_inf, ic_sup = np.percentile(rhos, [2.5, 97.5]) if rhos else (math.nan, math.nan)
    return dict(n=n, rho=rho, p=p, ic_inf=float(ic_inf), ic_sup=float(ic_sup))


def variaveis_municipais(cfg: dict, raiz: Path = Path("data")) -> dict[str, dict[str, float]]:
    fontes = raiz / "fontes"
    populacao = carregar_populacao(cfg, fontes)
    idese = carregar_idese(cfg, fontes)
    receitas = carregar_receitas(cfg, fontes)
    receita_pc = {codigo: receita / populacao[codigo] for codigo, receita in receitas.items()
                  if receita is not None and codigo in populacao}
    return {"populacao": populacao, "idese": idese, "receita_pc": receita_pc}


def familia(municipios: list[dict], variaveis: dict, cfg: dict) -> list[dict]:
    analise = cfg["analise"]
    linhas = []
    for variavel, valores in variaveis.items():
        x = [valores.get(m["codigo_ibge"]) for m in municipios]
        for desfecho in DESFECHOS:
            resultado = spearman_bootstrap(
                x, [m[desfecho] for m in municipios], analise["semente"], analise["n_bootstrap"],
            )
            rho = resultado["rho"]
            linhas.append(dict(
                variavel=variavel, desfecho=desfecho, n=resultado["n"], rho=rho,
                ic_inf=resultado["ic_inf"], ic_sup=resultado["ic_sup"], p=resultado["p"],
                p_holm=None,
                intensidade=classificar_rho(rho, analise["limites_rho"]) if not math.isnan(rho) else None,
                hipotese_principal=variavel == "populacao" and desfecho == "m1_nota",
            ))
    for linha, ajustado in zip(linhas, holm([linha["p"] for linha in linhas])):
        linha["p_holm"] = ajustado
    return linhas


def cenarios(medidas: Medidas) -> dict[str, list[dict]]:
    principal = [dict(m) for m in medidas.municipios if m["categoria"] == "analisado"]
    return {
        "principal": principal,
        "a_com_sem_conteudo": [dict(m) for m in medidas.municipios
                               if m["categoria"] in ("analisado", "sem_conteudo")],
        "b_sem_iframe_dominante": [dict(m) for m in principal if not m["iframe_dominante"]],
        "c_m2_com_boa_pratica": [
            {**m, "m2_regras_wcag": m["m2_regras_wcag"] + m["m2b_regras_boa_pratica"]}
            for m in principal
        ],
        "d_sem_tls_invalido": [dict(m) for m in principal if not m["tls_invalido"]],
    }


def gravar_associacao(medidas, variaveis, cfg, pasta: Path) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    linhas = [dict(cenario=cenario, **linha)
              for cenario, municipios in cenarios(medidas).items()
              for linha in familia(municipios, variaveis, cfg)]
    util.escrever_csv(pasta / "spearman.csv", linhas, ["cenario", *COLUNAS_FAMILIA])
    codigos = sorted({codigo for valores in variaveis.values() for codigo in valores})
    correlacoes = []
    for variavel_a, variavel_b in combinations(variaveis, 2):
        x, y = _pares_validos([variaveis[variavel_a].get(c) for c in codigos],
                             [variaveis[variavel_b].get(c) for c in codigos])
        rho, _ = _spearman(x, y)
        correlacoes.append(dict(variavel_a=variavel_a, variavel_b=variavel_b, n=len(x), rho=rho))
    util.escrever_csv(pasta / "correlacao_variaveis.csv", correlacoes,
                      ["variavel_a", "variavel_b", "n", "rho"])
    util.escrever_csv(
        pasta / "variaveis_municipais.csv",
        [dict(codigo_ibge=c, **{v: valores.get(c) for v, valores in variaveis.items()}) for c in codigos],
        ["codigo_ibge", *variaveis],
    )
