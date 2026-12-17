"""Integração com o Squad Ripagens: demandas do editor, etapas da task e material da VSL.

O app conversa com o Supabase do Squad como o próprio site: login do editor, chave pública
e as mesmas permissões (RLS). Nada no Squad precisa mudar. As regras de cada botão seguem
os modais do site (PrevisionModal, SendToReviewModal, ConfirmAlterationsModal,
ConfirmVturbModal e PrevisionCorrectionModal) e cada gravação só acontece se a task ainda
estiver na etapa que o editor viu, para não sobrescrever uma mudança feita no site.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
from threading import RLock
import time
from urllib.parse import urlparse
from uuid import UUID

import requests

from . import armazenamento as STORAGE
from . import segredos
from .diagnostico import atomic_text

URL = 'https://vcxtpcwhlanthqjmqxwj.supabase.co'
# Chave publicável (pública, como a do site do Squad). O acesso vem do login de cada editor.
PUBLIC_KEY = 'sb_publishable_lXHWGjhN7h2QnwbjwoLPsg_uWtKZk7E'
TIMEOUT = (5, 15)
BRT = timezone(timedelta(hours=-3))
FOLDER = 'Demandas do Squad'
SETUP = 'squad.json'  # o que foi combinado na task, guardado ao iniciar a edição

STATUS_LABELS = {
    'a_iniciar': 'A iniciar', 'em_edicao': 'Em edição', 'disponivel_revisao': 'Disponível p/ revisão',
    'em_revisao': 'Em revisão', 'revisado': 'Revisado', 'em_ajustes': 'Em ajustes', 'no_vturb': 'No VTURB',
    'em_dev': 'DEV', 'em_conferencia': 'Finalizado p/ conferência', 'concluido': 'Concluído',
}
# Mesmo board do editor no site: depois do VTURB a task sai da lista de trabalho.
EDITOR_STATUSES = ('a_iniciar', 'em_edicao', 'disponivel_revisao', 'em_revisao', 'revisado', 'em_ajustes')
TASK_TYPES = {'ml': 'ML', 'otimizacao': 'Otimização', 'ripagem': 'Ripagem'}
TASK_FIELDS = ('id,name,date,task_link,vsl_link,frame_link,status,deadline,comments_count,review_note,'
               'creation_obs,send_review_obs,price_table,task_type,prevision,prevision_corrections,'
               'review_start_time,old_product_name,transcription_enabled,pitch_time,pitches,'
               'alterations_completed,drive_link,editor_ids,editor_id,copy_id,started_edit_at,'
               'sent_to_review_at,approved_at,created_at,ml_cut,funnel,vsl_number,lead_number,lead_version,ml_number,final_name')
PITCH_TIME = re.compile(r'\d{2}:\d{2}:\d{2}:\d{2}')
HTTP_URL = re.compile(r'https?://\S+', re.I)


class SquadError(ValueError):
    def __init__(self, message, status_code=400, state=''):
        super().__init__(message)
        self.status_code = status_code
        self.state = state


def _offline():
    return SquadError('Não foi possível falar com o Squad agora. Confira a internet e tente de novo.', 503, 'indisponivel')


def _login_required():
    return SquadError('Entre com sua conta do Squad para ver as demandas.', 401, 'desconectado')


@dataclass(frozen=True)
class _Config:
    url: str
    public_key: str = field(repr=False)

    @property
    def credential_name(self):
        return 'squad_refresh_' + sha256(self.url.encode()).hexdigest()[:20]


@dataclass
class _Tokens:
    access: str = field(repr=False)
    refresh: str = field(repr=False)
    expires_at: float
    user_id: str


def configuration():
    url = (os.environ.get('RIPAGEM_SQUAD_URL') or URL).strip().rstrip('/')
    key = (os.environ.get('RIPAGEM_SQUAD_CHAVE_PUBLICA') or PUBLIC_KEY).strip()
    origin = urlparse(url)
    local = origin.scheme == 'http' and origin.hostname in ('localhost', '127.0.0.1')
    if not (local or (origin.scheme == 'https' and re.fullmatch(r'[a-z0-9-]+\.supabase\.co', origin.hostname or ''))):
        raise SquadError('Endereço do Squad inválido na configuração.', 503, 'configuracao_invalida')
    return _Config(url, key)


def _remote(config, method, route, *, token=None, body=None, query=None, prefer=None):
    headers = {'apikey': config.public_key}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    if prefer:
        headers['Prefer'] = prefer
    try:
        response = requests.request(method, config.url + route, headers=headers, json=body, params=query,
                                    allow_redirects=False, timeout=TIMEOUT)
    except requests.RequestException:
        raise _offline() from None
    if response.status_code >= 500 or 300 <= response.status_code < 400:
        raise _offline()
    data = None
    if response.content:
        try:
            data = response.json()
        except ValueError:
            raise _offline() from None
    if not 200 <= response.status_code < 300:
        detail = data if isinstance(data, dict) else {}
        code = detail.get('error_code') or detail.get('code') or ''
        if response.status_code == 429:
            raise SquadError('Muitas tentativas. Aguarde alguns instantes e tente de novo.', 429)
        if response.status_code in (400, 401, 403) and route.startswith('/auth/'):
            if code in ('invalid_credentials', 'invalid_grant') or response.status_code == 400:
                raise SquadError('E-mail ou senha do Squad incorretos.', 401, 'desconectado')
            raise _login_required()
        if response.status_code == 401:
            raise _login_required()
        # Mensagens dos gatilhos do Squad (ex.: correção de previsão) já vêm escritas para o usuário.
        message = detail.get('message') if code == 'P0001' else ''
        raise SquadError(message or 'O Squad recusou a alteração. Confira se a task ainda é sua e tente de novo.',
                         403 if response.status_code == 403 else 400)
    return data


def _tokens(data):
    try:
        access, refresh, expires = data['access_token'], data['refresh_token'], int(data['expires_in'])
        user_id = str(UUID(data['user']['id'])) if isinstance(data.get('user'), dict) else ''
        if not all(isinstance(v, str) and 0 < len(v) <= 65536 for v in (access, refresh)) or not 0 < expires <= 86400:
            raise ValueError
    except (KeyError, TypeError, ValueError, OverflowError):
        raise _offline() from None
    return _Tokens(access, refresh, time.monotonic() + expires, user_id)


def _keyring(action, *args):
    try:
        return getattr(segredos, action)(*args)
    except RuntimeError as error:
        raise SquadError(str(error), 503, 'cofre_indisponivel') from None


class _Session:
    def __init__(self):
        self.lock = RLock()
        self.config = None
        self.tokens = None
        self.profile = None
        self.checked_at = 0.
        self.keyring_checked = False

    def _config(self):
        config = configuration()
        if config != self.config:
            self.config, self.tokens, self.profile, self.keyring_checked = config, None, None, False
        return config

    def _refresh(self, refresh):
        data = _remote(self.config, 'POST', '/auth/v1/token', query={'grant_type': 'refresh_token'},
                       body={'refresh_token': refresh})
        self.tokens = _tokens(data)
        _keyring('set', self.config.credential_name, self.tokens.refresh)
        return self.tokens

    def _load_profile(self):
        user = _remote(self.config, 'GET', '/auth/v1/user', token=self.tokens.access)
        try:
            user_id = str(UUID(user['id']))
        except (KeyError, TypeError, ValueError):
            raise _offline() from None
        rows = _remote(self.config, 'GET', '/rest/v1/profiles', token=self.tokens.access,
                       query={'select': 'id,name,email,role,status', 'id': f'eq.{user_id}', 'limit': 1})
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise SquadError('Seu perfil não foi encontrado no Squad.', 403, 'sem_acesso')
        row = rows[0]
        if row.get('status') != 'approved':
            raise SquadError('Seu cadastro no Squad ainda não foi aprovado. Peça a um gestor para aprovar.', 403, 'sem_acesso')
        self.profile = {'id': user_id, 'nome': str(row.get('name') or '').strip() or 'Editor',
                        'email': str(row.get('email') or ''), 'funcao': row.get('role')}
        self.checked_at = time.monotonic()
        return self.profile

    def _drop(self):
        try:
            _keyring('delete', self.config.credential_name)
        finally:
            self.tokens, self.profile, self.keyring_checked = None, None, True

    def token(self):
        """Token válido do editor; renova sozinho e restaura a sessão salva no cofre."""
        with self.lock:
            self._config()
            now = time.monotonic()
            try:
                if self.tokens is None:
                    if self.keyring_checked:
                        raise _login_required()
                    refresh = _keyring('get', self.config.credential_name)
                    self.keyring_checked = True
                    if not refresh:
                        raise _login_required()
                    self._refresh(refresh)
                elif self.tokens.expires_at <= now + 60:
                    self._refresh(self.tokens.refresh)
                if self.profile is None or now - self.checked_at > 300:
                    self._load_profile()
            except SquadError as error:
                if error.state in ('desconectado', 'sem_acesso') and self.config:
                    self._drop()
                    if error.state == 'desconectado':
                        raise _login_required() from None
                raise
            return self.tokens.access, self.profile

    def login(self, email, password):
        if not isinstance(email, str) or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email.strip()) or len(email) > 254:
            raise SquadError('Informe o e-mail que você usa no Squad.')
        if not isinstance(password, str) or not 1 <= len(password) <= 200:
            raise SquadError('Informe a senha do Squad.')
        with self.lock:
            self._config()
            data = _remote(self.config, 'POST', '/auth/v1/token', query={'grant_type': 'password'},
                           body={'email': email.strip(), 'password': password})
            self.tokens = _tokens(data)
            try:
                self._load_profile()
            except SquadError:
                self.tokens = None
                raise
            _keyring('set', self.config.credential_name, self.tokens.refresh)
            self.keyring_checked = True
            return self.profile

    def logout(self):
        with self.lock:
            self._config()
            if self.tokens:
                try:
                    _remote(self.config, 'POST', '/auth/v1/logout', token=self.tokens.access, query={'scope': 'local'})
                except SquadError:
                    pass
            self._drop()

    def status(self):
        try:
            _, profile = self.token()
            return {'conectado': True, 'perfil': profile}
        except SquadError as error:
            return {'conectado': False, 'estado': error.state or 'erro', 'mensagem': str(error),
                    'perfil': self.profile if error.state == 'indisponivel' else None}


SESSION = _Session()


# ------------------------------------------------------------------ leitura

def _editor_ids(task):
    ids = task.get('editor_ids') or []
    return ids if ids else ([task['editor_id']] if task.get('editor_id') else [])


def _is_mine(task, user_id):
    return user_id in _editor_ids(task)


def _fetch_task(token, task_id):
    try:
        task_id = str(UUID(str(task_id)))
    except ValueError:
        raise SquadError('Task inválida.') from None
    rows = _remote(SESSION.config, 'GET', '/rest/v1/tasks', token=token,
                   query={'select': TASK_FIELDS, 'id': f'eq.{task_id}', 'limit': 1})
    if not isinstance(rows, list) or not rows:
        raise SquadError('Esta task não existe mais no Squad.', 404)
    return rows[0]


def _people(token, ids):
    ids = sorted({i for i in ids if isinstance(i, str)})
    if not ids:
        return {}
    rows = _remote(SESSION.config, 'GET', '/rest/v1/profiles', token=token,
                   query={'select': 'id,name', 'id': 'in.(' + ','.join(ids) + ')'})
    return {r['id']: r.get('name') or '' for r in rows or [] if isinstance(r, dict) and r.get('id')}


def actions(task, user):
    """Botões que o site mostraria para este editor (TaskCard.tsx)."""
    if user.get('funcao') != 'editor' or not _is_mine(task, user['id']):
        return []
    status = task.get('status')
    comments = task.get('comments_count') or 0
    has_alterations = status in ('revisado', 'em_ajustes') and comments > 0
    confirmed = task.get('alterations_completed') is True
    found = []
    if status == 'a_iniciar':
        found.append('iniciar')
    if status == 'em_edicao':
        found.append('enviar_revisao')
        if (task.get('prevision') or {}).get('expectedDelivery') and not (task.get('prevision_corrections') or {}).get('edicao'):
            found.append('corrigir_previsao')
    if has_alterations and not confirmed:
        found.append('concluir_alteracoes')
    if status == 'revisado' and (not has_alterations or confirmed):
        found.append('subir_vturb')
    return found


def _sort_key(task):
    return (task.get('deadline') or '9999-12-31', task.get('date') or '9999-12-31', task.get('name') or '')


def first_editor(row):
    editors = _editor_ids(row)
    return editors[0] if editors else None


def task_pitch(task):
    pitches = task.get('pitches') or []
    return (pitches[0].get('time') if pitches and isinstance(pitches[0], dict) else None) or task.get('pitch_time')


def _naming_people(token, tasks):
    ids = sorted({str(UUID(person)) for task in tasks for person in (task.get('copy_id'), first_editor(task)) if person})
    people = {}
    for start in range(0, len(ids), 80):
        rows = _remote(SESSION.config, 'GET', '/rest/v1/profiles', token=token,
                       query={'select': 'id,role,code_number', 'id': 'in.(' + ','.join(ids[start:start + 80]) + ')'})
        people.update((row['id'], row) for row in rows or [] if isinstance(row, dict) and row.get('id'))
    return people


def raw(task_id):
    token, user = SESSION.token()
    row = _fetch_task(token, task_id)
    if not _is_mine(row, user['id']) and user.get('funcao') not in ('admin', 'gestor'):
        raise SquadError('Esta task não é sua no Squad.', 403)
    if row.get('status') not in EDITOR_STATUSES:
        raise SquadError('Esta task já saiu da fila de edição.')
    return row, _naming_people(token, [row])


def demands(scope='minhas'):
    token, user = SESSION.token()
    query = {'select': TASK_FIELDS, 'status': 'in.(' + ','.join(EDITOR_STATUSES) + ')',
             'order': 'created_at.desc', 'limit': 200}
    if scope != 'todas':
        query['or'] = f'(editor_ids.cs.{{{user["id"]}}},editor_id.eq.{user["id"]})'
    rows = _remote(SESSION.config, 'GET', '/rest/v1/tasks', token=token, query=query)
    tasks = [t for t in rows or [] if isinstance(t, dict) and t.get('status') in EDITOR_STATUSES
             and (scope == 'todas' or _is_mine(t, user['id']))]
    from . import squad_nomes as N
    codes = _naming_people(token, tasks)
    names = _people(token, [p for t in tasks for p in _editor_ids(t) + [t.get('copy_id')]])
    today = datetime.now(BRT).date().isoformat()
    index = _project_index()
    result = []
    for task in sorted(tasks, key=_sort_key):
        view = dict(task)
        view['status_nome'] = STATUS_LABELS.get(task.get('status'), task.get('status'))
        view['tipo_nome'] = TASK_TYPES.get(task.get('task_type') or '', '')
        view['editores'] = [names.get(i, '') for i in _editor_ids(task)]
        view['copy'] = names.get(task.get('copy_id') or '', '')
        view['acoes'] = actions(task, user)
        view['pode_preparar'] = _is_mine(task, user['id']) or user.get('funcao') in ('admin', 'gestor')
        naming = N.final_name(task, codes.get(task.get('copy_id')), codes.get(first_editor(task)), task_pitch(task))
        view['nome_final'] = task.get('final_name') or (naming or {}).get('nome')
        view['nome_faltando'] = (naming or {}).get('faltando', [])
        view['pitch_curto'] = N.pitch_short(task_pitch(task))
        view['material'] = material_state(task, index)
        view['hoje'] = task.get('date') == today or task.get('deadline') == today
        view['atrasada'] = bool(task.get('deadline')) and task['deadline'] < today
        result.append(view)
    return {'perfil': user, 'tasks': result, 'hoje': today,
            'aviso': '' if user.get('funcao') == 'editor' else 'Os botões de etapa aparecem só para quem é editor no Squad.'}


# ------------------------------------------------------------------ escrita

def _text(value, label, *, required=True, limit=2000):
    value = value.strip() if isinstance(value, str) else ''
    if required and not value:
        raise SquadError(label)
    if len(value) > limit:
        raise SquadError('Texto muito longo.')
    return value


def _yes_no(value, message):
    if value not in ('sim', 'nao'):
        raise SquadError(message)
    return value


def _future_iso(value, missing, past):
    if not isinstance(value, str) or not value.strip():
        raise SquadError(missing)
    raw = value.strip()
    try:
        # "AAAA-MM-DDTHH:MM" do campo de data vem no horário de Brasília, como no site.
        moment = (datetime.strptime(raw, '%Y-%m-%dT%H:%M').replace(tzinfo=BRT)
                  if re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}', raw)
                  else datetime.fromisoformat(raw.replace('Z', '+00:00')))
    except ValueError:
        raise SquadError(missing) from None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=BRT)
    if moment <= datetime.now(timezone.utc):
        raise SquadError(past)
    return moment.astimezone(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def _prevision(data):
    pot = _yes_no(data.get('potChange'), 'Responda: Troca de potes, Precisa gerar material, Troca de modo de uso')
    material = _yes_no(data.get('needsMaterial'), 'Responda: Troca de potes, Precisa gerar material, Troca de modo de uso')
    usage = _yes_no(data.get('usageChange'), 'Responda: Troca de potes, Precisa gerar material, Troca de modo de uso')
    mentions = data.get('mentionsCount')
    if isinstance(mentions, str) and re.fullmatch(r'\d{1,4}', mentions.strip()):
        mentions = int(mentions)
    if type(mentions) is not int or not 0 <= mentions <= 9999:
        raise SquadError('Informe a quantidade de menções (pode ser 0)')
    if data.get('complexity') not in ('simples', 'complexa'):
        raise SquadError('Classifique a task: Simples ou Complexa')
    delivery = _future_iso(data.get('expectedDelivery'), 'Informe a data e o horário de entrega para revisão',
                           'A data e o horário de entrega precisam estar no futuro')
    return {'potChange': pot, 'needsMaterial': material,
            'materialNote': _text(data.get('materialNote'), '', required=False) if material == 'sim' else '',
            'usageChange': usage, 'mentionsCount': mentions, 'complexity': data['complexity'],
            'submittedAt': _now_iso(), 'expectedDelivery': delivery,
            'obs': _text(data.get('obs'), '', required=False)}


def _send_review(task, data):
    fields = {
        'frame_link': _text(data.get('frame_link'), 'Cole o link do Frame.io', limit=2000),
        'review_start_time': _text(data.get('review_start_time'), 'Informe onde a revisão começa (ex: 00:28:36:22)', limit=40),
        'old_product_name': _text(data.get('old_product_name'), 'Informe o nome do produto antigo', limit=200),
    }
    if type(data.get('transcription_enabled')) is not bool:
        raise SquadError('Informe se ativou a Transcrição no Frame')
    if task.get('price_table') and data.get('precos_conferidos') is not True:
        raise SquadError('Confirme que conferiu os valores dos potes na VSL')
    obs = _text(data.get('send_review_obs'), '', required=False)
    return fields | {'transcription_enabled': data['transcription_enabled'], 'send_review_obs': obs or None,
                     'status': 'disponivel_revisao', 'copy_id': None,
                     'sent_to_review_at': task.get('sent_to_review_at') or _now_iso()}


def _vturb(task, data):
    pitches = data.get('pitches')
    if not isinstance(pitches, list) or not 1 <= len(pitches) <= 20:
        raise SquadError('Informe o tempo do pitch (HH:MM:SS:FF)')
    clean = []
    for item in pitches:
        if not isinstance(item, dict):
            raise SquadError('Pitch inválido.')
        label = item.get('label') if isinstance(item.get('label'), str) else ''
        moment = item.get('time') if isinstance(item.get('time'), str) else ''
        if not PITCH_TIME.fullmatch(moment.strip()) or (len(pitches) > 1 and not label.strip()):
            raise SquadError('Preencha rótulo e tempo (HH:MM:SS:FF) de todos os pitches' if len(pitches) > 1
                             else 'Tempo do pitch inválido — use HH:MM:SS:FF')
        clean.append({'label': label[:120], 'time': moment.strip()})
    drive = _text(data.get('drive_link'), 'Cole o link do Drive com o Dev Code', limit=2000)
    if not re.fullmatch(r'https?://.+', drive, re.I):
        raise SquadError('Informe um link válido do Drive (http/https)')
    if data.get('vturb_configured') is not True or data.get('devcode_sent') is not True:
        raise SquadError('Marque os dois itens do checklist antes de subir no VTURB.')
    return {'status': 'no_vturb', 'approved_at': task.get('approved_at') or _now_iso(), 'pitches': clean,
            'pitch_time': clean[0]['time'], 'vturb_configured': True, 'devcode_sent': True,
            'drive_link': drive, 'drive_uploaded': True}


def perform(task_id, action, data, expected_status):
    """Executa um botão de etapa com as mesmas regras do site do Squad."""
    if not isinstance(data, dict):
        raise SquadError('Dados inválidos.')
    token, user = SESSION.token()
    task = _fetch_task(token, task_id)
    if expected_status and task.get('status') != expected_status:
        raise SquadError('Esta task mudou de etapa no Squad. A lista foi atualizada; confira antes de continuar.', 409)
    if action not in actions(task, user):
        raise SquadError('Este botão não está disponível para esta task agora.', 409)
    if action == 'iniciar':
        payload = {'prevision': _prevision(data), 'status': 'em_edicao',
                   'started_edit_at': task.get('started_edit_at') or datetime.now(BRT).date().isoformat()}
    elif action == 'corrigir_previsao':
        reason = _text(data.get('reason'), 'Explique o motivo da correção (mínimo 10 caracteres).', limit=1000)
        if len(reason) < 10:
            raise SquadError('Explique o motivo da correção (mínimo 10 caracteres).')
        delivery = _future_iso(data.get('newDelivery'), 'Informe a nova data e horário de entrega.',
                               'A nova data e horário de entrega precisam estar no futuro.')
        payload = {'prevision_corrections': {**(task.get('prevision_corrections') or {}),
                                             'edicao': {'newDelivery': delivery, 'reason': reason}}}
    elif action == 'enviar_revisao':
        payload = _send_review(task, data)
    elif action == 'concluir_alteracoes':
        payload = ({'alterations_completed': True, 'status': 'revisado'} if task['status'] == 'em_ajustes'
                   else {'alterations_completed': True})
    elif action == 'subir_vturb':
        payload = _vturb(task, data)
    else:
        raise SquadError('Ação desconhecida.')
    # Grava só se ninguém mudou a etapa entre a leitura e a gravação.
    rows = _remote(SESSION.config, 'PATCH', '/rest/v1/tasks', token=token, body=payload,
                   query={'id': f'eq.{task["id"]}', 'status': f'eq.{task["status"]}', 'select': 'id,status'},
                   prefer='return=representation')
    if not rows:
        raise SquadError('Esta task mudou no Squad enquanto você preenchia. Atualize a lista e confira.', 409)
    if action == 'iniciar':
        # A task virou trabalho: guarda o que foi combinado para o projeto nascer configurado.
        try:
            save_setup(task)
        except OSError:
            pass
        from . import esteira
        esteira.prevision_sent(task['id'])
    return {'ok': True, 'status': rows[0].get('status'), 'status_nome': STATUS_LABELS.get(rows[0].get('status'), '')}


# ------------------------------------------------------------------ material da VSL

def _folder(task_id):
    return STORAGE.current('ferramentas') / FOLDER / str(UUID(str(task_id)))


def _meta(task_id):
    for root in STORAGE.roots('ferramentas'):
        meta = root / FOLDER / str(UUID(str(task_id))) / 'material.json'
        try:
            data = json.loads(meta.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not data.get('arquivo'):
            continue
        path = meta.parent / str(data['arquivo'])
        if path.parent == meta.parent and not path.is_symlink() and path.is_file():
            return data | {'caminho': path}
    return None


def material_url(task):
    link = (task.get('vsl_link') or '').strip()
    return link if HTTP_URL.fullmatch(link) else ''


def _source_name(url):
    host = (urlparse(url).hostname or '').lower()
    if host.endswith('drive.google.com') or host.endswith('docs.google.com'):
        return 'Google Drive'
    return ('CDN · ' + host) if host else ''


def material_state(task, index=None):
    url = material_url(task)
    meta = _meta(task['id'])
    extra = {'projeto': project_of(task['id'], index), 'baixando': _active_download(task['id']),
             'origem': _source_name(url) if url else ''}
    if meta:
        return extra | {'baixado': True, 'arquivo': meta['arquivo'], 'tamanho': meta.get('tamanho'),
                        'desatualizado': bool(url) and meta.get('url') != url, 'link': url}
    return extra | {'baixado': False, 'link': url,
                    'aviso': '' if url else 'A task não tem link da VSL. Peça ao gestor para preencher o link no Squad.'}


def _file_name(task, url):
    suffix = '.mp4' if urlparse(url).path.lower().endswith('.m3u8') else (Path(urlparse(url).path).suffix.lower() or '.mp4')
    if suffix not in ('.mp4', '.mov', '.m4v', '.webm', '.mkv', '.mp3', '.wav', '.m4a'):
        suffix = '.mp4'
    base = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', '-', task.get('name') or 'VSL').strip(' .-')[:80] or 'VSL'
    return base + suffix


def _download(job, task_id, url, name, task_name):
    from . import demandas as D
    from . import ml_core as M
    folder = _folder(task_id)
    folder.mkdir(parents=True, exist_ok=True)
    previous = _meta(task_id)
    partial = folder / ('.baixando' + Path(name).suffix)
    try:
        try:
            D.fetch_to(job, url, partial, 'VSL da task')
        except requests.HTTPError as error:
            code = error.response.status_code if error.response is not None else ''
            raise ValueError(f'O link da VSL respondeu com erro {code}. Confira se o link da task no Squad ainda abre o vídeo.') from None
        except requests.RequestException:
            raise ValueError('Não foi possível baixar a VSL: o endereço do link não respondeu. Confira a internet e o link da task no Squad.') from None
        job.step = 'Conferindo o arquivo baixado'
        info = M.probe(partial)
        if not info.get('duracao'):
            raise ValueError('O arquivo baixado não é um vídeo ou áudio válido. Confira o link da VSL no Squad.')
        target = folder / name
        partial.replace(target)
        meta = {'task_id': task_id, 'task': task_name, 'url': url, 'arquivo': name, 'tamanho': target.stat().st_size,
                'duracao': info.get('duracao'), 'baixado_em': _now_iso()}
        atomic_text(folder / 'material.json', json.dumps(meta, ensure_ascii=False, indent=2))
        if previous:
            previous_path = previous['caminho']
            if previous_path.parent == folder and previous_path != target:
                try:
                    previous_path.unlink(missing_ok=True)
                except OSError:
                    pass
        job.step = 'Material pronto: ' + name
        return meta
    finally:
        partial.unlink(missing_ok=True)


def download(task_id):
    from . import ml_core as M
    token, user = SESSION.token()
    task = _fetch_task(token, task_id)
    if not _is_mine(task, user['id']) and user.get('funcao') not in ('admin', 'gestor'):
        raise SquadError('Esta task não é sua no Squad.', 403)
    url = material_url(task)
    if not url:
        raise SquadError('A task não tem link da VSL. Peça ao gestor para preencher o link no Squad.')
    from . import demandas as D
    D.check_url(url)
    save_setup(task)
    return M.submit('squad_material', 'Material do Squad: ' + (task.get('name') or 'VSL'), _download, 'download',
                    dedupe_key=task['id'], task_id=task['id'], url=url, name=_file_name(task, url),
                    task_name=task.get('name') or '').to_dict()


def material_file(task_id):
    """Caminho do material baixado. Leitura local: não precisa do Squad on-line."""
    try:
        meta = _meta(task_id)
    except ValueError:
        raise SquadError('Task inválida.') from None
    if not meta:
        raise SquadError('Baixe o material desta task antes de começar a ripagem.', 404)
    return meta


def copy_material(task_id, destination):
    """Usa o material baixado como arquivo de entrada da Troca de potes sem reenviar pelo navegador."""
    source = material_file(task_id)['caminho']
    try:
        os.link(source, destination)
    except OSError:
        shutil.copy2(source, destination)
    return source.name


# ------------------------------------------------------------------ projeto pré-configurado

def _uuid(task_id):
    try:
        return str(UUID(str(task_id)))
    except ValueError:
        raise SquadError('Task inválida.') from None


def _task_dirs(task_id):
    return [root / FOLDER / task_id for root in STORAGE.roots('ferramentas')]


def load_setup(task_id):
    """Configuração guardada da task (leitura local; não precisa do Squad on-line)."""
    task_id = _uuid(task_id)
    for folder in _task_dirs(task_id):
        try:
            data = json.loads((folder / SETUP).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get('task_id') == task_id:
            return data
    return None


def _write_setup(task_id, data):
    task_id = _uuid(task_id)
    # Fica junto do material, se ele já foi baixado em outra pasta de armazenamento.
    folder = next((f for f in _task_dirs(task_id) if (f / 'material.json').is_file() or (f / SETUP).is_file()),
                  _folder(task_id))
    atomic_text(folder / SETUP, json.dumps(data, ensure_ascii=False, indent=2))
    return data


def _number(value):
    text = format(value.normalize(), 'f')
    return text


def price_table(table):
    """Tabela de preço da task (snapshot do Squad) com o total de cada kit."""
    if not isinstance(table, dict):
        return None
    quantities, units = table.get('quantities'), table.get('unit_prices')
    if not isinstance(quantities, list) or not isinstance(units, list) or not 1 <= len(quantities) <= 6 or len(quantities) != len(units):
        return None
    kits = []
    for quantity, unit in zip(quantities, units):
        try:
            if isinstance(quantity, bool) or isinstance(unit, bool):
                raise ValueError
            quantity, unit = int(quantity), Decimal(str(unit))
        except (TypeError, ValueError, InvalidOperation):
            return None
        if not 1 <= quantity <= 99 or not unit.is_finite() or unit <= 0:
            return None
        kits.append({'quantidade': quantity, 'unitario': _number(unit), 'total': _number(unit * quantity)})
    return {'nome': str(table.get('name') or '').strip()[:60], 'kits': kits}


def _product_case(name):
    # "EREHONEY" vira "Erehoney"; nomes já escritos com maiúsculas e minúsculas ficam como estão.
    return name.title() if name.isupper() else name


def split_name(name):
    """"FUNIL VSL 03 MOD - EREHONEY" → funil "FUNIL VSL 03 MOD" e produto novo "Erehoney"."""
    name = re.sub(r'\s+', ' ', str(name or '')).strip()
    parts = re.split(r'\s+[-–—]\s+', name)
    if len(parts) < 2 or not parts[-1].strip():
        return name, ''
    return ' - '.join(parts[:-1]).strip(), _product_case(parts[-1].strip())[:80]


def project_setup(task):
    funnel, new_product = split_name(task.get('name'))
    new_product = str(task.get('funnel') or new_product).strip()[:80]
    table = price_table(task.get('price_table'))
    offer = ''
    if table and len(table['kits']) == 3:
        kits = table['kits']
        offer = ('para ' + '/'.join(str(k['quantidade']) for k in kits) + ' (' + '/'.join(k['unitario'] for k in kits)
                 + ' - ' + '/'.join(k['total'] for k in kits) + ')')
    link = (task.get('task_link') or '').strip()
    return {
        'task_id': _uuid(task['id']), 'nome': re.sub(r'\s+', ' ', str(task.get('name') or '')).strip()[:160] or 'Demanda do Squad',
        'funil': funnel[:160], 'produto_novo': new_product, 'produto_antigo': str(task.get('old_product_name') or '').strip()[:80],
        'tipo': task.get('task_type') if task.get('task_type') in TASK_TYPES else None,
        'tipo_nome': TASK_TYPES.get(task.get('task_type') or '', ''), 'prazo': task.get('deadline'),
        'obs': str(task.get('creation_obs') or '').strip()[:2000], 'tabela': table, 'oferta': offer,
        'task_link': link if HTTP_URL.fullmatch(link) else '',
    }


def save_setup(task):
    """Guarda (ou atualiza) a configuração da task, mantendo o projeto já ligado a ela."""
    previous = load_setup(task['id']) or {}
    data = project_setup(task) | {'iniciada_em': previous.get('iniciada_em') or _now_iso(), 'atualizada_em': _now_iso()}
    if previous.get('projeto'):
        data['projeto'] = previous['projeto']
    return _write_setup(task['id'], data)


def _project_index():
    from . import projetos as PROJ
    index = {}
    for folder in PROJ.all_projects():
        link = PROJ.read_meta(folder).get('squad')
        if isinstance(link, dict) and isinstance(link.get('task_id'), str):
            try:
                updated = (folder / 'transcricao_bruta.json').stat().st_mtime_ns
            except OSError:
                continue
            current = index.get(link['task_id'])
            candidate = (updated, folder)
            if current is None or candidate > current:
                index[link['task_id']] = candidate
    return {task_id: folder for task_id, (_, folder) in index.items()}


def project_of(task_id, index=None):
    """Projeto da Troca de potes ligado à task, se já existir."""
    task_id = _uuid(task_id)
    index = _project_index() if index is None else index
    if task_id in index:
        return {'pasta': index[task_id].name, 'pronto': True}
    # A pasta já existe, mas a transcrição que cria o projeto ainda está rodando. Se ela falhar
    # (ou o app fechar no meio), a task volta a mostrar o material e os botões de começar.
    name = PREPARING.get(task_id)
    return {'pasta': name, 'pronto': False} if name else None


def prevision_hint(task_id):
    """Quantidade de menções para a Previsão da task, contada pelo app na transcrição que ele já fez.

    É a mesma contagem da tela da VSL (aceita grafias parecidas do nome). Sem transcrição ou sem
    o nome do produto antigo, nada vem preenchido: o editor informa como antes.
    """
    from . import conferencia_mencoes as CM, projetos as PROJ, trocas as T
    task_id = _uuid(task_id)
    folder = _project_index().get(task_id)
    if folder is None:
        from . import ml_core as M
        starting = any(job.kind == 'squad' and job.status in ('na_fila', 'executando')
                       and (job.params.get('row') or {}).get('id') == task_id for job in list(M.JOBS.values()))
        return {'pronto': False, 'preparando': bool(PREPARING.get(task_id) or starting or _active_download(task_id))}
    from . import nome_produto as NP
    if NP.pending(folder):
        # Nome ainda não confirmado: contar com o nome da task poderia somar trechos errados.
        return {'pronto': True, 'pasta': folder.name, 'mencoes': None,
                'motivo': 'Confirme o nome do produto antigo desta VSL para o app contar as menções.'}
    try:
        plan = T.load(folder)
    except (OSError, ValueError, KeyError):
        link = PROJ.read_meta(folder).get('squad') or {}
        plan = {'produto': link.get('produto_antigo') or '', 'produto_novo': link.get('produto_novo') or '', 'itens': []}
    if plan.get('somente_valores'):
        return {'pronto': True, 'pasta': folder.name, 'mencoes': 0, 'somente_valores': True}
    if not plan.get('produto'):
        return {'pronto': True, 'pasta': folder.name, 'mencoes': None,
                'motivo': 'O app ainda não identificou o produto antigo desta VSL.'}
    if not plan.get('produto_novo'):
        plan = dict(plan, produto_novo=plan['produto'] + ' (novo)')  # só para a contagem: o nome novo não muda o resultado
    try:
        found = CM.scan(folder, plan)
    except (OSError, ValueError, KeyError):
        return {'pronto': True, 'pasta': folder.name, 'mencoes': None, 'motivo': 'Não consegui ler a transcrição desta VSL.'}
    if found.get('indisponivel'):
        return {'pronto': False, 'preparando': True}
    return {'pronto': True, 'pasta': folder.name, 'produto_antigo': plan['produto'],
            'mencoes': sum(row['status'] != 'descartada' for row in found['itens']),
            'parcial': bool(found.get('transcricao_parcial'))}


def _active_download(task_id):
    from . import ml_core as M
    for job in list(M.JOBS.values()):
        if job.kind == 'squad_material' and job.status in ('na_fila', 'executando') and job.params.get('task_id') == task_id:
            return job.id
    return ''


LINK_FIELDS = ('task_id', 'nome', 'funil', 'produto_novo', 'produto_antigo', 'tipo', 'tipo_nome', 'prazo', 'obs',
               'tabela', 'oferta', 'task_link')


PREPARING = {}  # task -> pasta do projeto enquanto a transcrição que o cria está rodando


def preparation_ended(task_id):
    try:
        PREPARING.pop(_uuid(task_id), None)
    except SquadError:
        pass


def link_project(out, task_id):
    """Liga o projeto recém-criado à task: nome da demanda e o que foi combinado nela."""
    from . import projetos as PROJ
    task_id = _uuid(task_id)
    PREPARING[task_id] = Path(out).name
    setup = load_setup(task_id) or {'task_id': task_id}
    changes = {'squad': {k: setup.get(k) for k in LINK_FIELDS}}
    if setup.get('nome'):
        changes['nome'] = setup['nome']
    PROJ.write_meta(out, **changes)
    _write_setup(task_id, setup | {'projeto': Path(out).name})


def project_info(task_id):
    """Dados para a Troca de potes abrir já configurada: task atualizada (ou a guardada), material e projeto."""
    task_id = _uuid(task_id)
    setup, warning = None, ''
    try:
        token, user = SESSION.token()
        task = _fetch_task(token, task_id)
        if _is_mine(task, user['id']) or user.get('funcao') in ('admin', 'gestor'):
            setup = save_setup(task)
    except SquadError as error:
        warning = str(error)
    setup = setup or load_setup(task_id)
    if not setup:
        raise SquadError(warning or 'Não encontrei os dados desta task. Abra as Demandas do Squad e tente de novo.', 404)
    meta = _meta(task_id)
    return {'config': {k: setup.get(k) for k in LINK_FIELDS},
            'material': {k: v for k, v in meta.items() if k != 'caminho'} if meta else None,
            'projeto': project_of(task_id), 'aviso': warning}


def local_config(folder_name):
    """Configuração do Squad guardada num projeto (para preencher preços ao reabrir)."""
    from . import projetos as PROJ
    link = PROJ.read_meta(PROJ.find(folder_name)).get('squad')
    return {'config': {k: link.get(k) for k in LINK_FIELDS} if isinstance(link, dict) and link.get('task_id') else None}


def pending():
    """Demandas iniciadas cujo material está baixando ou pronto, mas que ainda não viraram projeto."""
    from . import ml_core as M
    active = {j.params.get('task_id'): j for j in list(M.JOBS.values())
              if j.kind == 'squad_material' and j.status in ('na_fila', 'executando')}
    index, seen, rows = _project_index(), set(), []
    limit = datetime.now(timezone.utc) - timedelta(days=30)
    for root in STORAGE.roots('ferramentas'):
        base = root / FOLDER
        if not base.is_dir():
            continue
        for folder in base.iterdir():
            try:
                task_id = str(UUID(folder.name))
            except ValueError:
                continue
            if task_id in seen or not (folder / SETUP).is_file():
                continue
            seen.add(task_id)
            setup = load_setup(task_id)
            if not setup or project_of(task_id, index):
                continue
            row = {'task_id': task_id, 'nome': setup.get('nome'), 'tipo': setup.get('tipo'), 'tipo_nome': setup.get('tipo_nome') or ''}
            job, meta = active.get(task_id), _meta(task_id)
            if job:
                rows.append(row | {'estado': 'baixando', 'job': job.id, 'pct': round(job.pct or 0, 3), 'step': job.step,
                                   'quando': setup.get('atualizada_em') or ''})
            elif meta:
                try:
                    when = datetime.fromisoformat(str(meta.get('baixado_em')).replace('Z', '+00:00'))
                except ValueError:
                    continue
                if when.tzinfo is not None and when >= limit:
                    rows.append(row | {'estado': 'pronto', 'arquivo': meta['arquivo'], 'quando': meta['baixado_em']})
    return {'itens': sorted(rows, key=lambda r: r['quando'], reverse=True)}
