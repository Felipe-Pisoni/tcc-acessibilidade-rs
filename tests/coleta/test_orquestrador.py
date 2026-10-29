from contextlib import contextmanager, nullcontext
from dataclasses import replace
import ctypes
from pathlib import Path
import random
import sys
from types import SimpleNamespace

import pytest

from tcc_a11y import util
from tcc_a11y.coleta import manifesto
from tcc_a11y.coleta.execucao import ItemColeta


class Relogio:
    def __init__(self):
        self.tempo = 0
        self.esperas = []

    def agora(self):
        return self.tempo

    def dormir(self, segundos):
        assert segundos > 0
        self.esperas.append(segundos)
        self.tempo += segundos


@pytest.fixture
def cenario(tmp_path, cfg, monkeypatch):
    from tcc_a11y.coleta import orquestrador as o

    cfg['coleta'].update(repeticoes_censo=1, rodadas_reposicao_max=0)
    item = ItemColeta('censo', '4310207', 0, 0, 'https://ijui.rs.gov.br/',
                      'ijui.rs.gov.br', 'Prefeitura de Ijuí', 'ijui',
                      frozenset({'ijui.rs.gov.br'}), frozenset({'ijui'}))
    itens = {item.codigo_ibge: item}
    monkeypatch.setattr(o, 'conferir_versoes', lambda cfg: {})
    monkeypatch.setattr(o, 'validar_cobertura', lambda cfg: None)
    monkeypatch.setattr(o, 'carregar_esperadas', lambda: {'executadas': ['image-alt']})
    monkeypatch.setattr(o, 'congelar_portais', lambda fase, raiz: (raiz / 'fixo.csv', 'abc'))
    monkeypatch.setattr(o, 'itens_base', lambda fase, cfg, raiz: itens)
    relogio = Relogio()
    chamadas = []
    roteiro = []

    def executar(item, cfg, raw, caminho, contexto):
        chamadas.append((item, relogio.agora(), contexto.copy()))
        resultado = roteiro.pop(0) if roteiro else 'sucesso'
        linha = dict.fromkeys(manifesto.COLUNAS_MANIFESTO, '')
        linha.update(id_execucao=item.id_execucao, codigo_ibge=item.codigo_ibge,
                     fase=item.fase, rodada=item.rodada, tentativa=item.tentativa,
                     status=resultado if resultado in {'sucesso', 'divergente'} else 'falha',
                     codigo_erro='' if resultado in {'sucesso', 'divergente'} else resultado,
                     conta_tentativa=int(resultado not in {'INTERROMPIDA', 'SUSPENSAO', 'CORROMPIDA'}), recuperado=0)
        manifesto.acrescentar(caminho, linha)
        return linha

    def coletar():
        return o.coletar(item.fase, cfg, tmp_path, executar, relogio.dormir, relogio.agora)

    return SimpleNamespace(o=o, cfg=cfg, raiz=tmp_path, itens=itens, item=item,
                           relogio=relogio, chamadas=chamadas, roteiro=roteiro,
                           executar=executar, coletar=coletar)


def test_ordem_deterministica():
    from tcc_a11y.coleta.orquestrador import ordem_rodada

    codigos = [str(4300000 + i) for i in range(10)]
    esperado = sorted(codigos)
    random.Random(20261029).shuffle(esperado)
    assert ordem_rodada(codigos, 20261028, 1) == esperado
    assert ordem_rodada(codigos[::-1], 20261028, 1) == esperado
    assert sorted(esperado) == codigos
    assert ordem_rodada(codigos, 20261028, 2) != esperado


@pytest.mark.parametrize("status,motivo", [("manual", "dominio_terceiro"), ("inconclusivo", "")])
def test_censo_exige_revisao_completa(tmp_path, cfg, status, motivo):
    from tcc_a11y.coleta import orquestrador as o
    portal = dict(codigo_ibge="4310207", status_validacao=status, motivo=motivo, n_sondagens="1")
    util.escrever_csv(tmp_path / "portais.csv", [portal], list(portal))
    with pytest.raises(ValueError):
        o.itens_base("censo", cfg, tmp_path)
    assert not (tmp_path / "processed/censo/portais_congelado.csv").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Trava exclusiva do Windows")
