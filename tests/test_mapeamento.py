"""Classificação WCAG e validação do inventário empírico."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tcc_a11y import cobertura, mapeamento


def test_tag_1_1_1():
    assert mapeamento.criterio_de_tag("wcag111") == "1.1.1"


def test_tag_1_4_10():
    assert mapeamento.criterio_de_tag("wcag1410") == "1.4.10"


def test_tag_2_4_11():
    assert mapeamento.criterio_de_tag("wcag2411") == "2.4.11"


def test_tag_2_5_8():
    assert mapeamento.criterio_de_tag("wcag258") == "2.5.8"


@pytest.mark.parametrize("tag", ["wcag2a", "wcag22aa", "wcag12", "wcag111x", "wcag١١١"])
def test_tag_sem_criterio(tag):
    assert mapeamento.criterio_de_tag(tag) is None


def test_nivel_aa_22():
    assert mapeamento.classificar_tags(["wcag22aa", "wcag258"]) == {
        "criterios": ["2.5.8"], "nivel": "AA", "versao_wcag": "2.2", "classe": "wcag",
    }


@pytest.mark.parametrize("tag,nivel,versao", [
    ("wcag2a", "A", "2.0"), ("wcag21a", "A", "2.1"), ("wcag22a", "A", "2.2"),
    ("wcag2aa", "AA", "2.0"), ("wcag21aa", "AA", "2.1"), ("wcag2aaa", "AAA", "2.0"),
])
def test_niveis(tag, nivel, versao):
    resultado = mapeamento.classificar_tags([tag])
    assert (resultado["nivel"], resultado["versao_wcag"]) == (nivel, versao)


def test_best_practice():
    assert mapeamento.classificar_tags(["best-practice"]) == {
        "criterios": [], "nivel": "", "versao_wcag": "", "classe": "boa_pratica",
    }


def test_experimental():
    resultado = mapeamento.classificar_tags(["experimental", "wcag2a", "wcag131"])
    assert resultado["classe"] == "experimental"
    assert resultado["criterios"] == ["1.3.1"]


def test_regras_executadas():
    assert cobertura.regras_executadas({
        "violations": [{"id": "a"}], "incomplete": [{"id": "b"}],
        "passes": [{"id": "a"}, {"id": "c"}], "notApplicable": [{"id": "d"}],
    }) == {"a", "b", "c", "d"}


@pytest.fixture
def referencia_falsa(monkeypatch):
    esperado = {"axe": "4.14.0", "executadas": ["image-alt", "label"]}
    referencia = {"version": "4.14.0", "passes": [{"id": "image-alt"}, {"id": "label"}]}
    monkeypatch.setattr(cobertura, "carregar_esperadas", lambda: esperado)
    monkeypatch.setattr(cobertura, "rodar_referencia", lambda cfg: referencia)
    return referencia


def test_validar_diverge(referencia_falsa):
    referencia_falsa["passes"].append({"id": "regra-extra"})
    referencia_falsa["passes"].remove({"id": "label"})
    with pytest.raises(cobertura.CoberturaDivergente) as erro:
        cobertura.validar_cobertura({})
    assert "regra-extra" in str(erro.value)
    assert "label" in str(erro.value)


def test_validar_axe_diferente(referencia_falsa):
    referencia_falsa["version"] = "outra"
    with pytest.raises(cobertura.CoberturaDivergente, match="axe"):
        cobertura.validar_cobertura({})


def test_validar_igual(referencia_falsa):
    assert cobertura.validar_cobertura({}) is None


@pytest.mark.parametrize("defeito", ["desativada", "habilitada_ausente", "versao"])
def test_gerar_rejeita_divergencias(monkeypatch, defeito):
    gravados = []
    monkeypatch.setattr(cobertura, "gravar_atomico", lambda *args: gravados.append(args))
    regras = set(cobertura.HABILITADAS_LH_13_5)
    if defeito == "desativada":
        regras.add("area-alt")
    if defeito == "habilitada_ausente":
        regras.remove("accesskeys")
    referencia = {"version": "outra" if defeito == "versao" else "4.14.0",
                  "passes": [{"id": regra} for regra in regras]}
    monkeypatch.setattr(cobertura, "rodar_referencia", lambda cfg: referencia)
    monkeypatch.setattr(cobertura.ambiente, "versoes_instaladas", lambda cfg: {"axe": "4.14.0", "lighthouse": "13.5.0"})
    with pytest.raises(cobertura.CoberturaDivergente):
        cobertura.gerar_esperadas({})
    assert not gravados


def test_gerar_e_carregar_esperadas(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    referencia = {"version": "4.14.0", "notApplicable": [
        {"id": regra} for regra in cobertura.HABILITADAS_LH_13_5
    ]}
    monkeypatch.setattr(cobertura, "rodar_referencia", lambda cfg: referencia)
    monkeypatch.setattr(cobertura.ambiente, "versoes_instaladas", lambda cfg: {"axe": "4.14.0", "lighthouse": "13.5.0"})
    esperado = cobertura.gerar_esperadas({})
    assert cobertura.carregar_esperadas() == esperado
    assert esperado == {
        "lighthouse": "13.5.0", "axe": "4.14.0",
        "executadas": sorted(cobertura.HABILITADAS_LH_13_5),
        "desativadas_no_lighthouse": sorted(cobertura.DESATIVADAS_LH_13_5),
    }


def test_regra_dois_criterios_nao_duplica():
    auditorias = [{"auditoria": "regra", "n_elementos": 9}, {"auditoria": "outra", "n_elementos": 3}]
    relacoes = [
        {"auditoria": "regra", "criterio": "1.1.1"},
        {"auditoria": "regra", "criterio": "1.3.1"},
        {"auditoria": "regra", "criterio": "1.1.1"},
        {"auditoria": "outra", "criterio": "1.1.1"},
        {"auditoria": "ausente", "criterio": "1.1.1"},
    ]
    assert mapeamento.resumo_por_criterio(auditorias, relacoes) == [
        {"criterio": "1.1.1", "n_auditorias": 2},
        {"criterio": "1.3.1", "n_auditorias": 1},
    ]


def test_mapear_sem_coleta(monkeypatch):
    metadados = {
        "regras": [
            {"id": "regra", "tags": ["wcag2a", "wcag111", "wcag131"]},
            {"id": "pratica", "tags": ["best-practice"]},
            {"id": "sem-auditoria", "tags": ["wcag2a", "wcag111"]},
            {"id": "area-alt", "tags": ["wcag2a", "wcag111"]},
            {"id": "fora", "tags": ["wcag21aa", "wcag1410"]},
        ],
        "auditorias": [
            {"id": identificador, "peso": peso, "grupo": grupo, "manual": manual}
            for identificador, peso, grupo, manual in [
                ("regra", 7, "grupo", False), ("pratica", 3, "outro", False),
                ("area-alt", 0, "grupo", False), ("revisao", 0, "", True),
            ]
        ],
    }
    monkeypatch.setattr(mapeamento, "carregar_esperadas", lambda: {
        "executadas": ["regra", "pratica", "sem-auditoria"],
        "desativadas_no_lighthouse": ["area-alt"],
    })
    monkeypatch.setattr(mapeamento.subprocess, "run", lambda *args, **kwargs: SimpleNamespace(stdout=json.dumps(metadados)))
    monkeypatch.setattr(Path, "mkdir", lambda *args, **kwargs: None)
    gravados = {}
    monkeypatch.setattr(mapeamento, "escrever_csv", lambda caminho, linhas, colunas: gravados.update({caminho.name: linhas}))
    resultado = mapeamento.gerar_mapeamentos({})
    assert resultado["cobertura_regras"] == gravados["cobertura_regras.csv"]
    regras = {linha["regra"]: linha for linha in resultado["cobertura_regras"]}
    assert len(regras) == 5
    assert regras["area-alt"]["motivo_nao_executada"] == "desativada_no_lighthouse"
    assert regras["fora"]["motivo_nao_executada"] == "fora_das_tags"
    assert regras["sem-auditoria"]["tem_auditoria_lhr"] == "não"
    assert regras["regra"]["peso_score"] == 7
    assert regras["regra"]["grupo_lhr"] == "grupo"
    assert resultado["auditoria_wcag"] == [
        {"auditoria": "pratica", "criterio": "", "nivel": "", "versao_wcag": "", "classe": "boa_pratica"},
        {"auditoria": "regra", "criterio": "1.1.1", "nivel": "A", "versao_wcag": "2.0", "classe": "wcag"},
        {"auditoria": "regra", "criterio": "1.3.1", "nivel": "A", "versao_wcag": "2.0", "classe": "wcag"},
        {"auditoria": "revisao", "criterio": "", "nivel": "", "versao_wcag": "", "classe": "manual"},
    ]
