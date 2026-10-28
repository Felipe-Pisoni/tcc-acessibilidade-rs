"""Enumeração disjunta e aritmética exata da decisão de repetições."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
from statistics import median

from tcc_a11y.agregacao import _resultado, agregar, selecionar_execucoes


@dataclass
class ResultadoR:
    R: int
    concordancia: Fraction
    diferenca: Fraction
    passou: bool
    n_pares: int
    n_comparacoes_por_par: int
    concordancia_todos_pares: Fraction


@dataclass
class Decisao:
    R_censo: int
    resultados: list[ResultadoR]
    elegiveis: list[str]
    excluidos: list[str]
    motivo: str


def diferenca(med_t: Fraction | int | float | None,
              med_c: Fraction | int | float | None, piso: Fraction | int) -> Fraction:
    if med_t is None or med_c is None:
        return Fraction(int(med_t is not None or med_c is not None))
    t, c, base = Fraction(med_t), Fraction(med_c), Fraction(piso)
    return abs(t - c) / max(t, c, base)


def criterio_passa(concordancia: Fraction, diferenca: Fraction, cfg: dict) -> bool:
    return (concordancia >= Fraction(str(cfg["estabilidade"]["concordancia_min"]))
            and diferenca <= Fraction(str(cfg["estabilidade"]["dif_rel_elementos_max"])))


def _comparacoes(R: int):
    for controle in combinations(range(10), 5):
        restante = tuple(indice for indice in range(10) if indice not in controle)
        for teste in combinations(restante, R):
            yield teste, controle


def _resumo(resultados: list[tuple[str, int | None]], indices: tuple[int, ...]) -> tuple[str, Fraction | None]:
    parcial = [resultados[indice] for indice in indices]
    agregado = agregar(parcial)
    elementos = [Fraction(0 if status == "pass" else n) for status, n in parcial if status in ("pass", "fail")]
    return agregado.status, median(elementos) if elementos else None


def decidir_repeticoes(auditorias: list[dict], execucoes: list[dict], cfg: dict) -> Decisao:
    selecionadas = selecionar_execucoes(execucoes, cfg["piloto"]["repeticoes"])
    elegiveis = [codigo for codigo, ids in selecionadas.items() if len(ids) == 10]
    excluidos = [codigo for codigo in selecionadas if codigo not in elegiveis]
    permitidas = {codigo: set(selecionadas[codigo]) for codigo in elegiveis}
    pares = defaultdict(dict)
    for linha in auditorias:
        codigo = linha["codigo_ibge"]
        if linha["id_execucao"] in permitidas.get(codigo, set()):
            pares[codigo, linha["auditoria"]][linha["id_execucao"]] = _resultado(linha)
    comparacoes = {R: tuple(_comparacoes(R)) for R in (3, 5)}
    iguais = {R: 0 for R in comparacoes}
    iguais_todos = {R: 0 for R in comparacoes}
    medias_d = {R: [] for R in comparacoes}
    piso = 1 / Fraction(str(cfg["estabilidade"]["dif_rel_elementos_max"]))
    # Os pares considerados são fixados nas dez execuções, antes das partições.
    for (codigo, _), por_id in sorted(pares.items()):
        resultados = [por_id[identificador] for identificador in selecionadas[codigo]]
        considerado = any(status == "fail" for status, _ in resultados)
        resumos = {indices: _resumo(resultados, indices)
                   for tamanho in (3, 5) for indices in combinations(range(10), tamanho)}
        for R, particoes in comparacoes.items():
            # Agrupar resultados idênticos preserva o peso de cada comparação.
            contagens = Counter((resumos[t], resumos[c]) for t, c in particoes)
            concordantes = sum(n for ((status_t, _), (status_c, _)), n in contagens.items()
                               if status_t == status_c)
            iguais_todos[R] += concordantes
            if considerado:
                iguais[R] += concordantes
                soma = sum((n * diferenca(t, c, piso) for ((_, t), (_, c)), n in contagens.items()), Fraction(0))
                medias_d[R].append(soma / len(particoes))
    resultados_r = []
    for R, particoes in comparacoes.items():
        n_pares = len(medias_d[R])
        concordancia = Fraction(iguais[R], n_pares * len(particoes)) if n_pares else Fraction(0)
        distancia = median(medias_d[R]) if n_pares else Fraction(0)
        todos = Fraction(iguais_todos[R], len(pares) * len(particoes)) if pares else Fraction(0)
        resultados_r.append(ResultadoR(R, concordancia, distancia,
                                       bool(n_pares) and criterio_passa(concordancia, distancia, cfg),
                                       n_pares, len(particoes), todos))
    if len(elegiveis) < cfg["piloto"]["municipios_minimos_regra"]:
        return Decisao(10, resultados_r, elegiveis, excluidos, "municipios_insuficientes")
    if not any(r.n_pares for r in resultados_r):
        return Decisao(10, resultados_r, elegiveis, excluidos, "sem_pares")
    for resultado in resultados_r:
        if resultado.passou:
            return Decisao(resultado.R, resultados_r, elegiveis, excluidos, f"R_{resultado.R}_passou")
    return Decisao(10, resultados_r, elegiveis, excluidos, "nenhum_R_passou")
