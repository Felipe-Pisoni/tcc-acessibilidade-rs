import json
from pathlib import Path
import sys

import pandas as pd
import pytest

from tcc_a11y import extracao
from tcc_a11y.__main__ import main
from tcc_a11y.coleta import manifesto
from tcc_a11y.util import ler_csv


@pytest.fixture
def lhr():
    caminho = Path(__file__).parent / "fixtures/lhr/extracao_basica.json"
    return json.loads(caminho.read_text(encoding="utf-8"))


def auditoria(lhr, nome):
    return next(linha for linha in extracao.linhas_auditorias(lhr, "piloto_4314902_r1_t1", "4314902", 1)
                if linha["auditoria"] == nome)


def test_fail_com_itens(lhr):
    linha = auditoria(lhr, "image-alt")
    assert linha == {
        "id_execucao": "piloto_4314902_r1_t1", "codigo_ibge": "4314902", "rodada": 1,
        "auditoria": "image-alt", "tipo": "axe", "resultado": "fail",
        "n_elementos": 3, "impacto": "critical", "peso_score": 99,
        "grupo_lhr": "names-labels", "mensagem_erro": "",
    }


def test_pass_zero(lhr):
    linha = auditoria(lhr, "document-title")
    assert (linha["resultado"], linha["n_elementos"], linha["impacto"], linha["grupo_lhr"]) == ("pass", 0, "", "")


def test_na_vazio(lhr):
    linha = auditoria(lhr, "video-caption")
    assert (linha["resultado"], linha["n_elementos"], linha["impacto"]) == ("not_applicable", "", "")


def test_manual(lhr):
    linha = auditoria(lhr, "logical-tab-order")
    assert (linha["tipo"], linha["resultado"], linha["n_elementos"]) == ("manual", "manual", "")


def test_error_mensagem(lhr):
    linha = auditoria(lhr, "color-contrast")
    assert (linha["resultado"], linha["mensagem_erro"], linha["n_elementos"]) == ("error", "Não foi possível avaliar", "")


@pytest.mark.parametrize("score", [None, 0.5, 2])
def test_binary_score_nulo_vira_error(lhr, score):
    lhr["audits"]["image-alt"]["score"] = score
    linha = auditoria(lhr, "image-alt")
    assert (linha["resultado"], linha["n_elementos"], linha["impacto"]) == ("error", "", "")
    assert linha["mensagem_erro"] == f"binary com score {score}"
    assert (linha["peso_score"], linha["grupo_lhr"]) == (99, "names-labels")


def test_modo_desconhecido_vira_error(lhr):
    lhr["audits"]["image-alt"]["scoreDisplayMode"] = "numeric"
    linha = auditoria(lhr, "image-alt")
    assert (linha["resultado"], linha["n_elementos"], linha["impacto"]) == ("error", "", "")
    assert linha["mensagem_erro"] == "scoreDisplayMode desconhecido: numeric"
    assert (linha["peso_score"], linha["grupo_lhr"]) == (99, "names-labels")


def test_auditref_sem_auditoria_vira_error(lhr):
    del lhr["audits"]["image-alt"]
    linha = auditoria(lhr, "image-alt")
    assert (linha["resultado"], linha["n_elementos"], linha["impacto"]) == ("error", "", "")
    assert linha["mensagem_erro"] == "auditoria ausente no LHR"
    assert (linha["peso_score"], linha["grupo_lhr"]) == (99, "names-labels")


@pytest.mark.parametrize("arquivo_json", ["", "extracao_inexistente.json"])
def test_sucesso_sem_lhr_erro_explicito(cfg, monkeypatch, arquivo_json):
    raiz = Path(__file__).parent / "fixtures/lhr"
    linha = dict.fromkeys(manifesto.COLUNAS_MANIFESTO, "")
    linha.update(id_execucao="piloto_4314902_r1_t1", fase="piloto", status="sucesso",
                 codigo_ibge="4314902", rodada="1", arquivo_json=arquivo_json)
    monkeypatch.setattr(manifesto, "ler", lambda caminho: [linha])
    with pytest.raises(ValueError) as erro:
        extracao.extrair("piloto", cfg, raiz)
    assert "piloto_4314902_r1_t1" in str(erro.value)
    assert str(raiz / arquivo_json) in str(erro.value)


