"""Recuperação das transações deixadas pela coleta anterior."""

import csv
from dataclasses import fields, replace
from datetime import datetime
import gzip
import io
import json
import os
from pathlib import Path
import re
import zlib
import sys

from tcc_a11y import util
from tcc_a11y.coleta import lighthouse_cli, manifesto
from tcc_a11y.coleta.execucao import (
    Avaliacao, ItemColeta, avaliar, linha_manifesto, montar_pacote, nomes_finais,
    validar_pacote, serializar_pacote,
)
from tcc_a11y.coleta.lighthouse_cli import ProcessoResultado, apagar_com_retentativas


def reparar_manifesto(caminho: Path) -> bool:
    if not caminho.exists() or not caminho.stat().st_size:
        return False
    texto = caminho.read_bytes().decode("utf-8", errors="surrogateescape")
    memoria = io.StringIO(texto, newline="")
    leitor = csv.reader(memoria, strict=True)
    cabecalho = next(leitor)
    ultimo_inicio = None
    ultimo = None
    motivo = ""
    while True:
        inicio = memoria.tell()
        try:
            registro = next(leitor)
        except StopIteration:
            break
        except csv.Error:
            if memoria.tell() != len(texto):
                raise
            texto = texto[:inicio]
            motivo = "Último registro com aspas abertas removido"
            break
        ultimo_inicio, ultimo = inicio, registro
    if not motivo and ultimo_inicio is not None:
        try:
            texto[ultimo_inicio:].encode("utf-8")
        except UnicodeEncodeError:
            texto = texto[:ultimo_inicio]
            motivo = "Último registro com UTF-8 incompleto removido"
    if not motivo and ultimo is not None and len(ultimo) < len(cabecalho):
        texto = texto[:ultimo_inicio]
        motivo = "Último registro com campos ausentes removido"
    if not motivo and ultimo is not None and any(
        ultimo[cabecalho.index(campo)] not in {"0", "1"}
        for campo in ("recuperado", "conta_tentativa") if campo in cabecalho
    ):
        texto = texto[:ultimo_inicio]
        motivo = "Último registro com indicador incompleto removido"
    if not motivo and not texto.endswith("\n"):
        texto += "\n"
        motivo = "Quebra de linha final acrescentada"
    if not motivo:
        return False
    util.gravar_atomico(caminho, texto.encode("utf-8"))
    with (caminho.parent / "manifest_reparos.log").open("a", encoding="utf-8", newline="") as log:
        log.write(f"{util.agora_utc_iso()} {motivo}\n")
        log.flush()
        os.fsync(log.fileno())
    return True


def _ler_objeto(caminho: Path) -> dict:
    if caminho.name.endswith(".gz"):
        with gzip.open(caminho, "rt", encoding="utf-8") as arquivo:
            dados = json.load(arquivo)
    else:
        with caminho.open(encoding="utf-8") as arquivo:
            dados = json.load(arquivo)
    if not isinstance(dados, dict):
        raise ValueError(f"Objeto esperado em {caminho.name}")
    return dados


def _apagar(trabalho: Path) -> None:
    try:
        if not apagar_com_retentativas(trabalho):
            raise OSError(f"Não foi possível apagar a pasta da execução: {trabalho}")
    except OSError as erro:
        print(f"Aviso: {erro}", file=sys.stderr)


def _quarentena(origem: Path, destino: Path) -> None:
    if not origem.exists():
        return
    destino.mkdir(parents=True, exist_ok=True)
    alvo = destino / origem.name
    indice = 1
    while alvo.exists():
        alvo = destino / f"{origem.name}.{indice}"
        indice += 1
    os.replace(origem, alvo)


def _item_da_pasta(trabalho: Path, fase: str, itens: dict[str, ItemColeta]) -> ItemColeta:
    identificacao = re.fullmatch(rf"{re.escape(fase)}_(\d{{7}})_r([1-9]\d*)_t([1-9]\d*)", trabalho.name)
    if not identificacao or identificacao[1] != trabalho.parent.parent.name:
        raise ValueError(f"Identificação de execução inválida: {trabalho}")
    codigo, rodada, tentativa = identificacao.groups()
    base = itens.get(codigo) or ItemColeta(fase, codigo, 0, 0, "", "", "", "", frozenset(), frozenset())
    return replace(base, rodada=int(rodada), tentativa=int(tentativa))


