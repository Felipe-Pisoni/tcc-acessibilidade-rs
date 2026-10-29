import csv
import gzip
import json
import sys
from functools import partial
from copy import deepcopy

from tcc_a11y import util
from tcc_a11y.analise import associacao
from tcc_a11y.analise.executar import _resumo, _tabelas, executar_analise
from tcc_a11y.analise.medidas import Medidas
from tcc_a11y.fontes_municipais import carregar_idese
from tcc_a11y.populacao import carregar_populacao


def test_executar_idempotente(tmp_path, cfg, monkeypatch):
    raiz = tmp_path / "data"
    cfg["analise"].update(n_bootstrap=5, n_permutacoes=5, subamostra_manual=3)
    codigos = [str(4300000 + i) for i in range(15)]

    def gravar(nome, linhas, colunas=None):
        caminho = raiz / nome
        caminho.parent.mkdir(parents=True, exist_ok=True)
        util.escrever_csv(caminho, linhas, colunas or list(linhas[0]))

    gravar("municipios.csv", [dict(codigo_ibge=c, nome=f"Município {i}") for i, c in enumerate(codigos)])
    gravar("portais.csv", [dict(codigo_ibge=c, url_coleta=f"https://{c}.rs.gov.br", tls_status="valido") for c in codigos])
    gravar("manifest.csv", [], ["codigo_ibge", "fase"])
    gravar("fornecedores.csv", [dict(codigo_ibge=c, plataforma="atende.net" if i < 10 else "outra") for i, c in enumerate(codigos)])
    gravar("processed/indicios.csv", [dict(codigo_ibge=c, tradutores_libras="vlibras", overlays="") for c in codigos])
    gravar("mappings/auditoria_wcag.csv", [dict(auditoria="color-contrast", criterio="1.4.3", nivel="AA", versao_wcag="2.0", classe="wcag")])
    execucoes = []
    for i, c in enumerate(codigos):
        for rodada in range(1, 4):
            relativo = f"raw/censo/{c}/{rodada}_axe.json.gz"
            caminho = raiz / relativo
            caminho.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(caminho, "wt", encoding="utf-8") as arquivo:
                json.dump(dict(Accessibility=dict(violations=[dict(id="color-contrast", impact="serious", nodes=[{}] * i)], incomplete=[]), ContagemDomAntes=dict(texto_tamanho=100, body=1000)), arquivo)
            execucoes.append(dict(codigo_ibge=c, id_execucao=f"{c}_{rodada}", rodada=rodada, status="sucesso", arquivo_axe=relativo))
    gravar("processed/censo/execucoes.csv", execucoes)
    gravar("processed/censo/municipios_agregados.csv", [dict(codigo_ibge=c, score_mediana=0.5 + i / 100, dom_body_mediana=1000, n_iframe_dominante=0) for i, c in enumerate(codigos)])
    gravar("processed/censo/municipios_insuficientes.csv", [], ["codigo_ibge"])
    fontes = raiz / "fontes"
    fontes.mkdir()
    dados = [dict(id="93", resultados=[dict(series=[dict(localidade=dict(id=c), serie={"2022": str(1000 + i * 100)}) for i, c in enumerate(codigos)])])]
    (fontes / "ibge_populacao_2022_2026-10-29.json").write_text(json.dumps(dados), encoding="utf-8")
    with (fontes / "base_idese.csv").open("w", encoding="latin-1", newline="") as arquivo:
        escritor = csv.writer(arquivo)
        escritor.writerow(["", "TIPO_UNID", "COD", "NOME", "Cod_Variavel", "Categoria_Variavel", "Nome_Variavel", "Ano", "VALOR"])
        escritor.writerows([i, "Municipio", c, "Ijuí", "Idese", "", "", 2024, 0.5 + i / 100] for i, c in enumerate(codigos))
    receitas = {c: [dict(cod_conta=cfg["fontes"]["siconfi"]["cod_conta"], coluna=cfg["fontes"]["siconfi"]["coluna_bruta"], valor=100000 + i)] for i, c in enumerate(codigos)}
    (fontes / "siconfi_dca_2024_2026-10-29.json").write_text(json.dumps(receitas), encoding="utf-8")
    monkeypatch.setattr(associacao, "carregar_populacao", partial(carregar_populacao, esperado=15))
    monkeypatch.setattr(associacao, "carregar_idese", partial(carregar_idese, esperado=15))
    pasta = executar_analise("censo", cfg, raiz)
    arquivos = {p.relative_to(pasta) for p in pasta.rglob("*") if p.is_file()}
    anteriores = {p: (pasta / p).read_bytes() for p in arquivos if p.suffix in (".csv", ".tex", ".md")}
    (pasta / "obsoleto.txt").write_text("remover", encoding="utf-8")
    assert executar_analise("censo", cfg, raiz) == pasta
    assert arquivos == {p.relative_to(pasta) for p in pasta.rglob("*") if p.is_file()}
    assert anteriores == {p: (pasta / p).read_bytes() for p in anteriores}
    assert len(list((pasta / "figuras").iterdir())) == 12
    assert len(list((pasta / "tabelas").iterdir())) == 6
    resumo = (pasta / "resumo.md").read_text(encoding="utf-8")
    for secao in ("Cobertura", "Medidas", "Regras e critérios", "Associação", "Plataforma", "Sensibilidade"):
        assert f"## {secao}" in resumo
    assert "color-contrast: 100,0%" in resumo
    assert "p ajustado" in resumo and "Permutação" in resumo