def test_segunda_coleta_aborta(tmp_path):
    from tcc_a11y.coleta import orquestrador as o
    import msvcrt
    with (tmp_path / ".coleta.lock").open("w+b") as arquivo:
        arquivo.write(b"0")
        arquivo.flush()
        arquivo.seek(0)
        msvcrt.locking(arquivo.fileno(), msvcrt.LK_NBLCK, 1)
        try:
            with pytest.raises(o.ColetaEmAndamento, match="outra coleta em andamento"):
                with o.trava_coleta(tmp_path):
                    pytest.fail("Segunda coleta adquiriu a trava")
        finally:
            arquivo.seek(0)
            msvcrt.locking(arquivo.fileno(), msvcrt.LK_UNLCK, 1)
    with o.trava_coleta(tmp_path):
        pass


def test_trava_antes_das_verificacoes(cfg, monkeypatch):
    from tcc_a11y.coleta import orquestrador as o
    def ocupada(raiz):
        raise o.ColetaEmAndamento("outra coleta em andamento")
    def indevida(*args):
        pytest.fail("Verificação executada antes da trava")
    monkeypatch.setattr(o, "trava_coleta", ocupada)
    monkeypatch.setattr(o, "conferir_versoes", indevida)
    monkeypatch.setattr(o, "validar_cobertura", indevida)
    monkeypatch.setattr(o, "reconciliar", indevida)
    with pytest.raises(o.ColetaEmAndamento):
        o.coletar("piloto", cfg)


def test_progresso_por_execucao(cenario, capsys):
    def executar(*args):
        linha = cenario.executar(*args)
        linha["duracao_s"] = 2.5
        return linha
    cenario.o.coletar("censo", cenario.cfg, cenario.raiz, executar,
                      cenario.relogio.dormir, cenario.relogio.agora)
    assert "[censo rodada 1] 4310207 t1 sucesso  2.5s" in capsys.readouterr().out


def test_recongela_sem_linhas(tmp_path):
    from tcc_a11y.coleta.orquestrador import congelar_portais
    vivo = tmp_path / "portais.csv"
    vivo.write_text("codigo_ibge\n4310207\n", encoding="utf-8")
    caminho, antes = congelar_portais("piloto", tmp_path)
    vivo.write_text("codigo_ibge\n4314902\n", encoding="utf-8")
    assert congelar_portais("piloto", tmp_path)[1] != antes
    assert caminho.read_bytes() == vivo.read_bytes()
    linha = dict.fromkeys(manifesto.COLUNAS_MANIFESTO, "")
    linha.update(fase="censo", id_execucao="censo_4310207_r1_t1")
    manifesto.acrescentar(tmp_path / "manifest.csv", linha)
    vivo.write_text("codigo_ibge\n4300001\n", encoding="utf-8")
    congelar_portais("piloto", tmp_path)
    assert caminho.read_bytes() == vivo.read_bytes()
    linha.update(fase="piloto", id_execucao="piloto_4310207_r1_t1")
    manifesto.acrescentar(tmp_path / "manifest.csv", linha)
    congelados = caminho.read_bytes()
    vivo.write_text("codigo_ibge\n4314902\n", encoding="utf-8")
    congelar_portais("piloto", tmp_path)
    assert caminho.read_bytes() == congelados


def test_sucesso_nao_reexecuta(cenario):
    assert cenario.coletar()['sucesso'] == 1
    assert cenario.coletar()['sucesso'] == 1
    assert len(cenario.chamadas) == 1


def test_esperas_60_180(cenario):
    cenario.roteiro[:] = ['EXIT_1', 'divergente', 'sucesso']
    assert cenario.coletar()['sucesso'] == 1
    assert cenario.relogio.esperas == [60, 180]
    assert [c[1] for c in cenario.chamadas] == [0, 60, 240]


def test_esgota_tentativas_pendente(cenario):
    cenario.roteiro[:] = ['EXIT_1'] * 3
    resultado = cenario.coletar()
    assert resultado['pendentes'] == ['4310207']
    assert resultado['falha'] == 3
    assert resultado['abaixo_de_R'] == ['4310207']
    cenario.coletar()
    assert len(cenario.chamadas) == 3


