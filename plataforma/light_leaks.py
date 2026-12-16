"""Light leak curto no começo e no fim de cada bloco de takes, para a entrada e a saída não ficarem secas.

Um bloco é uma sequência de takes sem buraco entre eles. Cada leak dura LEAK_S, centrado no corte, numa
trilha de vídeo acima dos takes (o editor move ou apaga no Premiere). Leaks a menos de MIN_GAP_S um do outro
ficam só no primeiro. Os modelos vêm com o app (luz quente com fundo transparente); se a pasta de takes, ou a
pasta acima dela, tiver uma subpasta "light leaks" (ou "transições"), os vídeos de lá são usados no lugar.
"""
import random
import re
from pathlib import Path

from . import fechamento as FC, ml_core as M, trocas as T

LEAK_S = .8
MIN_GAP_S = .5
BRIDGE_S = .1
WHOOSH_GAIN = .35  # cerca de -9 dB: acompanha a luz sem cobrir a fala
VERSION = 'leak-2'
FOLDER = re.compile(r'(?:light[ _-]?leaks?|leaks?|transi(?:c|ç)(?:ao|ão|oes|ões)|transitions?)', re.I)
VIDEO = {'.mov', '.mp4', '.m4v', '.webm', '.mkv', '.avi'}

# Trajetória e cor de cada modelo interno: (x inicial, x final, altura, laranja das bordas, segunda luz).
BUILTIN = (
    (.05, .95, .30, 95, (.95, .25, .85)),
    (.95, .05, .40, 70, (.10, .70, .15)),
    (.20, .80, .65, 120, (.80, .10, .20)),
)


def is_leak_folder(name):
    return bool(FOLDER.fullmatch(str(name).strip()))


def blocks(intervals, fps):
    """Junta takes encostados (até BRIDGE_S de folga) em blocos."""
    result = []
    for a, b in sorted(intervals):
        if b <= a:
            continue
        if result and a - result[-1][1] <= round(BRIDGE_S * fps):
            result[-1][1] = max(result[-1][1], b)
        else:
            result.append([a, b])
    return [tuple(x) for x in result]


