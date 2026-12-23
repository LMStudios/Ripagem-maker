"""Dados do computador sem dependências extras: memória, núcleos, sistema.

Usado para dimensionar a análise visual (principalmente no Windows) e no relatório de uso.
Nada aqui identifica a pessoa: não há nome de usuário, nome do computador nem caminhos.
"""
import ctypes
import os
import platform
import subprocess
import sys

GB = 1024 ** 3


def _windows_memory():
    class Status(ctypes.Structure):
        _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong),
                    ('ullTotalPhys', ctypes.c_ulonglong), ('ullAvailPhys', ctypes.c_ulonglong),
                    ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                    ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong),
                    ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
    status = Status()
    status.dwLength = ctypes.sizeof(Status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None, None
    return status.ullTotalPhys / GB, status.ullAvailPhys / GB


def _mac_memory():
    total = available = None
    try:
        total = int(subprocess.run(['sysctl', '-n', 'hw.memsize'], capture_output=True, text=True, timeout=3).stdout) / GB
        stats = subprocess.run(['vm_stat'], capture_output=True, text=True, timeout=3).stdout
        page = 16384 if 'page size of 16384' in stats else 4096
        pages = 0
        for line in stats.splitlines():
            if line.startswith(('Pages free', 'Pages inactive', 'Pages speculative', 'Pages purgeable')):
                pages += int(line.split(':')[1].strip().rstrip('.'))
        available = pages * page / GB
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return total, available


def _linux_memory():
    try:
        info = dict(line.split(':', 1) for line in open('/proc/meminfo', encoding='utf-8'))
        read = lambda key: int(info[key].split()[0]) * 1024 / GB
        return read('MemTotal'), read('MemAvailable')
    except (OSError, KeyError, ValueError):
        return None, None


def memory():
    """(total_gb, livre_gb); None quando não é possível medir."""
    try:
        if sys.platform == 'win32':
            return _windows_memory()
        if sys.platform == 'darwin':
            return _mac_memory()
        return _linux_memory()
    except Exception:  # noqa: BLE001 - medir nunca pode derrubar a análise
        return None, None


def cores():
    return os.cpu_count() or 2


def system_name():
    return {'Darwin': 'macOS', 'Windows': 'Windows', 'Linux': 'Linux'}.get(platform.system(), 'Outro')


def card():
    """Quem lê a imagem neste computador: a placa de vídeo ou o processador, e por quê."""
    try:
        from . import sessao_leve
        found = sessao_leve.situation()
    except Exception:  # noqa: BLE001
        return None
    if not found:
        return None
    if found['placa']:
        return 'placa de vídeo' + (f' ({str(found["vezes"]).replace(".", ",")}x)' if found.get('vezes') else '')
    return ('processador: ' + found['motivo'])[:160]


def profile():
    """Resumo do computador para o relatório de uso."""
    total, available = memory()
    return {
        'sistema': system_name(),
        'versao_sistema': platform.release()[:40],
        'arquitetura': platform.machine()[:20],
        'leitura_placa': card(),
        'nucleos': cores(),
        'memoria_gb': round(total, 1) if total else None,
        'memoria_livre_gb': round(available, 1) if available else None,
        'processador': (platform.processor() or '')[:80],
    }


# Memória que cada processo de leitura (RapidOCR + quadros) costuma ocupar no pico.
OCR_WORKER_GB = 1.1
RESERVED_GB = 2.5


def ocr_plan(background=False):
    """Quantos processos de leitura e quantos núcleos por processo.

    Antes da 3.16.29 o Windows usava sempre 1 processo com 1 núcleo, para evitar falta de memória.
    Agora o número de processos acompanha a memória livre, e o Windows só cai para 1 quando ela é pouca."""
    count = max(1, min(4, cores() // 2))
    if sys.platform == 'win32':
        # No macOS a memória "livre" exclui o cache comprimido e subestima o espaço real; lá o limite antigo funciona.
        _, available = memory()
        count = 1 if available is None else max(1, min(count, int((available - RESERVED_GB) // OCR_WORKER_GB)))
    if background:
        count = min(count, 2)
    threads = max(1, min(4, cores() // count))
    if sys.platform == 'win32':
        threads = min(threads, 2)
    if background:
        threads = 1
    return count, threads
