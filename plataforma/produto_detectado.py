"""Identifica o nome do produto antigo na transcrição, igual no Mac e no Windows.

Não depende do dicionário do sistema (/usr/share/dict, ausente no Windows). Usa sinais
da própria transcrição:
  - contexto de produto ("called X", "bottles of X", "taking X", "X works");
  - proporção de ocorrências escritas com maiúscula (palavras comuns, como "pain",
    aparecem quase sempre em minúsculas);
  - listas embutidas de nacionalidades, lugares e primeiros nomes (Ford, Tom, Korean…);
  - nomes de 1 a 3 palavras, com grafias erradas somadas ao mesmo grupo.
"""
import re
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher

from .mencoes import compact, is_common_speech_word, is_drug

_DEMONYMS = frozenset("""
american americans brazilian brazilians korean koreans japanese chinese indian indians mexican mexicans canadian canadians
british english french german germans italian italians spanish portuguese russian russians african africans european europeans
asian asians australian australians irish scottish swiss swedish norwegian danish dutch greek greeks turkish israeli israelis
arab arabic egyptian egyptians nigerian peruvian peruvians colombian argentinian argentine chilean cuban cubans
filipino filipinos thai vietnamese indonesian pakistani iranian iraqi hawaiian hawaiians alaskan texan texans
californian latino latina latinos hispanic hispanics caucasian amazonian himalayan tibetan mongolian siberian nordic
scandinavian mediterranean polynesian okinawan okinawans andean aztec mayan inca incas roman romans egyptian
christian christians catholic jewish muslim buddhist western eastern southern northern
""".split())
_PLACES = frozenset("""
america usa us canada mexico brazil korea japan china india russia africa europe asia australia england britain france
germany italy spain portugal peru colombia argentina chile cuba israel egypt iran iraq turkey greece sweden norway
switzerland ireland scotland thailand vietnam indonesia philippines pakistan nigeria hawaii alaska texas florida
california ohio michigan virginia carolina georgia arizona nevada colorado utah oregon washington york jersey boston
chicago houston dallas miami atlanta seattle denver phoenix vegas angeles francisco hollywood manhattan brooklyn
london paris berlin rome madrid tokyo seoul beijing moscow amazon himalayas andes sahara okinawa sardinia siberia
harvard stanford yale princeton oxford cambridge mit hopkins mayo cleveland clinic walmart costco target cvs walgreens
google facebook youtube netflix instagram tiktok twitter apple microsoft amazon fda cdc nih who usda nasa cia fbi
monday tuesday wednesday thursday friday saturday sunday january february march april may june july august
september october november december christmas easter thanksgiving god jesus lord bible earth
""".split())
# Primeiros nomes e sobrenomes que costumam aparecer em histórias de VSL (inclui marcas-pessoa como Ford).
_PEOPLE = frozenset("""
aaron adam alan albert alex alexander alice amanda amy andrea andrew angela ann anna anne anthony arthur ashley barbara
ben benjamin beth betty bill billy bob bobby brad brandon brian bruce carl carla carol caroline catherine charles charlie
chris christian christina christine christopher claire cynthia dan daniel danny david dean debbie deborah dennis diana
diane donald donna doris dorothy doug douglas dylan ed eddie edward elizabeth ellen emily emma eric erica ethan eugene eva
evelyn frank fred gary george gerald gloria grace greg gregory hannah harold harry heather helen henry howard isabella
jack jackie jacob james jamie jane janet janice jason jean jeff jeffrey jennifer jenny jeremy jerry jesse jessica jill
jim jimmy joan joe joel john johnny jonathan jordan jose joseph joshua joyce juan judith judy julia julie justin karen
kate katherine kathleen kathy keith kelly ken kenneth kevin kim kimberly larry laura lauren lawrence leo linda lisa liz
louis lucas lucy luis luke margaret maria marie marilyn mark martha martin mary matt matthew megan melissa michael
michelle mike nancy natalie nathan nicholas nick nicole noah olivia oliver pamela patricia patrick paul peter phil
philip phillip rachel ralph randy raymond rebecca richard rick rita rob robert robin roger ron ronald rose roy russell
ruth ryan sam samantha samuel sandra sara sarah scott sean sharon shirley sophia stephanie stephen steve steven susan
teresa terry thomas tim timothy tina todd tom tommy tony tracy tyler victoria vincent virginia walter wayne william
willie zach joaquim joaquin pedro paulo carlos marcos lucas mateus gabriel rafael miguel jorge ricardo fernando
ford smith johnson williams brown jones miller davis wilson anderson taylor moore jackson white harris clark lewis
robinson walker young allen king wright hill green adams baker nelson carter mitchell roberts turner phillips campbell
parker evans edwards collins stewart morris murphy cook rogers morgan cooper peterson bailey reed kelly howard cox
ward richardson watson brooks wood james bennett gray hughes price sanders myers long ross foster oz gupta sanjay mehmet
trump biden obama clinton bush kennedy lincoln musk gates buffett bezos zuckerberg jobs oprah winfrey kardashian
kidman aniston brady gisele cruise hanks clooney pitt jolie depp roberts swift beyonce rihanna madonna
""".split())
_TITLES = frozenset("dr doctor mr mrs ms miss sir professor prof saint st uncle aunt grandma grandpa mom dad".split())

