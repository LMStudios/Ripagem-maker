"""Trilha contínua: a música de fundo segue por baixo das falas novas.

Hoje o trecho trocado zera o áudio original inteiro, com voz e música juntas, e a música "cai" a cada fala nova.
Aqui o app separa a música só na janela de cada troca (25% maior que a frase original, para caber a fala nova
mais longa), em segundo plano, com um modelo de separação que roda no próprio computador (onnxruntime).

Nada piora: se o modelo não estiver pronto, se a janela não tiver música ou se a transcrição local ainda ouvir
palavras da fala antiga na música separada, aquela troca fica como hoje. A música vai numa trilha de áudio
própria no XML (o editor baixa ou desliga) e entra misturada no áudio da montagem.
"""
import collections
import hashlib
import json
import os
import re
import struct
import threading
from pathlib import Path

from . import ml_core as M, trocas as T

VERSION = 'trilha-1'
MODEL_NAME = 'UVR-MDX-NET-Inst_HQ_3.onnx'
MODEL_URL = 'https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/' + MODEL_NAME
MODEL_SHA256 = '317554b07fe1ea5279a77f2b1520a41ea4b93432560c4ffd08792c30fddf9adc'
RATE = 44100
N_FFT, HOP, DIM_F, DIM_T = 6144, 1024, 3072, 256
MARGIN = .25          # janela 25% maior que a frase original
CONTEXT_S = 1.0       # contexto antes e depois, só para o modelo; não entra na trilha
SILENT_DB = -45.0     # abaixo disso não há música para manter
FADE_S = .04
_LOCK = threading.RLock()
_SESSION = {}
_PROJECTS = {}
_STATUS_TEXT = {
    'ok': 'Música mantida por baixo da fala nova.',
    'sem_musica': 'Sem música neste trecho.',
    'voz_antiga': 'A música separada ainda tinha a fala antiga: trecho mantido como antes.',
    'sem_conferencia': 'Não foi possível conferir a música separada: trecho mantido como antes.',
    'erro': 'A separação falhou neste trecho: mantido como antes.',
}


# ------------------------------------------------------------------ modelo
def model_path():
    return M.WS / 'componentes' / 'separacao' / MODEL_NAME


def fetch_model(target, url, sha256, step, wrong, job=None):
    """Baixa um modelo uma vez e confere o arquivo. Sem rede, levanta erro e nada muda."""
    if target.is_file():
        return target
    import requests
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix('.part')
    digest = hashlib.sha256()
    if job is not None:
        job.step = step
    with requests.get(url, stream=True, timeout=60) as response:
        response.raise_for_status()
        with open(part, 'wb') as handle:
            for chunk in response.iter_content(1 << 20):
                if job is not None and job.cancel:
                    raise M.Cancelled()
                digest.update(chunk)
                handle.write(chunk)
    if digest.hexdigest() != sha256:
        part.unlink(missing_ok=True)
        raise ValueError(wrong)
    part.replace(target)
    return target


def ensure_model(job=None):
    """Separador de música (cerca de 67 MB)."""
    return fetch_model(model_path(), MODEL_URL, MODEL_SHA256, 'Baixando o separador de música (uma vez)',
                       'O separador de música baixado não confere.', job)


def _session():
    with _LOCK:
        if 'model' not in _SESSION:
            import onnxruntime as ort
            from . import recursos_leitura as RL, sessao_leve as SL
            path = str(ensure_model())
            session = ort.InferenceSession(path, SL.options(RL.threads()), providers=['CPUExecutionProvider'])
            _SESSION['model'] = SL.Session(session, path, after=1) if SL.supported() else session
        return _SESSION['model']