def test_interrompida_nao_conta(cenario):
    cenario.roteiro[:] = ['INTERROMPIDA'] + ['EXIT_1'] * 3
    assert cenario.coletar()['pendentes'] == ['4310207']
    assert [c[0].tentativa for c in cenario.chamadas] == [1, 2, 3, 4]
    linhas = manifesto.ler(cenario.raiz / 'manifest.csv')
    assert cenario.o.contagem_tentativas(linhas, 'censo', '4310207', 1) == (4, 3)
    assert cenario.relogio.esperas == [10, 60, 180]


@pytest.mark.parametrize('erro', ['HTTP_429', 'HTTP_503'])
def test_429_pausa_host(cenario, erro):
    outro = replace(cenario.item, codigo_ibge='4300001')
    livre = replace(cenario.item, codigo_ibge='4300002', url='https://outro.rs.gov.br/')
    cenario.itens.update({outro.codigo_ibge: outro, livre.codigo_ibge: livre})
    ordem = cenario.o.ordem_rodada(list(cenario.itens), cenario.cfg['coleta']['semente'], 1)
    # O primeiro host fica pausado; outro host continua executando.
    primeiro = cenario.itens[ordem[0]]
    for codigo in ordem[1:]:
        cenario.itens[codigo] = replace(cenario.itens[codigo], url=(
            primeiro.url if codigo == ordem[1] else 'https://livre.rs.gov.br/'))
    cenario.roteiro[:] = [erro]
    cenario.coletar()
    assert cenario.chamadas[1][0].codigo_ibge == ordem[2]
    assert cenario.chamadas[1][1] == 10
    assert cenario.chamadas[2][1] >= 600


def test_rodadas_em_sequencia(cenario):
    cenario.cfg['coleta']['repeticoes_censo'] = 2
    outro = replace(cenario.item, codigo_ibge='4300001')
    cenario.itens[outro.codigo_ibge] = outro
    cenario.roteiro[:] = ['EXIT_1', 'sucesso', 'sucesso']
    cenario.coletar()
    assert [c[0].rodada for c in cenario.chamadas] == [1, 1, 1, 2, 2]
    assert all(c[2]['semente_ordem'] == cenario.cfg['coleta']['semente'] + c[0].rodada
               for c in cenario.chamadas)


def test_intervalo_10s(cenario):
    cenario.cfg['coleta']['repeticoes_censo'] = 3
    executar = cenario.executar

    def demorado(*args):
        linha = executar(*args)
        cenario.relogio.tempo += 7
        return linha

    cenario.o.coletar('censo', cenario.cfg, cenario.raiz, demorado,
                     cenario.relogio.dormir, cenario.relogio.agora)
    assert [c[1] for c in cenario.chamadas] == [0, 17, 34]


@pytest.mark.parametrize(('fase', 'repeticoes'), [('piloto', 10), ('censo', 3)])
def test_reposicao_piloto(cenario, fase, repeticoes):
    cenario.item = replace(cenario.item, fase=fase)
    cenario.itens['4310207'] = cenario.item
    cenario.cfg['coleta'].update(repeticoes_censo=repeticoes, rodadas_reposicao_max=2)
    cenario.roteiro[:] = ['sucesso'] * (repeticoes - 1) + ['EXIT_1'] * 3
    resultado = cenario.o.coletar(fase, cenario.cfg, cenario.raiz, cenario.executar,
                                 cenario.relogio.dormir, cenario.relogio.agora)
    assert cenario.chamadas[-1][0].rodada == repeticoes + 1
    assert resultado['sucesso'] == repeticoes
    assert resultado['abaixo_de_R'] == []


def test_reposicao_censo(cenario):
    cenario.cfg['coleta'].update(repeticoes_censo=3, rodadas_reposicao_max=2)
    cenario.roteiro[:] = ['sucesso'] * 2 + ['EXIT_1'] * 9
    assert cenario.coletar()['abaixo_de_R'] == ['4310207']
    assert [c[0].rodada for c in cenario.chamadas] == [1, 2] + [3]*3 + [4]*3 + [5]*3


def test_cobertura_divergente_aborta(cenario, monkeypatch):
    def divergente(cfg):
        raise ValueError('Cobertura divergente')
    monkeypatch.setattr(cenario.o, 'validar_cobertura', divergente)
    with pytest.raises(ValueError, match='Cobertura divergente'):
        cenario.coletar()
    assert not cenario.chamadas
    assert not (cenario.raiz / 'manifest.csv').exists()


