"""Relatório de uso detalhado: VSLs, processos, botões, etapas, erros e máquinas.

`aggregate(eventos, nomes)` calcula tudo; `render(agregado)` devolve uma página HTML única,
sem dependências externas, que pode ser aberta no app, salva ou enviada.
"""
import html
import json
from urllib.parse import quote
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone

STAGE_NAMES = {
    'passo_1': '1 · Vídeo e transcrição', 'passo_2': '2 · Speakers', 'passo_3': '3 · Falas', 'passo_4': '4 · Takes',
    'passo_5': '5 · Montagem', 'passo_6': '6 · Entrega (XML)', 'passo_7': '7 · Legendas',
    'transcricao': 'Transcrição', 'voz': 'Vozes', 'busca_visual': 'Busca visual', 'takes': 'Takes', 'exportacao': 'Exportação',
}
TASK_NAMES = {
    'transcricao': 'Transcrição e separação de falas', 'vozes': 'Geração de vozes', 'amostras': 'Amostras de voz',
    'deteccao_visual': 'Busca visual do produto antigo', 'visual_preparo': 'Preparo dos takes', 'visual_fresta': 'Correção de frestas',
    'ripagem_automatica': 'Ripagem automática', 'deteccao_preparacao': 'Leitura da imagem', 'lote_vozes': 'Áudios em lote',
    'esteira_preparar': 'Preparo do vídeo', 'visual_automatico': 'Takes automáticos', 'entrega_rapida': 'XML rápido', 'entrega_final': 'XML final',
}


def _t(value):
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None


