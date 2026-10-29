"""Leitura e validação da configuração do pipeline."""

from pathlib import Path

import yaml


class ConfigInvalida(Exception):
    """A configuração não satisfaz o contrato obrigatório."""


_CHAVES = {
    "contato_user_agent": None,
    "descoberta": dict.fromkeys((
        "charset_max_substituicoes",
        "intervalo_s", "timeout_conexao_s", "timeout_leitura_s",
        "max_redirecionamentos", "max_corpo_bytes", "ressondar_min_horas",
        "max_sondagens", "texto_inicio_chars", "texto_curto_max",
        "permitir_destino_privado", "padroes_erro", "padroes_bloqueio", "padroes_so_titulo",
    )),
    "coleta": dict.fromkeys((
        "repeticoes_censo", "intervalo_s", "max_wait_for_load_ms", "timeout_processo_s",
        "max_tentativas", "esperas_tentativa_s", "pausa_bloqueio_s", "semente",
        "texto_inicio_chars", "dom_variacao_max", "iframe_dominante_min",
        "limite_suspensao_s", "rodadas_reposicao_max",
    )),
    "lighthouse": dict.fromkeys(("versao", "chrome_versao", "flags", "chrome_flags")),
    "piloto": dict.fromkeys(("repeticoes", "municipios_minimos_regra")),
    "estabilidade": dict.fromkeys(("concordancia_min", "dif_rel_elementos_max")),
    "limiares_sensibilidade": dict.fromkeys(("iframe", "dom_variacao")),
    "overlays": None,
    "tradutores_libras": None,
    "fontes": {
        "populacao": dict.fromkeys(("tabela", "variavel", "periodo")),
        "siconfi": dict.fromkeys((
            "url", "exercicio", "anexo", "cod_conta", "coluna_bruta",
            "colunas_deducao", "intervalo_s",
        )),
        "idese": dict.fromkeys(("arquivo", "codificacao", "tipo_unidade", "variavel", "ano")),
    },
    "analise": dict.fromkeys((
        "semente", "n_bootstrap", "n_permutacoes", "limites_rho", "subamostra_manual",
    )),
}


def _validar_chaves(cfg: dict, obrigatorias: dict, prefixo: str = "") -> None:
    for chave, filhas in obrigatorias.items():
        caminho = f"{prefixo}.{chave}" if prefixo else chave
        if not isinstance(cfg, dict) or chave not in cfg:
            raise ConfigInvalida(f"Chave obrigatória ausente: {caminho}")
        if filhas is not None:
            _validar_chaves(cfg[chave], filhas, caminho)


def carregar_config(caminho: Path = Path("config.yaml")) -> dict:
    with caminho.open(encoding="utf-8") as arquivo:
        try:
            cfg = yaml.safe_load(arquivo)
        except yaml.YAMLError as erro:
            raise ConfigInvalida(f"YAML inválido: {erro}") from erro
    _validar_chaves(cfg, _CHAVES)
    contato = cfg["contato_user_agent"]
    if not isinstance(contato, str) or not contato.strip():
        raise ConfigInvalida("contato_user_agent vazio ou inválido")
    return cfg
