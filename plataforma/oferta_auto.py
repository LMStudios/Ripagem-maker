"""Preços confirmados sem o editor quando a troca se prova sozinha.

A task diz os preços novos; a transcrição, os antigos. Uma fala segue sozinha só quando cada valor dela é o
preço por frasco ou o total de um kit da VSL e virou exatamente o mesmo preço, do mesmo kit, na task. Kit que
a VSL não cita, valor sem dono, desconto calculado com o preço antigo ou preço antigo que sobrou em outra
frase continuam com o editor, com o motivo escrito. Nada aqui chama IA nem altera textos.
"""
import copy
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import kits_otimizacao as K, trocas as T
from .valores import RX_PRICE, comparison_price, currency, format_amount, offer_prices, price_key

FILE = 'trocas/ofertas_conferidas.json'
ELSEWHERE = 'Em outro trecho da VSL: '
# Conta feita com o preço antigo, dita sem um valor em dinheiro: "50% off", "half the price".
RELATIVE = re.compile(r'(?<!\d)\d{1,2}\s*(?:%|percent\b|por ?cento\b|por ciento\b)\s*(?:off|discount|less|cheaper|savings?|de desconto|de descuento|mais barato|menos)\b|'
                      r'\b(?:discount|desconto|descuento|sav(?:e|es|ing|ings)|economi\w*|ahorr\w*)\s+(?:\w+\s+){0,3}?\d{1,2}\s*(?:%|percent\b|por ?cento\b|por ciento\b)|'
                      r'\bhalf\s+(?:the\s+|of\s+the\s+)?(?:price|cost|off)\b|\bin half\b|\bmetade do pre[çc]o\b|\bmitad (?:de|del) precio\b', re.I)


