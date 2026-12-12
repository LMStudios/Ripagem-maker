"""Projeto de demonstração da troca de potes: uma VSL curta, transcrita e pronta para praticar.

Nada é enviado a serviços externos e nenhum crédito é usado:
- a mídia é criada localmente (voz do sistema operacional quando existe; senão, áudio sintético);
- a transcrição já vem pronta, com os tempos de cada palavra;
- as falas novas do projeto de demonstração são geradas localmente pelo mesmo caminho.
"""
import array
import json
import math
import platform
import shutil
import subprocess
import sys
import tempfile
import uuid
import wave
from pathlib import Path

from . import armazenamento as S
from . import projetos as PROJ

PRODUTO = 'Vitaflex'
PRODUTO_NOVO = 'Nutrivo'
RATE = 24000
GAP_S = 0.45
LEAD_S = 0.6

# Roteiro curto com narrador (A) e depoimento (B), menções ao produto e uma oferta com kits e preços.
ROTEIRO = [
    ('A', 'Se você sente dores nas articulações todas as manhãs, preste atenção nos próximos minutos.'),
    ('A', 'Eu vou te mostrar como o Vitaflex ajudou milhares de pessoas a voltar a caminhar sem dor.'),
    ('B', 'Eu já tinha tentado de tudo. Quando comecei a tomar o Vitaflex, em duas semanas senti a diferença.'),
    ('A', 'O Vitaflex combina ingredientes naturais em uma cápsula simples de tomar todos os dias.'),
    ('B', 'Hoje eu subo escadas sem pensar duas vezes. Recomendo o Vitaflex para todo mundo.'),
    ('A', 'E hoje você pode garantir o kit de 6 potes do Vitaflex por apenas 49 dólares cada pote.'),
    ('A', 'Também temos o kit de 3 potes por 69 dólares e 1 pote por 79 dólares.'),
    ('A', 'Clique no botão abaixo e garanta o seu Vitaflex agora mesmo.'),
]

# Materiais dos takes: duas variações por kit para o sorteio não repetir o mesmo arquivo em seguida.
# PRODUTO sem quantidade cobre as menções que não citam kit (o sorteio pede pelo menos dois).
TAKES = [('1 POTE - V', '1'), ('1 POTE - H', '1'), ('3 POTES - V', '3'), ('3 POTES - H', '3'),
         ('6 POTES - V', '6'), ('6 POTES - H', '6'), ('PRODUTO - V', '1'), ('PRODUTO - H', '1')]
TAKE_COLORS = ['0x3b2f7a', '0x5b3df5', '0x1f6f5c', '0x2f8a6f', '0x7a2f4b', '0xa63d6b', '0x2d4f7a', '0x3d6ea6']


def _ffmpeg():
    from . import ml_core as M
    return M.FFMPEG


def is_demo(out):
    return bool(PROJ.read_meta(out).get('demonstracao'))


def existing():
    """Projeto de demonstração mais recente ainda íntegro, se houver."""
    rows = [p for p in PROJ.all_projects() if is_demo(p) and (p / 'resumo.json').is_file() and next(p.glob('_fonte.*'), None)]
    return max(rows, key=lambda p: p.stat().st_mtime, default=None)


# ------------------------------------------------------------------ áudio

