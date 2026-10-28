"""Mapeamento dos metadados instalados para critérios WCAG."""

import json
from pathlib import Path
import re
import subprocess

from tcc_a11y.cobertura import carregar_esperadas
from tcc_a11y.util import escrever_csv


def criterio_de_tag(tag: str) -> str | None:
    correspondencia = re.fullmatch(r"wcag([0-9])([0-9])([0-9]+)", tag)
    return ".".join(correspondencia.groups()) if correspondencia else None


def classificar_tags(tags: list[str]) -> dict:
    criterios = sorted({criterio for tag in tags if (criterio := criterio_de_tag(tag))})
    nivel = versao = ""
    for tag in tags:
        correspondencia = re.fullmatch(r"wcag(2|21|22)(a|aa|aaa)", tag)
        if correspondencia:
            geracao, nivel_tag = correspondencia.groups()
            nivel = nivel_tag.upper()
            versao = {"2": "2.0", "21": "2.1", "22": "2.2"}[geracao]
            break
    classe = "experimental" if "experimental" in tags else "wcag" if criterios or nivel else "boa_pratica"
    return {"criterios": criterios, "nivel": nivel, "versao_wcag": versao, "classe": classe}


def gerar_mapeamentos(cfg: dict, raiz: Path = Path("data")) -> dict:
    esperado = carregar_esperadas()
    resultado = subprocess.run(
        ["node", "lighthouse/mapeamento.mjs"], capture_output=True,
        encoding="utf-8", check=True, shell=False,
    )
    metadados = json.loads(resultado.stdout)
    executadas = set(esperado["executadas"])
    desativadas = set(esperado["desativadas_no_lighthouse"])
    auditorias = {auditoria["id"]: auditoria for auditoria in metadados["auditorias"]}
    cobertura = []
    relacoes = []
    for regra in sorted(metadados["regras"], key=lambda regra: regra["id"]):
        identificador = regra["id"]
        executada = identificador in executadas
        auditoria = auditorias.get(identificador)
        cobertura.append({
            "regra": identificador, "executada": "sim" if executada else "não",
            "motivo_nao_executada": "" if executada else (
                "desativada_no_lighthouse" if identificador in desativadas else "fora_das_tags"
            ),
            "tem_auditoria_lhr": "sim" if auditoria else "não",
            "peso_score": auditoria["peso"] if auditoria else "",
            "grupo_lhr": auditoria["grupo"] if auditoria else "",
            "tags": json.dumps(regra["tags"], ensure_ascii=False),
        })
        if executada and auditoria:
            classificacao = classificar_tags(regra["tags"])
            for criterio in classificacao["criterios"] or [""]:
                relacoes.append({
                    "auditoria": identificador, "criterio": criterio,
                    **{chave: classificacao[chave] for chave in ("nivel", "versao_wcag", "classe")},
                })
    for identificador, auditoria in sorted(auditorias.items()):
        if auditoria["manual"]:
            relacoes.append({
                "auditoria": identificador, "criterio": "", "nivel": "",
                "versao_wcag": "", "classe": "manual",
            })
    pasta = raiz / "mappings"
    pasta.mkdir(parents=True, exist_ok=True)
    escrever_csv(pasta / "cobertura_regras.csv", cobertura, [
        "regra", "executada", "motivo_nao_executada", "tem_auditoria_lhr", "peso_score", "grupo_lhr", "tags",
    ])
    escrever_csv(pasta / "auditoria_wcag.csv", relacoes, [
        "auditoria", "criterio", "nivel", "versao_wcag", "classe",
    ])
    return {"cobertura_regras": cobertura, "auditoria_wcag": relacoes}


def resumo_por_criterio(auditorias: list[dict], auditoria_wcag: list[dict]) -> list[dict]:
    presentes = {linha["auditoria"] for linha in auditorias}
    por_criterio = {}
    for linha in auditoria_wcag:
        if linha["criterio"] and linha["auditoria"] in presentes:
            por_criterio.setdefault(linha["criterio"], set()).add(linha["auditoria"])
    return [
        {"criterio": criterio, "n_auditorias": len(associadas)}
        for criterio, associadas in sorted(por_criterio.items())
    ]
