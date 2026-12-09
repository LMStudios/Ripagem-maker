"""Avatar HeyGen: foto + áudio → vídeo com lip-sync pela conta HeyGen do próprio editor.

Cliente MCP (Streamable HTTP) e OAuth 2.1 de cliente público escritos só com a biblioteca padrão e `requests`:
descoberta do recurso protegido (RFC 9728) → metadados do servidor de autorização (RFC 8414/OIDC) → registro
dinâmico do cliente (RFC 7591, sem segredo) → PKCE S256 → autorização no navegador → retorno capturado num
servidor local de uso único → troca do código por tokens; renovação por refresh_token.

Tokens nunca vão para parâmetros de tarefas nem para mensagens: o refresh_token fica no cofre do sistema
(segredos), por conta de editor (slot), e o access_token só na memória deste processo.
"""
import base64
import hashlib
import html
import json
import math
import re
import secrets
import socket
import threading
import time
import uuid
import wave
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

import requests

from . import ml_core as M
from . import segredos
from .progresso import DownloadProgress, phase

SERVER_URL = 'https://mcp.heygen.com/mcp/v1/'
PROTOCOL_VERSION = '2025-06-18'
CLIENT_NAME = 'Ripagem Maker'
TERMO = ('Confirmo que a pessoa que aparece na imagem autorizou, por contrato, o uso da sua imagem e da sua voz '
         'para gerar este vídeo com avatar.')
TERMO_VERSAO = '1'
ENGINES = {'heygen-avatar-6-turbo': 'Avatar 6 Turbo', 'heygen-avatar-6': 'Avatar 6 Pro'}
EXTRA_ENGINES = {'avatar_iv': 'Avatar IV'}  # só aparece se o tools/list do HeyGen ainda oferecer
DEFAULT_ENGINE = 'heygen-avatar-6-turbo'
DEFAULT_RATES = {'heygen-avatar-6-turbo': 20.0, 'heygen-avatar-6': 40.0, 'avatar_iv': 20.0}
MAX_RATE = 200.0
# Fator de custo por resolução até haver medição (4k presumido mais caro; medido depois por motor+resolução).
RESOLUTION_FACTOR = {'4k': 2.0}
POLL_ERRORS = 5  # falhas seguidas de rede toleradas ao acompanhar o vídeo
RATES = M.WS / 'heygen_taxas.json'
REQUIRED = ('create_asset_upload', 'complete_asset_upload', 'create_video_from_image', 'get_video', 'get_current_user')
DONE = {'completed', 'success', 'done', 'ready'}
FAILED = {'failed', 'error', 'canceled', 'cancelled', 'rejected'}
PORTS = tuple(range(41765, 41773))
LOGIN_TIMEOUT = 300
POLL_FIRST, POLL_STEP, POLL_MAX, POLL_TIMEOUT = 6.0, 2.0, 20.0, 1800.0
TIMEOUT = (10, 120)
MAX_SECRET = 2000

NOT_CONNECTED = 'Conecte sua conta HeyGen em Ferramentas → Avatar HeyGen.'
FAILED_PREFIX = 'O HeyGen não conseguiu gerar o vídeo'
OFFLINE = 'Não foi possível falar com o HeyGen agora (sem conexão ou serviço fora do ar). Tente de novo em instantes.'


class NotConnected(ValueError):
    def __init__(self, message=NOT_CONNECTED):
        super().__init__(message)


class _Unauthorized(Exception):
    pass


class _Expired(Exception):
    pass


_LOCK = threading.RLock()
_ACCESS = {}   # slot -> {'access_token', 'expires_at'}
_LOGINS = {}   # slot -> {'estado', 'url', 'erro', 'cancel': Event}
_TOOLS = {}    # slot -> lista do tools/list (para os motores oferecidos)
_SLOT_LOCKS = {}


def _slot_lock(slot):
    with _LOCK:
        return _SLOT_LOCKS.setdefault(slot, threading.RLock())


# ------------------------------------------------------------------ contas
def slot_for(profile):
    """Cada editor da equipe usa a própria conta HeyGen; sem login de equipe, uma conta por usuário do sistema."""
    if not profile:
        return 'heygen'
    return 'heygen:' + str(profile.get('id') or profile.get('email'))


def _vault_error(error):
    return ValueError('Não foi possível usar o cofre de credenciais para a conta HeyGen. ' + str(error))


def _load(slot):
    try:
        raw = segredos.get(slot)
    except RuntimeError as e:
        raise _vault_error(e) from None
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    return data if isinstance(data, dict) and data.get('client_id') and data.get('token_endpoint') else None


def _store(slot, data):
    keep = {k: data.get(k) for k in ('refresh_token', 'client_id', 'token_endpoint', 'resource', 'scope', 'redirect_uri')}
    text = json.dumps(keep, separators=(',', ':'))
    if len(text) > MAX_SECRET:
        keep['scope'] = None
        text = json.dumps(keep, separators=(',', ':'))
    if len(text) > MAX_SECRET:
        raise ValueError('A conta HeyGen devolveu um token grande demais para o cofre do sistema. Nada foi salvo.')
    try:
        segredos.set(slot, text)
    except RuntimeError as e:
        raise _vault_error(e) from None


def _forget(slot):
    with _LOCK:
        _ACCESS.pop(slot, None)
        _TOOLS.pop(slot, None)
    try:
        segredos.delete(slot)
    except RuntimeError as e:
        raise _vault_error(e) from None


def status(slot):
    """Sem rede: há uma conta guardada para este editor e como está o login em curso."""
    with _LOCK:
        login = _LOGINS.get(slot) or {}
        info = {'estado': login.get('estado'), 'url': login.get('url'), 'erro': login.get('erro')}
        access = _ACCESS.get(slot)
    result = {'conectado': False, 'login': info}
    try:
        creds = _load(slot)
    except ValueError as e:
        result['erro'] = str(e)
        return result
    result['conectado'] = bool(creds and (creds.get('refresh_token') or (access and access['expires_at'] > time.time())))
    return result


