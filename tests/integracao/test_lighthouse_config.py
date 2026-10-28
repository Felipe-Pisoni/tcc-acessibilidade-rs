"""Contrato da coleta na mesma navegação e do isolamento do processo."""

import json
import os
from pathlib import Path
import subprocess
import time
from unittest.mock import MagicMock

import psutil
import pytest

from tcc_a11y.ambiente import caminho_chrome
from tcc_a11y.coleta import lighthouse_cli


pytestmark = pytest.mark.integracao
PAGINAS = Path(__file__).parents[1] / "fixtures" / "paginas"


def _chromes(cfg):
    executavel = os.path.normcase(str(caminho_chrome(cfg).resolve()))
    encontrados = []
    for processo in psutil.process_iter(["exe"]):
        try:
            if processo.info["exe"] and os.path.normcase(processo.info["exe"]) == executavel:
                encontrados.append(processo)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return encontrados


@pytest.fixture(autouse=True)
def nenhum_chrome_vivo(cfg):
    yield
    limite = time.monotonic() + 5
    while _chromes(cfg) and time.monotonic() < limite:
        time.sleep(0.1)
    vivos = _chromes(cfg)
    try:
        assert not vivos, f"Chrome permaneceu vivo: {[p.pid for p in vivos]}"
    finally:
        for processo in vivos:
            lighthouse_cli.matar_arvore(processo.pid)


@pytest.fixture
def preparar(servidor, tmp_path, cfg):
    for arquivo in PAGINAS.glob("*.html"):
        servidor.adicionar("/" + arquivo.name, corpo=arquivo.read_bytes())

    def criar(pagina="k_elementos", *, https=False):
        url = (servidor.url_https if https else servidor.url_http)(f"/{pagina}.html")
        saida = tmp_path / "lhr.json"
        artefatos = tmp_path / "artefatos"
        pasta_tmp = tmp_path / "temporarios"
        comando = lighthouse_cli.montar_comando(url, saida, artefatos, cfg)
        env = lighthouse_cli.ambiente_processo(cfg, pasta_tmp)
        return comando, env, saida, artefatos, pasta_tmp

    return criar


@pytest.fixture
def executar(preparar, cfg):
    def coletar(pagina="k_elementos", *, https=False, texto_chars=None):
        comando, env, saida, pasta, _ = preparar(pagina, https=https)
        if texto_chars is not None:
            env["TCC_TEXTO_INICIO_CHARS"] = str(texto_chars)
        resultado = lighthouse_cli.rodar(comando, cfg["coleta"]["timeout_processo_s"], env)
        assert not resultado.expirou, resultado.stderr
        assert resultado.returncode == 0, resultado.stdout + resultado.stderr
        lhr = json.loads(saida.read_text(encoding="utf-8"))
        assert "runtimeError" not in lhr, lhr.get("runtimeError")
        return lhr, lighthouse_cli.ler_artefatos(pasta)

    return coletar


def _contagem(lhr):
    auditoria = lhr["audits"]["tcc-contagem-dom"]
    assert auditoria["scoreDisplayMode"] == "informative", auditoria
    detalhes = auditoria["details"]
    assert set(detalhes) == {"type", "antes", "depois"}
    assert detalhes["type"] == "debugdata"
    chaves = {"body", "documento", "iframes", "hosts_iframe", "area_iframes_viewport",
              "area_iframes_documento", "titulo", "url", "t", "texto_tamanho"}
    assert set(detalhes["antes"]) == chaves | {"texto_inicio"}
    assert set(detalhes["depois"]) == chaves
    return detalhes


def test_k_elementos(executar):
    lhr, _ = executar()
    antes = _contagem(lhr)["antes"]
    assert antes["body"] == 25
    assert antes["documento"] == 31
    assert antes["iframes"] == 0
    assert antes["hosts_iframe"] == []
    assert antes["area_iframes_viewport"] == antes["area_iframes_documento"] == 0


def test_shadow(executar):
    lhr, _ = executar("shadow")
    assert _contagem(lhr)["antes"]["body"] == 8


