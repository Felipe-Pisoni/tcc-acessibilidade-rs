"""Rodadas de coleta, retomada e reposição dos municípios pendentes."""

from contextlib import contextmanager
import ctypes
from dataclasses import replace
from pathlib import Path
import random
import sys
import time
from urllib.parse import urlsplit

from tcc_a11y import util
from tcc_a11y.ambiente import conferir_versoes
from tcc_a11y.coleta import manifesto
from tcc_a11y.coleta.execucao import ItemColeta, executar_item
from tcc_a11y.coleta.reconciliacao import reconciliar, reparar_manifesto
from tcc_a11y.cobertura import carregar_esperadas, validar_cobertura
from tcc_a11y.descoberta.candidatos import hosts_variantes
from tcc_a11y.descoberta.classificacao import elegivel_coleta, fila_revisao
from tcc_a11y.normalizacao import forma_comparacao, normalizar_texto
from tcc_a11y.piloto_selecao import validar_piloto
from tcc_a11y.populacao import carregar_populacao


class ColetaEmAndamento(ValueError):
    """Outra sessão possui a trava exclusiva da coleta."""


@contextmanager
def trava_coleta(raiz: Path):
    if sys.platform != "win32":
        yield
        return
    import msvcrt
    raiz.mkdir(parents=True, exist_ok=True)
    with (raiz / ".coleta.lock").open("a+b") as arquivo:
        arquivo.seek(0, 2)
        if arquivo.tell() == 0:
            arquivo.write(b"0")
            arquivo.flush()
        arquivo.seek(0)
        try:
            msvcrt.locking(arquivo.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as erro:
            raise ColetaEmAndamento("outra coleta em andamento") from erro
        try:
            yield
        finally:
            arquivo.seek(0)
            msvcrt.locking(arquivo.fileno(), msvcrt.LK_UNLCK, 1)


def ordem_rodada(codigos: list[str], semente: int, rodada: int) -> list[str]:
    lista = sorted(codigos)
    random.Random(semente + rodada).shuffle(lista)
    return lista


def congelar_portais(fase: str, raiz: Path = Path("data")) -> tuple[Path, str]:
    destino = raiz / "processed" / fase / "portais_congelado.csv"
    caminho_manifesto = raiz / "manifest.csv"
    iniciou = caminho_manifesto.exists() and any(linha["fase"] == fase for linha in manifesto.ler(caminho_manifesto))
    if not iniciou:
        destino.parent.mkdir(parents=True, exist_ok=True)
        util.gravar_atomico(destino, (raiz / "portais.csv").read_bytes())
    return destino, util.sha256_arquivo(destino)


def itens_base(fase: str, cfg: dict, raiz: Path = Path("data")) -> dict[str, ItemColeta]:
    if fase == "piloto":
        piloto = util.ler_csv_pesquisador(raiz / "piloto.csv", ["codigo_ibge"])
        portais_vivos = util.ler_csv(raiz / "portais.csv")
        populacao = carregar_populacao(cfg, raiz / "fontes")
        erros = validar_piloto(piloto, portais_vivos, populacao, cfg)
        if erros:
            raise ValueError("\n".join(erros))
        selecionados = {linha["codigo_ibge"] for linha in piloto}
    elif fase != "censo":
        raise ValueError(f"Fase desconhecida: {fase}")
    else:
        portais_vivos = util.ler_csv(raiz / "portais.csv")
        if fila_revisao(portais_vivos, cfg) or any(p["status_validacao"] == "inconclusivo" for p in portais_vivos):
            raise ValueError("O censo exige revisão completa: fila de revisão ou municípios inconclusivos")
    caminho, _ = congelar_portais(fase, raiz)
    portais = util.ler_csv(caminho)
    if fase == "censo":
        selecionados = {p["codigo_ibge"] for p in portais if elegivel_coleta(p)}
    nomes = frozenset(forma_comparacao(p["nome"]) for p in portais)
    return {
        p["codigo_ibge"]: ItemColeta(
            fase, p["codigo_ibge"], 0, 0, p["url_coleta"], p["host_esperado"],
            p["titulo_descoberta"], normalizar_texto(p["nome"]), hosts_variantes(normalizar_texto(p["nome"])), nomes,
        )
        for p in portais if p["codigo_ibge"] in selecionados
    }


def contagem_tentativas(
    linhas: list[dict], fase: str, codigo: str, rodada: int,
) -> tuple[int, int]:
    correspondentes = [
        linha for linha in linhas if linha["fase"] == fase
        and linha["codigo_ibge"] == codigo and int(linha["rodada"]) == rodada
    ]
    return len(correspondentes), sum(int(linha["conta_tentativa"]) for linha in correspondentes)


@contextmanager
def prevenir_suspensao():
    if sys.platform != "win32":
        yield
        return
    alterar_estado = ctypes.windll.kernel32.SetThreadExecutionState
    alterar_estado(0x80000001)
    try:
        yield
    finally:
        alterar_estado(0x80000000)


def coletar(
    fase: str, cfg: dict, raiz: Path = Path("data"), executar=executar_item,
    dormir=time.sleep, agora=None,
) -> dict:
    with trava_coleta(raiz):
        return _coletar(fase, cfg, raiz, executar, dormir, agora)


def _coletar(fase, cfg, raiz, executar, dormir, agora) -> dict:
    agora = agora if agora is not None else time.monotonic
    coleta = cfg["coleta"]
    semente = coleta["semente"]
    repeticoes = cfg["piloto"]["repeticoes"] if fase == "piloto" else coleta["repeticoes_censo"]
    caminho_manifesto = raiz / "manifest.csv"
    raiz_raw = raiz / "raw"
    with prevenir_suspensao():
        conferir_versoes(cfg)
        validar_cobertura(cfg)
        itens = itens_base(fase, cfg, raiz)
        _, resumo = congelar_portais(fase, raiz)
        reparar_manifesto(caminho_manifesto)
        contexto = {
            "semente_ordem": semente + 1, "sha256_portais": resumo,
            "esperadas": frozenset(carregar_esperadas()["executadas"]),
        }
        reconciliar(raiz_raw, caminho_manifesto, fase, itens, cfg, contexto)
        linhas = manifesto.ler(caminho_manifesto) if caminho_manifesto.exists() else []
        pausas_host = {}
        fim_anterior = None
        pendentes = set()

        def sucessos(codigo):
            return sum(l["fase"] == fase and l["codigo_ibge"] == codigo and l["status"] == "sucesso"
                       for l in linhas)

        def concluido(codigo, rodada):
            return any(l["fase"] == fase and l["codigo_ibge"] == codigo
                       and int(l["rodada"]) == rodada and l["status"] == "sucesso" for l in linhas)

        for rodada in range(1, repeticoes + coleta["rodadas_reposicao_max"] + 1):
            codigos = [codigo for codigo in itens if rodada <= repeticoes or sucessos(codigo) < repeticoes]
            fila = []
            liberacoes = {}
            for codigo in ordem_rodada(codigos, semente, rodada):
                if concluido(codigo, rodada):
                    continue
                _, contadas = contagem_tentativas(linhas, fase, codigo, rodada)
                if contadas >= coleta["max_tentativas"]:
                    pendentes.add(codigo)
                else:
                    fila.append(codigo)
                    liberacoes[codigo] = agora()
            contexto["semente_ordem"] = semente + rodada
            while fila:
                instante = agora()
                proxima = None
                for indice, codigo in enumerate(fila):
                    host = urlsplit(itens[codigo].url).hostname
                    liberacao = max(liberacoes[codigo], pausas_host.get(host, instante))
                    if fim_anterior is not None:
                        liberacao = max(liberacao, fim_anterior + coleta["intervalo_s"])
                    if liberacao <= instante:
                        break
                    proxima = liberacao if proxima is None else min(proxima, liberacao)
                else:
                    dormir(proxima - instante)
                    continue
                fila.pop(indice)
                total, _ = contagem_tentativas(linhas, fase, codigo, rodada)
                item = replace(itens[codigo], rodada=rodada, tentativa=total + 1)
                linha = executar(item, cfg, raiz_raw, caminho_manifesto, contexto.copy())
                print(f"[{fase} rodada {rodada}] {codigo} t{item.tentativa} "
                      f"{linha['status']} {linha['codigo_erro']} {linha.get('duracao_s', '')}s", flush=True)
                fim_anterior = agora()
                linhas.append(linha)
                erro = linha["codigo_erro"]
                if erro in {"HTTP_429", "HTTP_503"}:
                    pausas_host[host] = fim_anterior + coleta["pausa_bloqueio_s"]
                if linha["status"] == "sucesso":
                    continue
                _, contadas = contagem_tentativas(linhas, fase, codigo, rodada)
                if contadas >= coleta["max_tentativas"]:
                    pendentes.add(codigo)
                    continue
                espera = 0
                if erro not in {"HTTP_429", "HTTP_503", "INTERROMPIDA", "SUSPENSAO", "CORROMPIDA"}:
                    espera = coleta["esperas_tentativa_s"][contadas - 1]
                liberacoes[codigo] = fim_anterior + espera
                fila.append(codigo)
        return {
            **{status: sum(l["fase"] == fase and l["status"] == status for l in linhas)
               for status in ("sucesso", "falha", "divergente")},
            "pendentes": sorted(pendentes),
            "abaixo_de_R": sorted(c for c in itens if sucessos(c) < repeticoes),
        }
