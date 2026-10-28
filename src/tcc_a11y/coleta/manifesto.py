"""Registro durável das execuções confirmadas da coleta."""

from pathlib import Path

from tcc_a11y import util


COLUNAS_MANIFESTO = [
    "id_execucao", "codigo_ibge", "fase", "rodada", "tentativa", "inicio_utc",
    "fim_utc", "duracao_s", "url_solicitada", "url_final", "host_esperado",
    "titulo_capturado", "titulo_mudou", "status", "motivo", "codigo_erro",
    "mensagem_erro", "lighthouse_versao", "axe_versao", "chrome_versao",
    "user_agent", "host_user_agent", "flags", "sha256_config_lighthouse",
    "sha256_config_yaml", "tls_status", "semente_ordem", "arquivo_json",
    "arquivo_axe", "sha256_json", "sha256_axe", "sha256_portais", "cobertura_ok",
    "suspensao_s", "conta_tentativa", "recuperado",
]


def acrescentar(caminho: Path, linha: dict) -> None:
    util.acrescentar_csv(caminho, linha, COLUNAS_MANIFESTO)


def ler(caminho: Path) -> list[dict[str, str]]:
    return util.ler_csv(caminho)
