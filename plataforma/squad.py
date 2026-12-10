"""Leitura das tasks do Squad de Ripagem, somente leitura.

O Ripagem Maker entra no Supabase do squad com o e-mail e a senha do próprio editor e lê as tasks
pelas mesmas regras de acesso do site do squad. Nada é gravado no squad: os únicos POST são os de
login e renovação da sessão (endpoints de autenticação), e toda leitura de dados é GET.
"""
import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import requests

from . import armazenamento, segredos
from . import squad_nomes as N

URL = 'https://vcxtpcwhlanthqjmqxwj.supabase.co'
CONFIG = armazenamento.PROJECT / 'plataforma/workspace/squad.json'
CREDENTIAL = 'squad-ripagem-sessao'
TIMEOUT = (4, 12)
OPEN = ('a_iniciar', 'em_edicao', 'em_ajustes')
ACTIVE = OPEN + ('disponivel_revisao', 'em_revisao', 'revisado', 'no_vturb', 'em_dev', 'em_conferencia')
STATUS = {'a_iniciar': 'A iniciar', 'em_edicao': 'Em edição', 'disponivel_revisao': 'Aguardando revisão',
          'em_revisao': 'Em revisão', 'revisado': 'Revisado', 'em_ajustes': 'Em ajustes', 'no_vturb': 'No VTURB',
          'em_dev': 'Em DEV', 'em_conferencia': 'Em conferência', 'concluido': 'Concluído'}
TYPES = {'ml': 'ML', 'otimizacao': 'Otimização', 'ripagem': 'Ripagem'}
FIELDS = ('id,name,date,task_type,status,deadline,task_link,vsl_link,ml_cut,old_product_name,price_table,'
          'pitch_time,pitches,funnel,vsl_number,lead_number,lead_version,ml_number,copy_id,editor_id,editor_ids,'
          'creation_obs,final_name,transcription_enabled,created_at')


class SquadError(ValueError):
    def __init__(self, message, status_code=400, state='erro'):
        super().__init__(message)
        self.status_code, self.estado = status_code, state


@dataclass
class _Session:
    access: str = field(repr=False)
    refresh: str = field(repr=False)
    expires_at: float
    user_id: str


_LOCK = threading.RLock()
_session = None
_profile = None


def _publishable(value):
    from .equipe_auth import _publishable as check
    return check(value)


def public_key():
    key = os.environ.get('RIPAGEM_SQUAD_CHAVE_PUBLICA')
    if key is None:
        try:
            key = json.loads(CONFIG.read_text(encoding='utf-8')).get('chave_publica')
        except (OSError, ValueError, AttributeError):
            key = None
    return key.strip() if isinstance(key, str) and key.strip() else None


def _url():
    url = (os.environ.get('RIPAGEM_SQUAD_URL') or URL).strip().rstrip('/')
    parts = urlsplit(url)
    if parts.scheme != 'https' or not re.fullmatch(r'[a-z0-9-]+\.supabase\.co', parts.hostname or '') or parts.path:
        raise SquadError('Endereço do squad inválido.', 503, 'configuracao_invalida')
    return url


def configure(key):
    """Guarda a chave pública (anon/publishable) do Supabase do squad. Ela não dá acesso sem login."""
    key = str(key or '').strip()
    if not _publishable(key):
        raise SquadError('Cole a chave pública (anon ou sb_publishable) do Supabase do squad. Nunca use a chave de serviço.')
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    from .diagnostico import atomic_text
    atomic_text(CONFIG, json.dumps({'chave_publica': key}, ensure_ascii=False, indent=2))
    logout()
    return status()


def _request(method, route, *, token=None, body=None, query=None):
    key = public_key()
    if not key:
        raise SquadError('Configure a chave pública do squad em Ajustes para ver as tasks.', 503, 'sem_configuracao')
    if method != 'GET' and not route.startswith('/auth/v1/'):
        raise SquadError('O Ripagem Maker só lê o squad.', 500)  # garantia: nada é gravado no squad
    headers = {'apikey': key}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    try:
        response = requests.request(method, _url() + route, headers=headers, json=body, params=query,
                                    allow_redirects=False, timeout=TIMEOUT)
    except requests.RequestException:
        raise SquadError('Não foi possível falar com o squad agora. Confira a internet e tente de novo.', 503, 'indisponivel') from None
    try:
        data = response.json() if response.content else {}
    except ValueError:
        data = {}
    if response.status_code in (400, 401) and route.startswith('/auth/v1/token'):
        raise SquadError('E-mail ou senha do squad incorretos.' if 'password' in route else 'Sessão do squad expirada. Entre de novo.', 401, 'aguardando_login')
    if response.status_code == 401:
        raise SquadError('Sessão do squad expirada. Entre de novo.', 401, 'aguardando_login')
    if not response.ok:
        raise SquadError('O squad recusou a consulta (HTTP %d).' % response.status_code, 502, 'indisponivel')
    return data


