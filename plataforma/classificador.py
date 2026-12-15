"""Classificador local do papel de cada forma citada: o produto ou uma forma criticada.

Naive Bayes sobre as palavras em volta da forma, treinado com a prova fixa
(prova_papeis.py) e com as decisões do editor registradas em aprendizado.py.
Roda neste computador, sem custo e em milissegundos.

Ele só entra em uso quando há correções suficientes do editor e quando a prova
mostra que não piora o acerto das regras. Mesmo ativo, a checagem final continua
somando regras e modelo: o modelo pode apontar um trecho a mais, nunca esconder um.
"""
import json
import math
import re

from . import aprendizado as A

WINDOW = 6
MIN_EDITOR = 10
EDITOR_WEIGHT = 3
CONFIDENT = 0.9
_cache = {}


def gold():
    from .prova_papeis import ITENS
    return [dict(item) for item in ITENS]


STOP = set("""a an the and or but so to of in on at for with is are was were be been it its this that these those my our your
you i we they he she very really just so too also then than as by from do does did not no o a os as um uma de da do das dos e é são
em no na nos nas que se el la los las un una es son y en del al muito muita bem""".split())


def features(text, mention, rule):
    """Palavras com conteúdo em volta da forma, mais a decisão da regra."""
    words = lambda part: [w for w in re.findall(r"[\w'’-]+", part.casefold()) if w not in STOP and not w.isdigit()]
    left, right = words(text[:mention['inicio']])[-WINDOW:], words(text[mention['fim']:])[:WINDOW]
    return ['regra:' + rule] + ['L:' + w for w in left] + ['R:' + w for w in right]


def examples_from(text, labels):
    """Pares (atributos, papel) para cada forma citada de uma frase marcada."""
    from . import papeis as P
    found = P.analyze(text, learned=False)
    if len(found) != len(labels):
        return []
    return [(features(text, m, m['papel']), label) for m, label in zip(found, labels)]


def editor_labels():
    """Marcações que vêm das decisões do editor."""
    from . import papeis as P
    rows = []
    for event in A.events(['papel_corrigido', 'coerencia_ignorada']):
        text = event.get('original', '')
        if not text:
            continue
        found = P.analyze(text, learned=False)
        if event['tipo'] == 'papel_corrigido':
            labels = event.get('papeis')
            if not labels and event.get('forma') and event.get('papel') in ('produto', 'rival'):
                labels = [event['papel'] if m['forma'] == event['forma'] else m['papel'] for m in found]
        elif event.get('checagem') == 'forma_nova_criticada' and event.get('forma_produto'):
            labels = ['produto' if m['forma'] == event['forma_produto'] else m['papel'] for m in found]
        elif event.get('checagem') == 'forma_antiga_como_produto' and event.get('forma_antiga'):
            labels = ['rival' if m['forma'] == event['forma_antiga'] else m['papel'] for m in found]
        else:
            labels = None
        if labels and len(labels) == len(found):
            rows.append({'texto': text, 'papeis': labels})
    return rows


def prepare(items):
    return [examples_from(item['texto'], item['papeis']) for item in items]


def _add(model, pairs, weight):
    for feats, label in pairs:
        model['docs'][label] += weight
        for f in feats:
            model['counts'][label][f] = model['counts'][label].get(f, 0) + weight
            model['totals'][label] += weight


def _finish(model):
    model['vocab'] = len({f for c in model['counts'].values() for f, n in c.items() if n > 0}) or 1
    return model


def train(items, editor=(), prepared=None):
    model = {'counts': {'produto': {}, 'rival': {}}, 'docs': {'produto': 0, 'rival': 0}, 'totals': {'produto': 0, 'rival': 0}}
    gold_pairs, editor_pairs = prepared or (prepare(items), prepare(editor))
    for pairs in gold_pairs:
        _add(model, pairs, 1)
    for pairs in editor_pairs:
        _add(model, pairs, EDITOR_WEIGHT)
    return _finish(model)


def probability(model, feats):
    """Probabilidade de a forma estar sendo criticada."""
    total = sum(model['docs'].values())
    if not total or not all(model['docs'].values()):
        return None
    score = {}
    for label in ('produto', 'rival'):
        value = 0.0  # prior igual: o peso das correções não pode empurrar tudo para um lado
        for f in feats:
            value += math.log((model['counts'][label].get(f, 0) + 1) / (model['totals'][label] + model['vocab']))
        score[label] = value
    top = max(score.values())
    odds = {k: math.exp(v - top) for k, v in score.items()}
    return odds['rival'] / (odds['produto'] + odds['rival'])


