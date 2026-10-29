from datetime import datetime, timedelta, timezone
import gzip
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from tcc_a11y.descoberta import executar
from tcc_a11y.descoberta.classificacao import COLUNAS_PORTAIS, COLUNAS_SONDAGENS
from tcc_a11y.descoberta.sonda import ResultadoSonda
from tcc_a11y.util import escrever_csv, ler_csv, sha256_arquivo, sha256_bytes


AGORA = datetime(2026, 10, 28, 12, tzinfo=timezone.utc)
MUNICIPIOS = [
    {"codigo_ibge": "4310207", "nome": "Ijuí", "nome_normalizado": "ijui"},
    {"codigo_ibge": "4314902", "nome": "Porto Alegre", "nome_normalizado": "porto alegre"},
    {"codigo_ibge": "4305108", "nome": "Caxias do Sul", "nome_normalizado": "caxias do sul"},
    {"codigo_ibge": "4316907", "nome": "Santa Maria", "nome_normalizado": "santa maria"},
]
COLUNAS_REVISAO = ["codigo_ibge", "decisao", "url", "observacao", "revisado_em"]


def resposta(url, cfg, corpo=None, status=503):
    return [ResultadoSonda(url, status, url, urlsplit(url).netloc.lower(),
                           "valido", None, corpo, "text/html; charset=utf-8")]


@pytest.fixture
def ambiente(tmp_path, cfg):
    escrever_csv(tmp_path / "municipios.csv", MUNICIPIOS, list(MUNICIPIOS[0]))
    fontes = tmp_path / "fontes"
    fontes.mkdir()
    escrever_csv(fontes / "wikidata_p856_2026-10-28.csv", [], ["ibge", "site"])
    return tmp_path


def rodar(cfg, raiz, **opcoes):
    argumentos = dict(agora=AGORA, sondar_fn=resposta, dns_fn=lambda host: True,
                      dormir=lambda segundos: None, raiz=raiz)
    argumentos.update(opcoes)
    return executar.descobrir(cfg, **argumentos)


def arquivo(raiz, codigo, n=1):
    return raiz / "raw" / "descoberta" / codigo / f"sondagem_{n}.csv"


def revisar(raiz, decisao="url", url="HTTPS://IJUI.RS.GOV.BR:443"):
    escrever_csv(raiz / "revisao_manual.csv", [{
        "codigo_ibge": "4310207", "decisao": decisao, "url": url,
        "observacao": "Decisão conferida", "revisado_em": "2026-10-28T12:00:00Z",
    }], COLUNAS_REVISAO)


def test_reavaliar_corrige_titulo(cfg, ambiente, capsys, monkeypatch):
    def sonda(url, cfg):
        return resposta(url, cfg, corpo=b"<title>Prefeitura de Ijui</title><body>Prefeitura</body>", status=200)
    rodar(cfg, ambiente, sondar_fn=sonda)
    executar.atualizar_portais(cfg, ambiente)
    portais = ler_csv(ambiente / "portais.csv")
    next(p for p in portais if p["codigo_ibge"] == "4310207")["titulo_descoberta"] = "título corrompido"
    escrever_csv(ambiente / "portais.csv", portais, COLUNAS_PORTAIS)
    caminho = arquivo(ambiente, "4310207")
    linhas = ler_csv(caminho)
    linhas[0]["titulo"] = "título corrompido"
    antes = linhas[0].copy()
    escrever_csv(caminho, linhas, COLUNAS_SONDAGENS)
    def proibido(*args):
        pytest.fail("Reavaliação tentou acessar a rede")
    totais = rodar(cfg, ambiente, modo="reavaliar", sondar_fn=proibido, dns_fn=proibido)
    depois = ler_csv(caminho)[0]
    assert totais["linhas"] == 1
    assert depois["titulo"] == "Prefeitura de Ijui"
    for chave in ("status_http", "url_final", "tls_status"):
        assert depois[chave] == antes[chave]
    mensagem = capsys.readouterr().out
    assert "Linhas alteradas: 1" in mensagem
    assert "4310207" in mensagem and "título corrompido" in mensagem and "Prefeitura de Ijui" in mensagem
    conteudo = caminho.read_bytes()
    def gravar_se_mudou(destino, linhas, colunas):
        assert destino != caminho, "Sondagem sem alteração foi regravada"
        escrever_csv(destino, linhas, colunas)
    monkeypatch.setattr(executar, "escrever_csv", gravar_se_mudou)
    rodar(cfg, ambiente, modo="reavaliar", sondar_fn=proibido, dns_fn=proibido)
    assert caminho.read_bytes() == conteudo


