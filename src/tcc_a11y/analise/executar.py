"""Orquestração das saídas da análise para o capítulo de resultados."""

import math
from pathlib import Path
import shutil

from tcc_a11y import util
from tcc_a11y.analise import associacao, descritiva, medidas, plataforma
from tcc_a11y.analise.figuras import gerar_figuras
from tcc_a11y.analise.tabelas_tex import numero, tabela_tex, valor_p
from tcc_a11y.populacao import quintis


ETAPAS = {
    "municipios": "Municípios", "com_url_coleta": "Com URL de coleta",
    "com_execucao_valida": "Com execução válida", "sem_execucao_valida": "Sem execução válida",
    "sem_conteudo": "Sem conteúdo renderizado", "analisados": "Analisados",
    "analisados_tls_invalido": "Analisados com certificado inválido",
}
MEDIDAS = {"m1_nota": "M1", "m2_regras_wcag": "M2", "m3_densidade_wcag": "M3"}
VARIAVEIS = {"populacao": "População", "idese": "Idese", "receita_pc": "Receita per capita"}
IMPACTOS = {"critical": "crítico", "serious": "sério", "moderate": "moderado", "minor": "menor"}
INTENSIDADES = {"desprezivel": "desprezível", "fraca": "fraca", "moderada": "moderada", "forte": "forte"}


def _ler_numeros(caminho: Path, campos: list[str]) -> list[dict]:
    linhas = util.ler_csv(caminho)
    for linha in linhas:
        for campo in campos:
            linha[campo] = float(linha[campo]) if linha[campo] else None
    return linhas


def _resumo(med, regras, resumo, impactos, familia, permutacao) -> str:
    linhas = ["## Cobertura", ""]
    linhas.extend(f"{ETAPAS[l['etapa']]}: {numero(l['n'], 0)}." for l in med.cobertura)
    linhas.extend(["", "## Medidas", ""])
    for linha in resumo:
        if linha["medida"] in MEDIDAS:
            for campo, rotulo in (("mediana", "Mediana"), ("q1", "Q1"), ("q3", "Q3")):
                linhas.append(f"{rotulo} de {MEDIDAS[linha['medida']]}: {numero(linha[campo], 2)}.")
    m2 = next(l for l in resumo if l["medida"] == "m2_regras_wcag")
    percentual = 100 * m2["n_zero"] / m2["n"] if m2["n"] else None
    linhas.append(f"Municípios com M2 = 0: {numero(m2['n_zero'], 0)} ({numero(percentual, 1)}%).")
    linhas.extend(["", "## Regras e critérios", ""])
    linhas.append("5 regras WCAG mais violadas:")
    wcag = [r for r in regras if r["classe"] == "wcag"]
    linhas.extend(f"Regra {r['regra']}: {numero(r['pct_municipios'], 1)}%." for r in wcag[:5])
    boas_praticas = [r for r in regras if r["classe"] == "boa_pratica"]
    if boas_praticas:
        r = boas_praticas[0]
        linhas.append(f"Regra de boa prática mais frequente: {r['regra']} ({numero(r['pct_municipios'], 1)}%).")
    else:
        linhas.append("Regra de boa prática mais frequente: nenhuma.")
    linhas.extend(f"Municípios com pelo menos uma violação de impacto {IMPACTOS[r['impacto']]}: {numero(r['pct_municipios'], 1)}%."
                  for r in impactos if r["impacto"] in ("critical", "serious"))
    linhas.extend(["", "## Associação", ""])
    principal = {(r["variavel"], r["desfecho"]): r for r in familia if r["cenario"] == "principal"}
    for (variavel, desfecho), r in principal.items():
        linhas.append(f"{VARIAVEIS[variavel]} × {MEDIDAS[desfecho]}: ρ = {numero(r['rho'], 3)}; "
                      f"IC 95% [{numero(r['ic_inf'], 3)}; {numero(r['ic_sup'], 3)}]; "
                      f"p ajustado = {valor_p(r['p_holm'])}; intensidade: {INTENSIDADES.get(r['intensidade'], '--')}.")
    linhas.extend(["", "## Plataforma", ""])
    r = permutacao[0]
    linhas.append(f"Permutação da similaridade de Jaccard: dentro = {numero(r['dentro'], 3)}; "
                  f"entre = {numero(r['entre'], 3)}; diferença = {numero(r['diferenca'], 3)}; "
                  f"p = {valor_p(r['p'])}; permutações = {numero(r['n_perm'], 0)}.")
    linhas.extend(["", "## Sensibilidade", ""])
    mudancas = []
    for r in familia:
        if r["cenario"] == "principal":
            continue
        p = principal[(r["variavel"], r["desfecho"])]["p_holm"]
        atual = r["p_holm"]
        if p is not None and atual is not None and math.isfinite(p) and math.isfinite(atual):
            if (p < 0.05) != (atual < 0.05):
                mudancas.append(f"Cenário {r['cenario']}, {VARIAVEIS[r['variavel']]} × {MEDIDAS[r['desfecho']]}: "
                                f"p ajustado principal = {valor_p(p)}; p ajustado no cenário = {valor_p(atual)}.")
    linhas.extend(mudancas or ["Cenários com p ajustado cruzando 0,05 em relação ao principal: nenhum."])
    return "\n".join([*linhas, ""])


