"""Agregação das execuções pela regra fixada antes do piloto."""

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from statistics import median

from tcc_a11y import util
from tcc_a11y.extracao import _gravar_tabela


@dataclass
class Agregado:
    status: str
    n_elementos: float | None
    falha_observada: bool
    frequencia_falha: float | None
    n_validas: int
    n_fail: int
    n_pass: int
    n_na: int
    n_manual: int
    n_erro: int


COLUNAS_AUDITORIAS = ["codigo_ibge", "auditoria"] + [campo.name for campo in fields(Agregado)]
COLUNAS_MUNICIPIOS = [
    "codigo_ibge", "n_validas", "score_mediana", "dom_body_mediana",
    "dom_variacao_mediana", "n_dom_instavel", "n_iframe_dominante", "n_cobertura_divergente",
]


def agregar(resultados: list[tuple[str, int | None]]) -> Agregado:
    contagens = Counter(resultado for resultado, _ in resultados)
    aplicaveis = contagens["pass"] + contagens["fail"]
    na = contagens["not_applicable"]
    falhas = contagens["fail"]
    denominador = aplicaveis + na
    if contagens["manual"]:
        status = "manual"
    elif denominador == 0:
        status = "error"
    elif na > aplicaveis:
        status = "not_applicable"
    elif na == aplicaveis:
        status = "instavel"
    elif 2 * falhas > aplicaveis:
        status = "fail"
    elif 2 * falhas < aplicaveis:
        status = "pass"
    else:
        status = "instavel"
    elementos = [0 if resultado == "pass" else n for resultado, n in resultados
                 if resultado in ("pass", "fail")]
    return Agregado(
        status=status, n_elementos=float(median(elementos)) if elementos else None,
        falha_observada=falhas > 0, frequencia_falha=falhas / denominador if denominador else None,
        n_validas=len(resultados), n_fail=falhas, n_pass=contagens["pass"], n_na=na,
        n_manual=contagens["manual"], n_erro=contagens["error"] + contagens["informative"],
    )


def selecionar_execucoes(execucoes: list[dict], R: int) -> dict[str, list[str]]:
    por_codigo = defaultdict(list)
    for linha in execucoes:
        codigo = linha["codigo_ibge"]
        por_codigo[codigo]
        if linha["status"] == "sucesso":
            por_codigo[codigo].append(linha)
    return {
        codigo: [linha["id_execucao"] for linha in sorted(linhas, key=lambda linha: int(linha["rodada"]))[:R]]
        for codigo, linhas in sorted(por_codigo.items())
    }


def _resultado(linha: dict) -> tuple[str, int | None]:
    resultado = linha["resultado"]
    return resultado, int(linha["n_elementos"]) if resultado == "fail" else 0 if resultado == "pass" else None


def agregar_tabela(auditorias: list[dict], execucoes: list[dict], R: int) -> tuple[list[dict], list[str]]:
    selecionadas = selecionar_execucoes(execucoes, R)
    insuficientes = [codigo for codigo, ids in selecionadas.items() if len(ids) < 2]
    permitidas = {codigo: set(ids) for codigo, ids in selecionadas.items() if len(ids) >= 2}
    pares = defaultdict(list)
    for linha in auditorias:
        codigo = linha["codigo_ibge"]
        if linha["id_execucao"] in permitidas.get(codigo, set()):
            pares[codigo, linha["auditoria"]].append(_resultado(linha))
    linhas = [dict(codigo_ibge=codigo, auditoria=auditoria, **asdict(agregar(resultados)))
              for (codigo, auditoria), resultados in sorted(pares.items())]
    return linhas, insuficientes


def _marcada(valor: object) -> bool:
    return valor in (True, 1, "1", "True", "true")


def _mediana(linhas: list[dict], coluna: str) -> float | None:
    valores = [float(linha[coluna]) for linha in linhas if linha.get(coluna) not in (None, "")]
    return median(valores) if valores else None


def agregar_municipios(execucoes: list[dict], selecionadas: dict[str, list[str]]) -> list[dict]:
    por_id = {linha["id_execucao"]: linha for linha in execucoes if linha["status"] == "sucesso"}
    municipios = []
    for codigo, ids in sorted(selecionadas.items()):
        if len(ids) < 2:
            continue
        linhas = [por_id[identificador] for identificador in ids]
        municipios.append(dict(
            codigo_ibge=codigo, n_validas=len(linhas),
            score_mediana=_mediana(linhas, "score_a11y"),
            dom_body_mediana=_mediana(linhas, "dom_body_antes"),
            dom_variacao_mediana=_mediana(linhas, "dom_variacao"),
            n_dom_instavel=sum(_marcada(linha.get("dom_instavel")) for linha in linhas),
            n_iframe_dominante=sum(_marcada(linha.get("iframe_dominante")) for linha in linhas),
            n_cobertura_divergente=sum(linha.get("cobertura_ok") in (False, 0, "0") for linha in linhas),
        ))
    return municipios


def agregar_arquivos(fase: str, cfg: dict, raiz: Path = Path("data")) -> dict:
    pasta = raiz / "processed" / fase
    auditorias = util.ler_csv(pasta / "auditorias.csv")
    execucoes = util.ler_csv(pasta / "execucoes.csv")
    R = cfg["piloto"]["repeticoes"] if fase == "piloto" else cfg["coleta"]["repeticoes_censo"]
    linhas, insuficientes = agregar_tabela(auditorias, execucoes, R)
    municipios = agregar_municipios(execucoes, selecionar_execucoes(execucoes, R))
    _gravar_tabela(pasta, "auditorias_agregadas", linhas, COLUNAS_AUDITORIAS)
    _gravar_tabela(pasta, "municipios_agregados", municipios, COLUNAS_MUNICIPIOS)
    util.escrever_csv(pasta / "municipios_insuficientes.csv",
                      [{"codigo_ibge": codigo} for codigo in insuficientes], ["codigo_ibge"])
    return {"auditorias": len(linhas), "municipios": len(municipios), "insuficientes": insuficientes}
