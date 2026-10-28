"""Geração determinística de candidatos a portal municipal."""

from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from tcc_a11y.normalizacao import rotulos_dominio
from tcc_a11y.util import host_sem_www


@dataclass(frozen=True)
class Candidato:
    url: str
    host: str
    origem: str


def gerar_candidatos(nome_normalizado: str, urls_wikidata: list[str]) -> list[Candidato]:
    origens_por_url: dict[str, list[str]] = {}

    def adicionar(url: str, origem: str) -> None:
        partes = urlsplit(url)
        normalizada = urlunsplit((
            "https", partes.netloc.lower(), partes.path or "/", partes.query, partes.fragment,
        ))
        origens = origens_por_url.setdefault(normalizada, [])
        if origem not in origens:
            origens.append(origem)

    for url in sorted(urls_wikidata):
        adicionar(url, "wikidata")
        partes = urlsplit(url)
        host = host_sem_www(url)
        if partes.port is not None:
            host += f":{partes.port}"
        adicionar(f"https://{host}/", "wikidata")
        adicionar(f"https://www.{host}/", "wikidata")

    rotulos = rotulos_dominio(nome_normalizado)
    for variante in ("junto", "hifen", "sem_preposicoes"):
        host = f"{rotulos[variante]}.rs.gov.br"
        adicionar(f"https://{host}/", f"padrao_{variante}")
        adicionar(f"https://www.{host}/", f"padrao_{variante}")

    return [
        Candidato(url, urlsplit(url).netloc, "+".join(origens))
        for url, origens in origens_por_url.items()
    ]


def hosts_variantes(nome_normalizado: str) -> frozenset[str]:
    return frozenset(f"{rotulo}.rs.gov.br" for rotulo in rotulos_dominio(nome_normalizado).values())
