"""Checagem final do roteiro inteiro: forma do produto e valores coerentes antes do XML.

O roteiro final é a transcrição original com as falas aprovadas no lugar dos trechos
que elas substituem. Nada aqui chama IA nem altera textos.
"""
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import formas as F, papeis as P, trocas as T, valores as VAL

DERIVED = re.compile(
    r'\b(?:save|saving|savings|off|discount\w*|regular(?:ly)?|retail|normally|usually|a day|per day|daily|each day|a month|per month|'
    r'economi\w*|desconto\w*|por dia|ao dia|pre[çc]o normal|de\s+(?:R\$|\$)|ahorr\w*|descuento\w*|al d[íi]a|por d[íi]a|precio normal)\b', re.I)
FREE = re.compile(r'\b(?P<n>\d{1,2}|one|two|three|four|five|six|um|uma|dois|duas|tr[eê]s|quatro|cinco|seis|un|una|dos|tres)\s+'
                  r'(?:free|extra|bonus|gr[áa]tis|de presente|de brinde|de regalo)\s+(?:bottles?|jars?|frascos?|potes?)\b|'
                  r'\b(?:bottles?|frascos?|potes?)\s+(?:free|gr[áa]tis)\b', re.I)
# Valor de outra coisa citado perto da oferta (bônus, consulta, injeção, indústria): não é o preço do produto.
OTHER = re.compile(r'\b(?:bonus(?:es)?|b[ôo]nus|bonos?|cookbook|recipes?|guides?|e-?books?|masterclass|coach\w*|dietitians?|nutritionists?|'
                   r'therapists?|specialists?|sessions?|consult\w*|injections?|shots?|prescriptions?|medications?|meds|insurance|hospitals?|'
                   r'surger(?:y|ies)|clinics?|big pharma|industry|(?:b|m|tr)illions?|bilh[õo]es|milh[õo]es|livro|guia|receitas?|consultas?|'
                   r'inje[çc][õoã]\w*|cirurgia|hospital|libro|gu[íi]a|recetas?|inyecci[óo]n\w*)\b', re.I)
OWN = re.compile(r'\b(?:bottles?|jars?|pouch(?:es)?|kits?|packs?|bundles?|frascos?|potes?|botellas?|treatment|supply|tratamento)\b', re.I)


def other_price(script, index, product=''):
    """O valor desta frase é de um bônus, consulta ou remédio, e não da oferta do produto."""
    from .mencoes import DRUGS, compact
    text = script[index]['texto']
    if OWN.search(text) or product and re.search(r'(?<!\w)' + re.escape(product) + r'(?!\w)', text, re.I):
        return False
    if OTHER.search(text) or any(compact(w) in DRUGS for w in text.split()):
        return True
    # "Normally $97, yours free." continua o bônus apresentado nas frases anteriores.
    for back in range(index - 1, max(-1, index - 13), -1):
        before = script[back]['texto']
        if re.search(r'\bbonus|\bb[ôo]nus|\bbonos?\b', before, re.I):
            return True
        if OWN.search(before) and '$' in before:
            return False
    return False


SUMMARY = {
    'forma_nova_criticada': 'A forma do produto está sendo criticada.',
    'forma_antiga_como_produto': 'A forma antiga ainda aparece como se fosse o produto.',
    'valor_antigo': 'Valor da oferta antiga ainda falado.',
    'valor_derivado': 'Economia, desconto ou custo por dia com valor que não bate com a oferta nova.',
    'kit_antigo': 'Kit que não existe mais na oferta nova.',
}


def amount(value):
    try:
        return format(Decimal(str(value)).normalize(), 'f')
    except (InvalidOperation, ValueError):
        return None


def ignored_path(out):
    return Path(out) / 'trocas' / 'coerencia_ignorados.json'


def ignored(out):
    file = ignored_path(out)
    return json.loads(file.read_text()).get('itens', {}) if file.exists() else {}


