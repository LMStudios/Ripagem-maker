def render_still(job, out, segment, asset, file):
    """Imagem da pasta como vídeo do tamanho da sequência. No preenchimento, com zoom suave e,
    se a fonte for um vídeo do produto, a partir de um quadro do meio dele."""
    from . import ml_core as M
    info = T.probe(T.source(out))
    fps = info['fps']
    frames = segment['end_frame'] - segment['start_frame']
    movement = segment.get('movimento') if segment.get('preenchimento') else None
    key = T.digest([asset['id'], asset['stamp'], frames, fps, info['width'], info['height']] +
                   ([movement, segment.get('quadro_s'), MT.ZOOM] if movement else []))
    target = Path(out) / 'trocas' / 'visuais' / ('imagem-' + key + '.mp4')
    if not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.stem + '-' + uuid.uuid4().hex + '.mp4')
        scale = f"scale={info['width']}:{info['height']}:force_original_aspect_ratio=increase,crop={info['width']}:{info['height']},setsar=1"
        still = target.with_name(target.stem + '-' + uuid.uuid4().hex + '.png')
        try:
            if movement:
                source = file
                if asset['kind'] == 'video':
                    M.run_proc(job, [M.FFMPEG, '-y', '-v', 'error', '-ss', f"{segment.get('quadro_s') or 0:.3f}", '-i', str(file),
                                     '-an', '-frames:v', '1', '-update', '1', str(still)])
                    source = still
                MT.motion_clip(job, source, temporary, frames, info, movement)
            else:
                M.run_proc(job, [M.FFMPEG, '-y', '-v', 'error', '-loop', '1', '-framerate', str(fps), '-i', str(file),
                                 '-frames:v', str(frames), '-an', '-vf', scale, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(temporary)])
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
            still.unlink(missing_ok=True)
    return dict(segment, file=target.relative_to(out).as_posix(), render_key=key)


"""Referencia mídias originais, com duração inteira ou encaixe na timeline."""
import math,random,uuid
from pathlib import Path
from . import trocas as T,montagem as MT,fechamento as FC

