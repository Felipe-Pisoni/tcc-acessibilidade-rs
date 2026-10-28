import csv

import pytest

from tcc_a11y.coleta import manifesto


COLUNAS = (
    "id_execucao codigo_ibge fase rodada tentativa inicio_utc fim_utc duracao_s "
    "url_solicitada url_final host_esperado titulo_capturado titulo_mudou status "
    "motivo codigo_erro mensagem_erro lighthouse_versao axe_versao chrome_versao "
    "user_agent host_user_agent flags sha256_config_lighthouse sha256_config_yaml "
    "tls_status semente_ordem arquivo_json arquivo_axe sha256_json sha256_axe "
    "sha256_portais cobertura_ok suspensao_s conta_tentativa recuperado"
).split()


def test_manifesto_colunas_exatas(tmp_path):
    caminho = tmp_path / "manifest.csv"
    caminho.touch()
    linha = dict.fromkeys(COLUNAS, "")
    linha.update(codigo_ibge="4300001", mensagem_erro="Atenção\nsegunda linha")
    manifesto.acrescentar(caminho, linha)
    manifesto.acrescentar(caminho, linha)
    assert manifesto.COLUNAS_MANIFESTO == COLUNAS
    with caminho.open(encoding="utf-8", newline="") as arquivo:
        assert next(csv.reader(arquivo)) == COLUNAS
    assert manifesto.ler(caminho) == [linha, linha]


@pytest.mark.parametrize("extra", [False, True])
def test_manifesto_chaves_erradas(tmp_path, extra):
    linha = dict.fromkeys(COLUNAS, "")
    if extra:
        linha["outra"] = ""
    else:
        del linha["fase"]
    with pytest.raises(ValueError):
        manifesto.acrescentar(tmp_path / "manifest.csv", linha)
