from collections import Counter
from copy import deepcopy

import numpy as np
import pytest

from tcc_a11y import util
from tcc_a11y.analise.medidas import Medidas
from tcc_a11y.analise.plataforma import (
    comparar_medidas, gravar_plataforma, jaccard, matriz_jaccard,
    selecionar_subamostra, similaridade, teste_permutacao as permutar,
)


@pytest.fixture
def base_plataforma(cfg):
    cfg["analise"]["n_bootstrap"] = 100
    cfg["analise"]["n_permutacoes"] = 99
    municipios = [dict(
        codigo_ibge=f"{4300000 + i:07d}", nome=f"Município {i}", categoria="analisado",
        m1_nota=float(50 + i), m2_regras_wcag=30 - i, m3_densidade_wcag=float(i),
        plataforma="atende.net" if i % 5 == 0 else "nao_identificado",
        tradutor_libras=int(i % 3 == 0),
    ) for i in range(30)]
    portais = {m["codigo_ibge"]: f"https://municipio{i}.rs.gov.br/"
               for i, m in enumerate(municipios)}
    return municipios, portais, cfg


def test_jaccard():
    a, b = frozenset({"a", "b"}), frozenset({"b", "c"})
    assert jaccard(a, b) == pytest.approx(1 / 3)
    assert jaccard(frozenset(), frozenset()) == 1.0
    conjuntos = [a, b, frozenset(), frozenset()]
    esperado = [[jaccard(x, y) for y in conjuntos] for x in conjuntos]
    np.testing.assert_allclose(matriz_jaccard(conjuntos), esperado)
    assert matriz_jaccard([]).shape == (0, 0)
    np.testing.assert_array_equal(matriz_jaccard([frozenset()] * 3), np.ones((3, 3)))
    muitas = frozenset(str(i) for i in range(300))
    np.testing.assert_array_equal(matriz_jaccard([muitas, muitas]), np.ones((2, 2)))


def test_similaridade():
    matriz = matriz_jaccard([frozenset({r}) for r in ["a", "a", "b", "c"]])
    assert similaridade(matriz, np.array([True, True, False, False])) == (1.0, 0.0)


def test_permutacao_extrema():
    conjuntos = [frozenset({"a"})] * 6 + [frozenset({str(i)}) for i in range(30)]
    matriz = matriz_jaccard(conjuntos)
    grupo = np.array([True] * 6 + [False] * 30)
    resultado = permutar(matriz, grupo, 20261029, 999)
    assert resultado == permutar(matriz, grupo, 20261029, 999)
    assert resultado["p"] <= 0.01
    assert resultado["dentro"] == resultado["diferenca"] == 1.0
    assert resultado["entre"] == 0.0
    assert (resultado["n_grupo"], resultado["n_fora"], resultado["n_perm"]) == (6, 30, 999)


def test_permutacao_formula():
    matriz = matriz_jaccard([frozenset({r}) for r in ["a", "a", "b", "b", "c"]])
    grupo = np.array([True, True, True, False, False])
    dentro, entre = similaridade(matriz, grupo)
    rng = np.random.default_rng(42)
    excedentes = 0
    for _ in range(99):
        d, e = similaridade(matriz, rng.permutation(grupo))
        excedentes += d - e >= dentro - entre
    assert permutar(matriz, grupo, 42, 99)["p"] == (1 + excedentes) / 100


def test_comparar_medidas(cfg):
    cfg["analise"]["n_bootstrap"] = 100
    municipios = [dict(categoria="analisado", plataforma="atende.net" if i < 2 else "outra",
                       m1_nota=v, m2_regras_wcag=v, m3_densidade_wcag=v)
                  for i, v in enumerate([80, 90, 60, 70, 80])]
    municipios.append(dict(municipios[0], categoria="sem_conteudo", m1_nota=0))
    linhas = comparar_medidas(municipios, "atende.net", cfg)
    assert [l["medida"] for l in linhas] == ["m1_nota", "m2_regras_wcag", "m3_densidade_wcag"]
    for linha in linhas:
        assert linha["diferenca_medianas"] == 15.0
        assert (linha["n_grupo"], linha["n_demais"]) == (2, 3)
        assert [linha[c] for c in ["q1_grupo", "mediana_grupo", "q3_grupo"]] == [82.5, 85, 87.5]
        assert [linha[c] for c in ["q1_demais", "mediana_demais", "q3_demais"]] == [65, 70, 75]
    rng = np.random.default_rng(cfg["analise"]["semente"])
    diferencas = [np.median(rng.choice([80, 90], 2, replace=True))
                  - np.median(rng.choice([60, 70, 80], 3, replace=True)) for _ in range(100)]
    assert [linhas[0]["ic_inf"], linhas[0]["ic_sup"]] == pytest.approx(np.percentile(diferencas, [2.5, 97.5]))
    assert comparar_medidas(municipios, "atende.net", cfg) == linhas


