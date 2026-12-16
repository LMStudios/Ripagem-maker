"""Quantos processos e threads a leitura de texto (OCR) usa, e execução paralela com progresso.

A detecção de texto ocupa quase todo o tempo da busca visual e escala com as threads do
onnxruntime sem gastar mais memória (o modelo é carregado uma vez por processo). Cada processo
extra custa a memória de uma cópia do modelo, por isso o número de processos depende da memória
livre. Tarefas em segundo plano rodam com prioridade baixa e deixam um núcleo para a interface
e para o Premiere.
"""
import os
import subprocess
import sys
import threading
import time

PROCESS_MB = 700        # modelos do OCR, quadros e ffmpeg de um processo de leitura (medido: ~350–450 MB)
RESERVE_MB = 2048       # memória deixada livre para o sistema, o app e o Premiere
MAX_PROCESSES = 4
MAX_PROCESSES_WINDOWS = 2
MAX_THREADS = 8           # acima disso a detecção quase não acelera e as threads ociosas giram à toa


def available_mb():
    """Memória física disponível em MB, ou None quando o sistema não informa."""
    try:
        if sys.platform == 'win32':
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong),
                            ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                            ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                            ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong),
                            ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
            status = Status()
            status.dwLength = ctypes.sizeof(Status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return status.ullAvailPhys // (1024 * 1024)
            return None
        if sys.platform.startswith('linux'):
            with open('/proc/meminfo', encoding='ascii') as fp:
                for line in fp:
                    if line.startswith('MemAvailable:'):
                        return int(line.split()[1]) // 1024
    except (OSError, ValueError, AttributeError):
        return None
    return None  # macOS: o sistema comprime e libera memória sob demanda; vale o limite de processos


def budget(tasks, background=False):
    """(processos, threads por processo) para `tasks` partes independentes de trabalho."""
    cores = os.cpu_count() or 2
    usable = max(1, cores - (1 if background and cores > 2 else 0))
    limit = MAX_PROCESSES_WINDOWS if sys.platform == 'win32' else MAX_PROCESSES
    free = available_mb()
    if free is not None:
        limit = min(limit, max(1, (free - RESERVE_MB) // PROCESS_MB))
    try:
        from . import acelerador_ocr
        # A placa de vídeo é uma só: mais processos só disputariam por ela. No Mac a leitura em paralelo
        # fica na CPU (acelerador_ocr.args), que leu 10 minutos em ~80 s contra ~113 s do CoreML com 2 processos.
        if acelerador_ocr.active() and acelerador_ocr.active() != 'coreml':
            limit = min(limit, 2)
    except (ImportError, OSError, ValueError):
        pass
    processes = max(1, min(limit, usable // 2, max(1, tasks)))
    return processes, max(1, min(MAX_THREADS, usable // processes))


def spread(items, count):
    """Divide intercalando, para que cada processo receba trechos de todo o vídeo."""
    count = max(1, min(count, len(items)))
    return [items[i::count] for i in range(count)]


def creationflags(background):
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    if background:
        flags |= getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)
    return flags


def spawn(command, background=False, **options):
    proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8',
                            errors='replace', creationflags=creationflags(background), **options)
    if background and hasattr(os, 'setpriority'):
        try:
            os.setpriority(os.PRIO_PROCESS, proc.pid, 10)
        except OSError:
            pass
    return proc


def run_many(job, commands, total, marker, label, phase, span, background=False, unit='', poll=.25, kind='deteccao'):
    """Roda os processos ao mesmo tempo, soma o progresso das linhas `marker` e respeita o cancelamento."""
    from . import ml_core as M
    if not commands:
        return 0
    procs, threads, errors, done = [], [], [], []
    lock = threading.Lock()

    def follow(proc):
        for line in proc.stdout:
            if line.startswith(marker):
                with lock:
                    done.append(line)

    def drain(proc, tail):
        for line in proc.stderr:
            tail.append(line)
            if len(tail) > 40:
                del tail[0]
        if proc.wait() != 0:
            with lock:
                errors.append(M.process_error(''.join(tail), proc.returncode))

    try:
        for command in commands:
            proc = spawn(command, background)
            procs.append(proc)
            for target, args in ((follow, (proc,)), (drain, (proc, []))):
                thread = threading.Thread(target=target, args=args, daemon=True)
                thread.start()
                threads.append(thread)
        count = len(procs)
        while any(p.poll() is None for p in procs):
            if job.cancel or getattr(job, 'ceder', False):
                raise M.Cancelled()
            with lock:
                finished, failed = len(done), bool(errors)
            if failed:
                break  # um processo falhou: os outros não completariam o resultado
            job.pct = span[0] + span[1] * min(1, finished / max(1, total))
            job.step = f'{label} · {finished} de {total}{unit}' + (f' · {count} processos' if count > 1 else '')
            job.progress = {'tipo': kind, 'fase': phase, 'processadas': finished, 'total': total, 'indeterminado': False}
            time.sleep(poll)
        for proc in procs:
            if proc.poll() is None and errors:
                proc.kill()
        for thread in threads:
            thread.join(timeout=5)
        if errors:
            raise RuntimeError(errors[0].replace('do motor de transcrição', 'da leitura de texto'))
        return len(done)
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
        for thread in threads:
            thread.join(timeout=3)
        for proc in procs:
            for stream in (proc.stdout, proc.stderr):
                if stream:
                    stream.close()