class Apart:
    """Separador num processo próprio (trilha_worker.py), aberto no primeiro trecho e fechado por `close`."""

    def __init__(self):
        self._proc = self._tail = None

    def _open(self, without_gpu):
        import subprocess
        from . import recursos_leitura as RL
        env = dict(RL.environment() or os.environ)
        if without_gpu:
            env['RIPAGEM_SEM_PLACA'] = '1'
        proc = subprocess.Popen([M.PY, str(M.BASE / 'trilha_worker.py')], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=env, creationflags=RL.creationflags(RL.quieter(True)))
        RL.lower_priority(proc.pid)
        tail = self._tail = collections.deque(maxlen=20)

        def drain():
            for line in proc.stderr:
                tail.append(line.decode('utf-8', 'replace'))
        threading.Thread(target=drain, name='trilha-stderr', daemon=True).start()
        self._proc = proc

    def _ask(self, mix):
        import numpy as np
        from .trilha_worker import read_exact
        data = np.ascontiguousarray(mix, dtype='<f4')
        self._proc.stdin.write(struct.pack('<q', data.shape[1]))
        self._proc.stdin.write(data.tobytes())
        self._proc.stdin.flush()
        count = struct.unpack('<q', read_exact(self._proc.stdout, 8))[0]
        return np.frombuffer(read_exact(self._proc.stdout, count * 8), dtype='<f4').reshape(2, count).copy()

    def __call__(self, mix):
        for without_gpu in (False, True):
            if self._proc is None:
                self._open(without_gpu)
            try:
                return self._ask(mix)
            except (EOFError, OSError):
                reason = ''.join(self._tail or ())
                self.close()
        raise RuntimeError('A separação da música parou: ' + (M.process_error(reason, 1) or 'sem detalhe'))

    def close(self):
        proc, self._proc = self._proc, None
        if proc is None:
            return
        for stream in (proc.stdin, proc.stdout):
            try:
                stream.close()
            except OSError:
                pass
        try:
            proc.wait(timeout=3)
        except Exception:  # noqa: BLE001 - preso no meio de um trecho
            proc.kill()
            proc.wait()


# ------------------------------------------------------------------ separação (MDX-Net, STFT em numpy)
def _window():
    import numpy as np
    return (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(N_FFT) / N_FFT)).astype(np.float32)


def _stft(signal, window):
    import numpy as np
    pad = N_FFT // 2
    padded = np.pad(signal, (pad, pad), mode='reflect')
    count = 1 + (len(padded) - N_FFT) // HOP
    index = np.arange(N_FFT)[None, :] + HOP * np.arange(count)[:, None]
    return np.fft.rfft(padded[index] * window, axis=1).T


def _istft(spec, window, length):
    import numpy as np
    frames = np.fft.irfft(spec.T, n=N_FFT, axis=1) * window
    total = N_FFT + HOP * (frames.shape[0] - 1)
    out = np.zeros(total, dtype=np.float64)
    norm = np.zeros(total, dtype=np.float64)
    square = window.astype(np.float64) ** 2
    for t, frame in enumerate(frames):
        out[t * HOP:t * HOP + N_FFT] += frame
        norm[t * HOP:t * HOP + N_FFT] += square
    out /= np.where(norm > 1e-8, norm, 1.0)
    return out[N_FFT // 2:N_FFT // 2 + length]


def separate(mix, run=None):
    """Música (sem a voz) de um áudio estéreo (2, n) a 44,1 kHz."""
    import numpy as np
    run = run or (lambda spec: _session().run(None, {'input': spec})[0])
    window = _window()
    chunk = HOP * (DIM_T - 1)
    trim = N_FFT // 2
    size = chunk - 2 * trim
    n = mix.shape[1]
    pad = size - n % size
    padded = np.concatenate([np.zeros((2, trim)), mix, np.zeros((2, pad)), np.zeros((2, trim))], 1).astype(np.float32)
    pieces = []
    for start in range(0, n + pad, size):
        wave = padded[:, start:start + chunk]
        specs = [_stft(channel, window)[:DIM_F] for channel in wave]
        model_in = np.stack([specs[0].real, specs[0].imag, specs[1].real, specs[1].imag])[None].astype(np.float32)
        pred = run(model_in)[0]
        full = N_FFT // 2 + 1
        result = []
        for c in range(2):
            spec = np.zeros((full, pred.shape[-1]), dtype=np.complex64)
            spec[:DIM_F] = pred[2 * c] + 1j * pred[2 * c + 1]
            result.append(_istft(spec, window, chunk))
        pieces.append(np.stack(result)[:, trim:-trim])
    return np.concatenate(pieces, 1)[:, :n].astype(np.float32)


# ------------------------------------------------------------------ áudio
def _read(path, start_s, length_s):
    import numpy as np
    import subprocess
    cmd = [M.FFMPEG, '-v', 'error', '-ss', f'{max(0, start_s):.6f}', '-t', f'{length_s:.6f}', '-i', str(path),
           '-map', '0:a:0', '-vn', '-ac', '2', '-ar', str(RATE), '-f', 'f32le', '-']
    data = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(data, dtype=np.float32).reshape(-1, 2).T.copy()


def _write(path, audio, rate=RATE):
    import wave
    import numpy as np
    pcm = (np.clip(audio, -1, 1).T * 32767).astype('<i2')
    with wave.open(str(path), 'wb') as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())


