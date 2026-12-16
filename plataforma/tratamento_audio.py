"""Tratamento local dos áudios gerados: silêncio excedente nas bordas e redução de ruído suave.

Sempre parte do áudio sem tratamento (o original nunca é alterado) e grava um arquivo novo.
Pausas internas não são removidas; só o início e o fim são aparados, com margens.
"""
import copy
import hashlib
import json
import math
import subprocess
from pathlib import Path

from . import ml_core as M

RATE = 48000
FRAME = 480  # 10 ms
VERSION = 'tratamento-1'


def normalize(value):
    value = value or {}
    def number(key, low, high, default):
        v = value.get(key, default)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not low <= v <= high:
            raise ValueError(f'Valor inválido para {key}: use entre {low} e {high}.')
        return int(round(v))
    clean = {'silencio': bool(value.get('silencio', True)), 'ruido': bool(value.get('ruido', False)),
             'margem_inicio_ms': number('margem_inicio_ms', 20, 500, 80), 'margem_fim_ms': number('margem_fim_ms', 50, 800, 200),
             'intensidade': number('intensidade', 0, 100, 35)}
    if not clean['silencio'] and not clean['ruido']:
        raise ValueError('Escolha pelo menos um tratamento: silêncio nas bordas ou redução de ruído.')
    return clean


def _samples(path):
    import numpy as np
    cmd = [M.FFMPEG, '-v', 'error', '-i', str(path), '-vn', '-ac', '1', '-ar', str(RATE), '-f', 'f32le', '-']
    raw = subprocess.run(cmd, capture_output=True, check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
    return np.frombuffer(raw, dtype=np.float32)


def analyze(path):
    """Energia por quadro de 10 ms: piso de ruído, fala e as bordas que podem sair sem cortar a voz."""
    import numpy as np
    x = _samples(path)
    duration = len(x) / RATE
    n = len(x) // FRAME
    if n < 5:
        return {'duracao_s': round(duration, 3), 'inicio_fala_s': 0.0, 'fim_fala_s': round(duration, 3), 'piso_db': -90.0, 'pico_db': -90.0, 'sem_fala': True}
    frames = x[:n * FRAME].reshape(n, FRAME)
    db = 20 * np.log10(np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1)) + 1e-9)
    floor = float(np.percentile(db, 10))
    peak = float(np.percentile(db, 99))
    # Fala: claramente acima do piso e não muito abaixo do pico.
    threshold = max(floor + 10, peak - 40, -70)
    loud = db > threshold
    # Exige 30 ms seguidos para não confundir um estalo com o começo da fala.
    run = np.convolve(loud.astype(int), np.ones(3, dtype=int), mode='same') >= 3
    idx = np.flatnonzero(run)
    if not len(idx) or peak - floor < 6:
        return {'duracao_s': round(duration, 3), 'inicio_fala_s': 0.0, 'fim_fala_s': round(duration, 3), 'piso_db': round(floor, 1), 'pico_db': round(peak, 1), 'sem_fala': True}
    first, last = int(idx[0]), int(idx[-1])
    # Consoantes iniciais, respirações e finais de palavra decaem devagar: estende enquanto houver energia acima do piso.
    soft = floor + 6
    back = first
    while back > 0 and first - back < 15 and db[back - 1] > soft:
        back -= 1
    forward = last
    while forward < n - 1 and forward - last < 40 and db[forward + 1] > soft:
        forward += 1
    return {'duracao_s': round(duration, 3), 'inicio_fala_s': round(back * FRAME / RATE, 3), 'fim_fala_s': round((forward + 1) * FRAME / RATE, 3),
            'piso_db': round(floor, 1), 'pico_db': round(peak, 1), 'sem_fala': False}


def plan_edges(info, options):
    """Janela que fica: fala detectada + margens. Só apara o que sobra de verdade (mais de 30 ms)."""
    duration = info['duracao_s']
    if not options['silencio'] or info.get('sem_fala'):
        return 0.0, duration
    start = max(0.0, info['inicio_fala_s'] - options['margem_inicio_ms'] / 1000)
    end = min(duration, info['fim_fala_s'] + options['margem_fim_ms'] / 1000)
    if start < 0.03:
        start = 0.0
    if duration - end < 0.03:
        end = duration
    if end - start < 0.1:
        return 0.0, duration
    return start, end