def _run(cmd, timeout=120):
    return subprocess.run(cmd, check=True, capture_output=True, timeout=timeout,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def _to_wav(src, dst):
    _run([_ffmpeg(), '-y', '-v', 'error', '-i', str(src), '-ac', '1', '-ar', str(RATE), '-c:a', 'pcm_s16le', str(dst)])


def _system_voice(text, speaker, dst):
    """Voz do sistema operacional (macOS ou Windows). Levanta erro quando não há voz disponível."""
    system = platform.system()
    with tempfile.TemporaryDirectory() as tmp:
        if system == 'Darwin' and shutil.which('say'):
            raw = Path(tmp) / 'voz.aiff'
            voices = (['-v', 'Luciana'] if speaker == 'A' else ['-v', 'Felipe']), []
            for voice in voices:
                try:
                    _run(['say', *voice, '-r', '185', '-o', str(raw), text], timeout=60)
                    break
                except (OSError, subprocess.SubprocessError):
                    continue
            else:
                raise RuntimeError('Voz do sistema indisponível.')
        elif system == 'Windows':
            raw = Path(tmp) / 'voz.wav'
            script = ('Add-Type -AssemblyName System.Speech;'
                      '$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;'
                      '$v=$s.GetInstalledVoices()|Where-Object{$_.VoiceInfo.Culture.Name -like "pt*"};'
                      'if($v){$s.SelectVoice(($v|Select-Object -Index ([Math]::Min(%d,$v.Count-1))).VoiceInfo.Name)};'
                      '$s.Rate=%d;$s.SetOutputToWaveFile($env:RM_DEMO_OUT);$s.Speak($env:RM_DEMO_TEXT);$s.Dispose()'
                      % (0 if speaker == 'A' else 1, 1 if speaker == 'A' else 0))
            env = {**__import__('os').environ, 'RM_DEMO_OUT': str(raw), 'RM_DEMO_TEXT': text}
            subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', script], check=True,
                           capture_output=True, timeout=60, env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        else:
            raise RuntimeError('Voz do sistema indisponível.')
        if not raw.is_file() or raw.stat().st_size < 2000:
            raise RuntimeError('A voz do sistema não gerou áudio.')
        _to_wav(raw, dst)


def _synthetic_voice(text, speaker, dst, duration=None):
    """Áudio sintético: um tom curto por palavra, com altura diferente para cada speaker."""
    words = text.split()
    weights = [len(w) + 2 for w in words]
    total = duration or max(1.2, 0.075 * sum(weights))
    base = 196.0 if speaker == 'A' else 262.0
    samples = array.array('h')
    unit = total / sum(weights)
    for i, (word, weight) in enumerate(zip(words, weights)):
        length = weight * unit
        tone = max(0.06, length - 0.07)
        freq = base * (1.0 + 0.12 * ((i * 7) % 5) / 4)
        n = int(tone * RATE)
        fade = max(1, int(0.012 * RATE))
        for k in range(n):
            env = min(1.0, k / fade, (n - k) / fade)
            value = math.sin(2 * math.pi * freq * k / RATE) + 0.35 * math.sin(4 * math.pi * freq * k / RATE)
            samples.append(int(7000 * env * value))
        samples.extend([0] * int((length - tone) * RATE))
    _write_wav(dst, samples)


def _write_wav(dst, samples):
    with wave.open(str(dst), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.tobytes())


def _read_wav(path):
    with wave.open(str(path), 'rb') as w:
        data = array.array('h')
        data.frombytes(w.readframes(w.getnframes()))
    if sys.byteorder == 'big':
        data.byteswap()
    return data


def speak(text, speaker, dst, duration=None, prefer_system=True):
    """Gera a fala em WAV mono. Retorna 'sistema' ou 'sintetico'."""
    if prefer_system:
        try:
            _system_voice(text, speaker, dst)
            return 'sistema'
        except (OSError, RuntimeError, subprocess.SubprocessError):
            pass
    _synthetic_voice(text, speaker, dst, duration)
    return 'sintetico'


# ------------------------------------------------------------------ mídia e transcrição

def _words(text, speaker, start_ms, end_ms):
    tokens = text.split()
    weights = [len(t) + 1 for t in tokens]
    span = max(1, end_ms - start_ms)
    a = start_ms + span * 0.03
    usable = span * 0.94
    unit = usable / sum(weights)
    words, cursor = [], a
    for token, weight in zip(tokens, weights):
        length = weight * unit
        words.append({'text': token, 'start': int(round(cursor)), 'end': int(round(cursor + length * 0.9)),
                      'confidence': 0.98, 'speaker': speaker})
        cursor += length
    return words


def build_media(folder):
    """Cria o vídeo de demonstração e a transcrição correspondente. Retorna (vídeo, transcrição, tipo de voz)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    audio = array.array('h', [0] * int(LEAD_S * RATE))
    utterances, kinds = [], set()
    for i, (speaker, text) in enumerate(ROTEIRO):
        part = folder / f'fala_{i}.wav'
        kinds.add(speak(text, speaker, part))
        data = _read_wav(part)
        part.unlink(missing_ok=True)
        start = len(audio) / RATE
        audio.extend(data)
        end = len(audio) / RATE
        audio.extend([0] * int(GAP_S * RATE))
        start_ms, end_ms = int(start * 1000), int(end * 1000)
        words = _words(text, speaker, start_ms, end_ms)
        utterances.append({'speaker': speaker, 'start': words[0]['start'], 'end': words[-1]['end'], 'text': text,
                           'confidence': 0.98, 'words': words})
    audio.extend([0] * int(0.8 * RATE))
    wav = folder / 'demonstracao.wav'
    _write_wav(wav, audio)
    duration = len(audio) / RATE
    video = folder / 'VSL de demonstracao.mp4'
    _render_video(wav, video, duration)
    wav.unlink(missing_ok=True)
    raw = {'id': 'demonstracao', 'status': 'completed', 'language_code': 'pt', 'audio_duration': duration,
           'text': ' '.join(u['text'] for u in utterances), 'utterances': utterances,
           'words': [w for u in utterances for w in u['words']], 'demonstracao': True}
    return video, raw, 'sistema' if kinds == {'sistema'} else 'sintetico'


def _render_video(wav, dst, duration):
    """Fundo com um pote e o rótulo do produto antigo (a busca visual também tem o que encontrar)."""
    ff = _ffmpeg()
    base = ['-f', 'lavfi', '-i', f'color=c=0x15161c:s=1280x720:r=30:d={duration:.3f}', '-i', str(wav)]
    pot = ('drawbox=x=520:y=170:w=240:h=380:color=0xe9e4d8:t=fill,'
           'drawbox=x=545:y=140:w=190:h=40:color=0x5b3df5:t=fill,'
           'drawbox=x=520:y=290:w=240:h=130:color=0x5b3df5:t=fill')
    label = (",drawtext=text='VITAFLEX':fontcolor=white:fontsize=44:x=(w-text_w)/2:y=332,"
             "drawtext=text='Projeto de demonstracao · Ripagem Maker':fontcolor=0x9a9992:fontsize=26:x=(w-text_w)/2:y=640")
    tail = ['-c:a', 'aac', '-b:a', '128k', '-shortest', '-movflags', '+faststart', str(dst)]
    attempts = [(pot + label, ['-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p']),
                (pot, ['-c:v', 'libx264', '-preset', 'veryfast', '-pix_fmt', 'yuv420p']),
                (pot, ['-c:v', 'mpeg4', '-q:v', '4', '-pix_fmt', 'yuv420p'])]
    error = None
    for vf, codec in attempts:
        try:
            _run([ff, '-y', '-v', 'error', *base, '-vf', vf, *codec, *tail], timeout=300)
            return
        except subprocess.CalledProcessError as e:
            error = e
    raise RuntimeError('Não foi possível criar o vídeo de demonstração: '
                       + (error.stderr.decode('utf-8', 'replace').strip().splitlines() or ['ffmpeg'])[-1])


def build_takes(folder):
    """Vídeos curtos dos potes com a nomenclatura da equipe ([QUANTIDADE] POTE/POTES - V/H e PRODUTO - V/H)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    ff = _ffmpeg()
    for n, ((name, qty), color) in enumerate(zip(TAKES, TAKE_COLORS)):
        target = folder / (name + '.mp4')
        if target.exists():
            continue
        count = int(qty)
        boxes = ','.join(f'drawbox=x={610 + (k - count / 2) * 70:.0f}:y=260:w=60:h=200:color=0xe9e4d8:t=fill'
                         for k in range(count))
        text = f",drawtext=text='{name} · {PRODUTO_NOVO}':fontcolor=white:fontsize=40:x=(w-text_w)/2:y=560"
        duration = 8 + n % 3
        source = ['-f', 'lavfi', '-i', f'color=c={color}:s=1280x720:r=30:d={duration}']
        for vf, codec in ((boxes + text, ['-c:v', 'libx264', '-preset', 'veryfast']), (boxes, ['-c:v', 'libx264', '-preset', 'veryfast']),
                          (boxes, ['-c:v', 'mpeg4', '-q:v', '4'])):
            try:
                _run([ff, '-y', '-v', 'error', *source, '-vf', vf, *codec, '-pix_fmt', 'yuv420p', '-an', str(target)], timeout=120)
                break
            except subprocess.CalledProcessError:
                target.unlink(missing_ok=True)
        else:
            raise RuntimeError('Não foi possível criar os takes de demonstração.')
    return folder


def mark(out, voice_kind):
    """Marca o projeto como demonstração e prepara a pasta de takes dentro dele."""
    takes = build_takes(Path(out) / 'Takes de demonstracao')
    from . import visuais as VIS
    # A pasta dos takes já vem escolhida; recortes de até 6 s dispensam combinar vídeos inteiros na janela.
    VIS.write(out, VIS.load(out) | {'root': str(takes), 'modo_takes': 'recortes'})
    PROJ.write_meta(out, demonstracao=True, voz_demonstracao=voice_kind, pasta_takes=str(takes),
                    nome='Demonstração · ' + PRODUTO + PROJ.ARROW + PRODUTO_NOVO)


def info(out):
    meta = PROJ.read_meta(out)
    return {'demonstracao': bool(meta.get('demonstracao')), 'pasta_takes': meta.get('pasta_takes', ''),
            'voz': meta.get('voz_demonstracao', 'sintetico'), 'produto': PRODUTO, 'produto_novo': PRODUTO_NOVO}


# ------------------------------------------------------------------ falas novas sem créditos

def submit_voices(out, options):
    """Gera as falas selecionadas localmente, pelo mesmo fluxo da geração real (progresso, encaixe e aprovação)."""
    from . import ml_core as M
    from . import trocas as T
    from . import vozes as V
    rows = V.selected_rows(T.load(out), options, out)
    prefer_system = info(out)['voz'] == 'sistema'

    def run(job, out=out):
        out = Path(out)
        plan = T.load(out)
        results = []
        for i, row in enumerate(rows):
            if job.cancel:
                raise M.Cancelled()
            current = next((r for r in plan['itens'] if r['id'] == row['id']), row)
            job.step = f'Gerando frase {i + 1} de {len(rows)} · Speaker {current["speaker"]} · demonstração'
            job.pct = i / max(1, len(rows))
            job.progress = {'tipo': 'vozes', 'fase': 'Gerando áudio de demonstração', 'processadas': i, 'total': len(rows),
                            'frase': next((n for n, r in enumerate(plan['itens'], 1) if r['id'] == row['id']), None),
                            'speaker': current['speaker'], 'erros': sum('erro' in r for r in results), 'reutilizadas': 0}
            try:
                window = max(0.8, (current['fim_ms'] - current['inicio_ms']) / 1000)
                ratio = len(current['novo']) / max(1, len(current.get('original') or current['novo']))
                path = T.audio_path(out, current, 'GERADO', '.wav')
                speak(current['novo'], current['speaker'] if current['speaker'] in ('A', 'B') else 'A', path,
                      duration=window * min(1.08, max(0.85, ratio)) * 0.97, prefer_system=prefer_system)
                audio = T.fit(job, out, current, path, options.get('autofit', True), allow_short=True)
                audio.update(provider='demonstracao', model='local', voice_id='demonstracao', texto_enviado=current['novo'],
                             contexto_usado=False)
                T.record_audio(out, current['id'], audio)
                results.append({'id': current['id'], 'status': audio['status']})
            except M.Cancelled:
                raise
            except Exception as error:  # noqa: BLE001 - cada frase é independente
                results.append({'id': row['id'], 'speaker': row['speaker'], 'erro': str(error)})
            job.result = {'resultados': results, 'avisos': []}
        job.pct = 1
        job.progress = {'tipo': 'vozes', 'fase': 'Concluído', 'processadas': len(rows), 'total': len(rows),
                        'frase': None, 'speaker': '', 'erros': sum('erro' in r for r in results), 'reutilizadas': 0}
        job.step = 'Falas de demonstração prontas — ouça e aprove os áudios'
        return {'resultados': results, 'avisos': ['Projeto de demonstração: falas geradas neste computador, sem créditos.'],
                'cobranca': 'Nenhum crédito foi usado.'}

    return M.submit('vozes', 'Gerar falas de demonstração', run, 'render',
                    dedupe_key=T.digest([str(Path(out).resolve()), 'demonstracao', [[r['id'], r['novo'], r['speaker']] for r in rows]]),
                    out=str(out))


def staging_folder():
    folder = S.PROJECT / '.uploads' / 'demonstracao'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def prepare_upload():
    """Mídia e transcrição para app.run_job: (arquivo, transcrição, tipo de voz, nome original)."""
    staging = staging_folder()
    video, raw, kind = build_media(staging)
    upload = staging.parent / (uuid.uuid4().hex + video.suffix)
    shutil.move(str(video), str(upload))
    (staging / 'transcricao.json').write_text(json.dumps(raw, ensure_ascii=False), encoding='utf-8')
    return upload, raw, kind, 'VSL de demonstração.mp4'
