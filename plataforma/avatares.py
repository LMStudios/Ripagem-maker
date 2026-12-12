"""Speaker em cena → avatar HeyGen: take com lip-sync da fala nova, sempre aprovado pelo editor.

Estado em trocas/avatares/estado.json (fora do plano: a reconstrução da lista descarta campos novos).
Um take só entra no XML, nas prévias e nos vídeos com legenda quando está aprovado e continua
atual: mesmo áudio encaixado (caminho, tamanho e data), mesmo texto, mesmo modo de duração e o
mesmo vídeo de origem. Nada aqui aprova um take automaticamente.
"""
import datetime
import math
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from urllib.parse import quote

from . import ml_core as M
from . import trocas as T

FOLDER = 'trocas/avatares'
SYNC_LIMIT_MS = 300
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
HISTORY_LIMIT = 12
ACTIVE = ('na_fila', 'executando')


def _H():
    """Cliente HeyGen (importado só quando usado; os testes trocam por um falso)."""
    from . import heygen
    return heygen


def folder(out): return Path(out) / FOLDER


def path(out): return folder(out) / 'estado.json'


def load(out):
    import json
    file = path(out)
    try:
        data = json.loads(file.read_text(encoding='utf-8')) if file.is_file() else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault('autorizacoes', {})
    data.setdefault('linhas', {})
    return data


def _write(out, data): T.write(path(out), data)


def _now(): return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


def _stamp(file):
    try:
        stat = Path(file).stat()
    except OSError:
        return None
    return [stat.st_size, stat.st_mtime_ns]


def _rel(out, file): return Path(file).resolve().relative_to(Path(out).resolve()).as_posix()


def _url(out, rel): return '/files/' + quote(Path(out).name) + '/' + quote(str(rel))


def _number(plan, rid): return next((i for i, r in enumerate(plan['itens'], 1) if r['id'] == rid), 0)


def _speaker_ok(row): return row.get('speaker') not in (None, '', 'A_CONFIRMAR') and not row.get('speaker_pendente')


def _audio_ok(out, plan, row):
    """Mesmos testes da conferência 'coberta': fala e áudio aprovados, atuais e encaixados."""
    audio = row.get('audio') or {}
    return bool(row.get('aprovado') and audio.get('aprovado') and audio.get('fit') and (Path(out) / audio['fit']).is_file()
                and audio.get('texto_hash') == T.digest([row['novo'], row['speaker']])
                and audio.get('modo_duracao', 'fixo') == plan.get('modo_duracao', 'fixo'))


def _frames(out, rows, info):
    """Duração de cada take em quadros: a mesma da fala nova em A3 (e.end - e.start)."""
    if not rows:
        return {}
    from . import montagem as MT
    return {e['row']['id']: e['end'] - e['start'] for e in MT.edits(out, rows, info)}


def _snapshot(out, plan, row):
    audio = row['audio']
    return {'audio_fit': audio['fit'], 'audio_stamp': _stamp(Path(out) / audio['fit']), 'texto_hash': audio['texto_hash'],
            'modo_duracao': plan.get('modo_duracao', 'fixo'), 'fonte': T.source_identity(T.source(out))}


def _current(out, plan, row, rec, source_id=None):
    """O take continua valendo para a fala aprovada atual?"""
    if not row or not row.get('aprovado') or not rec.get('arquivo'):
        return False
    audio = row.get('audio') or {}
    if source_id is None:
        try:
            source_id = T.source_identity(T.source(out))
        except (ValueError, OSError):
            return False
    return bool(audio.get('fit') and audio['fit'] == rec.get('audio_fit')
                and _stamp(Path(out) / audio['fit']) == rec.get('audio_stamp')
                and audio.get('texto_hash') == rec.get('texto_hash') == T.digest([row['novo'], row['speaker']])
                and audio.get('modo_duracao', 'fixo') == plan.get('modo_duracao', 'fixo') == rec.get('modo_duracao')
                and source_id == rec.get('fonte') and (Path(out) / rec['arquivo']).is_file())


def record_signature(out, rec):
    """Assinatura do take: arquivo (tamanho e data), áudio encaixado, vídeo de origem e quadros."""
    file = Path(out) / rec['arquivo'] if rec.get('arquivo') else None
    return T.digest(['avatar-1', rec.get('arquivo'), _stamp(file) if file else None, rec.get('audio_fit'), rec.get('audio_stamp'),
                     rec.get('fonte'), rec.get('frames')])


def _approved_records(out, plan=None):
    out = Path(out)
    if not path(out).is_file():
        return {}
    data = load(out)
    if not any(r.get('aprovado') for r in data['linhas'].values()):
        return {}
    plan = T.load(out) if plan is None else plan
    rows = {r['id']: r for r in plan.get('itens', [])}
    try:
        source_id = T.source_identity(T.source(out))
    except (ValueError, OSError):
        return {}
    result = {}
    for rid, rec in data['linhas'].items():
        if not rec.get('aprovado') or rec.get('status') != 'pronto':
            continue
        row = rows.get(rid)
        if _current(out, plan, row, rec, source_id) and rec.get('assinatura') == record_signature(out, rec):
            result[rid] = rec
    return result


def approved_takes(out, plan=None):
    """{id da fala: caminho do take} só para takes aprovados e ainda atuais."""
    try:
        return {rid: Path(out) / rec['arquivo'] for rid, rec in _approved_records(out, plan).items()}
    except (ValueError, OSError):
        return {}


