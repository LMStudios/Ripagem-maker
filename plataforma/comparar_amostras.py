"""Diz quais speakers têm a mesma voz, comparando as amostras do projeto no próprio computador.

A transcrição costuma dividir uma pessoa em vários speakers, e o editor separa falas em speakers novos. Aqui
cada amostra vira um vetor de voz (CAM++, do projeto aberto 3D-Speaker) e a nota entre duas amostras diz se é a
mesma pessoa. O modelo (28 MB) é baixado uma vez; o áudio nunca sai do computador. Sem o modelo não há notas, e
quem chama trata isso como “não sei”.
"""
import hashlib
import json
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import ml_core as M, perfil_voz as PV

MODEL_NAME = '3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx'
MODEL_URL = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/' + MODEL_NAME
MODEL_SHA256 = '98daf9bcf1c8abf3db374fec4c27a5eda7c58705bb3f180d057b085a72a88bb5'
FILE = 'trocas/semelhanca_voz.json'
VERSION = 2
# Medido em 40 amostras de duas VSLs com 25 e 15 speakers: a mesma pessoa ficou de 0,75 para cima, até com 2 s
# de fala; pessoas diferentes, de 0,63 para baixo.
SAME = .72
ALIKE = .55     # entre as duas notas, lembra a voz mas não dá para afirmar
TOGETHER = .5   # dentro do mesmo speaker, abaixo disto o trecho é de outra pessoa (depoimento medido: 0 a 0,2)
PIECE_S = 6     # amostra longa: média de pedaços de 6 s
# O pedaço menos parecido com os outros: 0,71 ou mais em 18 amostras de uma pessoa; 0,30 e 0,33 nas duas misturadas.
ONE_PERSON = .6
_LOCK = threading.RLock()
_SESSION = {}


# ------------------------------------------------------------------ vetor de voz
def ensure_model(job=None):
    from . import trilha_continua as TC
    return TC.fetch_model(M.WS / 'componentes' / 'voz' / MODEL_NAME, MODEL_URL, MODEL_SHA256,
                          'Baixando o comparador de vozes (uma vez)', 'O comparador de vozes baixado não confere.', job)


def _session(job=None):
    with _LOCK:
        if 'model' not in _SESSION:
            import onnxruntime as ort
            from . import sessao_leve as SL
            _SESSION['model'] = ort.InferenceSession(str(ensure_model(job)), SL.options(2), providers=['CPUExecutionProvider'])
        return _SESSION['model']


@lru_cache(maxsize=1)
def _tables():
    """Janela e 80 bandas mel do cálculo com que o modelo foi treinado (padrão Kaldi)."""
    mel = lambda f: 1127 * np.log(1 + np.asarray(f) / 700)
    low, high = mel(20.), mel(7600.)
    step = (high - low) / 81
    bins = mel(np.arange(256) * PV.SR / 512)
    bank = np.zeros((257, 80))
    for band in range(80):
        bank[:256, band] = np.maximum(0, 1 - np.abs(bins - (low + (band + 1) * step)) / step)
    return (.5 - .5 * np.cos(2 * np.pi * np.arange(400) / 399)) ** .85, bank


def fbank(signal):
    signal = signal.astype(np.float64)
    count = (len(signal) + 80) // 160
    padded = np.concatenate([signal[:120][::-1], signal, signal[-400:][::-1]])
    frames = np.lib.stride_tricks.sliding_window_view(padded, 400)[::160][:count].copy()
    frames -= frames.mean(1, keepdims=True)
    emphasis = frames.copy()
    emphasis[:, 1:] -= .97 * frames[:, :-1]
    emphasis[:, 0] -= .97 * frames[:, 0]
    window, bank = _tables()
    power = np.abs(np.fft.rfft(emphasis * window, 512)) ** 2
    logs = np.log(np.maximum(power @ bank, np.finfo(np.float32).eps)).astype(np.float32)
    return logs - logs.mean(0)


def vector(signal, job=None):
    """Vetor de voz de um trecho (norma 1). None se houver menos de 1 s ou silêncio."""
    if signal is None or len(signal) < PV.SR or float(np.std(signal)) < .001:
        return None
    session = _session(job)
    result = session.run(None, {session.get_inputs()[0].name: fbank(signal)[None]})[0].reshape(-1)
    size = float(np.linalg.norm(result))
    return result / size if np.isfinite(size) and size > 1e-6 else None


def _pieces(path, job=None):
    signal = PV.decode(M.FFMPEG, path, 0, 60)
    if signal is None:
        return []
    size = PIECE_S * PV.SR
    pieces = [signal[at:at + size] for at in range(0, max(1, len(signal) - 2 * PV.SR), size)]
    return [v for v in (vector(piece, job) for piece in pieces) if v is not None]