def test_frameset(executar):
    lhr, _ = executar("frameset")
    detalhes = _contagem(lhr)
    antes = detalhes["antes"]
    assert antes["body"] is None
    assert antes["texto_inicio"] == ""
    assert antes["texto_tamanho"] == 0
    assert detalhes["depois"]["body"] is None
    assert detalhes["depois"]["texto_tamanho"] == 0
    assert antes["iframes"] == 2
    print(f"Área dos frames na viewport: {antes['area_iframes_viewport']}")
    assert antes["area_iframes_viewport"] >= 0.99


def test_iframe_mesma_origem(executar):
    lhr, _ = executar("iframe_mesma_origem")
    assert len(lhr["audits"]["image-alt"]["details"]["items"]) == 3
    antes = _contagem(lhr)["antes"]
    assert antes["body"] == 4
    assert antes["iframes"] == 1
    assert antes["hosts_iframe"] == ["localhost"]


def test_incomplete_cortado(executar):
    _, dados = executar("contraste_incompleto")
    incompletas = dados["artifacts"]["Accessibility"]["incomplete"]
    contraste = next(regra for regra in incompletas if regra["id"] == "color-contrast")
    assert len(contraste["nodes"]) == 1


def test_area_tela_cheia(executar):
    lhr, _ = executar("iframe_tela_cheia")
    antes = _contagem(lhr)["antes"]
    assert antes["area_iframes_viewport"] >= 0.99
    assert antes["area_iframes_documento"] >= 0.99


def test_area_pequeno(executar):
    lhr, _ = executar("iframe_pequeno")
    antes = _contagem(lhr)["antes"]
    assert antes["area_iframes_viewport"] == pytest.approx(0.0473, abs=0.001)
    assert antes["area_iframes_documento"] == pytest.approx(0.0473, abs=0.001)


def test_area_sobrepostos(executar):
    lhr, _ = executar("iframes_sobrepostos")
    antes = _contagem(lhr)["antes"]
    assert antes["area_iframes_viewport"] == pytest.approx(0.9574, abs=0.005)
    assert antes["area_iframes_documento"] == pytest.approx(0.9574, abs=0.005)
    assert antes["iframes"] == 2
    assert antes["hosts_iframe"] == ["localhost"]


@pytest.fixture(scope="module")
def config_resolvido():
    codigo = """
        import config from './lighthouse/config.mjs';
        import {initializeConfig} from './node_modules/lighthouse/core/config/config.js';
        import {userAgents} from './node_modules/lighthouse/core/config/constants.js';
        const {resolvedConfig} = await initializeConfig('navigation', config);
        console.log(JSON.stringify({
          ids: resolvedConfig.artifacts.map(artefato => artefato.id),
          categoria: resolvedConfig.categories.tcc,
          settings: resolvedConfig.settings,
          uaDesktop: userAgents.desktop,
          requisitos: resolvedConfig.audits.find(auditoria =>
            auditoria.implementation.meta.id === 'tcc-contagem-dom'
          ).implementation.meta.requiredArtifacts,
        }));
    """
    resultado = subprocess.run(["node", "--input-type=module", "-e", codigo],
                               capture_output=True, encoding="utf-8", check=True)
    return json.loads(resultado.stdout)


def test_config_resolvido(config_resolvido):
    ids = config_resolvido["ids"]
    indice = ids.index("Accessibility")
    assert ids[indice - 1:indice + 2] == [
        "ContagemDomAntes", "Accessibility", "ContagemDomDepois",
    ]
    assert "DevtoolsLog" in ids
    assert config_resolvido["requisitos"] == [
        "ContagemDomAntes", "ContagemDomDepois", "DevtoolsLog",
    ]
    assert config_resolvido["categoria"]["title"] == "Contexto TCC"
    assert config_resolvido["categoria"]["auditRefs"] == [{"id": "tcc-contagem-dom", "weight": 0}]
    settings = config_resolvido["settings"]
    assert settings["emulatedUserAgent"] == config_resolvido["uaDesktop"]
    assert settings["onlyCategories"] == ["accessibility", "tcc"]
    assert settings["formFactor"] == "desktop"
    assert settings["screenEmulation"] == {
        "mobile": False, "width": 1350, "height": 940,
        "deviceScaleFactor": 1, "disabled": False,
    }
    assert settings["throttlingMethod"] == "provided"


