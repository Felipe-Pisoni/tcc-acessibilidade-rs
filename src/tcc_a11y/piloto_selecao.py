"""Candidatos elegíveis e validação da seleção manual do piloto."""

from collections import Counter
from pathlib import Path

from tcc_a11y.descoberta.classificacao import elegivel_coleta, fila_revisao
from tcc_a11y.populacao import quintis
from tcc_a11y.util import escrever_csv


COLUNAS_CANDIDATOS = [
    "codigo_ibge", "nome", "populacao", "quintil", "entre_20_menores",
    "status_validacao", "url_coleta", "meta_generator", "credito_rodape",
    "tradutores_libras", "overlays", "fonte_html",
]


def candidatos_piloto(
    portais: list[dict], populacao: dict[str, int], indicios: list[dict],
    raiz: Path = Path("data"),
) -> list[dict]:
    grupos = quintis(populacao)
    menores = set(sorted(populacao, key=lambda c: (populacao[c], c))[:20])
    por_codigo = {linha["codigo_ibge"]: linha for linha in indicios}
    candidatos = []
    for portal in portais:
        if not elegivel_coleta(portal):
            continue
        codigo = portal["codigo_ibge"]
        indicio = por_codigo.get(codigo, {})
        linha = {chave: portal[chave] for chave in ("codigo_ibge", "nome", "status_validacao", "url_coleta")}
        linha.update(populacao=populacao[codigo], quintil=grupos[codigo],
                     entre_20_menores="1" if codigo in menores else "0")
        for chave in ("meta_generator", "credito_rodape", "tradutores_libras", "overlays"):
            linha[chave] = indicio.get(chave, "")
        linha["fonte_html"] = indicio.get("fonte_html", "ausente")
        candidatos.append(linha)
    candidatos.sort(key=lambda linha: (linha["quintil"], linha["populacao"], linha["codigo_ibge"]))
    destino = raiz / "processed" / "candidatos_piloto.csv"
    destino.parent.mkdir(parents=True, exist_ok=True)
    escrever_csv(destino, candidatos, COLUNAS_CANDIDATOS)
    return candidatos


def validar_piloto(
    piloto: list[dict], portais: list[dict], populacao: dict[str, int], cfg: dict,
) -> list[str]:
    erros = []
    inconclusivos = sum(p["status_validacao"] == "inconclusivo" for p in portais)
    if inconclusivos:
        erros.append(f"{inconclusivos} municípios inconclusivos")
    repetidos = sorted(c for c, n in Counter(l["codigo_ibge"] for l in piloto).items() if n > 1)
    if repetidos:
        erros.append("códigos repetidos: " + ", ".join(repetidos))
    fila = fila_revisao(portais, cfg)
    if fila:
        erros.append(f"fila de revisão com {len(fila)} casos")
    if len(piloto) != 10:
        erros.append(f"O piloto deve ter 10 linhas; recebidas: {len(piloto)}")
    grupos = quintis(populacao)
    contagem = Counter(grupos.get(linha["codigo_ibge"]) for linha in piloto)
    for quintil in range(1, 6):
        if contagem[quintil] != 2:
            erros.append(f"O quintil {quintil} deve ter 2 municípios; recebidos: {contagem[quintil]}")
    codigos = {linha["codigo_ibge"] for linha in piloto}
    if "4314902" not in codigos:
        erros.append("Porto Alegre (4314902) deve estar no piloto")
    elegiveis = {portal["codigo_ibge"] for portal in portais if elegivel_coleta(portal)}
    menores = set(sorted(populacao, key=lambda c: (populacao[c], c))[:20]) & elegiveis
    if menores and not menores & codigos:
        erros.append("O piloto deve incluir um dos 20 municípios menos populosos elegíveis")
    for codigo in sorted(codigos - elegiveis):
        erros.append(f"Município não elegível: {codigo}")
    return erros
