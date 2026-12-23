"""Cena parecida: recria, com o produto novo, a tomada em que o produto antigo aparece na mão de alguém.

O editor abre uma aparição, o app descreve o quadro, gera uma imagem com a foto do produto novo e, só depois
de essa imagem ser aprovada, gera o vídeo. Cada geração é paga e exige a autorização do valor mostrado na tela.
A cena aprovada entra numa trilha acima dos takes, apenas no intervalo daquela aparição; V2 não muda.
"""
import datetime
import json
import math
import re
import shutil
import uuid
from pathlib import Path
from urllib.parse import quote

from . import ml_core as M, trocas as T

FOLDER = 'trocas/cenas'
ACTIVE = ('na_fila', 'executando')
MODES = ('parecida', 'mesma')
EXTRA_S = 2  # sobra no fim do take, para ajustar no Premiere
PROMPT_MAX, NOTE_MAX = 6000, 600
TERMO_VERSAO = '1'
TERMO = 'Confirmo que a pessoa que aparece neste trecho é adulta e autorizou, por contrato, o uso da sua imagem em cenas geradas com o produto novo.'


def _G():
    from . import google_midia
    return google_midia


def folder(out): return Path(out) / FOLDER


def path(out): return folder(out) / 'estado.json'


def load(out):
    file = path(out)
    try:
        data = json.loads(file.read_text(encoding='utf-8')) if file.is_file() else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault('cenas', {})
    data.setdefault('gastos', [])
    return data


def _update(out, cena, **changes):
    with T.LOCK:
        data = load(out)
        rec = data['cenas'].setdefault(cena, {})
        rec.update(changes)
        T.write(path(out), data)
        return rec


def _update_video(out, cena, **changes):
    with T.LOCK:
        data = load(out)
        rec = data['cenas'].setdefault(cena, {})
        rec['video'] = {**(rec.get('video') or {}), **changes}
        T.write(path(out), data)
        return rec['video']


def _spend(out, cena, kind, cents, sure=True):
    with T.LOCK:
        data = load(out)
        data['gastos'].append({'quando': _now(), 'cena': cena, 'tipo': kind, 'centavos': cents, 'confirmado': sure})
        T.write(path(out), data)


def _unpaid(video):
    """O Google recebeu o pedido e o vídeo ainda não chegou: pode ser cobrado mesmo cancelado, trocado ou descartado."""
    return not video.get('bruto') and not video.get('sem_retomar') and (video.get('status') == 'enviando' or bool(video.get('aceito') or video.get('interacao')))


def _now(): return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


def _stamp(file):
    try:
        stat = Path(file).stat()
    except OSError:
        return None
    return [stat.st_size, stat.st_mtime_ns]


def _rel(out, file): return Path(file).resolve().relative_to(Path(out).resolve()).as_posix()


def _url(out, rel): return '/files/' + quote(Path(out).name) + '/' + quote(str(rel))


def _dir(out, cena): return folder(out) / re.sub(r'[^\w-]+', '_', str(cena))[:60]


