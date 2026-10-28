"""Normalização de nomes de municípios e rótulos de domínio."""

import re
import unicodedata


PREPOSICOES = frozenset({"do", "da", "dos", "das", "de", "e"})


def normalizar_texto(texto: str) -> str:
    decomposicao = unicodedata.normalize("NFKD", texto)
    sem_marcas = "".join(
        caractere for caractere in decomposicao
        if not unicodedata.category(caractere).startswith("M")
    )
    sem_apostrofos = sem_marcas.replace("'", "").replace("’", "").replace("`", "")
    return " ".join(sem_apostrofos.lower().split()).strip()


def forma_comparacao(texto: str) -> str:
    normalizado = normalizar_texto(texto)
    alfanumerico = re.sub(r"[^a-z0-9]", " ", normalizado)
    return " ".join(alfanumerico.split()).strip()


def rotulos_dominio(nome_normalizado: str) -> dict[str, str]:
    tokens = [token for token in re.split(r"[ -]+", nome_normalizado) if token]
    return {
        "junto": "".join(tokens),
        "hifen": "-".join(tokens),
        "sem_preposicoes": "".join(
            token for token in tokens if token not in PREPOSICOES
        ),
    }