def test_ordem_artefatos(config_resolvido, executar):
    ids = config_resolvido["ids"]
    indice = ids.index("Accessibility")
    assert ids[indice - 1:indice + 2] == [
        "ContagemDomAntes", "Accessibility", "ContagemDomDepois",
    ]
    lhr, _ = executar()
    detalhes = _contagem(lhr)
    assert detalhes["antes"]["t"] < detalhes["depois"]["t"]


def test_texto_inicio_respeita_env(executar):
    lhr, _ = executar(texto_chars=50)
    antes = _contagem(lhr)["antes"]
    assert len(antes["texto_inicio"]) == 50
    assert antes["texto_tamanho"] > 50


@pytest.mark.parametrize("valor", [None, "", "0", "-1", "1.5", "abc", "50x"])
def test_sem_env_falha_com_mensagem(valor):
    env = os.environ.copy()
    env.pop("TCC_TEXTO_INICIO_CHARS", None)
    if valor is not None:
        env["TCC_TEXTO_INICIO_CHARS"] = valor
    codigo = """
        import assert from 'node:assert/strict';
        import ContagemDom from './lighthouse/contagem-dom-gatherer.mjs';
        for (const antes of [true, false]) {
          await assert.rejects(async () => new ContagemDom(antes).getArtifact({}),
            {message: 'TCC_TEXTO_INICIO_CHARS ausente ou inválida'});
        }
    """
    subprocess.run(["node", "--input-type=module", "-e", codigo], env=env,
                   capture_output=True, encoding="utf-8", check=True)


def test_lhr_desktop_headless(executar):
    lhr, _ = executar()
    assert lhr["configSettings"]["formFactor"] == "desktop"
    assert lhr["configSettings"]["screenEmulation"] == {
        "mobile": False, "width": 1350, "height": 940,
        "deviceScaleFactor": 1, "disabled": False,
    }
    assert lhr["configSettings"]["onlyCategories"] == ["accessibility", "tcc"]
    assert lhr["configSettings"]["throttlingMethod"] == "provided"
    assert lhr["lighthouseVersion"] == "13.5.0"
    assert "HeadlessChrome" in lhr["environment"]["hostUserAgent"]


def test_autoassinado_aceito(executar):
    lhr, _ = executar(https=True)
    assert lhr["categories"]["accessibility"]["score"] is not None


def test_devtoolslog_presente(executar):
    _, dados = executar()
    assert dados["devtoolslog"] is not None
    assert any(
        entrada["method"] == "Network.requestWillBeSent"
        and entrada["params"]["request"]["url"].startswith("http://localhost:")
        for entrada in dados["devtoolslog"]
    )


def test_timeout_mata_arvore(preparar):
    comando, env, _, _, _ = preparar("trava")
    resultado = lighthouse_cli.rodar(comando, 20, env)
    assert resultado.expirou
    assert resultado.returncode is None


def test_interrupcao_mata_arvore(preparar, monkeypatch, cfg):
    comando, env, _, _, pasta_tmp = preparar("trava")

    def interromper(processo, timeout_s):
        time.sleep(8)
        assert processo.poll() is None
        assert _chromes(cfg), "O Chrome deve ter iniciado antes da interrupção"
        raise KeyboardInterrupt

    monkeypatch.setattr(lighthouse_cli, "_aguardar", interromper)
    with pytest.raises(KeyboardInterrupt):
        lighthouse_cli.rodar(comando, 60, env)
    assert not _chromes(cfg)
    assert lighthouse_cli.apagar_com_retentativas(pasta_tmp)


def test_temp_da_execucao_usado(preparar, monkeypatch):
    comando, env, _, _, pasta_tmp = preparar("trava")
    temporario_sistema = Path(os.environ["TEMP"])
    perfis_antes = set(temporario_sistema.glob("lighthouse.*"))
    aguardar = lighthouse_cli._aguardar

    def conferir(processo, timeout_s):
        limite = time.monotonic() + 12
        while not list(pasta_tmp.glob("lighthouse.*")) and time.monotonic() < limite:
            assert processo.poll() is None
            time.sleep(0.1)
        assert list(pasta_tmp.glob("lighthouse.*"))
        assert set(temporario_sistema.glob("lighthouse.*")) == perfis_antes
        return aguardar(processo, 1)

    monkeypatch.setattr(lighthouse_cli, "_aguardar", conferir)
    assert lighthouse_cli.rodar(comando, 20, env).expirou


