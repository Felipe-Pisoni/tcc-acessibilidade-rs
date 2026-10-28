import gzip
import json
from pathlib import Path
import sys

from tcc_a11y.__main__ import main
from tcc_a11y.descoberta.classificacao import COLUNAS_PORTAIS, COLUNAS_SONDAGENS
from tcc_a11y.indicios import extrair_indicios_html, gerar_indicios
from tcc_a11y.util import escrever_csv, ler_csv


HTML = Path(__file__).parent / "fixtures" / "html"


def test_indicios_generator_e_credito_no_rodape(cfg):
    html = (HTML / "indicios_rodape.html").read_text(encoding="utf-8")
    html = html.replace("CONTEUDO_LONGO", "Texto municipal. " * 220)
    resultado = extrair_indicios_html(html, cfg)
    assert resultado["meta_generator"] == "CMS Municipal 2"
    assert resultado["credito_rodape"] == "empresa acao"


def test_vlibras_por_script(cfg):
    resultado = extrair_indicios_html((HTML / "indicios_widgets.html").read_text(encoding="utf-8"), cfg)
    assert resultado["tradutores_libras"] == ["handtalk", "vlibras"]
    assert resultado["hosts_script"] == ["cdn.handtalk.me", "vlibras.gov.br"]
    assert resultado["hosts_iframe"] == ["video.exemplo.org"]


def test_vlibras_por_atributo(cfg):
    assert extrair_indicios_html('<div vw></div>', cfg)["tradutores_libras"] == ["vlibras"]
    assert extrair_indicios_html('<script src="/vlibras.js"></script>', cfg)["tradutores_libras"] == []


def test_handtalk_e_tradutor_nao_overlay(cfg):
    resultado = extrair_indicios_html('<script src="//cdn.handtalk.me/plugin.js"></script>', cfg)
    assert resultado["tradutores_libras"] == ["handtalk"]
    assert resultado["overlays"] == []


def test_overlay_userway(cfg):
    html = '<script src="https://cdn.userway.org/widget.js"></script>' * 2
    resultado = extrair_indicios_html(html, cfg)
    assert resultado["overlays"] == ["userway"]
    assert resultado["hosts_script"] == ["cdn.userway.org"]
    cfg["overlays"] = ["widget.js"]
    assert extrair_indicios_html(html, cfg)["overlays"] == ["widget.js"]


def test_credito_primeira_ocorrencia_e_limite(cfg):
    html = '<style>criado por errado</style><script>powered by errado</script>'
    html += '<p>Produzido por ' + 'a' * 150 + '</p><footer>Desenvolvido por outro</footer>'
    assert extrair_indicios_html(html, cfg)["credito_rodape"] == 'a' * 120


def preparar(raiz):
    portal = dict.fromkeys(COLUNAS_PORTAIS, "")
    portal.update(codigo_ibge="4314902", nome="Porto Alegre", status_validacao="auto",
                  url_coleta="https://prefeitura.poa.br/", n_sondagens="1")
    escrever_csv(raiz / "portais.csv", [portal], COLUNAS_PORTAIS)
    escrever_csv(raiz / "sondagens.csv", [], COLUNAS_SONDAGENS)
    return portal


def test_fonte_html_ausente_listada(cfg, tmp_path, monkeypatch, capsys):
    preparar(tmp_path)
    assert gerar_indicios(cfg, tmp_path)[0]["fonte_html"] == "ausente"
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").mkdir()
    for nome in ("portais.csv", "sondagens.csv"):
        (tmp_path / "data" / nome).write_bytes((tmp_path / nome).read_bytes())
    monkeypatch.setattr("tcc_a11y.__main__.carregar_config", lambda: cfg)
    monkeypatch.setattr(sys, "argv", ["tcc_a11y", "indicios"])
    main()
    saida = capsys.readouterr().out
    assert "4314902" in saida and "Porto Alegre" in saida
    assert ler_csv(tmp_path / "data/processed/indicios.csv")[0]["hosts_script"] == ""


def test_fonte_html_revisao(cfg, tmp_path):
    preparar(tmp_path)
    linhas = []
    for numero, origem, url, credito in [
        (1, "padrao", "https://prefeitura.poa.br/", "antigo"),
        (2, "padrao+revisao", "https://prefeitura.poa.br/", "Ação"),
        (3, "padrao", "https://outro.gov.br/", "errado"),
    ]:
        caminho = f"raw/{numero}.html.gz"
        (tmp_path / "raw").mkdir(exist_ok=True)
        (tmp_path / caminho).write_bytes(gzip.compress(f'<p>Criado por {credito}</p>'.encode("cp1252")))
        linha = dict.fromkeys(COLUNAS_SONDAGENS, "")
        linha.update(codigo_ibge="4314902", data_utc=f"2026-10-28T00:00:0{numero}Z",
                     sondagem_n=str(numero), ordem="1", origem=origem, url_final=url,
                     arquivo_html=caminho, content_type="text/html; charset=windows-1252")
        linhas.append(linha)
    escrever_csv(tmp_path / "sondagens.csv", linhas, COLUNAS_SONDAGENS)
    resultado = gerar_indicios(cfg, tmp_path)[0]
    assert resultado["fonte_html"] == "revisao"
    assert resultado["credito_rodape"] == "acao"


def test_hosts_so_de_sucesso(cfg, tmp_path):
    preparar(tmp_path)
    linhas = []
    for i, status in enumerate(["sucesso", "sucesso", "divergente", "falha"]):
        caminho = f"{i}_axe.json.gz"
        hosts = ["z.exemplo.org", "a.exemplo.org", "z.exemplo.org"] if i == 1 else [f"{i}.errado.org"]
        (tmp_path / caminho).write_bytes(gzip.compress(json.dumps({
            "hosts_requisitados": [{"host": h, "tipos": ["script"]} for h in hosts],
        }).encode("utf-8")))
        linhas.append(dict(codigo_ibge="4314902", status=status,
                           inicio_utc=f"2026-10-28T00:00:0{i}Z", arquivo_axe=caminho))
    escrever_csv(tmp_path / "manifest.csv", linhas, list(linhas[0]))
    assert gerar_indicios(cfg, tmp_path)[0]["hosts_requisitados"] == "a.exemplo.org|z.exemplo.org"
