"""Otimização por mapa de kits.

Lê a task do squad (``1/3/6 → [79-59-35]`` ou a tabela QTD/VALOR DO POTE/VALOR TOTAL),
descobre na transcrição qual preço pertence a cada kit, troca somente esses valores
(inclusive menções repetidas como "$49 per bottle means…") e insere o kit que a VSL
não menciona logo após a menção do kit anterior. Valores de bônus, ancoragens e
outros números não são tocados; coincidências sem contexto ficam para revisão.
"""
import re
from decimal import Decimal

from .valores import (SUPPLY, supply_days, supply_kits, INPUT_AMOUNT_PATTERN, INPUT_AMOUNT_VALUE, ONES, RX_PRICE, TENS, currency, format_amount,
                      input_amount, price_key)

PT_NUM = dict(zip('um uma dois duas três tres quatro cinco seis sete oito nove dez doze'.split(),
                  (1, 1, 2, 2, 3, 3, 4, 5, 6, 7, 8, 9, 10, 12)))
ES_NUM = dict(zip('uno una dos tres cuatro cinco seis siete ocho nueve diez doce'.split(),
                  (1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12)))
WORDS = {**ES_NUM, **PT_NUM, **TENS, **ONES, 'twelve': 12, 'a single': 1, 'single': 1}
NUM = r'(?:\d{1,2}|' + '|'.join(sorted({*ONES, *TENS, *PT_NUM, *ES_NUM, 'twelve'}, key=len, reverse=True)) + r')'
NOUN = r'(?:bottles?|jars?|pouches?|units?|frascos?|potes?|botellas?|unidades?)'

# Âncoras fortes: identificam a oferta de um kit mesmo sem o preço colado.
STRONG = re.compile(
    r'\b(?P<a>' + NUM + r')[ -]' + NOUN + r'(?:\s+(?:kit|pack|package|bundle|option|deal|offer|supply))?\b'
    r'(?=\s+(?:kit|pack|package|bundle|option|deal|offer|supply)\b|[ -]|$|[,.;:!?])'
    r'|\b(?:kit|pacote|combo|paquete)\s+(?:de\s+|com\s+|con\s+)?(?P<b>' + NUM + r')\s+' + NOUN +
    r'|\b(?:full|complete)\s+(?P<c>' + NUM + r')[ -]month\s+supply\b'
    r'|\b(?P<d>a single|one single|just one|only one|single|one|1|um[a]?\s+(?:único\s+|só\s+)?|un[a]?\s+(?:solo\s+)?)\s*(?:bottle|jar|pouch|frasco|pote|botella)\b(?!\s+(?:a|per)\s+day)',
    re.I)
# Hífen ("6-bottle") é âncora forte; "6 bottles" solto só vale colado ao preço ("3 bottles for $207").
HYPHEN = re.compile(r'\d{1,2}-|' + NUM + r'-', re.I)
WEAK = re.compile(r'\b(?P<n>' + NUM + r')\s+' + NOUN + r'\s+(?:for|at|is|are|costs?|por|sai(?:em)? por|cuestan?)\s*(?=\S)', re.I)
NOT_OFFER = re.compile(r'(?:pay\s+for\s+(?:only\s+|just\s+)?|the\s+other\s+|cover\s+(?:the\s+)?|free\s+|paga\s+(?:só\s+|apenas\s+)?|'
                       r'(?:get|take|receive|ganha|recebe|leva|tome|toma)\s+(?:another\s+|more\s+|an?\s+extra\s+|mais\s+|outros?\s+))$', re.I)
# "get 3 bottles free", "ganha 3 frascos grátis": unidades de brinde, não a oferta.
GIFT_BEFORE = re.compile(r'(?:get|take|receive|ganha|recebe|leva|tome|toma)\s+$', re.I)
FREE_AFTER = re.compile(r'^\s*(?:\w+\s+){0,2}?(?:free|for free|on us|gr[áa]tis|de gra[çc]a|de brinde|gratis)\b', re.I)
UNIT_AFTER = re.compile(r'^\s*(?:(?:dollars?|bucks|reais|d[óo]lares)\s+)?(?:per|a|each|for each|/|por|cada|el|la)\s*'
                        r'(?:single\s+)?(?:bottle|jar|pouch|unit|frasco|pote|unidade|unidad|botella)\b'
                        r'|^\s*(?:(?:dollars?|bucks|reais)\s+)?(?:each|cada)\b', re.I)
# "each bottle comes out to just $49", "cada frasco sai por só R$ 97": o preço por frasco dito antes do valor.
UNIT_BEFORE = re.compile(r'\b(?:(?:each|every)\s+(?:single\s+)?(?:bottle|jar|pouch|unit)|(?:price|cost)\s+per\s+(?:bottle|jar|pouch|unit)|'
                         r'cada\s+(?:frasco|pote|unidade|unidad|botella))\b[^.!?;:$€£]{0,40}?\b'
                         r'(?:is|costs?|comes?(?:\s+out)?\s+to|works?\s+out\s+(?:to|at)|drops?\s+to|goes?\s+for|for|at|'
                         r'custa|sai\s+(?:por|a)|fica\s+(?:por|em)|cuesta|sale\s+(?:a|en|por))\s+'
                         r'(?:(?:just|only|under|about|s[óo]|apenas|solo)\s+)*(?:R|US)?$', re.I)
