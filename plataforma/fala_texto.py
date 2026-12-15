"""Texto enviado ao serviço de voz: valores escritos por extenso.

O editor vê e aprova "$294". O serviço de voz recebe "two hundred ninety-four dollars", para não
ler o símbolo com outra moeda (revisão: "pitch ficou com dólar australiano 294 AUD") nem trocar
números. Só o texto enviado muda; a fala aprovada, a legenda e as checagens continuam com "$294".
"""
import re

EN_ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
EN_TENS = 'twenty thirty forty fifty sixty seventy eighty ninety'.split()
PT_ONES = ('zero um dois três quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis dezessete dezoito '
           'dezenove').split()
PT_TENS = 'vinte trinta quarenta cinquenta sessenta setenta oitenta noventa'.split()
PT_HUNDREDS = 'cento duzentos trezentos quatrocentos quinhentos seiscentos setecentos oitocentos novecentos'.split()

PRICE = re.compile(
    r'(?P<brl>R\$)\s*(?P<bi>\d{1,3}(?:\.\d{3})+|\d+)(?:,(?P<bc>\d{2}))?(?![\d,])'
    r'|(?P<usd>US\$|(?<![\w])\$)\s*(?P<ui>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<uc>\d{2}))?(?![\d.]\d)')


def en(n):
    if n < 20:
        return EN_ONES[n]
    if n < 100:
        return EN_TENS[n // 10 - 2] + ('-' + EN_ONES[n % 10] if n % 10 else '')
    if n < 1000:
        return EN_ONES[n // 100] + ' hundred' + (' ' + en(n % 100) if n % 100 else '')
    if n < 1000000:
        return en(n // 1000) + ' thousand' + (' ' + en(n % 1000) if n % 1000 else '')
    raise ValueError(n)


def pt(n):
    if n < 20:
        return PT_ONES[n]
    if n < 100:
        return PT_TENS[n // 10 - 2] + (' e ' + PT_ONES[n % 10] if n % 10 else '')
    if n == 100:
        return 'cem'
    if n < 1000:
        return PT_HUNDREDS[n // 100 - 1] + (' e ' + pt(n % 100) if n % 100 else '')
    if n < 1000000:
        thousands = 'mil' if n // 1000 == 1 else pt(n // 1000) + ' mil'
        rest = n % 1000
        if not rest:
            return thousands
        return thousands + (' e ' if rest < 100 or rest % 100 == 0 else ' ') + pt(rest)
    raise ValueError(n)


def language(text):
    if re.search(r'\b(?:botellas?|usted|también|precio|cuesta|dólares)\b', text, re.I):
        return 'es'
    if re.search(r'R\$|\b(?:frascos?|potes?|você|voce|preço|também|apenas|reais|por|cada)\b', text, re.I):
        return 'pt'
    return 'en'


def _spoken(match, lang):
    if match.group('brl'):
        whole, cents = int(match.group('bi').replace('.', '')), int(match.group('bc') or 0)
        unit, unit_one, cent, cent_one, say, joiner = 'reais', 'real', 'centavos', 'centavo', pt, ' e '
    else:
        whole, cents = int(match.group('ui').replace(',', '')), int(match.group('uc') or 0)
        if lang == 'pt':
            unit, unit_one, cent, cent_one, say, joiner = 'dólares', 'dólar', 'centavos', 'centavo', pt, ' e '
        else:
            unit, unit_one, cent, cent_one, say, joiner = 'dollars', 'dollar', 'cents', 'cent', en, ' and '
    if whole >= 1000000:
        return match.group(0)
    text = say(whole) + ' ' + (unit_one if whole == 1 else unit)
    if cents:
        text += joiner + say(cents) + ' ' + (cent_one if cents == 1 else cent)
    return text


def speakable(text):
    """Valores com símbolo por extenso. Espanhol e valores fora do padrão ficam como estão."""
    text = str(text)
    lang = language(text)
    if lang == 'es':
        return text
    return PRICE.sub(lambda m: _spoken(m, lang), text)
