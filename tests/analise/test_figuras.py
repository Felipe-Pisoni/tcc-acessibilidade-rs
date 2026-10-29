from tcc_a11y.analise.figuras import gerar_figuras
from tcc_a11y.populacao import quintis


def test_figuras_geradas(tmp_path):
    municipios = [dict(codigo_ibge=str(4300000 + i), categoria="analisado",
                       m1_nota=50 + i, m2_regras_wcag=i % 10,
                       m3_densidade_wcag=i / 3, m3b_ocorrencias_wcag=i * 2)
                  for i in range(40)]
    populacao = {m["codigo_ibge"]: 1000 + i * 200 for i, m in enumerate(municipios)}
    regras = [dict(regra="color-contrast", pct_municipios=75, impacto_predominante="serious")]
    criterios = [dict(criterio="1.4.3", principio="Perceptível", pct_municipios=75)]
    caminhos = gerar_figuras(tmp_path, municipios, regras, criterios,
                             {"populacao": populacao}, quintis(populacao))
    assert len(caminhos) == len(set(caminhos)) == 12
    assert {p.suffix for p in caminhos} == {".pdf", ".png"}
    assert all(p.parent == tmp_path / "figuras" and p.stat().st_size > 0 for p in caminhos)


def test_figuras_sem_dados(tmp_path):
    assert len(gerar_figuras(tmp_path, [], [], [], {"populacao": {}}, {})) == 12