def layout(out, changes):
    """Takes aprovados na posição exata da fala nova (quadros pré-fechamento), para XML e renders."""
    if not changes:
        return []
    try:
        records = _approved_records(out)
    except (ValueError, OSError):
        return []
    result = []
    for e in changes:
        rec = records.get(e['row']['id'])
        if rec and rec.get('frames') == e['end'] - e['start']:
            result.append({'path': Path(out) / rec['arquivo'], 'start': e['start'], 'end': e['end'], 'in': 0, 'row': e['row'],
                           'video_id': rec.get('video_id'), 'motor': rec.get('motor'), 'sincronia_ms': rec.get('sincronia_ms')})
    return result


def signature(out):
    """Assinatura dos takes aprovados (vazia quando não há nenhum: projetos antigos não mudam)."""
    try:
        takes = approved_takes(out)
    except (ValueError, OSError):
        return None
    if not takes:
        return None
    return T.digest(['avatares-1', *[[rid, T.path_text(p), *(_stamp(p) or [None, None])] for rid, p in sorted(takes.items())]])


# ---------- estado para a tela ----------

def _active_job(out):
    key = Path(out).resolve()
    for job in list(M.JOBS.values()):
        if job.kind == 'avatar' and job.status in ACTIVE:  # cancelado conta até a thread terminar
            try:
                if Path(job.params.get('out', '')).resolve() == key:
                    return job
            except (OSError, ValueError):
                continue
    return None


def _scene_cut(out, row):
    """Corte de plano dentro da fala, se a busca visual já leu esse trecho (tempos do cache em segundos)."""
    try:
        from . import deteccao_visual as DV
        directory = DV.folder(out) / ('ocr_' + DV.source_key(out))
        if not directory.is_dir():
            return None
        a, b = row['inicio_ms'] / 1000, row['fim_ms'] / 1000
        units = DV.units(a, b)
        if not all(DV.unit_file(directory, u).is_file() for u in units):
            return None
        _, changes = DV.read_samples(directory, units, a, b)
        return DV.cut_between(changes, a, b)
    except (ValueError, OSError, KeyError, TypeError):
        return None


def _hints(out, plan, row, context):
    hints = []
    if not _speaker_ok(row):
        hints.append({'tipo': 'speaker_pendente', 'texto': 'Confirme o speaker desta fala na etapa Falas antes de gerar o avatar.'})
    cut = _scene_cut(out, row)
    if cut is not None:
        hints.append({'tipo': 'corte_de_cena', 'texto': f'Há um corte de cena em {cut:.1f} s, dentro desta fala: o avatar sai de uma imagem só.'})
    for b in context['broll']:
        if b['inicio_ms'] < row['fim_ms'] and b['fim_ms'] > row['inicio_ms']:
            hints.append({'tipo': 'coberta_broll', 'texto': 'Um b-roll aprovado já cobre parte desta fala.'})
            break
    if context['v2'] and (context['first'] is None or row['fim_ms'] > context['first']):
        hints.append({'tipo': 'coberta_v2', 'texto': 'Os takes de produto (V2) cobrem esta fala hoje. Com o avatar aprovado, a fala sai da cobertura e os takes precisam ser preparados de novo.'})
    for m in context['old']:
        if m['inicio_ms'] < row['fim_ms'] and m['fim_ms'] > row['inicio_ms']:
            hints.append({'tipo': 'produto_antigo', 'texto': 'O produto antigo aparece na imagem nesta fala: escolha um quadro sem ele, ou ele vai aparecer no avatar.'})
            break
    return hints


def _context(out, plan):
    context = {'broll': [], 'v2': False, 'first': None, 'old': [], 'mencoes': set()}
    try:
        from . import broll as BR
        context['broll'] = BR.approved(out)
    except (ValueError, OSError, KeyError):
        pass
    try:
        from . import visuais as VIS
        if VIS.path(out).exists():
            s = VIS.load(out)
            context['v2'] = bool(s.get('incluir') and s.get('cobrir_falas') and not s.get('sem_takes'))
            if context['v2'] and not plan.get('somente_valores'):
                context['first'] = VIS.first_product_mention(out, plan=plan)
    except (ValueError, OSError, KeyError, TypeError):
        pass
    try:
        from . import deteccao_visual as DV
        context['old'] = DV.approved_markers(out)
    except (ValueError, OSError, KeyError):
        pass
    try:
        from . import conferencia_mencoes as CM
        context['mencoes'] = {i['id_fala'] for i in CM.scan(out, plan)['itens'] if i.get('id_fala')}
    except (ValueError, OSError, KeyError):
        pass
    return context


def _account(slot):
    H = _H()
    try:
        conta = H.status(slot)
    except (ValueError, OSError) as error:
        conta = {'conectado': False, 'erro': str(error)}
    try:
        motores = H.engines(slot)
    except (ValueError, OSError):
        motores = [{'id': k, 'nome': v, 'resolucoes': ['720p', '1080p'], 'menos_movimento': k == 'heygen-avatar-6'} for k, v in H.ENGINES.items()]
    return H, conta, motores


def _estimates(H, seconds, motores):
    out = {m['id']: H.estimate(seconds, m['id']) for m in motores}
    for m in motores:
        for res in m.get('resolucoes', ()):
            if res in getattr(H, 'RESOLUTION_FACTOR', {}):
                out[f"{m['id']}@{res}"] = H.estimate(seconds, m['id'], resolution=res)
    return out


