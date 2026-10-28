"""Obtenção e transformação da lista de municípios do IBGE."""

from datetime import datetime, timezone
from pathlib import Path

import requests

from tcc_a11y.normalizacao import normalizar_texto


URL_IBGE = "https://servicodados.ibge.gov.br/api/v1/localidades/estados/43/municipios"


def baixar_municipios(destino_dir: Path) -> list[dict]:
    resposta = requests.get(URL_IBGE, timeout=(10, 30))
    resposta.raise_for_status()
    destino_dir.mkdir(parents=True, exist_ok=True)
    data = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    caminho = destino_dir / f"ibge_municipios_{data}.json"
    caminho.write_bytes(resposta.content)
    return resposta.json()


def linhas_municipios(
    dados: list[dict], esperado: int = 497,
) -> list[dict[str, str]]:
    if len(dados) != esperado:
        raise ValueError(
            f"Quantidade de municípios recebida: {len(dados)}; esperada: {esperado}"
        )
    linhas = [
        {
            "codigo_ibge": str(municipio["id"]),
            "nome": municipio["nome"],
            "nome_normalizado": normalizar_texto(municipio["nome"]),
        }
        for municipio in dados
    ]
    return sorted(linhas, key=lambda linha: linha["codigo_ibge"])
