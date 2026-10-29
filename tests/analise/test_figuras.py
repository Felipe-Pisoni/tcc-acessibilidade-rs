from tcc_a11y.analise.figuras import gerar_figuras
from tcc_a11y.populacao import quintis


def test_figuras_geradas(tmp_path):
    municipios = [dict(codigo_ibge=str(4300000 + i), categoria="analisado",
                       m1_nota=50 + i, m2_regras_wcag=i % 10,
                       m3_densidade_wcag=i / 3, m3b_ocorrencias_wcag=i * 2)
                  for i in range(40)]
    populacao = {m["codigo_ibge"]: 1000 + i * 200 for i, m in enumerate(municipios)}
    regras = [dict(regra="color-contrast", classe="wcag", pct_municipios=75, impacto_predominante="serious")]
    criterios = [dict(criterio="1.4.3", principio="Perceptível", pct_municipios=75)]
    caminhos = gerar_figuras(tmp_path, municipios, regras, criterios,
                             {"populacao": populacao}, quintis(populacao))
    assert len(caminhos) == len(set(caminhos)) == 12
    assert {p.suffix for p in caminhos} == {".pdf", ".png"}
    assert all(p.parent == tmp_path / "figuras" and p.stat().st_size > 0 for p in caminhos)


def test_figuras_sem_dados(tmp_path):
    assert len(gerar_figuras(tmp_path, [], [], [], {"populacao": {}}, {})) == 12


def test_f2_hachura_por_classe(monkeypatch):
    from pathlib import Path
    from matplotlib.figure import Figure

    retratos = {}

    def registrar(figura, caminho, **opcoes):
        if caminho.stem == "f2_regras":
            eixo = figura.axes[0]
            retratos["hachuras"] = [p.get_hatch() for p in eixo.patches]
            retratos["legenda"] = [t.get_text() for t in eixo.get_legend().get_texts()]

    monkeypatch.setattr(Path, "mkdir", lambda *args, **kwargs: None)
    monkeypatch.setattr(Figure, "savefig", registrar)
    regras = [dict(regra=r, classe=c, pct_municipios=p, impacto_predominante="serious")
              for r, c, p in (("color-contrast", "wcag", 90), ("empty-heading", "boa_pratica", 80),
                              ("experimental", "experimental", 70))]
    gerar_figuras(Path("saida"), [], regras, [], {"populacao": {}}, {})
    assert retratos["hachuras"][0] in (None, "")
    assert retratos["hachuras"][1:] == ["//", "//"]
    assert "boa prática (não WCAG)" in retratos["legenda"]