def state(out, slot=None, conta=None):
    out = Path(out)
    H, account, motores = _account(slot)
    if conta is not None:
        account = conta
    plan = T.load(out)
    data = load(out)
    info = T.probe(T.source(out))
    fps = info['fps']
    try:
        source_id = T.source_identity(T.source(out))
    except (ValueError, OSError):
        source_id = None
    rows = [r for r in plan['itens'] if r.get('aprovado')]
    ready = [r for r in rows if _audio_ok(out, plan, r)]
    lengths = _frames(out, ready, info)
    context = _context(out, plan)
    job = _active_job(out)
    product = not plan.get('somente_valores')
    lines = []
    for row in rows:
        rid = row['id']
        rec = data['linhas'].get(rid, {})
        frames = lengths.get(rid)
        candidate = rid in lengths
        status = rec.get('status')
        if status in ('preparando', 'gerando') and job is None:
            status = 'interrompido'
        current = bool(rec.get('arquivo')) and _current(out, plan, row, rec, source_id)
        if current and rec.get('assinatura') != record_signature(out, rec):
            current = False
        seconds = (frames or 0) / fps
        line = {'id': rid, 'numero': _number(plan, rid), 'speaker': row['speaker'], 'texto': row['novo'], 'original': row.get('original', ''),
                'inicio_ms': row['inicio_ms'], 'fim_ms': row['fim_ms'], 'frames': frames, 'duracao_s': round(seconds, 3),
                'candidata': candidate, 'motivo': '' if candidate else 'Aprove o áudio atual desta fala na etapa Vozes antes do avatar.',
                'mencao_produto': rid in context['mencoes'] if product else False, 'dicas': _hints(out, plan, row, context),
                'em_cena': bool(rec.get('em_cena')), 'quadro_ms': rec.get('quadro_ms', row['inicio_ms']),
                'quadro_url': _url(out, rec['quadro']) if rec.get('quadro') and (out / rec['quadro']).is_file() else None,
                'status': status, 'aprovado': bool(rec.get('aprovado')) and current and status == 'pronto',
                'atual': current, 'desatualizado': status == 'pronto' and bool(rec.get('arquivo')) and not current,
                'take_url': _url(out, rec['arquivo']) if rec.get('arquivo') and (out / rec['arquivo']).is_file() else None,
                'assinatura': rec.get('assinatura') if current else None, 'sincronia_ms': rec.get('sincronia_ms'),
                'video_id': rec.get('video_id'), 'motor': rec.get('motor'), 'resolucao': rec.get('resolucao'), 'proporcao': rec.get('proporcao'),
                'creditos_estimados': rec.get('creditos_estimados'), 'creditos_usados': rec.get('creditos_usados'), 'erro': rec.get('erro'),
                'retomavel': bool(rec.get('video_id')) and status in ('interrompido', 'erro') and not rec.get('sem_retomar'),
                'historico': len(rec.get('historico', [])), 'creditos': _estimates(H, seconds, motores) if candidate else {},
                'original_url': _url(out, T.source(out).name) + f'#t={row["inicio_ms"] / 1000:.3f},{row["fim_ms"] / 1000:.3f}'}
        lines.append(line)
    pending = [l for l in lines if l['candidata'] and l['em_cena'] and not l['atual'] and not l['retomavel'] and l['status'] not in ('preparando', 'gerando')]
    speakers = []
    for speaker in plan.get('speakers', []):
        if speaker == 'A_CONFIRMAR':
            continue
        auth = data['autorizacoes'].get(speaker) or {}
        valid = bool(auth.get('autorizado')) and str(auth.get('termo')) == str(H.TERMO_VERSAO)
        speakers.append({'speaker': speaker, 'autorizado': valid, 'confirmado_em': auth.get('confirmado_em') if valid else None,
                         'editor': auth.get('editor') if valid else None, 'falas': sum(1 for l in lines if l['speaker'] == speaker)})
    return {'conta': account, 'motores': motores, 'motor_padrao': H.DEFAULT_ENGINE, 'termo': H.TERMO, 'termo_versao': H.TERMO_VERSAO,
            'speakers': speakers, 'linhas': lines, 'fps': fps, 'video': info['video'], 'largura': info['width'], 'altura': info['height'],
            'proporcao': _aspect(info['width'], info['height'])[0],
            'selecao': {'linhas': [l['id'] for l in pending], 'creditos': {m['id']: sum(l['creditos'].get(m['id'], 0) for l in pending) for m in motores}},
            'tarefa': job.to_dict() if job else None}


# ---------- quadros ----------

def _still(job, src, ms, target, scale=None):
    cmd = [M.FFMPEG, '-y', '-v', 'error', '-ss', f'{max(0, ms) / 1000:.6f}', '-i', str(src), '-an', '-frames:v', '1', '-update', '1']
    if scale:
        cmd += ['-vf', scale, '-q:v', '3']
    tmp = target.with_name(target.stem + '.parcial' + target.suffix)
    try:
        M.run_proc(job, cmd + [str(tmp)])
        if not tmp.is_file() or not tmp.stat().st_size:
            raise ValueError('Não foi possível ler este quadro do vídeo original.')
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return target