def _conferir_revisao(ambiente, codificacao, separador):
    texto = "\n  \n" + separador.join(COLUNAS_REVISAO) + "\n" + separador.join([
        " 4310207 ", " aceitar ", "", " Decisão conferida ", "2026-10-28T12:00:00Z"]) + "\n\n"
    (ambiente / "revisao_manual.csv").write_bytes(texto.encode(codificacao))
    linha, = executar._revisoes(ambiente)
    assert linha["codigo_ibge"] == "4310207" and linha["decisao"] == "aceitar"
    assert linha["observacao"] == "Decisão conferida"


def test_revisao_com_bom(ambiente):
    _conferir_revisao(ambiente, "utf-8-sig", ",")


def test_revisao_ponto_e_virgula(ambiente):
    _conferir_revisao(ambiente, "utf-8", ";")


def test_revisao_cp1252(ambiente):
    _conferir_revisao(ambiente, "cp1252", ",")


def test_revisao_invalida_lista_problemas(ambiente):
    linhas = [dict.fromkeys(COLUNAS_REVISAO, "") for _ in range(3)]
    linhas[0].update(codigo_ibge="4310207", decisao="desconhecida")
    linhas[1].update(codigo_ibge="4310207", decisao="url", url="exemplo.com")
    linhas[2].update(codigo_ibge="9999999", decisao="sem_site")
    escrever_csv(ambiente / "revisao_manual.csv", linhas, COLUNAS_REVISAO)
    with pytest.raises(ValueError) as erro:
        executar._revisoes(ambiente)
    mensagem = str(erro.value)
    assert all(trecho in mensagem for trecho in ("decisão", "URL", "inexistente", "repetido"))


def test_revisao_confirmado_valida_url(ambiente):
    revisar(ambiente, decisao="confirmado", url="exemplo.com")
    with pytest.raises(ValueError, match="URL inválida"):
        executar._revisoes(ambiente)
    revisar(ambiente, decisao="confirmado", url="https://ijui.rs.gov.br/")
    assert len(executar._revisoes(ambiente)) == 1


def test_descobrir_grava_por_municipio_e_consolida(cfg, ambiente):
    resultado = rodar(cfg, ambiente)
    linhas = ler_csv(ambiente / "sondagens.csv")
    assert resultado == {"municipios": 4, "linhas": len(linhas)}
    assert list(linhas[0]) == COLUNAS_SONDAGENS
    assert linhas == sorted(linhas, key=lambda l: (l["codigo_ibge"], int(l["sondagem_n"]), int(l["ordem"])))
    for municipio in MUNICIPIOS:
        locais = ler_csv(arquivo(ambiente, municipio["codigo_ibge"]))
        assert [l["ordem"] for l in locais] == [str(n) for n in range(1, len(locais) + 1)]
        assert all(l["data_utc"] == "2026-10-28T12:00:00Z" for l in locais)
    assert executar.consolidar_sondagens(ambiente) == linhas


