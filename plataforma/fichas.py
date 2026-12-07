"""Ficha do produto: forma, modo de uso confirmado, vantagens e preço cheio, por nome.

Fica neste computador e preenche a próxima demanda do mesmo produto.
"""
import json
import os
import re
import time
import unicodedata
from pathlib import Path

from . import formas as F

FIELDS = ('forma', 'uso_novo', 'descricao_nova', 'vantagens', 'via_uso', 'preco_cheio', 'dias_por_frasco')


def root():
    custom = os.environ.get('RIPAGEM_FICHAS')
    if custom:
        return Path(custom)
    from . import ml_core as M
    return M.WS / 'fichas'


def key(name):
    text = unicodedata.normalize('NFKD', str(name or '')).encode('ascii', 'ignore').decode().casefold()
    return re.sub(r'[^a-z0-9]+', '-', text).strip('-')[:80]


def get(name):
    slug = key(name)
    file = root() / (slug + '.json')
    return json.loads(file.read_text(encoding='utf-8')) if slug and file.exists() else None


def save(name, data):
    slug = key(name)
    if not slug:
        return None
    current = get(name) or {'produto': str(name).strip()}
    for field in FIELDS:
        value = data.get(field)
        if value in (None, '', []):
            continue
        if field == 'forma' and value not in F.FORMS:
            raise ValueError('Forma do produto inválida na ficha.')
        if field == 'vantagens':
            value = [str(v).strip()[:500] for v in value if str(v).strip()][:20]
        elif isinstance(value, str):
            value = value.strip()[:2000]
        current[field] = value
    current['atualizado'] = time.strftime('%Y-%m-%dT%H:%M:%S')
    folder = root()
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / (slug + '.tmp')
    tmp.write_text(json.dumps(current, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(folder / (slug + '.json'))
    return current


def from_form(name, form):
    """Guarda na ficha o que o editor confirmou na troca de forma."""
    if not form or not form.get('ativo'):
        return None
    return save(name, {'forma': form['destino'], **{k: form.get(k) for k in ('uso_novo', 'descricao_nova', 'vantagens', 'via_uso')}})
