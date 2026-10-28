from copy import deepcopy
from dataclasses import replace
import gzip
import json
from pathlib import Path

import pytest

from tcc_a11y import util
from tcc_a11y.coleta import execucao, lighthouse_cli, manifesto
from tcc_a11y.coleta.lighthouse_cli import ProcessoResultado


@pytest.fixture
def preparacao(tmp_path, cfg, monkeypatch):
    with (Path(__file__).parents[1] / "fixtures/lhr/valido.json").open(encoding="utf-8") as arquivo:
        lhr = json.load(arquivo)
    item = execucao.ItemColeta(
        "piloto", "4310207", 1, 1, lhr["requestedUrl"], "ijui.rs.gov.br",
        "Prefeitura de Ijuí", "ijui", frozenset({"ijui.rs.gov.br"}), frozenset({"ijui"}),
    )
    detalhes = lhr["audits"]["tcc-contagem-dom"]["details"]
    artefatos = {
        "Accessibility": {"version": "4.12.0", "passes": [{"id": "image-alt"}]},
        "ContagemDomAntes": detalhes["antes"], "ContagemDomDepois": detalhes["depois"],
    }
    rede = [
        {"method": "Network.requestWillBeSent", "params": {
            "request": {"url": url}, "type": tipo,
        }}
        for url, tipo in [
            ("https://CDN.exemplo.test/a.js", "Script"),
            ("https://cdn.exemplo.test/b.js", "Script"),
            ("https://cdn.exemplo.test/a.css", "Stylesheet"),
            (item.url, "Document"), ("data:text/plain,teste", "Other"),
        ]
    ]

    def rodar(comando, timeout_s, env):
        assert timeout_s == cfg["coleta"]["timeout_processo_s"]
        trabalho = execucao.pasta_trabalho(tmp_path / "raw", item)
        assert Path(env["TEMP"]) == trabalho / "tmp"
        assert env["TMP"] == env["TEMP"]
        (trabalho / "tmp/perfil").write_text("perfil temporário", encoding="utf-8")
        saida = Path(next(a.removeprefix("--output-path=") for a in comando if a.startswith("--output-path=")))
        pasta = Path(next(a.removeprefix("-GA=") for a in comando if a.startswith("-GA=")))
        pasta.mkdir()
        saida.write_text(json.dumps(lhr), encoding="utf-8")
        (pasta / "artifacts.json").write_text(json.dumps(artefatos), encoding="utf-8")
        (pasta / "devtoolslog.json").write_text(json.dumps(rede), encoding="utf-8")
        return ProcessoResultado(0, "", "x" * 5000, False)

    monkeypatch.setattr(lighthouse_cli, "rodar", rodar)
    monkeypatch.setattr(execucao, "checar_tls", lambda host, porta: "invalido")
    monkeypatch.setattr(execucao.suspensao, "relogios", lambda: (100, 100))
    monkeypatch.setattr(util, "timestamp_arquivo", lambda: "20261028T140312Z")
    contexto = {"semente_ordem": 20261029, "sha256_portais": "abc", "esperadas": frozenset({"image-alt"})}
    return item, cfg, tmp_path / "raw", tmp_path / "manifest.csv", contexto, lhr, artefatos


def _executar(preparacao):
    return execucao.executar_item(*preparacao[:5])


def test_pacote_com_surrogate():
    pacote = {"texto_inicio": "x\ud83d"}
    dados = execucao.serializar_pacote(pacote)
    assert json.loads(gzip.decompress(dados)) == pacote
    assert dados == execucao.serializar_pacote(pacote)


def test_limpeza_falha_depois_do_commit_e_aviso(preparacao, monkeypatch, capsys):
    monkeypatch.setattr(lighthouse_cli, "apagar_com_retentativas", lambda *args: False)
    linha = _executar(preparacao)
    assert linha["status"] == "sucesso"
    assert manifesto.ler(preparacao[3])[0]["id_execucao"] == linha["id_execucao"]
    assert "Aviso" in capsys.readouterr().err


def test_lhr_truncado_vira_exit(preparacao, monkeypatch):
    rodar = lighthouse_cli.rodar
    def truncar(*args):
        rodar(*args)
        trabalho = execucao.pasta_trabalho(preparacao[2], preparacao[0])
        (trabalho / "lhr.json").write_text("{", encoding="utf-8")
        return ProcessoResultado(1, "", "relatório truncado", False)
    monkeypatch.setattr(lighthouse_cli, "rodar", truncar)
    linha = _executar(preparacao)
    assert linha["codigo_erro"] == "EXIT_1"
    assert linha["arquivo_json"] == ""
    arquivo = preparacao[2] / "_quarentena/piloto/4310207/piloto_4310207_r1_t1_lhr_invalido.json"
    assert arquivo.read_text(encoding="utf-8") == "{"