def logout(slot):
    with _LOCK:
        login = _LOGINS.pop(slot, None)
    if login and login.get('cancel'):
        login['cancel'].set()
    _forget(slot)


# ------------------------------------------------------------------ HTTP util
def _loopback(host):
    return host in ('localhost', '127.0.0.1', '::1')


def _safe_url(url, what='endereço'):
    """Só HTTPS (ou HTTP local, usado nos testes): tokens e arquivos nunca trafegam em texto aberto."""
    try:
        u = urlparse(str(url))
    except ValueError:
        u = None
    if not u or not u.hostname or u.username or u.password or not (u.scheme == 'https' or (u.scheme == 'http' and _loopback(u.hostname))):
        raise ValueError(f'O HeyGen devolveu um {what} inválido. Nada foi enviado.')
    return str(url)


def _http(method, url, **kw):
    kw.setdefault('timeout', TIMEOUT)
    kw.setdefault('allow_redirects', False)
    try:
        return requests.request(method, url, **kw)
    except requests.RequestException:
        raise ValueError(OFFLINE) from None


def _json(resp):
    try:
        data = resp.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _origin(url):
    u = urlparse(url)
    return f'{u.scheme}://{u.netloc}'


def _www_auth(header):
    params = {}
    for key, quoted, bare in re.findall(r'(\w+)\s*=\s*(?:"([^"]*)"|([^\s,]+))', header or ''):
        params[key.lower()] = quoted if quoted else bare
    return params


# ------------------------------------------------------------------ OAuth
def _discover():
    """Descobre o servidor de autorização a partir do 401 do servidor MCP (RFC 9728 → RFC 8414/OIDC)."""
    server = SERVER_URL
    hello = {'jsonrpc': '2.0', 'id': 0, 'method': 'initialize',
             'params': {'protocolVersion': PROTOCOL_VERSION, 'capabilities': {}, 'clientInfo': {'name': CLIENT_NAME, 'version': '1'}}}
    resp = _http('POST', server, json=hello, headers={'Accept': 'application/json, text/event-stream'})
    challenge = _www_auth(resp.headers.get('WWW-Authenticate', '')) if resp.status_code == 401 else {}
    resp.close()
    path = urlparse(server).path
    candidates = [challenge.get('resource_metadata')] if challenge.get('resource_metadata') else []
    if path and path != '/':
        candidates += [_origin(server) + '/.well-known/oauth-protected-resource' + path,
                       _origin(server) + '/.well-known/oauth-protected-resource' + path.rstrip('/')]
    candidates.append(_origin(server) + '/.well-known/oauth-protected-resource')
    prm = None
    for url in dict.fromkeys(candidates):
        r = _http('GET', _safe_url(url), headers={'Accept': 'application/json'}, allow_redirects=True)
        if r.ok and _json(r).get('authorization_servers'):
            prm = _json(r)
            break
    resource = None
    if prm:
        resource = prm.get('resource') or server
        a, b = urlparse(resource), urlparse(server)
        if (a.scheme, a.netloc) != (b.scheme, b.netloc) or not (b.path.rstrip('/') + '/').startswith(a.path.rstrip('/') + '/'):
            raise ValueError('O login do HeyGen respondeu com dados inconsistentes. Nada foi enviado.')
        issuer = str(prm['authorization_servers'][0])
    else:
        issuer = _origin(server)
    _safe_url(issuer)
    u = urlparse(issuer)
    base, ipath = _origin(issuer), u.path.rstrip('/')
    if ipath:
        urls = [f'{base}/.well-known/oauth-authorization-server{ipath}', f'{base}/.well-known/openid-configuration{ipath}',
                f'{base}{ipath}/.well-known/openid-configuration']
    else:
        urls = [f'{base}/.well-known/oauth-authorization-server', f'{base}/.well-known/openid-configuration']
    meta = None
    for url in urls:
        r = _http('GET', url, headers={'Accept': 'application/json'}, allow_redirects=True)
        if r.ok and _json(r).get('authorization_endpoint'):
            meta = _json(r)
            break
    if meta and meta.get('issuer') and str(meta['issuer']).rstrip('/') != issuer.rstrip('/'):
        raise ValueError('O login do HeyGen respondeu com dados inconsistentes. Nada foi enviado.')
    meta = meta or {'authorization_endpoint': base + '/authorize', 'token_endpoint': base + '/token', 'registration_endpoint': base + '/register'}
    for key in ('authorization_endpoint', 'token_endpoint'):
        _safe_url(meta.get(key), 'endereço de login')
    scope = challenge.get('scope') or ' '.join((prm or {}).get('scopes_supported') or []) or ' '.join(meta.get('scopes_supported') or []) or None
    if 'offline_access' in (meta.get('scopes_supported') or []) and 'offline_access' not in (scope or '').split():
        scope = ((scope or '') + ' offline_access').strip()
    return {'meta': meta, 'resource': resource, 'scope': scope, 'issuer': issuer}


def _register(meta, redirect_uri):
    url = meta.get('registration_endpoint')
    if not url:
        raise ValueError('O HeyGen não permite registrar este aplicativo automaticamente. Nada foi enviado.')
    body = {'client_name': CLIENT_NAME, 'redirect_uris': [redirect_uri], 'grant_types': ['authorization_code', 'refresh_token'],
            'response_types': ['code'], 'token_endpoint_auth_method': 'none'}
    r = _http('POST', _safe_url(url, 'endereço de login'), json=body, headers={'Accept': 'application/json'})
    data = _json(r)
    if r.status_code not in (200, 201) or not data.get('client_id'):
        raise ValueError(f'O HeyGen recusou o registro do aplicativo (HTTP {r.status_code}). Tente de novo mais tarde.')
    return str(data['client_id'])


PAGE = ('<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Ripagem Maker · HeyGen</title>'
        '<body style="font-family:system-ui,sans-serif;text-align:center;margin-top:80px;background:#111;color:#eee">'
        '<h2>{titulo}</h2><p>{texto}</p></body></html>')


