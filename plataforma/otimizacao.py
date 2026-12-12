"""Otimização de valores dos kits: o mesmo fluxo da troca, partindo da VSL finalizada.

O modo é exclusivo: somente preços e quantidades dos kits entram na lista.
Nomes de produto preenchidos na entrega não alteram este escopo.
"""
import json
from pathlib import Path

from . import trocas as T


def path(out): return Path(out) / 'otimizacao.json'


def settings(out):
    file = path(out)
    return json.loads(file.read_text()) if file.exists() else {}


def active(out): return settings(out).get('ativo', False)


def price_start(out):
    """Limite em milissegundos na linha do tempo da VSL original."""
    config = settings(out)
    return config.get('inicio_precos_ms') if config.get('ativo') else None


def price_words(raw, start=None):
    from .mencoes import transcript_words
    words = transcript_words(raw)
    return words if start is None else [word for word in words if word['start'] >= start]


def same_product(out):
    """Sem produto novo (ou igual ao atual): a otimização só muda valores."""
    for file in Path(out).glob('frases_*.json'):
        data = json.loads(file.read_text())
        new = str(data.get('produto_novo') or '').strip().casefold()
        if new and new != str(data.get('produto', '')).strip().casefold():
            return False
    return True


def state(out, body=None):
    if body and 'ativar' in body:
        # Só true/false: um valor qualquer não pode ligar a otimização e refazer a lista só com preços.
        if not isinstance(body['ativar'], bool):
            raise ValueError('Escolha ligar ou desligar a otimização.')
        if body['ativar']:
            T.write(path(out), {**settings(out), 'ativo': True})
        elif path(out).exists():
            path(out).unlink()
    config = settings(out)
    on = config.get('ativo', False)
    return {'ativo': on, 'somente_valores': on, 'inicio_precos_ms': config.get('inicio_precos_ms') if on else None,
            'precos_preparados': (Path(out) / 'precos_TROCA.json').exists(), **(task(out) if on else {})}


def prepare(out, product, *, start=None):
    """Store scope and metadata without detecting or cutting product-name mentions."""
    state(out, {'ativar': True})
    if start is not None:
        T.write(path(out), {'ativo': True, 'inicio_precos_ms': start})
        from . import visuais as V
        V.write(out, {**V.load(out), 'sem_takes': True})
    T.write(Path(out)/'frases_OTIMIZACAO.json', {
        'produto': product, 'produto_novo': product, 'produto_aliases': '',
        'frases': [], 'resumo': ('Preços da segunda metade. Informe os valores novos em Falas.' if start is not None
                               else 'Somente preços e kits. Informe os valores novos na etapa Falas.')})


def task(out):
    """Task do squad guardada com a otimização (texto, resultado e erro da adaptação automática)."""
    if not path(out).exists():
        return {}
    data = json.loads(path(out).read_text())
    return {k: data[k] for k in ('tarefa', 'adaptado', 'erro_tarefa') if k in data}


def adapt_task(out, text):
    """Depois da transcrição: lê a task, monta a lista e já adapta os preços dos kits, sem gerar vozes."""
    from . import ofertas as O, valores as VAL
    text = str(text or '').strip()[:6000]
    data = json.loads(path(out).read_text()) if path(out).exists() else {'ativo': True}
    data.update(tarefa=text, adaptado=False)
    data.pop('erro_tarefa', None)
    T.write(path(out), data)
    if not text:
        return data
    try:
        if not T.plan_path(out).exists():
            meta = json.loads((Path(out) / 'frases_OTIMIZACAO.json').read_text())
            T.build(out, meta['produto'], True, only_prices=True)
        O.apply(out, O.preview(out, {'demanda': text}, VAL.RX_PRICE, VAL.price_key))
        data['adaptado'] = True
    except (ValueError, KeyError, OSError) as error:
        data['erro_tarefa'] = str(error)
    T.write(path(out), data)
    return data
