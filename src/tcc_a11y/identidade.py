"""Decodificação de HTML e verificação da identidade do portal municipal."""

import codecs
from dataclasses import dataclass
import re

from bs4 import BeautifulSoup
from charset_normalizer import from_bytes

from tcc_a11y.normalizacao import forma_comparacao, normalizar_texto
from tcc_a11y.util import host_sem_www


@dataclass(frozen=True)
class Identidade:
    ok: bool
    motivo: str


def charset_de_content_type(content_type: str | None) -> str | None:
    if not content_type:
        return None
    achado = re.search(
        r'''(?:^|;)\s*charset\s*=\s*(?:"([^"]+)"|'([^']+)'|([^;\s]+))''',
        content_type, re.IGNORECASE,
    )
    if achado is None:
        return None
    return next(grupo for grupo in achado.groups() if grupo is not None).strip().lower()


def decodificar_html(html: bytes, charset_http: str | None, *, max_substituicoes: float) -> str:
    codificacoes = []
    # Os BOM de quatro bytes precisam preceder os de dois bytes.
    for marca, codificacao in (
        (codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"),
        (codecs.BOM_UTF8, "utf-8-sig"),
        (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16"),
    ):
        if html.startswith(marca):
            codificacoes.append(codificacao)
            break
    if charset_http:
        codificacoes.append(charset_http)

    documento = BeautifulSoup(html.decode("latin-1"), "html.parser")
    for meta in documento.find_all("meta"):
        codificacao = meta.get("charset")
        if not codificacao and str(meta.get("http-equiv", "")).lower() == "content-type":
            codificacao = charset_de_content_type(meta.get("content"))
        if codificacao:
            codificacoes.append(codificacao)

    for codificacao in codificacoes:
        if codificacao.lower() in {"iso-8859-1", "latin-1", "latin1", "ascii", "us-ascii"}:
            codificacao = "cp1252"
        try:
            texto = html.decode(codificacao, errors="replace")
        except (LookupError, UnicodeError):
            continue
        if texto.count("�") <= max_substituicoes * max(len(texto), 1):
            return texto

    try:
        return html.decode("utf-8")
    except UnicodeError:
        pass
    detectado = from_bytes(html, preemptive_behaviour=False).best()
    # Em textos curtos, um palpite sem idioma pode até corromper as tags.
    if detectado is not None and detectado.languages:
        return html.decode(detectado.encoding)
    return html.decode("windows-1252", errors="replace")


def extrair_titulo_e_texto(html_texto: str, limite: int) -> tuple[str, str, int]:
    documento = BeautifulSoup(html_texto, "html.parser")
    titulo = " ".join(documento.title.get_text(" ", strip=True).split()) if documento.title else ""
    for elemento in documento.find_all(["script", "style"]):
        elemento.decompose()
    texto = " ".join(documento.body.get_text(" ", strip=True).split()) if documento.body else ""
    return titulo, texto[:limite], len(texto)


def nomes_maximos(titulo: str, nomes_forma: frozenset[str]) -> set[str]:
    t = f" {forma_comparacao(titulo)} "
    achados = {n for n in nomes_forma if f" {n} " in t}
    return {n for n in achados
            if not any(m != n and f" {n} " in f" {m} " for m in achados)}


def verificar_identidade(
    modo: str, *, titulo: str, texto: str, texto_tamanho: int, host_final: str,
    nome_normalizado: str, hosts_variantes: frozenset[str], nomes_forma: frozenset[str],
    cfg: dict, host_esperado: str | None = None,
) -> Identidade:
    if modo == "coleta":
        if host_sem_www(host_final) != host_sem_www(host_esperado or ""):
            return Identidade(False, "host_divergente")
    elif modo != "descoberta":
        raise ValueError(f"Modo de identidade inválido: {modo}")

    descoberta = cfg["descoberta"]
    titulo_forma = f" {forma_comparacao(titulo)} "
    texto_forma = f" {forma_comparacao(texto)} "
    so_titulo = {forma_comparacao(padrao) for padrao in descoberta["padroes_so_titulo"]}
    for chave, motivo in (("padroes_bloqueio", "bloqueio"), ("padroes_erro", "pagina_erro")):
        for padrao in descoberta[chave]:
            forma = forma_comparacao(padrao)
            if f" {forma} " in titulo_forma or (
                texto_tamanho < descoberta["texto_curto_max"]
                and forma not in so_titulo and f" {forma} " in texto_forma
            ):
                return Identidade(False, motivo)

    if modo == "descoberta":
        if " camara " in titulo_forma or "camara" in normalizar_texto(host_final):
            return Identidade(False, "camara")
        if (
            forma_comparacao(nome_normalizado) not in nomes_maximos(titulo, nomes_forma)
            and host_sem_www(host_final) not in hosts_variantes
        ):
            return Identidade(False, "titulo_sem_nome")
        if not any(
            palavra in titulo_forma or palavra in texto_forma
            for palavra in (" prefeitura ", " municipio ")
        ):
            return Identidade(False, "sem_prefeitura")
    return Identidade(True, "identidade_ok")
