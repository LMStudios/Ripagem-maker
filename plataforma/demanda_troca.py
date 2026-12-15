"""Lê na própria demanda o que muda: forma, modo de uso, vantagens, kits e preço cheio.

Aceita o texto como o copywriter escreve, linha a linha ("Forma: gotas → cápsulas",
"Modo de uso: ...", "Vantagens:" seguido de itens). Sem IA. O que faltar vira aviso
antes de começar, nunca um valor inventado.
"""
import re

from . import formas as F

ARROW = r'\s*(?:→|->|=>|>|\bpara\b|\bpra\b|\bto\b|\bpor\b)\s*'
LABELS = {
    'forma': r'(?:troca de |trocar |mudan[çc]a de )?forma(?: do produto)?|apresenta[çc][ãa]o|form(?:at)?',
    'uso_novo': r'(?:novo )?modo de uso(?: (?:novo|confirmado))?|instru[çc][ãa]o(?: de uso)?(?: confirmada)?|como usar|posologia',
    'descricao_nova': r'descri[çc][ãa]o(?: (?:nova|confirmada))?',
    'vantagens': r'vantagens?(?: (?:da forma nova|confirmadas?))?|benef[íi]cios da forma',
    'rival': r'forma (?:criticada|rival)|rival|criticar',
    'via_uso': r'via(?: de uso)?',
    'kits': r'kits?|pre[çc]os(?: e kits)?|ofertas?',
    'preco_cheio': r'pre[çc]o cheio|pre[çc]o normal|pre[çc]o de tabela|regular price',
    'dias_por_frasco': r'dias por (?:frasco|pote)|dura[çc][ãa]o (?:do|de cada) (?:frasco|pote)',
    'produto': r'produto(?: (?:original|antigo))?',
    'produto_novo': r'(?:produto novo|novo produto|nome novo)',
}
LINE = re.compile(r'^\s*[-*•]?\s*(?P<label>' + '|'.join(f'(?P<{k}>{v})' for k, v in LABELS.items()) + r')\s*[:=]\s*(?P<value>.*)$', re.I)
ITEM = re.compile(r'^\s*(?:[-*•]|\d+[.)])\s+(?P<value>.+)$')
ROUTES = {'oral': r'oral|boca', 'ingerir': r'ingest|ingerir|engolir', 'sublingual': r'sublingual|debaixo da l[íi]ngua|sob a l[íi]ngua', 'cutanea': r'cut[âa]nea|pele|t[óo]pica'}
TRIPLE_DEMAND = re.compile(r'\d{1,2}/\d{1,2}/\d{1,2}\s+para\s+\d{1,2}/\d{1,2}/\d{1,2}\s*\([^)]*\)', re.I)
CHANGE = re.compile(r'\b(?:de|from)\s+(?P<a>[\w-]+)\s+(?:para|pra|to)\s+(?P<b>[\w-]+)\b', re.I)


def form_name(text):
    """Nome da forma em pt/en/es ('gotas', 'cápsulas', 'patch') para a chave interna."""
    text = str(text or '').strip()
    for name, rx in F.FORM_PATTERNS.items():
        if rx.fullmatch(text) or rx.fullmatch(text.rstrip('.')):
            return name
    for name, rx in F.FORM_PATTERNS.items():
        if rx.search(text):
            return name
    return None