def noise_filter(info, options):
    """afftdn moderado: no máximo 18 dB de redução, com rastreamento do ruído, para não soar metálico."""
    if not options['ruido'] or options['intensidade'] <= 0:
        return None
    strength = options['intensidade'] / 100
    nr = round(4 + strength * 14, 1)
    nf = min(-25.0, max(-80.0, float(info.get('piso_db', -60))))
    return f'highpass=f=60,afftdn=nr={nr}:nf={nf:.1f}:tn=1'


def signature(source, options):
    st = Path(source).stat()
    return hashlib.sha256(json.dumps([VERSION, str(Path(source).name), st.st_size, st.st_mtime_ns, options], sort_keys=True).encode()).hexdigest()[:20]


def process(job, source, target, options):
    """Grava o áudio tratado em `target` (WAV) e devolve antes/depois. A fonte não é alterada."""
    options = normalize(options)
    if job is not None:
        job.step = 'Analisando silêncio e ruído'
    info = analyze(source)
    start, end = plan_edges(info, options)
    filters = [f'atrim=start={start:.6f}:end={end:.6f}', 'asetpts=PTS-STARTPTS']
    denoise = noise_filter(info, options)
    if denoise:
        filters.append(denoise)
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name('.' + target.stem + '.parcial' + target.suffix)
    if job is not None:
        job.step = 'Aplicando tratamento'
    cmd = [M.FFMPEG, '-y', '-v', 'error', '-i', str(source), '-vn', '-af', ','.join(filters), '-c:a', 'pcm_s16le', str(temporary)]
    try:
        if job is not None:
            M.run_proc(job, cmd)
        else:
            subprocess.run(cmd, capture_output=True, check=True)
        if not temporary.is_file() or temporary.stat().st_size < 100:
            raise RuntimeError('O tratamento não gerou um áudio válido. O original foi preservado.')
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    after = end - start
    return {'duracao_antes_s': info['duracao_s'], 'duracao_depois_s': round(after, 3), 'removido_inicio_ms': round(start * 1000),
            'removido_fim_ms': round((info['duracao_s'] - end) * 1000), 'ruido_reduzido': bool(denoise), 'filtro_ruido': denoise,
            'piso_db': info['piso_db'], 'sem_fala_detectada': info.get('sem_fala', False), 'opcoes': options}


# ------------------------------------------------------------------ áudios das trocas
FIT_KEYS = ('raw', 'duracao_s', 'alvo_s', 'diferenca_ms', 'texto_hash', 'aprovado', 'fit', 'status', 'timeline_frames', 'modo_duracao')


def _untreated(audio):
    treated = audio.get('tratamento') or {}
    return treated.get('origem') or audio.get('fonte_preparo') or audio.get('raw')


def _target(out, row, plan):
    import re
    number = next((i for i, r in enumerate(plan['itens'], 1) if r['id'] == row['id']), 1)
    safe = lambda text: re.sub(r'[^A-Za-z0-9_-]+', '_', str(text)).strip('_')[:48] or 'Produto'
    directory = Path(out) / 'trocas' / 'tratados'
    directory.mkdir(parents=True, exist_ok=True)
    stem = f"{number:03d}_Speaker_{safe(row['speaker'])}_{safe(plan.get('produto_novo'))}_TRATADO"
    target, version = directory / (stem + '.wav'), 2
    while target.exists():
        target = directory / f'{stem}_V{version:02d}.wav'
        version += 1
    return target


def _refit(job, out, rid, source, extra, drop=(), allow_short=True):
    from . import trocas as T
    from . import editorial as E
    plan, row = E.get_row(out, rid)
    old = copy.deepcopy(row.get('audio') or {})
    fresh = T.fit(job, out, row, source, True, allow_short=allow_short)
    keep = {k: v for k, v in old.items() if k not in FIT_KEYS and k not in drop}
    fresh = keep | fresh
    fresh['raw'] = old['raw']
    fresh.update(extra)
    T.record_audio(out, rid, fresh)
    return fresh