def schedule(out,state,seed=None,job=None,preserve=False,fit_if_needed=False):
    from . import visuais as V
    from .workflow import require_takes
    require_takes(out)
    info=T.probe(T.source(out));fps=info['fps'];plan=T.load(out);selected=[r for r in plan['itens'] if r.get('aprovado') and r.get('audio',{}).get('fit')];changes=MT.edits(out,selected,info)
    closures=FC.windows(changes,fps) if state.get('modo_takes')=='inteiro' else []
    rows=V.covered_mentions(out,state);intervals=[];total=round(info['duration']*fps)+sum(c['extra'] for c in changes)
    total=FC.position(total,closures)
    for row in rows:
        a=MT.shift(round(row['start']/1000*fps),changes);b=MT.shift(round(row['end']/1000*fps),changes)
        a,b=FC.position(a,closures),FC.position(b,closures)
        if b>a:intervals.append((a,b,row))
    first=0 if plan.get('somente_valores') else V.first_product_mention(out)
    first_frame=MT.shift(round(first/1000*fps),changes) if first is not None else 0
    first_frame=FC.position(first_frame,closures)
    if state.get('modo_takes')=='inteiro' and state.get('ajustar_janela'):
        groups=[]
        for start,end,row in intervals:
            if groups and start-groups[-1][1]<=round(.5*fps):
                a,b,prior=groups[-1]
                kits={k for k in (prior.get('kit'),row.get('kit')) if k is not None}
                if len(kits)<=1:
                    sources=prior.get('intervalos_originais',[prior['id']])+[row['id']]
                    combined=dict(prior,id='grupo_'+T.digest(sources),kit=next(iter(kits),None),
                                  intervalos_originais=sources,start=min(prior['start'],row['start']),end=max(prior['end'],row['end']),text=prior.get('text','')+' · '+row.get('text',''))
                    groups[-1]=(a,max(b,end),combined)
                    continue
            groups.append((start,end,row))
        intervals=groups
    review=[]
    if not intervals and not state.get('coverage_markers'):raise ValueError('Selecione uma menção ou fala para cobrir.')
    old_segments=state.get('segments',[]) if preserve else [];pending={i['mention'] for i in state.get('issues',[])};kept={}
    for segment in old_segments:
        if segment['mention'] not in pending:kept.setdefault(segment['mention'],[]).append(segment)
    rng=random.Random(seed if seed is not None else uuid.uuid4().hex);rank={a['id']:rng.random() for a in state['assets']};usage={};screen={};last=None;segments=[];issues=[];notes=[]
    # Cena parecida aprovada já cobre a aparição: a falta de take ali não vira pendência.
    from . import cenas as CE
    scenes=CE.covered(out,changes,fps,lambda frame:FC.position(MT.shift(frame,changes),closures))
    for index,(start,end,row) in enumerate(intervals):
        if V.manual_authorized(state,row):continue
        bound=intervals[index+1][0] if index+1<len(intervals) else total
        if start<0 or end>bound or start>=end:raise ValueError('As janelas visuais estão sobrepostas ou fora da montagem.')
        existing=kept.get(row['id'])
        if existing:
            if existing[0]['start_frame']!=start or existing[-1]['end_frame']<end:raise ValueError('Os intervalos mudaram. Prepare os takes novamente antes de preencher as pendências.')
            segments.extend(existing)
            for segment in existing:
                aid=segment['asset'];usage[aid]=usage.get(aid,0)+1;screen[aid]=screen.get(aid,0)+segment['end_frame']-segment['start_frame']
            last=existing[-1]['asset'];continue
        next_fixed=kept.get(intervals[index+1][2]['id'],[]) if index+1<len(intervals) else []
        next_asset=next_fixed[0]['asset'] if next_fixed else None
        authorized=V.random_authorized(state,row)
        chosen_kit=row.get('kit');fallback=False
        old_product=row.get('produto_antigo')
        # Produto antigo na imagem: nunca presume quantidade pelo kit padrão.
        random_product=authorized or row.get('kit') is None and (old_product or not state.get('kit_sem_quantidade'))
        # Ordem de tentativa: a primeira lista com vídeos que cobrem a janela sem repetir em sequência vence.
        # Nada para o processo: faltando o kit, entram takes sem quantidade (UGC, esteira, estoque), variando.
        if authorized:
            options=[('produto',product_videos(state))]
        elif row.get('kit') is None and state.get('kit_sem_quantidade') and not old_product:
            chosen_kit=state['kit_sem_quantidade'];fallback=True
            options=[('kit',[a for a in videos(state) if a.get('kit')==chosen_kit]),('ugc',ugc_videos(state)),('generico',generic_videos(state))]
        elif old_product:
            options=[('produto',product_videos(state)),('ugc',ugc_videos(state)),('generico',generic_videos(state))]
        elif row.get('kit') is None:
            # Fala sem quantidade: UGC da pasta, variando; sem UGC, produto de qualquer kit; depois apoio.
            options=[('ugc',ugc_videos(state)),('produto',product_videos(state)),('generico',generic_videos(state))]
        else:
            options=[('kit',[a for a in videos(state) if a.get('kit')==row.get('kit')]),('generico',generic_videos(state))]
        if state.get('nomes_livres'):
            stills = [a for a in state['assets'] if a['kind'] == 'imagem' and a.get('categoria') != 'seta']
            exact = [a for a in stills if chosen_kit is not None and a.get('kit') == chosen_kit]
            if exact:
                options.insert(1, ('imagem', exact))
            options.append(('imagem', [a for a in stills if a.get('kit') is None]))
        primary=options[0][0]  # o que a fala pedia; se faltar, o substituto fica anotado
        options=[(name,items) for name,items in options if items]
        has_scene=bool(old_product) and any(a<=start and end<=b for a,b in scenes)
        if not options and has_scene:continue
        if not options:
            issues.append({'mention':row['id'],'code':'kit' if row.get('kit') is not None else 'generico','kit':chosen_kit,'inicio_ms':row['start'],'fim_ms':row['end'],
                           'error':f'Não há vídeo para o kit {chosen_kit} nem takes sem quantidade (UGC, esteira ou estoque) na pasta.' if row.get('kit') is not None else
                           'A pasta não tem takes UGC, de produto ou de apoio para cobrir este trecho.'});continue
        original_start,original_end=start,end
        picks=None;used_pool=None;pool=[];window=None
        for name,items in options:
            if name == 'imagem':
                available = [a for a in items if a['id'] not in (last, next_asset)]
                if available:
                    image = min(available, key=lambda a: (usage.get(a['id'], 0), rank[a['id']]))
                    picks, used_pool, choices, start, end = [image['id']], name, [image], original_start, original_end
                    break
                continue
            pool=pool+[a for a in items if a['id'] not in {b['id'] for b in pool}]
            start,end=original_start,original_end
            picks,choices,start,end,window=_attempt(state,pool,start,end,bound,first_frame,segments,fps,last,next_asset,usage,screen,rank,job)
            if picks is not None:used_pool=name;break
        fitted = False
        if picks is None and fit_if_needed and state.get('modo_takes') == 'inteiro':
            fitted_state = dict(state, modo_takes='encaixar')
            pool = []
            for name, items in options:
                pool.extend(a for a in items if a['kind'] == 'video' and a['id'] not in {b['id'] for b in pool})
                if not pool:
                    continue
                picks,choices,start,end,window=_attempt(fitted_state,pool,original_start,original_end,bound,first_frame,segments,fps,last,next_asset,usage,screen,rank,job)
                if picks is not None:
                    used_pool, fitted = name, True
                    notes.append({'mention':row['id'],'motivo':'Take ajustado à duração da janela, sem mover os intervalos vizinhos.'})
                    break
        if picks is None and has_scene:continue
        if picks is None:
            issues.append({'mention':row['id'],'code':'variedade' if state.get('modo_takes')=='encaixar' else 'duracao','inicio_ms':row['start'],'fim_ms':row['end'],'error':'Não há combinação de vídeos completos para esta janela sem repetir em sequência. Escolha vídeos compatíveis, ajuste os tempos ou ative “Permitir estender a janela visual”. Nenhum vídeo foi cortado ou congelado.'});continue
        if window:review.append(dict(window,mention=row['id'],kit=chosen_kit,janelas=len(row.get('intervalos_originais',[row['id']]))))
        if used_pool!=primary and not authorized:
            notes.append({'mention':row['id'],'kit_detectado':row.get('kit'),'substituto':used_pool,'motivo':FALLBACK_REASON[used_pool]})
        generic_fill=used_pool in ('ugc','generico','imagem') or used_pool=='produto' and row.get('kit') is None
        assets={a['id']:a for a in choices};lengths={a['id']:end-start if a['kind']=='imagem' else max(1,round(a['duration']*fps)) for a in choices}
        cursor=start
        for aid in picks:
            asset=assets[aid];length=min(lengths[aid],end-cursor) if fitted or state.get('modo_takes')=='encaixar' else lengths[aid];segments.append({'mention':row['id'],'asset':aid,'kit':asset.get('kit') if (random_product or generic_fill) else chosen_kit,'sorteio_produto':random_product or generic_fill,'aleatorio_autorizado':authorized,'kit_detectado':row.get('kit'),'kit_padrao_aplicado':fallback,'substituto':used_pool if used_pool!=primary else None,'start_frame':cursor,'end_frame':cursor+length,'timeline_final':True,'timeline_fechada':state.get('modo_takes')=='inteiro','take_completo':length==lengths[aid]});usage[aid]=usage.get(aid,0)+1;screen[aid]=screen.get(aid,0)+length;cursor+=length;last=aid
    segments=sorted(segments+fill_gaps(out,state,plan,changes,closures,first_frame,segments,fps,rng),key=lambda x:(x['start_frame'],x['end_frame']))
    state.update(segments=segments,issues=issues,revisao_intervalos=review,fallbacks=notes+[{'mention':r['id'],'kit_detectado':r.get('kit'),'motivo':'Potes aleatórios autorizados pelo usuário; conferir quantidade visual.'} for r in rows if V.random_authorized(state,r)],prepared=None,fps=fps,timeline_final=True,timeline_fechada=state.get('modo_takes')=='inteiro',coverage_mentions=[r for r in rows if r.get('fala')]);V.write(out,state);return state