def test_comando_e_ambiente(cfg, tmp_path):
    saida = tmp_path / "relatório com espaço.json"
    pasta = tmp_path / "artefatos com espaço"
    assert lighthouse_cli.arquivos_config() == [
        Path("lighthouse/config.mjs"), Path("lighthouse/contagem-dom-gatherer.mjs"),
        Path("lighthouse/contagem-dom-audit.mjs"),
    ]
    assert all(arquivo.is_file() for arquivo in lighthouse_cli.arquivos_config())
    assert lighthouse_cli.montar_comando("https://exemplo.test/", saida, pasta, cfg) == [
        "node", "node_modules/lighthouse/cli/index.js", "https://exemplo.test/",
        "--config-path=lighthouse/config.mjs", f"--output-path={saida}",
        f"--max-wait-for-load={cfg['coleta']['max_wait_for_load_ms']}",
        *cfg["lighthouse"]["flags"],
        "--chrome-flags=" + " ".join(cfg["lighthouse"]["chrome_flags"]), f"-GA={pasta}",
    ]
    original = os.environ.copy()
    pasta_tmp = tmp_path / "temporarios"
    env = lighthouse_cli.ambiente_processo(cfg, pasta_tmp)
    assert pasta_tmp.is_dir()
    assert env["CHROME_PATH"] == str(caminho_chrome(cfg).resolve())
    assert env["TEMP"] == env["TMP"] == str(pasta_tmp)
    assert env["TCC_PASTA_EXECUCAO"] == str(pasta_tmp)
    assert env["TCC_TEXTO_INICIO_CHARS"] == str(cfg["coleta"]["texto_inicio_chars"])
    assert os.environ == original


def test_ler_artefatos_sem_log(tmp_path):
    (tmp_path / "artifacts.json").write_text('{"titulo": "Município"}', encoding="utf-8")
    assert lighthouse_cli.ler_artefatos(tmp_path) == {
        "artifacts": {"titulo": "Município"}, "devtoolslog": None,
    }


def test_apagar_com_retentativas(tmp_path, monkeypatch):
    chamadas = []
    esperas = []
    apagar_original = lighthouse_cli.shutil.rmtree

    def apagar(pasta):
        chamadas.append(pasta)
        if len(chamadas) < 3:
            raise PermissionError("Pasta ocupada")
        apagar_original(pasta)

    monkeypatch.setattr(lighthouse_cli.shutil, "rmtree", apagar)
    monkeypatch.setattr(lighthouse_cli.time, "sleep", esperas.append)
    assert lighthouse_cli.apagar_com_retentativas(tmp_path, tentativas=3, espera_s=0.2)
    caminho = "\\\\?\\" + str(tmp_path.resolve()) if os.name == "nt" else str(tmp_path)
    assert chamadas == [caminho] * 3
    assert esperas == [0.2, 0.2]
    chamadas.clear()
    esperas.clear()
    tmp_path.mkdir()
    assert not lighthouse_cli.apagar_com_retentativas(tmp_path, tentativas=2, espera_s=0.3)
    assert esperas == [0.3]


def test_excecao_mata_arvore(preparar, monkeypatch):
    comando, env, _, _, _ = preparar("trava")

    def falhar(processo, timeout_s):
        time.sleep(8)
        raise RuntimeError("Falha na espera")

    monkeypatch.setattr(lighthouse_cli, "_aguardar", falhar)
    with pytest.raises(RuntimeError, match="Falha na espera"):
        lighthouse_cli.rodar(comando, 60, env)