# Palavras antes do nome que indicam produto. Pesos maiores para os sinais mais seguros.
_BEFORE = [
    (re.compile(r"(?:called|named|introducing|chamado|chamada|llamado|llamada)$"), 3),
    (re.compile(r"(?:bottles?|jars?|pots?|packs?|kits?|capsules?|doses?|supply|scoops?|frascos?|potes?) (?:of|de|do|del)$"), 3),
    (re.compile(r"(?:take|takes|taking|took|try|tried|trying|order|ordered|ordering|buy|bought|using|used|started|start|get|got|secure|claim|recommend)$"), 2),
    (re.compile(r"(?:with|about|of|on)$"), .5),
]
_PERSON_AFTER = re.compile(r"^(?:said|says|told|tells|asked|asks|explained|smiled|laughed|looked|whispered|replied|cried|shouted|nodded|sighed|answered|wrote|texted|called|went|came|walked|sat|stood|knew|thought|felt|wanted|turned)\b")
_AFTER = [
    (re.compile(r"^(?:works?|worked|working|contains?|helps?|helped|supports?|formula|supplement|proved|delivers?|reviews?|bottles?|users?|customers?|gummies|capsules?|drops|powder|kit)\b"), 2),
    (re.compile(r"^(?:is|was|has|can|will|does|did|isn'?t|doesn'?t)\b"), .5),
]


def _plain(value):
    value = unicodedata.normalize('NFKD', str(value))
    return ''.join(c for c in value if not unicodedata.combining(c))


def _clean(token):
    return re.sub(r"^[^\w]+|[^\w']+$", '', _plain(token))


def _base(token):
    """Remove o possessivo: Tom's → Tom."""
    return re.sub(r"['’]s$", '', token, flags=re.I)


def _blocked(word):
    low = compact(word)
    return (not low or low in _DEMONYMS or low in _PLACES or low in _PEOPLE or low in _TITLES
            or is_common_speech_word(low) or len(low) < 3 or not low.isalpha())


def _sound(value):
    """Chave sonora simples: Gelagen/Jellagen, Peak/Peek, Kwik/Quick."""
    value = re.sub(r'([a-z])\1+', r'\1', value)
    for a, b in (('ph', 'f'), ('ck', 'k'), ('qu', 'k'), ('ee', 'i'), ('ea', 'i'), ('ie', 'i'), ('y', 'i'), ('j', 'g'),
                 ('c', 'k'), ('z', 's'), ('x', 'ks'), ('w', 'v')):
        value = value.replace(a, b)
    return value


def _similar(a, b):
    if a == b or (min(len(a), len(b)) >= 5 and _sound(a) == _sound(b)):
        return True
    if min(len(a), len(b)) < 5:
        return False
    if a in b or b in a:
        return min(len(a), len(b)) >= .75 * max(len(a), len(b))
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= .82