@pytest.mark.parametrize("erro", [KeyboardInterrupt, RuntimeError])
def test_tmp_apagado_em_excecao(preparacao, monkeypatch, erro):
    def interromper(*args):
        raise erro

    monkeypatch.setattr(lighthouse_cli, "rodar", interromper)
    with pytest.raises(erro):
        _executar(preparacao)
    trabalho = execucao.pasta_trabalho(preparacao[2], preparacao[0])
    assert not (trabalho / "tmp").exists()
    assert (trabalho / "inicio.json").exists()
    assert not preparacao[3].exists()


@pytest.mark.parametrize("etapa", range(1, 7))
def test_transacao_estado_apos_queda(preparacao, monkeypatch, etapa):
    gravar = util.gravar_atomico
    rodar = lighthouse_cli.rodar
    mover = execucao.os.replace
    acrescentar = manifesto.acrescentar

    def gravar_e_interromper(caminho, dados):
        gravar(caminho, dados)
        if (etapa, caminho.name) in {
            (1, "inicio.json"), (3, "processo.json"), (4, "pacote_axe.json.gz"),
        }:
            raise KeyboardInterrupt

    def rodar_e_interromper(*args):
        resultado = rodar(*args)
        if etapa == 2:
            raise KeyboardInterrupt
        return resultado

    def mover_e_interromper(origem, destino):
        mover(origem, destino)
        if etapa == 5 and Path(destino).name == "20261028T140312Z_run1_t1_axe.json.gz":
            raise KeyboardInterrupt

    def acrescentar_e_interromper(*args):
        acrescentar(*args)
        if etapa == 6:
            raise KeyboardInterrupt

    monkeypatch.setattr(util, "gravar_atomico", gravar_e_interromper)
    monkeypatch.setattr(lighthouse_cli, "rodar", rodar_e_interromper)
    monkeypatch.setattr(execucao.os, "replace", mover_e_interromper)
    monkeypatch.setattr(manifesto, "acrescentar", acrescentar_e_interromper)
    with pytest.raises(KeyboardInterrupt):
        _executar(preparacao)
    item, _, raiz, caminho, *_ = preparacao
    trabalho = execucao.pasta_trabalho(raiz, item)
    assert trabalho.is_dir()
    assert (trabalho / "inicio.json").is_file()
    inicio = json.loads((trabalho / "inicio.json").read_text(encoding="utf-8"))
    assert inicio["inicio_utc"]
    assert inicio["ts"] == "20261028T140312Z"
    assert not (trabalho / "tmp").exists()
    assert (trabalho / "processo.json").exists() == (etapa >= 3)
    assert (trabalho / "pacote_axe.json.gz").exists() == (etapa == 4)
    finais = execucao.nomes_finais(raiz, item, "20261028T140312Z")
    assert all(p.exists() for p in finais) == (etapa >= 5)
    assert caminho.exists() == (etapa == 6)
    if etapa >= 3:
        proc = json.loads((trabalho / "processo.json").read_text(encoding="utf-8"))
        assert set(proc) == {
            "returncode", "expirou", "stderr_fim", "suspensao_s", "tls_status",
            "inicio_utc", "fim_utc", "comando", "ts",
        }
        assert proc["stderr_fim"] == "x" * 4000
        assert proc["tls_status"] == "invalido"
    if etapa == 6:
        assert len(manifesto.ler(caminho)) == 1


@pytest.mark.parametrize(("esperadas", "cobertura"), [(frozenset({"image-alt"}), 1), (frozenset({"outra"}), 0)])
def test_cobertura_ok_e_divergente(preparacao, esperadas, cobertura):
    preparacao[4]["esperadas"] = esperadas
    linha = _executar(preparacao)
    item, _, raiz, caminho, *_ = preparacao
    assert linha["status"] == "sucesso"
    assert linha["cobertura_ok"] == cobertura
    assert not execucao.pasta_trabalho(raiz, item).exists()
    assert manifesto.ler(caminho)[0]["cobertura_ok"] == str(cobertura)
    assert linha["arquivo_json"] == "raw/piloto/4310207/20261028T140312Z_run1_t1.json"
    assert linha["arquivo_axe"] == "raw/piloto/4310207/20261028T140312Z_run1_t1_axe.json.gz"
    assert linha["sha256_json"] == util.sha256_arquivo(raiz.parent / linha["arquivo_json"])
    assert linha["sha256_axe"] == util.sha256_arquivo(raiz.parent / linha["arquivo_axe"])
    assert linha["lighthouse_versao"] == "13.5.0"
    assert linha["axe_versao"] == "4.12.0"
    assert linha["chrome_versao"] == "156.0.8078.73"
    assert linha["sha256_config_yaml"] == util.sha256_arquivo(Path("config.yaml"))
    assert linha["sha256_config_lighthouse"] == util.sha256_bytes(b"".join(p.read_bytes() for p in lighthouse_cli.arquivos_config()))
    assert linha["semente_ordem"] == 20261029
    assert linha["sha256_portais"] == "abc"
    assert linha["recuperado"] == 0
    assert linha["tls_status"] == "invalido"
    with gzip.open(raiz.parent / linha["arquivo_axe"], "rt", encoding="utf-8") as arquivo:
        pacote = json.load(arquivo)
    assert pacote["hosts_requisitados"] == [
        {"host": "cdn.exemplo.test", "tipos": ["Script", "Stylesheet"]},
        {"host": "ijui.rs.gov.br", "tipos": ["Document"]},
    ]