@pytest.mark.parametrize("modo", ["sucesso", "timeout", "interrupcao", "excecao"])
def test_rodar_preserva_saida_e_falhas(modo, monkeypatch):
    processo = MagicMock()
    processo.__enter__.return_value = processo
    processo.pid = 1234
    processo.returncode = 7 if modo == "sucesso" else None
    processo.poll.return_value = processo.returncode
    processo.communicate.return_value = ("Saída parcial", "Diagnóstico")
    abrir = MagicMock(return_value=processo)
    matar = MagicMock()
    falha = {
        "timeout": subprocess.TimeoutExpired(["node"], 12),
        "interrupcao": KeyboardInterrupt(),
        "excecao": ValueError("Falha original"),
    }.get(modo)
    aguardar = MagicMock(side_effect=falha) if falha else MagicMock(
        return_value=("Saída completa", "Diagnóstico"),
    )
    monkeypatch.setattr(lighthouse_cli.subprocess, "Popen", abrir)
    monkeypatch.setattr(lighthouse_cli, "matar_arvore", matar)
    monkeypatch.setattr(lighthouse_cli, "_aguardar", aguardar)
    if modo in {"interrupcao", "excecao"}:
        with pytest.raises(type(falha)) as capturada:
            lighthouse_cli.rodar(["node", "pasta com espaço"], 12, {"TEMP": "temporarios"})
        assert capturada.value is falha
    else:
        resultado = lighthouse_cli.rodar(["node", "pasta com espaço"], 12, {"TEMP": "temporarios"})
        assert resultado == lighthouse_cli.ProcessoResultado(
            7 if modo == "sucesso" else None,
            "Saída completa" if modo == "sucesso" else "Saída parcial",
            "Diagnóstico", modo == "timeout",
        )
    assert abrir.call_args.args == (["node", "pasta com espaço"],)
    assert abrir.call_args.kwargs["shell"] is False
    assert abrir.call_args.kwargs["env"] == {"TEMP": "temporarios"}
    aguardar.assert_called_once_with(processo, 12)
    if modo == "sucesso":
        matar.assert_not_called()
    else:
        matar.assert_called_once_with(1234)


@pytest.mark.parametrize("tipo", ["ausente", "frameset"])
def test_geometria_e_dom_sem_body(tipo):
    env = os.environ.copy()
    env["TCC_TEXTO_INICIO_CHARS"] = "50"
    codigo = """
        import assert from 'node:assert/strict';
        import ContagemDom from './lighthouse/contagem-dom-gatherer.mjs';
        const frame = (retangulo, src, visibility = 'visible') => ({
          getAttribute: () => src,
          getBoundingClientRect: () => ({...retangulo,
            width: retangulo.right - retangulo.left,
            height: retangulo.bottom - retangulo.top}),
          visibility,
        });
        const frames = [
          frame({left: -30, top: -40, right: 70, bottom: 60}, '/conteudo'),
          frame({left: 20, top: 10, right: 120, bottom: 110}, 'https://z.test/'),
          frame({left: -30, top: -40, right: 170, bottom: 160}, 'https://a.test/', 'hidden'),
          frame({left: 0, top: 0, right: 0, bottom: 20}, 'http://['),
        ];
        globalThis.scrollX = 30;
        globalThis.scrollY = 40;
        globalThis.innerWidth = 100;
        globalThis.innerHeight = 100;
        globalThis.getComputedStyle = elemento => ({visibility: elemento.visibility});
        globalThis.location = {href: 'https://local.test/pagina'};
        globalThis.document = {
          body: null,
          documentElement: {scrollWidth: 200, scrollHeight: 200},
          title: 'Documento sem body',
          baseURI: location.href,
          querySelectorAll: seletor => seletor === '*' ? [1, 2, 3] : frames,
        };
        if (process.argv[1] === 'frameset') {
          document.body = {
            localName: 'frameset',
            innerText: 'Texto que não deve ser contado',
            querySelectorAll: () => frames,
          };
        }
        const contexto = {driver: {executionContext: {
          evaluate: (funcao, opcoes) => funcao(...opcoes.args),
        }}};
        const antes = await new ContagemDom(true).getArtifact(contexto);
        assert.equal(antes.body, null);
        assert.equal(antes.documento, 3);
        assert.equal(antes.iframes, 4);
        assert.deepEqual(antes.hosts_iframe, ['a.test', 'local.test', 'z.test']);
        assert.equal(antes.area_iframes_viewport, 1);
        assert.equal(antes.area_iframes_documento, 0.4375);
        assert.equal(antes.texto_inicio, '');
        assert.equal(antes.texto_tamanho, 0);
        const depois = await new ContagemDom(false).getArtifact(contexto);
        assert.equal('texto_inicio' in depois, false);
    """
    resultado = subprocess.run(["node", "--input-type=module", "-e", codigo, tipo], env=env,
                               capture_output=True, encoding="utf-8", check=False)
    assert resultado.returncode == 0, resultado.stdout + resultado.stderr