def _clock(ms):
    s = int((ms or 0) // 1000)
    return f'{s // 60:02d}:{s % 60:02d}'


# ---------- a aparição e o intervalo ----------

def _items(out):
    """Aparições atuais com o intervalo de cobertura (a mesma margem dos takes)."""
    from . import deteccao_visual as D
    if not D.path(out).exists():
        return []
    state = D.load(out)
    if D.outdated(out, state).startswith('O vídeo de origem'):
        return []
    items = [dict(i) for i in D.current_intervals(state)]
    return D.coverage_times(out, state, items)


def _item(out, cena):
    item = next((i for i in _items(out) if i['id'] == cena), None)
    if not item:
        raise ValueError('Aparição não encontrada. Atualize a lista.')
    if item.get('status') == 'descartado':
        raise ValueError('Esta aparição foi descartada. Volte-a para revisar antes de criar a cena.')
    return item


def _changes(out, info):
    from . import montagem as MT
    if not T.plan_path(out).exists():
        return []
    rows = [r for r in T.load(out)['itens'] if r.get('aprovado') and r.get('audio', {}).get('fit')]
    return MT.edits(out, rows, info)


def _span(item, changes, closures, fps):
    """Início e fim da cobertura na sequência já fechada (quadros)."""
    from . import montagem as MT, fechamento as FC
    a, b = (round(item[k] / 1000 * fps) for k in ('cobertura_inicio_ms', 'cobertura_fim_ms'))
    return FC.position(MT.shift(a, changes), closures), FC.position(MT.shift(b, changes), closures)


def suggested_seconds(frames, fps):
    G = _G()
    return max(G.MIN_SECONDS, min(G.MAX_SECONDS, math.ceil(frames / fps + EXTRA_S - 1e-6)))


# ---------- cenas aprovadas na montagem ----------

def record_signature(out, video):
    file = Path(out) / video['arquivo'] if video.get('arquivo') else None
    return T.digest(['cena-1', video.get('arquivo'), _stamp(file) if file else None, video.get('fonte'), video.get('frames')])


def _current(out, video, source_id):
    return bool(video and video.get('status') == 'pronto' and video.get('arquivo') and video.get('fonte') == source_id
                and (Path(out) / video['arquivo']).is_file() and video.get('assinatura') == record_signature(out, video))


def approved(out):
    """Cenas aprovadas, atuais e com a aparição ainda válida: [(aparição, vídeo)]."""
    out = Path(out)
    if not path(out).is_file():
        return []
    records = {k: r for k, r in load(out)['cenas'].items() if (r.get('video') or {}).get('aprovado')}
    if not records:
        return []
    try:
        source_id = T.source_identity(T.source(out))
        items = _items(out)
    except (ValueError, OSError):
        return []
    return [(i, records[i['id']]['video']) for i in items
            if i['id'] in records and i.get('status') != 'descartado' and 'cobertura_inicio_ms' in i
            and _current(out, records[i['id']]['video'], source_id)]


def layout(out, changes, fps, closures=None):
    """Posição de cada cena na sequência. `inicio`/`fim` valem depois do fechamento das margens (XML);
    `pecas` traz os mesmos quadros antes do fechamento (renders), sem pular imagem da cena."""
    from . import fechamento as FC
    try:
        scenes = approved(out)
    except (ValueError, OSError, KeyError):
        return []
    if not scenes:
        return []
    if closures is None:
        closures = FC.windows(changes, fps)
    placed = []
    for item, video in scenes:
        start, stop = _span(item, changes, closures, fps)
        stop = min(stop, start + video['frames'])
        if stop > start:
            placed.append({'id': item['id'], 'path': Path(out) / video['arquivo'], 'inicio': start, 'fim': stop, 'item': item, 'video': video})
    placed.sort(key=lambda s: (s['inicio'], s['fim']))
    result = []
    for scene in placed:
        # Aparições vizinhas com margem: a cena seguinte começa no seu quadro e a anterior termina ali.
        if result and result[-1]['fim'] > scene['inicio']:
            result[-1]['fim'] = scene['inicio']
            if result[-1]['fim'] <= result[-1]['inicio']:
                result.pop()
        result.append(scene)
    for scene in result:
        scene['pecas'] = [{'path': scene['path'], 'start': lo, 'end': hi, 'in': source_in, 'source_original': True, 'timeline_fechada': True}
                          for lo, hi, source_in in FC.expand(scene['inicio'], scene['fim'], closures)]
    return result


def spans(out, changes, fps, position):
    """Intervalo que cada cena aprovada cobre, medido com `position(quadro do original)`."""
    from . import montagem as MT, fechamento as FC
    if not path(out).is_file():
        return []
    closures = FC.windows(changes, fps)
    result = []
    for scene in layout(out, changes, fps, closures):
        first, last = (round(scene['item'][k] / 1000 * fps) for k in ('cobertura_inicio_ms', 'cobertura_fim_ms'))
        lo, hi = first, last
        while lo < hi:  # último quadro do original que a cena alcança
            mid = (lo + hi + 1) // 2
            if FC.position(MT.shift(mid, changes), closures) <= scene['fim']:
                lo = mid
            else:
                hi = mid - 1
        if lo > first:
            result.append({'id': scene['id'], 'arquivo': scene['video']['arquivo'], 'inicio': position(first), 'fim': position(lo)})
    return result


def covered(out, changes, fps, position):
    return [(s['inicio'], s['fim']) for s in spans(out, changes, fps, position)]


def signature(out):
    """Assinatura das cenas aprovadas (None quando não há nenhuma: projetos sem cena não mudam)."""
    try:
        scenes = approved(out)
    except (ValueError, OSError, KeyError):
        return None
    if not scenes:
        return None
    return T.digest(['cenas-1', *[[i['id'], i['cobertura_inicio_ms'], i['cobertura_fim_ms'], T.path_text(Path(out) / v['arquivo']),
                                   *(_stamp(Path(out) / v['arquivo']) or [None, None])] for i, v in scenes]])


def problems(out):
    """Pendências que seguram a entrega final."""
    if not path(out).is_file():
        return []
    records = load(out)['cenas']
    if not any(r.get('video') for r in records.values()):
        return []
    try:
        source_id = T.source_identity(T.source(out))
        items = {i['id']: i for i in _items(out)}
    except (ValueError, OSError):
        return []
    waiting, old = [], []
    for cena, rec in records.items():
        item, video = items.get(cena), rec.get('video') or {}
        if not item or item.get('status') == 'descartado' or video.get('status') != 'pronto':
            continue
        if not _current(out, video, source_id):
            old += [_clock(item['inicio_ms'])] if video.get('aprovado') else []
        elif not video.get('aprovado'):
            waiting.append(_clock(item['inicio_ms']))
    result = []
    if waiting:
        result.append('Aprove ou descarte a cena parecida pronta em ' + ', '.join(waiting) + ' (etapa Takes).')
    if old:
        result.append('A cena parecida de ' + ', '.join(old) + ' ficou desatualizada: o vídeo de origem ou o arquivo mudou. Refaça ou descarte.')
    return result


def summary(out):
    """{aparição: situação} para os cartões da lista."""
    if not path(out).is_file():
        return {}
    data = load(out)
    result = {}
    for cena, rec in data['cenas'].items():
        video = rec.get('video') or {}
        status = _live(out, cena, video.get('status'))
        result[cena] = ('aprovada' if status == 'pronto' and video.get('aprovado') else 'conferir' if status == 'pronto' else
                        'gerando' if status in ('preparando', 'enviando', 'gerando') else 'imagem' if rec.get('imagem') or rec.get('imagens') else
                        'iniciada' if rec.get('descricao') else '')
    return {k: v for k, v in result.items() if v}


# ---------- tarefas ----------

def _active_job(out, cena=None):
    key = Path(out).resolve()
    for job in list(M.JOBS.values()):
        if job.kind != 'cena' or job.status not in ACTIVE:
            continue
        try:
            if Path(job.params.get('out', '')).resolve() == key and (cena is None or job.params.get('cena') == cena):
                return job
        except (OSError, ValueError):
            continue
    return None


def _live(out, cena, status):
    """'gerando' sem tarefa viva significa que o app fechou no meio."""
    return 'interrompido' if status in ('preparando', 'enviando', 'gerando') and _active_job(out, cena) is None else status


def _free(out, cena):
    if _active_job(out, cena):
        raise ValueError('Esta cena já está sendo gerada. Aguarde terminar.')


def _submit(out, cena, title, run):
    return M.submit('cena', title, run, 'cena', dedupe_key='cena:' + str(Path(out).resolve()) + ':' + cena, out=str(out), cena=cena)


def _authorized(value, expected):
    if type(value) is not int or value != expected:
        raise ValueError('O custo mudou: confira o valor e autorize de novo.')


# ---------- quadros e fotos do produto ----------

def _frame(job, src, ms, target, scale):
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.stem + '.parcial' + target.suffix)
    try:
        M.run_proc(job, [M.FFMPEG, '-y', '-v', 'error', '-ss', f'{max(0, ms) / 1000:.6f}', '-i', str(src), '-an', '-frames:v', '1', '-update', '1',
                         '-vf', scale, '-q:v', '2', str(temporary)])
        if not temporary.is_file() or not temporary.stat().st_size:
            raise ValueError('Não foi possível ler este quadro do vídeo original.')
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def _times(item, duration_ms):
    a, b = item['inicio_ms'], min(item['fim_ms'], duration_ms - 40)
    return list(dict.fromkeys(round(a + (b - a) * p) for p in (.1, .3, .5, .7, .9)))