def test_intervalo_entre_http(cfg, ambiente):
    eventos = []

    def dns(host):
        eventos.append(("dns", host))
        return not host.startswith("www.")

    def sonda(url, cfg):
        eventos.append(("http", url))
        return resposta(url, cfg) + [ResultadoSonda(
            url.replace("https:", "http:"), None, None, None, "nao_https", "conexao", None, None)]

    rodar(cfg, ambiente, dns_fn=dns, sondar_fn=sonda,
          dormir=lambda segundos: eventos.append(("espera", segundos)))
    http = [e for e in eventos if e[0] != "dns"]
    assert http[0][0] == "http" and http[-1][0] == "http"
    assert [e[0] for e in http] == ["http", "espera"] * (len(http) // 2) + ["http"]
    assert all(e[1] == cfg["descoberta"]["intervalo_s"] for e in http if e[0] == "espera")
    for municipio in MUNICIPIOS:
        linhas = ler_csv(arquivo(ambiente, municipio["codigo_ibge"]))
        assert [l["ordem"] for l in linhas] == [str(n) for n in range(1, len(linhas) + 1)]


def test_queda_durante_gravacao(cfg, ambiente, monkeypatch):
    substituir = os.replace
    alvo = arquivo(ambiente, MUNICIPIOS[2]["codigo_ibge"])

    def falhar(origem, destino):
        if Path(destino) == alvo:
            raise OSError("Gravação interrompida")
        substituir(origem, destino)

    with monkeypatch.context() as contexto:
        contexto.setattr(os, "replace", falhar)
        with pytest.raises(OSError, match="interrompida"):
            rodar(cfg, ambiente)
    assert not alvo.exists()
    assert not alvo.with_name(alvo.name + ".tmp").exists()
    anteriores = [sha256_arquivo(arquivo(ambiente, m["codigo_ibge"])) for m in MUNICIPIOS[:2]]
    assert rodar(cfg, ambiente)["municipios"] == 2
    assert anteriores == [sha256_arquivo(arquivo(ambiente, m["codigo_ibge"])) for m in MUNICIPIOS[:2]]
    linhas = ler_csv(ambiente / "sondagens.csv")
    chaves = [(l["codigo_ibge"], l["sondagem_n"], l["ordem"]) for l in linhas]
    assert len(chaves) == len(set(chaves))


def test_queda_no_meio_do_municipio(cfg, ambiente):
    chamadas = 0

    def falhar(url, cfg):
        nonlocal chamadas
        if "caxias" in url:
            chamadas += 1
            if chamadas == 2:
                raise RuntimeError("Sondagem interrompida")
        return resposta(url, cfg)

    with pytest.raises(RuntimeError, match="interrompida"):
        rodar(cfg, ambiente, sondar_fn=falhar)
    assert not arquivo(ambiente, MUNICIPIOS[2]["codigo_ibge"]).exists()
    assert rodar(cfg, ambiente)["municipios"] == 2


def test_html_enderecado_por_conteudo(cfg, ambiente, monkeypatch):
    from tcc_a11y.descoberta.candidatos import Candidato

    escrever_csv(ambiente / "municipios.csv", MUNICIPIOS[:1], list(MUNICIPIOS[0]))
    candidatos = [Candidato(f"https://ijui.rs.gov.br/{n}", "ijui.rs.gov.br", "wikidata") for n in range(3)]
    monkeypatch.setattr(executar, "gerar_candidatos", lambda nome, urls: candidatos)
    corpos = [b"<title>Prefeitura de Iju\xc3\xad</title><body>Munic\xc3\xadpio</body>", b"<body>Outro corpo</body>"]
    gravar = executar.gravar_atomico
    gravados = []

    def registrar(caminho, dados):
        gravados.append(caminho)
        gravar(caminho, dados)

    monkeypatch.setattr(executar, "gravar_atomico", registrar)
    rodar(cfg, ambiente, sondar_fn=lambda url, cfg: resposta(url, cfg, corpos[int(url[-1]) % 2], 200))
    linhas = ler_csv(ambiente / "sondagens.csv")
    assert len(gravados) == 2
    assert len(list((ambiente / "raw").rglob("*.html.gz"))) == 2
    for n, linha in enumerate(linhas):
        corpo = corpos[n % 2]
        assert linha["arquivo_html"] == f"raw/descoberta/4310207/{sha256_bytes(corpo)[:16]}.html.gz"
        assert gzip.decompress((ambiente / linha["arquivo_html"]).read_bytes()) == corpo
        assert linha["tamanho_bytes"] == str(len(corpo))
    assert linhas[0]["titulo"] == "Prefeitura de Ijuí"
    assert linhas[0]["identidade_ok"] == "1"
    assert linhas[1]["identidade_ok"] == "0"


def test_ressondar_respeita_12h(cfg, ambiente):
    rodar(cfg, ambiente)
    assert rodar(cfg, ambiente, modo="ressondar", agora=AGORA + timedelta(hours=11))["municipios"] == 0
    assert rodar(cfg, ambiente, modo="ressondar", agora=AGORA + timedelta(hours=13))["municipios"] == 4
    assert arquivo(ambiente, "4310207", 2).exists()


def test_ressondar_para_em_3(cfg, ambiente):
    rodar(cfg, ambiente)
    for n in range(1, 4):
        resultado = rodar(cfg, ambiente, modo="ressondar", agora=AGORA + timedelta(hours=25 * n))
        assert resultado["municipios"] == (4 if n < 3 else 0)
    assert not arquivo(ambiente, "4310207", 4).exists()


def test_ressondar_duas_vezes_sem_portais(cfg, ambiente):
    rodar(cfg, ambiente)
    for n in (2, 3):
        anteriores = {p: sha256_arquivo(p) for p in ambiente.glob("raw/descoberta/*/sondagem_*.csv")}
        rodar(cfg, ambiente, modo="ressondar", agora=AGORA + timedelta(hours=25 * (n - 1)))
        assert arquivo(ambiente, "4310207", n).exists()
        assert all(sha256_arquivo(p) == resumo for p, resumo in anteriores.items())
    assert not (ambiente / "portais.csv").exists()


def test_nunca_sobrescreve(cfg, ambiente):
    rodar(cfg, ambiente)
    anteriores = {p: p.read_bytes() for p in ambiente.glob("raw/descoberta/*/sondagem_*.csv")}
    assert rodar(cfg, ambiente) == {"municipios": 0, "linhas": 0}
    assert all(p.read_bytes() == dados for p, dados in anteriores.items())

    def criar_no_meio(url, cfg):
        arquivo(ambiente, "4310207", 2).write_text("Preservar", encoding="utf-8")
        return resposta(url, cfg)

    with pytest.raises(FileExistsError):
        rodar(cfg, ambiente, modo="ressondar", agora=AGORA + timedelta(hours=25), sondar_fn=criar_no_meio)
    assert arquivo(ambiente, "4310207", 2).read_text(encoding="utf-8") == "Preservar"


def test_candidato_sem_dns_tem_linha(cfg, ambiente):
    def proibida(url, cfg):
        pytest.fail("DNS negativo não deve gerar requisição")

    rodar(cfg, ambiente, dns_fn=lambda host: False, sondar_fn=proibida,
          dormir=lambda segundos: pytest.fail("DNS não deve ter intervalo"))
    for linha in ler_csv(ambiente / "sondagens.csv"):
        assert linha["dns_ok"] == "0" and linha["erro"] == "dns"
        assert linha["url_tentada"] == linha["candidato_url"]
        assert linha["identidade_ok"] == "0"
        assert all(linha[c] == "" for c in ("status_http", "url_final", "host_final", "tls_status", "content_type", "titulo", "tamanho_bytes", "arquivo_html", "motivo"))


def test_inconclusivo_sem_dns_classificado(cfg, ambiente):
    rodar(cfg, ambiente, dns_fn=lambda host: False)
    portais = executar.atualizar_portais(cfg, ambiente)
    assert all(p["status_validacao"] == "inconclusivo" and p["motivo"] == "sem_dns" for p in portais)


def test_revisadas_sonda_url_da_revisao(cfg, ambiente):
    rodar(cfg, ambiente)
    for n in (1, 2):
        rodar(cfg, ambiente, modo="ressondar", agora=AGORA + timedelta(hours=25 * n))
    revisar(ambiente)
    assert rodar(cfg, ambiente, modo="revisadas") == {"municipios": 1, "linhas": 1}
    linhas = ler_csv(arquivo(ambiente, "4310207", 4))
    assert linhas[0]["candidato_url"] == "HTTPS://IJUI.RS.GOV.BR:443"
    assert linhas[0]["origem"] == "revisao"


def test_revisadas_nao_repete(cfg, ambiente):
    revisar(ambiente, url="https://ijui.rs.gov.br/")
    rodar(cfg, ambiente, modo="revisadas")
    revisar(ambiente)
    assert rodar(cfg, ambiente, modo="revisadas", sondar_fn=lambda *args: pytest.fail("Revisão já sondada")) == {"municipios": 0, "linhas": 0}


def test_revisadas_ignora_confirmado(cfg, ambiente):
    revisar(ambiente, decisao="confirmado", url="https://ijui.rs.gov.br/")
    assert rodar(cfg, ambiente, modo="revisadas",
                 sondar_fn=lambda *args: pytest.fail("confirmado não é sondado")) == {"municipios": 0, "linhas": 0}


@pytest.mark.parametrize("decisao", ["sem_site", "url", "confirmado"])
def test_ressondar_respeita_revisao(cfg, ambiente, decisao):
    rodar(cfg, ambiente)
    revisar(ambiente, decisao=decisao)
    assert rodar(cfg, ambiente, modo="ressondar", agora=AGORA + timedelta(hours=25))["municipios"] == 3
    assert not arquivo(ambiente, "4310207", 2).exists()


def test_retrato_unico_entre_dias(cfg, ambiente, monkeypatch):
    import requests

    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: pytest.fail("Retrato já disponível"))
    rodar(cfg, ambiente)
    rodar(cfg, ambiente, modo="ressondar", agora=AGORA + timedelta(days=2))
    assert len(list((ambiente / "fontes").glob("wikidata_p856_*.csv"))) == 1