def test_subamostra(base_plataforma):
    municipios, portais, cfg = base_plataforma
    original = deepcopy(municipios)
    municipios = list(reversed(municipios))
    municipios.append(dict(municipios[0], codigo_ibge="4399999", categoria="sem_conteudo", m1_nota=0))
    linhas = selecionar_subamostra(municipios, portais, cfg)
    assert len(linhas) == 12
    assert Counter(l["tercil"] for l in linhas) == {1: 4, 2: 4, 3: 4}
    assert sum(l["plataforma"] == "atende.net" for l in linhas) >= 2
    assert sum(l["tradutor_libras"] == 1 for l in linhas) >= 2
    assert linhas == selecionar_subamostra(original, portais, cfg)
    codigos = [l["codigo_ibge"] for l in linhas]
    assert codigos == sorted(set(codigos))
    assert len({l["semente_usada"] for l in linhas}) == 1
    assert all(l["url_coleta"] == portais[l["codigo_ibge"]] for l in linhas)
    assert all(l["tercil"] == (int(l["codigo_ibge"]) - 4300000) * 3 // 30 + 1 for l in linhas)
    assert original == list(reversed(municipios[:-1]))


def test_subamostra_repete_semente(base_plataforma):
    municipios, portais, cfg = base_plataforma

    def sortear(semente):
        rng = np.random.default_rng(semente)
        indices = [int(i) for tercil in range(3)
                   for i in rng.choice(np.arange(tercil * 10, (tercil + 1) * 10), 4, replace=False)]
        valido = (sum(municipios[i]["plataforma"] == "atende.net" for i in indices) >= 2
                  and sum(municipios[i]["tradutor_libras"] == 1 for i in indices) >= 2)
        return indices, valido

    inicial = next(s for s in range(1000) if not sortear(s)[1])
    usada = next(s for s in range(inicial + 1, inicial + 101) if sortear(s)[1])
    cfg["analise"]["semente"] = inicial
    linhas = selecionar_subamostra(municipios, portais, cfg)
    assert {l["semente_usada"] for l in linhas} == {usada}
    assert [l["codigo_ibge"] for l in linhas] == sorted(
        municipios[i]["codigo_ibge"] for i in sortear(usada)[0])


def test_gravar_plataforma(base_plataforma, tmp_path):
    municipios, portais, cfg = base_plataforma
    regras = [dict(codigo_ibge=m["codigo_ibge"], regra="a", classe="boa_pratica")
              for m in municipios if m["plataforma"] == "atende.net"]
    regras += [dict(codigo_ibge=m["codigo_ibge"], regra="b", classe="experimental")
               for m in municipios if m["plataforma"] != "atende.net"]
    regras += [dict(codigo_ibge=m["codigo_ibge"], regra="c", classe="sem_mapeamento")
               for m in municipios]
    excluido = dict(municipios[0], codigo_ibge="4399999", categoria="sem_conteudo")
    medidas = Medidas([*municipios, excluido], regras, [], [])
    pasta = tmp_path / "analise"
    gravar_plataforma(medidas, cfg, portais, pasta)
    assert sorted(p.name for p in pasta.iterdir()) == [
        "plataforma.csv", "plataforma_similaridade.csv", "subamostra_manual.csv"]
    assert len(util.ler_csv(pasta / "plataforma.csv")) == 3
    assert len(util.ler_csv(pasta / "subamostra_manual.csv")) == 12
    resultado = util.ler_csv(pasta / "plataforma_similaridade.csv")
    assert len(resultado) == 1
    assert float(resultado[0]["dentro"]) == 1.0
    assert float(resultado[0]["entre"]) == 0.0
    assert resultado[0]["n_grupo"] == "6"
    assert resultado[0]["n_fora"] == "24"
    anterior = {p.name: p.read_bytes() for p in pasta.iterdir()}
    gravar_plataforma(medidas, cfg, portais, pasta)
    assert anterior == {p.name: p.read_bytes() for p in pasta.iterdir()}
