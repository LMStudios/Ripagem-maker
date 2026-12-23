"""Leitura de texto com a placa de vídeo (CoreML no Mac, DirectML no Windows), só depois de verificada.

A opção começa desligada (no Windows, o app faz o teste sozinho uma vez). Ao ativar, o app lê os mesmos quadros de teste com a CPU e com a GPU:
só liga se a GPU estiver de fato em uso, os textos e as caixas forem iguais e a leitura ficar mais
rápida. Qualquer falha mantém a CPU. Sem a GPU disponível, o RapidOCR também volta para a CPU.
"""
import json
import subprocess
import sys
import time

from . import armazenamento as S, ml_core as M, recursos_leitura as RL, sessao_leve as SL

KEY = 'acelerador_ocr'
FASTER = .85      # a GPU precisa ler em até 85% do tempo da CPU para valer a pena


def kind():
    if sys.platform == 'darwin':
        return 'coreml'
    if sys.platform == 'win32':
        return 'dml'
    return None


def settings():
    return dict(S.read().get(KEY) or {})


def active():
    value = settings()
    return kind() if value.get('ativo') and value.get('tipo') == kind() else None


PARALLEL_CPU = 2  # com mais processos que isto, a CPU em paralelo lê mais rápido que o CoreML (medido em 10 min de vídeo: ~80 s contra ~113 s)


def args(processes=1):
    """Argumentos dos processos de leitura: vazio quando a CPU é usada."""
    accelerator = active()
    if accelerator == 'coreml' and (SL.supported() or processes > PARALLEL_CPU):  # `sessao_leve` já usa a placa, e melhor
        return []
    if turned_off():
        return ['--acelerador', 'cpu']
    return ['--acelerador', accelerator] if accelerator else []


def turned_off():
    """Windows: o editor desligou a placa em Ajustes (diferente de o teste não ter aprovado)."""
    value = settings()
    return kind() == 'dml' and value.get('ativo') is False and bool(value.get('desligado') or not (value.get('verificacao') or {}).get('motivo'))


def status():
    value = settings()
    return {'tipo': kind(), 'ativo': bool(active()), 'verificacao': value.get('verificacao'), 'automatica': SL.supported(),
            'leitura': SL.situation() if kind() == 'dml' and not turned_off() else {}}


def _save(value):
    with S.LOCK:
        cfg = S.read()
        cfg[KEY] = value
        S.CONFIG.parent.mkdir(parents=True, exist_ok=True)
        tmp = S.CONFIG.with_suffix('.tmp')
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
        tmp.replace(S.CONFIG)


def check():
    accelerator = kind()
    if not accelerator:
        raise ValueError('A leitura com a placa de vídeo está disponível só no Mac e no Windows.')
    threads = RL.budget(1)[1]
    command = [M.PY, str(M.BASE / 'ocr_worker.py'), 'verificar-acelerador', '--acelerador', accelerator, '--threads', str(threads)]
    try:
        done = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired:
        raise ValueError('A verificação demorou demais. A leitura continua na CPU.') from None
    if done.returncode:
        raise ValueError(M.process_error(done.stderr, done.returncode))
    lines = [line for line in done.stdout.splitlines() if line.startswith('{')]
    if not lines:
        raise ValueError('A verificação não devolveu resultado. A leitura continua na CPU.')
    return json.loads(lines[-1])


def verdict(result):
    """Motivo para não ligar, ou '' quando a GPU pode ser usada."""
    if not result.get('disponivel'):
        return 'A placa de vídeo não está disponível para a leitura neste computador.'
    if not result.get('igual'):
        return 'A leitura com a placa de vídeo saiu diferente da leitura na CPU (' + ', '.join(result.get('diferencas') or ['?']) + ').'
    if not result.get('acelerado_s') or result['acelerado_s'] > FASTER * result.get('cpu_s', 0):
        return 'A placa de vídeo não ficou mais rápida que a CPU neste computador.'
    return ''


def auto_check_once():
    """Windows: testa a placa de vídeo sozinho, uma vez, em segundo plano. Só liga se a leitura sair igual e mais rápida;
    o resultado fica guardado (ligado ou o motivo de não ligar) e o editor pode mudar em Ajustes."""
    if kind() != 'dml' or KEY in S.read():
        return None
    def run(job):
        job.step = 'Testando a leitura da imagem com a placa de vídeo'
        try:
            return enable(True)
        except ValueError as error:
            _save({'ativo': False, 'tipo': kind(), 'verificacao': {'motivo': str(error)[:300], 'verificado_em': time.strftime('%Y-%m-%d %H:%M')}})
            return status()
    return M.submit('acelerador_ocr', 'Testando a placa de vídeo', run, 'componentes', dedupe_key='acelerador_ocr')


def enable(on):
    if not on:
        _save(settings() | {'ativo': False, 'desligado': True})
        return status()
    result = check()
    reason = verdict(result)
    result.update(motivo=reason, verificado_em=time.strftime('%Y-%m-%d %H:%M'))
    _save({'ativo': not reason, 'tipo': kind(), 'verificacao': result})
    return status()
