from tcc_a11y.analise.tabelas_tex import escapar, numero, tabela_tex


def test_numero():
    assert numero(1491, 0) == "1.491"
    assert numero(0.8123, 2) == "0,81"
    assert numero(-0.0512, 3) == "−0,051"
    assert numero(None, 2) == "--"


def test_escapar():
    assert escapar("aria_label 50% & #1") == r"aria\_label 50\% \& \#1"
    assert escapar("\\{}~^$") == r"\textbackslash{}\{\}\textasciitilde{}\textasciicircum{}\$"


def test_tabela_tex():
    texto = tabela_tex([
        dict(nome="Sant'Ana do Livramento", n=1491, rho=-0.0512),
        dict(nome="Ijuí", n=None, rho=0.8123),
    ], [("nome", "Município", "l", None), ("n", "n", "r", 0),
        ("rho", "Correlação", "r", 3)], "Resumo & medidas", "x")
    assert r"\toprule" in texto
    assert r"\label{tab:x}" in texto
    assert r"\fonte{" in texto
    assert "Sant'Ana do Livramento" in texto
    assert r"$-$0,051" in texto
    assert sum(l.endswith(r"\\") for l in texto.splitlines()[texto.splitlines().index(r"\midrule") + 1:]) == 2


def test_rotulo_com_sublinhado():
    assert r"\label{tab:t1_cobertura}" in tabela_tex([], [], "Cobertura", "t1_cobertura")


def test_sinal_nos_intervalos():
    texto = tabela_tex([{"ic": "[−0,500; −0,100]"}], [("ic", "IC", "r", None)], "Intervalo", "ic")
    assert r"[$-$0,500; $-$0,100]" in texto
    assert "−" not in texto


def test_valor_p():
    from tcc_a11y.analise.tabelas_tex import valor_p

    assert valor_p(1.03e-5) == "< 0,001"
    assert valor_p(1.03e-5, tex=True) == r"$<$\,0,001"
    assert valor_p(0.0344) == "0,034"
    assert valor_p(1.0) == "1,000"
    assert valor_p(None) == "--"
    assert valor_p(float("nan")) == "--"
    assert valor_p(0.001) == "0,001"
    texto = tabela_tex([{"p": valor_p(1e-6, tex=True)}], [("p", "p", "r", None)], "Teste", "p")
    assert r"$<$\,0,001" in texto
    assert r"\textbackslash" not in texto


def test_tabela_tex_tamanho():
    texto = tabela_tex([], [], "Teste", "x", tamanho="small")
    assert "\\centering\n\\small\n" in texto
    assert r"\small" not in tabela_tex([], [], "Teste", "x")
