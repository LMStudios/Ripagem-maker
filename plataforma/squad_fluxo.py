"""Leva cada task do Squad de Ripagem para o fluxo certo do Ripagem Maker.

  ML         → baixa a VSL do início e a do fim e monta a microlead com os dois trechos da task.
  Otimização → baixa a VSL e abre o projeto da Troca de potes em otimização de preços e kits,
               com a tabela de preço da task sugerida na adaptação das três ofertas.
  Ripagem    → baixa a VSL e abre o projeto da Troca de potes do produto antigo para o funil novo.

Nada é gravado no squad: a task é só lida (veja squad.py).
"""
import json
import shutil
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import demandas as D
from . import ml_core as M
from . import squad as S
from . import squad_nomes as N

TASK_FILE = 'squad_task.json'
NAMING_FIELDS = ('task_type', 'funnel', 'vsl_number', 'lead_number', 'lead_version', 'ml_number', 'price_table')

# Ligados pelo app.py: começa a transcrição de um arquivo já no disco e lê o estado dela.
PROJECT_STARTER = None
UPLOADS = None


def codes(row, people):
    return (N.person_code(people.get(row.get('copy_id'))), N.person_code(people.get(S.first_editor(row))))


def identity(row, people):
    """O que o Ripagem Maker guarda da task para nomear a entrega como o squad."""
    copy, editor = codes(row, people)
    return {'id': row['id'], 'tipo': row.get('task_type'), 'nome_task': row.get('name') or '',
            'tarefa': {k: row.get(k) for k in NAMING_FIELDS}, 'copy': copy, 'editor': editor,
            'pitch': N.pitch_short(S.task_pitch(row)), 'link_task': row.get('task_link') or '',
            'vsl_link': row.get('vsl_link') or '', 'produto_antigo': row.get('old_product_name') or ''}


def _time(value):
    return str(value or '').strip()


def ml_plan(row, people, options=None):
    """Plano de demanda: trecho da VSL do início encaixado na VSL do fim."""
    options = options or {}
    cut = row.get('ml_cut') or {}
    start, end = cut.get('start') or {}, cut.get('end') or {}
    if not _time(start.get('link')) or not _time(end.get('link')):
        raise ValueError('A task de ML precisa dos links da VSL do início e da VSL do fim.')
    info = identity(row, people)
    pitch = info['pitch']
    validate = options.get('validar')
    validate = not pitch if validate is None else bool(validate)
    delivery = options.get('entrega') or 'video'
    if validate and delivery == 'xml':
        validate = False
    return {
        'base_url': _time(end['link']), 'corte_original': _time(end.get('from')) or '00:00',
        'fim_original': _time(end.get('to')), 'pitch': pitch, 'ajustar_pitch': False,
        'titulo': info['nome_task'] or 'Task de ML do squad', 'entrega': delivery,
        'variacoes': [{'url': _time(start['link']), 'inicio': _time(start.get('from')), 'fim': _time(start.get('to')),
                       'ate_o_fim': not _time(start.get('to')), 'ml': str(row.get('ml_number') or '')}],
        'validacao': {'ativo': validate, 'termos': info['produto_antigo'], 'motor': options.get('motor') or 'mlx',
                      'idioma': options.get('idioma') or 'auto'},
        'squad': {k: info[k] for k in ('id', 'tarefa', 'copy', 'editor')},
    }


def project_options(row, people, editor_profile=None):
    """Mesmo `prod` que o envio manual monta a partir da tela de Arquivo."""
    from . import identidade_entrega as ID
    info = identity(row, people)
    kind = row.get('task_type')
    funnel = str(row.get('funnel') or '').strip()
    old = info['produto_antigo'].strip()
    prod = {'product': old, 'aliases': '', 'novo': funnel, 'cut': True, 'auto_visual': True,
            'otimizacao': kind == 'otimizacao', 'squad': info}
    if prod['otimizacao']:
        prod['product'] = funnel or old or 'Otimização de preços'
        prod['novo'] = prod['product']
    naming = {'numero_vsl': str(row.get('vsl_number') or ''), 'copy': info['copy'] or '', 'editor': info['editor'] or '',
              'pitch_manual': info['pitch']}
    prod['nomenclatura'] = ID.for_new_project(naming, editor_profile)
    prod['editor_profile'] = editor_profile
    return prod