def _store(data):
    global _session
    try:
        _session = _Session(data['access_token'], data['refresh_token'], time.time() + int(data.get('expires_in', 3600)) - 60,
                            data['user']['id'])
    except (KeyError, TypeError, ValueError):
        raise SquadError('Resposta de login inesperada do squad.', 502, 'indisponivel') from None
    try:
        segredos.set(CREDENTIAL, _session.refresh)
    except RuntimeError:
        pass  # sem cofre do sistema: a sessão vale até fechar o app
    return _session


def login(email, password):
    global _profile
    email, password = str(email or '').strip(), str(password or '')
    if not email or not password:
        raise SquadError('Informe o e-mail e a senha do squad.')
    with _LOCK:
        session = _store(_request('POST', '/auth/v1/token?grant_type=password', body={'email': email, 'password': password}))
        _profile = None
        profile = _load_profile(session)
        if profile.get('status') != 'approved':
            logout()
            raise SquadError('Sua conta do squad ainda não foi aprovada.', 403, 'aguardando_login')
    return status()


def logout():
    global _session, _profile
    with _LOCK:
        _session, _profile = None, None
        try:
            segredos.delete(CREDENTIAL)
        except RuntimeError:
            pass


def _current():
    global _session
    with _LOCK:
        if _session and _session.expires_at > time.time():
            return _session
        refresh = _session.refresh if _session else None
        if not refresh:
            try:
                refresh = segredos.get(CREDENTIAL)
            except RuntimeError:
                refresh = None
        if not refresh:
            raise SquadError('Entre com sua conta do squad.', 401, 'aguardando_login')
        try:
            return _store(_request('POST', '/auth/v1/token?grant_type=refresh_token', body={'refresh_token': refresh}))
        except SquadError as error:
            if error.estado == 'aguardando_login':
                logout()
            raise


def _load_profile(session):
    global _profile
    if _profile is None:
        rows = _request('GET', '/rest/v1/profiles', token=session.access,
                        query={'select': 'id,name,role,status,code_number', 'id': 'eq.' + session.user_id})
        if not isinstance(rows, list) or not rows:
            raise SquadError('Perfil não encontrado no squad.', 403, 'aguardando_login')
        _profile = rows[0]
    return _profile


def status():
    if not public_key():
        return {'configurado': False, 'conectado': False}
    try:
        session = _current()
        profile = _load_profile(session)
    except SquadError as error:
        return {'configurado': True, 'conectado': False, 'estado': error.estado,
                'mensagem': '' if error.estado == 'aguardando_login' else str(error)}
    return {'configurado': True, 'conectado': True, 'perfil': {k: profile.get(k) for k in ('name', 'role', 'code_number')}}


def _seconds(value):
    value = str(value or '').strip()
    if not value:
        return None
    parts = value.split(':')
    if not 2 <= len(parts) <= 3 or not all(p.isdigit() for p in parts):
        raise SquadError(f'Tempo inválido na task: {value}. Use MM:SS ou HH:MM:SS.')
    total = 0
    for p in parts:
        total = total * 60 + int(p)
    return float(total)