def treat_rows(job, out, ids, options):
    """Trata uma ou várias falas. Não reaplica sobre um áudio já tratado com as mesmas opções."""
    from . import trocas as T
    options = normalize(options)
    plan = T.load(out)
    rows = {r['id']: r for r in plan['itens']}
    results, skipped = [], []
    for i, rid in enumerate(ids):
        if job is not None:
            if job.cancel:
                raise M.Cancelled()
            job.pct = i / max(1, len(ids))
            job.progress = {'tipo': 'tratamento', 'fase': 'Tratando áudios', 'processadas': i, 'total': len(ids), 'indeterminado': False}
        row = rows.get(rid)
        audio = (row or {}).get('audio') or {}
        if not row or not audio.get('raw'):
            skipped.append({'id': rid, 'motivo': 'Sem áudio gerado ou importado.'})
            continue
        base = Path(out) / _untreated(audio)
        if not base.is_file():
            skipped.append({'id': rid, 'motivo': 'Áudio sem tratamento não encontrado.'})
            continue
        sig = signature(base, options)
        if (audio.get('tratamento') or {}).get('assinatura') == sig and audio.get('fit'):
            skipped.append({'id': rid, 'motivo': 'Já tratado com estas opções.'})
            continue
        if job is not None:
            job.step = f'Tratando áudio {i + 1} de {len(ids)}'
        target = _target(out, row, plan)
        report = process(job, base, target, options)
        report.update(assinatura=sig, origem=str(base.relative_to(out)), arquivo=str(target.relative_to(out)))
        fresh = _refit(job, out, rid, target, {'fonte_preparo': str(target.relative_to(out)), 'tratamento': report})
        results.append({'id': rid, 'tratamento': report, 'audio': fresh})
    if job is not None:
        job.pct = 1
        job.step = 'Tratamento concluído — ouça e aprove novamente'
    return {'tratados': results, 'ignorados': skipped, 'observacao': 'Original preservado. A duração mudou nos áudios tratados: a montagem, os takes e o XML usam os novos tempos; prévia e entrega anteriores ficam desatualizadas.'}


def undo_row(job, out, rid):
    from . import editorial as E
    plan, row = E.get_row(out, rid)
    audio = row.get('audio') or {}
    treated = audio.get('tratamento')
    if not treated:
        raise ValueError('Esta fala não tem tratamento para desfazer.')
    base = Path(out) / treated['origem']
    if not base.is_file():
        raise ValueError('O áudio sem tratamento não foi encontrado; não é possível desfazer.')
    extra = {'fonte_preparo': treated['origem']} if treated['origem'] != audio.get('raw') else {}
    fresh = _refit(job, out, rid, base, extra, drop=('tratamento', 'fonte_preparo'))
    return {'id': rid, 'audio': fresh, 'observacao': 'Tratamento desfeito. O arquivo tratado continua na pasta trocas/tratados; ouça e aprove novamente.'}


# ------------------------------------------------------------------ ferramenta avulsa
def standalone_job(job, files, options, folder):
    """Trata arquivos enviados à ferramenta avulsa, sem projeto. Cada original fica ao lado do tratado."""
    folder = Path(folder)
    done = []
    for i, name in enumerate(files):
        if job.cancel:
            raise M.Cancelled()
        job.progress = {'tipo': 'tratamento', 'fase': 'Tratando áudios', 'processadas': i, 'total': len(files), 'indeterminado': False}
        job.pct = i / max(1, len(files))
        source = folder / name
        target = folder / (Path(name).stem + '_TRATADO.wav')
        report = process(job, source, target, options)
        done.append(report | {'original': name, 'tratado': target.name})
    (folder / 'relatorio_tratamento.json').write_text(json.dumps(done, ensure_ascii=False, indent=2), encoding='utf-8')
    job.pct = 1
    job.step = 'Tratamento concluído'
    from . import armazenamento as S
    return {'pasta': str(folder), 'relativo': S.tool_relative(folder), 'arquivos': done}


# ── Volume da fala nova igual ao do trecho original ─────────────────────────────────────────
# Revisão: "os áudios dos cortes baixam muito". A voz gerada vem com o volume do serviço;
# o trecho original tem o volume da VSL. O ganho é aplicado ao encaixar, sem nenhuma tela.
MAX_GAIN_DB = 12.0   # aumentar mais que isso só sobe o ruído do serviço de voz
MIN_GAIN_DB = -24.0  # baixar é seguro


