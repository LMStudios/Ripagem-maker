"""Papel de cada menção de forma numa frase: o produto ou uma forma criticada (rival).

Regras locais, sem IA. A forma nova do produto nunca pode ficar criticada; a forma
antiga pode continuar criticada, porque o produto não usa mais essa forma.
"""
import re

from . import formas as F

PLURAL = re.compile(r'patches|adesivos|parches|droppers|drops|gotas|goteros|capsules|c[áa]psulas|pills|tablets|comprimidos|pastillas|gummies|gomas|gomitas|sprays|aeross[óo]is|aerosoles|borrifadas|pulveriza[çc][õo]es', re.I)

# Quem fala do próprio produto: "our drops", "estas cápsulas".
HERO = re.compile(r'\b(?:our|my|these|this|nosso|nossa|nossos|nossas|meu|minha|meus|minhas|estes|estas|este|esta|nuestro|nuestra|nuestros|nuestras|mis?|estos)\s+(?:\w+\s+)?$', re.I)
# Comparação em que a forma citada é a pior: "unlike pills", "em vez de cápsulas".
COMPARE = re.compile(
    r'\b(?:unlike|instead of|rather than|forget(?:\s+about)?|(?:better|faster|stronger|safer|more \w+|superior)\s+(?:than|to)|compared to|'
    r'ao contr[áa]rio d[aeo]s?|em vez d[eo]s?|no lugar d[eo]s?|diferente d[aeo]s?|esque[çc]a(?:\s+(?:[oa]s?|d[aeo]s?))?|(?:melhor|mais \w+|superior)\s+(?:que|do que|a)|'
    r'a diferencia de|en lugar de|en vez de|olv[ií]d(?:a|ese)(?:te)?(?:\s+de)?|(?:mejor|m[áa]s \w+)\s+que)\s+(?:(?:\w+ing|tomar|usar|engolir|tragar)\s+)?(?:(?:the|those|all|regular|ordinary|other|os|as|aquel[ae]s|outr[oa]s|los|las|otr[oa]s)\s+)?$',
    re.I)
NEGATED_AT = re.compile(r'\b(?:no|not|without|sem|nada de|sin|nenhum|nenhuma|ning[uú]n|ninguna)\s+(?:\w+\s+)?$', re.I)
WORSE = re.compile(r'\b(?:worse|weaker|slower|less \w+|inferior|pior(?:es)?|menos \w+|peor(?:es)?)\b', re.I)
BETTER = re.compile(r'\b(?:better|faster|stronger|safer|more \w+|superior|melhor(?:es)?|mais \w+|mejor(?:es)?|m[áa]s \w+)\b', re.I)
THAN = re.compile(r'\b(?:than|do que|que)\s+(?:\w+\s+){0,2}$', re.I)

NEGATIVE = re.compile(
    r"\b(?:waste|useless|worthless|ineffective|scam|rip-?off|gimmick|garbage|junk|trash|terrible|awful|horrible|worst|dangerous|harmful|toxic|"
    r"fake|lies?|disappoint\w*|fail(?:s|ed|ing|ure)?|destroy\w*|broken down|irritat\w*|fall off|falls off|peel(?:s)? off|bitter|messy|"
    r"bagun[çc]\w*|sujeira|desastre|desperd[ií]\w*|in[úu]te(?:l|is)|in[úu]til(?:es)?|ineficaz(?:es)?|golpe|engana\w*|perigos[oa]s?|t[óo]xic[oa]s?|p[ée]ssim[oa]s?|pior(?:es)?|lixo|"
    r"mentira\w*|decepcion\w*|falha\w*|destr[oó]i\w*|destru[ií]d[oa]s?|irrita\w*|descola\w*|amarg[oa]s?|basura|peligros[oa]s?|peor(?:es)?|"
    r"full of (?:fillers|binders|junk|sugar|chemicals|additives|preservatives)|cheap (?:fillers|chemicals)|"
    r"(?:cheios?|cheias?) de (?:enchimentos?|a[çc][úu]car|qu[íi]micos|aditivos|conservantes)|llen[oa]s? de (?:rellenos|az[úu]car|qu[íi]micos|aditivos)|"
    r"diluted|watered[- ]down|low[- ]quality|dilu[íi]d[oa]s?|aguad[oa]s?|baixa qualidade|baja calidad|"
    r"nothing (?:\w+ )?(?:helped|worked)|nada (?:\w+ )?(?:ajudou|funcionou|funcion[óo]|ayud[óo])|"
    r"don'?t work|doesn'?t work|do not work|does not work|never work\w*|won'?t work|stop(?:s|ped)? working|"
    r"n[ãa]o funcion\w*|nunca funcion\w*|no funciona\w*|nunca funciona\w*)\b", re.I)