class _Catcher:
    """Servidor local de uso único que recebe o retorno do navegador (127.0.0.1 e, se der, ::1)."""

    def __init__(self):
        self.got = threading.Event()
        self.finished = threading.Event()
        self.state = secrets.token_urlsafe(32)
        self.code = self.error = self.iss = None
        self.result = (False, '')
        self.servers = []
        self.port = None

    def _handler(self):
        catcher = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 10  # conexão ociosa não segura o servidor (uma requisição por vez)

            def log_message(self, *_args):
                pass

            def do_GET(self):  # noqa: N802
                url = urlparse(self.path)
                if url.path != '/callback':
                    self.send_response(404)
                    self.end_headers()
                    return
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                if catcher.got.is_set() or not secrets.compare_digest(str(q.get('state', '')), catcher.state):
                    ok, text = False, 'Este retorno de login não corresponde ao pedido em andamento. Volte ao Ripagem Maker e tente de novo.'
                else:
                    catcher.code, catcher.error, catcher.iss = q.get('code'), q.get('error'), q.get('iss')
                    catcher.got.set()
                    catcher.finished.wait(60)
                    ok, text = catcher.result
                page = PAGE.format(titulo='Conta HeyGen conectada.' if ok else 'Não foi possível conectar a conta HeyGen.',
                                   texto=html.escape('Pode voltar ao Ripagem Maker.' if ok else text))
                data = page.encode()
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(data)
        return Handler

    def start(self):
        handler = self._handler()

        class V4(HTTPServer):
            allow_reuse_address = False

        class V6(V4):
            address_family = socket.AF_INET6

        error = None
        for port in PORTS:
            try:
                first = V4(('127.0.0.1', port), handler)
            except OSError as e:
                error = e
                continue
            self.port = first.server_address[1]
            self.servers = [first]
            try:
                self.servers.append(V6(('::1', self.port), handler))
            except OSError:
                pass
            break
        if not self.servers:
            raise ValueError('As portas locais do login HeyGen estão ocupadas. Feche outras janelas de login e tente de novo.') from error
        for srv in self.servers:
            threading.Thread(target=srv.serve_forever, kwargs={'poll_interval': .2}, daemon=True).start()
        return f'http://localhost:{self.port}/callback'

    def close(self):
        servers, self.servers = self.servers, []
        for srv in servers:
            try:
                srv.shutdown()
                srv.server_close()
            except OSError:
                pass


def _set_login(slot, **values):
    with _LOCK:
        cur = _LOGINS.get(slot)
        if cur is not None:
            cur.update(values)


def login_start(slot):
    """Abre o login HeyGen no navegador; o retorno é recebido em segundo plano."""
    with _LOCK:
        cur = _LOGINS.get(slot)
        if cur and cur.get('estado') == 'aguardando' and cur.get('thread') and cur['thread'].is_alive():
            return {'estado': 'aguardando', 'url': cur['url']}
    stored = _load(slot)  # sem cofre: erro claro antes de abrir o navegador
    found = _discover()
    meta = found['meta']
    catcher = _Catcher()
    redirect_uri = catcher.start()
    try:
        if stored and stored.get('redirect_uri') == redirect_uri and stored.get('token_endpoint') == meta['token_endpoint']:
            client_id = stored['client_id']
        else:
            client_id = _register(meta, redirect_uri)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        params = {'response_type': 'code', 'client_id': client_id, 'redirect_uri': redirect_uri, 'state': catcher.state,
                  'code_challenge': challenge, 'code_challenge_method': 'S256'}
        if found['resource']:
            params['resource'] = found['resource']
        if found['scope']:
            params['scope'] = found['scope']
            if 'offline_access' in found['scope'].split():
                params['prompt'] = 'consent'
        endpoint = meta['authorization_endpoint']
        url = endpoint + ('&' if '?' in endpoint else '?') + urlencode(params)
    except BaseException:
        catcher.close()
        raise
    cancel = threading.Event()
    login = {'estado': 'aguardando', 'url': url, 'erro': None, 'cancel': cancel}
    context = {'client_id': client_id, 'redirect_uri': redirect_uri, 'verifier': verifier, 'meta': meta,
               'resource': found['resource'], 'scope': found['scope'], 'issuer': found['issuer']}
    thread = threading.Thread(target=_finish_login, args=(slot, catcher, cancel, context), daemon=True)
    login['thread'] = thread
    with _LOCK:
        old = _LOGINS.get(slot)
        if old and old.get('cancel'):
            old['cancel'].set()
        _LOGINS[slot] = login
    thread.start()
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001 - a tela também oferece o link
        pass
    return {'estado': 'aguardando', 'url': url}


def _finish_login(slot, catcher, cancel, ctx):
    deadline = time.monotonic() + LOGIN_TIMEOUT
    try:
        while not catcher.got.wait(.25):
            if cancel.is_set():
                return
            if time.monotonic() > deadline:
                _set_login(slot, estado='erro', erro='O login HeyGen não foi concluído em 5 minutos. Clique em Conectar de novo.')
                return
        try:
            if catcher.error or not catcher.code:
                raise ValueError('O login HeyGen foi recusado ou cancelado no navegador.')
            meta = ctx['meta']
            if catcher.iss and meta.get('authorization_response_iss_parameter_supported') and catcher.iss.rstrip('/') != ctx['issuer'].rstrip('/'):
                raise ValueError('O retorno do login não veio do HeyGen. Tente de novo.')
            form = {'grant_type': 'authorization_code', 'code': catcher.code, 'redirect_uri': ctx['redirect_uri'],
                    'client_id': ctx['client_id'], 'code_verifier': ctx['verifier']}
            if ctx['resource']:
                form['resource'] = ctx['resource']
            tokens = _token_request(meta['token_endpoint'], form)
            if cancel.is_set():
                raise ValueError('O login foi cancelado.')
            _store(slot, {'refresh_token': tokens.get('refresh_token'), 'client_id': ctx['client_id'], 'token_endpoint': meta['token_endpoint'],
                          'resource': ctx['resource'], 'scope': tokens.get('scope') or ctx['scope'], 'redirect_uri': ctx['redirect_uri']})
            _remember(slot, tokens)
            catcher.result = (True, '')
            _set_login(slot, estado='ok', erro=None)
        except ValueError as e:
            catcher.result = (False, str(e))
            _set_login(slot, estado='erro', erro=str(e))
        except Exception:  # noqa: BLE001
            catcher.result = (False, 'Erro inesperado no login.')
            _set_login(slot, estado='erro', erro='Erro inesperado no login HeyGen. Tente de novo.')
        finally:
            catcher.finished.set()
    finally:
        catcher.close()


