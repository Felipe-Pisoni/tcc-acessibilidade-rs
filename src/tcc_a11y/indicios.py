"""Indícios brutos de tecnologia no HTML preservado e nos pacotes de coleta."""

import gzip
import json
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from tcc_a11y.descoberta.classificacao import elegivel_coleta
from tcc_a11y.identidade import charset_de_content_type, decodificar_html
from tcc_a11y.normalizacao import normalizar_texto
from tcc_a11y.util import escrever_csv, ler_csv


COLUNAS_INDICIOS = [
    "codigo_ibge", "meta_generator", "credito_rodape", "hosts_script",
    "hosts_requisitados", "hosts_iframe", "tradutores_libras", "overlays", "fonte_html",
]


def extrair_indicios_html(html_texto: str, cfg: dict) -> dict:
    documento = BeautifulSoup(html_texto, "html.parser")
    gerador = documento.find("meta", attrs={"name": lambda nome: nome and nome.lower() == "generator"})
    meta_generator = str(gerador.get("content", "")) if gerador else ""
    fontes = [str(elemento["src"]).lower() for elemento in documento.select("[src]")]
    hosts = {}
    for tag in ("script", "iframe"):
        hosts[tag] = sorted({
            host for elemento in documento.find_all(tag, src=True)
            if (host := urlsplit(str(elemento["src"])).hostname)
        })
    tradutores = {
        termo for termo in cfg["tradutores_libras"] if termo != "vlibras"
        and any(termo.lower() in fonte for fonte in fontes)
    }
    if "vlibras" in cfg["tradutores_libras"] and (
        documento.select_one("[vw]") is not None
        or any("vlibras.gov.br" in fonte for fonte in fontes)
    ):
        tradutores.add("vlibras")
    overlays = sorted({
        termo for termo in cfg["overlays"]
        if any(termo.lower() in fonte for fonte in fontes)
    })
    for elemento in documento.find_all(["script", "style", "head", "template"]):
        elemento.decompose()
    texto = normalizar_texto(documento.get_text(" ", strip=True))
    ocorrencias = []
    for marcador in ("desenvolvido por", "desenvolvimento", "produzido por", "powered by", "criado por"):
        posicao = texto.find(marcador)
        if posicao >= 0:
            ocorrencias.append((posicao, marcador))
    credito = ""
    if ocorrencias:
        posicao, marcador = min(ocorrencias)
        credito = texto[posicao + len(marcador):].strip()[:120]
    return {
        "meta_generator": meta_generator,
        "credito_rodape": credito, "hosts_script": hosts["script"],
        "hosts_iframe": hosts["iframe"], "tradutores_libras": sorted(tradutores),
        "overlays": overlays,
    }


def gerar_indicios(cfg: dict, raiz: Path = Path("data")) -> list[dict]:
    portais = ler_csv(raiz / "portais.csv")
    sondagens = ler_csv(raiz / "sondagens.csv")
    manifesto = ler_csv(raiz / "manifest.csv") if (raiz / "manifest.csv").exists() else []
    resultados = []
    for portal in portais:
        if not elegivel_coleta(portal):
            continue
        codigo = portal["codigo_ibge"]
        resultado = dict.fromkeys(COLUNAS_INDICIOS, "")
        resultado.update(codigo_ibge=codigo, fonte_html="ausente")
        correspondentes = [
            linha for linha in sondagens if linha["codigo_ibge"] == codigo
            and linha["url_final"] == portal["url_coleta"] and linha["arquivo_html"]
            and (raiz / linha["arquivo_html"]).is_file()
        ]
        if correspondentes:
            escolhida = max(correspondentes, key=lambda linha: (
                linha["data_utc"], int(linha["sondagem_n"]), int(linha["ordem"]),
            ))
            with gzip.open(raiz / escolhida["arquivo_html"], "rb") as arquivo:
                html = decodificar_html(arquivo.read(), charset_de_content_type(escolhida["content_type"]),
                                       max_substituicoes=cfg["descoberta"]["charset_max_substituicoes"])
            for chave, valor in extrair_indicios_html(html, cfg).items():
                resultado[chave] = "|".join(valor) if isinstance(valor, list) else valor
            resultado["fonte_html"] = "revisao" if "revisao" in escolhida["origem"].split("+") else "descoberta"
        sucessos = [linha for linha in manifesto if linha["codigo_ibge"] == codigo and linha["status"] == "sucesso"]
        if sucessos:
            ultima = max(sucessos, key=lambda linha: linha["inicio_utc"])
            if ultima["arquivo_axe"]:
                with gzip.open(raiz / ultima["arquivo_axe"], "rt", encoding="utf-8") as arquivo:
                    pacote = json.load(arquivo)
                resultado["hosts_requisitados"] = "|".join(sorted({
                    item["host"] for item in pacote["hosts_requisitados"]
                }))
        resultados.append(resultado)
    destino = raiz / "processed" / "indicios.csv"
    destino.parent.mkdir(parents=True, exist_ok=True)
    escrever_csv(destino, resultados, COLUNAS_INDICIOS)
    return resultados
