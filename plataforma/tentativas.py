"""Recomeços da mesma VSL: a lista mostra só a tentativa atual e guarda as anteriores dentro dela.

Recomeçar cria uma demanda nova (nada do trabalho antigo é apagado), e a lista enchia de cópias da mesma VSL.
A tentativa nova guarda de qual saiu (`tentativa_de`); as criadas antes disso são reconhecidas pelo nome.
Cópias pedidas pelo editor (“Duplicar”) são trabalhos separados e continuam soltas.
"""
SUFFIX = ' · Novo início'
RUNNING = ('transcrevendo', 'baixando', 'preparando', 'processando')


def base_title(title):
    title = str(title or '')
    while title.endswith(SUFFIX):
        title = title[:-len(SUFFIX)]
    return title


def roots(demands):
    """Demanda → primeira tentativa da mesma VSL."""
    first = {}  # (nome, produto novo) → demandas com esse nome sem o sufixo
    for did, d in demands.items():
        if d.get('titulo') and base_title(d['titulo']) == d['titulo']:
            first.setdefault((d['titulo'], d.get('produto_novo') or ''), []).append(did)
    found = {}

    def root(did, seen=()):
        if did in found:
            return found[did]
        d = demands[did]
        parent = d.get('tentativa_de')
        if parent in demands and parent != did and parent not in seen:
            return root(parent, (*seen, did))
        title = d.get('titulo') or ''
        if base_title(title) != title:
            # Só junta pelo nome quando há uma única VSL possível e ela veio antes.
            same = [x for x in first.get((base_title(title), d.get('produto_novo') or ''), [])
                    if str(demands[x].get('criado') or '') <= str(d.get('criado') or '')]
            if len(same) == 1:
                return same[0]
        return did
    for did in demands:
        found[did] = root(did)
    return found


def newer_exists(did, demands, root=None):
    """Esta demanda já foi recomeçada? Então o app não a inicia sozinho de novo."""
    root = roots(demands) if root is None else root
    mine = str(demands[did].get('criado') or '')
    return any(root[x] == root[did] and x != did and not demands[x].get('arquivada') and str(demands[x].get('criado') or '') > mine for x in demands)


def group(cards, demands):
    """Marca nos cartões a tentativa atual (com as anteriores) e as que ficam recolhidas nela."""
    root = roots(demands)
    groups = {}
    for card in cards:
        if card['id'] in root and not card.get('arquivada') and card['status'] != 'concluida':
            groups.setdefault(root[card['id']], []).append(card)
    created = lambda card: str((demands.get(card['id']) or {}).get('criado') or '')
    for first, members in groups.items():
        members.sort(key=lambda c: (c['status'] in RUNNING, created(c)), reverse=True)
        current, older = members[0], [c for c in members[1:] if c['status'] not in RUNNING]
        if base_title(current.get('titulo')) == current.get('titulo') and not older:
            continue
        current['titulo'] = base_title(current.get('titulo'))
        current['tentativa'] = sum(1 for did in root if root[did] == first and str(demands[did].get('criado') or '') <= created(current))
        current['anteriores'] = [{k: c.get(k) for k in ('id', 'criado', 'status', 'mensagem', 'progresso')} for c in older]
        for card in older:
            card['anterior_de'] = current['id']
        # O recomeço não traz o prazo da task: vale o da VSL original enquanto ela estiver na lista.
        source = demands.get(first) or {}
        if not current.get('prazo') and source.get('prazo') and not source.get('arquivada'):
            current['prazo'] = source['prazo']
    return cards