NEGATED_POSITIVE = re.compile(
    r"\b(?:don'?t|doesn'?t|do not|does not|won'?t|will not|can'?t|cannot|never|barely|n[ãa]o|nunca|no)\s+(?:\w+\s+){0,2}"
    r"(?:work|help|fix|solve|reach|absorb|deliver|heal|relieve|funciona\w*|ajuda\w*|resolve\w*|chega\w*|absorv\w*|alivia\w*|sirve\w*|ayuda\w*|llega\w*)\b", re.I)
# Uma palavra negativa negada ("don't get destroyed") é elogio, não crítica.
CANCEL = re.compile(r"\b(?:don'?t|doesn'?t|won'?t|never|no longer|não|nunca|no|sem|without|sin)\s+(?:\w+\s+){0,2}$", re.I)
CLAUSE = re.compile(r'\s*(?:[,;:—–]|\s-\s|\bbut\b|\bwhile\b|\bwhereas\b|\bmas\b|\bpor[ée]m\b|\benquanto\b|\bpero\b|\bmientras\b)\s*', re.I)

# Argumentos contra uma forma valem só para algumas formas. Se o argumento vale para a
# forma nova, trocar o nome não basta: a frase fica pendente.
SWALLOWED = {'capsule', 'powder', 'gummy', 'liquid'}
ARGUMENTS = [
    ('digestão/estômago', r'stomach|acid|digest\w*|liver|first.pass|gut|est[ôo]mago|[áa]cido|digest\w*|f[íi]gado|h[íi]gado', SWALLOWED),
    ('açúcar', r'sugar|calories|candy|a[çc][úu]car|calorias|doce|az[úu]car|golosina', {'gummy'}),
    ('gosto ruim', r'bitter|taste|aftertaste|amarg\w*|gosto|sabor', {'dropper', 'liquid', 'powder'}),
    ('pele e adesivo', r'fall off|falls off|peel\w*|sweat\w*|shower|irritat\w*|rash|itch\w*|descola\w*|suor|banho|irrita\w*|coceira|sudor|ducha|picaz[óo]n', {'patch'}),
    ('difícil de engolir', r'hard to swallow|choke|chok\w*|huge|horse pills?|dif[íi]ce(?:l|is) de engolir|engasg\w*|dif[íi]cil(?:es)? de tragar|atragant\w*', {'capsule'}),
    ('bagunça e medida', r'mess\w*|spill\w*|clump\w*|measur\w*|bagun[çc]\w*|derram\w*|empelot\w*|medi[rd]\w*', {'dropper', 'liquid', 'powder'}),
    ('enchimentos', r'fillers?|binders?|coating|excipient\w*|enchimento\w*|rellenos?|aglutinantes?', {'capsule'}),
    ('mistura diária', r'mix\w*|blender|shaker|mistur\w*|mezcl\w*|licuadora', {'powder'}),
    ('bomba e propelente', r'pump\w*|propellant\w*|aerosol\w*|propelente\w*', {'spray'}),
]


def mentions(text):
    """Todas as menções de forma, com posição, em ordem."""
    found = []
    for name, rx in F.FORM_PATTERNS.items():
        for m in rx.finditer(text):
            if not any(a < m.end() and m.start() < b for a, b, *_ in found):
                found.append((m.start(), m.end(), name, m[0]))
    return sorted(found)


def _clauses(text):
    spans, pos = [], 0
    for m in CLAUSE.finditer(text):
        if m.start() > pos:
            spans.append((pos, m.start()))
        pos = m.end()
    if pos < len(text):
        spans.append((pos, len(text)))
    return spans or [(0, len(text))]


def _negative(segment):
    if NEGATED_POSITIVE.search(segment):
        return True
    return any(not CANCEL.search(segment[:m.start()]) for m in NEGATIVE.finditer(segment))