TOTAL_BEFORE = re.compile(r'(?:total(?:ing|izando|izan)?|in all|altogether|ao todo|no total|en total|all for|tudo por|todo por)\s*(?:(?:is|of|de|é|es|comes to|just|only|apenas|só|solo)\s+)*$', re.I)
TOTAL_AFTER = re.compile(r'^\s*(?:(?:dollars?|bucks|reais)\s+)?(?:in total|total|ao todo|no total|en total|altogether)\b', re.I)
# Preço de bônus/ancoragem: não pertence a nenhum kit.
NOT_KIT = re.compile(r'\b(?:bonus|bônus|free|gr[áa]tis|gratuit[oa]|value[ds]?|worth|normally|usually|regularly|retail value|valor real|'
                     r'cookbook|guide|e-?book|coach|dietitian|session|consult|month(?:ly)?|a month|por m[êe]s|injection|clinic|'
                     r'shipping|handling|s&h|frete|env[íi]o|fees?|tax(?:es)?|taxa|imposto|'
                     r'save[sd]?|saving|savings|economi\w*|ahorr\w*|discount\s+of|desconto\s+de)\b', re.I)
# Expressões que contêm palavras de NOT_KIT mas descrevem a própria oferta.
KIT_PHRASES = re.compile(r'\b(?:best|great|better|incredible|amazing|biggest|melhor)\s+(?:value|valor)\b'
                         r'|\b(?:ships?|shipped|shipping\s+is|comes?\s+with|with|plus|and|includes?)\s+(?:for\s+)?free(?:\s+shipping)?\b'
                         r'|\bfree\s+shipping\b|\bfrete\s+gr[áa]tis\b|\benv[íi]o\s+gratis\b'
                         r'|\b(?:' + NUM + r'[ -])?months?[ -]supply\b|\bsuprimento\s+de\s+\w+\s+meses\b', re.I)
# Logo depois do preço: valor de bônus, economia, frete ou custo diário.
TAIL_NOT_KIT = re.compile(r'\s*(?:in value|value|worth|free|yours free|off\b|discount|in savings|savings?|back\b|a day|per day|daily|each day|'
                          r'a month|per month|monthly|por dia|ao dia|al d[íi]a|por m[êe]s|al mes|for shipping|shipping|s&h|de frete|in shipping)\b', re.I)
# Preço de outra época ou de depois da promoção: "when we first launched, one bottle cost $185", "snaps back to $79".
HISTORY = re.compile(r'\b(?:first (?:launched|released|came out|started|introduced)|used to|originally|back then|at first|'
                     r'antigamente|no come[çc]o|no lan[çc]amento|al principio|antes costaba)\b', re.I)
NOW = re.compile(r'\b(?:now|today|but|hoje|agora|mas|hoy|ahora|pero)\b', re.I)
SNAP_BACK = re.compile(r'\b(?:(?:snap|go|jump|climb|shoot|move|spring)(?:s|es|ing)?\s+(?:right\s+|straight\s+|all the way\s+)?(?:back(?:\s+up)?|up)\s+to|'
                       r'(?:return|revert)(?:s|ing)?\s+to|volta(?:r|rá)?\s+(?:a|para)|vuelve\s+a)\s*$', re.I)
# "For another $10, you unlock the three-bottle protocol": diferença entre dois kits, não o preço de um.
INCREMENT = re.compile(r'\b(?:another|(?:an?\s+)?(?:extra|additional)|mais|otros?)\s*$', re.I)
# "For just $10 more, you get the second bottle": a mesma diferença, dita ao contrário.
MORE = re.compile(r'^\s*(?:more|a mais|m[áa]s)\b[^.!?]*?\b(?:(second|segund[oa])|(third|terceir[oa]|tercer[oa]?)|(sixth|sext[oa]))\s+(?:bottle|jar|frasco|pote|botella)', re.I)
CLAUSE_EDGE = re.compile(r'[,;:()]|\s[—–-]\s|[.!?]\s')
# Preço citado antes da âncora, ligado a ela: "$79 for a single bottle".
JOINED_AFTER = re.compile(r'^\s*(?:for|on|in|with|per|para|por|com|con|en)\s+(?:a\s+|an\s+|the\s+|one\s+|o\s+|um\s+|uma\s+|el\s+|la\s+)?$', re.I)
# Preço sem âncora que herda o kit da frase anterior precisa de um verbo de preço explícito.
INHERIT_LEAD = re.compile(r'\b(?:costs?|priced at|price is|price drops to|comes? to|works out to|drops? to|for (?:just|only)|all for|'
                          r'custa|sai por|cuesta|fica por)\s*$', re.I)
PRICE_LEAD = re.compile(r'\b(?:costs?|priced at|price is|for|works out to|comes? to|drops? to|just|only|at|por|custa|sai por|cuesta)\s*$', re.I)
CLAUSE = re.compile(r'(?:,|;|\s[—–-])\s+(?=(?:but|and|or|while|so|yet|now|plus|mas|e|porém|ou|pero|y|o)\b)', re.I)


def _int(token):
    token = re.sub(r'\s+', ' ', token.strip().lower())
    if token.isdigit():
        return int(token)
    if token in WORDS:
        return WORDS[token]
    if re.fullmatch(r'(?:a single|one single|just one|only one|single|one|um[a]?(?: único| só)?|un[a]?(?: solo)?)', token):
        return 1
    return None


