"""Ficha do produto: o que a equipe já confirmou sobre um produto, para nunca perguntar de novo.

Guarda forma, modo de uso, vantagens, preço cheio, dias por frasco, grafias do nome ouvidas na transcrição
e o nome da pasta de takes. Fica neste computador e, com a conta da equipe, no banco da equipe: a ficha
salva por um editor vale para todos. Cada campo carrega a hora em que mudou e, ao juntar as duas cópias,
vence a mais nova campo a campo. Sem conta ou sem rede, nada para: a cópia local continua valendo.
"""
import json
import os
import re
import threading
import time
import unicodedata
from pathlib import Path

from . import formas as F
from .mencoes import is_drug

FIELDS = ('forma', 'uso_novo', 'descricao_nova', 'vantagens', 'via_uso', 'preco_cheio', 'dias_por_frasco',
          'grafias', 'pasta_takes', 'adaptacoes_uso')
LISTS = {'vantagens': 20, 'grafias': 30}
MAX_TEXT = 2000
SYNC_EVERY_S = 120
_LOCK = threading.RLock()
_SYNCED = {}
_RUNNING = set()


def root():
    custom = os.environ.get('RIPAGEM_FICHAS')
    if custom:
        return Path(custom)
    from . import ml_core as M
    return M.WS / 'fichas'


def key(name):
    text = unicodedata.normalize('NFKD', str(name or '')).encode('ascii', 'ignore').decode().casefold()
    return re.sub(r'[^a-z0-9]+', '-', text).strip('-')[:80].strip('-')


def _now():
    return time.strftime('%Y-%m-%dT%H:%M:%S')


def _adaptations(values):
    """Memória limitada por produto, incluindo só dados necessários para reaproveitar a edição."""
    if not isinstance(values, list):
        return None
    seen, result = set(), []
    budget = 12_000
    for row in values:
        if not isinstance(row, dict):
            continue
        fields = ('original', 'base', 'final', 'escopo')
        if not all(isinstance(row.get(k), str) and 0 < len(row[k]) <= 400 for k in fields):
            continue
        if not re.fullmatch(r'[0-9a-f]{64}', row['escopo']):
            continue
        identity = (row['escopo'], row['original'], row['base'])
        if identity in seen:
            continue
        entry = {k: row[k] for k in fields} | {'revisar': row.get('revisar') is True}
        size = len(json.dumps(entry, ensure_ascii=False).encode())
        if size > budget:
            continue
        budget -= size
        seen.add(identity)
        result.append(entry)
        if len(result) == 12:
            break
    return result or None


