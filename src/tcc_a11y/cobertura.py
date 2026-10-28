"""Inventário empírico das regras executadas pelo Lighthouse."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread

from tcc_a11y import ambiente
from tcc_a11y.coleta import lighthouse_cli
from tcc_a11y.util import gravar_atomico


DESATIVADAS_LH_13_5 = frozenset({
    "area-alt", "aria-braille-equivalent", "aria-roledescription", "audio-caption",
    "blink", "duplicate-id", "frame-focusable-content", "frame-title-unique",
    "marquee", "nested-interactive", "no-autoplay-audio", "role-img-alt",
    "scrollable-region-focusable", "server-side-image-map", "summary-name", "aria-tab-name",
})

HABILITADAS_LH_13_5 = frozenset({
    "accesskeys", "aria-allowed-role", "aria-conditional-attr", "aria-deprecated-role",
    "aria-dialog-name", "aria-prohibited-attr", "aria-treeitem-name", "aria-text",
    "autocomplete-valid", "empty-heading", "heading-order", "html-xml-lang-mismatch",
    "identical-links-same-purpose", "image-redundant-alt", "input-button-name",
    "label-content-name-mismatch", "landmark-one-main", "link-in-text-block", "meta-viewport",
    "presentation-role-conflict", "select-name", "skip-link", "svg-img-alt", "tabindex",
    "table-duplicate-name", "table-fake-caption", "target-size", "td-has-header",
})


class CoberturaDivergente(Exception):
    """O conjunto executado ou a versão do axe diverge da referência."""


def regras_executadas(accessibility: dict) -> set[str]:
    return {
        regra["id"]
        for grupo in ("violations", "incomplete", "passes", "notApplicable")
        for regra in accessibility.get(grupo, [])
    }


def rodar_referencia(cfg: dict) -> dict:
    raiz_tmp = Path(".cache/cobertura-tmp")
    raiz_tmp.mkdir(parents=True, exist_ok=True)
    pasta = Path(tempfile.mkdtemp(prefix="tcc-cobertura-", dir=raiz_tmp))
    try:
        tratador = partial(SimpleHTTPRequestHandler, directory=str(Path("lighthouse/referencia").resolve()))
        with ThreadingHTTPServer(("127.0.0.1", 0), tratador) as servidor:
            thread = Thread(target=servidor.serve_forever, daemon=True)
            thread.start()
            try:
                url = f"http://127.0.0.1:{servidor.server_port}/cobertura.html"
                saida = pasta / "lhr.json"
                artefatos = pasta / "artefatos"
                comando = lighthouse_cli.montar_comando(url, saida, artefatos, cfg)
                env = lighthouse_cli.ambiente_processo(cfg, pasta / "temporarios")
                resultado = lighthouse_cli.rodar(comando, cfg["coleta"]["timeout_processo_s"], env)
                if resultado.expirou or resultado.returncode != 0:
                    raise CoberturaDivergente(
                        f"Falha na referência: expirou={resultado.expirou}; "
                        f"retorno={resultado.returncode}; {resultado.stderr}"
                    )
                with saida.open(encoding="utf-8") as arquivo:
                    lhr = json.load(arquivo)
                if lhr.get("runtimeError"):
                    raise CoberturaDivergente(f"Erro na referência: {lhr['runtimeError']}")
                return lighthouse_cli.ler_artefatos(artefatos)["artifacts"]["Accessibility"]
            finally:
                servidor.shutdown()
                thread.join()
    finally:
        if not lighthouse_cli.apagar_com_retentativas(pasta):
            mensagem = f"Não foi possível apagar a pasta temporária: {pasta}"
            erro_original = sys.exception()
            if erro_original is not None:
                erro_original.add_note(mensagem)
            else:
                raise OSError(mensagem)


def gerar_esperadas(cfg: dict) -> dict:
    referencia = rodar_referencia(cfg)
    executadas = regras_executadas(referencia)
    versoes = ambiente.versoes_instaladas(cfg)
    erros = []
    if executadas & DESATIVADAS_LH_13_5:
        erros.append(f"Desativadas executadas: {sorted(executadas & DESATIVADAS_LH_13_5)}")
    if HABILITADAS_LH_13_5 - executadas:
        erros.append(f"Habilitadas ausentes: {sorted(HABILITADAS_LH_13_5 - executadas)}")
    if referencia.get("version") != versoes["axe"]:
        erros.append(f"Versão do axe: referência={referencia.get('version')}, instalada={versoes['axe']}")
    if versoes["lighthouse"] != "13.5.0":
        erros.append(f"Versão do Lighthouse divergente: {versoes['lighthouse']}")
    if erros:
        raise CoberturaDivergente("; ".join(erros))
    esperado = {
        "lighthouse": "13.5.0", "axe": referencia["version"],
        "executadas": sorted(executadas),
        "desativadas_no_lighthouse": sorted(DESATIVADAS_LH_13_5),
    }
    caminho = Path("data/mappings/regras_executadas_esperadas.json")
    caminho.parent.mkdir(parents=True, exist_ok=True)
    gravar_atomico(caminho, (json.dumps(esperado, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return esperado


def carregar_esperadas() -> dict:
    with Path("data/mappings/regras_executadas_esperadas.json").open(encoding="utf-8") as arquivo:
        return json.load(arquivo)


def validar_cobertura(cfg: dict) -> None:
    esperado = carregar_esperadas()
    referencia = rodar_referencia(cfg)
    executadas = regras_executadas(referencia)
    previstas = set(esperado["executadas"])
    erros = []
    if executadas != previstas:
        erros.append(f"Só na referência: {sorted(executadas - previstas)}; só no esperado: {sorted(previstas - executadas)}")
    if referencia.get("version") != esperado["axe"]:
        erros.append(f"Versão do axe: referência={referencia.get('version')}, esperada={esperado['axe']}")
    if erros:
        raise CoberturaDivergente("; ".join(erros))
