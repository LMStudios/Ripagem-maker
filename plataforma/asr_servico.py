"""Transcrição local com o modelo carregado uma vez só.

O asr_worker roda em modo serviço (--serve) e fica aberto entre transcrições, então a segunda
transcrição em diante não espera o Whisper carregar de novo. Regras:
- Uma transcrição por vez no processo compartilhado; se ele estiver ocupado, a outra roda num
  processo próprio, como antes, sem fila extra.
- Cancelar encerra o processo (o próximo pedido abre outro); um erro dentro da transcrição não
  derruba o serviço.
- Sem uso por IDLE_S segundos (IDLE_LIGHT_S no modo leve), o processo fecha para devolver a memória.
- RIPAGEM_ASR_PERSISTENTE=0 volta ao processo por transcrição.
"""
import atexit
import json
import os
import subprocess
import threading
import time
from collections import deque

from . import ml_core as M

IDLE_S = 600
IDLE_LIGHT_S = 180  # no modo leve a memória do modelo volta antes para os outros programas
_LOCK = threading.Lock()   # quem está usando o processo compartilhado
_STATE = threading.Lock()  # protege _proc e _last
_proc = None
_errors = deque(maxlen=80)
_last = 0.0
_watcher = None
_drain = None
_started_env = None  # RIPAGEM_ASR_GPU com que o processo compartilhado abriu


def _gpu_env():
    return (os.environ.get('RIPAGEM_ASR_GPU'), os.environ.get('RIPAGEM_CUDA_DIR'))


def enabled():
    return os.environ.get('RIPAGEM_ASR_PERSISTENTE', '1') != '0'


def _command():
    return [M.PY, str(M.BASE / 'asr_worker.py'), '--serve']


def _start():
    global _proc, _drain, _started_env
    _errors.clear()
    _started_env = _gpu_env()
    proc = subprocess.Popen(_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding='utf-8', errors='replace', bufsize=1,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    def drain():
        for line in proc.stderr:
            _errors.append(line[-4000:])
    _drain = threading.Thread(target=drain, name='asr-servico-stderr', daemon=True)
    _drain.start()
    _proc = proc
    _watch()
    return proc


def _alive():
    return _proc is not None and _proc.poll() is None


def stop():
    """Fecha o processo compartilhado (o próximo pedido abre outro)."""
    global _proc
    with _STATE:
        proc, _proc = _proc, None
    if proc is None:
        return
    try:
        proc.stdin.close()  # o serviço termina sozinho ao ver o stdin fechado
        proc.wait(timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        proc.kill()
        proc.wait()
    finally:
        for stream in (proc.stdout, proc.stderr):
            try:
                stream.close()
            except OSError:
                pass


def _watch():
    global _watcher
    if _watcher and _watcher.is_alive():
        return

    def loop():
        while _proc is not None:
            time.sleep(30)
            _close_if_idle()
    _watcher = threading.Thread(target=loop, name='asr-servico-ocioso', daemon=True)
    _watcher.start()


def _idle_limit():
    from . import recursos_leitura as RL
    return min(IDLE_S, IDLE_LIGHT_S) if RL.light() else IDLE_S


def _close_if_idle():
    """Fecha o processo parado há mais do que o limite, nunca no meio de uma transcrição."""
    limit = _idle_limit()
    if _alive() and time.monotonic() - _last > limit and _LOCK.acquire(blocking=False):
        try:
            if time.monotonic() - _last > limit:
                stop()
                return True
        finally:
            _LOCK.release()
    return False


atexit.register(stop)


def stop_if_idle():
    """Fecha o processo compartilhado só se nenhuma transcrição estiver usando. Devolve se fechou."""
    if not _LOCK.acquire(blocking=False):
        return False
    try:
        stop()
        return True
    finally:
        _LOCK.release()


def run(job, wav, out, engine='mlx', lang='auto', cuts=(), on_line=None):
    """Transcreve wav para out (JSON do asr_worker), repassando PROGRESS/STEP a on_line."""
    cuts = [float(c) for c in cuts]
    from . import transcricao_gpu
    transcricao_gpu.apply_env()  # placa NVIDIA ligada ou não em Ajustes; os processos novos herdam
    if not enabled() or not _LOCK.acquire(blocking=False):
        M.run_proc(job, [M.PY, str(M.BASE / 'asr_worker.py'), str(wav), str(out), '--engine', engine,
                         '--lang', lang, '--cuts', ','.join(map(str, cuts))], on_line)
        return
    global _last
    try:
        if _alive() and _started_env != _gpu_env():
            stop()  # a placa de vídeo foi ligada ou desligada em Ajustes: abre com a escolha nova
        with _STATE:
            proc = _proc if _alive() else _start()
        job.proc = proc
        if job.cancel:
            raise M.Cancelled()
        try:
            proc.stdin.write(json.dumps({'wav': str(wav), 'out': str(out), 'engine': engine, 'lang': lang, 'cuts': cuts}) + '\n')
            proc.stdin.flush()
        except OSError:
            stop()
            raise RuntimeError(M.process_error(''.join(_errors), proc.poll()))
        for line in proc.stdout:
            line = line.rstrip('\n')
            if job.cancel:
                stop()
                raise M.Cancelled()
            if line.startswith('DONE '):
                return
            if line.startswith('ERROR '):
                if hasattr(job, 'log'):
                    job.log.append(line)
                raise RuntimeError(line[6:] or 'Falha na transcrição local.')
            if on_line:
                on_line(line)
        # stdout fechou sem DONE: o processo caiu (memória, motor ausente) ou foi cancelado.
        code = proc.wait()
        if _drain:
            _drain.join(timeout=2)
        err = ''.join(_errors)
        stop()
        if job.cancel:
            raise M.Cancelled()
        if hasattr(job, 'log'):
            job.log.extend(err.splitlines()[-16:])
        raise RuntimeError(M.process_error(err, code))
    finally:
        _last = time.monotonic()
        job.proc = None
        _LOCK.release()
