from math import sqrt

import pytest

from tcc_a11y import util
from tcc_a11y.analise.descritiva import (
    comparacao_bruto_densidade, gravar_descritiva, resumo_medidas,
    tabela_criterios, tabela_grupos, tabela_impactos, tabela_incompletas,
    tabela_principios, tabela_regras,
)
from tcc_a11y.analise.medidas import Medidas, ORDEM_IMPACTO


@pytest.fixture
def base_descritiva():
    municipios = [dict(
        codigo_ibge=f"430000{i}", categoria="analisado" if i < 5 else "sem_conteudo",
        m1_nota=nota, m2_regras_wcag=i, m2b_regras_boa_pratica=0,
        m3b_ocorrencias_wcag=i * 10, m3_densidade_wcag=5 - i,
        dom_body=i * 100, tradutor_libras=int(i <= 2),
        overlay=None if i == 4 else 0,
    ) for i, nota in enumerate((50, 60, 70, 80, 100), 1)]
    regras = [dict(codigo_ibge=f"430000{i}", regra="color-contrast", classe="wcag",
                   n_nos=nos, impacto=impacto)
              for i, nos, impacto in ((1, 2, "serious"), (2, 4, "moderate"),
                                     (3, 9, "serious"), (5, 999, "critical"))]
    regras += [dict(codigo_ibge="4300001", regra=regra, classe=classe,
                    n_nos=1, impacto=impacto) for regra, classe, impacto in (
        ("link-name", "wcag", "serious"), ("duplicate-id", "wcag", "serious"),
        ("target-size", "wcag", "moderate"), ("accesskeys", "boa_pratica", "critical"),
        ("sem-mapeamento", "sem_mapeamento", "minor"),
    )]
    linhas = [dict(auditoria=regra, criterio=criterio, nivel=nivel,
                   versao_wcag=versao, classe=classe)
              for regra, criterio, nivel, versao, classe in (
        ("color-contrast", "1.4.3", "AA", "2.0", "wcag"),
        ("link-name", "2.4.4", "A", "2.0", "wcag"),
        ("link-name", "4.1.2", "A", "2.0", "wcag"),
        ("duplicate-id", "4.1.1", "A", "2.0", "wcag"),
        ("target-size", "2.5.8", "AA", "2.2", "wcag"),
        ("accesskeys", "", "", "", "boa_pratica"),
    )]
    mapeamento = {}
    for linha in linhas:
        mapeamento.setdefault(linha["auditoria"], []).append(linha)
    incompletas = [dict(codigo_ibge=f"430000{i}", regra="video-caption") for i in (1, 2, 5)]
    incompletas.append(dict(codigo_ibge="4300005", regra="so-excluida"))
    return Medidas(municipios, regras, incompletas, []), mapeamento


def test_regras_pct_e_ordem(base_descritiva):
    medidas, mapeamento = base_descritiva
    linhas = tabela_regras(medidas, mapeamento)
    assert linhas[0] == dict(
        regra="color-contrast", classe="wcag", criterios="1.4.3", nivel="AA",
        versao_wcag="2.0", impacto_predominante="serious", n_municipios=3,
        pct_municipios=75.0, nos_soma=15, nos_mediana=4,
    )
    assert [l["regra"] for l in linhas[1:]] == sorted(l["regra"] for l in linhas[1:])
    assert next(l for l in linhas if l["regra"] == "sem-mapeamento")["criterios"] == ""


def test_criterio_multiplo(base_descritiva):
    medidas, mapeamento = base_descritiva
    regra = next(l for l in tabela_regras(medidas, mapeamento) if l["regra"] == "link-name")
    assert regra["criterios"] == "2.4.4; 4.1.2"
    assert regra["nivel"] == "A"
    criterios = {l["criterio"]: l for l in tabela_criterios(medidas, mapeamento)}
    for criterio in ("2.4.4", "4.1.2"):
        assert criterios[criterio]["n_municipios"] == 1
        assert criterios[criterio]["regras"] == "link-name"
    mapeamento["duplicate-id"].append(dict(mapeamento["link-name"][1], auditoria="duplicate-id"))
    criterios = {l["criterio"]: l for l in tabela_criterios(medidas, mapeamento)}
    assert criterios["4.1.2"]["n_municipios"] == 1
    assert criterios["4.1.2"]["regras"] == "duplicate-id; link-name"


def test_observacoes_wcag22(base_descritiva):
    medidas, mapeamento = base_descritiva
    criterios = {l["criterio"]: l for l in tabela_criterios(medidas, mapeamento)}
    assert criterios["4.1.1"]["observacao"] == "obsoleto na WCAG 2.2"
    assert criterios["2.5.8"]["observacao"] == "novo na WCAG 2.2"
    assert criterios["1.4.3"]["observacao"] == ""


