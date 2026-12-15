"""Registro local das decisões do editor nas trocas de forma e de valores.

Cada linha é um exemplo marcado: o que o app sugeriu, o que o editor aprovou e o papel
de cada forma. Fica só neste computador; serve de exemplo para o Gemini, de prova de
acerto e de base para o classificador local.
"""
import json
import os
import re
import threading
import time
from pathlib import Path

LOCK = threading.Lock()
LIMIT = 8 * 1024 * 1024
KINDS = {'forma_corrigida', 'forma_aceita', 'oferta_corrigida', 'oferta_aceita', 'forma_do_video',
         'coerencia_ignorada', 'coerencia_restaurada', 'papel_corrigido'}


def root():
    custom = os.environ.get('RIPAGEM_APRENDIZADO')
    if custom:
        return Path(custom)
    from . import ml_core as M
    return M.WS / 'aprendizado'


def path():
    return root() / 'correcoes.jsonl'


def record(out, kind, data):
    """Acrescenta um exemplo. Falha ao gravar nunca interrompe o trabalho do editor."""
    if kind not in KINDS:
        raise ValueError('Tipo de registro desconhecido.')
    entry = {**data, 'tipo': kind, 'quando': time.strftime('%Y-%m-%dT%H:%M:%S'), 'projeto': Path(out).name if out else ''}
    try:
        with LOCK:
            file = path()
            file.parent.mkdir(parents=True, exist_ok=True)
            if file.exists() and file.stat().st_size > LIMIT:
                file.replace(file.with_name('correcoes-anterior.jsonl'))
            with file.open('a', encoding='utf-8') as fp:
                fp.write(json.dumps(entry, ensure_ascii=False) + '\n')
    except OSError:
        return None
    return entry


def events(kinds=None):
    file = path()
    if not file.exists():
        return []
    rows = []
    for line in file.read_text(encoding='utf-8').splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if kinds is None or row.get('tipo') in kinds:
            rows.append(row)
    return rows


def tokens(text):
    return set(re.findall(r'\w+', str(text).casefold()))


def similar(text, kinds, k=3, where=None):
    """Exemplos mais parecidos (sobreposição de palavras), do mais recente para o mais antigo no empate."""
    base = tokens(text)
    if not base:
        return []
    scored = []
    for index, row in enumerate(events(kinds)):
        if where and not where(row):
            continue
        other = tokens(row.get('original', ''))
        if not other:
            continue
        score = len(base & other) / len(base | other)
        if score > 0:
            scored.append((score, index, row))
    scored.sort(key=lambda item: (-item[0], -item[1]))
    seen, result = set(), []
    for _, _, row in scored:
        key = (row.get('original'), row.get('final'))
        if key not in seen:
            seen.add(key)
            result.append(row)
        if len(result) == k:
            break
    return result


def form_row(out, row, form):
    """Registra a decisão sobre uma frase de forma: aceita como sugerida ou corrigida."""
    from . import papeis as P
    final, suggested = row['novo'], row.get('base_novo', row['original'])
    kind = 'forma_aceita' if final.strip() == suggested.strip() else 'forma_corrigida'
    return record(out, kind, {
        'original': row['original'], 'sugerido': suggested, 'final': final,
        'origem_forma': form.get('origem'), 'destino_forma': form.get('destino'),
        'papeis_original': [{'forma': m['forma'], 'papel': m['papel']} for m in P.analyze(row['original'])],
        'papeis_final': [{'forma': m['forma'], 'papel': m['papel']} for m in P.analyze(final)],
        'avisos': row.get('forma_avisos', [])})


def offer_row(out, row):
    final, suggested = row['novo'], row.get('base_novo', row['original'])
    kind = 'oferta_aceita' if final.strip() == suggested.strip() else 'oferta_corrigida'
    return record(out, kind, {'original': row['original'], 'sugerido': suggested, 'final': final})


def summary():
    """Quantas sugestões o editor precisou corrigir: a meta é este número cair."""
    rows = events()
    result = {}
    for area in ('forma', 'oferta'):
        accepted = sum(r['tipo'] == area + '_aceita' for r in rows)
        fixed = sum(r['tipo'] == area + '_corrigida' for r in rows)
        total = accepted + fixed
        result[area] = {'aceitas': accepted, 'corrigidas': fixed, 'taxa_correcao': round(fixed / total, 3) if total else None}
    result['formas_confirmadas'] = sum(r['tipo'] == 'forma_do_video' for r in rows)
    result['exemplos'] = len(rows)
    return result
