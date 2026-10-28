"""Uma execução do Lighthouse, confirmada pelo acréscimo ao manifesto."""

from dataclasses import asdict, dataclass
from datetime import datetime
import gzip
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

from tcc_a11y import cobertura, util
from tcc_a11y.coleta import lighthouse_cli, manifesto, suspensao
from tcc_a11y.coleta.lighthouse_cli import ProcessoResultado
from tcc_a11y.descoberta.sonda import checar_tls
from tcc_a11y.identidade import verificar_identidade
from tcc_a11y.normalizacao import normalizar_texto


@dataclass(frozen=True)
class ItemColeta:
    fase: str
    codigo_ibge: str
    rodada: int
    tentativa: int
    url: str
    host_esperado: str
    titulo_descoberta: str
    nome_normalizado: str
    hosts_variantes: frozenset[str]
    nomes_forma: frozenset[str]

    @property
    def id_execucao(self) -> str:
        return f"{self.fase}_{self.codigo_ibge}_r{self.rodada}_t{self.tentativa}"


@dataclass
class Avaliacao:
    status: str
    motivo: str
    codigo_erro: str
    mensagem_erro: str
    titulo_capturado: str
    titulo_mudou: bool


def pasta_trabalho(raiz_raw: Path, item: ItemColeta) -> Path:
    return raiz_raw / item.fase / item.codigo_ibge / "_trabalho" / item.id_execucao


def nomes_finais(raiz_raw: Path, item: ItemColeta, ts: str) -> tuple[Path, Path]:
    pasta = raiz_raw / item.fase / item.codigo_ibge
    nome = f"{ts}_run{item.rodada}_t{item.tentativa}"
    return pasta / f"{nome}.json", pasta / f"{nome}_axe.json.gz"


def montar_pacote(artefatos: dict) -> dict:
    dados = artefatos.get("artifacts")
    dados = dados if isinstance(dados, dict) else {}
    pacote = {
        chave: dados[chave]
        for chave in ("Accessibility", "ContagemDomAntes", "ContagemDomDepois")
        if chave in dados
    }
    hosts = {}
    for entrada in artefatos.get("devtoolslog") or []:
        if not isinstance(entrada, dict) or entrada.get("method") != "Network.requestWillBeSent":
            continue
        parametros = entrada.get("params") or {}
        try:
            host = urlsplit(parametros["request"]["url"]).hostname
            tipo = parametros["type"]
        except (KeyError, TypeError, ValueError):
            continue
        if host and isinstance(tipo, str):
            hosts.setdefault(host.lower(), set()).add(tipo)
    pacote["hosts_requisitados"] = [
        {"host": host, "tipos": sorted(tipos)} for host, tipos in sorted(hosts.items())
    ]
    return pacote


def validar_pacote(pacote: dict) -> bool:
    for chave in ("Accessibility", "ContagemDomAntes", "ContagemDomDepois"):
        valor = pacote.get(chave)
        if not isinstance(valor, dict):
            return False
        if (
            valor.get("__ERROR__") or valor.get("error") or valor.get("type") == "error"
            or valor.get("sentinel") in {"__ErrorSentinel", "__LighthouseErrorSentinel"}
        ):
            return False
    return bool(pacote["Accessibility"].get("version"))


def serializar_pacote(pacote: dict) -> bytes:
    return gzip.compress(json.dumps(pacote, ensure_ascii=True).encode("utf-8"), mtime=0)


