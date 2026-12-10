"""Guarda o ID de cada transcrição enviada à AssemblyAI.

Se o app fechar durante a transcrição, reenviar o mesmo arquivo com as mesmas opções
retoma a transcrição já paga em vez de pagar outra. Transcrições concluídas também
são reaproveitadas por alguns dias (a AssemblyAI mantém o resultado no servidor).
"""
import hashlib
import json
import threading
import time
from pathlib import Path

from plataforma.diagnostico import atomic_text

PATH = Path(__file__).resolve().parent / 'workspace' / 'transcricoes_assemblyai.json'
LOCK = threading.Lock()
KEEP_S = 7 * 86400
SAMPLE = 8 * 1024 * 1024


def fingerprint(path, options):
    """Identifica o áudio pelo tamanho, início e fim do arquivo, mais as opções da transcrição.

    Ler o arquivo inteiro custaria segundos em vídeos grandes; as amostras bastam para
    distinguir fontes diferentes, e as opções evitam reaproveitar uma transcrição feita
    com outro idioma, outro número de speakers ou outro trecho do vídeo.
    """
    path = Path(path)
    size = path.stat().st_size
    digest = hashlib.sha256()
    digest.update(str(size).encode())
    with open(path, 'rb') as f:
        digest.update(f.read(SAMPLE))
        if size > SAMPLE:
            f.seek(max(SAMPLE, size - SAMPLE))
            digest.update(f.read(SAMPLE))
    digest.update(json.dumps(options, sort_keys=True, ensure_ascii=False, default=str).encode())
    return digest.hexdigest()


def _read():
    try:
        data = json.loads(PATH.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(data):
    now = time.time()
    data = {k: v for k, v in data.items() if isinstance(v, dict) and now - v.get('criado', now) < KEEP_S}
    atomic_text(PATH, json.dumps(data, ensure_ascii=False, indent=1))


def get(key):
    if not key:
        return None
    with LOCK:
        entry = _read().get(key)
    if not entry or time.time() - entry.get('criado', 0) >= KEEP_S:
        return None
    return entry.get('id')


def remember(key, transcript_id):
    if not key:
        return
    with LOCK:
        data = _read()
        data[key] = {'id': transcript_id, 'criado': time.time()}
        _write(data)


def forget(key):
    if not key:
        return
    with LOCK:
        data = _read()
        if data.pop(key, None) is not None:
            _write(data)
