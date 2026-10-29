import gzip
import json

import pytest

from tcc_a11y import util
from tcc_a11y.analise.medidas import (
    COLUNAS_MUNICIPIOS, ExecucaoAxe, agregar_regras, carregar_mapeamento,
    construir_medidas, gravar_medidas, ler_execucao_axe, sem_conteudo,
)


def gravar_axe(caminho, violacoes=(), incompletas=(), texto=120, body=300):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(caminho, "wt", encoding="utf-8") as arquivo:
        json.dump({
            "Accessibility": {
                "violations": [{"id": regra, "impact": impacto, "nodes": [{}] * n}
                               for regra, n, impacto in violacoes],
                "incomplete": [{"id": regra, "nodes": [{}] * n}
                               for regra, n in incompletas],
            },
            "ContagemDomAntes": {"texto_tamanho": texto, "body": body},
            "hosts_requisitados": [],
        }, arquivo)


def test_ler_execucao_axe(tmp_path):
    caminho = tmp_path / "execucao.json.gz"
    gravar_axe(caminho, [("color-contrast", 3, "serious")], [("video-caption", 1)])
    resultado = ler_execucao_axe(caminho)
    assert resultado.violacoes == {"color-contrast": (3, "serious")}
    assert resultado.incompletas == {"video-caption": 1}
    assert (resultado.texto_tamanho, resultado.body) == (120, 300)


def test_agregar_regras_maioria():
    regras = agregar_regras([
        ExecucaoAxe({"color-contrast": (4, "serious"), "image-alt": (5, "serious")}, {}, 1, 1),
        ExecucaoAxe({"color-contrast": (6, "serious")}, {}, 1, 1),
        ExecucaoAxe({}, {}, 1, 1),
    ])
    assert regras["color-contrast"].violada
    assert regras["color-contrast"].n_nos == 4.0
    assert regras["color-contrast"].n_violacoes == 2
    assert regras["color-contrast"].n_execucoes == 3
    assert not regras["image-alt"].violada
    assert regras["image-alt"].n_nos == 0.0


def test_impacto_empate_mais_grave():
    regras = agregar_regras([ExecucaoAxe({"x": (1, impacto)}, {}, 1, 1)
                            for impacto in ("serious", "critical")])
    assert regras["x"].impacto == "critical"


def test_impacto_frequencia_antes_da_gravidade():
    regras = agregar_regras([ExecucaoAxe({"x": (1, impacto)}, {}, 1, 1)
                            for impacto in ("serious", "critical", "serious")])
    assert regras["x"].impacto == "serious"


def test_sem_conteudo():
    assert sem_conteudo([ExecucaoAxe({}, {}, t, 1) for t in (0, 0, 500)])
    assert not sem_conteudo([ExecucaoAxe({}, {}, t, 1) for t in (0, 500, 500)])
    assert not sem_conteudo([ExecucaoAxe({}, {}, t, 1) for t in (0, 500)])
    assert not sem_conteudo([])
    assert agregar_regras([]) == {}


