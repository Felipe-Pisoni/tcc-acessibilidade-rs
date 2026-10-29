from dataclasses import replace
import gzip
import io
import json
from pathlib import Path
from unittest.mock import MagicMock, mock_open

import pytest

from tcc_a11y import util
from tcc_a11y.coleta import execucao, lighthouse_cli, manifesto
from tcc_a11y.coleta.lighthouse_cli import ProcessoResultado


@pytest.fixture
def estado(tmp_path, cfg, monkeypatch):
    lhr = json.loads((Path(__file__).parents[1] / 'fixtures/lhr/valido.json').read_text(encoding='utf-8'))
    item = execucao.ItemColeta('piloto', '4310207', 1, 1, lhr['requestedUrl'],
                              'ijui.rs.gov.br', 'Prefeitura de Ijuí', 'ijui',
                              frozenset({'ijui.rs.gov.br'}), frozenset({'ijui'}))
    raw = tmp_path / 'raw'
    caminho = tmp_path / 'manifest.csv'
    contexto = {'semente_ordem': cfg['coleta']['semente'] + 1,
                'sha256_portais': 'abc', 'esperadas': frozenset({'image-alt'})}
    trabalho = execucao.pasta_trabalho(raw, item)
    artefatos = {'Accessibility': {'version': '4.12.0', 'passes': [{'id': 'image-alt'}]},
                 'ContagemDomAntes': {}, 'ContagemDomDepois': {}}

    def criar(etapa):
        gravar = util.gravar_atomico
        mover = execucao.os.replace
        acrescentar = manifesto.acrescentar

        def rodar(*args):
            (trabalho / 'artefatos').mkdir()
            (trabalho / 'lhr.json').write_text(json.dumps(lhr), encoding='utf-8')
            (trabalho / 'artefatos/artifacts.json').write_text(json.dumps(artefatos), encoding='utf-8')
            if etapa == 2:
                raise KeyboardInterrupt
            return ProcessoResultado(0, '', '', False)

        def gravar_parar(p, dados):
            gravar(p, dados)
            if (etapa, p.name) in {(1, 'inicio.json'), (3, 'processo.json'), (4, 'pacote_axe.json.gz')}:
                raise KeyboardInterrupt

        def mover_parar(origem, destino):
            mover(origem, destino)
            if etapa == 5 and Path(destino).name.endswith('_axe.json.gz'):
                raise KeyboardInterrupt

        def confirmar_parar(*args):
            acrescentar(*args)
            if etapa == 6:
                raise KeyboardInterrupt

        with monkeypatch.context() as m:
            m.setattr(lighthouse_cli, 'rodar', rodar)
            m.setattr(execucao, 'checar_tls', lambda *args: 'valido')
            m.setattr(util, 'gravar_atomico', gravar_parar)
            m.setattr(execucao.os, 'replace', mover_parar)
            m.setattr(manifesto, 'acrescentar', confirmar_parar)
            m.setattr(util, 'timestamp_arquivo', lambda: '20261028T140312Z')
            with pytest.raises(KeyboardInterrupt):
                execucao.executar_item(item, cfg, raw, caminho, contexto)
        return trabalho

    def reconciliar():
        from tcc_a11y.coleta.reconciliacao import reconciliar
        return reconciliar(raw, caminho, item.fase, {item.codigo_ibge: replace(item, rodada=0, tentativa=0)},
                           cfg, contexto)

    return criar, reconciliar, trabalho, caminho, raw, item


@pytest.mark.parametrize('etapa', [1, 2])
def test_reconcilia_etapa_1_2_incompleta(estado, etapa):
    criar, reconciliar, trabalho, caminho, raw, item = estado
    criar(etapa)
    assert reconciliar()['incompletas'] == 1
    linha, = manifesto.ler(caminho)
    assert (linha['status'], linha['codigo_erro'], linha['conta_tentativa'], linha['recuperado']) == (
        'falha', 'INTERROMPIDA', '0', '1')
    assert not trabalho.exists()
    assert list((raw / '_quarentena/piloto/4310207').rglob('inicio.json'))


def _registravel(estado, etapa):
    criar, reconciliar, trabalho, caminho, raw, item = estado
    criar(etapa)
    assert reconciliar()['recuperadas'] == 1
    linha, = manifesto.ler(caminho)
    assert linha['status'] == 'sucesso'
    assert linha['recuperado'] == '1'
    assert linha['sha256_json'] == util.sha256_arquivo(raw.parent / linha['arquivo_json'])
    assert linha['sha256_axe'] == util.sha256_arquivo(raw.parent / linha['arquivo_axe'])
    assert not trabalho.exists()
    return linha


