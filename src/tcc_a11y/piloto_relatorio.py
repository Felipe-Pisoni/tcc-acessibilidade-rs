"""Relatório descritivo do piloto e recomendação de repetições do censo."""

from collections import defaultdict
from dataclasses import asdict
from fractions import Fraction
from pathlib import Path
from statistics import mean, median, quantiles, stdev

from tcc_a11y import util
from tcc_a11y.agregacao import _marcada
from tcc_a11y.decisao import decidir_repeticoes
from tcc_a11y.extracao import COLUNAS_AUDITORIAS, COLUNAS_EXECUCOES


def _valores(linhas: list[dict], coluna: str) -> list[float]:
    return [float(linha[coluna]) for linha in linhas if linha.get(coluna) not in (None, "")]


def _estatisticas(valores: list[float]) -> dict:
    return dict(
        n=len(valores), minimo=min(valores) if valores else None,
        mediana=median(valores) if valores else None,
        maximo=max(valores) if valores else None,
        amplitude=max(valores) - min(valores) if valores else None,
        desvio=stdev(valores) if len(valores) >= 2 else None,
    )


def _municipios(sucessos: list[dict]) -> list[dict]:
    grupos = defaultdict(list)
    for linha in sucessos:
        grupos[linha["codigo_ibge"]].append(linha)
    saida = []
    for codigo, linhas in sorted(grupos.items()):
        score = _estatisticas(_valores(linhas, "score_a11y"))
        dom = _valores(linhas, "dom_body_antes")
        desvio = stdev(dom) if len(dom) >= 2 else None
        saida.append(dict(
            codigo_ibge=codigo, n_sucesso=len(linhas),
            **{f"score_{chave}": valor for chave, valor in score.items()},
            dom_body_minimo=min(dom) if dom else None,
            dom_body_maximo=max(dom) if dom else None,
            dom_body_cv=desvio / mean(dom) if desvio is not None and mean(dom) != 0 else None,
        ))
    return saida


def _auditorias(auditorias: list[dict]) -> tuple[list[dict], list[dict]]:
    pares = defaultdict(list)
    for linha in auditorias:
        pares[linha["codigo_ibge"], linha["auditoria"]].append(linha)
    detalhes = []
    grupos = defaultdict(list)
    for (codigo, auditoria), linhas in sorted(pares.items()):
        elementos = [0.0 if linha["resultado"] == "pass" else float(linha["n_elementos"])
                     for linha in linhas if linha["resultado"] in ("pass", "fail")]
        medidas = _estatisticas(elementos)
        detalhe = dict(codigo_ibge=codigo, auditoria=auditoria,
                       n_execucoes=len(linhas), n_resultados=len({linha["resultado"] for linha in linhas}),
                       resultado_mudou=len({linha["resultado"] for linha in linhas}) > 1,
                       **{f"n_elementos_{chave}": valor for chave, valor in medidas.items()})
        detalhes.append(detalhe)
        grupos[auditoria].append(detalhe)
    resumo = []
    for auditoria, linhas in sorted(grupos.items()):
        amplitudes = [linha["n_elementos_amplitude"] for linha in linhas if linha["n_elementos_amplitude"] is not None]
        resumo.append(dict(
            auditoria=auditoria, n_municipios=len(linhas),
            n_municipios_resultado_mudou=sum(linha["resultado_mudou"] for linha in linhas),
            amplitude_elementos_mediana=median(amplitudes) if amplitudes else None,
            amplitude_elementos_maxima=max(amplitudes) if amplitudes else None,
        ))
    return resumo, detalhes


def _distribuicoes(sucessos: list[dict]) -> list[dict]:
    saida = []
    for medida in ("dom_variacao", "area_iframes_viewport"):
        valores = _valores(sucessos, medida)
        quartis = quantiles(valores, n=4, method="inclusive") if len(valores) >= 2 else valores * 3 if valores else [None] * 3
        saida.append(dict(medida=medida, **_estatisticas(valores), q25=quartis[0], q75=quartis[2]))
    return saida


def _sensibilidade(sucessos: list[dict], cfg: dict) -> list[dict]:
    saida = []
    for medida, chave, operador in (("dom_variacao", "dom_variacao", ">"),
                                    ("area_iframes_viewport", "iframe", ">=")):
        valores = [Fraction(str(linha[medida])) for linha in sucessos if linha.get(medida) not in (None, "")]
        for valor in cfg["limiares_sensibilidade"][chave]:
            limiar = Fraction(str(valor))
            n_marcadas = sum(v > limiar if operador == ">" else v >= limiar for v in valores)
            saida.append(dict(medida=medida, limiar=limiar, operador=operador,
                              n_medidas=len(valores), n_marcadas=n_marcadas))
    return saida


def _texto(valor: object, casas: int | None = None) -> str:
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "1" if valor else "0"
    if isinstance(valor, Fraction):
        return f"{float(valor):.{6 if casas is None else casas}f}"
    if isinstance(valor, float) and casas is not None:
        return f"{valor:.{casas}f}"
    return str(valor)