def _item_do_inicio(inicio: dict, esperado: ItemColeta) -> ItemColeta:
    dados = {campo.name: inicio[campo.name] for campo in fields(ItemColeta)}
    for chave in ("hosts_variantes", "nomes_forma"):
        if not isinstance(dados[chave], list) or not all(isinstance(v, str) for v in dados[chave]):
            raise ValueError(f"Campo inválido: {chave}")
        dados[chave] = frozenset(dados[chave])
    item = ItemColeta(**dados)
    if item.id_execucao != esperado.id_execucao or inicio["id_execucao"] != item.id_execucao:
        raise ValueError("O início não corresponde à pasta da execução")
    if not re.fullmatch(r"\d{8}T\d{6}Z", inicio["ts"]):
        raise ValueError("Timestamp de execução inválido")
    datetime.fromisoformat(inicio["inicio_utc"])
    util.normalizar_url(item.url)
    return item


def _processo(info: dict) -> ProcessoResultado:
    obrigatorias = {"returncode", "expirou", "stderr_fim", "suspensao_s", "tls_status",
                    "inicio_utc", "fim_utc", "comando", "ts"}
    if not obrigatorias <= info.keys():
        raise ValueError("Desfecho do processo incompleto")
    if (info["returncode"] is not None and type(info["returncode"]) is not int
            or type(info["expirou"]) is not bool or not isinstance(info["stderr_fim"], str)
            or not isinstance(info["suspensao_s"], (int, float))
            or not isinstance(info["comando"], list)
            or not all(isinstance(a, str) for a in info["comando"])):
        raise ValueError("Desfecho do processo inválido")
    datetime.fromisoformat(info["inicio_utc"])
    datetime.fromisoformat(info["fim_utc"])
    return ProcessoResultado(info["returncode"], "", info["stderr_fim"], info["expirou"])