def test_reconcilia_etapa_3_remonta_pacote(estado):
    _registravel(estado, 3)


def test_reconcilia_excecao_vira_corrompida(estado, monkeypatch):
    from tcc_a11y.coleta import reconciliacao
    criar, reconciliar, trabalho, caminho, raw, _ = estado
    criar(3)
    def falhar(*args):
        raise RuntimeError("erro injetado")
    monkeypatch.setattr(reconciliacao, "montar_pacote", falhar)
    assert reconciliar()["corrompidas"] == 1
    linha, = manifesto.ler(caminho)
    assert (linha["codigo_erro"], linha["conta_tentativa"], linha["recuperado"]) == ("CORROMPIDA", "0", "1")
    assert "RuntimeError: erro injetado" in linha["mensagem_erro"]
    assert not trabalho.exists()
    assert list((raw / "_quarentena").rglob("inicio.json"))


def test_reconcilia_etapa_4_registravel(estado):
    _registravel(estado, 4)


def test_reconcilia_etapa_5_registravel(estado):
    _registravel(estado, 5)


def test_reconcilia_etapa_6_so_limpa(estado):
    criar, reconciliar, trabalho, caminho, *_ = estado
    criar(6)
    # A confirmação prevalece mesmo sobre sobras corrompidas.
    (trabalho / 'inicio.json').write_text('{', encoding='utf-8')
    assert reconciliar()['limpas'] == 1
    assert len(manifesto.ler(caminho)) == 1
    assert not trabalho.exists()


def _alterar_processo(trabalho, **alteracoes):
    caminho = trabalho / 'processo.json'
    dados = json.loads(caminho.read_text(encoding='utf-8'))
    dados.update(alteracoes)
    caminho.write_text(json.dumps(dados), encoding='utf-8')


def test_reconcilia_timeout_sem_lhr(estado):
    criar, reconciliar, trabalho, caminho, *_ = estado
    criar(3)
    (trabalho / 'lhr.json').unlink()
    _alterar_processo(trabalho, returncode=None, expirou=True)
    assert reconciliar()['recuperadas'] == 1
    linha, = manifesto.ler(caminho)
    assert (linha['codigo_erro'], linha['conta_tentativa']) == ('TIMEOUT', '1')


def test_reconcilia_lhr_com_pacote_invalido(estado):
    criar, reconciliar, trabalho, caminho, *_ = estado
    criar(4)
    (trabalho / 'pacote_axe.json.gz').write_bytes(gzip.compress(b'{}'))
    assert reconciliar()['recuperadas'] == 1
    assert manifesto.ler(caminho)[0]['codigo_erro'] == 'PACOTE_INVALIDO'


def test_reconcilia_rc0_sem_lhr_corrompida(estado):
    criar, reconciliar, trabalho, caminho, *_ = estado
    criar(3)
    (trabalho / 'lhr.json').unlink()
    assert reconciliar()['corrompidas'] == 1
    assert manifesto.ler(caminho)[0]['codigo_erro'] == 'CORROMPIDA'


def test_reconcilia_url_normalizada(estado):
    criar, reconciliar, trabalho, caminho, *_ = estado
    criar(3)
    inicio = json.loads((trabalho / 'inicio.json').read_text(encoding='utf-8'))
    inicio['url'] = 'HTTPS://IJUI.RS.GOV.BR:443'
    (trabalho / 'inicio.json').write_text(json.dumps(inicio), encoding='utf-8')
    assert reconciliar()['recuperadas'] == 1
    assert manifesto.ler(caminho)[0]['status'] == 'sucesso'


def test_reconcilia_returncode_nao_presumido(estado):
    criar, reconciliar, trabalho, caminho, *_ = estado
    criar(3)
    _alterar_processo(trabalho, returncode=1)
    assert reconciliar()['recuperadas'] == 1
    linha, = manifesto.ler(caminho)
    assert (linha['status'], linha['codigo_erro']) == ('falha', 'EXIT_1')


@pytest.mark.parametrize('arquivo', ['lhr.json', 'inicio.json', 'processo.json', 'pacote_axe.json.gz'])
def test_lhr_corrompido(estado, arquivo):
    criar, reconciliar, trabalho, caminho, raw, item = estado
    criar(4)
    (trabalho / arquivo).write_bytes(b'{')
    assert reconciliar()['corrompidas'] == 1
    linha, = manifesto.ler(caminho)
    assert (linha['codigo_erro'], linha['conta_tentativa']) == ('CORROMPIDA', '0')
    assert not trabalho.exists()
    assert list((raw / '_quarentena/piloto/4310207').rglob(arquivo))


