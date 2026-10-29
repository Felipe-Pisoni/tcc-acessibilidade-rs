"""Formatação de números e tabelas para o relatório em LaTeX."""

import math


def numero(valor: float | int | None, casas: int) -> str:
    if valor is None or not math.isfinite(valor):
        return "--"
    texto = f"{valor:,.{casas}f}"
    return texto.translate(str.maketrans({",": ".", ".": ",", "-": "−"}))


def escapar(texto: str) -> str:
    escapes = {
        "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$",
        "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
        "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    }
    return "".join(escapes.get(c, c) for c in texto)


def tabela_tex(
    linhas: list[dict], colunas: list[tuple[str, str, str, int | None]],
    legenda: str, rotulo: str, fonte: str = "Elaborado pelo autor (2026).",
) -> str:
    if any(alinhamento not in ("l", "r", "c") for _, _, alinhamento, _ in colunas):
        raise ValueError("Alinhamento deve ser l, r ou c.")
    texto = [r"\begin{table}[htbp]", r"\centering",
             rf"\caption{{{escapar(legenda)}}}", rf"\label{{tab:{rotulo}}}",
             r"\begin{tabular}{" + "".join(c[2] for c in colunas) + "}",
             r"\toprule", " & ".join(escapar(c[1]) for c in colunas) + r" \\",
             r"\midrule"]
    for linha in linhas:
        celulas = []
        for chave, _, _, casas in colunas:
            valor = linha.get(chave)
            celula = escapar("--" if valor is None else str(valor)) if casas is None else numero(valor, casas)
            celulas.append(celula.replace("−", "$-$"))
        texto.append(" & ".join(celulas) + r" \\")
    texto.extend([r"\bottomrule", r"\end{tabular}", rf"\fonte{{{escapar(fonte)}}}",
                  r"\end{table}", ""])
    return "\n".join(texto)
