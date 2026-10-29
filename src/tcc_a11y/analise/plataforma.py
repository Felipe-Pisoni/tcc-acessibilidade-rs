"""Comparação por plataforma e seleção da subamostra para inspeção manual."""

from pathlib import Path

import numpy as np

from tcc_a11y import util
from tcc_a11y.analise.medidas import Medidas


DESFECHOS = ("m1_nota", "m2_regras_wcag", "m3_densidade_wcag")
COLUNAS_COMPARACAO = [
    "medida", "n_grupo", "mediana_grupo", "q1_grupo", "q3_grupo",
    "n_demais", "mediana_demais", "q1_demais", "q3_demais",
    "diferenca_medianas", "ic_inf", "ic_sup",
]
COLUNAS_SIMILARIDADE = ["dentro", "entre", "diferenca", "p", "n_perm", "n_grupo", "n_fora"]
COLUNAS_SUBAMOSTRA = [
    "codigo_ibge", "nome", "url_coleta", "tercil", "m1_nota",
    "plataforma", "tradutor_libras", "semente_usada",
]


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    uniao = a | b
    return len(a & b) / len(uniao) if uniao else 1.0


def matriz_jaccard(conjuntos: list[frozenset[str]]) -> np.ndarray:
    regras = sorted(set().union(*conjuntos))
    colunas = {regra: i for i, regra in enumerate(regras)}
    binaria = np.zeros((len(conjuntos), len(regras)), dtype=np.int64)
    for i, conjunto in enumerate(conjuntos):
        for regra in conjunto:
            binaria[i, colunas[regra]] = 1
    intersecao = binaria @ binaria.T
    tamanhos = binaria.sum(axis=1)
    uniao = tamanhos[:, None] + tamanhos[None, :] - intersecao
    return np.divide(intersecao, uniao, out=np.ones(uniao.shape, dtype=float), where=uniao != 0)


def similaridade(matriz: np.ndarray, no_grupo: np.ndarray) -> tuple[float, float]:
    grupo = np.flatnonzero(no_grupo)
    fora = np.flatnonzero(~no_grupo)
    if len(grupo) < 2 or not len(fora):
        raise ValueError("Similaridade exige pelo menos dois municípios no grupo e um fora.")
    interna = matriz[np.ix_(grupo, grupo)]
    dentro = interna[np.triu_indices(len(grupo), k=1)].mean()
    entre = matriz[np.ix_(grupo, fora)].mean()
    return float(dentro), float(entre)


def teste_permutacao(matriz, no_grupo, semente: int, n_perm: int) -> dict:
    dentro, entre = similaridade(matriz, no_grupo)
    diferenca = dentro - entre
    rng = np.random.default_rng(semente)
    excedentes = 0
    for _ in range(n_perm):
        dentro_perm, entre_perm = similaridade(matriz, rng.permutation(no_grupo))
        excedentes += dentro_perm - entre_perm >= diferenca
    n_grupo = int(np.count_nonzero(no_grupo))
    return dict(dentro=dentro, entre=entre, diferenca=diferenca,
                p=(1 + excedentes) / (1 + n_perm), n_perm=n_perm,
                n_grupo=n_grupo, n_fora=len(no_grupo) - n_grupo)


def comparar_medidas(municipios: list[dict], plataforma: str, cfg: dict) -> list[dict]:
    analise = cfg["analise"]
    municipios = [m for m in municipios if m["categoria"] == "analisado"]
    rng = np.random.default_rng(analise["semente"])
    linhas = []
    for medida in DESFECHOS:
        grupo = np.asarray([m[medida] for m in municipios
                            if m["plataforma"] == plataforma and m[medida] is not None], dtype=float)
        demais = np.asarray([m[medida] for m in municipios
                             if m["plataforma"] != plataforma and m[medida] is not None], dtype=float)
        linha = dict.fromkeys(COLUNAS_COMPARACAO)
        linha.update(medida=medida, n_grupo=len(grupo), n_demais=len(demais))
        for rotulo, valores in (("grupo", grupo), ("demais", demais)):
            if len(valores):
                quantis = np.percentile(valores, [50, 25, 75], method="linear")
                linha.update(zip((f"{q}_{rotulo}" for q in ("mediana", "q1", "q3")),
                                 map(float, quantis)))
        if len(grupo) and len(demais):
            linha["diferenca_medianas"] = linha["mediana_grupo"] - linha["mediana_demais"]
            diferencas = [
                np.median(rng.choice(grupo, len(grupo), replace=True))
                - np.median(rng.choice(demais, len(demais), replace=True))
                for _ in range(analise["n_bootstrap"])
            ]
            if diferencas:
                linha["ic_inf"], linha["ic_sup"] = map(float, np.percentile(diferencas, [2.5, 97.5]))
        linhas.append(linha)
    return linhas