FILL_MIN_S = .2


def fill_sources(state):
    """Para o espaço extra: imagens do produto da pasta; sem imagem, um quadro de um vídeo do produto."""
    stills = [a for a in state['assets'] if a['kind'] == 'imagem' and a.get('categoria') != 'seta']
    product = [a for a in stills if a.get('uso') == 'produto' or a.get('categoria') in ('produto', 'potes')]
    return product or stills or product_videos(state)


def fill_gaps(out, state, plan, changes, closures, first_frame, segments, fps, rng):
    """Fala nova maior que a original, depois da apresentação e sem take por cima: imagem do produto com zoom.

    Antes da apresentação o produto novo não aparece: lá fica o zoom na própria imagem (montagem.hold)."""
    if plan.get('somente_valores'):
        return []
    sources = fill_sources(state)
    if not sources:
        return []
    from . import avatares as AV
    avatars = AV.approved_takes(out, plan)
    covered = [(s['start_frame'], s['end_frame']) for s in segments]
    result, usage, last = [], {}, None
    move = MT.first_move(T.path_text(T.source(out)) + ':takes')
    for e in changes:
        if e['extra'] <= 0 or e['row']['id'] in avatars:
            continue
        a, b = FC.position(e['end'] - e['extra'], closures), FC.position(e['end'], closures)
        if b <= a or a < first_frame:
            continue
        pieces = [(a, b)]
        for x, y in covered:
            pieces = [p for lo, hi in pieces for p in ((lo, min(hi, x)), (max(lo, y), hi)) if p[1] > p[0]]
        for lo, hi in pieces:
            if hi - lo < round(FILL_MIN_S * fps):
                continue
            options = [x for x in sources if x['id'] != last] or sources
            asset = min(options, key=lambda x: (usage.get(x['id'], 0), rng.random()))
            usage[asset['id']] = usage.get(asset['id'], 0) + 1
            last = asset['id']
            segment = {'mention': 'preenchimento_' + e['row']['id'], 'troca': e['row']['id'], 'asset': asset['id'], 'preenchimento': True,
                       'movimento': move, 'kit': asset.get('kit'), 'sorteio_produto': True, 'start_frame': lo, 'end_frame': hi,
                       'timeline_final': True, 'timeline_fechada': state.get('modo_takes') == 'inteiro', 'take_completo': False}
            if asset['kind'] == 'video':
                segment['quadro_s'] = round(max(0, asset.get('duration') or 0) / 2, 3)
            result.append(segment)
            move = MT.MOVES[1 - MT.MOVES.index(move)]
    return result


