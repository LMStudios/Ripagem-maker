"""Forma do produto no vídeo: escolhida no início e conferida com a transcrição."""
import json
from pathlib import Path

from . import formas as F, papeis as P, trocas as T


def path(out):
    return Path(out) / 'trocas' / 'forma_video.json'


def load(out):
    file = path(out)
    return json.loads(file.read_text()) if file.exists() else {}


def detect(out):
    from . import falas_visuais as FV
    from .mencoes import transcript_words
    file = Path(out) / 'transcricao_bruta.json'
    if not file.exists():
        return None
    words = transcript_words(json.loads(file.read_text()))
    return P.detect([' '.join(w['text'] for w in group) for group in FV.sentences(words)])


ALIKE = {'dropper', 'liquid'}  # gotas e líquido se usam do mesmo jeito na fala


def different(out, target):
    """Forma que a VSL vende, quando não é a do produto novo e a transcrição mostra isso com segurança; senão ''."""
    if target not in F.FORMS:
        return ''
    found = detect(out) or {}
    form = found.get('forma')
    if not form or found.get('confianca') not in ('alta', 'media') or form == target or {form, target} == ALIKE:
        return ''
    return form


def state(out):
    saved = load(out)
    found = detect(out)
    result = {'escolha': saved, 'detectado': found, 'alerta': None}
    chosen = saved.get('original')
    if found and found['forma'] and chosen and chosen != found['forma'] and found['confianca'] in ('alta', 'media'):
        result['alerta'] = (f"Você indicou {F.FORMS[chosen]['pt'][0]}, mas o vídeo apresenta o produto como "
                            f"{F.FORMS[found['forma']]['pt'][0]}. Confira antes de seguir.")
    target = saved.get('novo') or chosen
    if found and target and target in found['criticadas']:
        n = found['contagem'][target]['rival']
        result['aviso_criticas'] = (f"Este vídeo critica {F.FORMS[target]['pt'][1]} em {n} trecho(s). "
                                    'Como é a forma do produto, essas frases vão trocar a forma criticada ou ficar para revisão.')
    return result


def choose(out, body):
    original, new = str(body.get('original') or ''), str(body.get('novo') or body.get('original') or '')
    if original not in F.FORMS or new not in F.FORMS:
        raise ValueError('Escolha a forma do produto no vídeo e a forma do produto novo.')
    with T.LOCK:
        T.write(path(out), {'original': original, 'novo': new})
    found = detect(out)
    if found and found['forma']:
        from . import aprendizado as A
        A.record(out, 'forma_do_video', {'detectada': found['forma'], 'confianca': found['confianca'], 'confirmada': original})
    return state(out)


def product(out):
    """Forma atual do produto, para a checagem final mesmo sem troca de forma."""
    saved = load(out)
    return saved.get('novo') or saved.get('original')