def test_extracao_sha_divergente(cfg, monkeypatch):
    raiz = Path(__file__).parent / "fixtures/lhr"
    linha = dict.fromkeys(manifesto.COLUNAS_MANIFESTO, "")
    linha.update(id_execucao="piloto_4314902_r1_t1", fase="piloto", status="sucesso",
                 codigo_ibge="4314902", rodada="1", arquivo_json="extracao_basica.json", sha256_json="incorreto")
    monkeypatch.setattr(manifesto, "ler", lambda caminho: [linha])
    with pytest.raises(ValueError, match="piloto_4314902_r1_t1"):
        extracao.extrair("piloto", cfg, raiz)


def test_informative(lhr):
    linha = auditoria(lhr, "informacao")
    assert (linha["tipo"], linha["resultado"], linha["n_elementos"]) == ("axe", "informative", "")


def test_sem_auditoria_tcc(lhr):
    nomes = [linha["auditoria"] for linha in extracao.linhas_auditorias(lhr, "execucao", "4314902", 1)]
    assert nomes == ["image-alt", "document-title", "video-caption", "logical-tab-order", "color-contrast", "informacao"]


def test_peso_do_json(lhr):
    assert auditoria(lhr, "image-alt")["peso_score"] == 99


@pytest.mark.parametrize("antes,depois,variacao,instavel", [(100, 105, 0.05, False), (10000, 10501, 0.0501, True)])
def test_dom_variacao_limite(lhr, cfg, antes, depois, variacao, instavel):
    detalhes = lhr["audits"]["tcc-contagem-dom"]["details"]
    detalhes["antes"]["body"], detalhes["depois"]["body"] = antes, depois
    linha = extracao.linha_execucao({}, lhr, cfg)
    assert linha["dom_variacao"] == variacao
    assert linha["dom_instavel"] == instavel


@pytest.mark.parametrize("area,dominante", [(0.5, True), (0.4999, False)])
def test_iframe_dominante_limite(lhr, cfg, area, dominante):
    lhr["audits"]["tcc-contagem-dom"]["details"]["antes"]["area_iframes_viewport"] = area
    assert extracao.linha_execucao({}, lhr, cfg)["iframe_dominante"] == dominante


def test_execucao_medidas_e_manifesto(lhr, cfg):
    original = {"tls_status": "invalido", "cobertura_ok": "0", "codigo_ibge": "4314902"}
    linha = extracao.linha_execucao(original, lhr, cfg)
    assert original == {"tls_status": "invalido", "cobertura_ok": "0", "codigo_ibge": "4314902"}
    assert linha.items() >= original.items()
    assert [linha[chave] for chave in ("score_a11y", "dom_body_antes", "dom_body_depois", "dom_documento_antes", "dom_documento_depois", "n_iframes", "area_iframes_documento")] == [0.75, 100, 105, 110, 120, 2, 0.2]
    assert linha["hosts_iframe"] == ["video.exemplo.org", "mapa.exemplo.org"]


@pytest.mark.parametrize("antes", [None, 0])
def test_dom_sem_base(lhr, cfg, antes):
    lhr["audits"]["tcc-contagem-dom"]["details"]["antes"]["body"] = antes
    linha = extracao.linha_execucao({}, lhr, cfg)
    assert linha["dom_variacao"] == linha["dom_instavel"] == ""


@pytest.mark.parametrize("lhr_falho", [None, {}, {"audits": {"tcc-contagem-dom": {}}}])
def test_sem_medidas_na_falha(cfg, lhr_falho):
    linha = extracao.linha_execucao({"status": "falha"}, lhr_falho, cfg)
    assert linha["status"] == "falha"
    assert all(valor == "" for chave, valor in linha.items() if chave != "status")