@pytest.mark.parametrize('excecao', [False, True])
def test_prevenir_suspensao_chamadas(monkeypatch, excecao):
    from tcc_a11y.coleta import orquestrador as o

    chamadas = []
    monkeypatch.setattr(ctypes, 'windll', SimpleNamespace(
        kernel32=SimpleNamespace(SetThreadExecutionState=chamadas.append)), raising=False)
    monkeypatch.setattr(o.sys, 'platform', 'win32')
    try:
        with o.prevenir_suspensao():
            if excecao:
                raise RuntimeError('teste')
    except RuntimeError:
        assert excecao
    assert chamadas == [0x80000001, 0x80000000]


def test_portais_congelado_ignora_revisao_posterior(tmp_path, cfg):
    from tcc_a11y.coleta import orquestrador as o

    portais = [dict(codigo_ibge='4310207', nome='Ijuí',
                    url_coleta='https://ijui.rs.gov.br/', host_esperado='ijui.rs.gov.br',
                    titulo_descoberta='Prefeitura de Ijuí', status_validacao='auto', motivo='')]
    util.escrever_csv(tmp_path / 'portais.csv', portais, list(portais[0]))
    caminho, resumo = o.congelar_portais('censo', tmp_path)
    antes = o.itens_base('censo', cfg, tmp_path)
    linha = dict.fromkeys(manifesto.COLUNAS_MANIFESTO, '')
    linha.update(fase='censo', id_execucao='censo_4310207_r1_t1')
    manifesto.acrescentar(tmp_path / 'manifest.csv', linha)
    util.escrever_csv(tmp_path / 'portais.csv', [], list(portais[0]))
    assert o.congelar_portais('censo', tmp_path) == (caminho, resumo)
    assert o.itens_base('censo', cfg, tmp_path) == antes
    assert antes['4310207'].url == portais[0]['url_coleta']
    assert antes['4310207'].rodada == antes['4310207'].tentativa == 0
    assert antes['4310207'].nome_normalizado == 'ijui'
    assert antes['4310207'].titulo_descoberta == 'Prefeitura de Ijuí'


def test_retomada_repara_manifesto_antes_de_congelar(tmp_path, cfg, monkeypatch):
    from tcc_a11y.coleta import orquestrador as o

    cfg["coleta"].update(repeticoes_censo=1, rodadas_reposicao_max=0)
    monkeypatch.setattr(o, "conferir_versoes", lambda cfg: {})
    monkeypatch.setattr(o, "validar_cobertura", lambda cfg: None)
    monkeypatch.setattr(o, "carregar_esperadas", lambda: {"executadas": ["image-alt"]})
    portais = [dict(codigo_ibge="4310207", nome="Ijuí",
                    url_coleta="https://ijui.rs.gov.br/", host_esperado="ijui.rs.gov.br",
                    titulo_descoberta="Prefeitura de Ijuí", status_validacao="auto", motivo="")]
    util.escrever_csv(tmp_path / "portais.csv", portais, list(portais[0]))
    congelado, _ = o.congelar_portais("censo", tmp_path)
    antes = congelado.read_bytes()
    caminho = tmp_path / "manifest.csv"
    linha = dict.fromkeys(manifesto.COLUNAS_MANIFESTO, "")
    linha.update(fase="censo", id_execucao="censo_4310207_r1_t1", codigo_ibge="4310207",
                 rodada=1, tentativa=1, status="sucesso", conta_tentativa=1, recuperado=0)
    manifesto.acrescentar(caminho, linha)
    linha.update(id_execucao="censo_4310207_r2_t1", rodada=2, mensagem_erro="Município")
    manifesto.acrescentar(caminho, linha)
    dados = caminho.read_bytes()
    corte = dados.index("Município".encode("utf-8")) + len(b"Munic") + 1
    assert dados[corte - 1] == 0xC3
    caminho.write_bytes(dados[:corte])
    portais[0]["url_coleta"] = "https://outra.rs.gov.br/"
    util.escrever_csv(tmp_path / "portais.csv", portais, list(portais[0]))

    def executar(*args):
        pytest.fail("Execução já concluída foi repetida")

    relogio = Relogio()
    assert o.coletar("censo", cfg, tmp_path, executar, relogio.dormir, relogio.agora)["sucesso"] == 1
    assert len(manifesto.ler(caminho)) == 1
    assert "UTF-8 incompleto" in (tmp_path / "manifest_reparos.log").read_text(encoding="utf-8")
    assert congelado.read_bytes() == antes


