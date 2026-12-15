"""Comparador antes/depois de uma troca: o mesmo trecho com o áudio original e com a fala nova.

As duas versões incluem alguns segundos de contexto e seguem as regras da montagem final
(montagem.audio_mix): o original toca até a margem antes da frase, a fala nova ocupa a janela
da frase (ou a própria duração, no modo de espaço adicional) e o original volta no fim da frase.
"""
import math
from pathlib import Path
from types import SimpleNamespace

from . import ml_core as M
from . import montagem as MT
from . import trocas as T

CONTEXT_S = 2.0


def _layout(plan, row, info, context_s):
    """Pontos de corte em segundos do original e a duração da fala nova na versão B."""
    fps = info['fps']
    a, b = round(row['inicio_ms'] / 1000 * fps), round(row['fim_ms'] / 1000 * fps)
    # Trocas vizinhas com áudio pronto limitam o contexto, como na montagem.
    others = [r for r in plan['itens'] if r is not row and (r.get('audio') or {}).get('fit')]
    previous = max([round(r['fim_ms'] / 1000 * fps) for r in others if round(r['fim_ms'] / 1000 * fps) <= a], default=0)
    following = min([round(r['inicio_ms'] / 1000 * fps) for r in others if round(r['inicio_ms'] / 1000 * fps) >= b],
                    default=round(info['duration'] * fps))
    left = MT.mute_start(a, max(previous, MT.price_start_frame(plan, fps)), fps)
    start = max(previous, left - round(context_s * fps))
    end = min(following, b + round(context_s * fps))
    if plan.get('modo_duracao', 'fixo') == 'expandir':
        new_frames = max(b - a, math.ceil(row['audio']['duracao_s'] * fps - 1e-3))
    else:
        new_frames = b - a
    return {'fps': fps, 'inicio': start / fps, 'margem': left / fps, 'fim_frase': b / fps, 'fim': end / fps,
            'nova_s': new_frames / fps}


def compare(out, row_id, context_s=CONTEXT_S):
    out = Path(out)
    plan = T.load(out)
    row = next((r for r in plan['itens'] if r['id'] == row_id), None)
    if row is None:
        raise ValueError('Frase não encontrada neste projeto.')
    fit = (row.get('audio') or {}).get('fit')
    if not fit or not (out / fit).is_file():
        raise ValueError('Gere ou importe o áudio desta frase para comparar.')
    source = T.source(out)
    info = T.probe(source)
    fit_path = out / fit
    if not row['audio'].get('duracao_s'):
        row = dict(row, audio=dict(row['audio'], duracao_s=T.probe(fit_path, False)['duration']))
    cut = _layout(plan, row, info, context_s)
    stat = fit_path.stat()
    key = T.digest([*T.source_identity(source), str(fit_path.name), stat.st_size, stat.st_mtime_ns, cut, 'comparador-1'])
    folder = out / 'trocas' / 'comparacoes'
    folder.mkdir(parents=True, exist_ok=True)
    before, after = folder / f'{key}_A_original.m4a', folder / f'{key}_B_troca.m4a'
    job = SimpleNamespace(cancel=False, proc=None, log=[])
    common = ['-vn', '-ac', '2', '-ar', '48000', *M.aac_args(str(before))]
    if not before.is_file():
        tmp = before.with_name('.' + before.name)
        M.run_proc(job, [M.FFMPEG, '-y', '-v', 'error', '-ss', f"{cut['inicio']:.6f}", '-t', f"{cut['fim'] - cut['inicio']:.6f}",
                         '-i', str(source), '-map', '0:a:0', *common, '-f', 'mp4', str(tmp)])
        tmp.replace(before)
    if not after.is_file():
        tmp = after.with_name('.' + after.name)
        inputs, chains = [], []
        pieces = [(cut['inicio'], cut['margem']), (None, cut['nova_s']), (cut['fim_frase'], cut['fim'])]
        for a, b in pieces:
            length = b - (a or 0)
            if length <= 1e-4:
                continue
            index = inputs.count('-i')
            if a is None:  # a fala nova, completada com silêncio até a janela da frase
                inputs += ['-i', str(fit_path)]
                chain = f'[{index}:a:0]apad,atrim=duration={length:.6f}'
            else:
                inputs += ['-ss', f'{a:.6f}', '-t', f'{length:.6f}', '-i', str(source)]
                chain = f'[{index}:a:0]atrim=duration={length:.6f}'
            chains.append(chain + f',aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS[p{len(chains)}]')
        graph = ';'.join(chains) + ';' + ''.join(f'[p{i}]' for i in range(len(chains))) + f'concat=n={len(chains)}:v=0:a=1[out]'
        M.run_proc(job, [M.FFMPEG, '-y', '-v', 'error', *inputs, '-filter_complex', graph, '-map', '[out]',
                         *M.aac_args(str(after)), '-f', 'mp4', str(tmp)])
        tmp.replace(after)
    antes = cut['margem'] - cut['inicio']
    return {
        'id': row_id,
        'original': str(before.relative_to(out)), 'troca': str(after.relative_to(out)),
        # Marcas para o player trocar de versão sem perder o ponto: contexto antes, trecho trocado, contexto depois.
        'antes_s': round(antes, 3),
        'trecho_original_s': round(cut['fim_frase'] - cut['margem'], 3),
        'trecho_novo_s': round(cut['nova_s'], 3),
        'depois_s': round(cut['fim'] - cut['fim_frase'], 3),
        'inicio_original_s': round(cut['inicio'], 3),
    }
