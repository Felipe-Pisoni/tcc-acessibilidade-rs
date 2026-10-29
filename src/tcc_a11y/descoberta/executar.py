"""Execução e consolidação das sondagens de descoberta por município."""

from datetime import datetime, timedelta, timezone
import gzip
from pathlib import Path
import re
import time
from urllib.parse import urlsplit

from tcc_a11y.descoberta.candidatos import Candidato, gerar_candidatos, hosts_variantes
from tcc_a11y.descoberta.classificacao import (
    COLUNAS_PORTAIS, COLUNAS_SONDAGENS, fila_revisao, gerar_portais,
)
from tcc_a11y.descoberta.sonda import ResultadoSonda, resolver_dns, sondar
from tcc_a11y.descoberta.wikidata import retrato_wikidata
from tcc_a11y.identidade import (
    charset_de_content_type, decodificar_html, extrair_titulo_e_texto, verificar_identidade,
)
from tcc_a11y.normalizacao import forma_comparacao
from tcc_a11y.util import (
    agora_utc_iso, escrever_csv, gravar_atomico, ler_csv, ler_csv_pesquisador, normalizar_url, sha256_bytes,
)


def _arquivos_sondagens(raiz: Path) -> list[Path]:
    return [
        caminho for caminho in (raiz / "raw" / "descoberta").glob("*/sondagem_*.csv")
        if re.fullmatch(r"sondagem_[1-9][0-9]*\.csv", caminho.name)
    ]


def _ler_sondagens(arquivos: list[Path]) -> list[dict]:
    linhas = [linha for caminho in arquivos for linha in ler_csv(caminho)]
    return sorted(linhas, key=lambda linha: (
        linha["codigo_ibge"], int(linha["sondagem_n"]), int(linha["ordem"]),
    ))


def _revisoes(raiz: Path) -> list[dict]:
    caminho = raiz / "revisao_manual.csv"
    if not caminho.exists():
        return []
    linhas = ler_csv_pesquisador(caminho, ["codigo_ibge", "decisao", "url"])
    conhecidos = {m["codigo_ibge"] for m in ler_csv(raiz / "municipios.csv")}
    vistos = set()
    problemas = []
    for numero, linha in enumerate(linhas, 2):
        codigo = linha["codigo_ibge"]
        if linha["decisao"] not in {"aceitar", "url", "sem_site", "confirmado"}:
            problemas.append(f"linha {numero}: decisão desconhecida: {linha['decisao']!r}")
        if linha["decisao"] in {"url", "confirmado"}:
            try:
                url = urlsplit(linha["url"])
                valida = url.scheme.lower() in {"http", "https"} and bool(url.hostname)
            except ValueError:
                valida = False
            if not valida:
                problemas.append(f"linha {numero}: URL inválida: {linha['url']!r}; exige http/https e host")
        if codigo not in conhecidos:
            problemas.append(f"linha {numero}: código inexistente: {codigo}")
        if codigo in vistos:
            problemas.append(f"linha {numero}: código repetido: {codigo}")
        vistos.add(codigo)
    if problemas:
        raise ValueError("revisao_manual.csv:\n" + "\n".join(problemas))
    return linhas


def consolidar_sondagens(raiz: Path = Path("data")) -> list[dict]:
    linhas = _ler_sondagens(_arquivos_sondagens(raiz))
    raiz.mkdir(parents=True, exist_ok=True)
    escrever_csv(raiz / "sondagens.csv", linhas, COLUNAS_SONDAGENS)
    return linhas


def atualizar_portais(cfg: dict, raiz: Path = Path("data"), *, sem_rede: bool = False) -> list[dict]:
    sondagens = consolidar_sondagens(raiz)
    municipios = ler_csv(raiz / "municipios.csv")
    if sem_rede and not list((raiz / "fontes").glob("wikidata_p856_*.csv")):
        raise FileNotFoundError("Retrato local do Wikidata ausente para reavaliação sem rede")
    _, wikidata = retrato_wikidata(cfg, raiz / "fontes")
    portais = gerar_portais(municipios, sondagens, _revisoes(raiz), wikidata, cfg)
    escrever_csv(raiz / "portais.csv", portais, COLUNAS_PORTAIS)
    processados = raiz / "processed"
    processados.mkdir(parents=True, exist_ok=True)
    escrever_csv(processados / "revisao_pendente.csv", fila_revisao(portais, cfg), COLUNAS_PORTAIS)
    return portais