FALLBACK_REASON = {
    'ugc': 'Sem take para esta fala: coberta com takes UGC da pasta, sem quantidade.',
    'produto': 'Sem take UGC: coberta com takes de produto de outra quantidade.',
    'imagem': 'Imagem da pasta usada para cobrir o intervalo.',
    'generico': 'Sem take da quantidade falada: coberta com takes sem quantidade (UGC, esteira ou estoque).',
    'kit': '',
}


def videos(state):
    return [a for a in state['assets'] if a['kind'] == 'video']


def product_videos(state):
    return [a for a in videos(state) if a.get('uso') == 'produto']


def ugc_videos(state):
    """UGC sem quantidade no nome (ex.: "UGC 01 - V", "MAE UGC 03")."""
    return [a for a in videos(state) if a.get('categoria') == 'ugc' and a.get('kit') is None]


def generic_videos(state):
    """Takes sem quantidade: UGC, esteira, estoque e produto genérico. Seta (gráfico) não cobre fala."""
    categories = {'ugc', 'esteira', 'estoque', 'produto'}
    if state.get('nomes_livres'):
        categories.add('outro')
    return [a for a in videos(state) if a.get('kit') is None and a.get('categoria') in categories]


def _attempt(state, choices, start, end, bound, first_frame, segments, fps, last, next_asset, usage, screen, rank, job):
    """Tenta cobrir a janela com estes vídeos; devolve (picks ou None, choices, início, fim, ajuste de janela)."""
    from . import visuais as V
    window = None
    original_start, original_end = start, end
    if state.get('modo_takes') == 'inteiro' and state.get('ajustar_janela'):
        shortest = min(max(1, round(a['duration'] * fps)) for a in choices)
        length = math.ceil((end - start) / shortest) * shortest
        previous_end = segments[-1]['end_frame'] if segments else first_frame
        proposed = max(first_frame, previous_end, end - length)
        if proposed <= start and proposed + length <= bound:
            start, end = proposed, proposed + length
        window = {'inicio_original_frame': original_start, 'fim_original_frame': original_end, 'inicio_frame': start, 'fim_frame': end}
    lengths = {a['id']: max(1, round(a['duration'] * fps)) for a in choices}
    assets = {a['id']: a for a in choices}
    failed = set()
    local = {}
    steps = 0

    def solve(remaining, previous, depth=0):
        nonlocal steps
        steps += 1
        if job and job.cancel:
            raise V.M.Cancelled()
        if remaining == 0:
            return []
        if steps > 6000 or depth > 150:
            return None
        key = (remaining, previous)
        if key in failed:
            return None
        used = (end - start) - remaining
        eligible = [aid for aid in assets if aid != previous and (lengths[aid] <= remaining or state.get('ajustar_janela') and start + used + lengths[aid] <= bound)]
        eligible.sort(key=lambda aid: (usage.get(aid, 0) + local.get(aid, 0), screen.get(aid, 0) + local.get(aid, 0) * lengths[aid], rank[aid]))
        for aid in eligible:
            length = lengths[aid]
            if length >= remaining:
                if aid == next_asset:
                    continue
                return [aid]
            local[aid] = local.get(aid, 0) + 1
            tail = solve(remaining - length, aid, depth + 1)
            local[aid] -= 1
            if tail is not None:
                return [aid] + tail
        failed.add(key)
        return None
    if state.get('modo_takes') == 'encaixar':
        picks = []
        remaining = end - start
        previous = last
        temp_usage = dict(usage)
        while remaining > 0:
            if job and job.cancel:
                raise V.M.Cancelled()
            eligible = [aid for aid in assets if aid != previous and not (lengths[aid] >= remaining and aid == next_asset)]
            if not eligible:
                picks = None
                break
            eligible.sort(key=lambda aid: (temp_usage.get(aid, 0), screen.get(aid, 0), rank[aid]))
            pick = eligible[0]
            picks.append(pick)
            temp_usage[pick] = temp_usage.get(pick, 0) + 1
            remaining -= min(remaining, lengths[pick])
            previous = pick
    else:
        picks = solve(end - start, last)
    return picks, choices, start, end, window if picks is not None else None


