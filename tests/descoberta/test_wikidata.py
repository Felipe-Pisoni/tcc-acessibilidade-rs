from datetime import datetime, timezone

import pytest
import requests

from tcc_a11y.config import ConfigInvalida
from tcc_a11y.descoberta import wikidata


def test_retrato_reutilizado(tmp_path, cfg, monkeypatch):
    antigo = tmp_path / "wikidata_p856_2026-10-20.csv"
    antigo.write_text(
        'ibge,site\n4300034,https://zeta.rs.gov.br/\n'
        '4300034,https://alfa.rs.gov.br/\n4300059,\n',
        encoding="utf-8", newline="",
    )
    (tmp_path / "wikidata_p856_2026-10-28.csv").write_text(
        "ibge,site\n4300034,https://novo.rs.gov.br/\n", encoding="utf-8", newline="",
    )

    def falhar(*args, **kwargs):
        pytest.fail("Retrato existente não deve consultar a rede")

    monkeypatch.setattr(wikidata.requests, "get", falhar)
    caminho, mapa = wikidata.retrato_wikidata(cfg, tmp_path)
    assert caminho == antigo
    assert mapa == {"4300034": ["https://alfa.rs.gov.br/", "https://zeta.rs.gov.br/"],
                    "4300059": []}


def test_retrato_novo(tmp_path, cfg, monkeypatch):
    csv = 'ibge,site\r\n4300034,https://acegua.rs.gov.br/início\r\n'

    def obter(url, **opcoes):
        assert url == "https://query.wikidata.org/sparql"
        assert opcoes["params"] == {"query": (
            'SELECT ?ibge ?site WHERE { ?m wdt:P1585 ?ibge . '
            'FILTER(STRSTARTS(STR(?ibge), "43") && STRLEN(STR(?ibge)) = 7) '
            'OPTIONAL { ?m wdt:P856 ?site } }'
        )}
        assert opcoes["headers"] == {
            "Accept": "text/csv",
            "User-Agent": f"tcc-a11y-rs/0.1 ({cfg['contato_user_agent']})",
        }
        assert opcoes["timeout"] == (cfg["descoberta"]["timeout_conexao_s"],
                                     cfg["descoberta"]["timeout_leitura_s"])
        resposta = requests.Response()
        resposta.status_code = 200
        resposta._content = csv.encode("utf-8")
        return resposta

    monkeypatch.setattr(wikidata.requests, "get", obter)
    fontes = tmp_path / "fontes"
    antes = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    caminho, mapa = wikidata.retrato_wikidata(cfg, fontes)
    depois = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    assert caminho.parent == fontes
    assert caminho.name in {f"wikidata_p856_{antes}.csv", f"wikidata_p856_{depois}.csv"}
    assert caminho.read_bytes() == csv.encode("utf-8")
    assert mapa == {"4300034": ["https://acegua.rs.gov.br/início"]}


@pytest.mark.parametrize("contato", ["", "  ", None])
def test_contato_vazio(tmp_path, cfg, monkeypatch, contato):
    cfg["contato_user_agent"] = contato

    def falhar(*args, **kwargs):
        pytest.fail("Contato inválido não deve consultar a rede")

    monkeypatch.setattr(wikidata.requests, "get", falhar)
    with pytest.raises(ConfigInvalida, match="contato_user_agent"):
        wikidata.retrato_wikidata(cfg, tmp_path)
