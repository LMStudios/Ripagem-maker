"""Motor de render próprio (FFmpeg), independente do Premiere.

A prévia e o vídeo final saem da MESMA lista de cortes (cortes.py), que também gera o XML opcional.
O que muda entre eles é só o perfil:
- previa: proxy 540p, codificação rápida, para a tela remota;
- final: arquivo de trabalho na resolução, proporção e FPS da VSL original, alta qualidade.

Vídeo em segmentos: cada segmento tem uma chave (perfil, codificador, fonte, quadros, camadas que o
tocam). Segmento com a mesma chave já gravado é reaproveitado; por isso uma correção refaz só os
segmentos afetados e uma interrupção recomeça de onde parou. Cada segmento é gravado num temporário e
renomeado ao terminar. O áudio é mixado inteiro (rápido) e unido ao vídeo sem recodificar.
"""
import os
import platform
import subprocess
from pathlib import Path

from ..ml_core import FFMPEG
from .adaptadores import rodar, sondar
from .estado import digest

VERSAO_RENDER = 'render-3'
SEGMENTO_MAX_S = 20.0
_HW = {}


class Interrompido(Exception):
    pass


# ------------------------------------------------------------------ codificador

def _testar(args):
    try:
        r = subprocess.run([FFMPEG, '-hide_banner', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=s=640x360:r=30:d=0.3',
                            *args, '-pix_fmt', 'yuv420p', '-f', 'null', '-'], capture_output=True, timeout=30)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def hardware_disponivel():
    """Codificador por hardware que grava de fato (testado uma vez). RIPAGEM_RENDER_HW=0 força o software."""
    if os.environ.get('RIPAGEM_RENDER_HW') == '0':
        return None
    if 'hw' not in _HW:
        escolhido = None
        if platform.system() == 'Darwin' and _testar(['-c:v', 'h264_videotoolbox', '-b:v', '2M']):
            escolhido = 'h264_videotoolbox'
        else:
            try:
                from ..ml_core import nvenc_available
                if nvenc_available():
                    escolhido = 'h264_nvenc'
            except Exception:  # noqa: BLE001
                escolhido = None
        _HW['hw'] = escolhido
    return _HW['hw']


def codificador(perfil, info, forcar_software=False):
    """Argumentos de vídeo. Final: bitrate alvo acima do original para não perder qualidade na recodificação."""
    if perfil == 'previa':
        return 'libx264', ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '26']
    hw = None if forcar_software else hardware_disponivel()
    fonte_kbps = max(2000, int((info.get('bitrate_video') or 0) / 1000))
    alvo = max(fonte_kbps * 2, 6000 if (info['largura'] or 0) * (info['altura'] or 0) >= 1280 * 720 else 4000)
    if hw == 'h264_videotoolbox':
        return hw, ['-c:v', hw, '-b:v', f'{alvo}k', '-maxrate', f'{int(alvo * 1.5)}k', '-profile:v', 'high']
    if hw == 'h264_nvenc':
        return hw, ['-c:v', hw, '-preset', 'p5', '-tune', 'hq', '-rc', 'vbr', '-cq', '18', '-b:v', '0']
    return 'libx264', ['-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-profile:v', 'high']


# ------------------------------------------------------------------ segmentos

def limites(cortes, fps, total_quadros, maximo_s=SEGMENTO_MAX_S):
    """Fronteiras em quadros: bordas das camadas de vídeo (V2…) e, no máximo, a cada `maximo_s`.
    Bordas de áudio não dividem o vídeo: o áudio é mixado à parte."""
    marcas = {0, total_quadros}
    for c in cortes:
        if c['faixa'].startswith('V') and c['faixa'] != 'V1':  # só camadas de vídeo dividem o vídeo
            marcas.add(min(total_quadros, max(0, round(c['inicio'] * fps))))
            marcas.add(min(total_quadros, max(0, round(c['fim'] * fps))))
    marcas = sorted(marcas)
    passo = max(1, round(maximo_s * fps))
    saida = []
    for a, b in zip(marcas, marcas[1:]):
        while b - a > passo:
            saida.append((a, a + passo))
            a += passo
        if b > a:
            saida.append((a, b))
    return saida