def parse(text):
    text = str(text or '')
    found, current, avisos = {}, None, []
    for raw_line in text.splitlines():
        m = LINE.match(raw_line)
        if m:
            key = next(k for k in LABELS if m.group(k))
            value = m['value'].strip()
            if key == 'vantagens':
                found['vantagens'] = [v.strip() for v in re.split(r'\s*;\s*', value) if v.strip()] if value else []
                current = 'vantagens'
            else:
                found[key] = value
                current = None
            continue
        item = ITEM.match(raw_line)
        if current == 'vantagens' and item:
            found['vantagens'].append(item['value'].strip())
            continue
        if raw_line.strip():
            current = None
    result = {'forma': None, 'ofertas': None, 'produto': found.get('produto', ''), 'produto_novo': found.get('produto_novo', ''), 'avisos': avisos}
    source = target = None
    if found.get('forma'):
        parts = re.split(ARROW, found['forma'], maxsplit=1)
        if len(parts) == 2:
            source, target = form_name(parts[0]), form_name(parts[1])
        else:
            change = CHANGE.search(found['forma'])
            if change:
                source, target = form_name(change['a']), form_name(change['b'])
            else:
                source = target = form_name(found['forma'])
        if not source or not target:
            avisos.append('Não reconheci as formas em "' + found['forma'] + '". Escolha a forma original e a nova.')
    if source and target:
        form = {'origem': source, 'destino': target}
        for key in ('uso_novo', 'descricao_nova'):
            if found.get(key):
                form[key] = found[key]
        if found.get('vantagens'):
            form['vantagens'] = found['vantagens']
        if found.get('rival'):
            rival = form_name(found['rival'])
            if rival and rival != target:
                form['rival'] = rival
            else:
                avisos.append('A forma criticada precisa ser diferente da forma nova.')
        if found.get('via_uso'):
            route = next((k for k, rx in ROUTES.items() if re.search(rx, found['via_uso'], re.I)), None)
            if route:
                form['via_uso'] = route
        form['ativo'] = source != target
        result['forma'] = form
        result['forma_produto'] = target
        if source != target and not form.get('uso_novo') and not form.get('descricao_nova'):
            avisos.append('A demanda troca a forma, mas não informa o modo de uso confirmado. Instruções antigas ficarão pendentes até alguém informar.')
    kits = TRIPLE_DEMAND.search(found.get('kits', '') or text)
    if kits:
        offers = {'demanda': kits[0]}
        for key in ('preco_cheio', 'dias_por_frasco'):
            value = re.sub(r'[^\d.,$R]', '', found.get(key, ''))
            if key == 'dias_por_frasco':
                value = re.sub(r'\D', '', value)
            if value:
                offers[key] = value
        if 'preco_cheio' not in offers:
            avisos.append('Sem preço cheio: frases de economia e desconto ficarão pendentes.')
        if 'dias_por_frasco' not in offers:
            avisos.append('Sem dias por frasco: o app tenta achar na oferta original; se não achar, o custo por dia fica pendente.')
        result['ofertas'] = offers
    return result


def with_profile(parsed, profile):
    """Completa o que a demanda não trouxe com a ficha salva do produto novo."""
    if not profile:
        return parsed
    result = dict(parsed, avisos=list(parsed['avisos']), usou_ficha=[])
    form = result.get('forma')
    target = profile.get('forma')
    if form and target and form['destino'] != target:
        result['avisos'].append(f"A ficha do produto diz {F.FORMS[target]['pt'][0]}, mas a demanda indica {F.FORMS[form['destino']]['pt'][0]}. Confira.")
    elif form:
        form = result['forma'] = dict(form)
        for key in ('uso_novo', 'descricao_nova', 'vantagens', 'via_uso'):
            if not form.get(key) and profile.get(key):
                form[key] = profile[key]
                result['usou_ficha'].append(key)
        if 'uso_novo' in result['usou_ficha'] or 'descricao_nova' in result['usou_ficha']:
            result['avisos'] = [a for a in result['avisos'] if 'não informa o modo de uso' not in a]
    offers = result.get('ofertas')
    if offers:
        offers = result['ofertas'] = dict(offers)
        for key in ('preco_cheio', 'dias_por_frasco'):
            if not offers.get(key) and profile.get(key):
                offers[key] = str(profile[key])
                result['usou_ficha'].append(key)
        result['avisos'] = [a for a in result['avisos'] if not (
            ('preço cheio' in a and offers.get('preco_cheio')) or ('dias por frasco' in a and offers.get('dias_por_frasco')))]
    if not form and profile.get('forma'):
        result['forma_produto'] = profile['forma']
    return result