def _token_request(url, form):
    r = _http('POST', _safe_url(url, 'endereço de login'), data=form, headers={'Accept': 'application/json'})
    data = _json(r)
    if r.status_code in (400, 401) and data.get('error') in ('invalid_grant', 'invalid_client', 'unauthorized_client'):
        raise NotConnected('A conta HeyGen foi desconectada (acesso expirado ou revogado). ' + NOT_CONNECTED)
    if not r.ok or not data.get('access_token'):
        raise ValueError(f'O HeyGen recusou o login (HTTP {r.status_code}). Tente conectar de novo.')
    return data


def _remember(slot, tokens):
    try:
        life = float(tokens.get('expires_in') or 3600)
    except (TypeError, ValueError):
        life = 3600.0
    with _LOCK:
        _ACCESS[slot] = {'access_token': str(tokens['access_token']), 'expires_at': time.time() + max(30.0, life)}


def _token(slot, force=False):
    """access_token válido (renova pelo refresh_token quando vence ou quando o servidor recusa)."""
    with _slot_lock(slot):
        with _LOCK:
            cur = _ACCESS.get(slot)
        if cur and not force and cur['expires_at'] - 60 > time.time():
            return cur['access_token']
        creds = _load(slot)
        if not creds or not creds.get('refresh_token'):
            with _LOCK:
                _ACCESS.pop(slot, None)
            raise NotConnected()
        form = {'grant_type': 'refresh_token', 'refresh_token': creds['refresh_token'], 'client_id': creds['client_id']}
        if creds.get('resource'):
            form['resource'] = creds['resource']
        try:
            tokens = _token_request(creds['token_endpoint'], form)
        except NotConnected:
            _forget(slot)
            raise
        if tokens.get('refresh_token') and tokens['refresh_token'] != creds['refresh_token']:
            _store(slot, creds | {'refresh_token': tokens['refresh_token']})
        _remember(slot, tokens)
        return _ACCESS[slot]['access_token']