def _number(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _load(out):
    file = Path(out) / 'trocas' / 'ofertas.json'
    try:
        return json.loads(file.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def table(result):
    """Kit → preços da VSL (None quando ela não cita o kit) e da task."""
    kits = {}
    for offer in result.get('ofertas') or []:
        old = _number(offer.get('unitario_original')), _number(offer.get('total_original'))
        kits[offer['quantidade']] = {
            'antigo': old if None not in old else None, 'novo': (_number(offer['unitario']), _number(offer['total'])),
            'incerto': bool(offer.get('incerto')), 'deduzido': bool(offer.get('deduzido'))}
    return kits


def kit_doubts(kits, money):
    """Kits cujo preço na VSL não dá para afirmar: o motivo vale para todas as falas dele."""
    doubts = {}
    known = [(q, k['antigo'][0]) for q, k in sorted(kits.items()) if k['antigo']]
    for q, kit in kits.items():
        if kit['incerto']:
            doubts.setdefault(q, []).append(f'Não deu para saber qual valor da VSL é o preço do kit de {q}.')
        elif kit['antigo'] and kit['antigo'][0] != kit['antigo'][0].quantize(Decimal('0.01')):
            doubts.setdefault(q, []).append(f'O total do kit de {q} na VSL ({money(kit["antigo"][1])}) não fecha em um preço por frasco.')
        elif kit['deduzido'] and not any(k['antigo'] and not k['deduzido'] for n, k in kits.items() if n != q):
            doubts.setdefault(q, []).append(f'A VSL não diz se o valor do kit de {q} é por frasco ou o total.')
    for (small, cheap), (big, unit) in zip(known, known[1:]):
        if unit > cheap:
            for q in (small, big):
                doubts.setdefault(q, []).append(f'Na VSL, o frasco sairia mais caro no kit de {big} ({money(unit)}) do que no de {small} '
                                                f'({money(cheap)}): algum valor pode ter sido ouvido errado.')
    return doubts


def _matches(kits, included, before, after, role):
    """O valor antigo e o novo são o mesmo preço (por frasco ou total) do mesmo kit."""
    for q in included:
        kit = kits.get(q)
        if not kit or not kit['antigo']:
            continue
        for index, kind in enumerate(('unidade', 'total')):
            if (before, after) == (kit['antigo'][index], kit['novo'][index]) and (role in ('indefinido', kind) or q == 1):
                return True
    return False


def _step(kits, before, after):
    """"For another $10, you unlock the 3-bottle kit": diferença entre os totais de dois kits."""
    known = [k for _, k in sorted(kits.items()) if k['antigo']]
    return any((big['antigo'][1] - small['antigo'][1], big['novo'][1] - small['novo'][1]) == (before, after)
               for i, small in enumerate(known) for big in known[i + 1:])


def row_doubts(row, blocks, kits, doubts, kept, money):
    """Motivos para o editor olhar esta fala; vazio quando a troca está provada."""
    if not blocks:
        return ['Esta fala não veio da tabela da task.']
    reasons = []
    inserted = sorted({q for b in blocks for q in b.get('kits_inseridos') or []})
    if inserted:
        names = ' e '.join(str(q) for q in inserted)
        reasons.append(f'A VSL não fala {"do kit" if len(inserted) == 1 else "dos kits"} de {names}: o app escreveu essa parte. Se ela não deve ser citada, apague do texto.')
        old = {q for b in blocks for q in b.get('ofertas_incluidas') or []} - set(inserted)
        return list(dict.fromkeys(reasons + [why for q in sorted(old) for why in doubts.get(q, [])]))
    if any(b.get('derivado') for b in blocks):
        reasons.append('O app refez uma conta de economia, desconto ou custo por dia.')
    included = sorted({q for b in blocks for q in b.get('ofertas_incluidas') or []})
    before, after = list(RX_PRICE.finditer(row['original'])), list(RX_PRICE.finditer(row['novo']))
    if len(before) != len(after):
        return reasons + ['A quantidade de valores da fala mudou.']
    changed = False
    for old, new in zip(before, after):
        a, b = _number(price_key(old)), _number(price_key(new))
        if currency(old) != currency(new):
            reasons.append('A moeda da fala mudou.')
        elif a != b:
            changed = True
            if not (_matches(kits, included, a, b, K._role(row['original'], old, None)) or _step(kits, a, b)):
                reasons.append(f'{money(a)} virou {money(b)}, e isso não corresponde a um kit da task.')
        elif a not in kept and not comparison_price(row['original'], old):
            reasons.append(f'A fala também cita {money(a)}, que não está na task.')
    if not row.get('forma_confirmada'):
        from .conferencia_falas import numbers
        if numbers(RX_PRICE.sub(' ', row['original'])) != numbers(RX_PRICE.sub(' ', row['novo'])):
            reasons.append('Um número da fala que não é preço mudou.')
    if changed:
        if RELATIVE.search(row['original']):
            reasons.append('A fala cita um desconto calculado com o preço antigo.')
        reasons += [why for q in included for why in doubts.get(q, [])]
    return list(dict.fromkeys(reasons))


def leftovers(out, plan, rows, kits, since=None):
    """Preço antigo que continua em outra frase do vídeo: {kit: [(instante, valor)]}."""
    from . import automatico as AUTO, coerencia as CO
    draft, chosen = copy.deepcopy(plan), {row['id'] for row in AUTO.candidates(plan)}
    for row in draft['itens']:
        row['aprovado'] = bool(row.get('aprovado')) or row['id'] in chosen
    script, offer_ids = CO.final_script(out, draft) or [], {row['id'] for row in rows}
    found = {}
    for index, sentence in enumerate(script):
        if sentence.get('id_fala') in offer_ids or since is not None and sentence['inicio_ms'] < since:
            continue
        values = {_number(price_key(m)) for m in offer_prices(sentence['texto'])}
        owners = [(q, value) for q, kit in kits.items() if kit['antigo'] for value in values
                  for i in (0, 1) if value == kit['antigo'][i] and value != kit['novo'][i]]
        if owners and not CO.other_price(script, index, plan.get('produto_novo') or ''):
            for q, value in owners:
                found.setdefault(q, []).append((sentence['inicio_ms'], value))
    return found


def review(out, plan, rows):
    """{id da fala: motivos} das que precisam do editor; None quando não há tabela da task para comparar."""
    result = _load(out)
    kits = table(result or {})
    if not any(kit['antigo'] for kit in kits.values()):  # sem o preço antigo de cada kit (troca de quantidades): nada a provar
        clear(out)
        return None
    symbol = (result.get('config') or {}).get('moeda') or '$'

    def money(value):
        return symbol + format_amount(K._norm(value), symbol)

    from . import otimizacao as OT
    doubts = kit_doubts(kits, money)
    for q, places in leftovers(out, plan, rows, kits, OT.price_start(out)).items():
        ms, value = places[0]
        doubts.setdefault(q, []).append(f'O preço antigo {money(value)} continua em {ms // 60000:02}:{ms // 1000 % 60:02}'
                                        + (f' e em mais {len(places) - 1} trecho(s)' if len(places) > 1 else '') + ', que o app não trocou.')
    kept = {value for kit in kits.values() if kit['antigo'] for value, new in zip(kit['antigo'], kit['novo']) if value == new}
    kept |= {_number(v) for v in (result.get('config') or {}).get('mantidos') or []}
    # Uma dúvida sobre outro trecho aparece uma vez: respondido o cartão em que ela veio, não volta a parar.
    waiting, before = {row['id'] for row in rows}, saved(out)
    seen = set(before.get('vistas') or []) | {why for rid, reasons in (before.get('duvidas') or {}).items() if rid not in waiting for why in reasons}
    pending, sure, covered = {}, [], set()
    for row in rows:
        blocks = [b for b in result.get('blocos') or [] if b['start'] < row['fim_ms'] and b['end'] > row['inicio_ms']]
        covered |= {q for b in blocks for q in b.get('ofertas_incluidas') or []}
        reasons = row_doubts(row, blocks, kits, doubts, kept, money)
        if reasons:
            pending[row['id']] = reasons
        else:
            sure.append(row['id'])
    # O kit em dúvida não tem fala de preço neste cartão: o aviso vai na primeira, para não passar em silêncio.
    shown = {why for reasons in pending.values() for why in reasons}
    loose = list(dict.fromkeys(ELSEWHERE + why for q in sorted(set(doubts) - covered) for why in doubts[q]
                               if ELSEWHERE + why not in seen and why not in shown))
    if loose and rows:
        first = next((row['id'] for row in rows if row['id'] in pending), rows[0]['id'])
        pending.setdefault(first, []).extend(loose)
        sure = [rid for rid in sure if rid != first]
    T.write(Path(out) / FILE, {'duvidas': pending, 'confirmadas': sure, 'vistas': sorted(seen)})
    return pending


def clear(out):
    (Path(out) / FILE).unlink(missing_ok=True)


def saved(out):
    try:
        return json.loads((Path(out) / FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def record(out, rows):
    """Registra no relatório da VSL o que seguiu sem o editor."""
    from . import relatorio_ripagem as REPORT
    known = {d.get('id') for d in REPORT.review_decisions(out) if d.get('decisao') == 'confirmado_automatico'}
    REPORT.record_review_decisions(out, [
        {'id': row['id'], 'etapa': 'oferta', 'decisao': 'confirmado_automatico', 'inicio_ms': row['inicio_ms'], 'fim_ms': row['fim_ms'],
         'texto': row['original'], 'sugestao': row['novo'], 'motivo_registrado': 'Os preços bateram com a tabela da task.'}
        for row in rows if row['id'] not in known])


def same_prices(result):
    """A VSL já vende os kits da task pelos mesmos preços: não há fala de preço para trocar."""
    kits = table(result)
    return bool(kits) and not result.get('blocos') and all(
        kit['antigo'] == kit['novo'] and not kit['incerto'] for kit in kits.values())
