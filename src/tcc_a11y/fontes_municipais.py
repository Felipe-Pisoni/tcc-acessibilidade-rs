"""Retratos de receitas municipais do Siconfi e índice geral do Idese."""

import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import requests

from tcc_a11y.util import gravar_atomico


def baixar_receitas(
    cfg: dict, codigos: list[str], fontes_dir: Path, sessao=None,
) -> Path:
    fonte = cfg["fontes"]["siconfi"]
    descoberta = cfg["descoberta"]
    sessao = sessao if sessao is not None else requests
    retrato = {}
    primeira = True
    for codigo in codigos:
        itens = []
        parametros = {"an_exercicio": fonte["exercicio"], "id_ente": codigo}
        while True:
            if not primeira:
                time.sleep(fonte["intervalo_s"])
            primeira = False
            resposta = sessao.get(
                fonte["url"], params=parametros,
                timeout=(descoberta["timeout_conexao_s"], descoberta["timeout_leitura_s"]),
                headers={"User-Agent": f"tcc-a11y-rs/0.1 ({cfg['contato_user_agent']})"},
            )
            resposta.raise_for_status()
            pagina = resposta.json()
            itens.extend(item for item in pagina["items"] if item["anexo"] == fonte["anexo"])
            if not pagina["hasMore"]:
                break
            parametros = {**parametros, "offset": parametros.get("offset", 0) + pagina["limit"]}
        retrato[codigo] = itens
    fontes_dir.mkdir(parents=True, exist_ok=True)
    data = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    caminho = fontes_dir / f"siconfi_dca_{fonte['exercicio']}_{data}.json"
    gravar_atomico(caminho, json.dumps(retrato, ensure_ascii=False).encode("utf-8"))
    return caminho


def receita_corrente_liquida(itens: list[dict], cfg: dict) -> float | None:
    fonte = cfg["fontes"]["siconfi"]
    conta = [item for item in itens if item["cod_conta"] == fonte["cod_conta"]]
    brutas = [float(item["valor"]) for item in conta if item["coluna"] == fonte["coluna_bruta"]]
    if not brutas:
        return None
    deducoes = sum(float(item["valor"]) for item in conta
                   if item["coluna"] in fonte["colunas_deducao"])
    return sum(brutas) - deducoes


def carregar_receitas(cfg: dict, fontes_dir: Path) -> dict[str, float | None]:
    exercicio = cfg["fontes"]["siconfi"]["exercicio"]
    retratos = sorted(fontes_dir.glob(f"siconfi_dca_{exercicio}_*.json"))
    if not retratos:
        raise FileNotFoundError(
            f"Retrato Siconfi {exercicio} ausente em {fontes_dir}. "
            "Execute: python -m tcc_a11y fontes-receita"
        )
    with retratos[0].open(encoding="utf-8") as arquivo:
        retrato = json.load(arquivo)
    return {codigo: receita_corrente_liquida(itens, cfg) for codigo, itens in retrato.items()}


def carregar_idese(
    cfg: dict, fontes_dir: Path, *, esperado: int = 497,
) -> dict[str, float]:
    fonte = cfg["fontes"]["idese"]
    caminho = fontes_dir / fonte["arquivo"]
    with caminho.open(encoding=fonte["codificacao"], newline="") as arquivo:
        idese = {
            linha["COD"]: float(linha["VALOR"])
            for linha in csv.DictReader(arquivo)
            if linha["TIPO_UNID"] == fonte["tipo_unidade"]
            and linha["Cod_Variavel"] == fonte["variavel"]
            and linha["Ano"] == str(fonte["ano"])
        }
    if len(idese) != esperado:
        raise ValueError(
            f"{caminho}: quantidade de municípios recebida: {len(idese)}; esperada: {esperado}"
        )
    return idese
