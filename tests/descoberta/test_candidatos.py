from dataclasses import FrozenInstanceError

import pytest

from tcc_a11y.descoberta.candidatos import (
    Candidato, gerar_candidatos, hosts_variantes,
)


def test_candidatos_santa_maria_sem_wikidata():
    assert gerar_candidatos("santa maria", []) == [
        Candidato("https://santamaria.rs.gov.br/", "santamaria.rs.gov.br",
                  "padrao_junto+padrao_sem_preposicoes"),
        Candidato("https://www.santamaria.rs.gov.br/", "www.santamaria.rs.gov.br",
                  "padrao_junto+padrao_sem_preposicoes"),
        Candidato("https://santa-maria.rs.gov.br/", "santa-maria.rs.gov.br", "padrao_hifen"),
        Candidato("https://www.santa-maria.rs.gov.br/", "www.santa-maria.rs.gov.br", "padrao_hifen"),
    ]


def test_candidatos_livramento_wikidata():
    candidatos = gerar_candidatos("santana do livramento", [
        "http://www.sdolivramento.com.br/prefeitura/index.php",
    ])
    assert len(candidatos) == 9
    assert candidatos[:3] == [
        Candidato("https://www.sdolivramento.com.br/prefeitura/index.php",
                  "www.sdolivramento.com.br", "wikidata"),
        Candidato("https://sdolivramento.com.br/", "sdolivramento.com.br", "wikidata"),
        Candidato("https://www.sdolivramento.com.br/", "www.sdolivramento.com.br", "wikidata"),
    ]
    assert [c.url for c in candidatos[3:]] == [
        "https://santanadolivramento.rs.gov.br/",
        "https://www.santanadolivramento.rs.gov.br/",
        "https://santana-do-livramento.rs.gov.br/",
        "https://www.santana-do-livramento.rs.gov.br/",
        "https://santanalivramento.rs.gov.br/",
        "https://www.santanalivramento.rs.gov.br/",
    ]


def test_candidatos_duas_p856():
    candidatos = gerar_candidatos("ijui", [
        "http://www.zeta.com.br/portal?pagina=inicio",
        "http://ALFA.com.br/prefeitura",
    ])
    assert {c.host for c in candidatos} >= {"www.zeta.com.br", "alfa.com.br"}
    assert candidatos[0].url == "https://alfa.com.br/prefeitura"
    assert candidatos[3].url == "https://www.zeta.com.br/portal?pagina=inicio"


def test_candidatos_ijui_funde_origens():
    candidatos = gerar_candidatos("ijui", ["https://www.ijui.rs.gov.br"])
    assert len(candidatos) == 2
    assert {c.url for c in candidatos} == {
        "https://www.ijui.rs.gov.br/", "https://ijui.rs.gov.br/",
    }
    assert all(c.origem == "wikidata+padrao_junto+padrao_hifen+padrao_sem_preposicoes"
               for c in candidatos)


def test_candidatos_deduplicam_host_e_caminho_vazio():
    candidatos = gerar_candidatos("ijui", [
        "http://WWW.IJUI.RS.GOV.BR", "https://www.ijui.rs.gov.br/",
    ])
    assert len(candidatos) == 2
    with pytest.raises(FrozenInstanceError):
        candidatos[0].url = "https://outro.com.br/"


def test_hosts_variantes():
    assert hosts_variantes("santana do livramento") == frozenset({
        "santanadolivramento.rs.gov.br", "santana-do-livramento.rs.gov.br",
        "santanalivramento.rs.gov.br",
    })
