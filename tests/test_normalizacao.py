from tcc_a11y.normalizacao import (
    forma_comparacao, normalizar_texto, rotulos_dominio,
)


def test_normalizar_santana():
    assert normalizar_texto("Sant'Ana do Livramento") == "santana do livramento"


def test_normalizar_acentos():
    assert normalizar_texto("São José do Hortêncio") == "sao jose do hortencio"


def test_normalizar_hifen():
    assert normalizar_texto("Não-Me-Toque") == "nao-me-toque"


def test_forma_hifen():
    assert forma_comparacao("Não-Me-Toque") == "nao me toque"


def test_forma_pontuacao():
    assert forma_comparacao("Prefeitura de Ijuí - RS") == "prefeitura de ijui rs"


def test_rotulos_santa_maria():
    assert rotulos_dominio("santa maria") == {
        "junto": "santamaria", "hifen": "santa-maria",
        "sem_preposicoes": "santamaria",
    }


def test_rotulos_livramento():
    assert rotulos_dominio("santana do livramento") == {
        "junto": "santanadolivramento", "hifen": "santana-do-livramento",
        "sem_preposicoes": "santanalivramento",
    }


def test_rotulos_nao_me_toque():
    assert rotulos_dominio("nao-me-toque") == {
        "junto": "naometoque", "hifen": "nao-me-toque",
        "sem_preposicoes": "naometoque",
    }