def adaptation_scope(plan):
    """Isola produto original e configuração confirmada, inclusive alterações na dose ou via."""
    import hashlib
    form = plan.get('forma') or {}
    scope = [key(plan.get('produto')), form]
    return hashlib.sha256(json.dumps(scope, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def remember_adaptation(plan, row):
    name = plan.get('produto_novo')
    if not key(name) or not row.get('forma_confirmada') or row.get('forma_descartada'):
        return
    entry = {'original': row['original'], 'base': row.get('base_novo') or row['original'],
             'final': row['novo'], 'escopo': adaptation_scope(plan), 'revisar': bool(row.get('forma_justificativa'))}
    if not _adaptations([entry]):
        return
    with _LOCK:
        old = (get(name) or {}).get('adaptacoes_uso', [])
        save(name, {'adaptacoes_uso': _adaptations([entry, *old])})


def adaptations_for(plan):
    scope = adaptation_scope(plan)
    sheet = get(plan.get('produto_novo')) or {}
    return [row for row in sheet.get('adaptacoes_uso', []) if row['escopo'] == scope]


def _value(field, value):
    """Valor válido do campo ou None. Vale para o que o editor digitou e para o que veio do banco."""
    if value in (None, '', []):
        return None
    if field == 'adaptacoes_uso':
        return _adaptations(value)
    if field == 'forma':
        return value if isinstance(value, str) and value in F.FORMS else None
    if field == 'via_uso':
        return value if isinstance(value, str) and re.fullmatch(r'[a-z_]{1,30}', value) else None
    if field in LISTS:
        if not isinstance(value, list):
            return None
        seen, items = set(), []
        for item in value:
            text = str(item).strip()[:500] if isinstance(item, (str, int, float)) else ''
            if field == 'grafias' and is_drug(text):
                continue  # inclusive o que já foi salvo assim e o que vier da equipe
            if text and text.casefold() not in seen:
                seen.add(text.casefold())
                items.append(text)
        return items[:LISTS[field]] or None
    if field == 'pasta_takes':
        # Só o nome da pasta: o caminho completo muda de um computador para outro.
        name = Path(str(value)).name.strip()[:200] if isinstance(value, str) else ''
        return name or None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return None
    return value.strip()[:MAX_TEXT] or None


def clean(data):
    """Ficha só com campos conhecidos e válidos; 'campos' guarda a hora de cada um."""
    data = data if isinstance(data, dict) else {}
    stamps = data.get('campos') if isinstance(data.get('campos'), dict) else {}
    result = {'produto': str(data.get('produto') or '').strip()[:200], 'campos': {}}
    for field in FIELDS:
        value = _value(field, data.get(field))
        if value is None:
            continue
        result[field] = value
        stamp = stamps.get(field)
        result['campos'][field] = stamp if isinstance(stamp, str) and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d', stamp) \
            else str(data.get('atualizado') or '1970-01-01T00:00:00')[:19]
    if not result['produto']:
        result.pop('produto')
    result['atualizado'] = max(result['campos'].values(), default=str(data.get('atualizado') or '')[:19] or _now())
    return result


def merge(local, remote):
    """Junta duas cópias da ficha: campo a campo, vence a mudança mais recente."""
    a, b = clean(local), clean(remote)
    result = {'produto': a.get('produto') or b.get('produto') or '', 'campos': {}}
    for field in FIELDS:
        options = [c for c in (a, b) if field in c]
        if not options:
            continue
        best = max(options, key=lambda c: c['campos'][field])
        if field == 'grafias' and len(options) == 2:
            # Grafias somam: uma grafia aprendida num computador não apaga a de outro.
            value = _value(field, options[0][field] + options[1][field])
        elif field == 'adaptacoes_uso' and len(options) == 2:
            other = options[1] if best is options[0] else options[0]
            value = _adaptations(best[field] + other[field])
        else:
            value = best[field]
        result[field] = value
        result['campos'][field] = best['campos'][field]
    result['atualizado'] = max(result['campos'].values(), default=_now())
    return result


def _file(slug):
    return root() / (slug + '.json')


def _read(slug):
    file = _file(slug)
    try:
        return json.loads(file.read_text(encoding='utf-8')) if slug and file.exists() else None
    except (OSError, ValueError):
        return None


def _write(slug, data):
    folder = root()
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / (slug + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    tmp.replace(_file(slug))


def get(name):
    slug = key(name)
    if not slug:
        return None
    with _LOCK:
        data = _read(slug)
    return clean(data) if data else None


def save(name, data):
    slug = key(name)
    if not slug:
        return None
    if data.get('forma') not in (None, '') and data['forma'] not in F.FORMS:
        raise ValueError('Forma do produto inválida na ficha.')
    with _LOCK:
        current = clean(_read(slug) or {'produto': str(name).strip()})
        current.setdefault('produto', str(name).strip()[:200])
        stamp = _now()
        changed = False
        for field in FIELDS:
            value = _value(field, data.get(field))
            if value is None or value == current.get(field):
                continue
            current[field] = value
            current['campos'][field] = stamp
            changed = True
        if changed:
            current['atualizado'] = stamp
            current['enviar'] = True
            _write(slug, current)
    if changed:
        sync_later(name, force=True)
    return clean(current)


def from_form(name, form):
    """Guarda na ficha o que o editor confirmou na troca de forma."""
    if not form or not form.get('ativo'):
        return None
    return save(name, {'forma': form['destino'], **{k: form.get(k) for k in ('uso_novo', 'descricao_nova', 'vantagens', 'via_uso')}})


def usage_for(name, destino):
    """Modo de uso já confirmado deste produto para a forma pedida; {} se a ficha não tem ou é de outra forma."""
    sheet = get(name) or {}
    if sheet.get('forma') not in (None, destino):
        return {}
    return {k: sheet[k] for k in ('uso_novo', 'descricao_nova', 'vantagens', 'via_uso') if sheet.get(k)}


def learn_spellings(name, spellings):
    """Grafias do nome ouvidas e confirmadas numa VSL deste produto: valem nas próximas, para toda a equipe."""
    current = (get(name) or {}).get('grafias') or []
    new = [s for s in spellings or [] if isinstance(s, str) and s.strip()
           and s.strip().casefold() not in {c.casefold() for c in current} and key(s) != key(name)]
    if not new:
        return None
    return save(name, {'grafias': current + new})


def remember_takes(name, folder):
    if not folder:
        return None
    return save(name, {'pasta_takes': Path(str(folder)).name})


# ------------------------------------------------------------------ ficha da equipe
def _team():
    from . import equipe_auth
    return equipe_auth


def sync(name, force=False):
    """Traz a ficha da equipe e envia o que mudou aqui. Nunca levanta erro: sem rede, fica a cópia local."""
    slug = key(name)
    if not slug:
        return None
    if not force and time.monotonic() - _SYNCED.get(slug, -1e9) < SYNC_EVERY_S:
        return get(name)
    team = _team()
    try:
        remote = team.get_sheet(slug)
    except Exception:  # noqa: BLE001 - banco fora do ar ou sem conta: a ficha local continua valendo
        return get(name)
    with _LOCK:
        local = _read(slug)
        merged = merge(local or {}, (remote or {}).get('dados') or {})
        merged['produto'] = (local or {}).get('produto') or (remote or {}).get('produto') or str(name).strip()[:200]
        pending = bool((local or {}).get('enviar'))
        stored = {**merged, **({'enviar': True} if pending else {})}
        if stored != local and (merged.get('campos') or local):
            _write(slug, stored)
    _SYNCED[slug] = time.monotonic()
    remote_clean = clean((remote or {}).get('dados') or {}) if remote else None
    if pending or (remote is not None and {k: v for k, v in merged.items() if k != 'produto'} !=
                   {k: v for k, v in (remote_clean or {}).items() if k != 'produto'}):
        try:
            sent = team.put_sheet(slug, merged['produto'], {k: v for k, v in merged.items() if k != 'produto'})
        except Exception:  # noqa: BLE001 - tenta de novo na próxima vez
            sent = None
        if sent:
            with _LOCK:
                current = _read(slug) or {}
                # Uma mudança feita durante o envio continua marcada para a próxima vez.
                if current.get('atualizado') == merged.get('atualizado'):
                    current.pop('enviar', None)
                    _write(slug, current)
    return get(name)


def sync_later(name, force=False):
    """Mesma sincronização, sem segurar quem chamou."""
    slug = key(name)
    if not slug or slug in _RUNNING:
        return
    _RUNNING.add(slug)

    def work():
        try:
            sync(name, force=force)
        finally:
            _RUNNING.discard(slug)
    threading.Thread(target=work, name='ficha-' + slug, daemon=True).start()