def analyze(text, learned=True):
    """Lista de menções com papel 'produto' ou 'rival'.

    Com learned=True, o classificador local pode corrigir a regra quando já
    aprendeu o suficiente com o editor (ver classificador.py).
    """
    found = _rules(text)
    if learned and found:
        from . import classificador as C
        try:
            found = C.adjust(text, found)
        except (OSError, ValueError, KeyError):
            pass
    return found


def _rules(text):
    found = mentions(text)
    if not found:
        return []
    clauses = _clauses(text)
    owner = {}
    for index, (a, b) in enumerate(clauses):
        inside = [i for i, (s, e, *_) in enumerate(found) if a <= s < b]
        if inside:
            owner[index] = inside
        else:
            before = [i for i, (s, *_r) in enumerate(found) if s < a]
            owner[index] = [before[-1] if before else 0]
    result = []
    for i, (start, end, form, word) in enumerate(found):
        head = text[:start]
        role = 'produto'
        if HERO.search(head):
            role = 'produto'
        elif COMPARE.search(head) or NEGATED_AT.search(head):
            role = 'rival'
        else:
            mine = [clauses[c] for c, owners in owner.items() if i in owners]
            for a, b in mine:
                segment = text[a:b]
                others = [j for j in owner.get(clauses.index((a, b)), []) if j != i]
                if others:
                    # Duas formas na mesma oração: a comparação decide quem é a pior.
                    if THAN.search(text[a:start]):
                        role = 'rival' if BETTER.search(text[a:start]) else 'produto'
                    elif WORSE.search(text[end:b]) or (_negative(text[end:b]) and not BETTER.search(text[end:b])):
                        first = min([i] + others, key=lambda j: found[j][0])
                        role = 'rival' if first == i else role
                elif _negative(segment):
                    role = 'rival'
        result.append({'inicio': start, 'fim': end, 'forma': form, 'palavra': word, 'papel': role})
    return result


def arguments(text):
    """Argumentos específicos de forma presentes na crítica."""
    return [(label, forms) for label, rx, forms in ARGUMENTS if re.search(r'\b(?:' + rx + r')\b', text, re.I)]


def preferred_words(texts):
    """Palavra mais usada pela própria VSL para cada forma ("drops" em vez de "droppers")."""
    counts = {}
    for text in texts:
        for start, end, form, found in mentions(text):
            key = (form, found.lower(), bool(PLURAL.fullmatch(found)))
            counts[key] = counts.get(key, 0) + 1
    best = {}
    for (form, found, plural), n in sorted(counts.items(), key=lambda item: -item[1]):
        best.setdefault((form, plural), found)
    return best


def word(form, original, context, preferred=None):
    lang = F.language(context, original)
    plural = bool(PLURAL.fullmatch(original))
    if re.fullmatch(r'conta[- ]gotas', original, re.I):
        plural = bool(re.search(r'\b(?:os|esses|estes|v[aá]rios|dois|tr[eê]s|seis)\s*$', context[:context.find(original)], re.I))
    value = F.FORMS[form][lang][int(plural)]
    own = (preferred or {}).get((form, plural))
    if own and F.language(own, own) == lang or own and lang == 'en' and re.fullmatch(r'[a-z -]+', own or ''):
        value = own
    if original.isupper() and len(original) > 1:
        return value.upper()
    return value[0].upper() + value[1:] if original[0].isupper() else value


def rival_for(text, config):
    """Forma que passa a ser criticada no lugar da forma nova, ou motivo para ficar pendente."""
    target = config['destino']
    found = arguments(text)
    if any(target in forms for _, forms in found):
        labels = ', '.join(label for label, forms in found if target in forms)
        return None, f'A crítica usa um argumento ({labels}) que também vale para {F.FORMS[target]["pt"][1]}. Reescreva a comparação sem esse argumento.'
    allowed = set.intersection(*(set(forms) for _, forms in found)) if found else set(F.FORMS)
    order = [config.get('rival'), config['origem'], *F.FORMS]
    choice = next((f for f in order if f and f != target and f in allowed), None)
    if not choice:
        return None, 'Nenhuma outra forma combina com o argumento desta crítica.'
    return choice, None