@pytest.fixture
def base_medidas(tmp_path):
    pasta = tmp_path / "processed/censo"
    pasta.mkdir(parents=True)
    (tmp_path / "mappings").mkdir()

    def tabela(caminho, linhas, colunas=None):
        util.escrever_csv(tmp_path / caminho, linhas, colunas or list(linhas[0]))

    tabela("municipios.csv", [{"codigo_ibge": c, "nome": n} for c, n in
                             [("4300003", "Três"), ("4300001", "Um"), ("4300002", "Dois")]])
    tabela("portais.csv", [{"codigo_ibge": c, "url_coleta": f"https://{c}.rs.gov.br",
                            "tls_status": "invalido" if c == "4300001" else "valido"}
                           for c in ("4300001", "4300002", "4300003")])
    tabela("manifest.csv", [
        dict(codigo_ibge="4300003", fase="censo", status="falha", motivo="", codigo_erro="NO_FCP"),
        dict(codigo_ibge="4300003", fase="censo", status="divergente", motivo="bloqueio", codigo_erro=""),
        dict(codigo_ibge="4300003", fase="piloto", status="falha", motivo="", codigo_erro="OUTRO"),
    ])
    execucoes = []
    for codigo in ("4300001", "4300002"):
        for rodada in (3, 1, 2, 4):
            relativo = f"raw/censo/{codigo}/{rodada}_axe.json.gz"
            gravar_axe(tmp_path / relativo, [
                ("color-contrast", 4, "serious"), ("boa", 10, "critical"),
                ("experimental", 8, "critical"), ("regra-nova", 9, "critical"),
            ], [("video-caption", 1)] + ([("rara", 1)] if rodada == 1 else []),
                texto=0 if codigo == "4300002" else 120, body=2000)
            execucoes.append(dict(codigo_ibge=codigo, id_execucao=f"{codigo}_{rodada}",
                                  rodada=rodada, status="sucesso", arquivo_axe=relativo))
    tabela("processed/censo/execucoes.csv", execucoes)
    tabela("processed/censo/municipios_agregados.csv", [
        dict(codigo_ibge=c, n_validas=3, score_mediana=0.81234, dom_body_mediana=2000,
             dom_variacao_mediana=0, n_dom_instavel=0, n_iframe_dominante=int(c == "4300001"),
             n_cobertura_divergente=0) for c in ("4300001", "4300002")])
    tabela("processed/censo/municipios_insuficientes.csv", [{"codigo_ibge": "4300003"}])
    tabela("mappings/auditoria_wcag.csv", [
        dict(auditoria=r, criterio=c, nivel="AA", versao_wcag="2.0", classe=classe)
        for r, c, classe in [("color-contrast", "1.4.3", "wcag"),
                            ("color-contrast", "1.4.6", "wcag"),
                            ("boa", "", "boa_pratica"), ("experimental", "", "experimental")]])
    tabela("processed/indicios.csv", [dict(codigo_ibge="4300001", tradutores_libras="vlibras", overlays="")])
    tabela("fornecedores.csv", [dict(codigo_ibge="4300001", plataforma="atende.net")])
    return tmp_path, {"coleta": {"repeticoes_censo": 3}, "piloto": {"repeticoes": 2}}


def test_categorias_e_motivo(base_medidas):
    raiz, cfg = base_medidas
    linhas = construir_medidas("censo", cfg, raiz).municipios
    assert [l["codigo_ibge"] for l in linhas] == ["4300001", "4300002", "4300003"]
    assert [l["categoria"] for l in linhas] == ["analisado", "sem_conteudo", "sem_execucao_valida"]
    assert [l["motivo_cobertura"] for l in linhas] == ["", "texto_vazio", "divergente:bloqueio"]
    assert linhas[1]["m1_nota"] == 81.2
    assert linhas[0]["n_execucoes"] == 3
    for coluna in COLUNAS_MUNICIPIOS[4:15]:
        assert linhas[2][coluna] is None


def test_m2_m3_por_classe(base_medidas):
    raiz, cfg = base_medidas
    linha = construir_medidas("censo", cfg, raiz).municipios[0]
    assert linha["m2_regras_wcag"] == 1
    assert linha["m2b_regras_boa_pratica"] == 1
    assert linha["m2c_regras_experimental"] == 1
    assert linha["m3b_ocorrencias_wcag"] == 4
    assert linha["m3_densidade_wcag"] == 2.0
    assert linha["dom_body"] == 2000
    assert (linha["m4_critico"], linha["m4_serio"]) == (0, 1)


def test_regra_sem_mapeamento(base_medidas):
    raiz, cfg = base_medidas
    medidas = construir_medidas("censo", cfg, raiz)
    regra = next(r for r in medidas.regras if r["regra"] == "regra-nova")
    assert regra == dict(codigo_ibge="4300001", regra="regra-nova", classe="sem_mapeamento",
                         n_nos=9.0, impacto="critical")
    util.escrever_csv(raiz / "mappings/auditoria_wcag.csv", [],
                      ["auditoria", "criterio", "nivel", "versao_wcag", "classe"])
    assert construir_medidas("censo", cfg, raiz).municipios[0]["m2_regras_wcag"] == 0