def _camadas(cortes, a_s, b_s):
    return [c for c in cortes if c['faixa'] not in ('V1', 'A1', 'A2') and c['inicio'] < b_s and c['fim'] > a_s]


def _video_segmento(fonte, info, a, b, camadas, args, destino):
    fps = info['fps']
    ini = a / fps
    entradas = ['-ss', f'{ini:.6f}', '-i', str(fonte)]
    filtros, atual = [], '[0:v]'
    w, h = info['largura'], info['altura']
    meio = 0.5 / fps  # liga e desliga no quadro exato: [início, fim) com meio quadro de folga
    for j, c in enumerate(sorted(camadas, key=lambda c: int(c['faixa'][1:]))):
        entradas += ['-loop', '1', '-i', c['imagem']]
        quando = f"enable='gte(t,{c['inicio'] - ini - meio:.6f})*lt(t,{c['fim'] - ini - meio:.6f})'"
        if c.get('quadro_inteiro'):
            filtros.append(f'[{j + 1}:v]scale={w}:{h}[c{j}]')
            filtros.append(f"{atual}[c{j}]overlay=x=0:y=0:shortest=0:{quando}[v{j}]")
        else:
            lado = int(min(w, h) * 0.42)
            filtros.append(f'[{j + 1}:v]scale={lado}:-1[c{j}]')
            filtros.append(f"{atual}[c{j}]overlay=x=W-w-{w // 25}:y={h // 12}:shortest=0:{quando}[v{j}]")
        atual = f'[v{j}]'
    filtros.append(f'{atual}format=yuv420p[vout]')
    tmp = destino.with_name('.' + destino.name + '.parcial.mp4')
    rodar([FFMPEG, '-v', 'error', '-y', *entradas, '-filter_complex', ';'.join(filtros), '-map', '[vout]', '-an',
           '-frames:v', str(b - a), '-r', info.get('fps_frac') or f'{fps}', '-fps_mode', 'cfr', *args, '-video_track_timescale', '90000',
           str(tmp)])
    os.replace(tmp, destino)


def _audio(cortes, fonte, duracao, destino):
    """Mixa A1 (trechos do áudio original) e A2 (vozes novas) no tempo da sequência."""
    entradas, filtros, rotulos = ['-i', str(fonte)], [], []
    for i, c in enumerate(c for c in cortes if c['faixa'] == 'A1'):
        filtros.append(f'[0:a]atrim={c["entrada"]}:{c["saida"]},asetpts=PTS-STARTPTS,aresample=48000,'
                       f'adelay={int(round(c["inicio"] * 1000))}:all=1[a1_{i}]')
        rotulos.append(f'[a1_{i}]')
    idx = 1
    for c in (c for c in cortes if c['faixa'] == 'A2'):
        entradas += ['-i', c['midia']]
        filtros.append(f'[{idx}:a]atrim=0:{c["saida"]},asetpts=PTS-STARTPTS,aresample=48000,'
                       f'adelay={int(round(c["inicio"] * 1000))}:all=1[a2_{idx}]')
        rotulos.append(f'[a2_{idx}]')
        idx += 1
    if not rotulos:
        filtros.append(f'anullsrc=r=48000:cl=stereo,atrim=0:{duracao}[mix]')
    else:
        filtros.append(''.join(rotulos) + f'amix=inputs={len(rotulos)}:normalize=0:dropout_transition=0,'
                       f'apad,atrim=0:{duracao:.6f}[mix]')
    tmp = destino.with_name('.' + destino.name + '.parcial.wav')
    rodar([FFMPEG, '-v', 'error', '-y', *entradas, '-filter_complex', ';'.join(filtros), '-map', '[mix]',
           '-c:a', 'pcm_s24le', '-ar', '48000', str(tmp)])
    os.replace(tmp, destino)


