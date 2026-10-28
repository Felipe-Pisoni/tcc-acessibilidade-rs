"""Preservação e reutilização de um retrato único das URLs P856."""

from datetime import datetime, timezone
from pathlib import Path

import requests

from tcc_a11y.config import ConfigInvalida
from tcc_a11y.util import gravar_atomico, ler_csv


CONSULTA_SPARQL = 'SELECT ?ibge ?site WHERE { ?m wdt:P1585 ?ibge . FILTER(STRSTARTS(STR(?ibge), "43") && STRLEN(STR(?ibge)) = 7) OPTIONAL { ?m wdt:P856 ?site } }'


def retrato_wikidata(cfg: dict, fontes_dir: Path) -> tuple[Path, dict[str, list[str]]]:
    contato = cfg.get("contato_user_agent")
    if not isinstance(contato, str) or not contato.strip():
        raise ConfigInvalida("contato_user_agent vazio ou inválido")

    retratos = sorted(fontes_dir.glob("wikidata_p856_*.csv"))
    if retratos:
        caminho = retratos[0]
    else:
        descoberta = cfg["descoberta"]
        with requests.get(
            "https://query.wikidata.org/sparql",
            params={"query": CONSULTA_SPARQL},
            headers={"Accept": "text/csv", "User-Agent": f"tcc-a11y-rs/0.1 ({contato})"},
            timeout=(descoberta["timeout_conexao_s"], descoberta["timeout_leitura_s"]),
        ) as resposta:
            resposta.raise_for_status()
            fontes_dir.mkdir(parents=True, exist_ok=True)
            data = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            caminho = fontes_dir / f"wikidata_p856_{data}.csv"
            gravar_atomico(caminho, resposta.content)

    mapa: dict[str, list[str]] = {}
    for linha in ler_csv(caminho):
        urls = mapa.setdefault(linha["ibge"], [])
        if linha["site"]:
            urls.append(linha["site"])
    return caminho, {codigo: sorted(urls) for codigo, urls in mapa.items()}
