"""Otimização de valores dos kits: o mesmo fluxo da troca, partindo da VSL finalizada.

O modo é exclusivo: somente preços e quantidades dos kits entram na lista.
Nomes de produto preenchidos na entrega não alteram este escopo.
"""
import json
from pathlib import Path

from . import trocas as T


def path(out): return Path(out) / 'otimizacao.json'


def active(out): return path(out).exists() and json.loads(path(out).read_text()).get('ativo', False)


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
            # Religar preserva a task e o resultado da adaptação já guardados.
            saved = json.loads(path(out).read_text()) if path(out).exists() else {}
            T.write(path(out), {**saved, 'ativo': True})
        elif path(out).exists():
            path(out).unlink()
    on = active(out)
    return {'ativo': on, 'somente_valores': on, 'precos_preparados': (Path(out) / 'precos_TROCA.json').exists(), **(task(out) if on else {})}


def prepare(out, product):
    """Store scope and metadata without detecting or cutting product-name mentions."""
    state(out, {'ativar': True})
    T.write(Path(out)/'frases_OTIMIZACAO.json', {
        'produto': product, 'produto_novo': product, 'produto_aliases': '',
        'frases': [], 'resumo': 'Somente preços e kits. Informe os valores novos na etapa Falas.'})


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