def test_cobertura_ordem(base_medidas):
    raiz, cfg = base_medidas
    assert construir_medidas("censo", cfg, raiz).cobertura == [
        {"etapa": "municipios", "n": 3}, {"etapa": "com_url_coleta", "n": 3},
        {"etapa": "com_execucao_valida", "n": 2}, {"etapa": "sem_execucao_valida", "n": 1},
        {"etapa": "sem_conteudo", "n": 1}, {"etapa": "analisados", "n": 1},
        {"etapa": "analisados_tls_invalido", "n": 1},
    ]


def test_indicios_flags_e_incompletas(base_medidas):
    raiz, cfg = base_medidas
    medidas = construir_medidas("censo", cfg, raiz)
    a, b, _ = medidas.municipios
    assert (a["tls_invalido"], a["iframe_dominante"], a["tradutor_libras"], a["overlay"]) == (1, 1, 1, 0)
    assert a["plataforma"] == "atende.net"
    assert b["tradutor_libras"] is b["overlay"] is None
    assert b["plataforma"] == "nao_identificado"
    assert a["n_incompletas"] == b["n_incompletas"] == 1
    assert medidas.incompletas == [dict(codigo_ibge=c, regra="video-caption")
                                   for c in ("4300001", "4300002")]


def test_carregar_mapeamento_multiplas_linhas(base_medidas):
    raiz, _ = base_medidas
    linhas = carregar_mapeamento(raiz / "mappings/auditoria_wcag.csv")["color-contrast"]
    assert [l["criterio"] for l in linhas] == ["1.4.3", "1.4.6"]


def test_sem_selecao_e_motivo_erro(base_medidas):
    raiz, cfg = base_medidas
    util.escrever_csv(raiz / "processed/censo/execucoes.csv", [],
                      ["codigo_ibge", "id_execucao", "rodada", "status", "arquivo_axe"])
    util.escrever_csv(raiz / "manifest.csv", [dict(codigo_ibge="4300001", fase="censo",
                      status="falha", motivo="", codigo_erro="NO_FCP")],
                      ["codigo_ibge", "fase", "status", "motivo", "codigo_erro"])
    medidas = construir_medidas("censo", cfg, raiz)
    assert medidas.municipios[0]["motivo_cobertura"] == "falha:NO_FCP"
    assert all(l["categoria"] == "sem_execucao_valida" for l in medidas.municipios)


def test_dom_zero_e_selecao_configurada(base_medidas):
    raiz, cfg = base_medidas
    caminho = raiz / "processed/censo/municipios_agregados.csv"
    linhas = util.ler_csv(caminho)
    linhas[0]["dom_body_mediana"] = "0"
    util.escrever_csv(caminho, linhas, list(linhas[0]))
    cfg["coleta"]["repeticoes_censo"] = 2
    medidas = construir_medidas("censo", cfg, raiz)
    assert medidas.municipios[0]["m3_densidade_wcag"] is None
    assert medidas.municipios[0]["n_execucoes"] == 2


def test_gravar_medidas(base_medidas):
    raiz, cfg = base_medidas
    medidas = construir_medidas("censo", cfg, raiz)
    pasta = raiz / "saida/analise"
    gravar_medidas(medidas, pasta)
    assert sorted(p.name for p in pasta.iterdir()) == [
        "cobertura.csv", "incompletas_municipio.csv", "municipios_medidas.csv", "regras_municipio.csv"]
    linhas = util.ler_csv(pasta / "municipios_medidas.csv")
    assert list(linhas[0]) == COLUNAS_MUNICIPIOS
    assert linhas[0]["m1_nota"] == "81.2"
    assert linhas[2]["m1_nota"] == ""
    assert list(util.ler_csv(pasta / "regras_municipio.csv")[0]) == [
        "codigo_ibge", "regra", "classe", "n_nos", "impacto"]
    assert util.ler_csv(pasta / "incompletas_municipio.csv") == [
        dict(codigo_ibge=c, regra="video-caption") for c in ("4300001", "4300002")]
    assert util.ler_csv(pasta / "cobertura.csv")[0] == {"etapa": "municipios", "n": "3"}
