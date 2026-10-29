"""Classificação dos portais e aplicação das decisões de revisão manual."""

from urllib.parse import urlsplit

from tcc_a11y.util import host_sem_www, normalizar_url


COLUNAS_SONDAGENS = ["codigo_ibge", "data_utc", "sondagem_n", "ordem", "candidato_url",
    "url_tentada", "origem", "dns_ok", "status_http", "url_final", "host_final",
    "tls_status", "erro", "content_type", "titulo", "tamanho_bytes", "arquivo_html",
    "identidade_ok", "motivo"]
COLUNAS_PORTAIS = ["codigo_ibge", "nome", "url_coleta", "host_esperado",
    "titulo_descoberta", "status_validacao", "motivo", "origem", "tls_status",
    "primeira_sondagem_utc", "n_sondagens"]


def _ordenar(sondagens: list[dict]) -> list[dict]:
    return sorted(sondagens, key=lambda linha: (int(linha["sondagem_n"]), int(linha["ordem"])))


def _respondeu(linha: dict) -> bool:
    return linha["status_http"] == "200" and linha["arquivo_html"] != ""


def classificar(
    municipio: dict, sondagens: list[dict], hosts_wikidata: frozenset[str], cfg: dict,
) -> dict:
    linhas = _ordenar(sondagens)
    respostas = [linha for linha in linhas if _respondeu(linha)]
    aprovadas = [linha for linha in respostas if linha["identidade_ok"] == "1"]
    portal = dict.fromkeys(COLUNAS_PORTAIS, "")
    portal.update({
        "codigo_ibge": municipio["codigo_ibge"], "nome": municipio["nome"],
        "primeira_sondagem_utc": min((linha["data_utc"] for linha in linhas), default=""),
        "n_sondagens": str(max((
            int(linha["sondagem_n"]) for linha in linhas
            if "revisao" not in linha["origem"].split("+")
        ), default=0)),
    })

    if not respostas:
        status = [linha["status_http"] for linha in linhas if linha["status_http"]]
        portal["status_validacao"] = "inconclusivo"
        if not any(linha["dns_ok"] == "1" for linha in linhas):
            portal["motivo"] = "sem_dns"
        else:
            portal["motivo"] = f"http_{status[-1]}" if status else "sem_resposta"
        return portal

    escolhida = min(
        aprovadas, key=lambda linha: urlsplit(linha["url_final"]).scheme != "https",
    ) if aprovadas else respostas[0]
    portal.update({
        "url_coleta": escolhida["url_final"],
        "host_esperado": host_sem_www(escolhida["host_final"]),
        "titulo_descoberta": escolhida["titulo"], "tls_status": escolhida["tls_status"],
        "status_validacao": "manual", "motivo": respostas[0]["motivo"],
    })
    if not aprovadas:
        return portal

    etiquetas = {etiqueta for linha in aprovadas for etiqueta in linha["origem"].split("+")}
    tem_wikidata = "wikidata" in etiquetas
    tem_padrao = any(etiqueta.startswith("padrao_") for etiqueta in etiquetas)
    portal["origem"] = "ambos" if tem_wikidata and tem_padrao else (
        "wikidata" if tem_wikidata else "padrao" if tem_padrao else ""
    )
    hosts = {host_sem_www(linha["host_final"]) for linha in aprovadas}
    hosts_wikidata = frozenset(host_sem_www(host) for host in hosts_wikidata)
    if len(hosts) > 1:
        portal["motivo"] = "multiplos_hosts"
    elif any(
        not host.endswith(".rs.gov.br") and host not in hosts_wikidata
        and host != "prefeitura.poa.br" for host in hosts
    ):
        portal["motivo"] = "dominio_terceiro"
    else:
        portal.update(status_validacao="auto", motivo="identidade_ok")
    return portal


def aplicar_revisao(portal: dict, revisao: dict | None, sondagens: list[dict]) -> dict:
    resultado = portal.copy()
    if revisao is None:
        return resultado
    decisao = revisao["decisao"]
    if decisao == "aceitar":
        if not resultado["url_coleta"]:
            raise ValueError(f"Município {portal['codigo_ibge']} sem URL para aceitar")
        resultado.update(status_validacao="manual", motivo="revisado")
    elif decisao == "sem_site":
        resultado.update(url_coleta="", status_validacao="sem_site", motivo="revisado")
    elif decisao == "confirmado":
        url = revisao["url"]
        resultado.update(
            url_coleta=url, host_esperado=host_sem_www(urlsplit(url).hostname),
            titulo_descoberta="", tls_status="",
            status_validacao="manual", motivo="revisado_confirmado",
        )
    elif decisao == "url":
        url = revisao["url"]
        correspondentes = [
            linha for linha in _ordenar(sondagens)
            if linha["codigo_ibge"] == portal["codigo_ibge"]
            and "revisao" in linha["origem"].split("+")
            and normalizar_url(linha["candidato_url"]) == normalizar_url(url)
        ]
        resultado.update(
            url_coleta=url, host_esperado="", titulo_descoberta="", tls_status="",
            status_validacao="manual", motivo="revisado_sem_sondagem",
        )
        if correspondentes:
            respostas = [linha for linha in correspondentes if _respondeu(linha)]
            if respostas:
                escolhida = respostas[0]
                resultado.update(
                    url_coleta=escolhida["url_final"],
                    host_esperado=host_sem_www(escolhida["host_final"]),
                    titulo_descoberta=escolhida["titulo"], tls_status=escolhida["tls_status"],
                    motivo="revisado",
                )
            else:
                resultado["motivo"] = "revisado_sem_resposta"
    else:
        raise ValueError(f"Decisão de revisão inválida: {decisao}")
    return resultado


def gerar_portais(
    municipios: list[dict], sondagens: list[dict], revisoes: list[dict],
    wikidata: dict[str, list[str]], cfg: dict,
) -> list[dict]:
    por_municipio: dict[str, list[dict]] = {}
    for linha in sondagens:
        por_municipio.setdefault(linha["codigo_ibge"], []).append(linha)
    revisoes_por_codigo = {linha["codigo_ibge"]: linha for linha in revisoes}
    portais = []
    for municipio in municipios:
        codigo = municipio["codigo_ibge"]
        linhas = por_municipio.get(codigo, [])
        hosts = frozenset(host_sem_www(url) for url in wikidata.get(codigo, []))
        portal = classificar(municipio, linhas, hosts, cfg)
        portais.append(aplicar_revisao(portal, revisoes_por_codigo.get(codigo), linhas))
    return portais


def fila_revisao(portais: list[dict], cfg: dict) -> list[dict]:
    return [portal for portal in portais if (
        portal["status_validacao"] == "manual"
        and portal["motivo"] not in {"revisado", "revisado_confirmado"}
    ) or (
        portal["status_validacao"] == "inconclusivo"
        and int(portal["n_sondagens"]) >= cfg["descoberta"]["max_sondagens"]
    )]


def elegivel_coleta(portal: dict) -> bool:
    return portal["status_validacao"] == "auto" or (
        portal["status_validacao"] == "manual"
        and portal["motivo"] in {"revisado", "revisado_confirmado"}
    )