def test_url_nao_confere(estado):
    criar, reconciliar, trabalho, caminho, *_ = estado
    criar(3)
    lhr = json.loads((trabalho / 'lhr.json').read_text(encoding='utf-8'))
    lhr['requestedUrl'] = 'https://outro.rs.gov.br/'
    (trabalho / 'lhr.json').write_text(json.dumps(lhr), encoding='utf-8')
    assert reconciliar()['corrompidas'] == 1
    assert manifesto.ler(caminho)[0]['codigo_erro'] == 'CORROMPIDA'


def test_orfa_quarentena(estado):
    _, reconciliar, _, caminho, raw, item = estado
    final, _ = execucao.nomes_finais(raw, item, '20261028T140312Z')
    final.parent.mkdir(parents=True)
    final.write_text('{}', encoding='utf-8')
    assert reconciliar()['orfas'] == 1
    assert not caminho.exists()
    assert not final.exists()
    assert list((raw / '_quarentena/piloto/4310207').rglob(final.name))


def test_sem_id_duplicado_apos_tudo(estado):
    criar, reconciliar, _, caminho, *_ = estado
    criar(5)
    reconciliar()
    assert reconciliar() == dict(recuperadas=0, incompletas=0, corrompidas=0, limpas=0, orfas=0)
    linhas = manifesto.ler(caminho)
    assert len(linhas) == len({linha['id_execucao'] for linha in linhas}) == 1


def test_manifesto_sem_terminador_recebe_quebra(tmp_path):
    from tcc_a11y.coleta.reconciliacao import reparar_manifesto
    caminho = tmp_path / 'manifest.csv'
    caminho.write_bytes(b'a,b\r\n1,2')
    assert reparar_manifesto(caminho)
    assert caminho.read_bytes() == b'a,b\r\n1,2\n'
    assert not reparar_manifesto(caminho)
    log = (tmp_path / 'manifest_reparos.log').read_text(encoding='utf-8')
    assert 'Z' in log and len(log.splitlines()) == 1


@pytest.mark.parametrize("campo,valor", [("recuperado", ""), ("conta_tentativa", ""), ("recuperado", "2")])
def test_manifesto_ultimo_campo_vazio(tmp_path, campo, valor):
    from tcc_a11y.coleta.reconciliacao import reparar_manifesto
    caminho = tmp_path / "manifest.csv"
    colunas = ["id_execucao", "recuperado", "conta_tentativa"]
    completas = dict(id_execucao="primeira", recuperado="0", conta_tentativa="1")
    incompleta = dict(completas, id_execucao="segunda")
    incompleta[campo] = valor
    util.escrever_csv(caminho, [completas, incompleta], colunas)
    assert reparar_manifesto(caminho)
    assert util.ler_csv(caminho) == [completas]


def test_reconcilia_encerra_processos_antes_de_ler(estado, monkeypatch):
    from tcc_a11y.coleta import reconciliacao as r
    criar, reconciliar, trabalho, *_ = estado
    criar(3)
    eventos = []
    ler = r._ler_objeto
    def ler_depois(caminho):
        assert eventos == [str(trabalho.resolve())]
        return ler(caminho)
    monkeypatch.setattr(lighthouse_cli, "_matar_processos_temporarios", eventos.append)
    monkeypatch.setattr(r, "_ler_objeto", ler_depois)
    assert reconciliar()["recuperadas"] == 1


def test_reconcilia_limpeza_confirmada_e_aviso(estado, monkeypatch, capsys):
    from tcc_a11y.coleta import reconciliacao as r
    criar, reconciliar, _, caminho, *_ = estado
    criar(6)
    monkeypatch.setattr(r, "apagar_com_retentativas", lambda *args: False)
    assert reconciliar()["limpas"] == 1
    assert len(manifesto.ler(caminho)) == 1
    assert "Aviso" in capsys.readouterr().err


