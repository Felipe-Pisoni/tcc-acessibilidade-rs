from dataclasses import asdict
import sys

import pandas as pd
import pytest

from tcc_a11y import agregacao
from tcc_a11y.__main__ import main
from tcc_a11y.util import escrever_csv, ler_csv


@pytest.mark.parametrize("resultados,status", [
    ([("not_applicable", None)] * 6 + [("fail", 4)] * 4, "not_applicable"),
    ([("fail", 2)] * 5 + [("pass", 0)] * 5, "instavel"),
    ([("fail", 2)] * 2 + [("pass", 0)], "fail"),
    ([("fail", 2)] * 2 + [("pass", 0)] * 3, "pass"),
    ([("manual", None), ("fail", 3)], "manual"),
    ([("error", None)] * 2, "error"),
    ([("informative", None)], "error"),
    ([("not_applicable", None), ("pass", 0)], "instavel"),
    ([], "error"),
])
def test_agregar(resultados, status):
    assert agregacao.agregar(resultados).status == status


def test_na_preserva_falha_e_contagens():
    resultado = agregacao.agregar([("not_applicable", None)] * 6 + [("fail", 4)] * 4)
    assert asdict(resultado) == dict(
        status="not_applicable", n_elementos=4, falha_observada=True,
        frequencia_falha=0.4, n_validas=10, n_fail=4, n_pass=0,
        n_na=6, n_manual=0, n_erro=0,
    )


def test_mediana_pass_zero_e_erros_fora_do_denominador():
    resultado = agregacao.agregar([
        ("fail", 3), ("pass", 99), ("error", None), ("informative", None),
    ])
    assert resultado.n_elementos == 1.5
    assert resultado.frequencia_falha == 0.5
    assert resultado.n_erro == 2
    assert resultado.n_validas == 4
    vazio = agregacao.agregar([("manual", None), ("error", None)])
    assert vazio.n_elementos is vazio.frequencia_falha is None


def test_n_validas_conta_todas():
    resultado = agregacao.agregar([("manual", None), ("manual", None), ("error", None)])
    assert resultado.n_validas == 3


def execucao(rodada, status="sucesso", codigo="4314902", **valores):
    return dict(id_execucao=f"{codigo}_{rodada}_{status}", codigo_ibge=codigo,
                rodada=str(rodada), status=status, **valores)


def test_seleciona_R_primeiras():
    execucoes = [execucao(r) for r in (4, 2, 1, 3)] + [execucao(0, "falha")]
    selecionadas = agregacao.selecionar_execucoes(execucoes, 3)
    assert selecionadas == {"4314902": [f"4314902_{r}_sucesso" for r in (1, 2, 3)]}
    auditorias = [dict(codigo_ibge=e["codigo_ibge"], id_execucao=e["id_execucao"],
                       auditoria="image-alt", resultado="fail" if e["rodada"] == "4" else "pass",
                       n_elementos="20" if e["rodada"] == "4" else "0") for e in execucoes]
    linhas, insuficientes = agregacao.agregar_tabela(auditorias, execucoes, 3)
    assert not insuficientes
    assert linhas[0]["status"] == "pass"
    assert linhas[0]["n_validas"] == 3
    assert linhas[0]["falha_observada"] is False


def test_um_sucesso_insuficiente():
    execucoes = [execucao(1), execucao(2, "falha"), execucao(1, "divergente", "4300001")]
    linhas, insuficientes = agregacao.agregar_tabela([], execucoes, 10)
    assert linhas == []
    assert insuficientes == ["4300001", "4314902"]
    assert agregacao.agregar_municipios(execucoes, agregacao.selecionar_execucoes(execucoes, 10)) == []


def test_municipios_agregados():
    execucoes = [execucao(r, score_a11y=str(score), dom_body_antes=str(dom),
                          dom_body_depois="99999", dom_variacao=str(variacao),
                          dom_instavel=instavel, iframe_dominante=iframe, cobertura_ok=cobertura)
                 for r, score, dom, variacao, instavel, iframe, cobertura in [
                     (1, 0.5, 100, 0.1, "1", "0", "0"),
                     (2, 0.9, 300, 0.0, "0", "1", "1"),
                     (3, 0.7, 200, 0.2, "1", "1", "1"),
                 ]]
    execucoes += [execucao(4, score_a11y="0", dom_body_antes="0")]
    assert agregacao.agregar_municipios(execucoes, agregacao.selecionar_execucoes(execucoes, 3)) == [{
        "codigo_ibge": "4314902", "n_validas": 3, "score_mediana": 0.7,
        "dom_body_mediana": 200, "dom_variacao_mediana": 0.1,
        "n_dom_instavel": 2, "n_iframe_dominante": 2, "n_cobertura_divergente": 1,
    }]


@pytest.mark.parametrize("fase,R", [("piloto", 10), ("censo", 3)])
def test_cli_agregar(tmp_path, monkeypatch, cfg, fase, R):
    pasta = tmp_path / "data/processed" / fase
    pasta.mkdir(parents=True)
    execucoes = [execucao(r, score_a11y="0.8", dom_body_antes="100") for r in range(1, 12)]
    auditorias = [dict(codigo_ibge=e["codigo_ibge"], id_execucao=e["id_execucao"],
                       auditoria="image-alt", resultado="fail", n_elementos="2") for e in execucoes]
    escrever_csv(pasta / "execucoes.csv", execucoes, list(execucoes[0]))
    escrever_csv(pasta / "auditorias.csv", auditorias, list(auditorias[0]))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("tcc_a11y.__main__.carregar_config", lambda: cfg)
    monkeypatch.setattr(sys, "argv", ["tcc_a11y", "agregar", "--fase", fase])
    main()
    assert ler_csv(pasta / "auditorias_agregadas.csv")[0]["n_validas"] == str(R)
    for nome in ("auditorias_agregadas", "municipios_agregados"):
        csv = pd.read_csv(pasta / f"{nome}.csv", dtype=str, keep_default_na=False)
        pd.testing.assert_frame_equal(csv, pd.read_parquet(pasta / f"{nome}.parquet"))
    assert ler_csv(pasta / "municipios_insuficientes.csv") == []
