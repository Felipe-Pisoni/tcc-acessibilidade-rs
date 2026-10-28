import pytest
import yaml

from tcc_a11y.config import ConfigInvalida, carregar_config


def test_config_completa_carrega():
    cfg = carregar_config()
    assert cfg["lighthouse"]["chrome_versao"] == "156.0.8078.73"
    assert cfg["descoberta"]["charset_max_substituicoes"] == 0.01
    assert cfg["contato_user_agent"] == "felipe.pisoni@sou.unijui.edu.br"


def test_config_sem_chave_aponta_caminho(tmp_path):
    cfg = carregar_config()
    del cfg["coleta"]["intervalo_s"]
    caminho = tmp_path / "config.yaml"
    caminho.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(ConfigInvalida, match=r"coleta\.intervalo_s"):
        carregar_config(caminho)


def test_config_contato_vazio(tmp_path):
    cfg = carregar_config()
    cfg["contato_user_agent"] = "  "
    caminho = tmp_path / "config.yaml"
    caminho.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    with pytest.raises(ConfigInvalida, match="contato_user_agent"):
        carregar_config(caminho)


def test_config_todas_chaves_obrigatorias(tmp_path):
    cfg = carregar_config()

    def conferir_chaves(no, prefixo=()):
        for chave, valor in no.items():
            copia = carregar_config()
            pai = copia
            for parte in prefixo:
                pai = pai[parte]
            del pai[chave]
            caminho = tmp_path / "config.yaml"
            caminho.write_text(yaml.safe_dump(copia), encoding="utf-8")
            with pytest.raises(ConfigInvalida) as erro:
                carregar_config(caminho)
            assert ".".join((*prefixo, chave)) in str(erro.value)
            if isinstance(valor, dict):
                conferir_chaves(valor, (*prefixo, chave))

    conferir_chaves(cfg)
