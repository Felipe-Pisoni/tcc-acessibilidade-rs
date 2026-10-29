from copy import deepcopy
import math
from pathlib import Path

import numpy as np
import pytest
from scipy.stats import spearmanr

from tcc_a11y import util
from tcc_a11y.analise import associacao
from tcc_a11y.analise.associacao import (
    cenarios, classificar_rho, familia, gravar_associacao, holm,
    spearman_bootstrap, variaveis_municipais,
)
from tcc_a11y.analise.medidas import Medidas


@pytest.fixture
def base_associacao(cfg):
    cfg["analise"]["n_bootstrap"] = 30
    municipios = [dict(codigo_ibge=f"{4300000 + i:07d}", categoria="analisado",
                       m1_nota=float((i * 7) % 19), m2_regras_wcag=i % 4,
                       m2b_regras_boa_pratica=i % 3, m3_densidade_wcag=float(i ** 2),
                       tls_invalido=int(i == 1), iframe_dominante=int(i == 2))
                  for i in range(20)]
    variaveis = {"populacao": {m["codigo_ibge"]: float(i + 1) for i, m in enumerate(municipios)},
                 "idese": {m["codigo_ibge"]: float((i * 3) % 19) for i, m in enumerate(municipios)}}
    return municipios, variaveis, cfg


def test_holm_valores():
    assert holm([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])


def test_holm_teto():
    assert holm([0.5, 0.6]) == [1.0, 1.0]
    assert holm([]) == []


@pytest.mark.parametrize("rho,esperado", [(0.09, "desprezivel"), (-0.10, "fraca"),
                                         (0.30, "moderada"), (-0.50, "forte")])
def test_classificar_rho(rho, esperado):
    assert classificar_rho(rho, [0.10, 0.30, 0.50]) == esperado
    assert classificar_rho(0.09, [0.01, 0.02, 0.03]) == "forte"


def test_spearman_monotono():
    x = list(range(1, 21))
    resultado = spearman_bootstrap(x, [v ** 3 for v in x], 20261029, 100)
    assert resultado["rho"] == 1.0
    assert (resultado["ic_inf"], resultado["ic_sup"]) == pytest.approx((1.0, 1.0))
    assert resultado["n"] == 20


def test_spearman_descarta_ausentes():
    x, y = list(range(20)), list(range(20))
    x[1], y[4] = None, None
    assert spearman_bootstrap(x, y, 1, 30)["n"] == 18
    x[2] = float("nan")
    assert spearman_bootstrap(x, y, 1, 30)["n"] == 17


def test_bootstrap_reprodutivel():
    x, y = list(range(20)), [i % 7 for i in range(20)]
    assert spearman_bootstrap(x, y, 42, 100) == spearman_bootstrap(x, y, 42, 100)
    rng = np.random.default_rng(42)
    rhos = []
    for _ in range(100):
        indices = rng.integers(0, 20, 20)
        rhos.append(spearmanr(np.array(x)[indices], np.array(y)[indices]).statistic)
    resultado = spearman_bootstrap(x, y, 42, 100)
    assert [resultado["ic_inf"], resultado["ic_sup"]] == pytest.approx(np.percentile(rhos, [2.5, 97.5]))
    assert resultado["p"] == spearmanr(x, y).pvalue


def test_spearman_degenerado():
    for x, y in [([], []), ([None], [1]), ([1], [2]), ([1] * 4, [1, 2, 3, 4])]:
        resultado = spearman_bootstrap(x, y, 1, 10)
        assert math.isnan(resultado["rho"])
        assert math.isnan(resultado["ic_inf"])
        assert math.isnan(resultado["ic_sup"])


def test_familia_ordem_holm(base_associacao):
    municipios, variaveis, cfg = base_associacao
    linhas = familia(municipios, variaveis, cfg)
    assert [(l["variavel"], l["desfecho"]) for l in linhas] == [
        (v, d) for v in variaveis for d in ("m1_nota", "m2_regras_wcag", "m3_densidade_wcag")]
    assert [l["p_holm"] for l in linhas] == holm([l["p"] for l in linhas])
    assert [l["hipotese_principal"] for l in linhas] == [True, False, False, False, False, False]
    assert list(linhas[0]) == ["variavel", "desfecho", "n", "rho", "ic_inf", "ic_sup",
                               "p", "p_holm", "intensidade", "hipotese_principal"]