def review_variants(words, names):
    """Sugere grafias parecidas para revisão, sem promovê-las a nomes confirmados."""
    anchors = {compact(name) for name in names if len(name.split()) == 1 and len(compact(name)) >= 6}
    if not anchors:
        return []
    spellings = defaultdict(Counter)
    signals = Counter()
    for i, word in enumerate(words):
        spelling = _base(_clean(word.get('text', '')))
        key = compact(spelling)
        if len(key) < 5 or key in anchors or _blocked(spelling):
            continue
        if not any(key[:2] == anchor[:2] for anchor in anchors):
            continue
        before = ' '.join(compact(words[j].get('text', '')) for j in range(max(0, i - 2), i))
        after = compact(words[i + 1].get('text', '')) if i + 1 < len(words) else ''
        strong = any(weight >= 2 and rx.search(before) for rx, weight in _BEFORE)
        strong |= any(weight >= 2 and rx.search(after) for rx, weight in _AFTER)
        if spelling[:1].isupper() or strong:
            spellings[key][spelling] += 1
            signals[key] += strong

    def similarity(key, terms):
        return max(SequenceMatcher(None, _sound(key), _sound(term), autojunk=False).ratio() for term in terms)

    close = {key for key in spellings if similarity(key, anchors) >= .78}
    supported = anchors | {key for key in close if spellings[key].total() >= 2 or signals[key]}
    return [spellings[key].most_common(1)[0][0] for key in spellings
            if (key in close and (spellings[key].total() >= 2 or signals[key]))
            or ((spellings[key].total() >= 2 or signals[key]) and similarity(key, supported) >= .69)]


