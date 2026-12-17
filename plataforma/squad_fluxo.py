"""Leva cada task do Squad de Ripagem para o fluxo certo do Ripagem Maker.

  ML         → baixa a VSL do início e a do fim e monta a microlead com os dois trechos da task.
  Otimização → baixa a VSL e abre o projeto da Troca de potes em otimização de preços e kits,
               com a tabela de preço da task sugerida na adaptação das três ofertas.
  Ripagem    → baixa a VSL e abre o projeto da Troca de potes do produto antigo para o funil novo.

Nada é gravado no squad: a task é só lida (veja squad.py).
"""
import json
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
    # Vídeos escolhidos no computador valem no lugar dos links (ex.: Drive sem acesso público).
    files = {k: str(v) for k, v in (options.get('arquivos') or {}).items() if v}
    if not (_time(start.get('link')) or files.get('inicio')) or not (_time(end.get('link')) or files.get('fim')):
        raise ValueError('A task de ML precisa dos vídeos da VSL do início e da VSL do fim: '
                         'o link na task ou o arquivo escolhido aqui.')
    info = identity(row, people)
    pitch = info['pitch']
    validate = options.get('validar')
    validate = not pitch if validate is None else bool(validate)
    delivery = options.get('entrega') or 'video'
    if validate and delivery == 'xml':
        validate = False
    plan = {
        'base_url': _time(end.get('link')), 'corte_original': _time(end.get('from')) or '00:00',
        'fim_original': _time(end.get('to')), 'pitch': pitch, 'ajustar_pitch': False,
        'titulo': info['nome_task'] or 'Task de ML do squad', 'entrega': delivery,
        'variacoes': [{'url': _time(start.get('link')), 'inicio': _time(start.get('from')), 'fim': _time(start.get('to')),
                       'ate_o_fim': not _time(start.get('to')), 'ml': str(row.get('ml_number') or '')}],
        'validacao': {'ativo': validate, 'termos': info['produto_antigo'], 'motor': options.get('motor') or 'mlx',
                      'idioma': options.get('idioma') or 'auto'},
        'squad': {k: info[k] for k in ('id', 'tarefa', 'copy', 'editor')},
    }
    if files.get('fim'):
        plan['base_arquivo'] = files['fim']
    if files.get('inicio'):
        plan['variacoes'][0]['arquivo'] = files['inicio']
    return plan


def project_options(row, people, editor_profile=None):
    """Mesmo `prod` que o envio manual monta a partir da tela de Arquivo."""
    from . import identidade_entrega as ID
    info = identity(row, people)
    kind = row.get('task_type')
    funnel = S.project_setup(row)['produto_novo']
    old = info['produto_antigo'].strip()
    prod = {'product': old, 'aliases': '', 'novo': funnel, 'cut': True, 'auto_visual': True,
            'otimizacao': kind == 'otimizacao', 'precos_segunda_metade': kind == 'otimizacao',
            'squad': info['id'], 'squad_identidade': info}
    if prod['otimizacao']:
        prod['product'] = funnel or old or 'Otimização de preços'
        prod['novo'] = prod['product']
    elif not funnel:
        raise ValueError('Informe o produto novo na Troca de potes antes de começar esta ripagem.')
    naming = {'numero_vsl': str(row.get('vsl_number') or ''), 'copy': info['copy'] or '', 'editor': info['editor'] or '',
              'pitch_manual': info['pitch']}
    prod['nomenclatura'] = ID.for_new_project(naming, editor_profile)
    prod['editor_profile'] = editor_profile
    return prod


def _download_project(job, row, people, editor_profile):
    if PROJECT_STARTER is None or UPLOADS is None:
        raise RuntimeError('A Troca de potes não está disponível neste processo.')
    task_id = row['id']
    project = S.project_of(task_id)
    if project and project['pronto']:
        return {'tipo': row.get('task_type'), 'pasta': project['pasta']}
    if project:
        raise ValueError('Já existe uma transcrição em andamento para esta task.')
    url = _time(S.material_url(row))
    prod = project_options(row, people, editor_profile)
    name = S._file_name(row, url)
    UPLOADS.mkdir(parents=True, exist_ok=True)
    destination = UPLOADS / f'{uuid.uuid4().hex}{Path(name).suffix}'
    try:
        saved = S._meta(task_id)
        if saved and saved.get('url') == url:
            S.copy_material(task_id, destination)
        else:
            D.fetch_to(job, url, destination, 'VSL da task')
        if not M.probe(destination).get('tem_audio'):
            raise ValueError('A VSL baixada não tem áudio.')
        if job.cancel:
            raise M.Cancelled()
        S.save_setup(row)
        job.step = 'VSL pronta · iniciando transcrição'
        transcription = PROJECT_STARTER(destination, name, prod)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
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
        url = _time(S.material_url(row))
        if not url:
            raise ValueError('A task não tem o link da VSL.')
        D.check_url(url)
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
    if not task.get('funnel'):
        return None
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


def price_task(table):
    kits = (table or {}).get('kits') or []
    if len(kits) < 2 or len({kit['quantidade'] for kit in kits}) != len(kits):
        return ''
    quantities = '/'.join(str(kit['quantidade']) for kit in kits)
    prices = '-'.join(str(kit['unitario']) for kit in kits)
    return f'Valores: {quantities} → [{prices}]'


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
    if any(u is None for u in units) or not all(1 <= q <= 99 for q in quantities) or len(set(quantities)) != 3:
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