def final_script(out, plan):
    """Frases do vídeo final: falas aprovadas no lugar do trecho original que cobrem."""
    from . import falas_visuais as FV
    from .mencoes import transcript_words
    file = Path(out) / 'transcricao_bruta.json'
    if not file.exists():
        return None
    words = transcript_words(json.loads(file.read_text()))
    chosen = sorted((r for r in plan.get('itens', []) if r.get('aprovado')), key=lambda r: r['inicio_ms'])
    result, used = [], set()
    for group in FV.sentences(words):
        a, b = group[0]['start'], group[-1]['end']
        cover = [r for r in chosen if r['inicio_ms'] < b and r['fim_ms'] > a]
        if not cover:
            result.append({'inicio_ms': a, 'fim_ms': b, 'texto': ' '.join(w['text'] for w in group), 'fonte': 'original'})
        for row in cover:
            if row['id'] not in used:
                used.add(row['id'])
                result.append({'inicio_ms': row['inicio_ms'], 'fim_ms': row['fim_ms'], 'texto': row['novo'], 'fonte': 'fala', 'id_fala': row['id']})
    for row in chosen:
        if row['id'] not in used:
            result.append({'inicio_ms': row['inicio_ms'], 'fim_ms': row['fim_ms'], 'texto': row['novo'], 'fonte': 'fala', 'id_fala': row['id']})
    return sorted(result, key=lambda s: s['inicio_ms'])


def product_forms(plan, out=None):
    """(forma do produto, forma antiga) segundo a troca configurada ou a forma informada no início."""
    form = plan.get('forma') or {}
    if form.get('ativo'):
        return form['destino'], form['origem']
    from . import forma_video as FVID
    known = plan.get('forma_produto') or (FVID.product(out) if out else None)
    return (known, None) if known in F.FORMS else (None, None)


def offer(out):
    file = Path(out) / 'trocas' / 'ofertas.json'
    if not file.exists():
        return None
    data = json.loads(file.read_text())
    cfg = data.get('config') or {}
    if not cfg.get('kits') or not data.get('blocos'):
        return None
    allowed = {amount(k[key]) for k in cfg['kits'] for key in ('unitario', 'total')}
    allowed |= {amount(v) for v in cfg.get('valores_permitidos', [])}
    old = {amount(v) for block in data['blocos'] for v in block.get('precos_detectados', [])}
    starts = [b['start'] for b in data['blocos']]
    ends = [b['end'] for b in data['blocos']]
    return {'permitidos': allowed - {None}, 'antigos': old - allowed - {None}, 'quantidades': {k['quantidade'] for k in cfg['kits']},
            'regiao': (min(starts) - 60000, max(ends) + 120000), 'dias_por_frasco': cfg.get('dias_por_frasco')}


def usage_decisions(out, plan):
    """Frases do áudio original que a conferência do modo de uso já leu e decidiu manter: não viram alerta de novo."""
    from . import conferencia_uso as CU
    form = CU.config(plan)
    if not form.get('ativo'):
        return set()
    data = CU.dismissed_rows(out, form)
    return {(r['inicio_ms'], r['texto']) for r in data.values()}


def stale_supply(text, prices):
    """Suprimento ("60-day supply") de um kit que saiu da oferta nova. Vale da oferta até o fim (FAQ, garantia)."""
    return [(days, q) for _a, _b, q, days in VAL.supply_kits(text, prices.get('dias_por_frasco')) if q not in prices['quantidades']]