def rank(words, *, limit=6):
    """Lista de candidatos [{nome, mencoes, contexto, maiusculas, motivo}], do mais provável ao menos.

    `words` são dicionários com 'text' (e opcionalmente 'start' e 'speaker')."""
    tokens = [str(w.get('text', '')) for w in words]
    clean = [_clean(t) for t in tokens]
    bases = [_base(t) for t in clean]
    keys = [compact(b) for b in bases]
    full = [compact(c) for c in clean]  # mantém o possessivo dentro de nomes como "Nature's Best"
    contraction = [is_common_speech_word(c) for c in clean]
    ends_sentence = [bool(re.search(r"[.?!][\"')\]]*$", t)) for t in tokens]
    possessive = [bool(re.search(r"['’]s$", t, re.I)) for t in clean]

    # 1. Candidatos: 1 a 3 palavras seguidas com maiúscula, fora do começo da frase.
    seen = Counter()
    spelled = defaultdict(Counter)
    for i in range(len(tokens)):
        if not bases[i] or not bases[i][:1].isupper():
            continue
        if i == 0 or ends_sentence[i - 1]:
            continue
        if keys[i - 1] in _TITLES:
            continue
        for size in (1, 2, 3):
            j = i + size
            if j > len(tokens):
                break
            parts = clean[i:j - 1] + [bases[j - 1]]
            if any(not p[:1].isupper() for p in parts):
                break
            if any(re.search(r"[.,;:?!]$", tokens[k]) for k in range(i, j - 1)):
                break
            if any(contraction[k] for k in range(i, j)):
                break
            if any(possessive[k] for k in range(i, j - 1)) and size > 2:
                break
            if _blocked(bases[i]) or (size > 1 and _blocked(parts[-1])):
                continue
            key = ''.join(full[i:j - 1]) + keys[j - 1]
            if len(key) < 4:
                continue
            seen[key] += 1
            spelled[key][' '.join(parts)] += 1
    # CamelCase sozinho também é forte (NervaLive, SodaBoost).
    for i, b in enumerate(bases):
        if re.search(r"[a-z][A-Z]", b) and not _blocked(b):
            seen[keys[i]] += 0  # garante a presença; a contagem vem da varredura geral
            spelled[keys[i]][b] += 1

    # 2. Agrupa grafias parecidas (Nerve Alive / NervaLive / Nerva Live).
    groups = []
    for key, count in sorted(seen.items(), key=lambda kv: (-kv[1], -len(kv[0]))):
        for g in groups:
            if _similar(key, g['key']):
                g['keys'].add(key)
                g['spelled'].update(spelled[key])
                break
        else:
            groups.append({'key': key, 'keys': {key}, 'spelled': Counter(spelled[key])})

    groups = [g for g in groups if not is_drug(g['key'])]

    # 3. Conta todas as ocorrências (qualquer capitalização) e o contexto de produto.
    lead = [' '.join(keys[max(0, i - 2):i]) for i in range(len(tokens))]
    result = []
    for g in groups:
        size = max(len(s.split()) for s in g['spelled'])
        total = capital = context = poss = person = 0
        first = None
        i = 0
        while i < len(tokens):
            hit = 0
            for n in range(min(size + 1, 3), 0, -1):
                if i + n <= len(tokens) and ''.join(full[i:i + n - 1]) + keys[i + n - 1] in g['keys']:
                    hit = n
                    break
            if not hit:
                i += 1
                continue
            total += 1
            first = i if first is None else first
            if all(bases[k][:1].isupper() for k in range(i, i + hit)):
                capital += 1
            if possessive[i + hit - 1]:
                poss += 1
            before = lead[i]
            score = max((w for rx, w in _BEFORE if rx.search(before)), default=0)
            after = ' '.join(keys[i + hit:i + hit + 1])
            if not ends_sentence[i + hit - 1]:
                score = max(score, max((w for rx, w in _AFTER if rx.search(after)), default=0))
            context += score
            if not ends_sentence[i + hit - 1] and _PERSON_AFTER.search(after):
                person += 1
            i += hit
        if total < 3:
            continue
        cap_ratio = capital / total
        if cap_ratio < .6:
            continue  # palavra comum que às vezes começa com maiúscula ("Pain")
        poss_ratio = poss / total
        name = g['spelled'].most_common(1)[0][0]
        multi = len(name.split()) > 1 or bool(re.search(r"[a-z][A-Z]", name))
        density = context / total
        # O contexto pesa mais que a repetição: personagens da história repetem muito, mas sem "bottles of" ou "taking".
        score = 3 * context + total * (.3 + min(density, 1)) * (1.3 if multi else 1)
        if poss_ratio > .35:
            score *= .4  # "Tom's boat": nome de pessoa
        if person and person / total >= .05:
            score *= max(.2, 1 - 4 * person / total)  # "Jenna said", "Monica looked"
        result.append({'nome': name, 'mencoes': total, 'contexto': round(context, 1), 'maiusculas': round(cap_ratio, 2),
                       'possessivo': round(poss_ratio, 2), 'pessoa': person, 'pontuacao': round(score, 1), 'chaves': sorted(g['keys']),
                       'grafias': [s for s, _ in g['spelled'].most_common() if s != name][:6], 'primeira': first})

    # 4. Um nome curto contido num nome maior e frequente cede lugar ("Honey Boost" → "Soda Honey Boost").
    result.sort(key=lambda r: -r['pontuacao'])
    kept = []
    for r in result:
        bigger = next((k for k in kept if any(c in kc and len(kc) > len(c) for c in r['chaves'] for kc in k['chaves'])
                       and k['mencoes'] >= .5 * r['mencoes']), None)
        if bigger:
            continue
        smaller = [k for k in kept if any(kc in c and len(c) > len(kc) for c in r['chaves'] for kc in k['chaves'])
                   and r['mencoes'] >= .5 * k['mencoes']]
        for k in smaller:
            kept.remove(k)
            r['pontuacao'] = max(r['pontuacao'], k['pontuacao'])
        kept.append(r)
    kept.sort(key=lambda r: -r['pontuacao'])
    # Marca escrita em minúsculas pela transcrição ("a product called breath zen"): só com contexto repetido.
    from .mencoes import contextual_names
    groups, current = [], []
    for k, w in enumerate(words):
        current.append(w)
        if ends_sentence[k]:
            groups.append(current); current = []
    if current:
        groups.append(current)
    for name, count in contextual_names(groups):
        key = compact(name)
        existing = next((r for r in kept if any(_similar(key, c) for c in r['chaves'])), None)
        if existing:
            existing['contexto'] = max(existing['contexto'], count)
            continue
        kept.append({'nome': name.title(), 'mencoes': count, 'contexto': count, 'maiusculas': 0, 'possessivo': 0, 'pessoa': 0,
                     'pontuacao': 3 * count, 'chaves': [key], 'grafias': [], 'primeira': None, 'somente_contexto': True})
    kept.sort(key=lambda r: -r['pontuacao'])
    return kept[:limit]


def needs_confirmation(ranked):
    """Pede confirmação quando o primeiro não se destaca ou quase não aparece em contexto de produto."""
    if not ranked:
        return True
    top = ranked[0]
    if top.get('somente_contexto'):
        return True
    second = ranked[1]['pontuacao'] if len(ranked) > 1 else 0
    return top['contexto'] < 2 or top['pontuacao'] < 1.5 * second
