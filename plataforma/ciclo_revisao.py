"""Ciclo com a revisão: o que parou cada VSL e o que a revisão do Squad pediu de volta.

Tudo é registrado em segundo plano, por projeto, em trocas/qualidade.json. O editor não preenche nada:
- paradas: cada vez que a esteira parou e precisou de alguém (não conta as novas tentativas automáticas);
- decisoes: cada pendência resolvida na tela da VSL;
- retornos: cada pedido de alteração da revisão (nota da task e quantidade de comentários), já classificado.

O resumo mostra alterações por VSL, decisões por VSL, a parcela entregue sem nenhuma parada e os motivos
de retorno mais comuns. Fica só neste computador e no relatório local do projeto.
"""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from threading import RLock

from .diagnostico import atomic_text

LOCK = RLock()
FILE = 'trocas/qualidade.json'
MAX_ITEMS = 200

# Motivos de retorno, na ordem em que aparecem no resumo. Uma nota pode ter mais de um.
CATEGORIES = (
    ('produto_antigo', 'Produto antigo', r'produto antigo|nome antigo|nome do produto|nome errado|falou o nome|men[cç]|(pote|frasco|embalagem|r[oó]tulo) antig'),
    ('kit_oferta', 'Kits e preços', r'\bkits?\b|pre[cç]o|valor|oferta|desconto|garantia|suprimento|\d+\s*(frascos?|potes?|bottles?)|parcel|\$\s?\d'),
    ('audio', 'Áudio e voz', r'[aá]udio|\bvoz\b|vozes|volume|pron[uú]nc|locu[cç]|rob[oó]tic|sotaque|ru[ií]do|chiado|\bfala\b|falas'),
    ('imagem', 'Imagem e takes', r'imagem|\btakes?\b|\bcenas?\b|aparec|b-?roll|\blogo\b|embalagem|enquadr|tela preta'),
    ('legenda', 'Legenda', r'legenda|\bsrt\b|caption|texto na tela'),
    ('modo_uso', 'Modo de uso', r'modo de uso|c[aá]psula|\bgotas?\b|gom(a|inha)|gumm|drops|\bp[oó]\b|\bspray\b|\bch[aá]\b'),
    ('speaker', 'Speaker', r'speaker|personagem|voz errada|trocou a voz|voz trocada'),
)
LABELS = {key: label for key, label, _ in CATEGORIES} | {'outro': 'Outro'}
_PATTERNS = [(key, re.compile(pattern, re.I)) for key, _, pattern in CATEGORIES]


def classify(text):
    text = str(text or '')
    found = [key for key, pattern in _PATTERNS if pattern.search(text)]
    # "voz errada" é do speaker, não da qualidade do áudio.
    if 'speaker' in found and 'audio' in found and not re.search(r'volume|ru[ií]do|rob[oó]tic|pron[uú]nc|chiado', text, re.I):
        found.remove('audio')
    return found or ['outro']


def _now():
    return datetime.now().isoformat(timespec='seconds')


def path(out):
    return Path(out) / FILE


def load(out):
    try:
        data = json.loads(path(out).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    return {key: list(data.get(key) or []) for key in ('paradas', 'decisoes', 'retornos')}


def _save(out, data):
    data = {key: items[-MAX_ITEMS:] for key, items in data.items()}
    atomic_text(path(out), json.dumps(data, ensure_ascii=False, indent=1))
    return data


def touch(out):
    """Marca o projeto como acompanhado (entregue pela esteira), mesmo sem nenhuma parada."""
    with LOCK:
        if not path(out).is_file():
            _save(out, load(out))


def record_stop(out, fase, motivo):
    """Uma parada da esteira. A mesma parada repetida em seguida conta uma vez."""
    motivo = re.sub(r'\s+', ' ', str(motivo or '')).strip()[:200]
    with LOCK:
        data = load(out)
        last = data['paradas'][-1] if data['paradas'] else {}
        if last.get('fase') == fase and last.get('motivo') == motivo:
            return data
        data['paradas'].append({'fase': fase, 'motivo': motivo, 'em': _now()})
        return _save(out, data)


def record_decision(out, tipo):
    with LOCK:
        data = load(out)
        data['decisoes'].append({'tipo': str(tipo or '')[:40], 'em': _now()})
        return _save(out, data)


def record_return(out, task):
    """Pedido de alteração da revisão do Squad. Cada nota (ou nova rodada de comentários) conta uma vez."""
    if not isinstance(task, dict):
        return None
    status = task.get('status')
    note = str(task.get('review_note') or '').strip()
    try:
        comments = max(0, int(task.get('comments_count') or 0))
    except (TypeError, ValueError):
        comments = 0
    if status != 'em_ajustes' and not (status == 'revisado' and comments):
        return None
    key = sha256('\n'.join([note, str(comments), str(task.get('sent_to_review_at') or '')]).encode()).hexdigest()[:16]
    with LOCK:
        data = load(out)
        if any(item.get('chave') == key for item in data['retornos']):
            return None
        item = {'chave': key, 'nota': note[:2000], 'categorias': classify(note) if note else ['outro'],
                'alteracoes': comments, 'em': _now()}
        data['retornos'].append(item)
        _save(out, data)
    try:
        from . import relatorio_ripagem as R
        R.refresh_quality(out)
    except (OSError, ValueError, KeyError):
        pass
    return item


def last_return(out):
    items = load(out)['retornos']
    if not items:
        return None
    item = items[-1]
    return item | {'rotulos': [LABELS.get(c, c) for c in item.get('categorias') or []]}


def summary(folders, delivered=None):
    """Indicadores de um conjunto de projetos. delivered(out) diz se o projeto já foi entregue."""
    from collections import Counter
    projects = changes = decisions = clean = 0
    reasons = Counter()
    for out in folders:
        # Só projetos acompanhados desde esta versão: os antigos não têm como dizer se pararam.
        if not path(out).is_file():
            continue
        data = load(out)
        done = delivered(out) if delivered else True
        if not done and not any(data.values()):
            continue
        projects += 1
        changes += sum(max(1, item.get('alteracoes') or 0) for item in data['retornos'])
        decisions += len(data['decisoes'])
        if done and not data['paradas'] and not data['decisoes']:
            clean += 1
        for item in data['retornos']:
            reasons.update(item.get('categorias') or ['outro'])
    per = (lambda n: round(n / projects, 1)) if projects else (lambda n: 0)
    return {'vsls': projects, 'alteracoes_por_vsl': per(changes), 'decisoes_por_vsl': per(decisions),
            'sem_parada_pct': round(100 * clean / projects) if projects else 0,
            'motivos': [{'tipo': k, 'rotulo': LABELS.get(k, k), 'vezes': n} for k, n in reasons.most_common(5)]}


QUALITY_KEYS = ('paradas', 'decisoes', 'retornos', 'alteracoes', *(key for key, _, _ in CATEGORIES), 'outro')


def counts(out):
    """Contagens do projeto para o painel da equipe (sem o texto das notas)."""
    from collections import Counter
    data = load(out)
    reasons = Counter(c for item in data['retornos'] for c in (item.get('categorias') or ['outro']))
    result = {'paradas': len(data['paradas']), 'decisoes': len(data['decisoes']), 'retornos': len(data['retornos']),
              'alteracoes': sum(max(1, int(item.get('alteracoes') or 0)) for item in data['retornos'])}
    result.update({key: reasons[key] for key in QUALITY_KEYS[4:] if reasons[key]})
    return {key: min(int(value), 100000) for key, value in result.items()}