def _preencher_resultado(
    linha: dict, resultado: ResultadoSonda, municipio: dict, nomes_forma: frozenset[str],
    cfg: dict, raiz: Path,
) -> None:
    linha.update(
        dns_ok="1", url_tentada=resultado.url_tentada,
        status_http=str(resultado.status_http) if resultado.status_http is not None else "",
        url_final=resultado.url_final or "", host_final=resultado.host_final or "",
        tls_status=resultado.tls_status, erro=resultado.erro or "",
        content_type=resultado.content_type or "",
    )
    if resultado.status_http != 200 or resultado.html is None:
        return
    html = resultado.html
    texto = decodificar_html(html, charset_de_content_type(resultado.content_type),
                             max_substituicoes=cfg["descoberta"]["charset_max_substituicoes"])
    titulo, texto_inicio, tamanho = extrair_titulo_e_texto(
        texto, cfg["descoberta"]["texto_inicio_chars"],
    )
    nome = municipio["nome_normalizado"]
    identidade = verificar_identidade(
        "descoberta", titulo=titulo, texto=texto_inicio, texto_tamanho=tamanho,
        host_final=resultado.host_final or "", nome_normalizado=nome,
        hosts_variantes=hosts_variantes(nome), nomes_forma=nomes_forma, cfg=cfg,
    )
    relativo = Path("raw") / "descoberta" / municipio["codigo_ibge"] / f"{sha256_bytes(html)[:16]}.html.gz"
    caminho = raiz / relativo
    if not caminho.exists():
        gravar_atomico(caminho, gzip.compress(html, mtime=0))
    linha.update(
        titulo=titulo, tamanho_bytes=str(len(html)), arquivo_html=relativo.as_posix(),
        identidade_ok="1" if identidade.ok else "0", motivo=identidade.motivo,
    )


def _reavaliar(cfg: dict, raiz: Path, municipios: list[dict], nomes_forma: frozenset[str]) -> dict:
    anteriores = {p["codigo_ibge"]: p for p in ler_csv(raiz / "portais.csv")} if (raiz / "portais.csv").exists() else {}
    por_codigo = {m["codigo_ibge"]: m for m in municipios}
    alteradas = 0
    municipios_alterados = set()
    for caminho in sorted(_arquivos_sondagens(raiz)):
        linhas = ler_csv(caminho)
        mudou = False
        for linha in linhas:
            if not linha["arquivo_html"]:
                continue
            with gzip.open(raiz / linha["arquivo_html"], "rb") as arquivo:
                texto = decodificar_html(arquivo.read(), charset_de_content_type(linha["content_type"]),
                                         max_substituicoes=cfg["descoberta"]["charset_max_substituicoes"])
            titulo, inicio, tamanho = extrair_titulo_e_texto(texto, cfg["descoberta"]["texto_inicio_chars"])
            nome = por_codigo[linha["codigo_ibge"]]["nome_normalizado"]
            identidade = verificar_identidade(
                "descoberta", titulo=titulo, texto=inicio, texto_tamanho=tamanho,
                host_final=linha["host_final"], nome_normalizado=nome,
                hosts_variantes=hosts_variantes(nome), nomes_forma=nomes_forma, cfg=cfg,
            )
            valores = dict(titulo=titulo, identidade_ok="1" if identidade.ok else "0", motivo=identidade.motivo)
            if any(linha[chave] != valor for chave, valor in valores.items()):
                linha.update(valores)
                mudou = True
                alteradas += 1
                municipios_alterados.add(linha["codigo_ibge"])
        if mudou:
            escrever_csv(caminho, linhas, COLUNAS_SONDAGENS)
    consolidar_sondagens(raiz)
    portais = atualizar_portais(cfg, raiz, sem_rede=True)
    print(f"Linhas alteradas: {alteradas}")
    for portal in portais:
        antes = anteriores.get(portal["codigo_ibge"], {})
        campos = ("status_validacao", "url_coleta", "titulo_descoberta")
        diferencas = [f"{chave}: {antes.get(chave, '')!r} → {portal[chave]!r}"
                      for chave in campos if antes.get(chave, "") != portal[chave]]
        if diferencas:
            print(f"{portal['codigo_ibge']} {portal['nome']}: " + "; ".join(diferencas))
    return {"municipios": len(municipios_alterados), "linhas": alteradas}


