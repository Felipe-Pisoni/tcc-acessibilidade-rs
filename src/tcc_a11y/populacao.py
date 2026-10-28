"""Retrato único da população municipal do Censo 2022 e seus quintis."""

from datetime import datetime, timezone
import json
from pathlib import Path

import requests

from tcc_a11y.util import gravar_atomico


def url_populacao(cfg: dict) -> str:
    fonte = cfg["fontes"]["populacao"]
    return (
        f"https://servicodados.ibge.gov.br/api/v3/agregados/{fonte['tabela']}/"
        f"periodos/{fonte['periodo']}/variaveis/{fonte['variavel']}?localidades=N6[N3[43]]"
    )


def _mapa_populacao(dados: list[dict], cfg: dict) -> dict[str, int]:
    fonte = cfg["fontes"]["populacao"]
    return {
        str(serie["localidade"]["id"]): int(serie["serie"][str(fonte["periodo"])])
        for variavel in dados if str(variavel["id"]) == str(fonte["variavel"])
        for resultado in variavel["resultados"] for serie in resultado["series"]
    }


def baixar_populacao_2022(
    cfg: dict, fontes_dir: Path, *, esperado: int = 497,
) -> dict[str, int]:
    descoberta = cfg["descoberta"]
    resposta = requests.get(
        url_populacao(cfg),
        timeout=(descoberta["timeout_conexao_s"], descoberta["timeout_leitura_s"]),
        headers={"User-Agent": f"tcc-a11y-rs/0.1 ({cfg['contato_user_agent']})"},
    )
    resposta.raise_for_status()
    fontes_dir.mkdir(parents=True, exist_ok=True)
    data = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    populacao = _mapa_populacao(json.loads(resposta.content.decode("utf-8")), cfg)
    if len(populacao) != esperado:
        gravar_atomico(fontes_dir / f"ibge_populacao_2022_{data}.invalido.json", resposta.content)
        raise ValueError(f"Quantidade de municípios recebida: {len(populacao)}; esperada: {esperado}")
    gravar_atomico(fontes_dir / f"ibge_populacao_2022_{data}.json", resposta.content)
    return populacao


def carregar_populacao(
    cfg: dict, fontes_dir: Path, *, esperado: int = 497,
) -> dict[str, int]:
    retratos = sorted(
        caminho for caminho in fontes_dir.glob("ibge_populacao_2022_*.json")
        if not caminho.name.endswith(".invalido.json")
    )
    if not retratos:
        return baixar_populacao_2022(cfg, fontes_dir, esperado=esperado)
    with retratos[0].open(encoding="utf-8") as arquivo:
        populacao = _mapa_populacao(json.load(arquivo), cfg)
    if len(populacao) != esperado:
        raise ValueError(
            f"Retrato {retratos[0]}: quantidade de municípios recebida: "
            f"{len(populacao)}; esperada: {esperado}"
        )
    return populacao


def quintis(populacao: dict[str, int]) -> dict[str, int]:
    ordem = sorted(populacao, key=lambda c: (populacao[c], c))
    n = len(ordem)
    return {c: i * 5 // n + 1 for i, c in enumerate(ordem)}