def reconciliar(
    raiz_raw: Path, caminho_manifesto: Path, fase: str, itens: dict[str, ItemColeta],
    cfg: dict, contexto: dict,
) -> dict:
    totais = dict(recuperadas=0, incompletas=0, corrompidas=0, limpas=0, orfas=0)
    linhas = manifesto.ler(caminho_manifesto) if caminho_manifesto.exists() else []
    ids = {linha["id_execucao"] for linha in linhas}
    caminhos_confirmados = {
        (raiz_raw.parent / linha[coluna]).resolve()
        for linha in linhas for coluna in ("arquivo_json", "arquivo_axe") if linha[coluna]
    }
    for trabalho in sorted((raiz_raw / fase).glob("*/_trabalho/*")):
        if not trabalho.is_dir():
            continue
        if trabalho.name in ids:
            _apagar(trabalho)
            totais["limpas"] += 1
            continue
        item = ItemColeta(fase, trabalho.parent.parent.name, 0, 0, "", "", "", "", frozenset(), frozenset())
        finais = []
        try:
            base = raiz_raw.resolve() / fase / item.codigo_ibge / "_trabalho"
            if not trabalho.resolve().is_relative_to(base):
                raise ValueError(f"Pasta de trabalho fora da raiz da coleta: {trabalho}")
            lighthouse_cli._matar_processos_temporarios(str(trabalho.resolve()))
            item = _item_da_pasta(trabalho, fase, itens)
            inicio = {}
            info = {}
            lhr = None
            pacote = {}
            finais = []
            lhr_caminho = None
            axe_caminho = None
            proc = None
            erro = ""
            try:
                inicio = _ler_objeto(trabalho / "inicio.json")
                item = _item_do_inicio(inicio, item)
                finais = list(nomes_finais(raiz_raw, item, inicio["ts"]))
                # Verifica ambas as localizações: a queda pode ocorrer entre os dois movimentos.
                for candidato in (finais[0], trabalho / "lhr.json"):
                    if candidato.exists():
                        lhr = _ler_objeto(candidato)
                        if util.normalizar_url(lhr["requestedUrl"]) != util.normalizar_url(inicio["url"]):
                            raise ValueError("URL solicitada não corresponde ao início")
                        lhr_caminho = candidato
                for candidato in (finais[1], trabalho / "pacote_axe.json.gz"):
                    if candidato.exists():
                        pacote = _ler_objeto(candidato)
                        axe_caminho = candidato
                for candidato in (trabalho / "artefatos").glob("*.json"):
                    with candidato.open(encoding="utf-8") as arquivo:
                        json.load(arquivo)
                if (trabalho / "processo.json").exists():
                    info = _ler_objeto(trabalho / "processo.json")
                    proc = _processo(info)
                    if info["ts"] != inicio["ts"]:
                        raise ValueError("Timestamp do processo não corresponde ao início")
                    if proc.returncode == 0 and lhr is None:
                        raise ValueError("Processo concluído sem relatório")
            except (ValueError, KeyError, TypeError, OSError, EOFError, zlib.error) as falha:
                erro = f"{type(falha).__name__}: {falha}"

            contexto_item = dict(contexto, semente_ordem=cfg["coleta"]["semente"] + item.rodada)
            if erro or proc is None:
                codigo = "CORROMPIDA" if erro else "INTERROMPIDA"
                avaliacao = Avaliacao("falha", "", codigo, erro, "", False)
                info_segura = {"inicio_utc": inicio.get("inicio_utc", ""), "fim_utc": util.agora_utc_iso()}
                # Início inválido não deve impedir o registro da corrupção.
                try:
                    datetime.fromisoformat(info_segura["inicio_utc"])
                except (ValueError, TypeError):
                    info_segura["inicio_utc"] = ""
                linha = linha_manifesto(item, avaliacao, None, info_segura, {}, contexto_item, cfg)
                linha["recuperado"] = 1
                manifesto.acrescentar(caminho_manifesto, linha)
                ids.add(item.id_execucao)
                destino = raiz_raw / "_quarentena" / fase / item.codigo_ibge
                for caminho in [*finais, trabalho]:
                    try:
                        _quarentena(caminho, destino)
                    except OSError as erro_quarentena:
                        print(f"Aviso: {erro_quarentena}", file=sys.stderr)
                totais["corrompidas" if erro else "incompletas"] += 1
            else:
                if lhr is not None and axe_caminho is None:
                    pacote = montar_pacote(lighthouse_cli.ler_artefatos(trabalho / "artefatos"))
                    axe_caminho = trabalho / "pacote_axe.json.gz"
                    util.gravar_atomico(axe_caminho, serializar_pacote(pacote))
                arquivos = {"raiz_dados": raiz_raw.parent}
                for chave, origem, destino in (("json", lhr_caminho, finais[0]), ("axe", axe_caminho, finais[1])):
                    if origem is not None:
                        if origem != destino:
                            os.replace(origem, destino)
                        arquivos[chave] = destino
                avaliacao = avaliar(lhr, proc, item, cfg, validar_pacote(pacote), info["suspensao_s"])
                linha = linha_manifesto(item, avaliacao, lhr, info, arquivos, contexto_item, cfg)
                linha["recuperado"] = 1
                manifesto.acrescentar(caminho_manifesto, linha)
                ids.add(item.id_execucao)
                caminhos_confirmados.update(p.resolve() for k, p in arquivos.items() if k in {"json", "axe"})
                _apagar(trabalho)
                totais["recuperadas"] += 1
        except KeyboardInterrupt:
            raise
        except BaseException as falha:
            if trabalho.name in ids:
                print(f"Aviso: {type(falha).__name__}: {falha}", file=sys.stderr)
                continue
            linha = dict.fromkeys(manifesto.COLUNAS_MANIFESTO, "")
            linha.update(id_execucao=trabalho.name, codigo_ibge=item.codigo_ibge, fase=fase,
                         rodada=item.rodada, tentativa=item.tentativa, status="falha",
                         codigo_erro="CORROMPIDA", conta_tentativa=0, recuperado=1,
                         mensagem_erro=f"{type(falha).__name__}: {falha}")
            manifesto.acrescentar(caminho_manifesto, linha)
            ids.add(trabalho.name)
            destino = raiz_raw / "_quarentena" / fase / item.codigo_ibge
            for caminho in [*finais, trabalho]:
                try:
                    _quarentena(caminho, destino)
                except OSError as erro:
                    print(f"Aviso: {erro}", file=sys.stderr)
            totais["corrompidas"] += 1
    for final in sorted((raiz_raw / fase).glob("*/*")):
        if final.is_file() and re.fullmatch(r"\d{8}T\d{6}Z_run\d+_t\d+(?:_axe\.json\.gz|\.json)", final.name):
            if final.resolve() not in caminhos_confirmados:
                _quarentena(final, raiz_raw / "_quarentena" / fase / final.parent.name)
                totais["orfas"] += 1
    return totais