def test_falha_sem_lhr(preparacao, monkeypatch):
    monkeypatch.setattr(lighthouse_cli, "rodar", lambda *args: ProcessoResultado(1, "", "falhou", False))
    linha = _executar(preparacao)
    assert linha["codigo_erro"] == "EXIT_1"
    assert linha["arquivo_json"] == linha["arquivo_axe"] == ""
    assert linha["sha256_json"] == linha["sha256_axe"] == ""
    assert not list(preparacao[2].rglob("*.gz"))
    assert not execucao.pasta_trabalho(preparacao[2], preparacao[0]).exists()


def test_execucao_pacote_invalido(preparacao):
    preparacao[6]["ContagemDomAntes"] = {"__ERROR__": True, "message": "Falha"}
    preparacao[5]["audits"]["tcc-contagem-dom"] = {"scoreDisplayMode": "error"}
    linha = _executar(preparacao)
    assert linha["codigo_erro"] == "PACOTE_INVALIDO"
    assert linha["conta_tentativa"] == 1
    assert linha["cobertura_ok"] == 0


def test_execucao_artefatos_ausentes(preparacao, monkeypatch):
    rodar = lighthouse_cli.rodar

    def sem_artefatos(*args):
        resultado = rodar(*args)
        trabalho = execucao.pasta_trabalho(preparacao[2], preparacao[0])
        (trabalho / "artefatos/artifacts.json").unlink()
        return resultado

    monkeypatch.setattr(lighthouse_cli, "rodar", sem_artefatos)
    linha = _executar(preparacao)
    assert linha["codigo_erro"] == "PACOTE_INVALIDO"
    assert linha["conta_tentativa"] == 1
    assert linha["cobertura_ok"] == 0


def test_pacote_frameset(preparacao):
    preparacao[6]["ContagemDomAntes"]["body"] = None
    pacote = execucao.montar_pacote({"artifacts": preparacao[6]})
    assert execucao.validar_pacote(pacote)
    assert pacote["hosts_requisitados"] == []


@pytest.mark.parametrize("chave", ["Accessibility", "ContagemDomAntes", "ContagemDomDepois"])
@pytest.mark.parametrize("valor", [
    None, {"__ERROR__": True}, {"type": "error", "message": "Falha"},
    {"sentinel": "__ErrorSentinel", "message": "Falha", "stack": "origem"},
    {"sentinel": "__LighthouseErrorSentinel", "code": "ERRO_REDE", "properties": {}},
])
def test_validar_pacote_erro(preparacao, chave, valor):
    artefatos = deepcopy(preparacao[6])
    artefatos[chave] = valor
    pacote = execucao.montar_pacote({"artifacts": artefatos, "devtoolslog": None})
    assert not execucao.validar_pacote(pacote)


def test_validar_pacote_sem_versao(preparacao):
    preparacao[6]["Accessibility"]["version"] = ""
    assert not execucao.validar_pacote(execucao.montar_pacote({"artifacts": preparacao[6]}))


@pytest.mark.parametrize("conteudo", [None, "{", "[]", '{"ContagemDomAntes":{"__ERROR__":true}}'])
def test_ler_artefatos_ausentes_ou_com_erro(tmp_path, conteudo):
    if conteudo is not None:
        (tmp_path / "artifacts.json").write_text(conteudo, encoding="utf-8")
    (tmp_path / "devtoolslog.json").write_text("{", encoding="utf-8")
    artefatos = lighthouse_cli.ler_artefatos(tmp_path)
    assert not execucao.validar_pacote(execucao.montar_pacote(artefatos))
    assert artefatos["devtoolslog"] is None


def test_http_sem_consulta_tls(preparacao, monkeypatch):
    item = replace(preparacao[0], url="http://ijui.rs.gov.br/")
    def consulta_indevida(*args):
        pytest.fail("HTTP não deve consultar TLS")
    monkeypatch.setattr(execucao, "checar_tls", consulta_indevida)
    linha = execucao.executar_item(item, *preparacao[1:5])
    assert linha["tls_status"] == "nao_https"


@pytest.mark.parametrize("codigo", ["INTERROMPIDA", "CORROMPIDA"])
def test_nao_conta_tentativa(preparacao, codigo):
    avaliacao = execucao.Avaliacao("falha", "", codigo, "", "", False)
    linha = execucao.linha_manifesto(preparacao[0], avaliacao, None, {}, {}, {}, preparacao[1])
    assert linha["conta_tentativa"] == 0