def descobrir(
    cfg: dict, modo: str = "inicial", agora: datetime | None = None,
    sondar_fn=sondar, dns_fn=resolver_dns, dormir=time.sleep, raiz: Path = Path("data"),
) -> dict:
    if modo not in ("inicial", "ressondar", "revisadas", "reavaliar"):
        raise ValueError(f"Modo de descoberta inválido: {modo}")
    municipios = ler_csv(raiz / "municipios.csv")
    nomes_forma = frozenset(forma_comparacao(m["nome"]) for m in municipios)
    if modo == "reavaliar":
        return _reavaliar(cfg, raiz, municipios, nomes_forma)
    _, wikidata = retrato_wikidata(cfg, raiz / "fontes")
    arquivos = _arquivos_sondagens(raiz)
    sondagens = _ler_sondagens(arquivos)
    revisoes = _revisoes(raiz)
    revisoes_por_codigo = {linha["codigo_ibge"]: linha for linha in revisoes}
    portais = {
        portal["codigo_ibge"]: portal
        for portal in gerar_portais(municipios, sondagens, revisoes, wikidata, cfg)
    } if modo == "ressondar" else {}
    por_codigo: dict[str, list[dict]] = {}
    numeros: dict[str, list[int]] = {}
    for caminho in arquivos:
        numeros.setdefault(caminho.parent.name, []).append(int(caminho.stem.split("_")[1]))
    for linha in sondagens:
        por_codigo.setdefault(linha["codigo_ibge"], []).append(linha)
    instante = agora if agora is not None else datetime.now(timezone.utc)
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=timezone.utc)
    instante = instante.astimezone(timezone.utc)
    totais = {"municipios": 0, "linhas": 0}
    houve_http = False
    for municipio in municipios:
        codigo = municipio["codigo_ibge"]
        rodadas = numeros.get(codigo, [])
        anteriores = por_codigo.get(codigo, [])
        if modo == "inicial" and rodadas:
            continue
        if modo == "ressondar":
            automaticas = {
                linha["sondagem_n"] for linha in anteriores
                if "revisao" not in linha["origem"].split("+")
            }
            ultima = max((linha["data_utc"] for linha in anteriores), default="")
            if (portais[codigo]["status_validacao"] != "inconclusivo"
                    or len(automaticas) >= cfg["descoberta"]["max_sondagens"] or not ultima):
                continue
            if instante - datetime.fromisoformat(ultima) < timedelta(
                hours=cfg["descoberta"]["ressondar_min_horas"],
            ):
                continue
        if modo == "revisadas":
            revisao = revisoes_por_codigo.get(codigo)
            if revisao is None or revisao["decisao"] != "url":
                continue
            url = revisao["url"]
            if any(
                "revisao" in linha["origem"].split("+")
                and normalizar_url(linha["candidato_url"]) == normalizar_url(url)
                for linha in anteriores
            ):
                continue
            candidatos = [Candidato(url, urlsplit(url).netloc, "revisao")]
        else:
            candidatos = gerar_candidatos(municipio["nome_normalizado"], wikidata.get(codigo, []))
        n = max(rodadas, default=0) + 1
        pasta = raiz / "raw" / "descoberta" / codigo
        pasta.mkdir(parents=True, exist_ok=True)
        destino = pasta / f"sondagem_{n}.csv"
        if destino.exists():
            raise FileExistsError(destino)
        linhas = []
        for candidato in candidatos:
            data = instante.strftime("%Y-%m-%dT%H:%M:%SZ") if agora is not None else agora_utc_iso()
            base = dict.fromkeys(COLUNAS_SONDAGENS, "")
            base.update(
                codigo_ibge=codigo, data_utc=data, sondagem_n=str(n),
                candidato_url=candidato.url, origem=candidato.origem, identidade_ok="0",
            )
            if not dns_fn(urlsplit(candidato.url).hostname or ""):
                base.update(ordem=str(len(linhas) + 1), url_tentada=candidato.url, dns_ok="0", erro="dns")
                linhas.append(base)
                continue
            if houve_http:
                dormir(cfg["descoberta"]["intervalo_s"])
            # A data registra a tentativa depois do intervalo, sem atrasar o DNS.
            if agora is None:
                base["data_utc"] = agora_utc_iso()
            resultados = sondar_fn(candidato.url, cfg)
            houve_http = True
            for resultado in resultados:
                linha = base.copy()
                linha["ordem"] = str(len(linhas) + 1)
                _preencher_resultado(linha, resultado, municipio, nomes_forma, cfg, raiz)
                linhas.append(linha)
        if destino.exists():
            raise FileExistsError(destino)
        escrever_csv(destino, linhas, COLUNAS_SONDAGENS)
        totais["municipios"] += 1
        totais["linhas"] += len(linhas)
    consolidar_sondagens(raiz)
    return totais