def _segment(path, start=None, duration=None):
    import numpy as np
    cmd = [M.FFMPEG, '-v', 'error']
    if start is not None:
        cmd += ['-ss', f'{max(0.0, start):.3f}']
    cmd += ['-i', str(path)]
    if duration is not None:
        cmd += ['-t', f'{max(0.05, duration):.3f}']
    cmd += ['-vn', '-ac', '1', '-ar', str(RATE), '-f', 'f32le', '-']
    raw = subprocess.run(cmd, capture_output=True, check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
    return np.frombuffer(raw, dtype=np.float32)


def speech_level(path, start=None, duration=None):
    """Nível médio da fala em dBFS: só os quadros de 50 ms com voz (até 20 dB abaixo dos mais fortes)."""
    return _level(_segment(path, start, duration))


def _level(x):
    import numpy as np
    size = RATE // 20
    n = len(x) // size
    if n < 4:
        return None
    frames = x[:n * size].reshape(n, size).astype(np.float64)
    db = 10 * np.log10(np.mean(frames ** 2, axis=1) + 1e-12)
    top = float(np.percentile(db, 95))
    if top < -60:
        return None  # trecho em silêncio: não há referência
    active = db[db > top - 20]
    return float(10 * np.log10(np.mean(10 ** (active / 10))))


def level_gain(reference, candidate):
    """Ganho em dB para a fala nova soar como a referência (de -24 a +12 dB; diferenças < 1 dB ficam como estão)."""
    if reference is None or candidate is None:
        return 0.0
    gain = max(MIN_GAIN_DB, min(MAX_GAIN_DB, reference - candidate))
    return round(gain, 1) if abs(gain) >= 1 else 0.0


def original_gain(out, row, raw, shift=0.0):
    """Ganho que iguala o áudio novo ao trecho original da fala. Qualquer falha de leitura deixa o áudio como veio.

    `shift` é quanto o ajuste de timbre já muda o nível da fala nova (dB), para o volume final continuar igual ao original."""
    from . import trocas as T
    try:
        start = row['inicio_ms'] / 1000
        duration = max(.2, (row['fim_ms'] - row['inicio_ms']) / 1000)
        candidate = speech_level(raw)
        return level_gain(speech_level(T.source(out), start, duration), None if candidate is None else candidate + shift)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
        return 0.0


def gain_filter(gain):
    """Filtro FFmpeg do ganho, com limitador para o ganho positivo nunca estourar."""
    if not gain:
        return ''
    return f'volume={gain:.1f}dB,' + ('alimiter=limit=0.95:level=false,' if gain > 0 else '')


# ------------------------------------------------------------------ timbre da voz original
# A voz do serviço sai "limpa" demais perto da gravação original e a emenda aparece. O app mede o desenho do
# som (7 faixas de oitava) do mesmo speaker no vídeo original e corrige a fala nova, no máximo 6 dB por faixa.
# A correção só fica se, medida de novo, a fala nova ficou mais parecida com o original.
TIMBRE_VERSION = 'timbre-1'
TIMBRE_BANDS = (125, 250, 500, 1000, 2000, 4000, 8000)
TIMBRE_MAX_DB = 6.0
TIMBRE_MIN_DB = 1.5
TIMBRE_GAIN_S = .5     # melhora mínima (dB de distância) para valer a pena mudar
TIMBRE_REF_S = 20.0
_TIMBRE_CACHE = {}


def band_profile(x):
    """Nível (dB) de cada faixa de oitava nos quadros com voz; None sem voz suficiente."""
    import numpy as np
    size, hop = 2048, 1024
    if x is None or len(x) < size * 8:
        return None
    count = 1 + (len(x) - size) // hop
    index = np.arange(size)[None, :] + hop * np.arange(count)[:, None]
    window = np.hanning(size).astype(np.float32)
    power = np.abs(np.fft.rfft(x[index] * window, axis=1)) ** 2
    energy = 10 * np.log10(power.sum(axis=1) + 1e-12)
    top = float(np.percentile(energy, 95))
    active = power[energy > top - 15]
    if top < 0 or len(active) < 8:
        return None
    mean = active.mean(axis=0)
    freqs = np.fft.rfftfreq(size, 1 / RATE)
    profile = []
    for center in TIMBRE_BANDS:
        band = mean[(freqs >= center / math.sqrt(2)) & (freqs < center * math.sqrt(2))]
        profile.append(float(10 * np.log10(band.mean() + 1e-12)) if band.size else -120.0)
    return profile


TIMBRE_RANGE_DB = 40.0  # faixa muito abaixo da mais forte não tem voz para corrigir
TIMBRE_MIN_BANDS = 4


def _valid(a, b):
    return [i for i in range(len(a)) if a[i] > max(a) - TIMBRE_RANGE_DB and b[i] > max(b) - TIMBRE_RANGE_DB]


def _shape(profile, bands):
    mean = sum(profile[i] for i in bands) / len(bands)
    return [profile[i] - mean for i in bands]


def timbre_distance(a, b):
    """Diferença média (dB) entre os desenhos de som, sem contar o volume geral."""
    bands = _valid(a, b) or list(range(len(a)))
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(_shape(a, bands), _shape(b, bands))) / len(bands))


