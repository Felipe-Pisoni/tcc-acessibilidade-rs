from fractions import Fraction

import pytest

from tcc_a11y import decisao


@pytest.mark.parametrize("t,c,esperado", [
    (0, 0, Fraction(0)), (0, 1, Fraction(1, 10)), (1, 2, Fraction(1, 10)),
    (0, 2, Fraction(1, 5)), (2, 5, Fraction(3, 10)), (5, 10, Fraction(1, 2)),
    (10, 11, Fraction(1, 11)), (10, 12, Fraction(2, 12)), (12, 12, Fraction(0)),
    (None, 1, Fraction(1)), (None, None, Fraction(0)),
    (1.5, Fraction(5, 2), Fraction(1, 10)),
])
def test_diferenca(t, c, esperado):
    assert decisao.diferenca(t, c, 10) == esperado
    assert decisao.diferenca(c, t, 10) == esperado


def dados_piloto(n_municipios=10, n_auditorias=1, resultado=None, rodadas=10):
    execucoes, auditorias = [], []
    for m in range(n_municipios):
        codigo = str(4300000 + m)
        for r in range(1, rodadas + 1):
            identificador = f"{codigo}_{r}"
            execucoes.append(dict(codigo_ibge=codigo, rodada=str(r), status="sucesso", id_execucao=identificador))
            for a in range(n_auditorias):
                status, n = resultado(r, a) if resultado else ("fail", 5)
                auditorias.append(dict(codigo_ibge=codigo, rodada=str(r), id_execucao=identificador,
                                       auditoria=f"auditoria_{a}", resultado=status,
                                       n_elementos="" if n is None else str(n)))
    return auditorias, execucoes


@pytest.fixture(scope="module")
def estavel():
    from tcc_a11y.config import carregar_config

    return decisao.decidir_repeticoes(*dados_piloto(n_auditorias=10), carregar_config())


def test_estavel_R3(estavel):
    assert estavel.R_censo == 3
    assert estavel.motivo == "R_3_passou"
    assert len(estavel.elegiveis) == 10 and estavel.excluidos == []
    for resultado in estavel.resultados:
        assert resultado.concordancia == Fraction(1)
        assert resultado.diferenca == Fraction(0)
        assert resultado.n_pares == 100
        assert resultado.passou is True


def test_comparacoes(estavel):
    assert [(r.R, r.n_comparacoes_por_par) for r in estavel.resultados] == [(3, 2520), (5, 252)]


def test_t_disjunto_de_c():
    referencias = {}
    for R, quantidade in ((3, 2520), (5, 252)):
        comparacoes = list(decisao._comparacoes(R))
        assert len(comparacoes) == quantidade
        assert len(set(comparacoes)) == quantidade
        for teste, controle in comparacoes:
            assert len(teste) == R and len(controle) == 5
            assert not set(teste) & set(controle)
        referencias[R] = {controle for _, controle in comparacoes}
    assert referencias[3] == referencias[5]


def test_alternada_R10(cfg):
    dados = dados_piloto(resultado=lambda r, a: ("fail", 5) if r % 2 else ("pass", 0))
    resultado = decisao.decidir_repeticoes(*dados, cfg)
    assert resultado.R_censo == 10
    assert resultado.motivo == "nenhum_R_passou"
    assert resultado.resultados[1].R == 5
    assert resultado.resultados[1].concordancia == Fraction(0)


def test_R5_passou(cfg):
    dados = dados_piloto(n_municipios=8, resultado=lambda r, a: ("fail", 5) if r <= 2 else ("pass", 0))
    resultado = decisao.decidir_repeticoes(*dados, cfg)
    assert resultado.R_censo == 5
    assert resultado.motivo == "R_5_passou"
    assert resultado.resultados[0].concordancia == Fraction(14, 15)
    assert resultado.resultados[1].concordancia == Fraction(1)


def test_sem_falha_fora_de_a(cfg):
    dados = dados_piloto(n_auditorias=2, resultado=lambda r, a:
                        (("fail", 5) if r % 2 else ("pass", 0)) if a == 0 else ("pass", 0))
    resultado = decisao.decidir_repeticoes(*dados, cfg)
    r5 = resultado.resultados[1]
    assert r5.n_pares == 10
    assert r5.concordancia == 0
    assert r5.concordancia_todos_pares == Fraction(1, 2)


def test_menos_de_8_elegiveis(cfg):
    auditorias, execucoes = dados_piloto(n_municipios=8)
    execucoes[-1]["status"] = "falha"
    resultado = decisao.decidir_repeticoes(auditorias, execucoes, cfg)
    assert resultado.R_censo == 10
    assert resultado.motivo == "municipios_insuficientes"
    assert len(resultado.elegiveis) == 7
    assert resultado.excluidos == ["4300007"]


def test_usa_10_primeiras_por_rodada(cfg):
    auditorias, execucoes = dados_piloto(rodadas=12, resultado=lambda r, a: ("fail", 5) if r <= 10 else ("pass", 0))
    resultado = decisao.decidir_repeticoes(auditorias[::-1], execucoes[::-1], cfg)
    assert resultado.R_censo == 3
    assert all(r.concordancia == 1 and r.diferenca == 0 for r in resultado.resultados)


def test_limite_exato_concordancia(cfg):
    assert decisao.criterio_passa(Fraction(19, 20), Fraction(0), cfg) is True
    assert decisao.criterio_passa(Fraction(189, 200), Fraction(0), cfg) is False


def test_limite_exato_diferenca(cfg):
    assert decisao.criterio_passa(Fraction(1), Fraction(1, 10), cfg) is True
    media = sum((decisao.diferenca(1, 2, 10) for _ in range(3)), Fraction(0)) / 3
    assert media == Fraction(1, 10)


def test_dados_todos_no_piso(cfg):
    dados = dados_piloto(resultado=lambda r, a: ("fail", 1 if r % 2 else 2))
    resultado = decisao.decidir_repeticoes(*dados, cfg)
    assert resultado.R_censo == 3
    assert all(isinstance(r.diferenca, Fraction) and r.diferenca <= Fraction(1, 10)
               for r in resultado.resultados)


def test_sem_pares(cfg):
    resultado = decisao.decidir_repeticoes(*dados_piloto(resultado=lambda r, a: ("pass", 0)), cfg)
    assert resultado.R_censo == 10
    assert resultado.motivo == "sem_pares"
    assert all(r.n_pares == 0 and not r.passou and r.concordancia_todos_pares == 1 for r in resultado.resultados)
