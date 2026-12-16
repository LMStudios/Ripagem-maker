"""Conferência automática de cada fala gerada, sem nenhuma tela.

Depois de gerar a voz, o app transcreve a fala nova no computador e compara com o texto aprovado
só no que costuma dar erro na revisão: números (preços e quantidades), a moeda e o nome do produto
novo. Se divergir, a esteira gera a fala de novo uma vez. Se divergir de novo, a fala entra na fila
de "Ouça esta fala" com o motivo. Qualquer falha da transcrição local deixa a fala como está.
"""
import platform
import re
from collections import Counter
from pathlib import Path

from . import trocas as T
from .mencoes import compact, names, spans
from .valores import ONES, TENS, spoken_number

VERSION = 'conferencia-falas-2'
_TOKENS = sorted([*ONES, *TENS, 'hundred', 'thousand'], key=len, reverse=True)
_SPOKEN = re.compile(r'\b(?:' + '|'.join(_TOKENS) + r')(?:(?:[ -]+and)?[ -]+(?:' + '|'.join(_TOKENS) + r'))*\b', re.I)
_DIGITS = re.compile(r'(?<![\w.,])\d{1,3}(?:,\d{3})+(?![\d])|(?<![\w.,])\d+')
# Moedas que a fala aprovada não cita e que o serviço de voz pode inventar ("294 AUD").
_FOREIGN = re.compile(r'\b(?:australian|aussie|aud|canadian|cad|pounds?|sterling|gbp|euros?|eur|pesos?|rupees?|yen|nzd|new zealand)\b', re.I)


def numbers(text):
    """Inteiros citados no texto, em algarismos ou por extenso (centavos contam à parte)."""
    text = str(text)
    found = Counter()
    for match in _DIGITS.finditer(text):
        found[int(match.group(0).replace(',', ''))] += 1
    for match in _SPOKEN.finditer(re.sub(r'\d', ' ', text)):
        phrase = match.group(0)
        if re.fullmatch(r'(?:a|one)', phrase.strip(), re.I):
            continue  # "one of the best", "a bottle": não é número do texto aprovado
        try:
            found[int(spoken_number(phrase))] += 1
        except ValueError:
            pass
    return found


def compare(expected, heard, product=''):
    """Motivos de divergência entre o texto aprovado e o que se ouve na fala gerada."""
    problems = []
    want, got = numbers(expected), numbers(heard)
    # "one" solto some da contagem acima; o resto precisa aparecer pelo menos tantas vezes quanto no texto.
    missing = sorted(n for n, count in want.items() if n > 1 and got[n] < count)
    if missing:
        problems.append({'tipo': 'numero_divergente',
                         'texto': 'Número diferente do texto: esperado ' + ', '.join(map(str, missing)) + '. Ouça o valor na fala.'})
    foreign = {m.group(0).lower() for m in _FOREIGN.finditer(str(heard))} - {m.group(0).lower() for m in _FOREIGN.finditer(str(expected))}
    if foreign:
        problems.append({'tipo': 'moeda_divergente', 'texto': 'A fala cita outra moeda (' + ', '.join(sorted(foreign)) + '). Ouça o preço.'})
    terms = names(product) if product else []
    if terms and spans(str(expected).split(), terms, approximate=False):
        if not sounds_like(heard, product):
            problems.append({'tipo': 'nome_divergente', 'texto': f'Não reconheci "{product}" na fala gerada. Ouça a pronúncia do produto.'})
    return problems


def sounds_like(heard, product):
    """Nome inventado sai torto na transcrição ("Glycowise" → "Glycal wise"): basta lembrar o nome."""
    from difflib import SequenceMatcher
    tokens = [compact(t) for t in str(heard).split()]
    tokens = [t for t in tokens if t]
    target = compact(product)
    if not target:
        return True
    from .editorial import split_name
    parts = split_name(product)
    if parts:
        # "EREGUMMY": o final conhecido precisa ser ouvido ("Origami" e "eRegime" não servem) e o começo,
        # que a transcrição escreve de vários jeitos ("Airy", "Eerie"), precisa ter as mesmas consoantes.
        stem, ending = (compact(p) for p in parts)
        endings = {ending, 'gummy', 'gummies', 'gummi'} if ending.startswith('gumm') else {ending}
        consonants = lambda word: re.sub(r'(.)\1+', r'\1', re.sub(r'[aeiouy]', '', word))
        vowel = lambda word: word[:1] in 'aeiou'
        for i, token in enumerate(tokens):
            for end in endings:
                if token.endswith(end):
                    start = token[:-len(end)] or (tokens[i - 1] if i else '')
                    if start and consonants(start) == consonants(stem) and vowel(start) == vowel(stem):
                        return True
        return False
    if spans(str(heard).split(), names(product)):
        return True
    for size in (1, 2, 3):
        for i in range(len(tokens) - size + 1):
            candidate = ''.join(tokens[i:i + size])
            if candidate[:2] == target[:2] and SequenceMatcher(None, candidate, target).ratio() >= .7:
                return True
    return False