def _source_key(out): return T.digest(['cena-quadro', *T.source_identity(T.source(out))])[:10]


def _picture(out, item, ms, size, job=None):
    """Quadro do original em JPEG, limitado a `size` pixels no lado menor."""
    target = _dir(out, item['id']) / f'quadro_{int(ms)}_{size}_{_source_key(out)}.jpg'
    if not target.is_file():
        scale = f"scale='if(gt(iw,ih),-2,min(iw,{size}))':'if(gt(iw,ih),min(ih,{size}),-2)'"
        _frame(job or M.Job('cena_quadro', 'Quadro da cena', None), T.source(out), ms, target, scale)
    return target


def frames(out, cena):
    """Cinco quadros da aparição, para o editor escolher onde a mão e o produto aparecem melhor."""
    out = Path(out)
    item = _item(out, cena)
    info = T.probe(T.source(out), False)
    if not info['video']:
        raise ValueError('Este trabalho tem só áudio: a cena precisa do vídeo original.')
    times = _times(item, round(info['duration'] * 1000))
    return {'id': cena, 'quadros': [{'ms': ms, 'url': _url(out, _rel(out, _picture(out, item, ms, 240)))} for ms in times]}


def _products(out):
    """Fotos do produto novo na biblioteca de takes; sem foto, o meio de um vídeo do produto."""
    from . import visuais as V
    if not V.path(out).exists():
        return []
    assets = [a for a in V.load(out).get('assets', []) if a.get('uso') == 'produto' or a.get('categoria') in ('produto', 'potes')]
    return sorted((a for a in assets if a.get('categoria') != 'seta'), key=lambda a: (a['kind'] != 'imagem', a.get('kit') or 1, a['name']))


def _product(out, asset_id):
    asset = next((a for a in _products(out) if a['id'] == asset_id), None)
    if not asset or not Path(asset['path']).is_file():
        raise ValueError('Escolha a foto do produto novo. As opções vêm da pasta de takes do projeto.')
    return asset


def _product_photo(out, asset, job):
    target = folder(out) / 'produto' / (T.digest(['produto', asset['id'], asset['stamp']])[:16] + '.jpg')
    if not target.is_file():
        ms = 0 if asset['kind'] == 'imagem' else asset['duration'] * 500
        _frame(job, asset['path'], ms, target, "scale='if(gt(iw,ih),min(iw,1536),-2)':'if(gt(iw,ih),-2,min(ih,1536))'")
    return target


# ---------- descrição e textos do pedido ----------