def preparar(raiz, lhr):
    caminho = raiz / "raw/piloto/lhr.json"
    caminho.parent.mkdir(parents=True)
    caminho.write_text(json.dumps(lhr, ensure_ascii=False), encoding="utf-8")
    for numero, (fase, status, arquivo) in enumerate([
        ("piloto", "sucesso", "raw/piloto/lhr.json"),
        ("piloto", "falha", ""),
        ("piloto", "divergente", "raw/piloto/lhr.json"),
        ("censo", "sucesso", "arquivo_nao_lido.json"),
    ], 1):
        linha = dict.fromkeys(manifesto.COLUNAS_MANIFESTO, "")
        linha.update(id_execucao=f"execucao_{numero}", codigo_ibge="4314902", rodada="1",
                     fase=fase, status=status, arquivo_json=arquivo, tls_status="valido", cobertura_ok="1",
                     sha256_json=extracao.util.sha256_arquivo(caminho) if arquivo == "raw/piloto/lhr.json" else "")
        manifesto.acrescentar(raiz / "manifest.csv", linha)


def test_falha_fora_de_auditorias(tmp_path, lhr, cfg):
    preparar(tmp_path, lhr)
    extracao.extrair("piloto", cfg, tmp_path)
    pasta = tmp_path / "processed/piloto"
    assert [linha["status"] for linha in ler_csv(pasta / "execucoes.csv")] == ["sucesso", "falha", "divergente"]
    linhas = ler_csv(pasta / "auditorias.csv")
    assert len(linhas) == 6
    assert {linha["id_execucao"] for linha in linhas} == {"execucao_1"}
    assert linhas[0]["peso_score"] == "99"


def test_parquet_igual_csv(tmp_path, lhr, cfg):
    preparar(tmp_path, lhr)
    extracao.extrair("piloto", cfg, tmp_path)
    pasta = tmp_path / "processed/piloto"
    for nome in ("execucoes", "auditorias"):
        csv = pd.read_csv(pasta / f"{nome}.csv", dtype=str, keep_default_na=False)
        parquet = pd.read_parquet(pasta / f"{nome}.parquet")
        pd.testing.assert_frame_equal(parquet, csv)
    linhas = ler_csv(pasta / "execucoes.csv")
    assert linhas[0]["hosts_iframe"] == "video.exemplo.org|mapa.exemplo.org"
    assert linhas[0]["dom_instavel"] == "0"
    assert linhas[0]["iframe_dominante"] == "1"
    assert linhas[1]["iframe_dominante"] == ""


def test_fase_vazia(tmp_path, lhr, cfg):
    preparar(tmp_path, lhr)
    manifesto_vazio = tmp_path / "manifest.csv"
    manifesto_vazio.write_text(",".join(manifesto.COLUNAS_MANIFESTO) + "\n", encoding="utf-8")
    extracao.extrair("censo", cfg, tmp_path)
    for nome in ("execucoes", "auditorias"):
        caminho = tmp_path / "processed/censo" / nome
        csv = pd.read_csv(caminho.with_suffix(".csv"), dtype=str, keep_default_na=False)
        parquet = pd.read_parquet(caminho.with_suffix(".parquet"))
        assert len(csv.columns) > 0
        assert list(csv.columns) == list(parquet.columns)
        assert csv.empty and parquet.empty


def test_cli_extrair(tmp_path, monkeypatch, capsys, lhr, cfg):
    raiz = tmp_path / "data"
    preparar(raiz, lhr)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("tcc_a11y.__main__.carregar_config", lambda: cfg)
    monkeypatch.setattr(sys, "argv", ["tcc_a11y", "extrair", "--fase", "piloto"])
    main()
    assert len(ler_csv(raiz / "processed/piloto/execucoes.csv")) == 3
    assert "3" in capsys.readouterr().out