def test_piloto_invalido_aborta(tmp_path, cfg, monkeypatch):
    from tcc_a11y.coleta import orquestrador as o

    util.escrever_csv(tmp_path / 'portais.csv', [], ['codigo_ibge'])
    util.escrever_csv(tmp_path / 'piloto.csv', [], ['codigo_ibge'])
    monkeypatch.setattr(o, 'carregar_populacao', lambda *args: {})
    monkeypatch.setattr(o, 'validar_piloto', lambda *args: ['Piloto inválido'])
    with pytest.raises(ValueError, match='Piloto inválido'):
        o.itens_base('piloto', cfg, tmp_path)


def test_piloto_invalido_nao_congela(tmp_path, cfg, monkeypatch):
    from tcc_a11y.coleta import orquestrador as o

    codigos = [str(4300000 + i) for i in range(49)] + ['4314902']
    populacao = {codigo: i * 100 for i, codigo in enumerate(codigos)}
    portais = [dict(codigo_ibge=codigo, nome=codigo, status_validacao='auto', motivo='',
                    url_coleta=f'https://{codigo}.rs.gov.br/', host_esperado=f'{codigo}.rs.gov.br',
                    titulo_descoberta='', n_sondagens='1') for codigo in codigos]
    piloto = [{'codigo_ibge': codigos[i]} for i in [0, 1, 10, 11, 20, 21, 30, 31, 40, 49]]
    portais[0].update(status_validacao='manual', motivo='dominio_terceiro')
    util.escrever_csv(tmp_path / 'portais.csv', portais, list(portais[0]))
    util.escrever_csv(tmp_path / 'piloto.csv', piloto, ['codigo_ibge'])
    cfg['piloto']['repeticoes'] = 1
    cfg['coleta']['rodadas_reposicao_max'] = 0
    eventos = []
    monkeypatch.setattr(o, 'conferir_versoes', lambda cfg: eventos.append('versoes'))
    monkeypatch.setattr(o, 'validar_cobertura', lambda cfg: eventos.append('cobertura'))
    monkeypatch.setattr(o, 'carregar_populacao', lambda *args: populacao)
    monkeypatch.setattr(o, 'carregar_esperadas', lambda: {'executadas': []})
    chamadas = []
    relogio = Relogio()

    def executar(item, cfg, raw, caminho, contexto):
        chamadas.append(item)
        linha = dict.fromkeys(manifesto.COLUNAS_MANIFESTO, '')
        linha.update(id_execucao=item.id_execucao, fase=item.fase, codigo_ibge=item.codigo_ibge,
                     rodada=item.rodada, tentativa=item.tentativa, status='sucesso', conta_tentativa=1, recuperado=0)
        manifesto.acrescentar(caminho, linha)
        return linha

    congelado = tmp_path / 'processed/piloto/portais_congelado.csv'
    with pytest.raises(ValueError, match='fila de revisão'):
        o.coletar('piloto', cfg, tmp_path, executar, relogio.dormir, relogio.agora)
    assert eventos == ['versoes', 'cobertura']
    assert not congelado.exists()
    assert chamadas == []
    assert not (tmp_path / 'manifest.csv').exists()

    portais[0].update(motivo='revisado', url_coleta='https://corrigido.rs.gov.br/',
                      host_esperado='corrigido.rs.gov.br')
    util.escrever_csv(tmp_path / 'portais.csv', portais, list(portais[0]))
    resultado = o.coletar('piloto', cfg, tmp_path, executar, relogio.dormir, relogio.agora)
    assert resultado['sucesso'] == 10
    assert congelado.read_bytes() == (tmp_path / 'portais.csv').read_bytes()
    corrigido, = [item for item in chamadas if item.codigo_ibge == codigos[0]]
    assert corrigido.url == 'https://corrigido.rs.gov.br/'