_TEXT = {'type': 'string'}
SCHEMA = {'type': 'object', 'properties': {
    'tem_pessoa': {'type': 'boolean'}, 'menor_de_idade': {'type': 'boolean'}, 'resumo_pt': _TEXT, 'pessoa': _TEXT, 'acao': _TEXT,
    'movimento': _TEXT, 'enquadramento': _TEXT, 'cenario': _TEXT, 'luz': _TEXT, 'estilo': _TEXT},
    'required': ['tem_pessoa', 'menor_de_idade', 'resumo_pt', 'pessoa', 'acao', 'movimento', 'enquadramento', 'cenario', 'luz', 'estilo']}

READ_PROMPT = """These frames come from one shot of a video ad, in time order after the first one. The FIRST image is the main frame: describe that one. Use the others only to understand the movement.
Someone or something shows a product in the shot. The product will be replaced, so call it "the product" and never write its name, brand, colours, shape or label text.
Answer in JSON. Write in English, except resumo_pt.
- tem_pessoa: true if any part of a person is visible (a hand counts).
- menor_de_idade: true if any person looks under 18.
- resumo_pt: one short sentence in Brazilian Portuguese saying how the product is shown, for a video editor.
- pessoa: general type only (apparent age range, gender presentation, build, hair length and colour, clothing). Do not identify the person and do not describe distinctive facial features. If only hands are visible, say so.
- acao: exactly how the product is held or placed: which hand, finger position, height relative to the body, distance to the camera, tilt, which side faces the camera, where the person looks, expression.
- movimento: what moves during the shot (person, product, camera), in concrete terms.
- enquadramento: shot size, camera height and angle, position of the product and of the person in the frame, depth of field.
- cenario: background and objects, without readable text or brands.
- luz: direction, softness, colour and time of day.
- estilo: how it was filmed (phone selfie, studio, documentary interview, product close-up and so on)."""


def _clean(out, value):
    """Uma linha, sem o nome do produto antigo."""
    from . import deteccao_visual as D
    text = ' '.join(str(value or '').split())[:900]
    try:
        old = [n for n in D.names(D.load(out)) if len(n) > 2]
    except (ValueError, OSError, KeyError, TypeError):
        old = []
    for name in sorted(old, key=len, reverse=True):
        text = re.sub(r'(?<!\w)' + re.escape(name) + r'(?!\w)', 'the product', text, flags=re.I)
    return text


NO_TEXT = 'No subtitles, captions, watermarks, logos, stickers or any other text anywhere except what is printed on the product itself.'
REAL = 'Photorealistic, natural skin texture, anatomically correct hands with five fingers, real contact and shadows between hand and product.'


def _ratio(aspect): return 'vertical 9:16' if aspect == '9:16' else 'horizontal 16:9'


def image_prompt(desc, mode, aspect):
    if mode == 'mesma':
        return ('Edit the first image. Replace only the product shown there with the product from the second image, '
                'which must keep exactly the same shape, proportions, cap, colours and label artwork as in the second image, with the label sharp and readable. '
                'Keep it in the same position, angle and scale in the frame, and adapt only the fingers that touch it. '
                'Keep the person, face, expression, body, clothing, pose, background, light, colours and framing exactly as they are. '
                'Remove any burned-in captions and rebuild what is behind them. ' + NO_TEXT + f' Output a {_ratio(aspect)} frame.')
    person = 'an adult' if desc.get('menor_de_idade') or not desc.get('pessoa') else desc['pessoa']
    parts = [f'A {_ratio(aspect)} frame from a real video. Style: {desc["estilo"]}.' if desc.get('estilo') else f'A {_ratio(aspect)} frame from a real video.']
    if desc.get('tem_pessoa'):
        parts.append(f'Person: a new, fictional adult who does not resemble any real person. General type: {person}.')
    parts += [f'{label}: {desc[key]}.' for label, key in (('Product handling', 'acao'), ('Framing', 'enquadramento'), ('Setting', 'cenario'), ('Light', 'luz')) if desc.get(key)]
    parts.append('The product is exactly the one in the reference image: same shape, proportions, cap, colours and label artwork, label sharp and readable. Use the reference image only for the product, not for its background.')
    parts += [REAL if desc.get('tem_pessoa') else 'Photorealistic, real contact shadows.', NO_TEXT]
    return ' '.join(p.replace('..', '.') for p in parts)


def video_prompt(desc, aspect):
    motion = desc.get('movimento') or 'Small natural movements only.'
    parts = [f'Animate this image as one single continuous {_ratio(aspect)} shot, with no scene cuts. The image is the first frame.', motion.rstrip('.') + '.',
             'The product stays the same object from start to finish: same shape, same size, same label artwork, always sharp and readable, never morphing.']
    if desc.get('tem_pessoa'):
        parts.append('The person keeps the same face, hands and clothing, moves naturally, does not speak and keeps the mouth relaxed. No dialogue.')
    return ' '.join(parts + ['Keep the same place, light and camera style.', NO_TEXT])


def _with_note(prompt, note):
    note = ' '.join(str(note or '').split())
    return prompt + (f' Extra direction from the editor, possibly in Portuguese; follow it: "{note}"' if note else '')


def _aspect(out):
    info = T.probe(T.source(out), False)
    return '16:9' if info['width'] >= info['height'] else '9:16'