def executar_analise(fase: str, cfg: dict, raiz: Path = Path("data")) -> Path:
    if fase not in ("piloto", "censo"):
        raise ValueError("Fase deve ser piloto ou censo.")
    pasta = raiz / "processed" / fase / "analise"
    if pasta.exists():
        shutil.rmtree(pasta)
    pasta.mkdir(parents=True)
    med = medidas.construir_medidas(fase, cfg, raiz)
    mapeamento = medidas.carregar_mapeamento(raiz / "mappings/auditoria_wcag.csv")
    variaveis = associacao.variaveis_municipais(cfg, raiz)
    portais = {r["codigo_ibge"]: r["url_coleta"] for r in util.ler_csv(raiz / "portais.csv")}
    medidas.gravar_medidas(med, pasta)
    descritiva.gravar_descritiva(med, mapeamento, pasta)
    associacao.gravar_associacao(med, variaveis, cfg, pasta)
    plataforma.gravar_plataforma(med, cfg, portais, pasta)
    regras = descritiva.tabela_regras(med, mapeamento)
    criterios = descritiva.tabela_criterios(med, mapeamento)
    resumo = descritiva.resumo_medidas(med)
    familia = _ler_numeros(pasta / "spearman.csv", ["n", "rho", "ic_inf", "ic_sup", "p", "p_holm"])
    comparacao = _ler_numeros(pasta / "plataforma.csv", plataforma.COLUNAS_COMPARACAO[1:])
    permutacao = _ler_numeros(pasta / "plataforma_similaridade.csv", plataforma.COLUNAS_SIMILARIDADE)
    gerar_figuras(pasta, med.municipios, regras, criterios, variaveis, quintis(variaveis["populacao"]))
    tabelas = pasta / "tabelas"
    tabelas.mkdir()
    for nome, texto in _tabelas(med, regras, criterios, resumo, familia, comparacao).items():
        (tabelas / f"{nome}.tex").write_text(texto, encoding="utf-8")
    (pasta / "resumo.md").write_text(
        _resumo(med, regras, resumo, descritiva.tabela_impactos(med), familia, permutacao), encoding="utf-8")
    return pasta