@pytest.mark.parametrize('entrada', ['coletar', 'itens_base'])
def test_piloto_valida_fonte_viva_antes_de_congelar(cfg, monkeypatch, entrada):
    from tcc_a11y.coleta import orquestrador as o

    raiz = Path('.cache/piloto-em-memoria')
    piloto = [{'codigo_ibge': '4314902'}]
    portais = [{'codigo_ibge': '4314902', 'status_validacao': 'manual'}]
    eventos = []

    def ler(caminho):
        return {raiz / 'piloto.csv': piloto, raiz / 'portais.csv': portais}[caminho]

    def validar(selecao, fontes, populacao, cfg):
        assert selecao == piloto and fontes == portais
        eventos.append('piloto')
        return ['fila de revisão com 1 casos']

    def congelar(*args):
        pytest.fail('Piloto inválido tentou congelar os portais')

    monkeypatch.setattr(util, 'ler_csv', ler)
    monkeypatch.setattr(util, 'ler_csv_pesquisador', lambda caminho, colunas: ler(caminho))
    monkeypatch.setattr(o, 'trava_coleta', lambda raiz: nullcontext())
    monkeypatch.setattr(o, 'carregar_populacao', lambda *args: {})
    monkeypatch.setattr(o, 'validar_piloto', validar)
    monkeypatch.setattr(o, 'congelar_portais', congelar)
    monkeypatch.setattr(o, 'conferir_versoes', lambda cfg: eventos.append('versoes'))
    monkeypatch.setattr(o, 'validar_cobertura', lambda cfg: eventos.append('cobertura'))
    with pytest.raises(ValueError, match='fila de revisão'):
        getattr(o, entrada)('piloto', cfg, raiz)
    assert eventos == (['versoes', 'cobertura', 'piloto'] if entrada == 'coletar' else ['piloto'])


def test_excecao_aborta_sessao(cenario, monkeypatch):
    from tcc_a11y.coleta import execucao

    estados = []

    @contextmanager
    def prevenir():
        estados.append('entrada')
        try:
            yield
        finally:
            estados.append('saida')

    def interromper(item, cfg, raw, caminho, contexto):
        trabalho = execucao.pasta_trabalho(raw, item)
        trabalho.mkdir(parents=True, exist_ok=False)
        from dataclasses import asdict
        import json
        dados = asdict(item)
        dados.update(hosts_variantes=list(item.hosts_variantes), nomes_forma=list(item.nomes_forma),
                     id_execucao=item.id_execucao, inicio_utc='2026-10-28T14:03:12Z', ts='20261028T140312Z')
        (trabalho / 'inicio.json').write_text(json.dumps(dados), encoding='utf-8')
        raise RuntimeError('Execução interrompida')

    monkeypatch.setattr(cenario.o, 'prevenir_suspensao', prevenir)
    with pytest.raises(RuntimeError, match='Execução interrompida'):
        cenario.o.coletar('censo', cenario.cfg, cenario.raiz, interromper)
    assert estados == ['entrada', 'saida']
    cenario.coletar()
    linhas = manifesto.ler(cenario.raiz / 'manifest.csv')
    assert [l['codigo_erro'] for l in linhas] == ['INTERROMPIDA', '']
    assert [l['tentativa'] for l in linhas] == ['1', '2']
    assert linhas[0]['conta_tentativa'] == '0'
    assert len({l['id_execucao'] for l in linhas}) == len(linhas)


@pytest.mark.parametrize('modo', ['--piloto', '--censo'])
def test_cli_coletar(monkeypatch, cfg, modo, capsys):
    from tcc_a11y import __main__ as cli
    from tcc_a11y.coleta import orquestrador

    chamadas = []
    def coletar(fase, configuracao):
        chamadas.append((fase, configuracao))
        return dict(sucesso=1, falha=0, divergente=0, pendentes=[], abaixo_de_R=[])
    monkeypatch.setattr(orquestrador, 'coletar', coletar)
    monkeypatch.setattr(cli, 'carregar_config', lambda: cfg)
    monkeypatch.setattr(cli.os.sys, 'argv', ['tcc_a11y', 'coletar', modo])
    cli.main()
    assert chamadas == [(modo[2:], cfg)]
    assert '1' in capsys.readouterr().out