def test_portais_aplica_revisao_e_fila(cfg, ambiente):
    rodar(cfg, ambiente)
    for n in (1, 2):
        rodar(cfg, ambiente, modo="ressondar", agora=AGORA + timedelta(hours=25 * n))
    revisar(ambiente, decisao="sem_site")
    (ambiente / "sondagens.csv").write_text("Consolidação desatualizada", encoding="utf-8")
    portais = executar.atualizar_portais(cfg, ambiente)
    assert portais == ler_csv(ambiente / "portais.csv")
    assert list(portais[0]) == COLUNAS_PORTAIS
    assert portais[0]["status_validacao"] == "sem_site"
    fila = ler_csv(ambiente / "processed/revisao_pendente.csv")
    assert fila == portais[1:]
    assert list(fila[0]) == COLUNAS_PORTAIS


def test_revisao_manual_intocada(cfg, ambiente):
    revisar(ambiente)
    resumo = sha256_arquivo(ambiente / "revisao_manual.csv")
    rodar(cfg, ambiente, modo="revisadas")
    executar.atualizar_portais(cfg, ambiente)
    assert sha256_arquivo(ambiente / "revisao_manual.csv") == resumo


@pytest.mark.parametrize("opcao, modo", [(None, "inicial"), ("--ressondar", "ressondar"), ("--revisadas", "revisadas")])
def test_cli_descobrir(cfg, monkeypatch, capsys, opcao, modo):
    from tcc_a11y import __main__ as cli
    import sys

    chamadas = []
    monkeypatch.setattr(cli, "carregar_config", lambda: cfg)
    monkeypatch.setattr(executar, "descobrir", lambda configuracao, modo="inicial": chamadas.append((configuracao, modo)) or {"municipios": 2, "linhas": 4})
    monkeypatch.setattr(sys, "argv", ["tcc_a11y", "descobrir"] + ([opcao] if opcao else []))
    cli.main()
    assert chamadas == [(cfg, modo)]
    assert "2" in capsys.readouterr().out


def test_cli_portais(cfg, monkeypatch, capsys):
    from tcc_a11y import __main__ as cli
    import sys

    chamadas = []
    monkeypatch.setattr(cli, "carregar_config", lambda: cfg)
    monkeypatch.setattr(executar, "atualizar_portais", lambda configuracao: chamadas.append(configuracao) or [{}, {}])
    monkeypatch.setattr(sys, "argv", ["tcc_a11y", "portais"])
    cli.main()
    assert chamadas == [cfg]
    assert "2" in capsys.readouterr().out


def test_cli_modos_exclusivos(monkeypatch):
    from tcc_a11y import __main__ as cli
    import sys

    monkeypatch.setattr(sys, "argv", ["tcc_a11y", "descobrir", "--ressondar", "--revisadas"])
    with pytest.raises(SystemExit) as erro:
        cli.main()
    assert erro.value.code == 2