def test_cli_analisar(monkeypatch, cfg, capsys):
    from tcc_a11y.__main__ import main

    chamadas = []
    monkeypatch.setattr(sys, "argv", ["tcc_a11y", "analisar", "--fase", "censo"])
    monkeypatch.setattr("tcc_a11y.__main__.carregar_config", lambda: cfg)
    monkeypatch.setattr("tcc_a11y.__main__.executar_analise", lambda fase, config: chamadas.append((fase, config)) or "data/processed/censo/analise")
    main()
    assert chamadas == [("censo", cfg)]
    assert "data/processed/censo/analise" in capsys.readouterr().out


def test_resumo_sensibilidade():
    resumo = [dict(medida="m2_regras_wcag", n=10, n_zero=2, mediana=3, q1=1, q3=4)]
    principal = dict(cenario="principal", variavel="populacao", desfecho="m1_nota",
                     rho=-0.3, ic_inf=-0.5, ic_sup=-0.1, p_holm=0.04, intensidade="moderada")
    permutacao = [dict(dentro=0.5, entre=0.2, diferenca=0.3, p=0.01, n_perm=50)]

    def gerar(cenarios):
        return _resumo(Medidas([], [], [], [dict(etapa="municipios", n=10)]),
                       [dict(regra="color-contrast", classe="wcag", pct_municipios=70)], resumo,
                       [dict(impacto="serious", pct_municipios=80)],
                       [principal, *cenarios], permutacao)

    assert "nenhum" in gerar([dict(principal, cenario="sem_mudanca", p_holm=0.03)])
    texto = gerar([dict(principal, cenario="mudou", p_holm=0.05),
                   dict(principal, cenario="indefinido", p_holm=float("nan"))])
    assert "Cenário mudou" in texto
    assert "Cenário indefinido" not in texto
    assert "Municípios com M2 = 0: 2 (20,0%)" in texto
    assert "ρ = −0,300" in texto
    assert "p ajustado principal = 0,040; p ajustado no cenário = 0,050" in texto