def prepare(job,out,state):
    from . import visuais as V
    from .workflow import require_takes
    require_takes(out)
    expected=V.signature(state);assets={a['id']:a for a in state['assets']};result=[]
    for index,segment in enumerate(state['segments'],1):
        if job.cancel:raise V.M.Cancelled()
        asset=assets[segment['asset']];file=Path(asset['path']);stamp=[file.stat().st_size,file.stat().st_mtime_ns]
        if stamp != asset['stamp']:
            raise ValueError('Um take mudou. Leia a pasta novamente.')
        if asset['kind'] == 'imagem' or segment.get('preenchimento'):
            result.append(render_still(job, out, segment, asset, file))
        else:
            result.append(dict(segment, file=str(file.resolve()), source_original=True, stamp=stamp))
        job.step=f'Referenciando vídeo original {index} de {len(state["segments"])}';job.pct=index/len(state['segments'])
    require_takes(out)
    with T.LOCK:
        current=V.load(out)
        if V.signature(current)!=expected:raise ValueError('O plano mudou. Prepare os takes novamente.')
        current.pop('cobertura_desatualizada',None);current['prepared']={'signature':expected,'segments':result,'previews':{},'timeline_final':True};V.write(out,current)
    return {'segmentos':len(result),'reutilizados':len(result),'midias_originais':True,'originais_completos':all(r.get('take_completo') for r in result)}


def render_still(job, out, segment, asset, file):
    from . import ml_core as M
    info = T.probe(T.source(out))
    fps = info['fps']
    frames = segment['end_frame'] - segment['start_frame']
    key = T.digest([asset['id'], asset['stamp'], frames, fps, info['width'], info['height']])
    target = Path(out) / 'trocas' / 'visuais' / ('imagem-' + key + '.mp4')
    if not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.stem + '-' + uuid.uuid4().hex + '.mp4')
        scale = f"scale={info['width']}:{info['height']}:force_original_aspect_ratio=increase,crop={info['width']}:{info['height']},setsar=1"
        try:
            M.encode(job, lambda codec: [M.FFMPEG, '-y', '-v', 'error', '-loop', '1', '-framerate', str(fps), '-i', str(file),
                                         '-frames:v', str(frames), '-an', '-vf', scale, *codec, '-pix_fmt', 'yuv420p', str(temporary)])
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
    return dict(segment, file=target.relative_to(out).as_posix(), render_key=key)