def describe(task, people=None):
    """Resumo da task para a tela e o plano de cada tipo (o que o Ripagem Maker vai fazer)."""
    people = people or {}
    editors = task.get('editor_ids') or ([task['editor_id']] if task.get('editor_id') else [])
    pitches = task.get('pitches') or []
    pitch = (pitches[0].get('time') if pitches and isinstance(pitches[0], dict) else None) or task.get('pitch_time')
    naming = N.final_name(task, people.get(task.get('copy_id')), people.get(editors[0]) if editors else None, pitch)
    kind = task.get('task_type')
    cut = task.get('ml_cut') or {}
    avisos = []
    if kind == 'ml':
        start, end = cut.get('start') or {}, cut.get('end') or {}
        if not (start.get('link') or '').strip():
            avisos.append('A task não tem o link da VSL do início (de onde vem o lead).')
        if not (end.get('link') or '').strip():
            avisos.append('A task não tem o link da VSL do fim (onde o lead é encaixado).')
    elif kind in ('otimizacao', 'ripagem') and not (task.get('vsl_link') or '').strip():
        avisos.append('A task não tem o link da VSL.')
    if kind == 'otimizacao' and not (task.get('price_table') or {}).get('quantities'):
        avisos.append('A task não tem tabela de preço.')
    if kind is None:
        avisos.append('Task sem tipo (criada antes da separação por tipo). Abra pelo fluxo manual.')
    return {
        'id': task['id'], 'nome': task.get('name') or '', 'tipo': kind, 'tipo_rotulo': TYPES.get(kind, 'Sem tipo'),
        'status': task.get('status'), 'status_rotulo': STATUS.get(task.get('status'), task.get('status') or ''),
        'prazo': task.get('deadline'), 'data': task.get('date'), 'produto_antigo': task.get('old_product_name') or '',
        'vsl_link': task.get('vsl_link') or '', 'link_task': task.get('task_link') or '', 'obs': task.get('creation_obs') or '',
        'ml_cut': {k: {'link': (cut.get(k) or {}).get('link', ''), 'de': (cut.get(k) or {}).get('from', ''),
                       'ate': (cut.get(k) or {}).get('to', '')} for k in ('start', 'end')} if kind == 'ml' else None,
        'tabela_preco': task.get('price_table'), 'pitch': N.pitch_short(pitch), 'pitches': pitches,
        'nome_final': task.get('final_name') or (naming or {}).get('nome'), 'nome_faltando': (naming or {}).get('faltando', []),
        'funil': task.get('funnel'), 'transcricao': task.get('transcription_enabled'), 'avisos': avisos,
    }


def tasks(scope='minhas'):
    """Tasks do editor conectado (ou todas as abertas do squad), mais recentes primeiro pelo prazo."""
    with _LOCK:
        session = _current()
        profile = _load_profile(session)
    query = {'select': FIELDS, 'order': 'deadline.asc.nullslast,created_at.desc', 'limit': 200,
             'status': 'in.(' + ','.join(OPEN if scope == 'minhas' else ACTIVE) + ')'}
    if scope == 'minhas':
        query['editor_ids'] = 'cs.{' + session.user_id + '}'
    rows = _request('GET', '/rest/v1/tasks', token=session.access, query=query)
    if not isinstance(rows, list):
        raise SquadError('Resposta inesperada do squad.', 502, 'indisponivel')
    ids = sorted({x for r in rows for x in [r.get('copy_id'), *(r.get('editor_ids') or [r.get('editor_id')])][:2] if x})
    people = {}
    if ids:
        found = _request('GET', '/rest/v1/profiles', token=session.access,
                         query={'select': 'id,role,code_number', 'id': 'in.(' + ','.join(ids) + ')'})
        people = {p['id']: p for p in found if isinstance(p, dict)} if isinstance(found, list) else {}
    return {'perfil': {k: profile.get(k) for k in ('name', 'role', 'code_number')},
            'tasks': [describe(r, people) for r in rows]}


def task(task_id):
    if not re.fullmatch(r'[0-9a-fA-F-]{36}', str(task_id or '')):
        raise SquadError('Task inválida.')
    with _LOCK:
        session = _current()
    rows = _request('GET', '/rest/v1/tasks', token=session.access, query={'select': FIELDS, 'id': 'eq.' + task_id})
    if not isinstance(rows, list) or not rows:
        raise SquadError('Task não encontrada no squad.', 404)
    row = rows[0]
    editors = row.get('editor_ids') or ([row['editor_id']] if row.get('editor_id') else [])
    ids = [x for x in (row.get('copy_id'), editors[0] if editors else None) if x]
    people = {}
    if ids:
        found = _request('GET', '/rest/v1/profiles', token=session.access,
                         query={'select': 'id,role,code_number', 'id': 'in.(' + ','.join(ids) + ')'})
        people = {p['id']: p for p in found if isinstance(p, dict)} if isinstance(found, list) else {}
    return describe(row, people)