def avaliar(
    lhr: dict | None, proc: ProcessoResultado, item: ItemColeta, cfg: dict,
    pacote_ok: bool, suspensao_s: float,
) -> Avaliacao:
    dados = lhr or {}
    auditoria = dados.get("audits", {}).get("tcc-contagem-dom", {})
    antes = (auditoria.get("details") or {}).get("antes") or {}
    titulo = antes.get("titulo", "")
    mudou = bool(item.titulo_descoberta) and (
        normalizar_texto(item.titulo_descoberta) != normalizar_texto(titulo)
    )

    def falha(codigo: str, mensagem: str) -> Avaliacao:
        return Avaliacao("falha", "", codigo, mensagem, titulo, mudou)

    if suspensao_s > cfg["coleta"]["limite_suspensao_s"]:
        return falha("SUSPENSAO", "Suspensão acima do limite durante a execução")
    if proc.expirou:
        return falha("TIMEOUT", proc.stderr[-4000:])
    if lhr is None:
        return falha(f"EXIT_{proc.returncode}", proc.stderr[-4000:])
    if dados.get("runtimeError"):
        erro = dados["runtimeError"]
        mensagem = erro.get("message", "")
        codigo = erro.get("code", "")
        for status in (429, 503):
            if f"Status code: {status}" in mensagem:
                codigo = f"HTTP_{status}"
                break
        return falha(codigo, mensagem)
    if proc.returncode != 0:
        return falha(f"EXIT_{proc.returncode}", proc.stderr[-4000:])
    if dados.get("categories", {}).get("accessibility", {}).get("score") is None:
        return falha("SCORE_NULO", "Score de acessibilidade nulo")
    if not pacote_ok:
        return falha("PACOTE_INVALIDO", "Artefatos ausentes ou com erro de coleta")
    identidade = verificar_identidade(
        "coleta", titulo=titulo, texto=antes.get("texto_inicio", ""),
        texto_tamanho=antes.get("texto_tamanho", 0),
        host_final=urlsplit(dados.get("finalDisplayedUrl", "")).netloc.lower(),
        nome_normalizado=item.nome_normalizado, hosts_variantes=item.hosts_variantes,
        nomes_forma=item.nomes_forma, cfg=cfg, host_esperado=item.host_esperado,
    )
    return Avaliacao(
        "sucesso" if identidade.ok else "divergente", identidade.motivo,
        "", "", titulo, mudou,
    )


def linha_manifesto(
    item: ItemColeta, avaliacao: Avaliacao, lhr: dict | None, proc_info: dict,
    arquivos: dict, contexto: dict, cfg: dict,
) -> dict:
    """Recebe arquivos com json/axe (Path) e raiz_dados para caminhos relativos."""
    dados = lhr or {}
    ambiente = dados.get("environment") or {}
    pacote = {}
    axe = arquivos.get("axe")
    if axe:
        with Path(axe).open("rb") as arquivo:
            pacote = json.loads(gzip.decompress(arquivo.read()).decode("utf-8"))
    pacote_ok = validar_pacote(pacote)
    inicio = proc_info.get("inicio_utc", "")
    fim = proc_info.get("fim_utc", "")
    duracao = (datetime.fromisoformat(fim) - datetime.fromisoformat(inicio)).total_seconds() if inicio and fim else ""
    host_user_agent = ambiente.get("hostUserAgent", "")
    chrome = re.search(r"Chrome/([^\s]+)", host_user_agent)
    linha = dict.fromkeys(manifesto.COLUNAS_MANIFESTO, "")
    linha.update(
        id_execucao=item.id_execucao, codigo_ibge=item.codigo_ibge, fase=item.fase,
        rodada=item.rodada, tentativa=item.tentativa, inicio_utc=inicio, fim_utc=fim,
        duracao_s=duracao, url_solicitada=item.url, url_final=dados.get("finalDisplayedUrl", ""),
        host_esperado=item.host_esperado, titulo_capturado=avaliacao.titulo_capturado,
        titulo_mudou=int(avaliacao.titulo_mudou), status=avaliacao.status,
        motivo=avaliacao.motivo, codigo_erro=avaliacao.codigo_erro,
        mensagem_erro=avaliacao.mensagem_erro, lighthouse_versao=dados.get("lighthouseVersion", ""),
        axe_versao=(pacote.get("Accessibility") or {}).get("version", ""),
        chrome_versao=chrome.group(1) if chrome else "",
        user_agent=ambiente.get("networkUserAgent", ""), host_user_agent=host_user_agent,
        flags=" ".join(proc_info.get("comando", [])),
        sha256_config_lighthouse=util.sha256_bytes(b"".join(
            caminho.read_bytes() for caminho in lighthouse_cli.arquivos_config()
        )),
        sha256_config_yaml=util.sha256_arquivo(Path("config.yaml")),
        tls_status=proc_info.get("tls_status", ""), semente_ordem=contexto.get("semente_ordem", ""),
        sha256_portais=contexto.get("sha256_portais", ""),
        cobertura_ok=int(pacote_ok and cobertura.regras_executadas(pacote["Accessibility"]) == contexto.get("esperadas")),
        suspensao_s=proc_info.get("suspensao_s", 0),
        conta_tentativa=int(avaliacao.codigo_erro not in {"INTERROMPIDA", "SUSPENSAO", "CORROMPIDA"}),
        recuperado=0,
    )
    for chave, coluna in (("json", "arquivo_json"), ("axe", "arquivo_axe")):
        caminho = arquivos.get(chave)
        if caminho:
            caminho = Path(caminho)
            linha[coluna] = caminho.relative_to(arquivos["raiz_dados"]).as_posix()
            linha[f"sha256_{chave}"] = util.sha256_arquivo(caminho)
    return linha