def _roles(model, feats_rules):
    result = []
    for feats, rule in feats_rules:
        p = probability(model, feats)
        role = rule
        if p is not None and p >= CONFIDENT:
            role = 'rival'
        elif p is not None and p <= 1 - CONFIDENT:
            role = 'produto'
        result.append((role, p))
    return result


def decide(model, text, found):
    """Papel final de cada menção: o modelo só muda a regra quando está muito seguro."""
    return _roles(model, [(features(text, m, m['papel']), m['papel']) for m in found])


def accuracy(model, items, prepared=None):
    from . import papeis as P
    hit = total = 0
    for index, item in enumerate(items):
        total += len(item['papeis'])
        pairs = prepared[index] if prepared is not None else None
        if model is None:
            roles = [m['papel'] for m in P.analyze(item['texto'], learned=False)]
        elif pairs:
            roles = [r for r, _ in _roles(model, [(f, f[0][len('regra:'):]) for f, _ in pairs])]
        else:
            roles = [r for r, _ in decide(model, item['texto'], P.analyze(item['texto'], learned=False))]
        hit += sum(a == b for a, b in zip(roles, item['papeis'])) if len(roles) == len(item['papeis']) else 0
    return hit / total if total else None


def leave_one_out(items, editor, prepared=None):
    """Acerto do modelo em cada frase sem ter treinado com ela (tira as contagens da frase do total)."""
    gold_pairs, editor_pairs = prepared or (prepare(items), prepare(editor))
    full = train(items, editor, (gold_pairs, editor_pairs))
    hit = total = 0
    for pairs_list, weight, group in ((gold_pairs, 1, items), (editor_pairs, EDITOR_WEIGHT, editor)):
        for pairs, item in zip(pairs_list, group):
            total += len(item['papeis'])
            if not pairs:
                continue
            _add(full, pairs, -weight)
            _finish(full)
            roles = [r for r, _ in _roles(full, [(f, f[0][len('regra:'):]) for f, _ in pairs])]
            _add(full, pairs, weight)
            hit += sum(a == b for a, b in zip(roles, item['papeis']))
    _finish(full)
    return hit / total if total else None


def state():
    """Modelo atual, com a prova de acerto. Refeito quando surgem novas decisões do editor."""
    file = A.path()
    signature = (str(file), file.stat().st_mtime_ns, file.stat().st_size) if file.exists() else (str(file), None, None)
    if _cache.get('assinatura') == signature:
        return _cache['estado']
    items, editor = gold(), editor_labels()
    key = json.dumps(editor, sort_keys=True, ensure_ascii=False)
    if _cache.get('rotulos') == key:
        _cache['assinatura'] = signature
        return _cache['estado']
    prepared = (prepare(items), prepare(editor))
    model = train(items, editor, prepared)
    rules_gold, rules_editor = accuracy(None, items), accuracy(None, editor)
    model_eval = leave_one_out(items, editor, prepared) if editor else None
    rules_all = accuracy(None, items + editor)
    model_gold = accuracy(model, items, prepared[0])
    # Nunca piora a prova fixa e precisa acertar, sem ter visto cada frase, ao menos tanto quanto as regras.
    active = len(editor) >= MIN_EDITOR and model_eval is not None and model_eval >= rules_all and model_gold >= rules_gold
    result = {'modelo': model, 'ativo': active, 'exemplos_editor': len(editor), 'minimo_editor': MIN_EDITOR,
              'prova': {'regras_prova': rules_gold, 'regras_editor': rules_editor, 'regras_total': rules_all,
                        'modelo_validacao_cruzada': model_eval, 'modelo_prova': model_gold, 'frases_prova': len(items)}}
    _cache.update(assinatura=signature, estado=result, rotulos=key)
    return result


def adjust(text, found):
    """Aplica o modelo às menções encontradas pelas regras, quando ele estiver ativo."""
    current = state()
    if not current['ativo'] or not found:
        return found
    for m, (role, p) in zip(found, decide(current['modelo'], text, found)):
        if role != m['papel']:
            m.update(papel=role, papel_regra=m['papel'], fonte='aprendido', probabilidade_rival=round(p, 3))
    return found


def public():
    current = state()
    return {k: v for k, v in current.items() if k != 'modelo'}