def renderizar(estado, perfil, pasta, *, controle=None, progresso=None, legenda=None):
    """Renderiza o perfil pedido. `controle()` levanta Interrompido para pausar/cancelar entre segmentos;
    `progresso(dict)` recebe o andamento. Devolve o manifesto (arquivo, segmentos, codificador, reuso)."""
    fonte_info = estado['fonte']
    fonte = Path(fonte_info['proxy'] if perfil == 'previa' else fonte_info['arquivo'])
    info = sondar(fonte)
    info['bitrate_video'] = fonte_info.get('bitrate_video')
    fps = fonte_info['fps']
    info['fps'] = fps
    total = round(fonte_info['duracao'] * fps)
    duracao = total / fps
    cortes = estado['cortes']
    pasta = Path(pasta)
    segs_dir = pasta / perfil
    segs_dir.mkdir(parents=True, exist_ok=True)
    id_fonte = fonte_info.get('sha256') or fonte_info.get('identidade_original')
    forcar_sw = False
    while True:
        nome_cod, args = codificador(perfil, info, forcar_sw)
        partes = limites(cortes, fps, total)
        manifesto, reusados = [], 0
        try:
            for i, (a, b) in enumerate(partes):
                if controle:
                    controle()
                camadas = _camadas(cortes, a / fps, b / fps)
                chave = digest(VERSAO_RENDER, perfil, nome_cod, args, id_fonte, a, b,
                               [(c['faixa'], c['midia'], c['inicio'], c['fim'], c.get('imagem'), c.get('imagem_sha')) for c in camadas])
                destino = segs_dir / f'seg-{a:08d}-{chave[:12]}.mp4'
                if destino.exists():
                    reusados += 1
                else:
                    _video_segmento(fonte, info, a, b, camadas, args, destino)
                manifesto.append({'inicio_q': a, 'fim_q': b, 'chave': chave, 'arquivo': str(destino),
                                  'camadas': [c['id'] for c in camadas]})
                if progresso:
                    progresso({'perfil': perfil, 'segmento': i + 1, 'total': len(partes), 'codificador': nome_cod,
                               'reusados': reusados})
            break
        except RuntimeError:
            if nome_cod in ('libx264',) or forcar_sw:
                raise
            forcar_sw = True  # o hardware recusou: refaz tudo no software (segmentos misturados não se unem)

    lista = segs_dir / 'lista.txt'
    lista.write_text(''.join(f"file '{Path(m['arquivo']).name}'\n" for m in manifesto), encoding='utf-8')
    video = segs_dir / 'video.mp4'
    rodar([FFMPEG, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(lista), '-c', 'copy', str(video)])
    audio = segs_dir / 'audio.wav'
    _audio(cortes, fonte, duracao, audio)
    chave_final = digest(VERSAO_RENDER, perfil, [m['chave'] for m in manifesto], cortes,
                         Path(legenda).read_text(encoding='utf-8') if legenda else None)
    nome = ('previa' if perfil == 'previa' else 'final') + f'-{chave_final[:10]}.mp4'
    destino = pasta / nome
    tmp = pasta / ('.' + nome + '.parcial.mp4')
    entradas = ['-i', str(video), '-i', str(audio)]
    mapas = ['-map', '0:v:0', '-map', '1:a:0']
    extra = []
    if legenda:
        entradas += ['-i', str(legenda)]
        mapas += ['-map', '2:s:0']
        extra = ['-c:s', 'mov_text', '-metadata:s:s:0', 'language=por']
    canais = str(max(1, min(2, fonte_info.get('canais') or 2)))
    rodar([FFMPEG, '-v', 'error', '-y', *entradas, *mapas, '-c:v', 'copy', '-c:a', 'aac',
           '-b:a', '128k' if perfil == 'previa' else '256k', '-ac', canais, '-ar', '48000', *extra,
           '-t', f'{duracao:.6f}', '-movflags', '+faststart', str(tmp)])
    os.replace(tmp, destino)
    # Limpeza: só ficam os segmentos usados por este render (os outros foram substituídos).
    usados = {Path(m['arquivo']).name for m in manifesto}
    for velho in segs_dir.glob('seg-*.mp4'):
        if velho.name not in usados:
            velho.unlink(missing_ok=True)
    video.unlink(missing_ok=True)
    return {'arquivo': str(destino), 'segmentos': manifesto, 'codificador': nome_cod, 'reusados': reusados,
            'renderizados': len(manifesto) - reusados, 'quadros': total, 'fps': fps}