def _row(plan, rid):
    row = next((r for r in plan['itens'] if r['id'] == rid), None)
    if not row:
        raise ValueError('Fala não encontrada. Atualize a lista.')
    return row


def _source_key(out): return T.digest(['quadro-1', *T.source_identity(T.source(out))])[:10]


def frame_path(out, rid, ms):
    return folder(out) / 'quadros' / f'quadro_{rid[:10]}_{int(ms)}_{_source_key(out)}.png'


def frames(out, rid):
    """Quatro miniaturas para escolher a imagem do avatar: perto do início da fala (boca fechada) e o meio."""
    out = Path(out)
    plan = T.load(out)
    row = _row(plan, rid)
    info = T.probe(T.source(out))
    if not info['video']:
        raise ValueError('Este trabalho tem só áudio: o avatar precisa do vídeo original.')
    a, b = row['inicio_ms'], row['fim_ms']
    end = max(0, min(b, round(info['duration'] * 1000) - 40))
    times = [max(0, a - 300), a, min(end, a + 300), (a + b) // 2]
    src = T.source(out)
    directory = folder(out) / 'quadros'
    directory.mkdir(parents=True, exist_ok=True)
    job = M.Job('avatar_quadros', 'Quadros do avatar', None)
    key = _source_key(out)
    result = []
    rec = load(out)['linhas'].get(rid, {})
    for ms in dict.fromkeys(times):
        thumb = directory / f'mini_{rid[:10]}_{int(ms)}_{key}.jpg'
        if not thumb.is_file():
            _still(job, src, ms, thumb, 'scale=-2:180')
        result.append({'ms': ms, 'url': _url(out, _rel(out, thumb)), 'inicio': ms == a})
    return {'id': rid, 'quadros': result, 'quadro_ms': rec.get('quadro_ms', a)}


def authorize(out, speaker, on, editor=''):
    H = _H()
    with T.LOCK:
        plan = T.load(out)
        if speaker not in plan.get('speakers', []) or speaker == 'A_CONFIRMAR':
            raise ValueError('Confirme o speaker antes de autorizar o uso da imagem.')
        data = load(out)
        if on is True:
            data['autorizacoes'][speaker] = {'autorizado': True, 'confirmado_em': _now(), 'editor': str(editor or ''), 'termo': str(H.TERMO_VERSAO)}
        elif on is False:
            data['autorizacoes'].pop(speaker, None)
        else:
            raise ValueError('Confirme a autorização de uso da imagem marcando a caixa do termo.')
        _write(out, data)
        return data['autorizacoes']


def mark(out, rid, em_cena, quadro_ms=None):
    with T.LOCK:
        plan = T.load(out)
        row = _row(plan, rid)
        if not isinstance(em_cena, bool):
            raise ValueError('Indique se o speaker aparece em cena nesta fala.')
        info = T.probe(T.source(out))
        data = load(out)
        rec = data['linhas'].setdefault(rid, {})
        if quadro_ms is not None:
            if isinstance(quadro_ms, bool) or not isinstance(quadro_ms, (int, float)) or not math.isfinite(quadro_ms):
                raise ValueError('Escolha um quadro válido.')
            quadro_ms = int(round(quadro_ms))
            if not max(0, row['inicio_ms'] - 2000) <= quadro_ms <= min(row['fim_ms'], round(info['duration'] * 1000)):
                raise ValueError('Escolha um quadro dentro desta fala.')
            rec['quadro_ms'] = quadro_ms
        rec.setdefault('quadro_ms', row['inicio_ms'])
        rec['em_cena'] = em_cena
        if em_cena and info['video']:
            target = frame_path(out, rid, rec['quadro_ms'])
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.is_file():
                _still(M.Job('avatar_quadros', 'Quadro do avatar', None), T.source(out), rec['quadro_ms'], target)
            rec['quadro'] = _rel(out, target)
        _write(out, data)
        return rec


# ---------- geração ----------

def _aspect(w, h):
    """Proporção aceita pelo HeyGen e a caixa para completar a imagem com preto quando difere."""
    ratio = w / h if h else 16 / 9
    if abs(ratio - 16 / 9) < .01:
        return '16:9', None
    if abs(ratio - 9 / 16) < .01:
        return '9:16', None
    target = '16:9' if ratio >= 1 else '9:16'
    tr = 16 / 9 if target == '16:9' else 9 / 16
    if ratio < tr:
        W, H = math.ceil(h * tr / 2) * 2, h
    else:
        W, H = w, math.ceil(w / tr / 2) * 2
    return target, {'w': w, 'h': h, 'x': (W - w) // 2, 'y': (H - h) // 2, 'W': W, 'H': H}


def _require_engine(H, slot, opts):
    motores = {m['id']: m for m in H.engines(slot)}
    engine = str(opts.get('motor') or H.DEFAULT_ENGINE)
    if engine not in motores:
        raise ValueError('Escolha um motor do HeyGen disponível na sua conta.')
    resolution = str(opts.get('resolucao') or '1080p')
    if resolution not in motores[engine].get('resolucoes', ['720p', '1080p']):
        raise ValueError('Escolha uma resolução disponível para este motor.')
    less = opts.get('menos_movimento') is True and bool(motores[engine].get('menos_movimento'))
    return engine, resolution, less


def _validate_rows(out, plan, data, rids, H, require_scene=True):
    info = T.probe(T.source(out))
    if not info['video']:
        raise ValueError('Este trabalho tem só áudio: o avatar precisa do vídeo original.')
    rows = []
    for rid in rids:
        row = _row(plan, rid)
        n = _number(plan, rid)
        if not row.get('aprovado') or not _audio_ok(out, plan, row):
            raise ValueError(f'A fala {n} precisa estar aprovada e com o áudio atual aprovado antes do avatar.')
        if not _speaker_ok(row):
            raise ValueError(f'Confirme o speaker da fala {n} antes de gerar o avatar.')
        rec = data['linhas'].get(rid, {})
        if require_scene and rec.get('em_cena') is not True:
            raise ValueError(f'Marque "Speaker em cena" na fala {n} antes de gerar o avatar.')
        auth = data['autorizacoes'].get(row['speaker']) or {}
        if not auth.get('autorizado') or str(auth.get('termo')) != str(H.TERMO_VERSAO):
            raise ValueError(f'Confirme que o Speaker {row["speaker"]} autorizou, por contrato, o uso da imagem e da voz antes de gerar o avatar.')
        if rec.get('status') == 'pronto' and rec.get('arquivo') and _current(out, plan, row, rec) and rec.get('assinatura') == record_signature(out, rec):
            raise ValueError(f'A fala {n} já tem um take atual. Use Refazer para gerar outro.')
        if rec.get('video_id') and (rec.get('status') in ('gerando', 'preparando') or rec.get('status') == 'erro' and not rec.get('sem_retomar')):
            raise ValueError(f'A fala {n} tem um vídeo já criado no HeyGen. Use Retomar para não gastar créditos de novo, ou Refazer para descartá-lo.')
        rows.append(row)
    return rows, info


def estimate(out, rids, engine, resolution=None):
    """Créditos estimados para as falas escolhidas: soma por take (cada vídeo tem cobrança mínima)."""
    H = _H()
    plan = T.load(out)
    info = T.probe(T.source(out))
    rows = [_row(plan, rid) for rid in rids]
    lengths = _frames(out, [r for r in rows if _audio_ok(out, plan, r)], info)
    return sum(H.estimate(lengths[r['id']] / info['fps'], engine, resolution=resolution) for r in rows if r['id'] in lengths)


def submit_generate(out, rids, opts, slot, editor=''):
    out = Path(out)
    H = _H()
    if not isinstance(rids, list) or not rids or not all(isinstance(r, str) for r in rids):
        raise ValueError('Escolha pelo menos uma fala para gerar o avatar.')
    rids = list(dict.fromkeys(rids))
    if len(rids) > 40:
        raise ValueError('Gere no máximo 40 takes de uma vez.')
    if _active_job(out):
        raise ValueError('Já há uma geração de avatar em andamento neste projeto. Aguarde terminar.')
    opts = opts or {}
    engine, resolution, less = _require_engine(H, slot, opts)
    with T.LOCK:
        plan = T.load(out)
        data = load(out)
        rows, info = _validate_rows(out, plan, data, rids, H)
    if not H.status(slot).get('conectado'):
        raise ValueError('Conecte sua conta HeyGen em Ferramentas → Avatar HeyGen.')
    lengths = _frames(out, rows, info)
    expected = sum(H.estimate(lengths[r['id']] / info['fps'], engine, resolution=resolution) for r in rows)
    shown = opts.get('autoriza_creditos')
    if isinstance(shown, bool) or not isinstance(shown, int) or shown != expected:
        raise ValueError('O custo mudou: confira a estimativa e autorize de novo.')
    options = {'motor': engine, 'resolucao': resolution, 'menos_movimento': less, 'creditos_autorizados': expected}

    def run(job, out, linhas, motor, resolucao, menos_movimento, creditos):
        return _run_rows(job, Path(out), linhas, options, slot, editor)

    return M.submit('avatar', 'Avatar HeyGen', run, 'avatar', dedupe_key=str(out) + ':avatar', out=str(out), linhas=rids,
                    motor=engine, resolucao=resolution, menos_movimento=less, creditos=expected)


def submit_resume(out, rid, slot):
    out = Path(out)
    H = _H()
    if _active_job(out):
        raise ValueError('Já há uma geração de avatar em andamento neste projeto. Aguarde terminar.')
    with T.LOCK:
        plan = T.load(out)
        _row(plan, rid)
        rec = load(out)['linhas'].get(rid) or {}
        if not rec.get('video_id') or rec.get('status') not in ('gerando', 'preparando', 'erro'):
            raise ValueError('Não há vídeo do HeyGen para retomar nesta fala.')
        if rec.get('sem_retomar'):
            raise ValueError('Este vídeo do HeyGen não serve para a fala (sincronia ou duração): gere de novo em vez de retomar.')
    if not H.status(slot).get('conectado'):
        raise ValueError('Conecte sua conta HeyGen em Ferramentas → Avatar HeyGen.')

    def run(job, out, linha):
        return _resume_row(job, Path(out), linha, slot)

    return M.submit('avatar', 'Retomar avatar HeyGen', run, 'avatar', dedupe_key=str(out) + ':avatar', out=str(out), linha=rid)


def _update(out, rid, **changes):
    with T.LOCK:
        data = load(out)
        rec = data['linhas'].setdefault(rid, {})
        rec.update(changes)
        _write(out, data)
        return dict(rec)


def _run_rows(job, out, rids, options, slot, editor):
    results, errors = [], []
    for i, rid in enumerate(rids):
        if job.cancel:
            raise M.Cancelled()
        job.context = f'Fala {i + 1} de {len(rids)}'
        try:
            results.append(_generate_row(job, out, rid, options, slot, editor, i, len(rids)))
        except M.Cancelled:
            raise
        except Exception as error:  # Uma fala com erro não impede as próximas.
            message = M.friendly_error(error, job) or 'Não foi possível gerar este take.'
            errors.append({'id': rid, 'erro': message})
            try:
                if (load(out)['linhas'].get(rid) or {}).get('status') != 'erro':
                    _update(out, rid, status='erro', erro=message)
            except (ValueError, OSError):
                pass
    if not results:
        raise ValueError('Nenhum take foi gerado. ' + (errors[0]['erro'] if errors else ''))
    job.pct = 1
    job.step = f'{len(results)} take(s) de avatar pronto(s) — confira e aprove' + (f' · {len(errors)} com erro' if errors else '')
    return {'gerados': results, 'erros': errors}


def _generate_row(job, out, rid, options, slot, editor, index, total):
    H = _H()
    with T.LOCK:
        plan = T.load(out)
        data = load(out)
        rows, info = _validate_rows(out, plan, data, [rid], H)
        row = rows[0]
        snap = _snapshot(out, plan, row)
        snap['frames'] = _frames(out, [row], info)[rid]
        rec = data['linhas'].setdefault(rid, {})
        quadro_ms = rec.get('quadro_ms', row['inicio_ms'])
        if rec.get('arquivo') or rec.get('video_id'):
            _archive(rec)
        rec.pop('sem_retomar', None)
        rec.update(snap, status='preparando', video_id=None, arquivo=None, bruto=None, aprovado=False, erro=None, assinatura=None,
                   motor=options['motor'], resolucao=options['resolucao'], menos_movimento=options['menos_movimento'],
                   creditos_estimados=H.estimate(snap['frames'] / info['fps'], options['motor'], resolution=options['resolucao']), creditos_usados=None,
                   sincronia_ms=None, editor=str(editor or ''), solicitado_em=_now(), quadro_ms=quadro_ms)
        _write(out, data)
    n = _number(plan, rid)
    label = f'fala {n} ({index + 1} de {total})'
    job.step = f'Preparando a imagem da {label}'
    job.pct = index / total
    src = T.source(out)
    still = frame_path(out, rid, quadro_ms)
    still.parent.mkdir(parents=True, exist_ok=True)
    if not still.is_file():
        _still(job, src, quadro_ms, still)
    _update(out, rid, quadro=_rel(out, still))
    aspect, box = _aspect(info['width'], info['height'])
    image = still
    padded = None
    if box:
        padded = still.with_name(still.stem + f'_{uuid.uuid4().hex[:6]}.parcial.png')
        M.run_proc(job, [M.FFMPEG, '-y', '-v', 'error', '-i', str(still), '-vf', f'pad={box["W"]}:{box["H"]}:{box["x"]}:{box["y"]}:black',
                         '-frames:v', '1', '-update', '1', str(padded)])
        image = padded
    _update(out, rid, proporcao=aspect, caixa=box)
    brutos = folder(out) / 'brutos'
    brutos.mkdir(parents=True, exist_ok=True)
    dest = brutos / f'heygen_{rid[:10]}_{uuid.uuid4().hex[:8]}.mp4'

    def created(video_id):
        _update(out, rid, video_id=str(video_id), status='gerando', criado_em=_now())

    title = f'{plan.get("produto_novo") or "Ripagem"} · fala {n} · Speaker {row["speaker"]}'[:120]
    try:
        result = H.generate(job, slot, image, Path(out) / snap['audio_fit'], dest, engine=options['motor'], aspect=aspect,
                            resolution=options['resolucao'], less_motion=options['menos_movimento'], title=title, on_created=created)
    except M.Cancelled:
        rec = load(out)['linhas'].get(rid, {})
        if not rec.get('video_id'):
            _update(out, rid, status='cancelado')
        raise
    except Exception as error:
        _update(out, rid, status='erro', erro=M.friendly_error(error, job) or 'Falha ao gerar no HeyGen.')
        raise
    finally:
        if padded:
            padded.unlink(missing_ok=True)
    video_id = str(result.get('video_id') or load(out)['linhas'].get(rid, {}).get('video_id') or '')
    raw = _name_raw(Path(result.get('arquivo') or dest), video_id)
    _update(out, rid, video_id=video_id, bruto=_rel(out, raw), creditos_usados=result.get('creditos_usados'),
            creditos_antes=result.get('creditos_antes'), creditos_depois=result.get('creditos_depois'))
    job.step = f'Encaixando o take da {label}'
    return _finish(job, out, rid, raw)


def _name_raw(file, video_id):
    safe = re.sub(r'[^A-Za-z0-9_-]+', '_', video_id)[:64]
    if not safe:
        return file
    target = file.with_name(f'heygen_{safe}.mp4')
    if target == file:
        return file
    if target.exists():
        target = file.with_name(f'heygen_{safe}_{uuid.uuid4().hex[:6]}.mp4')
    file.replace(target)
    return target


def _resume_row(job, out, rid, slot):
    H = _H()
    rec = load(out)['linhas'].get(rid) or {}
    video_id = rec.get('video_id')
    if not video_id:
        raise ValueError('Não há vídeo do HeyGen para retomar nesta fala.')
    brutos = folder(out) / 'brutos'
    brutos.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[^A-Za-z0-9_-]+', '_', str(video_id))[:64] or uuid.uuid4().hex[:8]
    dest = brutos / f'heygen_{safe}.mp4'
    _update(out, rid, status='gerando', erro=None)
    job.step = 'Retomando o vídeo já criado no HeyGen'
    try:
        if dest.is_file() and dest.stat().st_size:
            result = {'video_id': video_id, 'arquivo': str(dest)}
        else:
            result = H.resume(job, slot, video_id, dest)
    except M.Cancelled:
        raise
    except Exception as error:
        _update(out, rid, status='erro', erro=M.friendly_error(error, job) or 'Falha ao retomar no HeyGen.')
        raise
    raw = Path(result.get('arquivo') or dest)
    changes = {'bruto': _rel(out, raw)}
    if result.get('creditos_usados') is not None:
        changes['creditos_usados'] = result['creditos_usados']
    _update(out, rid, **changes)
    return _finish(job, out, rid, raw)


def _take_path(out, plan, row):
    number = _number(plan, row['id']) or 1
    safe = lambda text: re.sub(r'[^A-Za-z0-9_-]+', '_', str(text)).strip('_')[:48] or 'Produto'
    stem = f'{number:03d}_Speaker_{safe(row["speaker"])}_{safe(plan.get("produto_novo") or plan.get("produto"))}_AVATAR'
    directory = folder(out)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (stem + '.mp4')
    version = 2
    while target.exists():
        target = directory / (stem + f'_V{version:02d}.mp4')
        version += 1
    return target


def _pcm(file, seconds=60):
    import numpy as np
    cmd = [M.FFMPEG, '-v', 'error', '-i', str(file), '-map', '0:a:0', '-vn', '-ac', '1', '-ar', '16000', '-t', str(seconds), '-f', 'f32le', '-']
    try:
        data = subprocess.run(cmd, capture_output=True, check=True, timeout=300, creationflags=NO_WINDOW).stdout
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        return None
    return np.frombuffer(data, dtype=np.float32).astype(np.float64)


def measure_sync(take, reference, max_ms=1000):
    """Atraso (ms) do áudio do take em relação ao áudio encaixado; positivo = take atrasado. None se não der para medir."""
    import numpy as np
    a, b = _pcm(take), _pcm(reference)
    if a is None or b is None or len(a) < 1600 or len(b) < 1600:
        return None
    a, b = a - a.mean(), b - b.mean()
    norm = float(np.linalg.norm(a) * np.linalg.norm(b))
    if norm <= 1e-9:
        return None
    n = 1 << int(math.ceil(math.log2(len(a) + len(b))))
    corr = np.fft.irfft(np.fft.rfft(a, n) * np.conj(np.fft.rfft(b, n)), n)
    lag = min(int(16 * max_ms), n // 2 - 1)
    window = np.concatenate([corr[n - lag:], corr[:lag + 1]])
    k = int(np.argmax(window))
    if window[k] / norm < .2:
        return None
    return round((k - lag) / 16)


def _finish(job, out, rid, raw):
    """Mede a sincronia, ajusta o take ao vídeo (quadros, tamanho e fps) e grava como pronto, nunca aprovado."""
    plan = T.load(out)
    row = _row(plan, rid)
    rec = load(out)['linhas'].get(rid) or {}
    info = T.probe(T.source(out))
    fps, width, height = info['fps'], info['width'], info['height']
    frames = rec['frames']
    offset = measure_sync(raw, Path(out) / rec['audio_fit'])
    if offset is not None and abs(offset) > SYNC_LIMIT_MS:
        _update(out, rid, status='erro', sincronia_ms=offset, sem_retomar=True, erro='Fora de sincronia: gere de novo.')
        raise ValueError(f'Take da fala {_number(plan, rid)} fora de sincronia ({offset} ms): gere de novo.')
    shift = offset if offset is not None and abs(offset) > 1000 / fps else 0
    available = T.probe(raw, False)['duration'] - shift / 1000
    if available < frames / fps - .3:
        _update(out, rid, status='erro', sincronia_ms=offset, sem_retomar=True, erro='O take do HeyGen ficou mais curto que a fala. Gere de novo.')
        raise ValueError(f'O take da fala {_number(plan, rid)} ficou mais curto que a fala. Gere de novo.')
    chain = []
    if shift:
        if shift > 0:
            chain.append(f'trim=start={shift / 1000:.6f},setpts=PTS-STARTPTS')
        else:
            chain.append(f'tpad=start_mode=clone:start_duration={-shift / 1000:.6f}')
    box = rec.get('caixa')
    if box:
        chain.append(f'crop=trunc(iw*{box["w"] / box["W"]:.8f}/2)*2:trunc(ih*{box["h"] / box["H"]:.8f}/2)*2:'
                     f'iw*{box["x"] / box["W"]:.8f}:ih*{box["y"] / box["H"]:.8f}')
    chain.append(f'fps={fps:.8f},scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,'
                 f'tpad=stop_mode=clone:stop_duration={max(.1, frames / fps - available + .1):.3f},trim=end_frame={frames},setpts=N/({fps:.8f}*TB)')
    target = _take_path(out, plan, row)
    tmp = target.with_name(target.stem + '.parcial.mp4')
    try:
        M.run_proc(job, [M.FFMPEG, '-y', '-v', 'error', '-i', str(raw), '-an', '-vf', ','.join(chain), '-r', str(fps), '-fps_mode', 'cfr',
                         '-frames:v', str(frames), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p',
                         '-movflags', '+faststart', str(tmp)])
        check = T.probe(tmp, False)
        if abs(check['duration'] - frames / fps) > max(.002, .1 / fps):
            raise ValueError('O take do HeyGen não cobriu a fala inteira. Gere de novo.')
        tmp.replace(target)
    except M.Cancelled:
        raise
    except Exception as error:
        _update(out, rid, status='erro', erro=M.friendly_error(error, job) or 'Não foi possível encaixar o take.')
        raise
    finally:
        tmp.unlink(missing_ok=True)
    with T.LOCK:
        data = load(out)
        rec = data['linhas'].setdefault(rid, {})
        rec.update(arquivo=_rel(out, target), status='pronto', aprovado=False, erro=None, sincronia_ms=offset, pronto_em=_now(),
                   aviso_sincronia=None if offset is not None else 'Não foi possível medir a sincronia automaticamente: confira assistindo.')
        rec['assinatura'] = record_signature(out, rec)
        _write(out, data)
        result = {'id': rid, 'arquivo': rec['arquivo'], 'sincronia_ms': offset, 'creditos_usados': rec.get('creditos_usados')}
    job.step = 'Take do avatar pronto — confira e aprove'
    return result


# ---------- aprovação ----------

def _archive(rec):
    keep = {k: rec.get(k) for k in ('arquivo', 'bruto', 'video_id', 'motor', 'resolucao', 'status', 'aprovado', 'creditos_usados',
                                    'sincronia_ms', 'audio_fit', 'quadro_ms', 'erro', 'pronto_em') if rec.get(k) is not None}
    if keep:
        keep['arquivado_em'] = _now()
        rec['historico'] = (rec.get('historico', []) + [keep])[-HISTORY_LIMIT:]


def approve(out, rid, assinatura):
    with T.LOCK:
        plan = T.load(out)
        row = _row(plan, rid)
        data = load(out)
        rec = data['linhas'].get(rid) or {}
        if rec.get('status') != 'pronto' or not rec.get('arquivo'):
            raise ValueError('Não há take pronto para aprovar nesta fala.')
        if not _current(out, plan, row, rec) or rec.get('assinatura') != record_signature(out, rec):
            raise ValueError('O take ficou desatualizado: o áudio, o texto ou o vídeo mudou. Gere de novo ou descarte.')
        if not assinatura or assinatura != rec['assinatura']:
            raise ValueError('O take mudou desde que você assistiu. Confira de novo antes de aprovar.')
        rec.update(aprovado=True, aprovado_em=_now())
        _write(out, data)
        return dict(rec)


def redo(out, rid):
    if _active_job(out):
        raise ValueError('Aguarde a geração de avatar em andamento terminar.')
    with T.LOCK:
        _row(T.load(out), rid)
        data = load(out)
        rec = data['linhas'].get(rid)
        if not rec:
            raise ValueError('Não há take nesta fala.')
        _archive(rec)
        for key in ('arquivo', 'bruto', 'video_id', 'status', 'assinatura', 'erro', 'sincronia_ms', 'creditos_usados', 'creditos_estimados',
                    'aprovado_em', 'pronto_em', 'caixa', 'aviso_sincronia', 'creditos_antes', 'creditos_depois', 'criado_em',
                    'sem_retomar', 'descartado_em'):
            rec.pop(key, None)
        rec['aprovado'] = False
        _write(out, data)
        return dict(rec)


def discard(out, rid):
    if _active_job(out):
        raise ValueError('Aguarde a geração de avatar em andamento terminar.')
    with T.LOCK:
        _row(T.load(out), rid)
        data = load(out)
        rec = data['linhas'].get(rid)
        if not rec:
            raise ValueError('Não há take nesta fala.')
        rec.update(aprovado=False, status='descartado', descartado_em=_now())
        _write(out, data)
        return dict(rec)


def problems(out, plan=None):
    """Pendências que bloqueiam a entrega completa."""
    if not path(out).is_file():
        return []
    plan = T.load(out) if plan is None else plan
    data = load(out)
    rows = {r['id']: r for r in plan.get('itens', [])}
    job = _active_job(out)
    try:
        source_id = T.source_identity(T.source(out))
    except (ValueError, OSError):
        source_id = None
    result = []
    for rid, rec in data['linhas'].items():
        row = rows.get(rid)
        if not row or not row.get('aprovado'):
            continue
        n = _number(plan, rid)
        status = rec.get('status')
        if status == 'pronto' and rec.get('arquivo'):
            current = _current(out, plan, row, rec, source_id) and rec.get('assinatura') == record_signature(out, rec)
            if not current:
                result.append(f'Avatar HeyGen da fala {n} ficou desatualizado: gere de novo ou descarte.')
            elif not rec.get('aprovado'):
                result.append(f'Avatar HeyGen da fala {n} gerado e não aprovado: aprove ou descarte.')
        elif status in ('gerando', 'preparando') and rec.get('video_id') and job is None:
            result.append(f'Avatar HeyGen da fala {n} foi interrompido: retome ou descarte.')
    return result