def _tabelas(med, regras, criterios, resumo, familia, comparacao) -> dict[str, str]:
    classes = {"wcag": "WCAG", "boa_pratica": "boa prática", "experimental": "experimental",
               "sem_mapeamento": "sem mapeamento"}
    regras_tabela = [{**r, "classe": classes[r["classe"]], "criterios": r["criterios"] or "--",
                     "impacto_predominante": IMPACTOS[r["impacto_predominante"]]}
                     for r in regras[:15]]
    nomes_medidas = {**MEDIDAS, "m2b_regras_boa_pratica": "M2b", "m3b_ocorrencias_wcag": "M3b"}
    resumo_tabela = [{**r, "medida": nomes_medidas[r["medida"]]} for r in resumo]
    familia_tabela = [{**r, "variavel": VARIAVEIS[r["variavel"]], "desfecho": MEDIDAS[r["desfecho"]],
                       "intervalo": f"[{numero(r['ic_inf'], 3)}; {numero(r['ic_sup'], 3)}]",
                       "p_holm": valor_p(r["p_holm"], tex=True),
                       "intensidade": INTENSIDADES.get(r["intensidade"], "--")}
                      for r in familia if r["cenario"] == "principal"]
    comparacao_tabela = []
    for r in comparacao:
        linha = {**r, "medida": MEDIDAS[r["medida"]]}
        for grupo in ("grupo", "demais"):
            linha[f"resumo_{grupo}"] = (f"{numero(r[f'mediana_{grupo}'], 2)} "
                                        f"[{numero(r[f'q1_{grupo}'], 2)}; {numero(r[f'q3_{grupo}'], 2)}]")
        linha["intervalo"] = f"[{numero(r['ic_inf'], 2)}; {numero(r['ic_sup'], 2)}]"
        comparacao_tabela.append(linha)
    definicoes = [
        ("t1_cobertura", [{**r, "etapa": ETAPAS[r["etapa"]]} for r in med.cobertura],
         [("etapa", "Etapa", "l", None), ("n", "n", "r", 0)], "Cobertura da coleta"),
        ("t2_resumo_medidas", resumo_tabela,
         [("medida", "Medida", "l", None), ("n", "n", "r", 0)]
         + [(c, t, "r", 2) for c, t in (("minimo", "Mínimo"), ("p10", "P10"), ("q1", "Q1"),
                                         ("mediana", "Mediana"), ("q3", "Q3"), ("p90", "P90"), ("maximo", "Máximo"))],
         "Resumo das medidas municipais"),
        ("t3_regras", regras_tabela,
         [("regra", "Regra", "l", None), ("classe", "Classe", "l", None),
          ("criterios", "Critério(s)", "l", None), ("impacto_predominante", "Impacto", "l", None),
          ("pct_municipios", "Municípios (%)", "r", 1)],
         "Regras mais frequentemente violadas"),
        ("t4_criterios", criterios,
         [("criterio", "Critério WCAG", "l", None), ("principio", "Princípio", "l", None),
          ("observacao", "Observação", "l", None), ("n_municipios", "n", "r", 0),
          ("pct_municipios", "Municípios (%)", "r", 1)], "Violações por critério WCAG"),
        ("t5_spearman", familia_tabela,
         [("variavel", "Variável", "l", None), ("desfecho", "Medida", "l", None), ("n", "n", "r", 0)]
         + [("rho", "ρ", "r", 3), ("intervalo", "IC 95%", "r", None),
            ("p_holm", "p ajustado", "r", None)]
         + [("intensidade", "Intensidade", "l", None)], "Associações de Spearman no cenário principal"),
        ("t6_plataforma", comparacao_tabela,
         [("medida", "Medida", "l", None), ("n_grupo", "n", "r", 0),
          ("resumo_grupo", "atende.net", "r", None), ("n_demais", "n", "r", 0),
          ("resumo_demais", "Demais", "r", None), ("diferenca_medianas", "Diferença", "r", 2),
          ("intervalo", "IC 95%", "r", None)],
         "Comparação entre atende.net e demais portais: mediana [Q1; Q3]"),
    ]
    return {nome: tabela_tex(linhas, colunas, legenda, nome,
                            tamanho="small" if nome in ("t5_spearman", "t6_plataforma") else None)
            for nome, linhas, colunas, legenda in definicoes}