def timbre_gains(reference, candidate):
    """Ganho por faixa para a fala nova ter o desenho do original, sem mudar o volume geral."""
    bands = _valid(reference, candidate)
    gains = [0.0] * len(reference)
    if len(bands) < TIMBRE_MIN_BANDS:
        return gains  # som sem voz espalhada pelas faixas (tom, ruído estreito): nada a igualar
    for i, r, c in zip(bands, _shape(reference, bands), _shape(candidate, bands)):
        g = max(-TIMBRE_MAX_DB, min(TIMBRE_MAX_DB, r - c))
        gains[i] = round(g, 1) if abs(g) >= TIMBRE_MIN_DB else 0.0
    return gains


def timbre_chain(gains):
    return ','.join(f'equalizer=f={c}:t=o:w=1:g={g:.1f}' for c, g in zip(TIMBRE_BANDS, gains) if g)


def _filtered(path, chain):
    import numpy as np
    cmd = [M.FFMPEG, '-v', 'error', '-i', str(path), '-vn', '-af', chain, '-ac', '1', '-ar', str(RATE), '-f', 'f32le', '-']
    raw = subprocess.run(cmd, capture_output=True, check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
    return np.frombuffer(raw, dtype=np.float32)


def speaker_reference(out, speaker):
    """Desenho do som do speaker no vídeo original, a partir das frases dele (até 20 s), guardado por projeto."""
    import numpy as np
    from . import trocas as T
    plan = T.load(out)
    rows = sorted((r for r in plan.get('itens', []) if r.get('speaker') == speaker and r.get('fim_ms', 0) > r.get('inicio_ms', 0)),
                  key=lambda r: r['fim_ms'] - r['inicio_ms'], reverse=True)
    picked, total = [], 0.0
    for row in rows:
        if total >= TIMBRE_REF_S:
            break
        length = min((row['fim_ms'] - row['inicio_ms']) / 1000, TIMBRE_REF_S - total)
        picked.append((row['inicio_ms'] / 1000, length))
        total += length
    source = T.source(out)
    key = T.digest([TIMBRE_VERSION, *T.source_identity(source), speaker, picked])
    if key not in _TIMBRE_CACHE:
        parts = [_segment(source, start, length) for start, length in picked]
        _TIMBRE_CACHE[key] = band_profile(np.concatenate(parts)) if parts and total >= 2 else None
    return _TIMBRE_CACHE[key]


def timbre_match(out, row, raw):
    """(filtro FFmpeg, registro, mudança de nível em dB) que aproxima a fala nova do timbre do speaker original.

    Qualquer falha deixa a fala como veio: ('', {}, 0.0)."""
    try:
        reference = speaker_reference(out, row.get('speaker'))
        samples = _segment(raw)
        candidate = band_profile(samples)
        if not reference or not candidate:
            return '', {}, 0.0
        gains = timbre_gains(reference, candidate)
        chain = timbre_chain(gains)
        if not chain:
            return '', {}, 0.0
        before = timbre_distance(reference, candidate)
        filtered = _filtered(raw, chain)
        after_profile = band_profile(filtered)
        after = timbre_distance(reference, after_profile) if after_profile else before
        record = {'faixas_hz': list(TIMBRE_BANDS), 'ganhos_db': gains, 'distancia_antes_db': round(before, 1),
                  'distancia_depois_db': round(after, 1)}
        if after > before - TIMBRE_GAIN_S:
            return '', {'timbre': dict(record, aplicado=False)}, 0.0
        old, new = _level(samples), _level(filtered)
        shift = new - old if old is not None and new is not None else 0.0
        return chain + ',', {'timbre': dict(record, aplicado=True)}, shift
    except (ImportError, OSError, ValueError, KeyError, subprocess.CalledProcessError):
        return '', {}, 0.0
