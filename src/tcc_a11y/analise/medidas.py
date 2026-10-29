"""Medidas municipais a partir das execuções selecionadas da coleta."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import gzip
import json
from pathlib import Path
from statistics import median

from tcc_a11y import agregacao, util


ORDEM_IMPACTO = ("critical", "serious", "moderate", "minor")
COLUNAS_MUNICIPIOS = [
    "codigo_ibge", "nome", "categoria", "motivo_cobertura", "n_execucoes",
    "m1_nota", "m2_regras_wcag", "m2b_regras_boa_pratica", "m2c_regras_experimental",
    "m3b_ocorrencias_wcag", "m3_densidade_wcag", "m4_critico", "m4_serio",
    "n_incompletas", "dom_body", "tls_invalido", "iframe_dominante",
    "tradutor_libras", "overlay", "plataforma",
]


@dataclass(frozen=True)
class ExecucaoAxe:
    violacoes: dict[str, tuple[int, str]]
    incompletas: dict[str, int]
    texto_tamanho: int
    body: int


def ler_execucao_axe(caminho: Path) -> ExecucaoAxe:
    with gzip.open(caminho, "rt", encoding="utf-8") as arquivo:
        dados = json.load(arquivo)
    acessibilidade = dados["Accessibility"]
    dom = dados["ContagemDomAntes"]
    return ExecucaoAxe(
        violacoes={r["id"]: (len(r["nodes"]), r["impact"])
                   for r in acessibilidade["violations"]},
        incompletas={r["id"]: len(r["nodes"]) for r in acessibilidade["incomplete"]},
        texto_tamanho=dom["texto_tamanho"], body=dom["body"],
    )


@dataclass(frozen=True)
class RegraMunicipio:
    regra: str
    n_violacoes: int
    n_execucoes: int
    violada: bool
    n_nos: float
    impacto: str


def agregar_regras(execucoes: list[ExecucaoAxe]) -> dict[str, RegraMunicipio]:
    regras = sorted({regra for e in execucoes for regra in e.violacoes})
    resultado = {}
    for regra in regras:
        impactos = Counter(e.violacoes[regra][1] for e in execucoes if regra in e.violacoes)
        impacto = min(impactos, key=lambda i: (-impactos[i], ORDEM_IMPACTO.index(i)))
        n_violacoes = sum(regra in e.violacoes for e in execucoes)
        resultado[regra] = RegraMunicipio(
            regra=regra, n_violacoes=n_violacoes, n_execucoes=len(execucoes),
            violada=n_violacoes > len(execucoes) / 2,
            n_nos=float(median(e.violacoes.get(regra, (0, ""))[0] for e in execucoes)),
            impacto=impacto,
        )
    return resultado


def sem_conteudo(execucoes: list[ExecucaoAxe]) -> bool:
    return sum(e.texto_tamanho == 0 for e in execucoes) > len(execucoes) / 2


def carregar_mapeamento(caminho: Path) -> dict[str, list[dict[str, str]]]:
    mapeamento = defaultdict(list)
    for linha in util.ler_csv(caminho):
        mapeamento[linha["auditoria"]].append(linha)
    return dict(mapeamento)


@dataclass
class Medidas:
    municipios: list[dict]
    regras: list[dict]
    incompletas: list[dict]
    cobertura: list[dict]


def construir_medidas(fase: str, cfg: dict, raiz: Path = Path("data")) -> Medidas:
    pasta = raiz / "processed" / fase
    municipios = util.ler_csv(raiz / "municipios.csv")
    portais = {l["codigo_ibge"]: l for l in util.ler_csv(raiz / "portais.csv")}
    execucoes = util.ler_csv(pasta / "execucoes.csv")
    repeticoes = cfg["piloto"]["repeticoes"] if fase == "piloto" else cfg["coleta"]["repeticoes_censo"]
    selecionadas = agregacao.selecionar_execucoes(execucoes, repeticoes)
    por_id = {l["id_execucao"]: l for l in execucoes}
    agregados = {l["codigo_ibge"]: l for l in util.ler_csv(pasta / "municipios_agregados.csv")}
    insuficientes = {l["codigo_ibge"] for l in util.ler_csv(pasta / "municipios_insuficientes.csv")}
    manifesto = {l["codigo_ibge"]: l for l in util.ler_csv(raiz / "manifest.csv") if l["fase"] == fase}
    mapeamento = carregar_mapeamento(raiz / "mappings/auditoria_wcag.csv")
    indicios = {l["codigo_ibge"]: l for l in util.ler_csv(raiz / "processed/indicios.csv")}
    fornecedores = {l["codigo_ibge"]: l for l in util.ler_csv(raiz / "fornecedores.csv")}
    medidas = Medidas([], [], [], [])

    for municipio in sorted(municipios, key=lambda l: l["codigo_ibge"]):
        codigo = municipio["codigo_ibge"]
        linha = dict.fromkeys(COLUNAS_MUNICIPIOS)
        linha.update(codigo_ibge=codigo, nome=municipio["nome"], motivo_cobertura="",
                     tls_invalido=int(portais.get(codigo, {}).get("tls_status") == "invalido"),
                     plataforma=fornecedores.get(codigo, {}).get("plataforma") or "nao_identificado")
        if codigo in indicios:
            linha["tradutor_libras"] = int(bool(indicios[codigo]["tradutores_libras"]))
            linha["overlay"] = int(bool(indicios[codigo]["overlays"]))
        ids = selecionadas.get(codigo, [])
        if codigo in insuficientes or not ids:
            linha["categoria"] = "sem_execucao_valida"
            ultima = manifesto.get(codigo)
            if ultima:
                motivo = ultima.get("motivo") or ultima.get("codigo_erro", "")
                linha["motivo_cobertura"] = f"{ultima['status']}:{motivo}"
            medidas.municipios.append(linha)
            continue

        axe = [ler_execucao_axe(raiz / por_id[identificador]["arquivo_axe"]) for identificador in ids]
        linha["categoria"] = "sem_conteudo" if sem_conteudo(axe) else "analisado"
        if linha["categoria"] == "sem_conteudo":
            linha["motivo_cobertura"] = "texto_vazio"
        regras = []
        for regra in agregar_regras(axe).values():
            if regra.violada:
                classe = mapeamento[regra.regra][0]["classe"] if regra.regra in mapeamento else "sem_mapeamento"
                regras.append(dict(codigo_ibge=codigo, regra=regra.regra, classe=classe,
                                   n_nos=regra.n_nos, impacto=regra.impacto))
        medidas.regras.extend(regras)
        contagens = Counter(regra for e in axe for regra in e.incompletas)
        incompletas = sorted(regra for regra, n in contagens.items() if n > len(axe) / 2)
        medidas.incompletas.extend(dict(codigo_ibge=codigo, regra=r) for r in incompletas)
        agregado = agregados[codigo]
        score = float(agregado["score_mediana"]) if agregado["score_mediana"] != "" else None
        dom = float(agregado["dom_body_mediana"]) if agregado["dom_body_mediana"] != "" else None
        wcag = [r for r in regras if r["classe"] == "wcag"]
        ocorrencias = sum(r["n_nos"] for r in wcag)
        linha.update(
            n_execucoes=len(axe), m1_nota=round(score * 100, 1) if score is not None else None,
            m2_regras_wcag=len(wcag),
            m2b_regras_boa_pratica=sum(r["classe"] == "boa_pratica" for r in regras),
            m2c_regras_experimental=sum(r["classe"] == "experimental" for r in regras),
            m3b_ocorrencias_wcag=ocorrencias,
            m3_densidade_wcag=round(1000 * ocorrencias / dom, 4) if dom else None,
            m4_critico=int(any(r["impacto"] == "critical" for r in wcag)),
            m4_serio=int(any(r["impacto"] == "serious" for r in wcag)),
            n_incompletas=len(incompletas), dom_body=dom,
            iframe_dominante=int(int(agregado["n_iframe_dominante"]) > 0),
        )
        medidas.municipios.append(linha)

    categorias = Counter(l["categoria"] for l in medidas.municipios)
    medidas.cobertura = [
        dict(etapa="municipios", n=len(municipios)),
        dict(etapa="com_url_coleta", n=sum(bool(portais.get(l["codigo_ibge"], {}).get("url_coleta"))
                                          for l in municipios)),
        dict(etapa="com_execucao_valida", n=categorias["analisado"] + categorias["sem_conteudo"]),
        dict(etapa="sem_execucao_valida", n=categorias["sem_execucao_valida"]),
        dict(etapa="sem_conteudo", n=categorias["sem_conteudo"]),
        dict(etapa="analisados", n=categorias["analisado"]),
        dict(etapa="analisados_tls_invalido", n=sum(l["categoria"] == "analisado" and l["tls_invalido"] == 1
                                                  for l in medidas.municipios)),
    ]
    return medidas


def gravar_medidas(medidas: Medidas, pasta: Path) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    util.escrever_csv(pasta / "municipios_medidas.csv", medidas.municipios, COLUNAS_MUNICIPIOS)
    util.escrever_csv(pasta / "regras_municipio.csv", medidas.regras,
                      ["codigo_ibge", "regra", "classe", "n_nos", "impacto"])
    util.escrever_csv(pasta / "incompletas_municipio.csv", medidas.incompletas, ["codigo_ibge", "regra"])
    util.escrever_csv(pasta / "cobertura.csv", medidas.cobertura, ["etapa", "n"])
