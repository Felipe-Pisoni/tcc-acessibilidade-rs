from datetime import datetime, timedelta, timezone
import re

import pytest

from tcc_a11y.util import (
    acrescentar_csv, agora_utc_iso, escrever_csv, gravar_atomico,
    host_sem_www, ler_csv, normalizar_url, sha256_arquivo, sha256_bytes,
    timestamp_arquivo,
)


def test_texto_bem_formado():
    from tcc_a11y.util import texto_bem_formado
    assert texto_bem_formado("a\ud83d") == "a�"
    assert texto_bem_formado("a😀") == "a😀"
    assert texto_bem_formado("\ud83d\ude00") == "😀"


def test_csv_saneia_surrogate(tmp_path):
    caminho = tmp_path / "dados.csv"
    acrescentar_csv(caminho, {"nome": "x\ud83d"}, ["nome"])
    assert ler_csv(caminho) == [{"nome": "x�"}]
    escrever_csv(caminho, [{"nome": "x\ud83d"}], ["nome"])
    assert ler_csv(caminho) == [{"nome": "x�"}]


def test_csv_pesquisador_coluna_ausente(tmp_path):
    from tcc_a11y.util import ler_csv_pesquisador
    caminho = tmp_path / "dados.csv"
    caminho.write_text("nome\nIjuí\n", encoding="utf-8")
    with pytest.raises(ValueError, match="codigo_ibge"):
        ler_csv_pesquisador(caminho, ["codigo_ibge"])


def test_timestamp_formato():
    assert re.fullmatch(r"\d{8}T\d{6}Z", timestamp_arquivo())
    dt = datetime(2026, 10, 28, 11, 3, 12, tzinfo=timezone(timedelta(hours=-3)))
    assert timestamp_arquivo(dt) == "20261028T140312Z"


def test_agora_utc_formato():
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", agora_utc_iso())


def test_sha256_abc(tmp_path):
    esperado = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert sha256_bytes(b"abc") == esperado
    caminho = tmp_path / "dados"
    caminho.write_bytes(b"abc")
    assert sha256_arquivo(caminho) == esperado


def test_gravar_atomico_sem_tmp(tmp_path):
    caminho = tmp_path / "dados"
    gravar_atomico(caminho, b"antes")
    gravar_atomico(caminho, b"depois")
    assert caminho.read_bytes() == b"depois"
    assert not (tmp_path / "dados.tmp").exists()


def test_escrever_csv_atomico(tmp_path):
    caminho = tmp_path / "dados.csv"
    linhas = [{"ibge": "4300001", "nome": "Ijuí\nRS"}]
    escrever_csv(caminho, linhas, ["ibge", "nome"])
    assert ler_csv(caminho) == linhas
    assert not (tmp_path / "dados.csv.tmp").exists()


def test_acrescentar_csv_cabecalho_unico(tmp_path):
    caminho = tmp_path / "dados.csv"
    acrescentar_csv(caminho, {"nome": "Ijuí"}, ["nome"])
    acrescentar_csv(caminho, {"nome": "Estrela"}, ["nome"])
    assert ler_csv(caminho) == [{"nome": "Ijuí"}, {"nome": "Estrela"}]
    assert caminho.read_text(encoding="utf-8").count("nome") == 1


def test_acrescentar_csv_arquivo_vazio(tmp_path):
    caminho = tmp_path / "dados.csv"
    caminho.touch()
    acrescentar_csv(caminho, {"nome": "Ijuí"}, ["nome"])
    assert ler_csv(caminho) == [{"nome": "Ijuí"}]


@pytest.mark.parametrize("linha", [{"outra": "x"}, {"nome": "x", "extra": "y"}])
def test_acrescentar_csv_chaves_erradas(tmp_path, linha):
    with pytest.raises(ValueError):
        acrescentar_csv(tmp_path / "dados.csv", linha, ["nome"])


def test_acrescentar_csv_sem_terminador(tmp_path):
    caminho = tmp_path / "dados.csv"
    caminho.write_bytes(b"nome\nEstrela")
    acrescentar_csv(caminho, {"nome": "Ijuí"}, ["nome"])
    assert ler_csv(caminho) == [{"nome": "Estrela"}, {"nome": "Ijuí"}]


def test_acrescentar_csv_campo_com_quebra(tmp_path):
    caminho = tmp_path / "dados.csv"
    linha = {"nome": "Ijuí\nRS"}
    acrescentar_csv(caminho, linha, ["nome"])
    assert ler_csv(caminho) == [linha]


@pytest.mark.parametrize("entrada", ["https://WWW.Ijui.rs.gov.br:443/x", "WWW.Ijui.rs.gov.br:443"])
def test_host_sem_www(entrada):
    assert host_sem_www(entrada) == "ijui.rs.gov.br"


@pytest.mark.parametrize(("entrada", "esperado"), [
    ("HTTPS://Ijui.RS.gov.br:443", "https://ijui.rs.gov.br/"),
    ("HTTP://EXEMPLO.COM:80?x=A", "http://exemplo.com/?x=A"),
    ("https://EXEMPLO.COM:8443/X?q=Y#Z", "https://exemplo.com:8443/X?q=Y#Z"),
])
def test_normalizar_url(entrada, esperado):
    assert normalizar_url(entrada) == esperado