def check(out, plan=None):
    from . import ofertas as O, valores as VAL
    plan = T.load(out) if plan is None else plan
    script = final_script(out, plan)
    if script is None:
        return {'itens': [], 'pendencias': [], 'indisponivel': True}
    product, old_form = product_forms(plan, out)
    prices = offer(out)
    skip = ignored(out)
    issues = []
    decided = {r['id'] for r in plan['itens'] if r.get('forma_confirmada')}  # já passou pela conferência do modo de uso
    kept = usage_decisions(out, plan)
    preserved = [r for r in plan['itens'] if r.get('oferta_original_mantida') and not r.get('aprovado')]

    def add(kind, sentence, detail):
        issue_id = T.digest([kind, sentence['inicio_ms'], sentence['texto']])
        issues.append({'id': issue_id, 'tipo': kind, 'inicio_ms': sentence['inicio_ms'], 'fim_ms': sentence['fim_ms'],
                       'texto': sentence['texto'], 'fonte': sentence['fonte'], 'id_fala': sentence.get('id_fala'),
                       'motivo': SUMMARY[kind] + (' ' + detail if detail else ''), 'ignorado': issue_id in skip})

    for index, sentence in enumerate(script):
        text = sentence['texto']
        reviewed = sentence.get('id_fala') in decided or (sentence['inicio_ms'], sentence['texto']) in kept
        if product and not reviewed:
            # Regras e modelo somados: o aprendizado pode apontar um trecho a mais, nunca esconder um.
            roles = P.analyze(text, learned=False) + P.analyze(text)
            if any(m['forma'] == product and m['papel'] == 'rival' for m in roles):
                add('forma_nova_criticada', sentence, f'Troque a crítica para outra forma ou reescreva sem citar {F.FORMS[product]["pt"][1]}.')
            if old_form and old_form != product and any(m['forma'] == old_form and m['papel'] == 'produto' for m in roles):
                add('forma_antiga_como_produto', sentence, f'O produto agora é {F.FORMS[product]["pt"][0]}.')
        if prices:
            accepted_spans = []
            if sentence['fonte'] == 'original':
                for row in preserved:
                    if row['inicio_ms'] < sentence['fim_ms'] and row['fim_ms'] > sentence['inicio_ms']:
                        for match in re.finditer(re.escape(row['original']), text, re.I):
                            accepted_spans.append(match.span())
            found = [amount(VAL.price_key(m)) for m in VAL.offer_prices(text)
                     if not any(start <= m.start() and m.end() <= end for start, end in accepted_spans)]
            if found and other_price(script, index, plan.get('produto_novo') or ''):
                continue
            stale = [v for v in found if v in prices['antigos']]
            if stale:
                add('valor_antigo', sentence, 'Valores: ' + ', '.join(sorted(set(stale))) + '.')
            start, end = prices['regiao']
            inside = start <= sentence['inicio_ms'] <= end
            if inside and not stale and DERIVED.search(text):
                unknown = [v for v in found if v not in prices['permitidos']]
                if unknown:
                    add('valor_derivado', sentence, 'Valores sem conta na oferta nova: ' + ', '.join(sorted(set(unknown))) + '.')
            if inside and sentence['fonte'] == 'original':
                quantity = O.qty(text)
                if quantity and quantity not in prices['quantidades'] and (0, len(text)) not in accepted_spans:
                    add('kit_antigo', sentence, f'Kit de {quantity}.')
            if sentence['fonte'] == 'original' and sentence['inicio_ms'] >= start and (0, len(text)) not in accepted_spans:
                supply = stale_supply(text, prices)
                if supply and not any(i['tipo'] == 'kit_antigo' and i['inicio_ms'] == sentence['inicio_ms'] for i in issues):
                    add('kit_antigo', sentence, f'Suprimento de {supply[0][0]} dias (kit de {supply[0][1]}).')
    pending = [i for i in issues if not i['ignorado']]
    return {'itens': issues, 'pendencias': pending, 'forma_produto': product, 'forma_antiga': old_form, 'checa_valores': bool(prices)}


def require(out, plan=None):
    report = check(out, plan)
    if report['pendencias']:
        first = report['pendencias'][0]
        t = first['inicio_ms'] // 1000
        raise ValueError(f"A checagem final encontrou {len(report['pendencias'])} trecho(s) incoerente(s) no roteiro. "
                         f"Primeiro em {t // 60:02}:{t % 60:02}: {first['motivo']} Corrija em Falas ou marque como conferido. Nenhum XML novo foi gerado.")
    return report


def ignore(out, issue_id, reason='', value=True):
    if not isinstance(issue_id, str) or not issue_id:
        raise ValueError('Escolha um trecho da checagem final.')
    with T.LOCK:
        report = check(out)
        known = {i['id']: i for i in report['itens']}
        if issue_id not in known:
            raise ValueError('Este trecho mudou. Atualize a checagem final.')
        items = ignored(out)
        if value:
            items[issue_id] = {'motivo': str(reason or 'Conferido pelo editor')[:300], 'tipo': known[issue_id]['tipo'], 'texto': known[issue_id]['texto']}
        else:
            items.pop(issue_id, None)
        T.write(ignored_path(out), {'itens': items})
        from . import aprendizado as A, relatorio_ripagem as review_report
        issue = known[issue_id]
        review_report.record_review_decisions(out, [{
            'id': issue_id, 'etapa': 'alertas_roteiro',
            'decisao': 'manter_trecho' if value else 'reabrir_alerta',
            'inicio_ms': issue['inicio_ms'], 'fim_ms': issue['fim_ms'],
            'texto': issue['texto'], 'alerta': issue['motivo'],
            'motivo_registrado': items[issue_id]['motivo'] if value else None,
        }])
        A.record(out, 'coerencia_ignorada' if value else 'coerencia_restaurada', {'checagem': known[issue_id]['tipo'], 'original': known[issue_id]['texto'],
                                                                                   'forma_produto': report.get('forma_produto'), 'forma_antiga': report.get('forma_antiga')})
    return check(out)