def _pct(values, q):
    values = sorted(v for v in values if isinstance(v, (int, float)))
    if not values:
        return None
    k = (len(values) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def _med(values):
    values = [v for v in values if isinstance(v, (int, float))]
    return statistics.median(values) if values else None


def _stats(values):
    values = [v for v in values if isinstance(v, (int, float))]
    return {'n': len(values), 'mediana': _med(values), 'p90': _pct(values, .9), 'max': max(values) if values else None,
            'total': sum(values) if values else 0}


def aggregate(events, names=None, *, source='local'):
    names = names or {}
    events = sorted((e for e in events if isinstance(e, dict) and _t(e.get('quando'))), key=lambda e: e['quando'])
    who = lambda e: names.get(e.get('usuario')) or ('Este computador' if not e.get('usuario') else 'Editor ' + str(e['usuario'])[:6])

    projects = defaultdict(lambda: {'eventos': 0, 'cliques': 0, 'erros': 0, 'avisos': 0, 'tarefas': [], 'etapas': defaultdict(lambda: {'ativo_s': 0, 'ocioso_s': 0, 'visitas': 0}),
                                    'editores': set(), 'sistemas': set(), 'inicio': None, 'fim': None, 'nome': None, 'audio_s': None, 'retrabalho': Counter()})
    tasks = defaultdict(list)
    steps = defaultdict(list)
    phases = defaultdict(list)
    clicks = Counter()
    click_meta = {}
    click_stage = defaultdict(Counter)
    disabled_clicks = Counter()
    rage = Counter()
    js_errors = Counter()
    task_errors = Counter()
    editor_stops = Counter()  # paradas de propósito (falta material, seleção mudou): não são defeitos
    # Mesma mensagem na mesma versão em várias VSLs: mesmo uma "parada para o editor" costuma ser defeito
    # (ex.: "Não localizei a primeira menção" quando a transcrição escreve o nome de outro jeito).
    recurring = defaultdict(lambda: {'vezes': 0, 'projetos': set(), 'editores': set(), 'sistemas': set(), 'ultima': None})
    warnings = Counter()
    runs = defaultdict(list)  # execuções da ripagem automática que já dizem como terminaram
    early_stops = defaultdict(set)  # paradas antes da transcrição: motivo → demandas
    early_count = Counter()
    stage_time = defaultdict(lambda: {'ativo': [], 'ocioso': [], 'visitas': 0, 'voltas': 0})
    machines = {}
    editors = defaultdict(lambda: {'projetos': set(), 'cliques': 0, 'erros': 0, 'ativo_s': 0, 'sessoes': set(), 'sistemas': set()})
    idle_total = 0
    last_click = {}

    for e in events:
        kind, data, pid = e.get('tipo'), e.get('dados') or {}, e.get('projeto_id')
        editor = who(e)
        ed = editors[editor]
        ed['sessoes'].add(e.get('sessao'))
        if e.get('sistema'):
            ed['sistemas'].add(e['sistema'])
        p = projects[pid] if pid else None
        if p is not None:
            p['eventos'] += 1
            p['editores'].add(editor)
            if e.get('sistema'):
                p['sistemas'].add(e['sistema'])
            p['inicio'] = p['inicio'] or e['quando']
            p['fim'] = e['quando']
            ed['projetos'].add(pid)
        if kind == 'sessao':
            key = (editor, data.get('sistema'), data.get('nucleos'), data.get('memoria_gb'), data.get('processador'))
            machines[key] = {'editor': editor, 'sistema': data.get('sistema'), 'versao_sistema': data.get('versao_sistema'),
                             'nucleos': data.get('nucleos'), 'memoria_gb': data.get('memoria_gb'), 'processador': data.get('processador'),
                             'arquitetura': data.get('arquitetura'), 'versao_app': e.get('versao_app'), 'leitura': data.get('leitura_placa')}
        elif kind == 'clique':
            key = (data.get('texto') or data.get('alvo') or '?', data.get('alvo') or '')
            clicks[key] += 1
            click_meta[key] = data
            click_stage[key][STAGE_NAMES.get(e.get('etapa'), e.get('etapa') or '?')] += 1
            if data.get('desativado'):
                disabled_clicks[key] += 1
            ed['cliques'] += 1
            if p is not None:
                p['cliques'] += 1
            # Cliques repetidos: 3 ou mais no mesmo alvo em menos de 2 s (sinal de botão que não respondeu).
            t = _t(e['quando']).timestamp()
            seq = last_click.get((e.get('sessao'), key))
            if seq and t - seq[0] <= 2:
                seq = (t, seq[1] + 1)
                if seq[1] == 3:
                    rage[key] += 1
            else:
                seq = (t, 1)
            last_click[(e.get('sessao'), key)] = seq
        elif kind == 'etapa' and data.get('acao') == 'saiu':
            st = stage_time[e.get('etapa')]
            st['ativo'].append(data.get('ativo_s') or 0)
            st['ocioso'].append(data.get('ocioso_s') or 0)
            st['visitas'] += 1
            ed['ativo_s'] += data.get('ativo_s') or 0
            if p is not None:
                ps = p['etapas'][e.get('etapa')]
                ps['ativo_s'] += data.get('ativo_s') or 0
                ps['ocioso_s'] += data.get('ocioso_s') or 0
                ps['visitas'] += 1
        elif kind == 'etapa' and data.get('acao') == 'entrou':
            a, b = str(data.get('anterior') or ''), str(e.get('etapa') or '')
            if a.startswith('passo_') and b.startswith('passo_') and b < a:
                stage_time[b]['voltas'] += 1
        elif kind == 'tarefa':
            name = data.get('tipo_tarefa') or '?'
            row = {'duracao_s': data.get('duracao_s'), 'espera_s': data.get('espera_s'), 'estado': data.get('estado'),
                   'sistema': e.get('sistema'), 'editor': editor, 'audio_s': data.get('audio_s'), 'processos': data.get('processos'),
                   'projeto': pid, 'quando': e['quando'], 'automatico': data.get('automatico')}
            tasks[name].append(row)
            if pid and data.get('resultado'):
                runs[pid].append({'fim': _t(e['quando']), 'duracao_s': data.get('duracao_s') or 0, 'espera_s': data.get('espera_s') or 0,
                                  'resultado': data['resultado'], 'motivo': data.get('motivo') or 'outro'})
            for step in data.get('passos') or []:
                if isinstance(step, dict) and step.get('passo'):
                    steps[(name, step['passo'])].append({'s': step.get('segundos'), 'sistema': e.get('sistema')})
            stop = data.get('estado') == 'erro' and (data.get('parada_esperada') or data.get('erro') == 'pendencia_do_editor')
            if data.get('estado') == 'erro':
                message = data.get('erro_resumo') or data.get('erro') or 'sem mensagem'
                rec = recurring[('parada' if stop else 'erro', TASK_NAMES.get(name, name), message, e.get('versao_app') or '?')]
                rec['vezes'] += 1
                rec['editores'].add(editor)
                rec['ultima'] = e['quando']
                if pid:
                    rec['projetos'].add(pid)
                if e.get('sistema'):
                    rec['sistemas'].add(e['sistema'])
            if stop:
                editor_stops[(TASK_NAMES.get(name, name), data.get('erro_resumo') or 'pendência do editor')] += 1
            elif data.get('estado') == 'erro':
                key = data.get('erro') or 'sem mensagem'
                if data.get('onde'):
                    key += ' · ' + str(data['onde'])
                task_errors[(TASK_NAMES.get(name, name), key)] += 1
                ed['erros'] += 1
            if p is not None:
                p['tarefas'].append(dict(row, tipo=name))
                p['nome'] = p['nome'] or data.get('projeto_nome')
                if data.get('audio_s'):
                    p['audio_s'] = data['audio_s']
                p['retrabalho'][name] += 1
                if data.get('estado') == 'erro' and not stop:
                    p['erros'] += 1
        elif kind == 'fase':
            phases[(e.get('etapa'), data.get('fase'))].append({'s': data.get('segundos'), 'sistema': e.get('sistema'),
                                                               'minutos_video': data.get('minutos_video'), 'processos': data.get('processos'),
                                                               'editor': editor})
        elif kind == 'erro_js':
            where = data.get('arquivo') or ''
            if where and data.get('linha'):
                where += ':' + str(data['linha'])
            js_errors[((data.get('mensagem') or '?') + (' · ' + data['texto'] if data.get('texto') else ''), where)] += 1
            ed['erros'] += 1
            if p is not None:
                p['erros'] += 1
        elif kind == 'aviso' and data.get('tipo_aviso') == 'parada':
            early_stops[data.get('motivo') or 'outro'].add(data.get('vsl'))
            early_count[data.get('motivo') or 'outro'] += 1
        elif kind == 'aviso':
            warnings[(data.get('tipo_aviso'), data.get('rota'))] += 1
            if p is not None:
                p['avisos'] += 1
        elif kind == 'ocioso' and data.get('acao') == 'voltou':
            idle_total += data.get('ocioso_s') or 0

    # ---- por VSL
    vsl = []
    for pid, p in projects.items():
        start, end = _t(p['inicio']), _t(p['fim'])
        task_time = sum(t['duracao_s'] or 0 for t in p['tarefas'])
        wait_time = sum(t['espera_s'] or 0 for t in p['tarefas'])
        active = sum(s['ativo_s'] for s in p['etapas'].values())
        idle = sum(s['ocioso_s'] for s in p['etapas'].values())
        by_task = defaultdict(float)
        for t in p['tarefas']:
            by_task[TASK_NAMES.get(t['tipo'], t['tipo'])] += t['duracao_s'] or 0
        repeats = {TASK_NAMES.get(k, k): v - 1 for k, v in p['retrabalho'].items() if v > 1}
        vsl.append({
            'id': pid, 'nome': p['nome'] or ('VSL ' + str(pid)[:8]), 'editores': sorted(p['editores']), 'sistemas': sorted(p['sistemas']),
            'inicio': p['inicio'], 'fim': p['fim'], 'corrido_s': (end - start).total_seconds() if start and end else 0,
            'ativo_s': active, 'ocioso_s': idle, 'processamento_s': task_time, 'fila_s': wait_time,
            'cliques': p['cliques'], 'erros': p['erros'], 'avisos': p['avisos'], 'audio_s': p['audio_s'],
            'min_por_min_video': round((active + task_time) / p['audio_s'], 2) if p['audio_s'] else None,
            'por_tarefa': dict(sorted(by_task.items(), key=lambda kv: -kv[1])),
            'por_etapa': {STAGE_NAMES.get(k, k): v for k, v in sorted(p['etapas'].items())},
            'repeticoes': repeats,
        })
    vsl.sort(key=lambda r: r['inicio'] or '', reverse=True)

    stops, outcome = _stops(runs, early_stops, early_count)
    for row in vsl:
        row['situacao'] = outcome.get(row['id'], '')

    # ---- processos
    process = []
    for name, rows in tasks.items():
        durations = [r['duracao_s'] for r in rows]
        per_os = {}
        for os_name in sorted({r['sistema'] for r in rows if r['sistema']}):
            per_os[os_name] = _med([r['duracao_s'] for r in rows if r['sistema'] == os_name])
        errors = sum(r['estado'] == 'erro' for r in rows)
        canceled = sum(r['estado'] == 'cancelado' for r in rows)
        process.append({'tarefa': TASK_NAMES.get(name, name), 'chave': name, **_stats(durations),
                        'espera_mediana': _med([r['espera_s'] for r in rows]), 'por_sistema': per_os,
                        'erros': errors, 'cancelados': canceled, 'taxa_erro': errors / len(rows) if rows else 0})
    process.sort(key=lambda r: -(r['total'] or 0))

    slow_steps = []
    for (task, step), rows in steps.items():
        values = [r['s'] for r in rows]
        slow_steps.append({'tarefa': TASK_NAMES.get(task, task), 'passo': step, **_stats(values),
                           'por_sistema': {o: _med([r['s'] for r in rows if r['sistema'] == o]) for o in sorted({r['sistema'] for r in rows if r['sistema']})}})
    slow_steps.sort(key=lambda r: -(r['total'] or 0))

    phase_rows = []
    for (stage, name), rows in phases.items():
        speed = [r['s'] / r['minutos_video'] for r in rows if r.get('minutos_video')]
        phase_rows.append({'etapa': STAGE_NAMES.get(stage, stage), 'fase': name, **_stats([r['s'] for r in rows]),
                           'seg_por_min_video': _med(speed),
                           'por_sistema': {o: _med([r['s'] / r['minutos_video'] for r in rows if r['sistema'] == o and r.get('minutos_video')])
                                           for o in sorted({r['sistema'] for r in rows if r['sistema']})},
                           'processos': sorted({r['processos'] for r in rows if r.get('processos')})})
    phase_rows.sort(key=lambda r: -(r['total'] or 0))

    # ---- botões
    buttons = []
    for key, count in clicks.most_common(80):
        meta = click_meta[key]
        buttons.append({'texto': key[0], 'alvo': key[1], 'cliques': count, 'tag': meta.get('tag'), 'area': meta.get('area'),
                        'etapas': dict(click_stage[key].most_common(3)), 'repetidos': rage.get(key, 0), 'desativado': disabled_clicks.get(key, 0)})
    stages = []
    for key, st in stage_time.items():
        stages.append({'etapa': STAGE_NAMES.get(key, key), 'chave': key, 'visitas': st['visitas'], 'voltas': st['voltas'],
                       'ativo_total_s': sum(st['ativo']), 'ativo_mediana_s': _med(st['ativo']), 'ocioso_total_s': sum(st['ocioso'])})
    stages.sort(key=lambda r: -r['ativo_total_s'])

    team = []
    for name, ed in editors.items():
        team.append({'editor': name, 'vsls': len(ed['projetos']), 'sessoes': len(ed['sessoes']), 'cliques': ed['cliques'],
                     'erros': ed['erros'], 'ativo_s': ed['ativo_s'], 'sistemas': sorted(ed['sistemas'])})
    team.sort(key=lambda r: -r['ativo_s'])

    result = {
        'gerado_em': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'fonte': source,
        'periodo': {'inicio': events[0]['quando'] if events else None, 'fim': events[-1]['quando'] if events else None},
        'resumo': {'eventos': len(events), 'vsls': len(vsl), 'editores': len(editors), 'sessoes': len({e.get('sessao') for e in events}),
                   'cliques': sum(clicks.values()), 'tarefas': sum(len(v) for v in tasks.values()),
                   'erros': sum(task_errors.values()) + sum(js_errors.values()),
                   'processamento_s': sum(r['total'] or 0 for r in process), 'ativo_s': sum(s['ativo_total_s'] for s in stages),
                   'ocioso_s': idle_total},
        'vsls': vsl, 'processos': process, 'passos_lentos': slow_steps[:30], 'fases': phase_rows, 'botoes': buttons,
        'repetidos': [{'texto': k[0], 'alvo': k[1], 'vezes': v} for k, v in rage.most_common(20)],
        'desativados': [{'texto': k[0], 'alvo': k[1], 'vezes': v} for k, v in disabled_clicks.most_common(20)],
        'etapas': stages, 'equipe': team, 'maquinas': list(machines.values()),
        'erros_tarefas': [{'tarefa': k[0], 'mensagem': k[1], 'vezes': v} for k, v in task_errors.most_common(25)],
        'paradas_do_editor': [{'tarefa': k[0], 'mensagem': k[1], 'vezes': v} for k, v in editor_stops.most_common(25)],
        'recorrentes': sorted(({'tipo': k[0], 'tarefa': k[1], 'mensagem': k[2], 'versao': k[3], 'vezes': v['vezes'],
                                'vsls': len(v['projetos']), 'editores': len(v['editores']), 'sistemas': sorted(v['sistemas']),
                                'ultima': v['ultima']} for k, v in recurring.items() if v['vezes'] >= 2),
                              key=lambda x: (-x['vsls'], -x['vezes'], x['mensagem']))[:25],
        'paradas': stops, 'entregas': {'entregues': sum(v == 'Entregue' for v in outcome.values()), 'com_registro': len(outcome)},
        'erros_interface': [{'mensagem': k[0], 'arquivo': k[1], 'vezes': v} for k, v in js_errors.most_common(25)],
        'avisos': [{'tipo': k[0], 'rota': k[1], 'vezes': v} for k, v in warnings.most_common(25)],
    }
    result['recomendacoes'] = recommendations(result)
    return result


def _stops(runs, early, early_count):
    """Onde as VSLs param, quantas e por quanto tempo esperaram até alguém retomar."""
    from . import paradas
    found = defaultdict(lambda: {'vsls': set(), 'vezes': 0, 'esperas': [], 'abertas': 0})
    outcome = {}
    for pid, rows in runs.items():
        rows.sort(key=lambda r: r['fim'])
        for i, row in enumerate(rows):
            if row['resultado'] != 'parou':
                continue
            entry = found[row['motivo']]
            entry['vsls'].add(pid)
            entry['vezes'] += 1
            if i + 1 < len(rows):
                nxt = rows[i + 1]
                entry['esperas'].append(max(0.0, (nxt['fim'] - row['fim']).total_seconds() - nxt['duracao_s'] - nxt['espera_s']))
            else:
                entry['abertas'] += 1
        last = rows[-1]
        outcome[pid] = {'entregue': 'Entregue', 'preparada': 'Espera gerar as vozes', 'tenta_de_novo': 'Tentando de novo'}.get(
            last['resultado']) or 'Parada: ' + paradas.LABELS.get(last['motivo'], paradas.LABELS['outro'])
    for key, ids in early.items():
        found[key]['vsls'] |= ids
        found[key]['vezes'] += early_count[key]
    rows = [{'motivo': key, 'rotulo': paradas.LABELS.get(key, paradas.LABELS['outro']), 'vsls': len(v['vsls']), 'vezes': v['vezes'],
             'espera_mediana_s': _med(v['esperas']), 'espera_total_s': sum(v['esperas']), 'abertas': v['abertas']} for key, v in found.items()]
    return sorted(rows, key=lambda r: (-r['vsls'], -r['vezes'], r['rotulo'])), outcome


def recommendations(r):
    """Sinais automáticos do que otimizar primeiro, em ordem de impacto estimado."""
    tips = []
    for stop in r.get('paradas', [])[:2]:
        if stop['vsls'] >= 2:
            tips.append((stop['vsls'] * 600 + stop['espera_total_s'], f"Parada mais comum: “{stop['rotulo']}” em {stop['vsls']} VSLs ({stop['vezes']} vez(es))."))
    for proc in r['processos'][:6]:
        os_times = proc['por_sistema']
        if os_times.get('Windows') and os_times.get('macOS') and os_times['Windows'] > 1.8 * os_times['macOS']:
            tips.append((proc['total'], f"{proc['tarefa']}: no Windows a mediana é {_n(os_times['Windows'] / os_times['macOS'])}× a do Mac "
                         f"({_dur(os_times['Windows'])} contra {_dur(os_times['macOS'])})."))
        if proc['taxa_erro'] >= .1 and proc['n'] >= 3:
            tips.append((proc['total'] * proc['taxa_erro'] * 3, f"{proc['tarefa']}: {proc['erros']} de {proc['n']} execuções terminaram em erro ({proc['taxa_erro']:.0%})."))
        if proc['espera_mediana'] and proc['mediana'] and proc['espera_mediana'] > .5 * proc['mediana']:
            tips.append((proc['espera_mediana'] * proc['n'], f"{proc['tarefa']}: espera na fila ({_dur(proc['espera_mediana'])}) é alta perto da execução ({_dur(proc['mediana'])})."))
    if r['passos_lentos']:
        s = r['passos_lentos'][0]
        tips.append((s['total'], f"Passo mais demorado no total: “{s['passo']}” em {s['tarefa']} ({_dur(s['total'])} somados, mediana {_dur(s['mediana'])})."))
    for b in r['repetidos'][:3]:
        tips.append((b['vezes'] * 60, f"“{b['texto']}” recebeu cliques repetidos {b['vezes']} vez(es): o botão pode não estar dando retorno visível."))
    for b in r['desativados'][:3]:
        if b['vezes'] >= 3:
            tips.append((b['vezes'] * 30, f"“{b['texto']}” foi clicado {b['vezes']} vez(es) enquanto estava desativado: explique por que ele está bloqueado."))
    for st in r['etapas']:
        if st['voltas'] >= 3:
            tips.append((st['voltas'] * 120, f"Editores voltaram para “{st['etapa']}” {st['voltas']} vez(es): algo nessa etapa costuma ficar pendente."))
    for err in r['erros_interface'][:2]:
        tips.append((err['vezes'] * 100, f"Erro na interface repetido {err['vezes']}×: {err['mensagem']} ({err['arquivo']})."))
    for err in r['erros_tarefas'][:2]:
        tips.append((err['vezes'] * 200, f"Erro em {err['tarefa']} repetido {err['vezes']}×: {err['mensagem']}"))
    for rec in r.get('recorrentes', [])[:3]:
        if rec['vsls'] >= 3:
            kind = 'Parada para o editor' if rec['tipo'] == 'parada' else 'Erro'
            tips.append((rec['vsls'] * 400, f"{kind} em {rec['tarefa']} em {rec['vsls']} VSLs na versão {rec['versao']} "
                         f"({rec['editores']} editor(es)): {rec['mensagem']}. Repetir em várias VSLs costuma ser defeito, não falta do editor."))
    tips.sort(key=lambda t: -(t[0] or 0))
    return [text for _, text in tips[:12]]


# ---------------------------------------------------------------- HTML

def _dur(seconds):
    if seconds is None:
        return '—'
    seconds = float(seconds)
    if seconds < 60:
        return f'{seconds:.0f} s'
    if seconds < 3600:
        return f'{seconds / 60:.1f} min'.replace('.', ',')
    return f'{int(seconds // 3600)} h {int(seconds % 3600 // 60):02d} min'


def _n(value, digits=1):
    return '—' if value is None else f'{value:.{digits}f}'.replace('.', ',')


def _e(value):
    return html.escape(str(value if value is not None else '—'))


def _date(value):
    t = _t(value)
    return t.astimezone().strftime('%d/%m %H:%M') if t else '—'


def _bars(rows, label, value, fmt=_dur, title=None, os_key=None):
    """Barras horizontais de uma série (azul), com valor escrito ao lado e dica ao passar o mouse."""
    rows = [r for r in rows if (value(r) or 0) > 0]
    if not rows:
        return '<p class="vazio">Sem dados no período.</p>'
    top = max(value(r) for r in rows)
    out = [f'<div class="bars" role="list" aria-label="{_e(title or "")}">']
    for r in rows:
        v = value(r)
        tip = f'{label(r)}: {fmt(v)}'
        extra = ''
        if os_key:
            parts = os_key(r)
            if parts:
                extra = '<span class="os">' + ' · '.join(f'<i class="dot {"win" if k == "Windows" else "mac"}"></i>{_e(k)} {fmt(x)}' for k, x in parts.items() if x) + '</span>'
        out.append(f'<div class="bar" role="listitem" title="{_e(tip)}"><span class="lbl">{_e(label(r))}</span>'
                   f'<span class="track"><span class="fill" style="width:{max(1.5, 100 * v / top):.1f}%"></span></span>'
                   f'<span class="val">{_e(fmt(v))}</span>{extra}</div>')
    out.append('</div>')
    return ''.join(out)


def _table(headers, rows):
    head = ''.join(f'<th>{_e(h)}</th>' for h in headers)
    body = ''.join('<tr>' + ''.join(f'<td>{c}</td>' for c in row) + '</tr>' for row in rows)
    return f'<div class="tbl"><table><thead><tr>{head}</tr></thead><tbody>{body or "<tr><td colspan=99 class=vazio>Sem dados no período.</td></tr>"}</tbody></table></div>'


CSS = """
:root{color-scheme:light;--bg:#f6f6f4;--surface-1:#fff;--text-primary:#191919;--text-secondary:#666;--line:#e3e3df;--series-1:#257de0;--mac:#257de0;--win:#f47230;--warn:#b25e00}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme=light])){color-scheme:dark;--bg:#111;--surface-1:#191919;--text-primary:#efefef;--text-secondary:#9c9c9c;--line:#2c2c2c;--series-1:#338ced;--mac:#338ced;--win:#e76624;--warn:#f2a600}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text-primary);font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
main{max-width:1180px;margin:0 auto;padding:28px 24px 80px}h1{font-size:26px;margin:0 0 4px}h2{font-size:18px;margin:36px 0 6px}h3{font-size:15px;margin:22px 0 6px}
.sub,.vazio,.note{color:var(--text-secondary)}.note{font-size:12.5px;margin:2px 0 10px}
nav.toc{display:flex;flex-wrap:wrap;gap:6px;margin:16px 0}nav.toc a{border:1px solid var(--line);border-radius:999px;padding:3px 10px;color:inherit;text-decoration:none;background:var(--surface-1);font-size:13px}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:10px;margin:14px 0}.tile{background:var(--surface-1);border:1px solid var(--line);border-radius:10px;padding:12px 14px}
.tile b{display:block;font-size:24px;font-variant-numeric:tabular-nums}.tile span{color:var(--text-secondary);font-size:12.5px}
section{background:var(--surface-1);border:1px solid var(--line);border-radius:12px;padding:6px 18px 18px;margin-top:16px}
.bars{display:flex;flex-direction:column;gap:6px;margin:10px 0}.bar{display:grid;grid-template-columns:minmax(160px,32%) 1fr 90px;align-items:center;gap:10px;padding:2px 4px;border-radius:6px}
.bar:hover{background:color-mix(in srgb,var(--series-1) 8%,transparent)}.lbl{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.track{height:12px;display:block}.fill{display:block;height:100%;background:var(--series-1);border-radius:0 4px 4px 0}.val{font-variant-numeric:tabular-nums;text-align:right}
.os{grid-column:2/4;font-size:12px;color:var(--text-secondary);margin-top:-4px}.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin:0 4px 0 8px}.dot.mac{background:var(--mac)}.dot.win{background:var(--win)}
.tbl{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px;margin:8px 0}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--text-secondary);font-weight:600;position:sticky;top:0;background:var(--surface-1)}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
ol.tips li{margin:6px 0}.chip{display:inline-block;border:1px solid var(--line);border-radius:6px;padding:0 6px;margin:1px 3px 1px 0;font-size:12px;white-space:nowrap}
details.vsl{border-top:1px solid var(--line);padding:8px 0}details.vsl summary{cursor:pointer;display:flex;gap:14px;flex-wrap:wrap;align-items:baseline}details.vsl summary b{min-width:260px}
.legend{font-size:12.5px;color:var(--text-secondary)}.legend .dot{margin-left:0}
@media print{nav.toc{display:none}section{break-inside:avoid}}
"""


def render(r):
    s = r['resumo']
    tiles = [('VSLs', s['vsls']), ('Editores', s['editores']), ('Sessões no app', s['sessoes']), ('Cliques', s['cliques']),
             ('Tarefas executadas', s['tarefas']), ('Tempo de processamento', _dur(s['processamento_s'])),
             ('Tempo ativo dos editores', _dur(s['ativo_s'])), ('Tempo ocioso', _dur(s['ocioso_s'])), ('Erros', s['erros'])]
    os_legend = '<p class="legend"><i class="dot mac"></i>macOS <i class="dot win"></i>Windows · medianas por sistema</p>'
    parts = [f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Relatório de uso · Ripagem Maker</title><style>{CSS}</style></head><body><main>
<p><a href="javascript:history.back()">← Voltar ao Ripagem Maker</a></p><h1>Relatório de uso do Ripagem Maker</h1>
<p class="sub">{'Equipe inteira (Supabase)' if r['fonte'] == 'equipe' else 'Somente este computador'} · de {_date(r['periodo']['inicio'])} a {_date(r['periodo']['fim'])} · gerado em {_date(r['gerado_em'])} · {s['eventos']} eventos</p>
<nav class="toc"><a href="#recomendacoes">O que otimizar</a><a href="#paradas">Onde as VSLs param</a><a href="#vsls">Cada VSL</a><a href="#processos">Processos mais demorados</a><a href="#passos">Passos internos</a><a href="#fases">Busca visual por fase</a><a href="#botoes">Botões</a><a href="#etapas">Etapas</a><a href="#equipe">Editores</a><a href="#recorrentes">O que se repete</a><a href="#erros">Erros</a><a href="#maquinas">Computadores</a></nav>
<div class="tiles">{''.join(f'<div class="tile"><b>{_e(v)}</b><span>{_e(k)}</span></div>' for k, v in tiles)}</div>"""]

    tips = r['recomendacoes']
    parts.append('<section id="recomendacoes"><h2>O que otimizar primeiro</h2><p class="note">Sinais calculados automaticamente, ordenados pelo tempo que cada um consome.</p>'
                 + ('<ol class="tips">' + ''.join(f'<li>{_e(t)}</li>' for t in tips) + '</ol>' if tips else '<p class="vazio">Ainda não há dados suficientes.</p>') + '</section>')

    dv = r.get('entregas') or {}
    known = (f"{dv['entregues']} de {dv['com_registro']} VSL(s) com registro chegaram à entrega. " if dv.get('com_registro') else
             'O motivo das paradas começou a ser registrado depois da versão 3.41.5: ainda não há VSL com esse registro no período. ')
    parts.append('<section id="paradas"><h2>Onde as VSLs param</h2><p class="note">' + _e(known)
                 + 'Espera = tempo entre a parada e alguém retomar. Ainda paradas não entram na espera.</p>'
                 + _table(['Motivo', 'VSLs', 'Vezes', 'Espera (mediana)', 'Espera (total)', 'Ainda paradas'],
                          [[_e(x['rotulo']), _e(x['vsls']), _e(x['vezes']), _e(_dur(x['espera_mediana_s'])), _e(_dur(x['espera_total_s']) if x['espera_mediana_s'] is not None else '—'),
                            _e(x['abertas'] or '—')] for x in r.get('paradas', [])]) + '</section>')

    # VSLs
    vs = r['vsls']
    rows = []
    for v in vs:
        rows.append([f'<b>{_e(v["nome"])}</b>', _e(', '.join(v['editores'])), _e(', '.join(v['sistemas'])), _e(_date(v['inicio'])), _e(v.get('situacao') or '—'),
                     f'<span class="n">{_e(_dur(v["audio_s"]))}</span>', _e(_dur(v['corrido_s'])), _e(_dur(v['ativo_s'])), _e(_dur(v['processamento_s'])),
                     _e(_dur(v['fila_s'])), _e(_n(v['min_por_min_video'], 2)), _e(v['cliques']), _e(v['erros'])])
    detail = []
    for v in vs:
        tasks = ''.join(f'<span class="chip">{_e(k)} · {_e(_dur(x))}</span>' for k, x in v['por_tarefa'].items())
        stages = ''.join(f'<span class="chip">{_e(k)} · ativo {_e(_dur(x["ativo_s"]))} · {x["visitas"]} visita(s)</span>' for k, x in v['por_etapa'].items())
        repeats = ''.join(f'<span class="chip">{_e(k)} repetida {x}×</span>' for k, x in v['repeticoes'].items()) or '—'
        detail.append(f'<details class="vsl"><summary><b>{_e(v["nome"])}</b><span>{_e(_dur(v["ativo_s"] + v["processamento_s"]))} entre trabalho e processamento</span>'
                      f'<span class="sub">{v["cliques"]} cliques · {v["erros"]} erro(s)</span></summary>'
                      f'<h3>Tempo por processo</h3><p>{tasks or "—"}</p><h3>Tempo do editor por etapa</h3><p>{stages or "—"}</p>'
                      f'<h3>Retrabalho</h3><p>{repeats}</p></details>')
    parts.append('<section id="vsls"><h2>Cada VSL</h2><p class="note">Corrido = do primeiro ao último registro. Ativo = editor interagindo (sem contar pausas acima de 90 s). '
                 'Processamento = soma das tarefas. Min/min de vídeo = (ativo + processamento) ÷ duração do vídeo transcrito.</p>'
                 + _bars(vs[:25], lambda v: v['nome'], lambda v: (v['ativo_s'] or 0) + (v['processamento_s'] or 0), title='Tempo total por VSL')
                 + _table(['VSL', 'Editor', 'Sistema', 'Início', 'Situação', 'Vídeo', 'Corrido', 'Ativo', 'Processamento', 'Fila', 'Min/min de vídeo', 'Cliques', 'Erros'], rows)
                 + ''.join(detail) + '</section>')

    # processos
    pr = r['processos']
    parts.append('<section id="processos"><h2>Processos mais demorados</h2><p class="note">Soma de todas as execuções no período. Abaixo de cada barra, a mediana por sistema.</p>' + os_legend
                 + _bars(pr, lambda x: x['tarefa'], lambda x: x['total'], title='Tempo total por processo', os_key=lambda x: x['por_sistema'])
                 + _table(['Processo', 'Execuções', 'Mediana', 'P90', 'Máximo', 'Total', 'Fila (mediana)', 'Erros', 'Cancelados'],
                          [[_e(x['tarefa']), f'<span class="n">{x["n"]}</span>', _e(_dur(x['mediana'])), _e(_dur(x['p90'])), _e(_dur(x['max'])), _e(_dur(x['total'])),
                            _e(_dur(x['espera_mediana'])), f'{x["erros"]} ({x["taxa_erro"]:.0%})', _e(x['cancelados'])] for x in pr]) + '</section>')

    st = r['passos_lentos']
    parts.append('<section id="passos"><h2>Passos internos mais demorados</h2><p class="note">Cada tarefa é dividida nos passos que o app mostra na barra de progresso.</p>' + os_legend
                 + _bars(st[:15], lambda x: f"{x['passo']} · {x['tarefa']}", lambda x: x['total'], title='Passos', os_key=lambda x: x['por_sistema'])
                 + _table(['Tarefa', 'Passo', 'Vezes', 'Mediana', 'P90', 'Total'],
                          [[_e(x['tarefa']), _e(x['passo']), _e(x['n']), _e(_dur(x['mediana'])), _e(_dur(x['p90'])), _e(_dur(x['total']))] for x in st]) + '</section>')

    ph = r['fases']
    parts.append('<section id="fases"><h2>Busca visual por fase</h2><p class="note">Segundos de processamento para cada minuto de vídeo, por sistema e número de processos usados.</p>'
                 + _table(['Etapa', 'Fase', 'Vezes', 'Mediana', 'Total', 's por min de vídeo', 'macOS', 'Windows', 'Processos'],
                          [[_e(x['etapa']), _e(x['fase']), _e(x['n']), _e(_dur(x['mediana'])), _e(_dur(x['total'])),
                            _e(_n(x['seg_por_min_video'])),
                            _e(_n(x['por_sistema'].get('macOS'))),
                            _e(_n(x['por_sistema'].get('Windows'))),
                            _e(', '.join(map(str, x['processos'])) or '—')] for x in ph]) + '</section>')

    bt = r['botoes']
    parts.append('<section id="botoes"><h2>Botões e controles mais usados</h2><p class="note">Repetidos = 3 ou mais cliques no mesmo botão em menos de 2 s. '
                 'Desativado = clicado enquanto bloqueado. Os dois indicam botões que não dão retorno claro.</p>'
                 + _bars(bt[:20], lambda x: x['texto'], lambda x: x['cliques'], fmt=lambda v: f'{int(v)}', title='Cliques por botão')
                 + _table(['Botão', 'Identificador', 'Cliques', 'Onde (etapa)', 'Área', 'Repetidos', 'Desativado'],
                          [[_e(x['texto']), f'<code>{_e(x["alvo"])}</code>', f'<span class="n">{x["cliques"]}</span>',
                            ''.join(f'<span class="chip">{_e(k)} {v}</span>' for k, v in x['etapas'].items()), _e(x['area'] or '—'),
                            _e(x['repetidos']), _e(x['desativado'])] for x in bt]) + '</section>')

    sg = r['etapas']
    parts.append('<section id="etapas"><h2>Tempo do editor em cada etapa</h2><p class="note">Voltas = quantas vezes alguém retornou a esta etapa vindo de uma posterior.</p>'
                 + _bars(sg, lambda x: x['etapa'], lambda x: x['ativo_total_s'], title='Tempo ativo por etapa')
                 + _table(['Etapa', 'Visitas', 'Voltas', 'Ativo (total)', 'Ativo (mediana por visita)', 'Ocioso (total)'],
                          [[_e(x['etapa']), _e(x['visitas']), _e(x['voltas']), _e(_dur(x['ativo_total_s'])), _e(_dur(x['ativo_mediana_s'])), _e(_dur(x['ocioso_total_s']))] for x in sg]) + '</section>')

    tm = r['equipe']
    parts.append('<section id="equipe"><h2>Editores</h2>' + _table(['Editor', 'VSLs', 'Sessões', 'Tempo ativo', 'Tempo médio por VSL', 'Cliques', 'Erros', 'Sistema'],
                 [[_e(x['editor']), _e(x['vsls']), _e(x['sessoes']), _e(_dur(x['ativo_s'])), _e(_dur(x['ativo_s'] / x['vsls']) if x['vsls'] else '—'),
                   _e(x['cliques']), _e(x['erros']), _e(', '.join(x['sistemas']))] for x in tm]) + '</section>')

    parts.append('<section id="recorrentes"><h2>O que se repete, por versão</h2><p class="note">Mesma mensagem, mesma versão, em mais de uma execução. '
                 'Quando a mesma parada para o editor aparece em várias VSLs, olhe primeiro aqui: costuma ser defeito do app.</p>'
                 + _table(['VSLs', 'Vezes', 'Tipo', 'Tarefa', 'Mensagem', 'Versão', 'Editores', 'Sistemas', 'Última'],
                          [[_e(x['vsls']), _e(x['vezes']), _e('Parada' if x['tipo'] == 'parada' else 'Erro'), _e(x['tarefa']), _e(x['mensagem']),
                            _e(x['versao']), _e(x['editores']), _e(', '.join(x['sistemas'])), _e(_date(x['ultima']))] for x in r.get('recorrentes', [])])
                 + '</section>')
    parts.append('<section id="erros"><h2>Erros e avisos</h2><h3>Erros em tarefas</h3>'
                 + _table(['Tarefa', 'Mensagem', 'Vezes'], [[_e(x['tarefa']), _e(x['mensagem']), _e(x['vezes'])] for x in r['erros_tarefas']])
                 + '<h3>Paradas para o editor resolver</h3><p>Falta de material, seleção que mudou ou revisão pendente. O app parou de propósito; não é defeito.</p>'
                 + _table(['Tarefa', 'Motivo', 'Vezes'], [[_e(x['tarefa']), _e(x['mensagem']), _e(x['vezes'])] for x in r.get('paradas_do_editor', [])])
                 + '<h3>Erros na interface</h3>' + _table(['Mensagem', 'Arquivo', 'Vezes'], [[_e(x['mensagem']), _e(x['arquivo']), _e(x['vezes'])] for x in r['erros_interface']])
                 + '<h3>Chamadas lentas ou sem resposta</h3>' + _table(['Tipo', 'Rota', 'Vezes'], [[_e(x['tipo']), f'<code>{_e(x["rota"])}</code>', _e(x['vezes'])] for x in r['avisos']])
                 + '</section>')

    parts.append('<section id="maquinas"><h2>Computadores</h2>' + _table(['Editor', 'Sistema', 'Versão do sistema', 'Processador', 'Núcleos', 'Memória', 'Leitura da imagem', 'Versão do app'],
                 [[_e(m['editor']), _e(m['sistema']), _e(m['versao_sistema']), _e(m['processador'] or m['arquitetura']), _e(m['nucleos']),
                   _e(f"{m['memoria_gb']} GB" if m['memoria_gb'] else '—'), _e(m.get('leitura') or '—'), _e(m['versao_app'])] for m in r['maquinas']]) + '</section>')
    parts.append(f'<p class="note">Dados brutos deste relatório: <a download="relatorio-uso.json" href="data:application/json;charset=utf-8,{quote(json.dumps(r, ensure_ascii=False, default=list))}">baixar JSON</a>.</p>')
    parts.append('</main></body></html>')
    return ''.join(parts)
