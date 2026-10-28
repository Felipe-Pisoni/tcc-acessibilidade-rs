import gzip
import json
import os
from pathlib import Path
import subprocess

import pytest

from tcc_a11y.ambiente import AmbienteDivergente, caminho_chrome, conferir_versoes
from tcc_a11y.config import carregar_config


pytestmark = pytest.mark.integracao


def test_versoes_fixas():
    cfg = carregar_config()
    versoes = conferir_versoes(cfg)
    assert versoes["lighthouse"] == "13.5.0"
    assert versoes["axe"].startswith("4.")
    assert versoes["chrome"] == cfg["lighthouse"]["chrome_versao"]
    assert versoes["node"]


@pytest.mark.parametrize(("chave", "valor"), [("versao", "0.0.0"), ("chrome_versao", "0.0.0.0"), ("chrome_versao", "")])
def test_versoes_divergentes(chave, valor):
    cfg = carregar_config()
    cfg["lighthouse"][chave] = valor
    with pytest.raises(AmbienteDivergente):
        conferir_versoes(cfg)


def test_lighthouse_roda_com_ga(tmp_path, pagina_local):
    cfg = carregar_config()
    pasta = tmp_path / "artefatos"
    relatorio = tmp_path / "lhr.json"
    ambiente = os.environ.copy()
    ambiente["CHROME_PATH"] = str(caminho_chrome(cfg).resolve())
    ambiente["TEMP"] = ambiente["TMP"] = str(tmp_path)
    argumentos = [
        "node", str(Path("node_modules/lighthouse/cli/index.js").resolve()), pagina_local,
        "--chrome-flags=" + " ".join(cfg["lighthouse"]["chrome_flags"]),
        "--only-categories=accessibility", "--preset=desktop",
        *cfg["lighthouse"]["flags"], "-GA=" + str(pasta),
        "--output-path=" + str(relatorio), "--no-enable-error-reporting",
    ]
    resultado = subprocess.run(
        argumentos, env=ambiente, capture_output=True, encoding="utf-8",
        timeout=cfg["coleta"]["timeout_processo_s"],
    )
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
    lhr = json.loads(relatorio.read_text(encoding="utf-8"))
    assert lhr["lighthouseVersion"] == "13.5.0"
    assert "HeadlessChrome" in lhr["environment"]["hostUserAgent"]
    assert lhr["categories"]["accessibility"]["score"] is not None
    artefatos = json.loads((pasta / "artifacts.json").read_text(encoding="utf-8"))
    assert "Accessibility" in artefatos
    print("\nDisposição do -GA:")
    for arquivo in sorted(pasta.rglob("*")):
        if arquivo.is_file():
            print(f"{arquivo.relative_to(tmp_path)}: {arquivo.stat().st_size} bytes")
    print(f"LHR: {relatorio.stat().st_size} bytes")
    dados = (pasta / "artifacts.json").read_bytes()
    print(f"Artefatos: {len(dados)} bytes; gzip: {len(gzip.compress(dados, mtime=0))} bytes")
    print(f"DevtoolsLog dentro de artifacts.json: {'DevtoolsLog' in artefatos}")