def submit_read(out, cena, body):
    out = Path(out)
    item = _item(out, cena)
    if body.get('autoriza_envio') is not True:
        raise ValueError('Autorize o envio dos quadros deste trecho ao Google antes de continuar.')
    info = T.probe(T.source(out), False)
    duration = round(info['duration'] * 1000)
    times = _times(item, duration)
    ms = body.get('quadro_ms', times[len(times) // 2])
    if type(ms) is not int or not item['inicio_ms'] - 2000 <= ms <= min(duration, item['fim_ms'] + 2000):
        raise ValueError('Escolha um quadro dentro desta aparição.')
    secret = _G().key()
    with T.LOCK:
        _free(out, cena)

        def run(job, out, cena):
            job.step = 'Lendo como o produto aparece no quadro'
            chosen = _picture(out, item, ms, 1024, job)
            others = [_picture(out, item, t, 768, job) for t in (times[0], times[-1]) if t != ms]
            found = _G().read(secret, [chosen, *others], READ_PROMPT, SCHEMA)
            desc = {k: bool(found.get(k)) for k in ('tem_pessoa', 'menor_de_idade')}
            desc |= {k: _clean(out, found.get(k)) for k in SCHEMA['properties'] if k not in desc}
            aspect = _aspect(out)
            _update(out, cena, quadro_ms=ms, quadro=_rel(out, chosen), descricao=desc, prompts={m: image_prompt(desc, m, aspect) for m in MODES},
                    prompt_video=video_prompt(desc, aspect), lido_em=_now())
            job.step, job.pct = 'Descrição pronta', 1
            return state(out, cena)
        return _submit(out, cena, 'Cena parecida · ler o quadro', run)


def save(out, cena, body):
    """Escolhas do editor. Nada aqui gera custo."""
    out = Path(out)
    _item(out, cena)
    with T.LOCK:
        rec = load(out)['cenas'].get(cena) or {}
        changes = {}
        if 'modo' in body:
            if body['modo'] not in MODES:
                raise ValueError('Escolha "pessoa parecida" ou "mesma pessoa".')
            changes['modo'] = body['modo']
        mode = changes.get('modo') or rec.get('modo') or MODES[0]
        if 'produto' in body:
            changes['produto'] = _product(out, body['produto'])['id']
        for field in ('ajuste_imagem', 'ajuste_video'):
            if field in body:
                changes[field] = ' '.join(str(body[field] or '').split())[:NOTE_MAX]
        if 'prompt_imagem' in body or 'prompt_video' in body:
            if not rec.get('descricao'):
                raise ValueError('Leia o quadro antes de editar o texto da cena.')
            for field in ('prompt_imagem', 'prompt_video'):
                if field not in body:
                    continue
                value = str(body[field] or '').strip()
                if not 20 <= len(value) <= PROMPT_MAX:
                    raise ValueError('O texto da cena precisa ter entre 20 e 6.000 caracteres.')
                if field == 'prompt_imagem':
                    changes['prompts'] = {**rec['prompts'], mode: value}
                else:
                    changes['prompt_video'] = value
        if 'autoriza_pessoa' in body:
            if body['autoriza_pessoa'] not in (True, False):
                raise ValueError('Confirme a autorização marcando a caixa do termo.')
            changes['autorizacao'] = {'confirmado_em': _now(), 'editor': str(body.get('editor') or ''), 'termo': TERMO_VERSAO} if body['autoriza_pessoa'] else None
        _update(out, cena, **changes)
    return state(out, cena)


def _consented(rec): return (rec.get('autorizacao') or {}).get('termo') == TERMO_VERSAO


# ---------- imagem ----------

def submit_image(out, cena, body):
    out, G = Path(out), _G()
    _item(out, cena)
    _authorized(body.get('autoriza_centavos'), G.IMAGE_CENTS)
    rec = load(out)['cenas'].get(cena) or {}
    if not rec.get('descricao'):
        raise ValueError('Leia o quadro antes de gerar a imagem.')
    mode = rec.get('modo') or MODES[0]
    if mode == 'mesma':
        if rec['descricao'].get('menor_de_idade'):
            raise ValueError('Há alguém que parece menor de idade neste quadro: use "pessoa parecida", que gera um adulto novo.')
        if rec['descricao'].get('tem_pessoa') and not _consented(rec):
            raise ValueError('Para manter a mesma pessoa, confirme que ela é adulta e autorizou o uso da imagem.')
    asset = _product(out, rec.get('produto'))
    secret = G.key()
    prompt = _with_note(rec['prompts'][mode], rec.get('ajuste_imagem'))
    with T.LOCK:
        _free(out, cena)
        _update(out, cena, imagem_status='gerando', imagem_erro=None)

        def run(job, out, cena):
            try:
                job.step = 'Preparando a foto do produto novo'
                pictures = [_product_photo(out, asset, job)]
                if mode == 'mesma':
                    pictures.insert(0, _picture(out, _item(out, cena), rec['quadro_ms'], 1080, job))
                if job.cancel:
                    raise M.Cancelled()
                name = uuid.uuid4().hex[:10]
                job.step = 'O Google está gerando a imagem (costuma levar menos de 1 minuto)'
                file = G.image(secret, prompt, pictures, _aspect(out), _dir(out, cena) / f'imagem_{name}.jpg')
            except G.Incerto as error:
                _spend(out, cena, 'imagem', G.IMAGE_CENTS, sure=False)
                _update(out, cena, imagem_status='erro', imagem_erro=str(error))
                raise
            except M.Cancelled:
                _update(out, cena, imagem_status=None)
                raise
            except Exception as error:
                _update(out, cena, imagem_status='erro', imagem_erro=M.friendly_error(error, job))
                raise
            _spend(out, cena, 'imagem', G.IMAGE_CENTS)
            with T.LOCK:
                images = (load(out)['cenas'].get(cena) or {}).get('imagens', [])
                _update(out, cena, imagem_status='pronto', imagens=[*images, {'id': name, 'arquivo': _rel(out, file), 'modo': mode, 'quando': _now()}])
            job.step, job.pct = 'Imagem pronta: confira o rótulo e a mão', 1
            return state(out, cena)
        return _submit(out, cena, 'Cena parecida · gerar imagem', run)


def approve_image(out, cena, image):
    out = Path(out)
    _item(out, cena)
    with T.LOCK:
        _free(out, cena)
        rec = load(out)['cenas'].get(cena) or {}
        found = next((i for i in rec.get('imagens', []) if i['id'] == image), None)
        if not found or not (out / found['arquivo']).is_file():
            raise ValueError('Imagem não encontrada. Gere outra.')
        _update(out, cena, imagem=image)
    return state(out, cena)


# ---------- vídeo ----------

def _seconds(value):
    G = _G()
    if type(value) is not int or not G.MIN_SECONDS <= value <= G.MAX_SECONDS:
        raise ValueError(f'Escolha entre {G.MIN_SECONDS} e {G.MAX_SECONDS} segundos.')
    return value


def _archive(rec):
    """Guarda o vídeo anterior no histórico: nada pago é apagado."""
    video = rec.get('video') or {}
    if video.get('arquivo') or video.get('bruto') or _unpaid(video):
        rec.setdefault('historico', []).append({k: v for k, v in video.items() if k != 'aprovado'})
    rec['video'] = {}
    return rec


def submit_video(out, cena, body):
    out, G = Path(out), _G()
    _item(out, cena)
    seconds = _seconds(body.get('segundos'))
    cents = G.video_cents(seconds)
    _authorized(body.get('autoriza_centavos'), cents)
    secret = G.key()
    with T.LOCK:
        _free(out, cena)
        data = load(out)
        rec = data['cenas'].get(cena) or {}
        image = next((i for i in rec.get('imagens', []) if i['id'] == rec.get('imagem')), None)
        if not image or not (out / image['arquivo']).is_file():
            raise ValueError('Aprove uma imagem antes de gerar o vídeo.')
        prompt = _with_note(rec['prompt_video'], rec.get('ajuste_video'))
        _archive(rec)
        rec['video'] = {'status': 'preparando', 'segundos': seconds, 'centavos': cents, 'imagem': image['id'], 'pedido_em': _now(),
                        'fonte': T.source_identity(T.source(out))}
        data['cenas'][cena] = rec
        T.write(path(out), data)

        def run(job, out, cena):
            def start():
                job.step = 'Enviando a imagem aprovada ao Google'
                _update_video(out, cena, status='enviando')
                remote, data = G.start_video(secret, prompt, Path(out) / image['arquivo'], _aspect(out), seconds)
                # O número do pedido fica salvo antes da espera: se o app fechar, o vídeo é buscado sem pagar de novo.
                _update_video(out, cena, status='gerando', interacao=remote, aceito=True)
                return remote, data
            return _run_video(job, out, cena, secret, start)
        return _submit(out, cena, 'Cena parecida · gerar vídeo', run)


def submit_resume(out, cena):
    """Busca um vídeo já pedido. Não gera nem cobra nada."""
    out = Path(out)
    _item(out, cena)
    secret = _G().key()
    with T.LOCK:
        _free(out, cena)
        video = (load(out)['cenas'].get(cena) or {}).get('video') or {}
        if not _resumable(video, _live(out, cena, video.get('status'))):
            raise ValueError('Não há vídeo pedido para buscar nesta cena.')
        _update_video(out, cena, status='gerando', erro=None)

        def run(job, out, cena):
            return _run_video(job, out, cena, secret, lambda: (video.get('interacao'), None))
        return _submit(out, cena, 'Cena parecida · buscar vídeo', run)


def _resumable(video, status):
    return status in ('interrompido', 'erro') and not video.get('sem_retomar') and bool(video.get('interacao') or video.get('bruto'))


def _stopped(video):
    if _resumable(video, 'interrompido'):
        return None if video.get('bruto') else 'O Google já tinha recebido este pedido, que pode ser cobrado mesmo parado aqui. Busque o vídeo em vez de gerar outro.'
    if _unpaid(video):
        return 'O app parou durante o envio deste pedido. Confira o consumo no Google AI Studio antes de gerar outro.'
    return 'O pedido parou antes de ser enviado. Nada foi cobrado.'


def _run_video(job, out, cena, secret, start):
    out, G = Path(out), _G()
    video = (load(out)['cenas'].get(cena) or {}).get('video') or {}
    raw = out / video['bruto'] if video.get('bruto') else _dir(out, cena) / f'bruto_{uuid.uuid4().hex[:10]}.mp4'
    try:
        if not raw.is_file():
            remote, data = start()
            data = G.wait_video(secret, remote, job, data) if remote else data
            job.step = 'Baixando o vídeo pronto'
            G.save_video(secret, data, raw, job)
            _update_video(out, cena, bruto=_rel(out, raw))
            _spend(out, cena, 'video', video.get('centavos') or 0)
            G.forget(secret, remote)
        job.step = 'Ajustando ao tamanho e aos quadros da VSL'
        target, count = _conform(job, out, cena, raw)
    except M.Cancelled:
        _update_video(out, cena, status='interrompido')
        raise
    except G.Incerto as error:
        _spend(out, cena, 'video', video.get('centavos') or 0, sure=False)
        _update_video(out, cena, status='erro', erro=str(error), sem_retomar=True)
        raise
    except Exception as error:
        _update_video(out, cena, status='erro', erro=M.friendly_error(error, job), sem_retomar=isinstance(error, G.Falhou) and error.definitivo)
        raise
    with T.LOCK:
        done = _update_video(out, cena, arquivo=_rel(out, target), frames=count, status='pronto', erro=None, aprovado=False, pronto_em=_now())
        _update_video(out, cena, assinatura=record_signature(out, done))
    job.step, job.pct = 'Cena pronta: assista e aprove', 1
    return state(out, cena)


def _conform(job, out, cena, raw):
    """Mesmo tamanho e mesma taxa de quadros da VSL, sem áudio."""
    info = T.probe(T.source(out), False)
    fps, width, height = info['fps'], info['width'], info['height']
    seconds = T.probe(raw, False)['duration']
    count = math.floor(seconds * fps + 1e-3)
    if count < 1:
        raise ValueError('O vídeo gerado veio vazio.')
    target = _dir(out, cena) / f'cena_{uuid.uuid4().hex[:10]}.mp4'
    temporary = target.with_name(target.stem + '.parcial.mp4')
    try:
        M.run_proc(job, [M.FFMPEG, '-y', '-v', 'error', '-i', str(raw), '-an', '-vf',
                         f'fps={fps:.8f},scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,'
                         f'tpad=stop_mode=clone:stop_duration=0.2,trim=end_frame={count},setpts=N/({fps:.8f}*TB)',
                         '-r', str(fps), '-fps_mode', 'cfr', '-frames:v', str(count), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18',
                         '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(temporary)])
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target, count


def approve(out, cena, signature_seen):
    out = Path(out)
    _item(out, cena)
    with T.LOCK:
        _free(out, cena)
        video = (load(out)['cenas'].get(cena) or {}).get('video') or {}
        if not _current(out, video, T.source_identity(T.source(out))) or signature_seen != video.get('assinatura'):
            raise ValueError('A cena mudou. Assista de novo antes de aprovar.')
        _update_video(out, cena, aprovado=True, aprovado_em=_now())
    return state(out, cena)


def discard(out, cena):
    """Tira a cena da montagem. Os arquivos ficam na pasta do projeto."""
    out = Path(out)
    with T.LOCK:
        _free(out, cena)
        data = load(out)
        rec = data['cenas'].get(cena)
        if not rec:
            raise ValueError('Esta aparição não tem cena para descartar.')
        _archive(rec)
        T.write(path(out), data)
    return state(out, cena)


def keep(out, cena):
    """Copia o vídeo para a pasta de takes do produto, com um nome que o app reconhece como take de produto."""
    from . import visuais as V
    out = Path(out)
    item = _item(out, cena)
    video = (load(out)['cenas'].get(cena) or {}).get('video') or {}
    if not video.get('arquivo') or not (out / video['arquivo']).is_file():
        raise ValueError('Gere e confira o vídeo antes de guardar.')
    root = Path(V.load(out).get('root') or '') if V.path(out).exists() else Path()
    if not root.is_absolute() or not root.is_dir():
        raise ValueError('Escolha a pasta de takes deste projeto antes de guardar a cena.')
    letter = 'H' if _aspect(out) == '16:9' else 'V'
    name = f'PRODUTO - cena {out.name[:40]} {_clock(item["inicio_ms"]).replace(":", "m")} {Path(video["arquivo"]).stem[-4:]} - {letter}.mp4'
    target = root / 'Cenas geradas' / re.sub(r'[<>:"/\\|?*]+', '_', name)
    if not target.exists():
        target.parent.mkdir(exist_ok=True)
        temporary = target.with_name('.' + uuid.uuid4().hex + '.parcial')
        try:
            shutil.copy2(out / video['arquivo'], temporary)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    _update_video(out, cena, guardado=str(target))
    return state(out, cena)


# ---------- estado para a tela ----------

def _account():
    from . import credenciais as C
    try:
        return bool(C.store.get(_G().PROVIDER))
    except RuntimeError:
        return False


def state(out, cena):
    from . import fechamento as FC
    out, G = Path(out), _G()
    item = _item(out, cena)
    data = load(out)
    rec = data['cenas'].get(cena) or {}
    info = T.probe(T.source(out), False)
    fps = info['fps']
    changes = _changes(out, info)
    start, stop = _span(item, changes, FC.windows(changes, fps), fps)
    video = rec.get('video') or {}
    status = _live(out, cena, video.get('status'))
    current = _current(out, video, T.source_identity(T.source(out)))
    products = _products(out)
    chosen = rec.get('produto') if any(a['id'] == rec.get('produto') for a in products) else None
    mode = rec.get('modo') or MODES[0]
    window = (stop - start) / fps
    warnings = []
    if item.get('antes_da_mencao'):
        warnings.append('Este trecho vem antes da primeira menção: confira se o produto novo já pode aparecer aqui.')
    if window > G.MAX_SECONDS:
        warnings.append(f'O trecho dura {window:.1f} s e o vídeo gerado vai até {G.MAX_SECONDS} s: o restante continua com os takes.'.replace('.', ',', 1))
    if not products:
        warnings.append('Escolha antes a pasta de takes do projeto: a foto do produto novo vem de lá.')
    elif video.get('frames') and status == 'pronto' and video['frames'] < stop - start:
        warnings.append('O vídeo é mais curto que o trecho: o final continua com os takes.')
    job = _active_job(out, cena)
    media = '/fatiador/visual-media/' + quote(out.name) + '/'
    spent = data['gastos']
    waiting = [v for r in data['cenas'].values() for v in [r.get('video') or {}, *r.get('historico', [])] if _unpaid(v)]
    return {
        'id': cena, 'inicio_ms': item['inicio_ms'], 'fim_ms': item['fim_ms'], 'janela_s': round(window, 2), 'proporcao': _aspect(out), 'avisos': warnings,
        'chave': _account(), 'quadro_ms': rec.get('quadro_ms'), 'quadro_url': _url(out, rec['quadro']) if rec.get('quadro') and (out / rec['quadro']).is_file() else None,
        'lido': bool(rec.get('descricao')), 'resumo': (rec.get('descricao') or {}).get('resumo_pt', ''), 'tem_pessoa': (rec.get('descricao') or {}).get('tem_pessoa', True),
        'menor_de_idade': (rec.get('descricao') or {}).get('menor_de_idade', False),
        'modo': mode, 'prompt_imagem': (rec.get('prompts') or {}).get(mode, ''), 'prompt_video': rec.get('prompt_video', ''),
        'ajuste_imagem': rec.get('ajuste_imagem', ''), 'ajuste_video': rec.get('ajuste_video', ''),
        'termo': TERMO, 'autorizado': _consented(rec),
        'produtos': [{'id': a['id'], 'nome': a['name'], 'tipo': a['kind'], 'url': media + a['id'] + ('' if a['kind'] == 'imagem' else f'#t={a["duration"] / 2:.2f}')} for a in products[:24]],
        'produto': chosen, 'imagens': [{'id': i['id'], 'url': _url(out, i['arquivo']), 'modo': i.get('modo')} for i in rec.get('imagens', []) if (out / i['arquivo']).is_file()],
        'imagem': rec.get('imagem'), 'imagem_erro': rec.get('imagem_erro') if _live(out, cena, rec.get('imagem_status')) == 'erro' else
        'O app fechou durante a geração desta imagem. Ela pode ter sido cobrada.' if _live(out, cena, rec.get('imagem_status')) == 'interrompido' else None,
        'video': {'status': status, 'url': _url(out, video['arquivo']) if video.get('arquivo') and (out / video['arquivo']).is_file() else None,
                  'aprovado': bool(video.get('aprovado')) and current, 'desatualizado': status == 'pronto' and not current,
                  'assinatura': video.get('assinatura') if current else None, 'segundos': video.get('segundos'), 'imagem': video.get('imagem'),
                  'erro': _stopped(video) if status == 'interrompido' else video.get('erro'), 'retomavel': _resumable(video, status), 'guardado': video.get('guardado')} if video else None,
        'segundos': suggested_seconds(stop - start, fps), 'segundos_min': G.MIN_SECONDS, 'segundos_max': G.MAX_SECONDS,
        'centavos': {'imagem': G.IMAGE_CENTS, 'video': {str(s): G.video_cents(s) for s in range(G.MIN_SECONDS, G.MAX_SECONDS + 1)}},
        'modelos': {'imagem': G.IMAGE_LABEL, 'video': G.VIDEO_LABEL},
        'gasto': {'centavos': sum(g['centavos'] for g in spent if g.get('confirmado')), 'incerto_centavos': sum(g['centavos'] for g in spent if not g.get('confirmado')) + sum(v.get('centavos') or 0 for v in waiting),
                  'imagens': sum(g['tipo'] == 'imagem' for g in spent), 'videos': sum(g['tipo'] == 'video' for g in spent)},
        'tarefa': job.to_dict() if job else None}