def dados_texto():
    return dict(
        med=Medidas([], [], [], [dict(etapa="municipios", n=10)]),
        regras=[dict(regra="color-contrast", classe="wcag", criterios="1.4.3",
                     impacto_predominante="critical", pct_municipios=70, n_municipios=7)],
        resumo=[dict(medida="m2_regras_wcag", n=10, n_zero=2, mediana=3, q1=1, q3=4)],
        impactos=[dict(impacto="critical", pct_municipios=70)],
        familia=[dict(cenario="principal", variavel="populacao", desfecho="m1_nota", n=10,
                      rho=0.01, ic_inf=-0.1, ic_sup=0.1, p=1e-6, p_holm=1e-6,
                      intensidade="desprezivel")],
        permutacao=[dict(dentro=0.5, entre=0.2, diferenca=0.3, p=1e-6, n_perm=50)],
    )


def test_resumo_sem_p_zero():
    dados = dados_texto()
    dados["familia"].append(dict(dados["familia"][0], cenario="mudou", p_holm=0.06))
    texto = _resumo(**dados)
    assert "0,0000" not in texto
    assert "p ajustado = < 0,001" in texto
    assert "p = < 0,001" in texto
    assert "p ajustado principal = < 0,001; p ajustado no cenário = 0,060" in texto


def tabelas_texto(dados):
    return _tabelas(**{c: dados[c] for c in ("med", "regras", "resumo", "familia")},
                    criterios=[], comparacao=[])


def test_t5_p_sem_zero():
    dados = dados_texto()
    antes = deepcopy(dados)
    texto = tabelas_texto(dados)["t5_spearman"]
    assert r"$<$\,0,001" in texto
    assert "0,0000" not in texto
    assert dados == antes


def test_t3_classe_e_criterio():
    dados = dados_texto()
    dados["regras"].insert(0, dict(regra="empty-heading", classe="boa_pratica", criterios="",
                                  impacto_predominante="serious", pct_municipios=90, n_municipios=9))
    texto = tabelas_texto(dados)["t3_regras"]
    assert "Classe" in texto and "Critério(s)" in texto
    assert "empty-heading & boa prática & --" in texto
    assert "color-contrast & WCAG & 1.4.3" in texto


def test_resumo_regras_so_wcag():
    dados = dados_texto()
    dados["regras"] = [dict(regra="empty-heading", classe="boa_pratica", pct_municipios=99)]
    dados["regras"].extend(dict(regra=f"wcag-{i}", classe="wcag", pct_municipios=90 - i) for i in range(6))
    texto = _resumo(**dados)
    wcag = texto.split("5 regras WCAG mais violadas:")[1].split("Regra de boa prática")[0]
    assert "empty-heading" not in wcag
    assert all(f"wcag-{i}" in wcag for i in range(5))
    assert "wcag-5" not in wcag
    assert "Regra de boa prática mais frequente: empty-heading (99,0%)" in texto


def test_t5_t6_compactas():
    dados = dados_texto()
    antes = deepcopy(dados)
    tabelas = tabelas_texto(dados)
    t5 = tabelas["t5_spearman"]
    assert "\\centering\n\\small\n" in t5
    assert "\\centering\n\\small\n" in tabelas["t6_plataforma"]
    assert "p bruto" not in t5
    assert "IC inferior" not in t5 and "IC superior" not in t5
    assert r"IC 95\%" in t5
    assert r"$\rho$" in t5
    linha = next(l for l in t5.splitlines() if l.startswith("População &"))
    assert linha.count(" & ") == 6
    assert "[$-$0,100; 0,100]" in linha
    assert r"$<$\,0,001" in linha
    assert dados == antes


def test_rotulos_portugues():
    dados = dados_texto()
    antes = deepcopy(dados)
    resumo = _resumo(**dados)
    tabelas = tabelas_texto(dados)
    assert "crítico" in resumo
    assert "desprezível" in resumo
    assert "crítico" in tabelas["t3_regras"]
    assert "desprezível" in tabelas["t5_spearman"]
    for texto in (resumo, tabelas["t3_regras"], tabelas["t5_spearman"]):
        assert "critical" not in texto
        assert "desprezivel" not in texto
    assert dados == antes
