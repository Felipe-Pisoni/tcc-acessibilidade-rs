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


def escrever_csv(caminho: Path, linhas: list[dict], colunas: list[str]) -> None:
    memoria = io.StringIO(newline="")
    escritor = csv.DictWriter(memoria, fieldnames=colunas)
    escritor.writeheader()
    escritor.writerows(linhas)
    gravar_atomico(caminho, memoria.getvalue().encode("utf-8"))


def ler_csv(caminho: Path) -> list[dict[str, str]]:
    with caminho.open(encoding="utf-8", newline="") as arquivo:
        return list(csv.DictReader(arquivo))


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
        escritor.writerow([linha[coluna] for coluna in colunas])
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