# ── Task ──────────────────────────────────────────────────────────────────

ARROW = r'[ \t]*(?:→|->|=>|:|para|to|>)[ \t]*'
QLIST = r'(?<![\d/.,])\d{1,2}(?:[ \t]*/[ \t]*\d{1,2}){1,5}(?![\d/])'
COMPACT = re.compile(r'(?P<q>' + QLIST + r')' + ARROW + r'(?P<br>\[)?[ \t]*(?P<p>' + INPUT_AMOUNT_PATTERN +
                     r'(?:[ \t]*[-/|;][ \t]*' + INPUT_AMOUNT_PATTERN + r'){1,5})[ \t]*\]?', re.I)
VALUES_LABEL = re.compile(r'\b(?:valores?|pre[çc]os?|prices?|values?)\b', re.I)
# Formato antigo: kits originais → kits novos seguidos dos preços e totais (fica com ofertas.config).
OLD_FORMAT = re.compile(QLIST + r'[ \t]*(?:→|->|=>|para|to|>)[ \t]*' + QLIST + r'[ \t]*[(:\-–][ \t]*\$?\d', re.I)
TABLE_LINE = re.compile(r'^[ \t]*(?:[|*•\-–][ \t]*)?(?P<q>\d{1,2})[ \t]*(?:potes?|frascos?|bottles?|unidades?|kits?)\b(?P<rest>[^\n]*)$', re.I | re.M)
ROW_AMOUNT = re.compile(r'(?<![\w.,])(?P<a>(?:(?:US\$|R\$|\$)[ \t]*)?(?:' + INPUT_AMOUNT_VALUE + r'))(?![\w.,]*\d)', re.I)
# Números da linha que não são preço: dias de tratamento, cápsulas, porcentagem de desconto.
NOT_AMOUNT = re.compile(r'^[ \t]*(?:%|dias?\b|days?\b|c[áa]ps|capsules?\b|meses\b|m[êe]s\b|months?\b|mg\b|ml\b|g\b|x\b|un\w*\s+de\b)', re.I)


def compact_lines(text):
    """Linhas "quantidades → preços" válidas; datas e listas de quantidades ("2/3/6 → 1/3/6") ficam de fora."""
    found = []
    for m in COMPACT.finditer(text):
        line_start = text.rfind('\n', 0, m.start()) + 1
        quantities = re.split(r'[ \t]*/[ \t]*', m['q'])
        prices = [v.strip() for v in re.split(r'[ \t]*[-/|;][ \t]*', m['p'].strip()) if v.strip()]
        separators = re.findall(r'[ \t]*([-/|;])[ \t]*(?=\$|R\$|US\$|\d)', m['p'])
        marked = bool(m['br']) or '$' in m['p']
        labelled = bool(VALUES_LABEL.search(text[line_start:m.start()]))
        if any(len(q) > 1 and q.startswith('0') for q in quantities):
            continue  # data ("08/12 para 10/12")
        if not marked and not labelled and set(separators) <= {'/'}:
            continue  # outra lista de quantidades ou data, não preços
        found.append({'q': [int(q) for q in quantities], 'p': prices, 'forte': marked or labelled})
    strong = [c for c in found if c['forte']]
    return strong or found


def _table(text):
    rows = []
    for m in TABLE_LINE.finditer(text):
        amounts = [a for a in ROW_AMOUNT.finditer(m['rest']) if not NOT_AMOUNT.match(m['rest'][a.end():])]
        marked = [a for a in amounts if '$' in a['a']]
        amounts = marked or amounts
        if amounts:
            rows.append((int(m['q']), amounts[0]['a'], amounts[1]['a'] if len(amounts) > 1 else None))
    return rows


def is_task(text):
    """Formato da task do squad (novos kits + preço por frasco); o formato antigo com kits originais fica com ofertas.config."""
    text = str(text or '')
    if OLD_FORMAT.search(text):
        return False
    return bool(compact_lines(text) or len(_table(text)) >= 2)