def placements(block_list, total, fps):
    """Leaks centrados na entrada e na saída de cada bloco, sem sobrar um em cima do outro."""
    length = max(2, round(LEAK_S * fps))
    gap = round(MIN_GAP_S * fps)
    result = []
    for a, b in block_list:
        for center, moment in ((a, 'entrada'), (b, 'saida')):
            if center <= 0 or center >= total:
                continue
            start = max(0, min(total - length, center - length // 2))
            if result and start < result[-1][1] + gap:
                continue
            result.append((start, min(total, start + length), moment))
    return result


def _ffmpeg(job, args):
    M.run_proc(job, [M.FFMPEG, '-y', '-v', 'error', *args])


def _size(info):
    return info['width'] - info['width'] % 2, info['height'] - info['height'] % 2


def builtin(job, info, index):
    """Modelo interno no tamanho e na cadência da sequência, gerado uma vez e reaproveitado."""
    w, h = _size(info)
    fps = info['fps']
    frames = max(2, round(LEAK_S * fps))
    folder = M.WS / 'componentes' / 'light_leaks'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{VERSION}-{index}-{w}x{h}-{T.digest([fps])[:8]}.mov"
    if target.is_file():
        return target
    x0, x1, y, orange, (u0, u1, v) = BUILTIN[index % len(BUILTIN)]
    d = frames / fps
    envelope = f"sin(PI*T/{d:.6f})^1.4"
    one = f"exp(-(pow(X-W*({x0}+{x1 - x0}*T/{d:.6f}),2)/(2*pow(W*0.28,2))+pow(Y-H*{y},2)/(2*pow(H*0.5,2))))"
    two = f"exp(-(pow(X-W*({u0}+{u1 - u0}*T/{d:.6f}),2)/(2*pow(W*0.22,2))+pow(Y-H*{v},2)/(2*pow(H*0.4,2))))"
    level = f"st(0,{envelope});st(4,ld(0)*(1-exp(-1.6*({one}+0.6*{two}))))"
    # Bordas laranja-avermelhadas e miolo quase branco; transparente onde a luz é fraca, como um leak de verdade.
    geq = (f"geq=r='255':g='{level};{orange}+{235 - orange}*pow(ld(4),1.6)':b='{level};25+160*pow(ld(4),3)'"
           f":a='{level};255*0.8*pow(ld(4),1.25)'")
    tmp = target.with_name(target.stem + '.tmp.mov')
    try:
        _ffmpeg(job, ['-f', 'lavfi', '-i', f'color=black:s=480x270:r={fps}:d={d:.6f},format=rgba', '-vf',
                      f'{geq},scale={w}:{h}:flags=bicubic,gblur=sigma=8,format=yuva444p10le', '-frames:v', str(frames),
                      '-c:v', 'prores_ks', '-profile:v', '4444', '-pix_fmt', 'yuva444p10le', '-an', str(tmp)])
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return target


def whoosh(job):
    """Whoosh curto feito no próprio computador (ruído filtrado, sobe e desce), no mesmo tempo do light leak."""
    folder = M.WS / 'componentes' / 'light_leaks'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / 'whoosh-1.wav'
    if target.is_file():
        return target
    tmp = target.with_name('whoosh-1.tmp.wav')
    # Três faixas de ruído com picos em tempos diferentes: grave, médio e agudo passam como um movimento.
    bands = ((1, 'highpass=f=120,lowpass=f=500', .30, .9), (2, 'highpass=f=500,lowpass=f=1800', .40, .8), (3, 'highpass=f=1800,lowpass=f=6500', .46, .35))
    chains = [f"anoisesrc=r=48000:c=pink:a=0.8:d={LEAK_S}:s={seed},{band},volume='{gain}*exp(-pow((t-{peak})/0.13,2))*min(1,({LEAK_S}-t)/0.12)*min(1,t/0.05)':eval=frame[w{seed}]"
              for seed, band, peak, gain in bands]
    graph = ';'.join(chains) + ";[w1][w2][w3]amix=inputs=3:normalize=0,volume=4.5,alimiter=limit=0.9:level=0,aformat=channel_layouts=stereo[a]"
    try:
        _ffmpeg(job, ['-filter_complex', graph, '-map', '[a]', '-t', str(LEAK_S), '-c:a', 'pcm_s16le', str(tmp)])
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return target


def custom_files(root):
    """Vídeos de light leak da equipe: subpasta da pasta de takes ou da pasta acima dela."""
    if not root:
        return []
    found = []
    for parent in dict.fromkeys([Path(root), Path(root).parent]):
        try:
            folders = [p for p in parent.iterdir() if p.is_dir() and is_leak_folder(p.name)]
        except OSError:
            continue
        for folder in folders:
            found += sorted(p for p in folder.rglob('*') if p.is_file() and p.suffix.lower() in VIDEO and not p.name.startswith(('.', '~')))
    return found[:30]


def custom(job, out, file, info):
    """Leak da equipe (gravado sobre preto) com a parte clara como transparência: funciona por cima de qualquer trilha."""
    w, h = _size(info)
    fps = info['fps']
    frames = max(2, round(LEAK_S * fps))
    stat = file.stat()
    folder = Path(out) / 'trocas' / 'visuais' / 'light_leaks'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (T.digest([VERSION, str(file), stat.st_size, stat.st_mtime_ns, w, h, fps]) + '.mov')
    if target.is_file():
        return target
    duration = T.probe(file, False)['duration']
    start = max(0, (duration - frames / fps) / 2)
    tmp = target.with_name(target.stem + '.tmp.mov')
    graph = (f'[0:v]fps={fps},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,format=yuv444p,split[c][l];'
             '[l]format=gray,curves=all=0/0 0.5/0.85 1/1[a];[c][a]alphamerge,format=yuva444p10le[v]')
    try:
        _ffmpeg(job, ['-ss', f'{start:.3f}', '-i', str(file), '-filter_complex', graph, '-map', '[v]', '-frames:v', str(frames),
                      '-c:v', 'prores_ks', '-profile:v', '4444', '-pix_fmt', 'yuva444p10le', '-an', str(tmp)])
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return target


def sources(job, out, info):
    root = ''
    try:
        from . import visuais as VIS
        root = VIS.load(out).get('root') if VIS.path(out).exists() else ''
    except (OSError, ValueError):
        root = ''
    files = []
    for file in custom_files(root):
        try:
            files.append(custom(job, out, file, info))
        except (OSError, ValueError, RuntimeError):
            continue  # um arquivo ruim da pasta não tira os outros
    return files or [builtin(job, info, i) for i in range(len(BUILTIN))]


def layout(job, out, overlays, changes, frames, info):
    """Peças de light leak no tempo anterior ao fechamento, como os takes: o XML e o vídeo final fecham igual."""
    if not info.get('video') or not overlays or not info.get('width') or not info.get('height'):
        return []
    fps = info['fps']
    closures = FC.windows(changes, fps)
    total = FC.position(frames, closures)
    spots = placements(blocks([(FC.position(v['start'], closures), FC.position(v['end'], closures)) for v in overlays], fps), total, fps)
    if not spots:
        return []
    files = sources(job, out, info)
    rng = random.Random(T.digest([T.path_text(T.source(out)), VERSION]))
    result, last = [], None
    for a, b, moment in spots:
        options = [f for f in files if f != last] or files
        chosen = rng.choice(options)
        last = chosen
        for lo, hi, source_in in FC.expand(a, b, closures):
            result.append({'path': chosen, 'start': lo, 'end': hi, 'in': source_in, 'light_leak': True, 'momento': moment})
    return result