def test_principios(base_descritiva):
    medidas, mapeamento = base_descritiva
    assert tabela_principios(medidas, mapeamento) == [
        dict(principio="Perceptível", n_municipios=3, pct_municipios=75.0, n_criterios_violados=1),
        dict(principio="Operável", n_municipios=1, pct_municipios=25.0, n_criterios_violados=2),
        dict(principio="Compreensível", n_municipios=0, pct_municipios=0.0, n_criterios_violados=0),
        dict(principio="Robusto", n_municipios=1, pct_municipios=25.0, n_criterios_violados=2),
    ]


def test_impactos_so_wcag(base_descritiva):
    medidas, _ = base_descritiva
    linhas = tabela_impactos(medidas)
    assert [l["impacto"] for l in linhas] == list(ORDEM_IMPACTO)
    assert linhas[0] == dict(impacto="critical", n_municipios=0, pct_municipios=0.0,
                             n_regras=0, nos_soma=0)
    assert linhas[1] == dict(impacto="serious", n_municipios=2, pct_municipios=50.0,
                             n_regras=3, nos_soma=13)


def test_resumo_quantis(base_descritiva):
    medidas, _ = base_descritiva
    linha = resumo_medidas(medidas)[0]
    assert linha == dict(medida="m1_nota", n=4, minimo=50, p10=53, q1=57.5,
                         mediana=65, q3=72.5, p90=77, maximo=80, media=65,
                         dp=pytest.approx(sqrt(500 / 3)), n_zero=0)
    assert resumo_medidas(medidas)[2]["n_zero"] == 4


def test_sem_conteudo_fora(base_descritiva):
    medidas, mapeamento = base_descritiva
    antes = [funcao(medidas, mapeamento) for funcao in (
        tabela_regras, tabela_criterios, tabela_principios)]
    outras = [funcao(medidas) for funcao in (
        tabela_impactos, tabela_incompletas, resumo_medidas,
        comparacao_bruto_densidade, tabela_grupos)]
    medidas.municipios = medidas.municipios[:4]
    assert antes == [funcao(medidas, mapeamento) for funcao in (
        tabela_regras, tabela_criterios, tabela_principios)]
    assert outras == [funcao(medidas) for funcao in (
        tabela_impactos, tabela_incompletas, resumo_medidas,
        comparacao_bruto_densidade, tabela_grupos)]
    assert tabela_incompletas(medidas) == [dict(regra="video-caption", n_municipios=2,
                                              pct_municipios=50.0)]


def test_grupos_recursos(base_descritiva):
    medidas, _ = base_descritiva
    for municipio, nota in zip(medidas.municipios, (80, 90, 60, 70, 100)):
        municipio["m1_nota"] = nota
    linhas = tabela_grupos(medidas)
    assert [(l["grupo"], l["valor"]) for l in linhas] == [
        (grupo, valor) for grupo in ("tradutor_libras", "overlay") for valor in (1, 0, "sem_indicio")]
    assert linhas[0]["mediana_m1"] == 85.0
    assert linhas[1]["mediana_m1"] == 65.0
    assert linhas[2]["n"] == 0
    assert linhas[2]["mediana_m1"] is None
    assert linhas[-1]["n"] == 1


def test_comparacao_pares_completos(base_descritiva):
    medidas, _ = base_descritiva
    medidas.municipios[0]["m3_densidade_wcag"] = None
    assert comparacao_bruto_densidade(medidas) == [
        dict(par="m3b×m3", n=3, rho=-1.0),
        dict(par="m3×dom_body", n=3, rho=-1.0),
        dict(par="m3b×dom_body", n=4, rho=1.0),
    ]


def test_ausentes_e_constantes(base_descritiva):
    medidas, _ = base_descritiva
    for municipio in medidas.municipios:
        municipio["m1_nota"] = None
        municipio["m3_densidade_wcag"] = 0
    resumo = resumo_medidas(medidas)
    assert resumo[0]["n"] == 0
    assert resumo[0]["mediana"] is None
    assert comparacao_bruto_densidade(medidas)[0]["rho"] is None
    medidas.municipios[0]["m1_nota"] = 70
    assert resumo_medidas(medidas)[0]["dp"] is None


def test_gravar_descritiva(base_descritiva, tmp_path):
    medidas, mapeamento = base_descritiva
    pasta = tmp_path / "saida/analise"
    gravar_descritiva(medidas, mapeamento, pasta)
    assert sorted(p.name for p in pasta.iterdir()) == [
        "bruto_densidade.csv", "criterios_wcag.csv", "grupos_recursos.csv", "impactos.csv",
        "incompletas.csv", "principios.csv", "regras.csv", "resumo_medidas.csv",
    ]
    assert util.ler_csv(pasta / "regras.csv")[0]["pct_municipios"] == "75.0"
    assert util.ler_csv(pasta / "criterios_wcag.csv")[1]["principio"] == "Operável"
    assert util.ler_csv(pasta / "grupos_recursos.csv")[2]["mediana_m1"] == ""
    gravar_descritiva(Medidas([], [], [], []), mapeamento, pasta)
    assert (pasta / "regras.csv").read_text(encoding="utf-8").strip() == (
        "regra,classe,criterios,nivel,versao_wcag,impacto_predominante,"
        "n_municipios,pct_municipios,nos_soma,nos_mediana")
