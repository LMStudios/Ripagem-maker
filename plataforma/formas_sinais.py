"""Formas homônimas, grafias de transcrição e ações ligadas ao produto."""

import re
import unicodedata


PUNCTUATION = str.maketrans('‐‑‒–—‘’', "-----''")

# O nome da forma pode aparecer numa analogia, cenário ou expressão do idioma.
OTHER_SENSE = {form: re.compile(r'\b(?:'+pattern+r')\b', re.I) for form, pattern in {
    'spray': (r'(?:paint|hair|sea|nasal saline|room|pepper|setting|bug|insect) sprays?|'
              r'sprays? (?:paint|the (?:wall|car|fence|plants)|de (?:cabelo|tinta|pimenta)|para (?:el pelo|cabelo))'),
    'patch': (r'(?:software|security|garden|vegetable|grass|embroidered) patch(?:es)?|'
              r'(?:eye|pirate) patch(?:es)?|rough patch(?:es)?|patch(?:es)? (?:of grass|the (?:wall|software))|'
              r'adesivos? (?:decorativos?|de parede|do carro|da parede)|parches? (?:de seguridad|de software|bordados?)'),
    'dropper': (r'(?:rain|water|sweat|tear) drops?|drops? of (?:rain|water|sweat)|'
                r'(?:price|temperature|blood pressure) drops?|drops? (?:by|from|in price)|'
                r'gotas? (?:d[ae] (?:chuva|lluvia|suor|sudor)|de [aá]gua|de agua)'),
    'capsule': (r'(?:space|time|coffee) capsules?|capsule wardrobe|capsules? of coffee|'
                r'c[aá]psulas? (?:do tempo|del tiempo|de caf[eé])|take (?:the |a )?tablets? (?:to (?:school|work)|out of (?:the|your) bag)'),
    'powder': (r'(?:face|setting|makeup|washing|laundry|baking|baby|talcum) powder|'
               r'p[oó] (?:de arroz|de maquiagem|compacto|da estrada)|sab[aã]o em p[oó]|polvo (?:de maquillaje|del camino|para hornear)'),
    'gummy': (r'gummy (?:grin|smile)|(?:sour|candy) gummies|chewing gum|'
              r'gomas? (?:de mascar|de borrar|de apagar|el[aá]sticas?)|gomitas? (?:de pelo|para el pelo)'),
    'liquid': (r'liquid (?:soap|assets?|detergent|nitrogen|makeup)|'
               r'(?:sab[aã]o|detergente|jab[oó]n|nitrog[eêé]nio|nitr[oó]geno) l[ií]quido|'
               r'l[ií]quido de (?:limpieza|limpeza|frenos|freio)'),
}.items()}


def surface(text):
    return unicodedata.normalize('NFC', text).translate(PUNCTUATION)


def product_text(text, form):
    """A máscara tem o mesmo tamanho do texto normalizado para preservar os índices."""
    return OTHER_SENSE[form].sub(lambda found: ' '*len(found[0]), surface(text))


def name_pattern(names):
    variants = {r'[\s-]*'.join(map(re.escape, re.findall(r'\w+', surface(name)))) for name in names if name}
    variants.discard('')
    if variants:
        return re.compile(r'(?<!\w)(?:'+ '|'.join(sorted(variants, key=len, reverse=True))+r')(?!\w)', re.I)
    return None


# A ação vem ligada ao nome, ou ao pronome após uma instrução já identificada.
USAGE_VERB = (
    r'(?:use|take|apply|swallow|chew|mix|drink|spray|put|place|administer|'
    r'use|usa|usar|tome|toma|tom[aá]r|t[oó]malo|aplique|aplica|engula|misture|mezcla|'
    r'mastigue|mastica|beba|bebe|borrife|roc[ií]a|pingue|pon|coloque|administre)'
)
NEAR_ACTION = re.compile(
    r'\b'+USAGE_VERB+r'\s+(?:(?:it|them|isso|isto|lo|la)\b|(?:(?:the|o|a|el|la)\s+)?(?:product|formula|produto|f[oó]rmula|producto)\b)', re.I)
TIMING = re.compile(
    r'\b(?:(?:before|after|with) (?:breakfast|lunch|dinner|(?:your )?meals?)|(?:on an|on your) empty stomach|at bedtime|'
    r'(?:antes|depois) d[oa] (?:caf[eé]|almo[çc]o|jantar)|antes de dormir|em jejum|junto [àa]s? refei[çc][oõ]es|'
    r'(?:antes|despu[eé]s) (?:del? |de la )?(?:desayuno|almuerzo|cena|comidas?)|en ayunas|al acostarse)\b', re.I)
BRAND_ACTION = re.compile(
    r'\b'+USAGE_VERB+r'\s+(?:(?:the|your|some|our|o|a|el|la|tu|seu|sua)\s+)?\{brand\}', re.I)


def brand_instruction(text, brand, dose):
    if brand is None:
        return False
    line = brand.sub('{brand}', surface(text))
    return bool(BRAND_ACTION.search(line) and (dose.search(line) or TIMING.search(line)))