def test_variavel_ausente(base_associacao, monkeypatch):
    municipios, variaveis, cfg = base_associacao
    populacao = variaveis["populacao"]
    codigos = list(populacao)
    monkeypatch.setattr(associacao, "carregar_populacao", lambda *args: populacao)
    monkeypatch.setattr(associacao, "carregar_idese", lambda *args: variaveis["idese"])
    monkeypatch.setattr(associacao, "carregar_receitas", lambda *args: {
        c: None if c == codigos[0] else 1000.0 for c in codigos})
    resultado = variaveis_municipais(cfg, Path("data"))
    assert list(resultado) == ["populacao", "idese", "receita_pc"]
    assert codigos[0] not in resultado["receita_pc"]
    assert resultado["receita_pc"][codigos[1]] == 1000.0 / populacao[codigos[1]]
    linhas = familia(municipios, resultado, cfg)
    assert [l["n"] for l in linhas] == [20] * 6 + [19] * 3


def test_cenarios(base_associacao):
    municipios, _, _ = base_associacao
    municipios += [{**municipios[0], "codigo_ibge": "4310207", "categoria": "sem_conteudo"},
                   {**municipios[0], "codigo_ibge": "4314902", "categoria": "sem_execucao_valida"}]
    original = deepcopy(municipios)
    resultado = cenarios(Medidas(municipios, [], [], []))
    assert list(resultado) == ["principal", "a_com_sem_conteudo", "b_sem_iframe_dominante",
                               "c_m2_com_boa_pratica", "d_sem_tls_invalido"]
    for nome, linhas in resultado.items():
        categorias = {l["categoria"] for l in linhas}
        assert categorias == ({"analisado", "sem_conteudo"} if nome == "a_com_sem_conteudo" else {"analisado"})
    assert len(resultado["principal"]) == 20
    assert len(resultado["b_sem_iframe_dominante"]) == 19
    assert len(resultado["d_sem_tls_invalido"]) == 19
    assert all(not l["tls_invalido"] for l in resultado["d_sem_tls_invalido"])
    assert all(not l["iframe_dominante"] for l in resultado["b_sem_iframe_dominante"])
    assert [l["m2_regras_wcag"] for l in resultado["c_m2_com_boa_pratica"]] == [
        l["m2_regras_wcag"] + l["m2b_regras_boa_pratica"] for l in municipios[:20]]
    assert municipios == original


def test_gravar_associacao(base_associacao, tmp_path):
    municipios, variaveis, cfg = base_associacao
    variaveis["idese"].pop(municipios[0]["codigo_ibge"])
    medidas = Medidas(municipios, [], [], [])
    pasta = tmp_path / "analise"
    gravar_associacao(medidas, variaveis, cfg, pasta)
    assert sorted(p.name for p in pasta.iterdir()) == [
        "correlacao_variaveis.csv", "spearman.csv", "variaveis_municipais.csv"]
    linhas = util.ler_csv(pasta / "spearman.csv")
    assert len(linhas) == 30
    assert next(iter(linhas[0])) == "cenario"
    for nome, membros in cenarios(medidas).items():
        esperado = familia(membros, variaveis, cfg)
        assert [float(l["p_holm"]) for l in linhas if l["cenario"] == nome] == [l["p_holm"] for l in esperado]
    correlacoes = util.ler_csv(pasta / "correlacao_variaveis.csv")
    assert len(correlacoes) == 1
    assert list(correlacoes[0]) == ["variavel_a", "variavel_b", "n", "rho"]
    assert correlacoes[0]["n"] == "19"
    tabela = util.ler_csv(pasta / "variaveis_municipais.csv")
    assert list(tabela[0]) == ["codigo_ibge", "populacao", "idese"]
    assert len(tabela) == 20
    assert tabela[0]["idese"] == ""
    anterior = {p.name: p.read_bytes() for p in pasta.iterdir()}
    gravar_associacao(medidas, variaveis, cfg, pasta)
    assert {p.name: p.read_bytes() for p in pasta.iterdir()} == anterior
