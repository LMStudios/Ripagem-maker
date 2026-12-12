"""Nomenclatura final das VSLs no formato do Squad de Ripagem (cópia fiel de lib/naming.ts do squad).

  Ripagem    → FUNIL VSL 01 MOD - CLEANLUNG - C59 - EV11 - PITCH 43:49
  ML         → FUNIL VSL 01 MOD - CLEANLUNG - LEAD 01 - V1 - ML07 - C75 - EV12 - PITCH 50:40
  Otimização → igual ao ML + " (1/3/6)" (quantidades da tabela de preço)

Peça sem dado vem com "?" (ex.: "C?") e entra em `faltando`, como na tela do squad.
"""
import re

CODE_PREFIX = {'copy': 'C', 'editor': 'EV'}


def person_code(profile):
    if not profile:
        return None
    prefix = CODE_PREFIX.get(profile.get('role'))
    number = profile.get('code_number')
    return f'{prefix}{number}' if prefix and number else None


def pitch_short(value):
    """'00:43:49:12' (HH:MM:SS:FF) → '43:49'; '01:02:10:00' → '01:02:10'; aceita MM:SS e HH:MM:SS."""
    parts = [p for p in str(value or '').strip().split(':') if p != '']
    if not 2 <= len(parts) <= 4 or any(not re.fullmatch(r'\d{1,2}', p) for p in parts):
        return ''
    parts = [p.zfill(2) for p in parts]
    if len(parts) == 4:
        parts.pop()
    if len(parts) == 3 and parts[0] == '00':
        parts.pop(0)
    return ':'.join(parts)


def uses_lead_fields(task_type):
    return task_type in ('ml', 'otimizacao')


def final_name(task, copy=None, editor=None, pitch=None):
    """Nome final e as peças faltando, ou None para tasks sem funil (anteriores à nomenclatura)."""
    return final_name_codes(task, person_code(copy), person_code(editor), pitch)


def final_name_codes(task, copy_code=None, editor_code=None, pitch=None):
    """Igual a final_name, com os códigos já prontos (ex.: 'C59', 'EV11')."""
    if not task.get('funnel'):
        return None
    missing = []

    def num(prefix, value, key, padded=True):
        if not re.fullmatch(r'[0-9]{1,3}', str(value or '')) or int(value) <= 0:
            missing.append(key)
            return prefix + '?'
        return prefix + (f'{int(value):02d}' if padded else str(int(value)))

    copy_code, editor_code = (str(copy_code or '').strip().upper() or None), (str(editor_code or '').strip().upper() or None)
    pitch_text = pitch_short(pitch)
    groups = [[ 'FUNIL', num('VSL ', task.get('vsl_number'), 'vsl'), 'MOD'], [task['funnel']]]
    if uses_lead_fields(task.get('task_type')):
        groups += [[num('LEAD ', task.get('lead_number'), 'lead')], [num('V', task.get('lead_version'), 'version', False)],
                   [num('ML', task.get('ml_number'), 'ml')]]
    for code, key, fallback in ((copy_code, 'copy', 'C?'), (editor_code, 'editor', 'EV?')):
        if not code:
            missing.append(key)
        groups.append([code or fallback])
    if not pitch_text:
        missing.append('pitch')
    groups.append(['PITCH ' + (pitch_text or '?')])
    quantities = (task.get('price_table') or {}).get('quantities') or []
    if task.get('task_type') == 'otimizacao' and quantities:
        groups[-1].append('(' + '/'.join(str(q) for q in quantities) + ')')
    return {'nome': ' - '.join(' '.join(group) for group in groups), 'faltando': missing}