def _download_project(job, row, people, editor_profile):
    if PROJECT_STARTER is None or UPLOADS is None:
        raise RuntimeError('A Troca de potes não está disponível neste processo.')
    url = _time(row.get('vsl_link'))
    prod = project_options(row, people, editor_profile)
    vid = D.download(job, url, 'VSL da task')
    try:
        meta = M.read_meta(vid)
        source = M.vdir(vid) / meta['arquivo']
        if not meta.get('probe', {}).get('tem_audio', True):
            raise ValueError('A VSL baixada não tem áudio.')
        UPLOADS.mkdir(parents=True, exist_ok=True)
        destination = UPLOADS / f'{uuid.uuid4().hex}{source.suffix or ".mp4"}'
        shutil.move(str(source), str(destination))
    finally:
        # O vídeo vira a fonte do projeto; não fica uma cópia na biblioteca de Microlead's.
        shutil.rmtree(M.vdir(vid), ignore_errors=True)
    if job.cancel:
        destination.unlink(missing_ok=True)
        raise M.Cancelled()
    job.step = 'VSL baixada · transcrição iniciada na Troca de potes'
    name = (row.get('name') or 'Task do squad').strip()[:120] + destination.suffix
    transcription = PROJECT_STARTER(destination, name, prod)
    return {'tipo': row.get('task_type'), 'transcricao': transcription}


def start(task_id, options=None, editor_profile=None):
    """Começa a task: devolve o trabalho em andamento (demanda de ML ou download + transcrição)."""
    row, people = S.raw(task_id)
    kind = row.get('task_type')
    if kind == 'ml':
        plan = ml_plan(row, people, options)
        job = D.submit(plan)
        return {'tipo': 'ml', 'job': job.to_dict()}
    if kind in ('otimizacao', 'ripagem'):
        if not _time(row.get('vsl_link')):
            raise ValueError('A task não tem o link da VSL.')
        D.check_url(_time(row.get('vsl_link')))
        title = ('Otimização' if kind == 'otimizacao' else 'Ripagem') + ' · ' + (row.get('name') or 'task do squad')
        job = M.submit('squad', title, _download_project, 'render', dedupe_key='squad:' + row['id'],
                       row=row, people=people, editor_profile=editor_profile)
        return {'tipo': kind, 'job': job.to_dict()}
    raise ValueError('Task sem tipo: abra pelo fluxo manual (Demandas ou Troca de potes).')


# ----------------------------------------------------------------------------- projeto criado pela task

def save_task(out, info):
    from .diagnostico import atomic_text
    atomic_text(Path(out) / TASK_FILE, json.dumps(info, ensure_ascii=False, indent=2))


def read_task(out):
    try:
        data = json.loads((Path(out) / TASK_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get('tarefa'), dict) else None


def project_name(out, config, pitch):
    """Nome da entrega no formato do squad, para projetos abertos a partir de uma task."""
    info = read_task(out)
    if not info:
        return None
    task = dict(info['tarefa'])
    if config.get('numero_vsl'):
        task['vsl_number'] = int(config['numero_vsl'])
    result = N.final_name_codes(task, config.get('copy') or info.get('copy'), config.get('editor') or info.get('editor'),
                                None if pitch == 'A IDENTIFICAR' else pitch)
    return result['nome'].replace('PITCH ?', 'PITCH A IDENTIFICAR') if result else None


def _amount(value):
    try:
        number = Decimal(str(value).replace(',', '.'))
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite() or number <= 0:
        return None
    return number


def _money(number):
    return f'{number:.2f}' if number != number.to_integral_value() else str(int(number))


def price_demand(table, originals=None):
    """Tabela de preço da task no formato da adaptação de ofertas: "2/3/6 para 1/3/6 (59/39/29 - 59/117/174)"."""
    table = table or {}
    quantities, prices = table.get('quantities') or [], table.get('unit_prices') or []
    if len(quantities) != 3 or len(prices) != 3:
        return None
    try:
        quantities = [int(q) for q in quantities]
    except (TypeError, ValueError):
        return None
    units = [_amount(p) for p in prices]
    if any(u is None for u in units) or len(set(quantities)) != 3:
        return None
    totals = [u * q for u, q in zip(units, quantities)]
    old = '/'.join(str(q) for q in originals) if originals and len(originals) == 3 else '?/?/?'
    return (f"{old} para {'/'.join(map(str, quantities))} "
            f"({'/'.join(_money(u) for u in units)} - {'/'.join(_money(t) for t in totals)})")


def offer_suggestion(out):
    """Sugestão para a adaptação das ofertas a partir da tabela da task, com os kits originais achados na transcrição."""
    info = read_task(out)
    if not info or info.get('tipo') != 'otimizacao':
        return None
    originals = None
    try:
        from . import ofertas as O, valores as VAL
        raw = json.loads((Path(out) / 'transcricao_bruta.json').read_text(encoding='utf-8'))
        found = sorted({b['quantidade'] for b in O.blocks(raw, VAL.RX_PRICE, VAL.price_key)})
        originals = found if len(found) == 3 else None
    except (OSError, ValueError, KeyError, TypeError):
        originals = None
    demand = price_demand(info['tarefa'].get('price_table'), originals)
    if not demand:
        return None
    return {'demanda': demand, 'kits_originais_identificados': bool(originals),
            'tabela': (info['tarefa'].get('price_table') or {}).get('name') or ''}