@pytest.mark.parametrize('opcoes', [[], ['--piloto', '--censo'], ['--censo', '--rodadas', '3']])
def test_cli_coletar_exige_fase_sem_rodadas(monkeypatch, opcoes):
    from tcc_a11y import __main__ as cli

    monkeypatch.setattr(cli.os.sys, 'argv', ['tcc_a11y', 'coletar', *opcoes])
    with pytest.raises(SystemExit) as erro:
        cli.main()
    assert erro.value.code == 2


@pytest.mark.parametrize(('roteiro', 'tempos', 'pendente'), [
    (['sucesso'], [0], False),
    (['EXIT_1', 'divergente', 'sucesso'], [0, 60, 240], False),
    (['EXIT_1'] * 3, [0, 60, 240], True),
    (['INTERROMPIDA'] + ['EXIT_1'] * 3, [0, 10, 70, 250], True),
    (['SUSPENSAO', 'sucesso'], [0, 10], False),
    (['HTTP_429', 'sucesso'], [0, 600], False),
    (['HTTP_503', 'sucesso'], [0, 600], False),
])
def test_agendamento_em_memoria(cfg, monkeypatch, roteiro, tempos, pendente):
    from tcc_a11y.coleta import orquestrador as o
    monkeypatch.setattr(o, 'trava_coleta', lambda raiz: nullcontext())

    cfg['coleta'].update(repeticoes_censo=1, rodadas_reposicao_max=0)
    item = ItemColeta('censo', '4310207', 0, 0, 'https://ijui.rs.gov.br/',
                      'ijui.rs.gov.br', '', 'ijui', frozenset(), frozenset({'ijui'}))
    monkeypatch.setattr(o, 'conferir_versoes', lambda cfg: {})
    monkeypatch.setattr(o, 'validar_cobertura', lambda cfg: None)
    monkeypatch.setattr(o, 'congelar_portais', lambda fase, raiz: (raiz / 'fixo.csv', 'abc'))
    monkeypatch.setattr(o, 'itens_base', lambda *args: {item.codigo_ibge: item})
    monkeypatch.setattr(o, 'reparar_manifesto', lambda *args: False)
    monkeypatch.setattr(o, 'reconciliar', lambda *args: {})
    monkeypatch.setattr(o, 'carregar_esperadas', lambda: {'executadas': []})
    monkeypatch.setattr(manifesto, 'ler', lambda *args: [])
    relogio = Relogio()
    chamadas = []

    def executar(atual, *args):
        chamadas.append((atual, relogio.agora()))
        resposta = roteiro[len(chamadas) - 1]
        return dict(fase=atual.fase, codigo_ibge=atual.codigo_ibge, rodada=atual.rodada,
                    tentativa=atual.tentativa, id_execucao=atual.id_execucao,
                    status=resposta if resposta in {'sucesso', 'divergente'} else 'falha',
                    codigo_erro='' if resposta in {'sucesso', 'divergente'} else resposta,
                    conta_tentativa=int(resposta not in {'INTERROMPIDA', 'SUSPENSAO'}))

    resultado = o.coletar('censo', cfg, Path('.cache/coleta-em-memoria'), executar,
                          relogio.dormir, relogio.agora)
    assert [tempo for _, tempo in chamadas] == tempos
    assert [atual.tentativa for atual, _ in chamadas] == list(range(1, len(roteiro) + 1))
    assert resultado['pendentes'] == (['4310207'] if pendente else [])


def test_contagem_separa_fase_codigo_e_rodada():
    from tcc_a11y.coleta.orquestrador import contagem_tentativas

    linhas = [dict(fase=fase, codigo_ibge=codigo, rodada=rodada, conta_tentativa=contada)
              for fase, codigo, rodada, contada in [
                  ('piloto', '4310207', '1', '0'), ('piloto', '4310207', 1, 1),
                  ('censo', '4310207', 1, 1), ('piloto', '4300001', 1, 1),
                  ('piloto', '4310207', 2, 1)]]
    assert contagem_tentativas(linhas, 'piloto', '4310207', 1) == (2, 1)


def test_prevenir_suspensao_fora_windows(monkeypatch):
    from tcc_a11y.coleta import orquestrador as o

    monkeypatch.setattr(o.sys, 'platform', 'linux')
    monkeypatch.delattr(ctypes, 'windll', raising=False)
    with o.prevenir_suspensao():
        pass