def duration_problem(row):
    """Fala bem menor que o espaço: o resto vira silêncio na montagem. Vale sem transcrever."""
    audio = row.get('audio') or {}
    spoken, target = audio.get('duracao_s') or 0, audio.get('alvo_s') or 0
    if not spoken or target - spoken < 1 or spoken >= target * .5:
        return None
    return {'tipo': 'fala_curta', 'texto': f'A fala nova tem {spoken:.1f} s para um trecho de {target:.1f} s: o resto ficaria em silêncio. '
                                           'Confira se o texto está completo.'}


def needs_check(row, product=''):
    text = str(row.get('novo', ''))
    return bool(numbers(text) or (product and spans(text.split(), names(product), approximate=False)))


def _engine():
    return 'mlx' if platform.system() == 'Darwin' and platform.machine() == 'arm64' else 'fw'


def _heard(job, path, language='auto'):
    from . import validacao as V
    data = V.transcribe(job, path, {'motor': _engine(), 'idioma': language})
    return ' '.join(str(w.get('w', w.get('text', ''))) for w in data.get('words', []))


def check(job, out, rows=None, transcribe=None):
    """Confere as falas aprovadas com áudio ainda não aprovado. Retorna {id: [problemas]} das que divergem.

    O resultado fica gravado no próprio áudio (por arquivo encaixado): retomar não transcreve de novo.
    """
    out = Path(out)
    transcribe = transcribe or _heard
    plan = T.load(out)
    product = str(plan.get('produto_novo') or '').strip()
    wanted = set(rows) if rows is not None else None
    results = {}
    for row in T.approved(plan):
        audio = row.get('audio') or {}
        if wanted is not None and row['id'] not in wanted:
            continue
        if not audio.get('fit') or audio.get('aprovado'):
            continue
        short = duration_problem(row)
        if short:
            results[row['id']] = [short]
        if not needs_check(row, product):
            continue
        stamp = [VERSION, audio['fit'], audio.get('texto_hash')]
        previous = audio.get('conferencia') or {}
        if previous.get('assinatura') == stamp:
            if previous.get('problemas'):
                results[row['id']] = results.get(row['id'], []) + previous['problemas']
            continue
        try:
            job.step = 'Conferindo a fala gerada com o texto aprovado'
            from .fala_texto import language
            heard = transcribe(job, out / audio['fit'], 'en' if language(row['novo']) == 'en' else 'auto')
        except Exception:
            continue  # sem transcrição local, nada muda: a revisão humana continua valendo
        problems = compare(row['novo'], heard, product)
        with T.LOCK:
            current = T.load(out)
            latest = next((r for r in current['itens'] if r['id'] == row['id']), None)
            if not latest or (latest.get('audio') or {}).get('fit') != audio['fit']:
                continue
            latest['audio']['conferencia'] = {'assinatura': stamp, 'ouvido': heard[:500], 'problemas': problems}
            T.write(T.plan_path(out), current)
        if problems:
            results[row['id']] = results.get(row['id'], []) + problems
    return results


def flag(out, problems):
    """Leva as divergências para a fila "Ouça esta fala" da esteira (alertas do áudio)."""
    if not problems:
        return
    with T.LOCK:
        plan = T.load(out)
        for row in plan['itens']:
            if row['id'] in problems and (row.get('audio') or {}).get('fit'):
                analysis = row['audio'].setdefault('analise', {})
                known = {a.get('tipo') for a in analysis.get('alertas', []) if isinstance(a, dict)}
                analysis['alertas'] = analysis.get('alertas', []) + [p for p in problems[row['id']] if p['tipo'] not in known]
        T.write(T.plan_path(out), plan)
