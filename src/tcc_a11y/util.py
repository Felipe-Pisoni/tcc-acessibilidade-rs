"""Datas, arquivos e URLs usados pelo pipeline."""

import csv
from datetime import datetime, timezone
import hashlib
import io
import os
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


def agora_utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def timestamp_arquivo(dt: datetime | None = None) -> str:
    dt = dt if dt is not None else datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def gravar_atomico(caminho: Path, dados: bytes) -> None:
    temporario = caminho.with_name(caminho.name + ".tmp")
    try:
        with temporario.open("wb") as arquivo:
            arquivo.write(dados)
            arquivo.flush()
            os.fsync(arquivo.fileno())
        os.replace(temporario, caminho)
    finally:
        temporario.unlink(missing_ok=True)


def sha256_bytes(dados: bytes) -> str:
    return hashlib.sha256(dados).hexdigest()


def sha256_arquivo(caminho: Path) -> str:
    with caminho.open("rb") as arquivo:
        return hashlib.file_digest(arquivo, "sha256").hexdigest()


def texto_bem_formado(texto: str) -> str:
    return texto.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def escrever_csv(caminho: Path, linhas: list[dict], colunas: list[str]) -> None:
    memoria = io.StringIO(newline="")
    escritor = csv.DictWriter(memoria, fieldnames=colunas)
    escritor.writeheader()
    escritor.writerows({k: texto_bem_formado(v) if isinstance(v, str) else v
                       for k, v in linha.items()} for linha in linhas)
    gravar_atomico(caminho, memoria.getvalue().encode("utf-8"))


def ler_csv(caminho: Path) -> list[dict[str, str]]:
    with caminho.open(encoding="utf-8", newline="") as arquivo:
        return list(csv.DictReader(arquivo))


def ler_csv_pesquisador(caminho: Path, colunas: list[str]) -> list[dict[str, str]]:
    dados = caminho.read_bytes()
    try:
        texto = dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = dados.decode("cp1252")
    memoria = io.StringIO(texto, newline="")
    cabecalho = ""
    for cabecalho in memoria:
        if cabecalho.strip():
            break
    separador = ";" if ";" in cabecalho and "," not in cabecalho else ","
    leitor = csv.DictReader(io.StringIO(cabecalho + memoria.read(), newline=""), delimiter=separador)
    leitor.fieldnames = [c.strip() for c in leitor.fieldnames or []]
    ausentes = [coluna for coluna in colunas if coluna not in leitor.fieldnames]
    if ausentes:
        raise ValueError(f"{caminho.name}: colunas obrigatórias ausentes: {', '.join(ausentes)}")
    linhas = []
    for linha in leitor:
        valores = {chave: (linha.get(chave) or "").strip() for chave in leitor.fieldnames}
        if any(valores.values()):
            linhas.append(valores)
    return linhas


def acrescentar_csv(caminho: Path, linha: dict, colunas: list[str]) -> None:
    if set(linha) != set(colunas):
        raise ValueError("As chaves da linha devem corresponder às colunas")
    novo = not caminho.exists() or caminho.stat().st_size == 0
    precisa_quebra = False
    if not novo and caminho.stat().st_size:
        with caminho.open("rb") as arquivo:
            arquivo.seek(-1, os.SEEK_END)
            precisa_quebra = arquivo.read(1) != b"\n"
    with caminho.open("a", encoding="utf-8", newline="") as arquivo:
        if precisa_quebra:
            arquivo.write("\n")
        escritor = csv.writer(arquivo)
        if novo:
            escritor.writerow(colunas)
        escritor.writerow([texto_bem_formado(linha[coluna]) if isinstance(linha[coluna], str)
                           else linha[coluna] for coluna in colunas])
        arquivo.flush()
        os.fsync(arquivo.fileno())


def host_sem_www(url_ou_host: str) -> str:
    partes = urlsplit(url_ou_host if "://" in url_ou_host else "//" + url_ou_host)
    return (partes.hostname or "").lower().removeprefix("www.")


def normalizar_url(url: str) -> str:
    partes = urlsplit(url)
    esquema = partes.scheme.lower()
    host = (partes.hostname or "").lower()
    if ":" in host:
        host = f"[{host}]"
    porta = partes.port
    if porta is not None and (esquema, porta) not in (("http", 80), ("https", 443)):
        host += f":{porta}"
    if "@" in partes.netloc:
        host = partes.netloc.rsplit("@", 1)[0] + "@" + host
    return urlunsplit((esquema, host, partes.path or "/", partes.query, partes.fragment))