def _csv(pasta: Path, nome: str, linhas: list[dict], colunas: list[str]) -> None:
    util.escrever_csv(pasta / f"{nome}.csv",
                      [{coluna: _texto(linha.get(coluna)) for coluna in colunas} for linha in linhas], colunas)


def _tabela(linhas: list[dict], colunas: list[str]) -> str:
    def celula(valor):
        return _texto(valor, 4).replace("|", "\\|").replace("\r", " ").replace("\n", " ")

    cabecalho = "| " + " | ".join(colunas) + " |\n| " + " | ".join("---" for _ in colunas) + " |"
    corpo = ["| " + " | ".join(celula(linha.get(coluna)) for coluna in colunas) + " |" for linha in linhas]
    return "\n".join([cabecalho, *corpo]) if linhas else "Sem registros."


def gerar_relatorio(cfg: dict, raiz: Path = Path("data")) -> Path:
    pasta = raiz / "processed/piloto"
    execucoes = util.ler_csv(pasta / "execucoes.csv")
    auditorias = util.ler_csv(pasta / "auditorias.csv")
    sucessos = [linha for linha in execucoes if linha["status"] == "sucesso"]
    ids_sucesso = {linha["id_execucao"] for linha in sucessos}
    auditorias = [linha for linha in auditorias if linha["id_execucao"] in ids_sucesso]
    decisao = decidir_repeticoes(auditorias, execucoes, cfg)
    municipios = _municipios(sucessos)
    resumo_auditorias, pares = _auditorias(auditorias)
    distribuicoes = _distribuicoes(sucessos)
    sensibilidade = _sensibilidade(sucessos, cfg)
    regra = [asdict(resultado) for resultado in decisao.resultados]
    duracoes = _valores(execucoes, "duracao_s")
    tempos = [_estatisticas(duracoes)]
    mediana_duracao = median(duracoes) if duracoes else None
    estimativas = [dict(R=R, n_municipios=497, duracao_mediana_s=mediana_duracao,
                        intervalo_s=cfg["coleta"]["intervalo_s"],
                        estimativa_s=497 * R * (mediana_duracao + cfg["coleta"]["intervalo_s"]) if duracoes else None,
                        estimativa_h=497 * R * (mediana_duracao + cfg["coleta"]["intervalo_s"]) / 3600 if duracoes else None)
                   for R in (3, 5, 10)]
    elegibilidade = [dict(codigo_ibge=codigo, elegivel=codigo in decisao.elegiveis)
                     for codigo in sorted(decisao.elegiveis + decisao.excluidos)]
    erros_auditorias = [linha for linha in auditorias if linha["resultado"] == "error"]
    ocorrencias = [
        ("cobertura_divergente", "Execuções com cobertura_ok=0", [linha for linha in execucoes if linha.get("cobertura_ok") == "0"]),
        ("dom_instavel", "Execuções com dom_instavel", [linha for linha in execucoes if _marcada(linha.get("dom_instavel"))]),
        ("iframe_dominante", "Execuções com iframe_dominante", [linha for linha in execucoes if _marcada(linha.get("iframe_dominante"))]),
        ("erros", "Erros de execução", [linha for linha in execucoes if linha["status"] == "falha"]),
        ("divergencias", "Divergências", [linha for linha in execucoes if linha["status"] == "divergente"]),
        ("tentativas", "Tentativas", execucoes),
    ]
    colunas_municipios = ["codigo_ibge", "n_sucesso", "score_n", "score_minimo", "score_mediana", "score_maximo",
                          "score_amplitude", "score_desvio", "dom_body_minimo", "dom_body_maximo", "dom_body_cv"]
    colunas_auditorias = ["auditoria", "n_municipios", "n_municipios_resultado_mudou",
                         "amplitude_elementos_mediana", "amplitude_elementos_maxima"]
    colunas_pares = ["codigo_ibge", "auditoria", "n_execucoes", "n_resultados", "resultado_mudou",
                    *[f"n_elementos_{chave}" for chave in ("n", "minimo", "mediana", "maximo", "amplitude", "desvio")]]
    colunas_distribuicoes = ["medida", "n", "minimo", "q25", "mediana", "q75", "maximo", "amplitude", "desvio"]
    colunas_sensibilidade = ["medida", "limiar", "operador", "n_medidas", "n_marcadas"]
    colunas_regra = ["R", "concordancia", "diferenca", "passou", "n_pares", "n_comparacoes_por_par", "concordancia_todos_pares"]
    colunas_tempos = ["n", "minimo", "mediana", "maximo", "amplitude", "desvio"]
    colunas_estimativas = ["R", "n_municipios", "duracao_mediana_s", "intervalo_s", "estimativa_s", "estimativa_h"]
    tabelas = [
        ("municipios", municipios, colunas_municipios),
        ("auditorias", resumo_auditorias, colunas_auditorias),
        ("pares", pares, colunas_pares),
        ("distribuicoes", distribuicoes, colunas_distribuicoes),
        ("sensibilidade", sensibilidade, colunas_sensibilidade),
        ("regra", regra, colunas_regra),
        ("elegibilidade", elegibilidade, ["codigo_ibge", "elegivel"]),
        ("tempos", tempos, colunas_tempos),
        ("estimativas", estimativas, colunas_estimativas),
        ("erros_auditorias", erros_auditorias, COLUNAS_AUDITORIAS),
    ]
    for nome, linhas, colunas in tabelas:
        _csv(pasta, f"relatorio_{nome}", linhas, colunas)
    for nome, _, linhas in ocorrencias:
        _csv(pasta, f"relatorio_{nome}", linhas, COLUNAS_EXECUCOES)
    tabela_regra = [dict(R=r.R, **{"(a) concordância": r.concordancia, "(b) diferença": r.diferenca},
                        passou=r.passou, n_pares=r.n_pares, n_comparacoes_por_par=r.n_comparacoes_por_par,
                        concordancia_todos_pares=r.concordancia_todos_pares) for r in decisao.resultados]
    partes = [
        "# Relatório do piloto",
        f"Gerado em {util.agora_utc_iso()}. Execuções: {len(execucoes)}; sucesso: {len(sucessos)}.",
        "As estatísticas descritivas usam todas as execuções sucesso do piloto. "
        "O DOM usa dom_body_antes. Desvios e CV são amostrais; ficam vazios com menos de duas medidas "
        "e o CV fica vazio quando a média é zero. Quartis usam interpolação inclusiva.",
        "## Municípios", _tabela(municipios, colunas_municipios),
        "## Auditorias", _tabela(resumo_auditorias, colunas_auditorias),
        "Variação por município e auditoria (pass conta zero; NA, manual e erros não entram nas medidas):",
        _tabela(pares, colunas_pares),
        "## Distribuições", _tabela(distribuicoes, colunas_distribuicoes),
        "## Sensibilidade", _tabela(sensibilidade, colunas_sensibilidade),
        "## Regra de decisão",
        "A regra usa as dez primeiras execuções sucesso por rodada de cada município elegível. "
        "Os pares com alguma falha são fixados antes das partições. A referência C tem cinco execuções; "
        "o teste T é disjunto de C. R=3 e R=5 usam as mesmas 252 referências. "
        "(a) é a média da concordância; (b) é a mediana das médias de diferença por par. "
        "A concordância de todos os pares é apresentada separadamente. As contas usam frações exatas.",
        f"Limiares: concordância ≥ {cfg['estabilidade']['concordancia_min']}; "
        f"diferença ≤ {cfg['estabilidade']['dif_rel_elementos_max']}; "
        f"piso = {_texto(1 / Fraction(str(cfg['estabilidade']['dif_rel_elementos_max'])), 4)}.",
        _tabela(tabela_regra, list(tabela_regra[0])),
        f"Elegíveis ({len(decisao.elegiveis)}): {', '.join(decisao.elegiveis) or 'nenhum'}. "
        f"Excluídos ({len(decisao.excluidos)}): {', '.join(decisao.excluidos) or 'nenhum'}. "
        f"Mínimo de municípios: {cfg['piloto']['municipios_minimos_regra']}. Motivo: {decisao.motivo}.",
        f"R recomendado para o censo: {decisao.R_censo}",
        "R=10 é a opção conservadora, sem validação pela regra. Os limiares são operacionais, "
        "sem interpretação de intervalo de confiança; as comparações compartilham execuções e não são independentes.",
        "## Tempos e estimativa do censo",
        "Tempos em segundos sobre todas as tentativas com duração registrada. "
        "Estimativa = 497 × R × (mediana de duracao_s + intervalo_s), sem acrescentar reposições ou esperas por erro.",
        _tabela(tempos, colunas_tempos), _tabela(estimativas, colunas_estimativas),
    ]
    colunas_ocorrencias = ["id_execucao", "codigo_ibge", "rodada", "tentativa", "status", "duracao_s",
                          "cobertura_ok", "dom_instavel", "iframe_dominante", "motivo", "codigo_erro",
                          "mensagem_erro", "conta_tentativa", "recuperado"]
    for _, titulo, linhas in ocorrencias:
        partes.extend([f"## {titulo} ({len(linhas)})", _tabela(linhas, colunas_ocorrencias)])
    partes.extend(["## Erros de auditoria", _tabela(erros_auditorias, COLUNAS_AUDITORIAS),
                   "Os CSVs relatorio_*.csv acompanham as tabelas e preservam o detalhe das execuções e dos pares."])
    titulos = [linha for linha in execucoes if linha.get("titulo_mudou") == "1"]
    partes.extend([f"## Título diferente da descoberta ({len(titulos)})",
                   _tabela(titulos, ["codigo_ibge", "rodada", "titulo_capturado"])])
    caminho = pasta / "relatorio.md"
    util.gravar_atomico(caminho, ("\n\n".join(partes) + "\n").encode("utf-8"))
    return caminho