def parse_task(text):
    text = str(text or '').strip()
    if not text:
        raise ValueError('Cole a task com os kits e os preços, por exemplo: 1/3/6 → [79-59-35].')
    if OLD_FORMAT.search(text):
        raise ValueError('Esta task está no formato antigo (2/3/6 para 1/3/6 com preços e totais). Use a troca de ofertas completa.')
    rows, symbols = [], set()
    candidates = compact_lines(text)
    if len({(tuple(c['q']), tuple(c['p'])) for c in candidates}) > 1:
        raise ValueError('A task tem mais de uma linha de valores diferente. Deixe só a linha dos kits novos, como 1/3/6 → [79-59-35].')
    if candidates:
        quantities, prices = candidates[0]['q'], candidates[0]['p']
        if len(prices) != len(quantities):
            raise ValueError(f'A task tem {len(quantities)} kits e {len(prices)} preços. Use um preço por frasco para cada kit, como 1/3/6 → [79-59-35].')
        rows = [(q, p, None) for q, p in zip(quantities, prices)]
    table = _table(text)
    if len(table) >= 2:
        if rows and [r[:1] for r in rows] != [r[:1] for r in table]:
            raise ValueError('Os kits da linha de valores e da tabela não são os mesmos. Confira a task.')
        if not rows:
            rows = table
        else:
            # A tabela confere os totais da linha compacta.
            for (q, p, _), (_, u, _) in zip(rows, table):
                if Decimal(input_amount(p)[0]) != Decimal(input_amount(u)[0]):
                    raise ValueError(f'Kit de {q}: o preço por frasco da linha de valores ({p}) é diferente do da tabela ({u}).')
            rows = [(q, p, t) for (q, p, _), (_, _, t) in zip(rows, table)]
    if not rows:
        raise ValueError('Não encontrei os kits na task. Use: 1/3/6 → [79-59-35] (quantidades → preço por frasco).')
    kits = []
    for quantity, unit_text, total_text in rows:
        if not 1 <= quantity <= 99:
            raise ValueError('As quantidades dos kits devem ser inteiras entre 1 e 99.')
        unit, unit_symbol = input_amount(unit_text)
        total = format(Decimal(unit) * quantity, 'f')
        total = format(Decimal(total).normalize(), 'f')
        symbols.update(s for s in (unit_symbol,) if s)
        if total_text:
            informed, total_symbol = input_amount(total_text)
            symbols.update(s for s in (total_symbol,) if s)
            if Decimal(informed) != Decimal(total):
                raise ValueError(f'Kit de {quantity}: {quantity} × {unit} = {total}, mas a task informa {informed}.')
        kits.append({'quantidade': quantity, 'unitario': unit, 'total': total})
    if len({k['quantidade'] for k in kits}) != len(kits):
        raise ValueError('Informe cada kit uma única vez, sem quantidades repetidas.')
    if len(symbols) > 1:
        raise ValueError('Use uma única moeda para todos os kits.')
    kits.sort(key=lambda k: k['quantidade'])
    return {'demanda': text, 'formato': 'task', 'kits': kits, 'moeda_informada': next(iter(symbols), None)}


# ── Transcrição ───────────────────────────────────────────────────────────

def _not_offer(text, m):
    before = text[:m.start()]
    return bool(NOT_OFFER.search(before) or GIFT_BEFORE.search(before) and FREE_AFTER.match(text[m.end():m.end() + 25]))


def _anchors(text, days_per_bottle=None):
    found = []
    for m in STRONG.finditer(text):
        token = next(v for v in m.groupdict().values() if v)
        value = _int(token)
        if value is None or _not_offer(text, m):
            continue
        single = m.group('d') is not None
        if not single and m.group('a') is not None and not HYPHEN.match(text[m.start():m.end()]) \
                and not re.search(r'\b(?:kit|pack|package|bundle|option|deal|offer|supply)\b', m.group(0), re.I):
            continue  # "3 bottles" solto não é oferta
        found.append({'q': value, 'start': m.start(), 'end': m.end(), 'single': single})
    for m in WEAK.finditer(text):
        value = _int(m['n'])
        if value and not _not_offer(text, m) and not any(a['start'] <= m.start() < a['end'] for a in found):
            found.append({'q': value, 'start': m.start(), 'end': m.end(), 'single': False, 'weak': True})
    # "a 30-day supply for $69": o suprimento descreve o kit quando a frase não cita frascos.
    if days_per_bottle is not False and not found:
        for start, end, value, _days in supply_kits(text, days_per_bottle):
            found.append({'q': value, 'start': start, 'end': end, 'single': value == 1, 'suprimento': True})
    return sorted(found, key=lambda a: a['start'])


