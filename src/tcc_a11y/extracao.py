"""Tabelas de execuções e auditorias extraídas dos relatórios brutos."""

import json
from pathlib import Path

import pandas as pd

from tcc_a11y import util
from tcc_a11y.coleta import manifesto


COLUNAS_EXECUCOES = manifesto.COLUNAS_MANIFESTO + [
    "score_a11y", "dom_body_antes", "dom_body_depois", "dom_documento_antes",
    "dom_documento_depois", "dom_variacao", "dom_instavel", "n_iframes",
    "hosts_iframe", "area_iframes_viewport", "area_iframes_documento",
    "iframe_dominante",
]
COLUNAS_AUDITORIAS = [
    "id_execucao", "codigo_ibge", "rodada", "auditoria", "tipo", "resultado",
    "n_elementos", "impacto", "peso_score", "grupo_lhr", "mensagem_erro",
]


def linhas_auditorias(lhr: dict, id_execucao: str, codigo_ibge: str, rodada: int) -> list[dict]:
    linhas = []
    for referencia in lhr["categories"]["accessibility"]["auditRefs"]:
        nome = referencia["id"]
        if nome == "tcc-contagem-dom":
            continue
        auditoria = lhr["audits"].get(nome, {})
        modo = auditoria.get("scoreDisplayMode")
        resultado = "error"
        mensagem_erro = ""
        if nome not in lhr["audits"]:
            mensagem_erro = "auditoria ausente no LHR"
        elif modo == "binary":
            score = auditoria.get("score")
            if score in (0, 1):
                resultado = "pass" if score == 1 else "fail"
            else:
                mensagem_erro = f"binary com score {score}"
        elif modo in ("notApplicable", "manual", "informative", "error"):
            resultado = "not_applicable" if modo == "notApplicable" else modo
            if resultado == "error":
                mensagem_erro = auditoria.get("errorMessage", "")
        else:
            mensagem_erro = f"scoreDisplayMode desconhecido: {modo}"
        detalhes = auditoria.get("details") or {}
        linhas.append({
            "id_execucao": id_execucao,
            "codigo_ibge": codigo_ibge,
            "rodada": rodada,
            "auditoria": nome,
            "tipo": "manual" if modo == "manual" else "axe",
            "resultado": resultado,
            "n_elementos": len(detalhes.get("items", [])) if resultado == "fail" else 0 if resultado == "pass" else "",
            "impacto": (detalhes.get("debugData") or {}).get("impact", "") if resultado == "fail" else "",
            "peso_score": referencia["weight"],
            "grupo_lhr": referencia.get("group", ""),
            "mensagem_erro": mensagem_erro,
        })
    return linhas


def linha_execucao(linha_manifesto: dict, lhr: dict | None, cfg: dict) -> dict:
    linha = dict(linha_manifesto)
    linha.update(dict.fromkeys(COLUNAS_EXECUCOES[len(manifesto.COLUNAS_MANIFESTO):], ""))
    if lhr is None:
        return linha
    categoria = lhr.get("categories", {}).get("accessibility", {})
    score = categoria.get("score")
    if score is not None:
        linha["score_a11y"] = score
    detalhes = (lhr.get("audits", {}).get("tcc-contagem-dom", {}).get("details") or {})
    antes = detalhes.get("antes") or {}
    depois = detalhes.get("depois") or {}
    for momento, medidas in (("antes", antes), ("depois", depois)):
        for medida in ("body", "documento"):
            valor = medidas.get(medida)
            if valor is not None:
                linha[f"dom_{medida}_{momento}"] = valor
    for coluna, medida in (
        ("n_iframes", "iframes"), ("hosts_iframe", "hosts_iframe"),
        ("area_iframes_viewport", "area_iframes_viewport"),
        ("area_iframes_documento", "area_iframes_documento"),
    ):
        valor = antes.get(medida)
        if valor is not None:
            linha[coluna] = valor
    base, final = antes.get("body"), depois.get("body")
    if base is not None and base != 0 and final is not None:
        variacao = abs(final - base) / base
        linha["dom_variacao"] = variacao
        linha["dom_instavel"] = variacao > cfg["coleta"]["dom_variacao_max"]
    area = antes.get("area_iframes_viewport")
    if area is not None:
        linha["iframe_dominante"] = area >= cfg["coleta"]["iframe_dominante_min"]
    return linha


def _texto(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "1" if valor else "0"
    if isinstance(valor, list):
        return "|".join(str(item) for item in valor)
    return str(valor)


def _gravar_tabela(pasta: Path, nome: str, linhas: list[dict], colunas: list[str]) -> None:
    textos = [{coluna: _texto(linha.get(coluna, "")) for coluna in colunas} for linha in linhas]
    util.escrever_csv(pasta / f"{nome}.csv", textos, colunas)
    tabela = pd.DataFrame(textos, columns=colunas, dtype=str)
    tabela.to_parquet(pasta / f"{nome}.parquet", engine="pyarrow", index=False)


def extrair(fase: str, cfg: dict, raiz: Path = Path("data")) -> dict:
    execucoes = []
    auditorias = []
    for linha in manifesto.ler(raiz / "manifest.csv"):
        if linha["fase"] != fase:
            continue
        lhr = None
        caminho = raiz / linha["arquivo_json"]
        if linha["arquivo_json"]:
            try:
                if linha["status"] == "sucesso" and util.sha256_arquivo(caminho) != linha["sha256_json"]:
                    raise ValueError(f"Execução {linha['id_execucao']}: SHA-256 do arquivo_json divergente")
                with caminho.open(encoding="utf-8") as arquivo:
                    lhr = json.load(arquivo)
            except FileNotFoundError:
                pass
        if linha["status"] == "sucesso" and lhr is None:
            raise ValueError(
                f"Execução {linha['id_execucao']}: LHR ausente em {caminho} "
                f"(arquivo_json={linha['arquivo_json']!r})"
            )
        execucoes.append(linha_execucao(linha, lhr, cfg))
        if linha["status"] == "sucesso":
            auditorias.extend(linhas_auditorias(
                lhr, linha["id_execucao"], linha["codigo_ibge"], int(linha["rodada"]),
            ))
    pasta = raiz / "processed" / fase
    pasta.mkdir(parents=True, exist_ok=True)
    _gravar_tabela(pasta, "execucoes", execucoes, COLUNAS_EXECUCOES)
    _gravar_tabela(pasta, "auditorias", auditorias, COLUNAS_AUDITORIAS)
    return {"execucoes": len(execucoes), "auditorias": len(auditorias)}