def selecionar_subamostra(municipios: list[dict], portais: dict[str, str], cfg: dict) -> list[dict]:
    analise = cfg["analise"]
    municipios = sorted((m for m in municipios if m["categoria"] == "analisado"),
                        key=lambda m: (m["m1_nota"], m["codigo_ibge"]))
    quantidade = analise["subamostra_manual"]
    if quantidade <= 0 or quantidade % 3:
        raise ValueError("A subamostra manual deve ter tamanho positivo e divisível por três.")
    tercis = [[], [], []]
    for i, municipio in enumerate(municipios):
        tercis[i * 3 // len(municipios)].append(municipio)
    por_tercil = quantidade // 3
    if any(len(tercil) < por_tercil for tercil in tercis):
        raise ValueError("Municípios insuficientes para sortear a subamostra por tercil.")
    for k in range(101):
        semente = analise["semente"] + k
        rng = np.random.default_rng(semente)
        linhas = []
        for tercil, candidatos in enumerate(tercis, start=1):
            for indice in rng.choice(len(candidatos), por_tercil, replace=False):
                m = candidatos[indice]
                linhas.append(dict(
                    codigo_ibge=m["codigo_ibge"], nome=m["nome"],
                    url_coleta=portais[m["codigo_ibge"]], tercil=tercil, m1_nota=m["m1_nota"],
                    plataforma=m["plataforma"], tradutor_libras=m["tradutor_libras"],
                    semente_usada=semente,
                ))
        if (sum(l["plataforma"] == "atende.net" for l in linhas) >= 2
                and sum(l["tradutor_libras"] == 1 for l in linhas) >= 2):
            return sorted(linhas, key=lambda l: l["codigo_ibge"])
    raise ValueError("Nenhum sorteio satisfez os mínimos de plataforma e VLibras nas 101 sementes.")


def gravar_plataforma(medidas: Medidas, cfg: dict, portais: dict[str, str], pasta: Path) -> None:
    municipios = [m for m in medidas.municipios if m["categoria"] == "analisado"]
    por_codigo = {m["codigo_ibge"]: set() for m in municipios}
    for regra in medidas.regras:
        if regra["codigo_ibge"] in por_codigo and regra["classe"] != "sem_mapeamento":
            por_codigo[regra["codigo_ibge"]].add(regra["regra"])
    matriz = matriz_jaccard([frozenset(por_codigo[m["codigo_ibge"]]) for m in municipios])
    no_grupo = np.array([m["plataforma"] == "atende.net" for m in municipios], dtype=bool)
    analise = cfg["analise"]
    resultado = teste_permutacao(matriz, no_grupo, analise["semente"], analise["n_permutacoes"])
    comparacao = comparar_medidas(municipios, "atende.net", cfg)
    subamostra = selecionar_subamostra(municipios, portais, cfg)
    pasta.mkdir(parents=True, exist_ok=True)
    util.escrever_csv(pasta / "plataforma.csv", comparacao, COLUNAS_COMPARACAO)
    util.escrever_csv(pasta / "plataforma_similaridade.csv", [resultado], COLUNAS_SIMILARIDADE)
    util.escrever_csv(pasta / "subamostra_manual.csv", subamostra, COLUNAS_SUBAMOSTRA)