def level_db(audio):
    import numpy as np
    rms = float(np.sqrt(np.mean(np.square(audio)))) if audio.size else 0.0
    return 20 * np.log10(rms) if rms > 1e-9 else -120.0


def fades(audio, rate=RATE):
    import numpy as np
    n = min(audio.shape[1] // 2, round(FADE_S * rate))
    if n:
        ramp = np.linspace(0, 1, n, dtype=np.float32)
        audio[:, :n] *= ramp
        audio[:, -n:] *= ramp[::-1]
    return audio


# ------------------------------------------------------------------ conferência da música separada
def _words(text):
    import unicodedata
    text = unicodedata.normalize('NFKD', str(text or '')).encode('ascii', 'ignore').decode().casefold()
    return re.findall(r"[a-z0-9']+", text)


def ghost(heard, original, old_names=()):
    """A música separada ainda tem a fala antiga? Nome antigo ouvido, ou duas palavras da frase original."""
    words = _words(heard)
    if not words:
        return False
    joined = ' '.join(words)
    for name in old_names:
        name_words = _words(name)
        if name_words and re.search(r'\b' + r'\s*'.join(map(re.escape, name_words)) + r'\b', joined):
            return True
    content = {w for w in _words(original) if len(w) >= 4}
    return len(content & set(words)) >= 2


# ------------------------------------------------------------------ estado
def folder(out):
    return Path(out) / 'trocas' / 'trilha'


def state_path(out):
    return folder(out) / 'estado.json'


def load(out):
    try:
        return json.loads(state_path(out).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def enabled(plan):
    # Com trilha separada do editor, a música já é contínua; sem vídeo-fonte com áudio, nada a fazer.
    return (plan.get('trilha') or {}).get('modo') != 'separada'


def _key(out, change, fps):
    row = change['row']
    audio = row.get('audio') or {}
    return T.digest([VERSION, *T.source_identity(T.source(out)), row['inicio_ms'], row['fim_ms'], change['end'] - change['start'],
                     fps, audio.get('fit'), audio.get('texto_hash'), MARGIN])


def bed(out, row, state=None):
    """Trilha pronta e conferida desta fala ({'arquivo', 'mix'}), ou None."""
    state = load(out) if state is None else state
    item = (state.get('itens') or {}).get(row['id'])
    if not item or item.get('status') != 'ok':
        return None
    audio = row.get('audio') or {}
    if item.get('fit') != audio.get('fit') or item.get('texto_hash') != audio.get('texto_hash'):
        return None
    if not (Path(out) / item['arquivo']).is_file() or not (Path(out) / item['mix']).is_file():
        return None
    return item


def voice_file(out, row, state=None):
    """Arquivo da fala para a montagem: com a música por baixo quando pronta; senão, a fala pura."""
    item = bed(out, row, state)
    return Path(out) / (item['mix'] if item else row['audio']['fit'])


def signature(out):
    state = load(out)
    return sorted((rid, item.get('chave'), item.get('status')) for rid, item in (state.get('itens') or {}).items())


def summary(out):
    items = (load(out).get('itens') or {}).values()
    counts = {}
    for item in items:
        counts[item.get('status')] = counts.get(item.get('status'), 0) + 1
    return counts


# ------------------------------------------------------------------ preparo
def _heard(job, path):
    from . import conferencia_falas as CF
    return CF._heard(job, path, 'auto')


def prepare(job, out, transcribe=None, separator=None):
    """Prepara a música de cada troca aprovada. Rápido quando já está pronto; nunca impede a entrega."""
    out = Path(out)
    with _LOCK:
        lock = _PROJECTS.setdefault(str(out.resolve()), threading.Lock())
    with lock:  # a tarefa em segundo plano e a entrega nunca separam o mesmo trecho ao mesmo tempo
        apart = separator or Apart()
        try:
            return _prepare(job, out, transcribe, separator, apart)
        finally:
            if separator is None:
                apart.close()


def _prepare(job, out, transcribe, separator, separate_with):
    plan = T.load(out)
    if not enabled(plan):
        return {}
    rows = [r for r in T.approved(plan, True) if (r.get('audio') or {}).get('fit')]
    if not rows:
        return {}
    source = T.source(out)
    info = T.probe(source)
    if not info.get('has_audio', True):
        return {}
    from . import conferencia_mencoes as CM, montagem as MT
    fps = info['fps']
    changes = MT.edits(out, rows, info)
    state = load(out)
    items = dict(state.get('itens') or {})
    pending = [e for e in changes if (items.get(e['row']['id']) or {}).get('chave') != _key(out, e, fps)]
    if not pending:
        return summary(out)
    if separator is None:
        import importlib.util
        if importlib.util.find_spec('onnxruntime') is None or importlib.util.find_spec('numpy') is None:
            return {}
        try:
            ensure_model(job)
        except M.Cancelled:
            raise
        except Exception:  # noqa: BLE001 - sem o modelo, a montagem segue como antes
            return {}
    try:
        old_names = CM.known_spellings(out, plan)
    except Exception:  # noqa: BLE001
        old_names = [plan.get('produto') or '']
    transcribe = transcribe or _heard
    folder(out).mkdir(parents=True, exist_ok=True)
    duration = info['duration']
    for index, e in enumerate(pending, 1):
        if job is not None and job.cancel:
            raise M.Cancelled()
        if job is not None:
            job.step = f'Mantendo a música por baixo das falas novas · {index} de {len(pending)}'
        row = e['row']
        key = _key(out, e, fps)
        length_s = (e['end'] - e['start']) / fps
        start_s = row['inicio_ms'] / 1000
        span = min(max(length_s, (row['fim_ms'] - row['inicio_ms']) / 1000 * (1 + MARGIN)), max(0.0, duration - start_s))
        audio = row['audio']
        record = {'chave': key, 'fit': audio['fit'], 'texto_hash': audio.get('texto_hash'), 'inicio_ms': row['inicio_ms'],
                  'janela_s': round(span, 3), 'duracao_s': round(length_s, 3)}
        try:
            before = min(CONTEXT_S, start_s)
            mix = _read(source, start_s - before, before + span + CONTEXT_S)
            music = separate_with(mix)
            lead = round(before * RATE)
            # A fala nova pode passar da janela: o que faltar fica em silêncio, com o fim suavizado.
            import numpy as np
            bed_audio = music[:, lead:lead + round(span * RATE)]
            wanted = round(length_s * RATE)
            if bed_audio.shape[1] < wanted:
                bed_audio = np.concatenate([fades(bed_audio.copy()), np.zeros((2, wanted - bed_audio.shape[1]), dtype=np.float32)], 1)
            else:
                bed_audio = fades(bed_audio[:, :wanted].copy())
            if level_db(bed_audio) < SILENT_DB:
                record['status'] = 'sem_musica'
            else:
                bed_file = folder(out) / f'trilha_{key[:16]}.wav'
                _write(bed_file, bed_audio)
                try:
                    heard = transcribe(job, bed_file)
                except M.Cancelled:
                    raise
                except Exception:  # noqa: BLE001 - sem conferir, não usa
                    heard = None
                if heard is None:
                    record['status'] = 'sem_conferencia'
                elif ghost(heard, row.get('original', ''), old_names):
                    record.update(status='voz_antiga', ouvido=str(heard)[:300])
                else:
                    mixed = folder(out) / f'fala_{key[:16]}.wav'
                    M.run_proc(job, [M.FFMPEG, '-y', '-v', 'error', '-i', str(out / audio['fit']), '-i', str(bed_file), '-filter_complex',
                                     '[0:a]aresample=44100,aformat=channel_layouts=stereo,apad[v];[1:a]aresample=44100,aformat=channel_layouts=stereo[b];'
                                     '[v][b]amix=inputs=2:duration=shortest:normalize=0[a]', '-map', '[a]', '-c:a', 'pcm_s16le', str(mixed)])
                    record.update(status='ok', arquivo=bed_file.relative_to(out).as_posix(), mix=mixed.relative_to(out).as_posix(),
                                  ouvido=str(heard)[:300])
                if record['status'] != 'ok':
                    bed_file.unlink(missing_ok=True)
        except M.Cancelled:
            raise
        except Exception as error:  # noqa: BLE001 - um trecho com problema fica como antes
            record.update(status='erro', erro=str(error)[:200])
        record['motivo'] = _STATUS_TEXT[record['status']]
        with T.LOCK:
            current = load(out)
            current.setdefault('itens', {})[row['id']] = record
            current['versao'] = VERSION
            T.write(state_path(out), current)
    return summary(out)


def prepare_later(out):
    """Mesma preparação numa tarefa à parte, enquanto o resto da VSL anda."""
    job = M.Job('trilha', 'Música por baixo das falas novas', None)
    done = threading.Event()

    def work():
        try:
            prepare(job, out)
        except Exception:  # noqa: BLE001 - a entrega prepara de novo o que faltar
            pass
        finally:
            done.set()
    threading.Thread(target=work, name='trilha-continua', daemon=True).start()
    return done