def criticizes(text, form):
    return any(m['forma'] == form and m['papel'] == 'rival' for m in analyze(text))


def presents_as_product(text, form):
    return any(m['forma'] == form and m['papel'] == 'produto' for m in analyze(text))


FEMININE = re.compile(r'c[áa]psulas?|gomas?|gotas?|p[íi]lulas?|gomitas?|pastillas?', re.I)
ARTICLES = {'o': 'a', 'os': 'as', 'um': 'uma', 'uns': 'umas', 'seu': 'sua', 'seus': 'suas', 'este': 'esta', 'estes': 'estas',
            'esse': 'essa', 'esses': 'essas', 'el': 'la', 'los': 'las', 'un': 'una', 'unos': 'unas', 'estos': 'estas', 'nosso': 'nossa',
            'nossos': 'nossas', 'nuestro': 'nuestra', 'nuestros': 'nuestras', 'muitos': 'muitas', 'outros': 'outras', 'otros': 'otras'}
MASCULINE = {v: k for k, v in ARTICLES.items() if k not in ('el',)}
MASCULINE.update({'la': 'el', 'las': 'los'})


def agree(before, noun):
    """Ajusta o artigo que antecede o substantivo trocado (pt/es)."""
    m = re.search(r'(\b\w+)(\s+)$', before)
    if not m:
        return before
    article = m[1].lower()
    table = ARTICLES if FEMININE.fullmatch(noun) else MASCULINE
    if article not in table:
        return before
    new = table[article]
    if m[1].isupper() and len(m[1]) > 1:
        new = new.upper()
    elif m[1][0].isupper():
        new = new.capitalize()
    return before[:m.start(1)] + new + m[2]


RIVAL_PENDING = 'Crítica à forma nova pendente: '


def resolve(text, config, preferred=None):
    """Troca a forma nova criticada por uma forma rival e a forma antiga (produto) pela nova.

    Devolve (texto, nota, pendente) ou None quando a frase não critica a forma nova.
    """
    found = analyze(text)
    target, source = config['destino'], config['origem']
    if not any(m['forma'] == target and m['papel'] == 'rival' for m in found):
        return None
    rival, reason = rival_for(text, config)
    if not rival:
        return text, RIVAL_PENDING + reason, True
    parts, pos = [], 0
    for m in found:
        replacement = None
        if m['forma'] == target and m['papel'] == 'rival':
            replacement = word(rival, m['palavra'], text, preferred)
        elif m['forma'] == source and m['papel'] == 'produto':
            replacement = word(target, m['palavra'], text)
        if replacement:
            before = text[pos:m['inicio']]
            if F.language(text, m['palavra']) in ('pt', 'es'):
                before = agree(before, replacement)
            parts += [before, replacement]
            pos = m['fim']
    parts.append(text[pos:])
    changed = ''.join(parts)
    note = f'A frase criticava {F.FORMS[target]["pt"][1]}, a forma nova. A crítica passou para {F.FORMS[rival]["pt"][1]}; confira o sentido.'
    return changed, note, False


def detect(texts):
    """Qual forma o vídeo apresenta como o produto, contando papéis e instruções de uso."""
    score = {name: {'produto': 0, 'rival': 0, 'instrucoes': 0} for name in F.FORMS}
    for text in texts:
        found = analyze(text)
        for m in found:
            score[m['forma']][m['papel']] += 1
        for name in {m['forma'] for m in found if m['papel'] == 'produto'}:
            if F.instruction(text, {'origem': name}) or F.DOSE.search(text):
                score[name]['instrucoes'] += 1
    ranked = sorted(score.items(), key=lambda item: -(item[1]['produto'] + 2 * item[1]['instrucoes']))
    best, data = ranked[0]
    points = data['produto'] + 2 * data['instrucoes']
    second = ranked[1][1]['produto'] + 2 * ranked[1][1]['instrucoes']
    if not points:
        return {'forma': None, 'confianca': 'nenhuma', 'contagem': score, 'criticadas': []}
    confidence = 'alta' if points >= 4 and points >= 2 * max(second, 1) else 'media' if points > second else 'baixa'
    criticized = [name for name, d in score.items() if d['rival']]
    return {'forma': best, 'confianca': confidence, 'contagem': score, 'criticadas': criticized}