def _gravar_json(caminho: Path, dados: dict) -> None:
    util.gravar_atomico(caminho, util.texto_bem_formado(
        json.dumps(dados, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def _apagar(pasta: Path) -> None:
    if not lighthouse_cli.apagar_com_retentativas(pasta):
        raise OSError(f"Não foi possível apagar a pasta da execução: {pasta}")


def executar_item(
    item: ItemColeta, cfg: dict, raiz_raw: Path, caminho_manifesto: Path, contexto: dict,
) -> dict:
    trabalho = pasta_trabalho(raiz_raw, item)
    trabalho.mkdir(parents=True, exist_ok=False)
    temporarios = trabalho / "tmp"
    confirmado = False
    try:
        inicio_utc = util.agora_utc_iso()
        ts = util.timestamp_arquivo()
        inicio = asdict(item)
        inicio["hosts_variantes"] = sorted(item.hosts_variantes)
        inicio["nomes_forma"] = sorted(item.nomes_forma)
        inicio.update(id_execucao=item.id_execucao, inicio_utc=inicio_utc, ts=ts)
        _gravar_json(trabalho / "inicio.json", inicio)

        url = urlsplit(item.url)
        tls_status = checar_tls(url.hostname, url.port or 443) if url.scheme.lower() == "https" else "nao_https"
        saida = trabalho / "lhr.json"
        comando = lighthouse_cli.montar_comando(item.url, saida, trabalho / "artefatos", cfg)
        env = lighthouse_cli.ambiente_processo(cfg, temporarios)
        antes = suspensao.relogios()
        proc = lighthouse_cli.rodar(comando, cfg["coleta"]["timeout_processo_s"], env)
        depois = suspensao.relogios()
        suspensao_s = suspensao.segundos_suspenso(antes, depois)
        proc_info = {
            "returncode": proc.returncode, "expirou": proc.expirou,
            "stderr_fim": proc.stderr[-4000:], "suspensao_s": suspensao_s,
            "tls_status": tls_status, "inicio_utc": inicio_utc, "fim_utc": util.agora_utc_iso(),
            "comando": comando, "ts": ts,
        }
        _gravar_json(trabalho / "processo.json", proc_info)

        lhr = None
        if saida.is_file():
            try:
                with saida.open(encoding="utf-8") as arquivo:
                    lhr = json.load(arquivo)
            except (ValueError, UnicodeError):
                quarentena = raiz_raw / "_quarentena" / item.fase / item.codigo_ibge
                quarentena.mkdir(parents=True, exist_ok=True)
                os.replace(saida, quarentena / f"{item.id_execucao}_lhr_invalido.json")
        pacote = {}
        arquivos = {}
        if lhr is not None:
            pacote = montar_pacote(lighthouse_cli.ler_artefatos(trabalho / "artefatos"))
            pacote_caminho = trabalho / "pacote_axe.json.gz"
            util.gravar_atomico(pacote_caminho, serializar_pacote(pacote))
            final_json, final_axe = nomes_finais(raiz_raw, item, ts)
            os.replace(saida, final_json)
            os.replace(pacote_caminho, final_axe)
            arquivos = {"json": final_json, "axe": final_axe, "raiz_dados": raiz_raw.parent}
        avaliacao = avaliar(lhr, proc, item, cfg, validar_pacote(pacote), suspensao_s)
        linha = linha_manifesto(item, avaliacao, lhr, proc_info, arquivos, contexto, cfg)
        manifesto.acrescentar(caminho_manifesto, linha)
        confirmado = True
        try:
            _apagar(trabalho)
        except OSError as erro:
            print(f"Aviso: {erro}", file=sys.stderr)
        return linha
    finally:
        erro_original = sys.exception()
        try:
            _apagar(temporarios)
        except OSError as erro:
            if confirmado:
                print(f"Aviso: {erro}", file=sys.stderr)
            elif erro_original is None:
                raise
            else:
                erro_original.add_note(str(erro))