# ------------------------------------------------------------------ MCP
class Session:
    """Uma sessão MCP reaproveitada por toda a operação (initialize uma vez)."""

    def __init__(self, slot):
        self.slot, self.sid, self.version, self.n = slot, None, None, 0
        self.ready = False

    def _headers(self):
        h = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream',
             'Authorization': 'Bearer ' + _token(self.slot)}
        if self.sid:
            h['Mcp-Session-Id'] = self.sid
        if self.version:
            h['MCP-Protocol-Version'] = self.version
        return h

    def _post(self, message):
        resp = _http('POST', SERVER_URL, json=message, headers=self._headers(), stream=True)
        try:
            if resp.status_code == 401:
                raise _Unauthorized()
            if resp.status_code == 404 and self.sid:
                raise _Expired()
            if resp.status_code == 202 or 'id' not in message:
                if resp.status_code >= 400:
                    raise ValueError(f'O HeyGen recusou a conexão (HTTP {resp.status_code}).')
                return None, resp.headers
            ctype = resp.headers.get('Content-Type', '').split(';')[0].strip().lower()
            if resp.status_code >= 400:
                data = _json(resp) if ctype == 'application/json' else {}
                detail = ((data.get('error') or {}) if isinstance(data.get('error'), dict) else {}).get('message')
                raise ValueError(f'O HeyGen recusou o pedido (HTTP {resp.status_code})' + (f': {detail}' if detail else '.'))
            if ctype == 'text/event-stream':
                reply = self._sse(resp, message['id'])
            else:
                try:
                    reply = resp.json()
                except ValueError:
                    reply = None
                if isinstance(reply, list):
                    reply = next((m for m in reply if isinstance(m, dict) and m.get('id') == message['id']), None)
            if not isinstance(reply, dict):
                raise ValueError('O HeyGen respondeu num formato inesperado. Tente de novo.')
            return reply, resp.headers
        finally:
            resp.close()

    @staticmethod
    def _sse(resp, wanted):
        data = []

        def dispatch():
            if not data:
                return None
            text = '\n'.join(data)
            data.clear()
            try:
                msg = json.loads(text)
            except ValueError:
                return None
            for m in msg if isinstance(msg, list) else [msg]:
                if isinstance(m, dict) and m.get('id') == wanted and ('result' in m or 'error' in m):
                    return m
            return None
        try:
            for raw in resp.iter_lines(chunk_size=1024):
                line = raw.decode('utf-8', 'replace') if isinstance(raw, bytes) else raw
                if line == '':
                    found = dispatch()
                    if found:
                        return found
                elif line.startswith('data:'):
                    data.append(line[5:][1:] if line[5:].startswith(' ') else line[5:])
        except requests.RequestException:
            raise ValueError(OFFLINE) from None
        return dispatch()

    def _rpc(self, method, params):
        self.n += 1
        reply, headers = self._post({'jsonrpc': '2.0', 'id': self.n, 'method': method, 'params': params})
        if 'error' in reply:
            err = reply['error'] if isinstance(reply['error'], dict) else {'message': str(reply['error'])}
            raise ValueError('O HeyGen recusou o pedido: ' + str(err.get('message') or 'erro desconhecido') + '.')
        return reply.get('result') or {}, headers

    def initialize(self):
        self.sid = self.version = None
        result, headers = self._rpc('initialize', {'protocolVersion': PROTOCOL_VERSION, 'capabilities': {},
                                                   'clientInfo': {'name': CLIENT_NAME, 'version': '1'}})
        self.sid = headers.get('Mcp-Session-Id') or None
        self.version = str(result.get('protocolVersion') or PROTOCOL_VERSION)
        self._post({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        self.ready = True

    def request(self, method, params=None):
        """Chamada com uma nova tentativa: 401 → renova o token; 404 com sessão → nova sessão."""
        refreshed = renewed = False
        while True:
            try:
                if not self.ready:
                    self.initialize()
                return self._rpc(method, params or {})[0]
            except _Unauthorized:
                if refreshed:
                    raise NotConnected() from None
                refreshed = True
                _token(self.slot, force=True)
            except _Expired:
                if renewed:
                    raise ValueError('A sessão com o HeyGen expirou de novo. Tente novamente em instantes.') from None
                renewed = True
                self.ready = False

    def tools(self):
        found, cursor = [], None
        for _ in range(20):
            result = self.request('tools/list', {'cursor': cursor} if cursor else {})
            found += [t for t in result.get('tools') or [] if isinstance(t, dict)]
            cursor = result.get('nextCursor')
            if not cursor:
                break
        with _LOCK:
            _TOOLS[self.slot] = found
        return found

    def call(self, name, arguments):
        return _extract(self.request('tools/call', {'name': name, 'arguments': arguments}))

    def close(self):
        if not self.sid:
            return
        try:
            requests.delete(SERVER_URL, headers={'Mcp-Session-Id': self.sid, 'Authorization': 'Bearer ' + _token(self.slot)}, timeout=(5, 5))
        except (requests.RequestException, ValueError):
            pass
        self.sid = None


# ------------------------------------------------------------------ leitura dos resultados
def _text_of(value):
    if isinstance(value, dict):
        return _text_of(value.get('message') or value.get('detail') or value.get('error') or value.get('code') or '')
    if isinstance(value, list):
        return '; '.join(filter(None, (_text_of(v) for v in value)))
    return '' if value is None or value is True else str(value)


def _extract(result):
    """Resultado de tools/call → dict, com erros do MCP e erros “suaves” do HeyGen virando ValueError."""
    if not isinstance(result, dict):
        return {}
    texts = [b.get('text') for b in result.get('content') or [] if isinstance(b, dict) and b.get('text')]
    sc = result.get('structuredContent')
    if result.get('isError') is True:
        msg = (texts[0] if texts else '') or _text_of(sc if isinstance(sc, dict) else '') or 'erro desconhecido'
        try:
            msg = _text_of(json.loads(msg)) or msg
        except (ValueError, TypeError):
            pass
        raise ValueError('O HeyGen recusou: ' + str(msg)[:500])
    data = None
    if isinstance(sc, dict) and sc:
        data = sc
    elif texts:
        try:
            data = json.loads(texts[0])
        except ValueError:
            return {'_text': texts[0]}
    if not isinstance(data, dict):
        return {}
    for _ in range(3):
        err = data.get('error')
        if err is True or data.get('error_code') or (isinstance(err, (dict, str)) and err and not any(k in data for k in ('data', 'result', 'status'))):
            msg = _text_of(data.get('message')) or _text_of(err) or _text_of(data.get('error_code')) or 'erro desconhecido'
            raise ValueError('O HeyGen recusou: ' + msg[:500])
        inner = next((data[k] for k in ('data', 'result', 'response') if isinstance(data.get(k), dict)), None)
        if inner is None:
            break
        data = inner
    return data


def _norm(key):
    return str(key).lower().replace('_', '').replace('-', '')


def _find(data, *names, kind=None, depth=3):
    """Primeiro valor não vazio entre as chaves pedidas, das mais rasas às mais fundas (nome por nome)."""
    targets = [_norm(n) for n in names]
    level = [data]
    for _ in range(depth + 1):
        for target in targets:
            for cur in level:
                if not isinstance(cur, dict):
                    continue
                for k, v in cur.items():
                    if _norm(k) != target or v in (None, '', [], {}):
                        continue
                    if kind is None and isinstance(v, (dict, list)):
                        continue
                    if kind is not None and not isinstance(v, kind):
                        continue
                    return v
        nxt = []
        for cur in level:
            if isinstance(cur, dict):
                nxt += [v for v in cur.values() if isinstance(v, (dict, list))]
            elif isinstance(cur, list):
                nxt += [v for v in cur if isinstance(v, (dict, list))]
        level = nxt
        if not level:
            break
    return None


def _number(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and math.isfinite(value):
        return float(value)
    if isinstance(value, str):
        try:
            v = float(value.replace(',', '.'))
            return v if math.isfinite(v) else None
        except ValueError:
            return None
    if isinstance(value, dict):
        for key in ('remaining', 'balance', 'available', 'amount', 'value'):
            v = _number(value.get(key))
            if v is not None:
                return v
    return None


def _credits(user):
    """Saldo: um total explícito vence; só soma premium + avulsos quando não há total (sem contar duas vezes)."""
    for key in ('remaining_credits', 'credits_remaining', 'total_credits_remaining', 'remaining_quota', 'credits', 'credit_balance', 'balance'):
        raw = _find(user, key, kind=(int, float, str, dict))
        value = _number(raw)
        if value is not None:
            return value
    parts = [_number(_find(user, key, kind=(int, float, str, dict))) for key in ('premium_credits', 'add_on_credits')]
    parts = [p for p in parts if p is not None]
    if parts:
        return float(sum(parts))
    return _number(_find(user, 'remaining', kind=(int, float, str)))


def _profile(user):
    first = _find(user, 'first_name', kind=str) or ''
    last = _find(user, 'last_name', kind=str) or ''
    name = (first + ' ' + last).strip() or _find(user, 'name', 'username', kind=str) or ''
    plan = _find(user, 'plan', 'plan_name', 'subscription', kind=(str, dict))
    if isinstance(plan, dict):
        plan = _find(plan, 'name', 'plan_name', 'type', kind=str)
    return {'email': _find(user, 'email', kind=str) or '', 'nome': name, 'plano': plan or '', 'creditos': _credits(user)}


# ------------------------------------------------------------------ conta, motores, custo
def account(slot):
    sess = Session(slot)
    try:
        info = _profile(sess.call('get_current_user', {}))
    finally:
        sess.close()
    return {'conectado': True} | info


def diagnose(slot):
    sess = Session(slot)
    try:
        names = [str(t.get('name')) for t in sess.tools()]
    finally:
        sess.close()
    missing = [n for n in REQUIRED if n not in names]
    return {'ok': not missing, 'faltando': missing, 'ferramentas': names}


def _schema_values(tools):
    tool = next((t for t in tools or [] if t.get('name') == 'create_video_from_image'), None)
    props = ((tool or {}).get('inputSchema') or (tool or {}).get('input_schema') or {}).get('properties') or {}

    def walk(schema, out, depth=0):
        if not isinstance(schema, dict) or depth > 6:
            return out
        out.update(v for v in schema.get('enum') or [] if isinstance(v, str))
        if isinstance(schema.get('const'), str):
            out.add(schema['const'])
        inner = (schema.get('properties') or {}).get('type')
        if inner:
            walk(inner, out, depth + 1)
        for key in ('anyOf', 'oneOf', 'allOf'):
            for sub in schema.get(key) or []:
                walk(sub, out, depth + 1)
        return out
    return walk(props.get('engine'), set()), walk(props.get('resolution'), set())


def engines(slot=None):
    with _LOCK:
        tools = _TOOLS.get(slot) if slot else None
    offered, resolutions = _schema_values(tools) if tools else (set(), set())
    labels = ENGINES | EXTRA_ENGINES
    ids = [e for e in ENGINES if not offered or e in offered] + [e for e in EXTRA_ENGINES if e in offered]
    if not ids:
        ids = list(ENGINES)
    result = []
    for eid in ids:
        res = ['720p', '1080p']
        if eid == 'avatar_iv' and '4k' in resolutions:
            res.append('4k')
        result.append({'id': eid, 'nome': labels[eid], 'resolucoes': res, 'menos_movimento': eid.startswith('heygen-avatar-6')})
    return result


def _measured():
    try:
        data = json.loads(Path(RATES).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    rates = data.get('rates') if isinstance(data, dict) else None
    out = {}
    for key, value in (rates or {}).items() if isinstance(rates, dict) else ():
        v = _number(value)
        if key.split('@')[0] in DEFAULT_RATES and v is not None and 0 < v < MAX_RATE:
            out[key] = v
    return out


def _rate_key(engine, resolution=None):
    return f'{engine}@{resolution}' if resolution in RESOLUTION_FACTOR else engine


def rate(engine, resolution=None):
    """Créditos por minuto: o medido nesta máquina (por motor e resolução), senão a referência (Turbo 20, Pro 40)."""
    measured = _measured()
    if resolution in RESOLUTION_FACTOR:
        found = measured.get(_rate_key(engine, resolution))
        if found:
            return found
        return rate(engine) * RESOLUTION_FACTOR[resolution]
    return measured.get(engine) or DEFAULT_RATES.get(engine, max(DEFAULT_RATES.values()))


def estimate(seconds, engine, copies=1, resolution=None):
    try:
        seconds = float(seconds)
    except (TypeError, ValueError):
        seconds = 0.0
    if not math.isfinite(seconds) or seconds < 0:
        seconds = 0.0
    copies = max(1, int(copies or 1))
    return copies * max(1, math.ceil(round(seconds / 60 * rate(engine, resolution), 6)))


def _learn(engine, used, seconds, resolution=None):
    if engine not in DEFAULT_RATES or not used or used <= 0 or not seconds or seconds <= 0:
        return None
    value = used / (seconds / 60)
    if not 0 < value < MAX_RATE:
        return None
    rates = _measured()
    rates[_rate_key(engine, resolution)] = round(value, 3)
    path = Path(RATES)
    tmp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps({'rates': rates}, indent=2), encoding='utf-8')
        tmp.replace(path)
    except OSError:
        return None
    finally:
        tmp.unlink(missing_ok=True)
    return value


# ------------------------------------------------------------------ mídia
def sniff(path):
    """Formato real pelos primeiros bytes (o HeyGen ignora a extensão)."""
    with open(path, 'rb') as f:
        h = f.read(32)
    if h[:3] == b'\xff\xd8\xff':
        return 'jpeg'
    if h[:8] == b'\x89PNG\r\n\x1a\n':
        return 'png'
    if h[:4] == b'RIFF' and h[8:12] == b'WEBP':
        return 'webp'
    if h[:4] == b'RIFF' and h[8:12] == b'WAVE':
        return 'wav'
    if h[:3] == b'ID3':
        return 'mp3'
    if len(h) > 1 and h[0] == 0xFF and (h[1] & 0xF6) == 0xF0:
        return 'aac'
    if len(h) > 1 and h[0] == 0xFF and (h[1] & 0xE0) == 0xE0:
        return 'mp3'
    if h[4:8] == b'ftyp':
        return 'heic' if h[8:12] in (b'heic', b'heix', b'hevc', b'mif1', b'msf1') else 'mp4'
    return 'desconhecido'


def _temp(dest, label, ext):
    return dest.with_name(f'{dest.stem}.{label}.parcial.{ext}')


def _prepare_image(job, image, dest, temps):
    kind = sniff(image)
    if kind in ('jpeg', 'png'):
        return Path(image), 'image/' + kind
    out = _temp(dest, 'foto', 'png')
    temps.append(out)
    try:
        M.run_proc(job, [M.FFMPEG, '-v', 'error', '-y', '-i', str(image), '-frames:v', '1', '-map_metadata', '-1', '-c:v', 'png', str(out)])
    except RuntimeError:
        raise ValueError('Não consegui converter a foto para PNG. Salve a imagem como JPG ou PNG e envie de novo. Nenhum crédito foi usado.') from None
    if not out.is_file() or sniff(out) != 'png':
        raise ValueError('Não consegui converter a foto para PNG. Salve a imagem como JPG ou PNG e envie de novo. Nenhum crédito foi usado.')
    return out, 'image/png'


def _prepare_audio(job, audio, dest, temps, mp3=False):
    """WAV PCM mono 48 kHz sem metadados (sem atraso de codificador); MP3 limpo só se o HeyGen recusar o WAV."""
    out = _temp(dest, 'audio', 'mp3' if mp3 else 'wav')
    temps.append(out)
    codec = (['-codec:a', 'libmp3lame', '-b:a', '320k', '-ar', '44100', '-id3v2_version', '0', '-write_id3v1', '0'] if mp3
             else ['-ac', '1', '-ar', '48000', '-c:a', 'pcm_s16le', '-bitexact'])
    try:
        M.run_proc(job, [M.FFMPEG, '-v', 'error', '-y', '-i', str(audio), '-map', '0:a:0', '-vn', '-map_metadata', '-1', *codec, str(out)])
    except RuntimeError:
        raise ValueError('Não consegui preparar o áudio (o arquivo tem uma faixa de áudio?). Nenhum crédito foi usado.') from None
    if not out.is_file() or sniff(out) != ('mp3' if mp3 else 'wav'):
        raise ValueError('Não consegui preparar o áudio para o HeyGen. Nenhum crédito foi usado.')
    return out, 'audio/mpeg' if mp3 else 'audio/wav'


def _wav_seconds(path):
    try:
        with wave.open(str(path), 'rb') as w:
            return w.getnframes() / float(w.getframerate())
    except (OSError, wave.Error, EOFError, ZeroDivisionError):
        return None


def _rejected_type(error):
    return 'type not supported' in str(error).lower() or 'unsupported file type' in str(error).lower()


def _upload(sess, job, path, ctype, label):
    size = Path(path).stat().st_size
    job.step = f'Enviando {label} para o HeyGen ({max(1, size // 1024)} KB)'
    res = sess.call('create_asset_upload', {'filename': Path(path).name, 'contentType': ctype, 'sizeBytes': size})
    asset = _find(res, 'asset_id', 'assetId', kind=(str, int))
    target = _find(res, 'upload_url', 'uploadUrl', kind=str)
    headers = _find(res, 'upload_headers', 'uploadHeaders', kind=dict) or {'Content-Type': ctype}
    if not asset or not target:
        raise ValueError('O HeyGen respondeu de um jeito inesperado ao preparar o envio. Nenhum crédito foi usado.')
    headers = {str(k): str(v) for k, v in headers.items() if str(k).lower() not in ('content-length', 'authorization', 'host')}
    headers['Content-Length'] = str(size)
    with open(path, 'rb') as f:
        r = _http('PUT', _safe_url(target, 'endereço de envio'), data=f, headers=headers, timeout=(20, 600))
    r.close()
    if r.status_code not in (200, 201, 204):
        raise ValueError(f'O envio do {label} para o HeyGen falhou (HTTP {r.status_code}). Nenhum crédito foi usado.')
    if job.cancel:
        raise M.Cancelled()
    done = sess.call('complete_asset_upload', {'assetId': asset})
    url = _find(done, 'url', 'asset_url', 'assetUrl', kind=str)
    return {'id': str(asset), 'url': url}


def _audio_ref(asset):
    return {'audioUrl': asset['url']} if asset['url'] else {'audioAssetId': asset['id']}


def _wait(sess, job, video_id):
    """Acompanha o vídeo no HeyGen até ficar pronto (só aceita status de conclusão com link)."""
    phase(job, 'heygen', 'HeyGen gerando o vídeo')
    start = time.monotonic()
    delay = POLL_FIRST
    failures = 0
    while True:
        if job.cancel:
            raise M.Cancelled()
        try:
            info = sess.call('get_video', {'videoId': video_id})
            failures = 0
        except NotConnected:
            raise
        except ValueError as e:
            if str(e).startswith(FAILED_PREFIX):
                raise
            failures += 1
            if failures >= POLL_ERRORS or time.monotonic() - start > POLL_TIMEOUT:
                raise
            info = {}
        state = str(_find(info, 'status', 'state', kind=str) or '').lower()
        url = _find(info, 'video_url', 'videoUrl', 'url', kind=str)
        if state in DONE and url:
            return url
        if state in FAILED:
            detail = _text_of(_find(info, 'error_message', 'message', 'error', 'reason', 'detail', kind=(str, dict)))
            raise ValueError(FAILED_PREFIX + (f': {detail[:400]}' if detail else '.'))
        elapsed = time.monotonic() - start
        if elapsed > POLL_TIMEOUT:
            raise ValueError('O HeyGen ainda não terminou depois de 30 minutos. O vídeo continua na sua conta: use “Retomar” mais tarde para baixá-lo sem gastar créditos de novo.')
        job.step = f'HeyGen gerando o vídeo ({state or "na fila"}) · {int(elapsed // 60)} min {int(elapsed % 60):02d} s'
        end = time.monotonic() + delay
        while time.monotonic() < end:
            if job.cancel:
                raise M.Cancelled()
            time.sleep(min(.25, max(0, end - time.monotonic())))
        delay = min(delay + POLL_STEP, POLL_MAX)


def _get_following(url, limit=5):
    """GET em streaming seguindo redirecionamentos à mão: cada destino passa por _safe_url (nunca HTTP aberto)."""
    url = _safe_url(url, 'link do vídeo')
    for _ in range(limit + 1):
        r = requests.get(url, stream=True, timeout=(20, 120), allow_redirects=False)
        if r.status_code in (301, 302, 303, 307, 308) and r.headers.get('Location'):
            target = urljoin(url, r.headers['Location'])
            r.close()
            url = _safe_url(target, 'link do vídeo')
            continue
        return r
    raise ValueError('O link do vídeo do HeyGen redirecionou vezes demais. Use “Retomar” para tentar de novo.')


def _download(job, url, dest):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = _temp(dest, 'video', dest.suffix.lstrip('.') or 'mp4')
    try:
        try:
            with _get_following(url) as r:
                if r.status_code != 200:
                    raise ValueError(f'Não foi possível baixar o vídeo do HeyGen (HTTP {r.status_code}). Use “Retomar” para tentar de novo.')
                progress = DownloadProgress(job, 'o vídeo do HeyGen', r.headers)
                with partial.open('wb') as f:
                    for chunk in r.iter_content(1 << 16):
                        if job.cancel:
                            raise M.Cancelled()
                        if chunk:
                            f.write(chunk)
                            progress.add(len(chunk))
                progress.update(force=True)
        except requests.RequestException:
            raise ValueError('O download do vídeo do HeyGen foi interrompido. Use “Retomar” para tentar de novo.') from None
        if partial.stat().st_size <= 0:
            raise ValueError('O HeyGen entregou um arquivo vazio. Use “Retomar” para tentar de novo.')
        partial.replace(dest)
    finally:
        partial.unlink(missing_ok=True)
    return dest


def _balance(sess):
    try:
        return _credits(sess.call('get_current_user', {}))
    except NotConnected:
        raise
    except ValueError:
        return None


def _check_tools(sess):
    names = {str(t.get('name')) for t in sess.tools()}
    missing = [n for n in REQUIRED if n not in names]
    if missing:
        raise ValueError('O HeyGen mudou a API: faltam as ferramentas ' + ', '.join(missing)
                         + '. Atualize o Ripagem Maker ou avise o suporte. Nenhum crédito foi usado.')


def generate(job, slot, image, audio, dest, *, engine, aspect, resolution, less_motion=False, title='', on_created=None):
    """Foto + áudio → MP4 em `dest`. on_created(video_id) é chamado logo após a criação (para retomar depois)."""
    image, audio, dest = Path(image), Path(audio), Path(dest)
    if engine not in ENGINES and engine not in EXTRA_ENGINES:
        raise ValueError('Motor de avatar inválido.')
    if aspect not in ('16:9', '9:16'):
        raise ValueError('Proporção inválida: use 16:9 ou 9:16.')
    for f, what in ((image, 'A foto'), (audio, 'O áudio')):
        if not f.is_file() or f.stat().st_size <= 0:
            raise ValueError(f'{what} não foi encontrad{"a" if what.startswith("A ") else "o"}. Envie de novo.')
    temps = []
    sess = Session(slot)
    try:
        job.step = 'Conectando ao HeyGen'
        _check_tools(sess)
        offered = {e['id']: e for e in engines(slot)}
        if engine not in offered:
            raise ValueError('Este motor de avatar não está disponível na sua conta HeyGen. Escolha outro.')
        if resolution not in offered[engine]['resolucoes']:
            raise ValueError('Resolução inválida para este motor.')
        before = _balance(sess)
        if before is not None and before <= 0:
            raise ValueError('Sua conta HeyGen está sem créditos. Nada foi gerado.')
        job.step, job.pct = 'Preparando a foto e o áudio', .02
        photo, photo_type = _prepare_image(job, image, dest, temps)
        sound, sound_type = _prepare_audio(job, audio, dest, temps)
        seconds = _wav_seconds(sound)
        if job.cancel:
            raise M.Cancelled()
        img = _upload(sess, job, photo, photo_type, 'foto')
        job.pct = .05
        try:
            aud = _upload(sess, job, sound, sound_type, 'áudio')
            mp3 = False
        except ValueError as e:
            if not _rejected_type(e):
                raise
            sound, sound_type = _prepare_audio(job, audio, dest, temps, mp3=True)
            aud, mp3 = _upload(sess, job, sound, sound_type, 'áudio'), True
        job.pct = .08
        payload = {'image': {'type': 'url', 'url': img['url']} if img['url'] else {'type': 'asset_id', 'asset_id': img['id']},
                   'resolution': resolution, 'aspectRatio': aspect,
                   'title': (str(title).strip() or f'{image.stem} + {audio.stem}')[:100],
                   'engine': {'type': engine}}
        if less_motion and engine.startswith('heygen-avatar-6'):
            payload['motionExpressiveness'] = 'less'
        if job.cancel:
            raise M.Cancelled()
        job.step = 'Criando o vídeo no HeyGen'
        try:
            created = sess.call('create_video_from_image', payload | _audio_ref(aud))
        except ValueError as e:
            if mp3 or not _rejected_type(e):
                raise
            sound, sound_type = _prepare_audio(job, audio, dest, temps, mp3=True)
            aud = _upload(sess, job, sound, sound_type, 'áudio')
            created = sess.call('create_video_from_image', payload | _audio_ref(aud))
        video_id = _find(created, 'video_id', 'videoId', kind=(str, int)) or (created.get('id') if isinstance(created.get('id'), (str, int)) else None)
        if not video_id:
            raise ValueError('O HeyGen não devolveu o código do vídeo. Confira na sua conta HeyGen antes de gerar de novo.')
        video_id = str(video_id)
        if on_created:
            try:
                on_created(video_id)
            except Exception as e:  # noqa: BLE001 - o vídeo já foi cobrado: seguir baixando é melhor que perdê-lo
                if hasattr(job, 'log'):
                    job.log.append(f'Não foi possível registrar o vídeo {video_id}: {type(e).__name__}')
        url = _wait(sess, job, video_id)
        _download(job, url, dest)
        job.step = 'Conferindo o saldo de créditos'
        after = _balance(sess)
        used = round(before - after, 3) if before is not None and after is not None and before >= after else None
        if used and seconds:
            _learn(engine, used, seconds, resolution)
        job.pct, job.step = 1.0, 'Vídeo do HeyGen pronto'
        return {'video_id': video_id, 'arquivo': str(dest), 'creditos_antes': before, 'creditos_depois': after, 'creditos_usados': used}
    finally:
        sess.close()
        for f in temps:
            Path(f).unlink(missing_ok=True)


def resume(job, slot, video_id, dest):
    """Baixa um vídeo já criado (pelo código salvo), sem gerar nem cobrar de novo."""
    video_id = str(video_id or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', video_id):
        raise ValueError('Código do vídeo HeyGen inválido.')
    sess = Session(slot)
    try:
        job.step = 'Conectando ao HeyGen'
        url = _wait(sess, job, video_id)
        _download(job, url, dest)
        after = _balance(sess)
        job.pct, job.step = 1.0, 'Vídeo do HeyGen pronto'
        return {'video_id': video_id, 'arquivo': str(dest), 'creditos_antes': None, 'creditos_depois': after, 'creditos_usados': None}
    finally:
        sess.close()


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')
