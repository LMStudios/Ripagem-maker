"""Classifica a task colada do squad: otimização, microlead ou ripagem completa. Sem IA externa."""
import html
import re

from . import demandas as D, kits_otimizacao as K

URL = re.compile(r'https?://[^\s<>)\]]+', re.I)
OPTIMIZATION = re.compile(r'\botimiza[çc](?:[ãa]o|[õo]es)\b|\bnovos? closes?\b', re.I)
OLD_OFFER = re.compile(r'\d{1,2}\s*/\s*\d{1,2}\s*/\s*\d{1,2}\s*(?:para|→|->)\s*\d{1,2}\s*/\s*\d{1,2}\s*/\s*\d{1,2}\s*\(', re.I)
RIPAGEM = re.compile(r'\b(?:troca de potes?|ripagem|produto novo|novo produto|trocar o produto|\bMOD\b)', re.I)


def _clean(text):
    text = html.unescape(str(text or ''))
    text = re.sub(r'<[^>]+>', ' ', text).replace('**', '')
    return re.sub(r'\[([^\]]*)\]\((https?://[^\s)]+)\)', r'\2', text)


def _vsl_url(text):
    labelled = re.search(r'\b(?:VSL|v[íi]deo|link(?: da vsl)?)\s*:\s*(' + URL.pattern + ')', text, re.I)
    found = labelled[1] if labelled else next(iter(URL.findall(text)), '')
    url = found.rstrip('.,;')
    if not url:
        return ''
    try:
        D.check_url(url)
    except ValueError:
        return ''
    return url


def classify(text):
    text = _clean(text)[:20000]
    title = next((line.strip() for line in text.splitlines() if line.strip()), '')[:160]
    reasons = []
    result = {'tipo': 'indefinido', 'motivos': reasons, 'titulo': title, 'produto': K.product(text),
              'vsl_url': _vsl_url(text), 'texto': text}
    named = bool(OPTIMIZATION.search(title) or OPTIMIZATION.search(text[:400]))
    plan = D.parse(text)
    microlead = bool(plan['variacoes'] or re.search(r'\b(?:plugar|DELAY\s*:|Link da VSL a ser rippada|pegar essa ML)\b', text, re.I))
    compact = bool(K.compact_lines(text))
    # Sem a palavra "otimização", uma ML ou uma troca de produto vence uma linha de números parecida com kits.
    if not named and microlead:
        result.update(tipo='microlead', motivos=['Links de ML com tempos para montar na VSL.'])
        return result
    if not named and not compact and RIPAGEM.search(text):
        result.update(tipo='ripagem', motivos=['Troca de produto (ripagem completa).'])
        return result
    if K.is_task(text):
        reasons.append('Linha de valores dos kits (ex.: 1/3/6 → [79-59-35]).')
        try:
            parsed = K.parse_task(text)
            result.update(kits=parsed['kits'], moeda=parsed['moeda_informada'])
        except ValueError as error:
            result['erro_kits'] = str(error)
    if OLD_OFFER.search(text) or K.OLD_FORMAT.search(text):
        reasons.append('Troca de kits no formato 2/3/6 para 1/3/6 (preços - totais).')
    if named:
        reasons.append('A task fala em otimização.')
    if reasons:
        result['tipo'] = 'otimizacao'
    elif RIPAGEM.search(text):
        result.update(tipo='ripagem', motivos=['Troca de produto (ripagem completa).'])
    return result