def test_quarentena_falha_sem_id_duplicado(estado, monkeypatch, capsys):
    from tcc_a11y.coleta import reconciliacao

    criar, reconciliar, trabalho, caminho, *_ = estado
    criar(1)
    original = reconciliacao._quarentena

    def ocupada(*args):
        raise PermissionError("ocupado")

    monkeypatch.setattr(reconciliacao, "_quarentena", ocupada)
    totais = reconciliar()
    assert totais["incompletas"] == 1
    assert totais["corrompidas"] == 0
    linha, = manifesto.ler(caminho)
    assert linha["codigo_erro"] == "INTERROMPIDA"
    assert "Aviso" in capsys.readouterr().err
    monkeypatch.setattr(reconciliacao, "_quarentena", original)
    assert reconciliar()["limpas"] == 1
    assert len(manifesto.ler(caminho)) == 1
    assert not trabalho.exists()


def test_excecao_depois_da_linha_sem_duplicar(estado, monkeypatch, capsys):
    from tcc_a11y.coleta import reconciliacao

    criar, reconciliar, _, caminho, raw, _ = estado
    criar(5)

    def falhar(*args):
        raise RuntimeError("erro depois da linha")

    monkeypatch.setattr(reconciliacao, "_apagar", falhar)
    reconciliar()
    linha, = manifesto.ler(caminho)
    assert linha["status"] == "sucesso"
    arquivo = raw.parent / linha["arquivo_json"]
    assert arquivo.exists()
    assert util.sha256_arquivo(arquivo) == linha["sha256_json"]
    assert "erro depois da linha" in capsys.readouterr().err


def test_manifesto_mensagem_com_quebra_preservada(tmp_path):
    from tcc_a11y.coleta.reconciliacao import reparar_manifesto
    caminho = tmp_path / 'manifest.csv'
    dados = b'a,mensagem_erro\r\n1,"linha 1\nlinha 2"\r\n'
    caminho.write_bytes(dados)
    assert not reparar_manifesto(caminho)
    assert caminho.read_bytes() == dados


@pytest.mark.parametrize('fim', [b'2', b'2,"aspas\nabertas', b'2,"a,b'])
def test_manifesto_linha_truncada_reparada(tmp_path, fim):
    from tcc_a11y.coleta.reconciliacao import reparar_manifesto
    caminho = tmp_path / 'manifest.csv'
    dados = b'a,b\r\n1,"mensagem\ncompleta"\r\n'
    caminho.write_bytes(dados + fim)
    assert reparar_manifesto(caminho)
    assert caminho.read_bytes() == dados
    assert not reparar_manifesto(caminho)


@pytest.mark.parametrize('fim', [b'3,"Iju\xc3', b'3,Iju\xc3'])
def test_manifesto_cortado_no_meio_de_caractere(tmp_path, fim):
    from tcc_a11y.coleta.reconciliacao import reparar_manifesto

    caminho = tmp_path / 'manifest.csv'
    completos = 'a,b\r\n1,"Ijuí\nregistro completo"\r\n'.encode('utf-8')
    caminho.write_bytes(completos + fim)
    assert reparar_manifesto(caminho)
    assert caminho.read_bytes() == completos
    assert caminho.read_bytes().decode('utf-8') == completos.decode('utf-8')
    log = (tmp_path / 'manifest_reparos.log').read_text(encoding='utf-8')
    assert 'removido' in log and 'Z' in log
    assert len(log.splitlines()) == 1
    assert not reparar_manifesto(caminho)


@pytest.mark.parametrize('fim', [b'3,"Iju\xc3', b'3,Iju\xc3'])
def test_manifesto_utf8_cortado_em_memoria(monkeypatch, fim):
    from tcc_a11y.coleta import reconciliacao as r

    completos = 'a,b\r\n1,"Ijuí\nregistro completo"\r\n'.encode('utf-8')
    dados = completos + fim
    caminho = MagicMock(spec=Path)
    caminho.exists.return_value = True
    caminho.stat.return_value.st_size = len(dados)
    caminho.read_bytes.return_value = dados
    caminho.open.side_effect = lambda **opcoes: io.StringIO(
        dados.decode(opcoes['encoding'], errors=opcoes.get('errors', 'strict')), newline='')
    log = mock_open()
    caminho.parent.__truediv__.return_value.open = log
    gravados = []
    monkeypatch.setattr(util, 'gravar_atomico', lambda alvo, conteudo: gravados.append((alvo, conteudo)))
    monkeypatch.setattr(r.os, 'fsync', lambda *args: None)
    assert r.reparar_manifesto(caminho)
    assert gravados == [(caminho, completos)]
    mensagem = log().write.call_args.args[0]
    assert 'removido' in mensagem and 'Z' in mensagem