def voice(path, job=None):
    """Vetor médio de uma amostra inteira."""
    found = _pieces(path, job)
    if not found:
        return None
    mean = np.mean(found, axis=0)
    return mean / np.linalg.norm(mean)


def one_person(path, job=None):
    """Vetor de uma amostra só quando todos os pedaços são da mesma pessoa; None se houver outra no meio."""
    found = np.array(_pieces(path, job))
    if not len(found):
        return None
    if len(found) > 1 and float((((found @ found.T).sum(1) - 1) / (len(found) - 1)).min()) < ONE_PERSON:
        return None
    return _unit(found)


def available():
    """O comparador já está neste computador? Aqui não baixa nada."""
    return 'model' in _SESSION or (M.WS / 'componentes' / 'voz' / MODEL_NAME).is_file()


# ------------------------------------------------------------------ amostra de uma pessoa só
def _unit(vectors):
    mean = np.mean(vectors, axis=0)
    return mean / max(float(np.linalg.norm(mean)), 1e-6)


def mesma_pessoa(src, speeches, rows, job=None, limit=60):
    """Trechos (início, duração) de um speaker que são da pessoa que vai ser regravada.

    A transcrição às vezes põe duas pessoas no mesmo speaker: na VSL 04, metade da amostra do H era um depoimento
    e a outra metade o narrador. A referência são as falas que serão trocadas (`rows`); sem elas, a voz que mais
    fala. None quando não dá para saber: quem chama usa os trechos como antes.
    """
    def read(windows, most):
        found = []
        for start, length in sorted(windows, key=lambda w: -w[1])[:most]:
            if job is not None and job.cancel:
                raise M.Cancelled()
            heard = vector(PV.decode(M.FFMPEG, src, start, min(length, 20)), job) if length >= 1.2 else None
            if heard is not None:
                found.append((start, length, heard))
        return found

    try:
        spoken = read(speeches, 30)
        wanted = read(rows, 12) or spoken
        if not spoken:
            return None
        # Centro: o trecho mais parecido com os outros, pesando pela duração, e os que combinam com ele.
        table = np.array([v for *_, v in wanted])
        weights = np.array([length for _, length, _ in wanted])
        seed = int(np.argmax(((table @ table.T) >= TOGETHER) @ weights))
        center = _unit(table[table @ table[seed] >= TOGETHER])
        chosen, total = [], 0
        for start, length, heard in spoken:
            if float(heard @ center) >= TOGETHER and total < limit:
                chosen.append((start, min(length, limit - total)))
                total += chosen[-1][1]
        return chosen if total >= 4 else None
    except M.Cancelled:
        raise
    except Exception:  # noqa: BLE001 - sem rede ou sem o motor: segue como antes
        return None


# ------------------------------------------------------------------ notas entre os speakers
def signature(out, samples):
    data = []
    for speaker, sample in sorted(samples.items()):
        file = Path(out) / (sample.get('arquivo') or '-')
        if file.is_file():
            stat = file.stat()
            data.append((speaker, sample['arquivo'], stat.st_mtime_ns, stat.st_size))
    return hashlib.sha256(repr((VERSION, data)).encode()).hexdigest()


def ler(out, samples):
    """Notas já calculadas para estas amostras, {speaker: {outro: nota}}. Vazio quando ainda não há."""
    try:
        data = json.loads((Path(out) / FILE).read_text(encoding='utf-8'))
        return data['notas'] if data['assinatura'] == signature(out, samples) else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def comparar(out, samples, job=None):
    """Calcula (ou reaproveita) as notas. Vazio quando o comparador não está disponível."""
    from . import trocas as T
    ready = ler(out, samples)
    if ready:
        return ready
    vectors = {}
    try:
        for speaker, sample in sorted(samples.items()):
            if job is not None:
                if job.cancel:
                    raise M.Cancelled()
                job.step = 'Comparando as vozes dos speakers'
            file = (Path(out) / (sample.get('arquivo') or '-')).resolve()
            if file.is_file() and file.is_relative_to(Path(out).resolve()):
                found = voice(file, job)
                if found is not None:
                    vectors[speaker] = found
    except M.Cancelled:
        raise
    except Exception:  # noqa: BLE001 - sem rede ou sem o motor: segue sem comparação
        return {}
    notes = {a: {b: round(float(u @ v), 3) for b, v in vectors.items() if b != a} for a, u in vectors.items()}
    T.write(Path(out) / FILE, {'assinatura': signature(out, samples), 'notas': notes})
    return notes


def parecidos(notes, speaker, least=SAME):
    """Outros speakers com nota a partir de `least`, do mais parecido para o menos."""
    return [other for other, note in sorted((notes.get(speaker) or {}).items(), key=lambda x: (-x[1], x[0])) if note >= least]
