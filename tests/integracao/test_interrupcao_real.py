from pathlib import Path
import subprocess
import time

import psutil
import pytest

from tcc_a11y import util
from tcc_a11y.coleta import execucao, lighthouse_cli, manifesto, orquestrador


pytestmark = pytest.mark.integracao


def test_interrupcao_real(servidor, tmp_path, cfg, monkeypatch):
    paginas = Path(__file__).parents[1] / 'fixtures/paginas'
    servidor.adicionar('/portal', corpo=(paginas / 'simples.html').read_bytes())
    servidor.adicionar('/trava', corpo=(paginas / 'trava.html').read_bytes())
    cfg['coleta'].update(repeticoes_censo=1, rodadas_reposicao_max=0)
    cfg['coleta']['intervalo_s'] = 0
    codigos = ['4300001', '4310207']
    ordem = orquestrador.ordem_rodada(codigos, cfg['coleta']['semente'], 1)
    portais = [dict(codigo_ibge=codigo, nome='Ijuí',
                    url_coleta=servidor.url_http('/portal' if codigo == ordem[0] else '/trava'),
                    host_esperado=f'localhost:{servidor.http.server_port}',
                    titulo_descoberta='', status_validacao='auto', motivo='')
               for codigo in codigos]
    util.escrever_csv(tmp_path / 'portais.csv', portais, list(portais[0]))
    chamadas = []

    def executar(item, *args):
        chamadas.append(item)
        return execucao.executar_item(item, *args)

    aguardar = lighthouse_cli._aguardar
    interrupcoes = []

    def aguardar_interromper(processo, timeout_s):
        if len(chamadas) == 2:
            inicio = time.monotonic()
            try:
                processo.communicate(timeout=8)
            except subprocess.TimeoutExpired:
                pass
            assert time.monotonic() - inicio >= 8
            interrupcoes.append(processo.pid)
            raise KeyboardInterrupt
        return aguardar(processo, timeout_s)

    with monkeypatch.context() as m:
        m.setattr(lighthouse_cli, '_aguardar', aguardar_interromper)
        with pytest.raises(KeyboardInterrupt):
            orquestrador.coletar('censo', cfg, tmp_path, executar=executar)
    assert len(chamadas) == 2
    interrompido = chamadas[-1]
    trabalho = execucao.pasta_trabalho(tmp_path / 'raw', interrompido)
    assert trabalho.is_dir()
    assert not (trabalho / 'tmp').exists()
    assert not (trabalho / 'processo.json').exists()
    for pid in interrupcoes:
        assert not psutil.pid_exists(pid)
    for processo in psutil.process_iter(['cmdline']):
        try:
            assert not any(str(trabalho).lower() in argumento.lower()
                           for argumento in processo.info['cmdline'] or [])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    # A mesma URL congelada passa a responder normalmente na nova sessão.
    servidor.adicionar('/trava', corpo=(paginas / 'simples.html').read_bytes())
    resultado = orquestrador.coletar('censo', cfg, tmp_path, executar=executar)
    assert resultado['sucesso'] == 2
    assert resultado['abaixo_de_R'] == []
    assert [item.tentativa for item in chamadas if item.codigo_ibge == interrompido.codigo_ibge] == [1, 2]
    linhas = manifesto.ler(tmp_path / 'manifest.csv')
    recuperada, = [linha for linha in linhas if linha['codigo_erro'] == 'INTERROMPIDA']
    assert recuperada['recuperado'] == '1'
    assert recuperada['conta_tentativa'] == '0'
    assert len(linhas) == len({linha['id_execucao'] for linha in linhas}) == 3
    assert not trabalho.exists()
