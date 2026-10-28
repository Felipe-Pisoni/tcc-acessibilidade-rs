"""Conferência empírica da cobertura e dos metadados instalados."""

import json
from pathlib import Path
import subprocess

import pytest

from tcc_a11y import cobertura, mapeamento
from tcc_a11y.util import ler_csv


pytestmark = pytest.mark.integracao


@pytest.fixture(scope="module")
def esperadas():
    return cobertura.carregar_esperadas()


@pytest.fixture(scope="module")
def metadados():
    resultado = subprocess.run(
        ["node", "lighthouse/mapeamento.mjs"], capture_output=True, encoding="utf-8", check=True,
    )
    return json.loads(resultado.stdout)


@pytest.fixture(scope="module")
def referencia():
    from tcc_a11y.config import carregar_config

    return cobertura.rodar_referencia(carregar_config())


def test_esperadas_sem_desativadas(esperadas):
    assert len(cobertura.DESATIVADAS_LH_13_5) == 16
    assert set(esperadas["desativadas_no_lighthouse"]) == cobertura.DESATIVADAS_LH_13_5
    assert not set(esperadas["executadas"]) & cobertura.DESATIVADAS_LH_13_5


def test_esperadas_com_habilitadas(esperadas):
    assert cobertura.HABILITADAS_LH_13_5 <= set(esperadas["executadas"])


def test_empirico_igual_estatico(referencia, metadados):
    estatico = {
        regra["id"] for regra in metadados["regras"]
        if set(regra["tags"]) & {"wcag2a", "wcag2aa"}
        and not set(regra["tags"]) & {"experimental", "deprecated"}
    }
    estatico = (estatico | cobertura.HABILITADAS_LH_13_5) - cobertura.DESATIVADAS_LH_13_5
    empirico = cobertura.regras_executadas(referencia)
    assert empirico == estatico, (
        f"Só empírico: {sorted(empirico - estatico)}; só estático: {sorted(estatico - empirico)}"
    )


def test_axe_versao_igual_lock(referencia, esperadas):
    with Path("package-lock.json").open(encoding="utf-8") as arquivo:
        lock = json.load(arquivo)
    with Path("node_modules/axe-core/package.json").open(encoding="utf-8") as arquivo:
        instalado = json.load(arquivo)
    assert referencia["version"] == esperadas["axe"] == instalado["version"] == lock["packages"]["node_modules/axe-core"]["version"]


def test_validar_cobertura_real(cfg):
    cobertura.validar_cobertura(cfg)


def test_mapear_real(cfg, tmp_path, esperadas, metadados):
    resultado = mapeamento.gerar_mapeamentos(cfg, tmp_path)
    regras = ler_csv(tmp_path / "mappings/cobertura_regras.csv")
    relacoes = ler_csv(tmp_path / "mappings/auditoria_wcag.csv")
    assert len(regras) == len(metadados["regras"])
    assert {linha["regra"] for linha in regras if linha["executada"] == "sim"} == set(esperadas["executadas"])
    assert {linha["regra"] for linha in regras if linha["motivo_nao_executada"] == "desativada_no_lighthouse"} == cobertura.DESATIVADAS_LH_13_5
    assert sum(linha["classe"] == "manual" for linha in relacoes) == 10
    assert resultado["auditoria_wcag"] == relacoes
    refs = {linha["id"]: linha for linha in metadados["auditorias"]}
    for regra in regras:
        if regra["tem_auditoria_lhr"] == "sim":
            assert regra["peso_score"] == str(refs[regra["regra"]]["peso"])
            assert regra["grupo_lhr"] == refs[regra["regra"]]["grupo"]
    for linha in relacoes:
        assert linha["auditoria"] in refs
        assert linha["classe"] == "manual" or linha["auditoria"] in esperadas["executadas"]