def days_per_bottle(sentences):
    """Duração de um frasco quando a VSL cita frascos e suprimento na mesma frase ("6 bottles, a 180-day supply")."""
    found = set()
    for sentence in sentences:
        bottles = {a['q'] for a in _anchors(sentence['text'], False) if not a.get('weak')}
        supplies = {d for d in (supply_days(m) for m in SUPPLY.finditer(sentence['text'])) if d}
        if len(bottles) == 1 and len(supplies) == 1:
            q, days = next(iter(bottles)), next(iter(supplies))
            if days % q == 0:
                found.add(days // q)
    return found.pop() if len(found) == 1 else None


def _role(text, m, quantity):
    if UNIT_AFTER.search(text[m.end():m.end() + 40]) or UNIT_BEFORE.search(text[max(0, m.start() - 90):m.start()]):
        return 'unidade'
    if TOTAL_BEFORE.search(text[max(0, m.start() - 40):m.start()]) or TOTAL_AFTER.search(text[m.end():m.end() + 30]):
        return 'total'
    return 'unidade' if quantity == 1 else 'indefinido'


def _not_kit(text):
    return bool(NOT_KIT.search(KIT_PHRASES.sub(' ', text)))


def _clause_start(text, end, floor=0):
    """Início da oração em que está o preço: depois da última vírgula, ponto ou preço anterior."""
    edges = [e.end() for e in CLAUSE_EDGE.finditer(text, floor, end)]
    return max([floor, *edges])


def scan(sentences):
    """Cada preço da fala com o kit a que pertence (ou None), papel e contexto."""
    from .valores import offer_prices
    rows = []
    per = days_per_bottle(sentences)
    for index, sentence in enumerate(sentences):
        text = sentence['text']
        anchors = _anchors(text, per)
        prices, last_end = [], 0
        for m in offer_prices(text):
            before = [a for a in anchors if a['end'] <= m.start()]
            after = [a for a in anchors if a['start'] >= m.end() and a['start'] - m.end() <= 30]
            anchor = before[-1] if before else (after[0] if after else None)
            if after and JOINED_AFTER.match(text[m.end():after[0]['start']]):
                anchor = after[0]  # "$79 for a single bottle"
            # Só a oração do preço decide se ele é bônus/frete/economia ("ships free, and it is only $49").
            floor = max(last_end, anchor['end'] if anchor and anchor['end'] <= m.start() else 0)
            clause = text[_clause_start(text, m.start(), floor):m.start()]
            tail = text[m.end():m.end() + 30]
            past = list(HISTORY.finditer(text, 0, m.start()))
            old_time = bool(past and not NOW.search(text[past[-1].end():m.start()]))
            increment = next((a['q'] for a in (after or anchors) if a['q'] > 1), None) if INCREMENT.search(text[:m.start()]) else None
            if increment is None and (more := MORE.search(text[m.end():])):
                increment = 2 if more[1] else 3 if more[2] else 6
            if increment is None and after == [] and INCREMENT.search(text[:m.start()]):
                increment = next((a['q'] for a in anchors if a['start'] >= m.end()), None)
            not_kit = _not_kit(clause) or bool(TAIL_NOT_KIT.match(tail)) or old_time or bool(SNAP_BACK.search(text[:m.start()])) or bool(increment)
            if not_kit:
                anchor = None
            quantity = anchor['q'] if anchor else None
            prices.append({'match': m, 'kit': quantity, 'ancorado': anchor is not None, 'nao_kit': not_kit,
                           'valor': price_key(m), 'moeda': currency(m), 'papel': _role(text, m, quantity),
                           'anchor': anchor, **({'incremento': increment} if increment else {})})
            last_end = m.end()
        rows.append({**sentence, 'index': index, 'anchors': anchors, 'prices': prices})
    # Preço logo depois de uma oferta sem valor: "Choose the 6-bottle kit. That costs $49 a bottle."
    for i, row in enumerate(rows):
        for p in row['prices']:
            if p['kit'] is not None or p['nao_kit'] or row['anchors'] or _not_kit(row['text']):
                continue
            lead = row['text'][max(0, p['match'].start() - 30):p['match'].start()]
            if p['papel'] == 'indefinido' and not INHERIT_LEAD.search(lead):
                continue
            for back in range(i - 1, max(-1, i - 4), -1):
                prev = rows[back]
                if prev['speaker'] != row['speaker'] or row['start'] - prev['end'] > 8000:
                    break
                strong = [a for a in prev['anchors'] if not a.get('weak') and not a['single']]
                if strong:
                    p['kit'] = strong[-1]['q']
                    p['papel'] = _role(row['text'], p['match'], p['kit'])
                    p['herdado'] = True
                    break
                # Outro kit com preço no meio interrompe a herança; preço herdado sem papel definido não.
                if any(x['kit'] is not None and not (x.get('herdado') and x['papel'] == 'indefinido') for x in prev['prices']):
                    break
    return rows


def _cents(value):
    return value == value.quantize(Decimal('0.01'))


def _old_prices(rows):
    units, totals, unclear = {}, {}, {}
    for row in rows:
        for p in row['prices']:
            if p['kit'] is None:
                continue
            target = units if p['papel'] == 'unidade' else totals if p['papel'] == 'total' else unclear
            target.setdefault(p['kit'], []).append((Decimal(p['valor']), p, row))
    old = {}
    for kit in set(units) | set(totals) | set(unclear):
        unit = min(v for v, *_ in units[kit]) if kit in units else None
        total = min(v for v, *_ in totals[kit]) if kit in totals else None
        rest = []
        for value, p, row in unclear.get(kit, []):
            if unit is not None and value == unit * kit:
                total = total or value
            elif total is not None and value * kit == total:
                unit = unit or value
            else:
                rest.append((value, p, row))
        uncertain, guessed = [], unit is None and total is None and bool(rest)
        if guessed:
            # "the 6-bottle kit for $294": sem "per bottle", é o total — desde que divida em centavos pelo kit
            # e venha depois de um verbo de preço; bônus e outros valores da frase ficam de fora.
            fits = [(v, p, row) for v, p, row in rest if _cents(v / kit)]
            led = [v for v, p, row in fits
                   if PRICE_LEAD.search(row['text'][max(0, p['match'].start() - 30):p['match'].start()])]
            values = {v for v, *_ in rest}
            loose = {v for v, p, row in fits if not p.get('herdado')}
            if led:
                total = led[-1]
            elif len(values) == 1 and not all(p.get('herdado') for _, p, _ in rest):
                total = next(iter(values))
            elif len(loose) == 1:
                total = next(iter(loose))
            else:
                uncertain = list(dict.fromkeys(_norm(v) for v, *_ in rest))
        if unit is None and total is not None:
            unit = total / kit
        if total is None and unit is not None:
            total = unit * kit
        old[kit] = {'unitario': unit, 'total': total, 'incerto': uncertain, 'deduzido': guessed,
                    'variantes': sorted({*(v for v, *_ in units.get(kit, [])), *(v for v, *_ in totals.get(kit, []))} - {unit, total})}
    # "the 3-bottle kit at $59", com o de 6 a $49 cada: como total, cada frasco sairia por $19,67, menos que no kit
    # maior. O valor é o preço por frasco, dito sem "per bottle".
    spoken = {k: info['unitario'] for k, info in old.items() if not info['deduzido'] and info['unitario'] is not None}
    for kit, info in old.items():
        bigger = [v for k, v in spoken.items() if k > kit]
        smaller = [v for k, v in spoken.items() if k < kit]
        if info['deduzido'] and kit > 1 and info['total'] is not None and bigger and info['unitario'] < max(bigger) \
                and max(bigger) <= info['total'] <= min(smaller, default=info['total']):
            info.update(unitario=info['total'], total=info['total'] * kit)
            for _value, p, _row in unclear.get(kit, []):
                if _value == info['unitario']:
                    p['papel'] = 'unidade'
    for row in rows:
        for p in row['prices']:
            kit = p.get('incremento')
            smaller = [k for k in old if kit and k < kit and old[k]['total'] is not None]
            if smaller and kit not in old:
                total = old[max(smaller)]['total'] + Decimal(p['valor'])
                old[kit] = {'unitario': total / kit, 'total': total, 'incerto': [], 'variantes': [], 'deduzido': False}
    return old


def _resolve(rows, old):
    """Atribui menções repetidas sem âncora quando o valor e o contexto batem com um único kit."""
    review = []
    unit_owner, total_owner = {}, {}
    for kit, info in old.items():
        if info['unitario'] is not None:
            unit_owner.setdefault(info['unitario'], set()).add(kit)
        if info['total'] is not None:
            total_owner.setdefault(info['total'], set()).add(kit)
    for row in rows:
        for p in row['prices']:
            value = Decimal(p['valor'])
            if p['kit'] is not None:
                if old.get(p['kit']) and value in old[p['kit']]['variantes'] and p['papel'] == 'unidade':
                    p['ignorar'] = 'ancoragem'
                    review.append({'start': row['start'], 'text': row['text'], 'valor': p['valor'],
                                   'motivo': f'Kit de {p["kit"]} com mais de um preço por frasco: mantive {p["valor"]} e troquei só o preço da oferta.'})
                continue
            owners = unit_owner.get(value, set()) if p['papel'] == 'unidade' else total_owner.get(value, set()) if p['papel'] == 'total' else set()
            if len(owners) == 1 and not NOT_KIT.search(row['text'][:p['match'].start()][-60:]):
                p['kit'] = next(iter(owners))
                p['repetida'] = True
            elif unit_owner.get(value) or total_owner.get(value):
                review.append({'start': row['start'], 'text': row['text'], 'valor': p['valor'],
                               'motivo': 'Valor igual ao preço de um kit, mas sem contexto de frasco ou total. Não foi alterado.'})
    return review


def _savings(rows, old, tiers, symbol):
    """Economias citadas ("$180 back in your pocket") calculadas com os preços antigos: só aviso, com o valor novo sugerido."""
    base_old = old.get(1, {}).get('unitario')
    base_new = Decimal(tiers[1]['unitario']) if 1 in tiers else base_old
    if base_old is None:
        return []
    found = {}
    for kit, info in old.items():
        if kit == 1 or kit not in tiers or info['unitario'] is None:
            continue
        saved_old = (base_old - info['unitario']) * kit
        saved_new = (base_new - Decimal(tiers[kit]['unitario'])) * kit
        if saved_old > 0 and saved_old != saved_new:
            found[saved_old] = (kit, saved_new)
    notes = []
    for row in rows:
        for p in row['prices']:
            value = Decimal(p['valor'])
            if value in found and (p['kit'] is None or p.get('herdado') and value not in (old[p['kit']]['unitario'], old[p['kit']]['total'])):
                kit, new = found[value]
                notes.append({'start': row['start'], 'text': row['text'], 'valor': p['valor'],
                              'sugestao': symbol + format_amount(_norm(new), symbol),
                              'motivo': f'Parece a economia do kit de {kit} com o preço antigo. Com os valores novos seria '
                                        f'{symbol}{format_amount(_norm(new), symbol)}. Não foi alterado: confira.'})
    return notes


def _fmt(m, value):
    new = format_amount(value, currency(m))
    if m.group('brl') or m.group('brl_word'):
        return f'R${new}' if m.group('brl') else f'{new} {m.group("brl_word")}'
    if m.group('cur'):
        return f'{m.group("cur")}{new}'
    if m.group('spoken'):
        return f'${new}' if currency(m) == '$' else f'{new} {m.group("spoken_currency")}'
    return f'{new} {m.group("word")}'


def _norm(value):
    return format(Decimal(value).normalize(), 'f')


def language(text):
    if re.search(r'\b(?:botellas?|usted|también|precio|cuesta)\b', text, re.I):
        return 'es'
    if re.search(r'\b(?:frascos?|potes?|você|voce|preço|também|apenas|reais)\b', text, re.I):
        return 'pt'
    return 'en'


def bridge(kit, symbol, lang, first=False):
    q = kit['quantidade']
    unit = symbol + format_amount(_norm(kit['unitario']), symbol)
    total = symbol + format_amount(_norm(kit['total']), symbol)
    if lang == 'pt':
        if q == 1:
            return f'Também existe a opção de 1 frasco, por {unit}.'
        return f'Também existe o kit de {q} frascos, por {unit} cada frasco, totalizando {total}.'
    if lang == 'es':
        if q == 1:
            return f'También está la opción de 1 frasco, por {unit}.'
        return f'También está el kit de {q} frascos, a {unit} por frasco, con un total de {total}.'
    if q == 1:
        return f"And if you'd rather start small, there's also a single bottle for {unit}."
    return f"There's also the {q}-bottle kit, at {unit} per bottle, for a total of {total}."


def _bridge_spot(row, item):
    """Onde a ponte do kit ausente entra na frase do kit vizinho (início, oração seguinte ou fim)."""
    text, q, price = row['text'], item['tier']['quantidade'], item['price']['match']
    if item['apos'] > q:
        return (0, 0)  # kit menor que todos: a ponte abre a frase do menor kit existente
    nxt = [a for a in row['anchors'] if a['start'] > price.end() and a['q'] > q]
    if nxt:
        clauses = list(CLAUSE.finditer(text, price.end(), nxt[0]['start']))
        if clauses:
            return (clauses[-1].start(), clauses[-1].end())
    return (len(text), len(text))


def adapt(raw, task, sentences_fn, *, insert_kits=True, other_kits=False):
    """Mapa de kits + textos adaptados. Retorna blocos no formato de ofertas.apply."""
    rows = scan(sentences_fn(raw.get('words') or []))
    old = _old_prices(rows)
    if not old:
        raise ValueError('Não encontrei a oferta dos kits na transcrição (ex.: "6-bottle kit… $49 per bottle"). '
                         'Nenhum texto foi alterado. Confira se a parte da oferta foi transcrita.')
    tiers = {k['quantidade']: k for k in task['kits']}
    extra = sorted(set(old) - set(tiers))
    kept = []
    top = max((Decimal(k['unitario']) for k in task['kits']), default=Decimal(0))
    if extra == [1] and old[1]['unitario'] is not None and not old[1]['incerto'] and old[1]['unitario'] >= top:
        # "A single bottle is $79 at retail, but the 6-bottle kit…": o frasco avulso é a referência de preço cheio.
        # Se ele continua custando o mesmo ou mais que os kits novos, a fala segue verdadeira e o trabalho não para.
        price = _norm(old[1]['unitario'])
        tiers[1] = {'quantidade': 1, 'unitario': price, 'total': price}
        extra, kept = [], [price]
    if extra and other_kits:
        # A demanda completa já diz quais kits mudam: os outros da VSL ficam com o preço que têm.
        old = {q: info for q, info in old.items() if q in tiers}
        if not old:
            raise ValueError('Nenhum dos kits da demanda foi encontrado na transcrição.')
    elif extra:
        raise ValueError(f'A VSL oferece {" e ".join(f"o kit de {q}" for q in extra)}, que não está na task '
                         f'({"/".join(str(q) for q in tiers)}). Use o formato completo para trocar quantidades: '
                         '2/3/6 para 1/3/6 (59/39/29 - 59/117/174).')
    review = _resolve(rows, old)
    for kit, info in sorted(old.items()):
        if info['incerto']:
            row = next(r for r in rows for p in r['prices'] if p['kit'] == kit)
            review.append({'start': row['start'], 'text': row['text'], 'valor': info['incerto'][0],
                           'motivo': f'Encontrei o kit de {kit}, mas não deu para saber qual destes valores é o preço dele: '
                                     f'{", ".join(info["incerto"])}. Nada foi trocado nessa fala: ajuste no editor.'})
    if kept:
        row = next(r for r in rows for p in r['prices'] if p['kit'] == 1 and _norm(Decimal(p['valor'])) == kept[0])
        review.append({'start': row['start'], 'text': row['text'], 'valor': kept[0],
                       'motivo': 'O frasco avulso não está na task: mantive o preço que a VSL já diz, como referência de preço cheio.'})
    currencies = {p['moeda'] for row in rows for p in row['prices'] if p['kit'] is not None}
    if len(currencies) > 1:
        raise ValueError('Encontrei reais e dólares nas ofertas. Confira os trechos e use as trocas avulsas para manter a moeda de cada fala.')
    symbol = next(iter(currencies), '$')
    if task.get('moeda_informada') and task['moeda_informada'] != symbol:
        raise ValueError('A moeda informada na task é diferente da oferta original. Confira o símbolo dos valores.')
    changed = {}
    for row in rows:
        for p in row['prices']:
            step = p.get('incremento')
            if step in tiers and step in old:
                below = [q for q in tiers if q < step and q in old]
                new = Decimal(tiers[step]['total']) - Decimal(tiers[max(below)]['total']) if below else 0
                if new > 0 and new != Decimal(p['valor']):
                    entry = changed.setdefault(row['index'], {'kits': set(), 'edits': []})
                    entry['kits'].add(step)
                    entry['edits'].append((p['match'], _norm(new)))
                continue
            kit = p['kit']
            if kit is None or p.get('ignorar') or kit not in tiers or kit not in old:
                continue
            info, tier = old[kit], tiers[kit]
            value = Decimal(p['valor'])
            if value == info['unitario'] and (p['papel'] != 'total' or kit == 1):
                new = tier['unitario']
            elif value == info['total']:
                new = tier['total']
            else:
                continue
            entry = changed.setdefault(row['index'], {'kits': set(), 'edits': []})
            entry['kits'].add(kit)
            if Decimal(new) != value:
                entry['edits'].append((p['match'], new))
    # Kits da task sem fala própria: entram logo após a menção do kit vizinho.
    missing = [tiers[q] for q in sorted(tiers) if q not in old and insert_kits]
    first_mention = {}
    for row in rows:
        for p in row['prices']:
            if p['kit'] is not None and not p.get('repetida') and not p.get('ignorar') and p['kit'] not in first_mention:
                first_mention[p['kit']] = (row, p)
    inserts = {}
    for tier in missing:
        q = tier['quantidade']
        smaller = [k for k in first_mention if k < q]
        host = max(smaller) if smaller else min(first_mention)
        row, price = first_mention[host]
        inserts.setdefault(row['index'], []).append({'tier': tier, 'apos': host, 'price': price})
    blocks = []
    for index in sorted(set(changed) | set(inserts)):
        row = rows[index]
        text = row['text']
        edits = sorted(changed.get(index, {}).get('edits', []), key=lambda e: e[0].start())
        lang = language(' '.join(r['text'] for r in rows[max(0, index - 3):index + 4]))
        group = sorted(inserts.get(index, []), key=lambda i: i['tier']['quantidade'])
        spots = {}
        for item in group:
            spots.setdefault(_bridge_spot(row, item), []).append(item)
        pieces = [(m.start(), m.end(), _fmt(m, value)) for m, value in edits]
        for (start, end), items in spots.items():
            bridges = ' '.join(bridge(i['tier'], symbol, lang) for i in items)
            if (start, end) == (0, 0):
                pieces.append((0, 0, bridges + ' '))
            elif start == len(text):
                pieces.append((start, start, ' ' + bridges))
            else:
                # Ponte antes da oração do próximo kit maior, com a primeira letra dela em maiúscula:
                # "single bottle is $79 at retail[. There's also the 3-bottle kit…] But… the 6-bottle kit…"
                pieces.append((start, end + 1, '. ' + bridges + ' ' + text[end].upper()))
        new, pos = '', 0
        for start, end, value in sorted(pieces, key=lambda x: (x[0], x[1])):
            new += text[pos:start] + value
            pos = end
        new += text[pos:]
        if new == text:
            continue
        added = [i['tier']['quantidade'] for i in group]
        included = sorted(changed.get(index, {}).get('kits', set()))
        kit_prices = [p for p in row['prices'] if p['kit'] is not None]
        blocks.append({
            'id': f'kit-{row["start"]}-{row["end"]}', 'start': row['start'], 'end': row['end'], 'speaker': row['speaker'],
            'text': text, 'novo': new, 'quantidade': (included or added)[0],
            'preco_detectado': kit_prices[0]['valor'] if kit_prices else '',
            'precos_detectados': list(dict.fromkeys(p['valor'] for p in kit_prices)),
            'moedas': sorted({p['moeda'] for p in kit_prices}),
            'ofertas_incluidas': sorted(set(included) | set(added)), 'kits_inseridos': added,
            'repetida': bool(kit_prices) and all(p.get('repetida') for p in kit_prices) and not added,
        })
    offers = []
    for tier in task['kits']:
        q = tier['quantidade']
        info = old.get(q)
        offers.append({**tier, 'identificada': info is not None, 'incerto': bool(info and info['incerto']),
                       'deduzido': bool(info and info.get('deduzido')),
                       'unitario_original': _norm(info['unitario']) if info and info['unitario'] is not None else None,
                       'total_original': _norm(info['total']) if info and info['total'] is not None else None,
                       'inserido_apos': next((i['apos'] for v in inserts.values() for i in v if i['tier']['quantidade'] == q), None)})
    review += _savings(rows, old, tiers, symbol)
    # Mapa antigo → novo para a conferência final acusar preço antigo que sobrou no áudio.
    price_map = {}
    for kit, info in old.items():
        for key in ('unitario', 'total'):
            if info[key] is not None and _cents(info[key]) and Decimal(tiers[kit][key]) != info[key]:
                price_map.setdefault(_norm(info[key]), _norm(tiers[kit][key]))
    return {'blocos': blocks, 'ofertas': offers, 'moeda': symbol, 'revisar': review, 'mapa_precos': price_map,
            'novas_ofertas': [t['quantidade'] for t in missing], 'mantidos': kept}


TITLE = re.compile(r'^\s*(?P<p>[^\n\d|]{2,60}?)\s*(?:VSL\s*)?\d{0,3}\s*[-–—:]\s*OTIMIZA', re.I | re.M)
PRODUCT_LINE = re.compile(r'^\s*(?:produto|product|nome do produto)\s*[:\-–]\s*(?P<p>[^\n]{2,60})$', re.I | re.M)


def _title_case(name):
    name = re.sub(r'\s+', ' ', name).strip(' -–—:')
    return name.title() if name.isupper() else name


def product(text):
    """Produto pelo título da task ("GLYCORESET 06 - OTIMIZAÇÃO DE FORMATO" → "Glycoreset")."""
    text = re.sub(r'[#*_`\[\]>]+', ' ', str(text or ''))
    labelled = PRODUCT_LINE.search(text)
    match = TITLE.search(text)
    name = _title_case(match['p']) if match else ''
    if re.fullmatch(r'(?i)(?:vsl|v[íi]deo|task|tarefa|demanda)?', name):
        name = ''
    return name or (_title_case(labelled['p']) if labelled else '')
