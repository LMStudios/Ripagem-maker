"""Avatar HeyGen: cliente MCP + OAuth contra um HeyGen falso local, rotas da ferramenta e consentimento."""
import base64
import hashlib
import json
import secrets
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlencode, urlparse
from urllib.request import ProxyHandler, Request, build_opener

from plataforma import armazenamento as S
from plataforma import ferramentas_api as FERR
from plataforma import heygen as H
from plataforma import ml_core as M

VIDEO = b'\x00\x00\x00\x18ftypmp42' + b'v' * 5000
OPENER = build_opener(ProxyHandler({}))


class FakeHeyGen:
    """HeyGen falso: OAuth (PRM, AS, registro, autorização, token) + MCP Streamable HTTP + upload e download."""

    def __init__(self):
        self.clients, self.codes, self.access, self.refresh = {}, {}, set(), {}
        self.sessions, self.expired = set(), set()
        self.assets, self.puts, self.payloads, self.calls = {}, [], [], []
        self.polls, self.videos = {}, {}
        self.credits = {'premium': 100.0, 'add_on': 20.0}
        self.cost = 2.0
        self.reject_wav = False
        self.missing = set()
        self.fail_video = False
        self.authorize_query = None
        self.n = 0
        self.lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def json(self, code, body, headers=None):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(data)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):  # noqa: N802
                fake.handle_get(self)

            def do_POST(self):  # noqa: N802
                fake.handle_post(self)

            def do_PUT(self):  # noqa: N802
                fake.handle_put(self)

            def do_DELETE(self):  # noqa: N802
                self.send_response(200)
                self.send_header('Content-Length', '0')
                self.end_headers()

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.base = f'http://127.0.0.1:{self.server.server_port}'
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    # ---------------------------------------------------------------- OAuth
    def handle_get(self, h):
        url = urlparse(h.path)
        if url.path == '/.well-known/oauth-protected-resource/mcp/v1/':
            return h.json(200, {'resource': self.base + '/mcp/v1/', 'authorization_servers': [self.base], 'scopes_supported': ['mcp:tools']})
        if url.path == '/.well-known/oauth-authorization-server':
            return h.json(200, {'issuer': self.base, 'authorization_endpoint': self.base + '/authorize', 'token_endpoint': self.base + '/token',
                                'registration_endpoint': self.base + '/register', 'scopes_supported': ['mcp:tools', 'offline_access'],
                                'code_challenge_methods_supported': ['S256']})
        if url.path == '/authorize':
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            self.authorize_query = q
            client = self.clients.get(q.get('client_id'))
            if not client or q.get('redirect_uri') not in client['redirect_uris'] or q.get('code_challenge_method') != 'S256':
                return h.json(400, {'error': 'invalid_request'})
            code = secrets.token_hex(8)
            self.codes[code] = q
            h.send_response(302)
            h.send_header('Location', q['redirect_uri'] + '?' + urlencode({'code': code, 'state': q['state']}))
            h.send_header('Content-Length', '0')
            h.end_headers()
            return
        if url.path.startswith('/video/'):
            h.send_response(200)
            h.send_header('Content-Type', 'video/mp4')
            h.send_header('Content-Length', str(len(VIDEO)))
            h.end_headers()
            h.wfile.write(VIDEO)
            return
        h.json(404, {'error': 'not found'})

    def token(self, h):
        form = {k: v[0] for k, v in parse_qs(h.rfile.read(int(h.headers['Content-Length'])).decode()).items()}
        if form.get('grant_type') == 'authorization_code':
            q = self.codes.pop(form.get('code'), None)
            challenge = base64.urlsafe_b64encode(hashlib.sha256(form.get('code_verifier', '').encode()).digest()).rstrip(b'=').decode()
            if not q or q['code_challenge'] != challenge or q['redirect_uri'] != form.get('redirect_uri') or q['client_id'] != form.get('client_id'):
                return h.json(400, {'error': 'invalid_grant'})
            client = form['client_id']
        elif form.get('grant_type') == 'refresh_token':
            client = self.refresh.pop(form.get('refresh_token'), None)
            if client is None or client != form.get('client_id'):
                return h.json(400, {'error': 'invalid_grant'})
        else:
            return h.json(400, {'error': 'unsupported_grant_type'})
        access, refresh = 'at-' + secrets.token_hex(8), 'rt-' + secrets.token_hex(8)
        self.access.add(access)
        self.refresh[refresh] = client
        h.json(200, {'access_token': access, 'token_type': 'Bearer', 'expires_in': 3600, 'refresh_token': refresh, 'scope': 'mcp:tools offline_access'})

    # ---------------------------------------------------------------- MCP
    def handle_post(self, h):
        path = urlparse(h.path).path
        if path == '/register':
            body = json.loads(h.rfile.read(int(h.headers['Content-Length'])))
            cid = f'cli-{len(self.clients)}'
            self.clients[cid] = body
            return h.json(201, {'client_id': cid, **body})
        if path == '/token':
            return self.token(h)
        if path != '/mcp/v1/':
            return h.json(404, {})
        msg = json.loads(h.rfile.read(int(h.headers['Content-Length'])))
        auth = h.headers.get('Authorization', '')
        if not auth.startswith('Bearer ') or auth[7:] not in self.access:
            h.send_response(401)
            h.send_header('WWW-Authenticate', f'Bearer resource_metadata="{self.base}/.well-known/oauth-protected-resource/mcp/v1/", scope="mcp:tools"')
            h.send_header('Content-Length', '0')
            h.end_headers()
            return
        sid = h.headers.get('Mcp-Session-Id')
        if msg.get('method') == 'initialize':
            with self.lock:
                self.n += 1
                sid = f's{self.n}'
                self.sessions.add(sid)
            return h.json(200, {'jsonrpc': '2.0', 'id': msg['id'], 'result': {'protocolVersion': '2025-06-18', 'capabilities': {'tools': {}},
                                                                            'serverInfo': {'name': 'fake'}}}, {'Mcp-Session-Id': sid})
        if sid in self.expired or sid not in self.sessions:
            return h.json(404, {'jsonrpc': '2.0', 'error': {'code': -32001, 'message': 'Session not found'}})
        if h.headers.get('MCP-Protocol-Version') != '2025-06-18':
            return h.json(400, {'error': 'protocol'})
        if 'id' not in msg:
            h.send_response(202)
            h.send_header('Content-Length', '0')
            h.end_headers()
            return
        if msg['method'] == 'tools/list':
            tools = [{'name': n, 'inputSchema': {'type': 'object'}} for n in H.REQUIRED if n not in self.missing]
            for t in tools:
                if t['name'] == 'create_video_from_image':
                    t['inputSchema'] = {'type': 'object', 'properties': {
                        'engine': {'type': 'object', 'properties': {'type': {'type': 'string', 'enum': ['heygen-avatar-6-turbo', 'heygen-avatar-6']}}},
                        'resolution': {'type': 'string', 'enum': ['720p', '1080p']}}}
            return h.json(200, {'jsonrpc': '2.0', 'id': msg['id'], 'result': {'tools': tools}})
        name, args = msg['params']['name'], msg['params'].get('arguments') or {}
        self.calls.append(name)
        sse, result = self.tool(name, args)
        reply = {'jsonrpc': '2.0', 'id': msg['id'], 'result': result}
        if not sse:
            return h.json(200, reply)
        h.send_response(200)
        h.send_header('Content-Type', 'text/event-stream')
        h.end_headers()
        note = {'jsonrpc': '2.0', 'method': 'notifications/progress', 'params': {'progressToken': 1, 'progress': 1}}
        h.wfile.write(b'event: message\ndata: ' + json.dumps(note).encode() + b'\n\n')
        h.wfile.write(b'event: message\r\ndata: ' + json.dumps(reply).encode() + b'\r\n\r\n')

    @staticmethod
    def text(body):
        return {'content': [{'type': 'text', 'text': json.dumps(body)}]}

    def tool(self, name, args):
        if name == 'get_current_user':
            return False, self.text({'data': {'email': 'editor@exemplo.com', 'first_name': 'Edi', 'last_name': 'Tora', 'plan': {'name': 'Creator'},
                                              'premium_credits': {'remaining': self.credits['premium']},
                                              'add_on_credits': {'remaining': self.credits['add_on']}}})
        if name == 'create_asset_upload':
            if self.reject_wav and args['contentType'] == 'audio/wav':
                return True, {'isError': True, 'content': [{'type': 'text', 'text': 'Stored file type not supported: application/octet-stream'}]}
            aid = f'as{len(self.assets)}'
            self.assets[aid] = {'args': args, 'bytes': None}
            return True, self.text({'data': {'asset_id': aid, 'upload_url': f'{self.base}/upload/{aid}', 'upload_headers': {'Content-Type': args['contentType']}}})
        if name == 'complete_asset_upload':
            asset = self.assets[args['assetId']]
            if asset['bytes'] is None:
                return False, {'isError': True, 'content': [{'type': 'text', 'text': 'upload missing'}]}
            # imagem volta com URL; áudio só com o id (cobre os dois formatos do pedido)
            url = f'{self.base}/asset/{args["assetId"]}' if asset['args']['contentType'].startswith('image/') else None
            return False, {'content': [], 'structuredContent': {'url': url} if url else {'asset_id': args['assetId']}}
        if name == 'create_video_from_image':
            self.payloads.append(args)
            vid = f'vid{len(self.payloads)}'
            self.polls[vid] = 0
            return False, self.text({'error': False, 'data': {'video_id': vid}})
        if name == 'get_video':
            vid = args['videoId']
            self.polls[vid] = self.polls.get(vid, 0) + 1
            if self.fail_video:
                return True, self.text({'data': {'status': 'failed', 'error': {'message': 'Rosto não encontrado'}}})
            if self.polls[vid] < 2:  # link adiantado com status em processamento: não pode baixar ainda
                return True, self.text({'data': {'status': 'processing', 'video_url': f'{self.base}/video/{vid}.mp4'}})
            if vid not in self.videos:
                self.videos[vid] = True
                self.credits['premium'] -= self.cost
            return True, self.text({'data': {'id': 'nested-wrong', 'status': 'completed', 'video_url': f'{self.base}/video/{vid}.mp4'}})
        return False, {'isError': True, 'content': [{'type': 'text', 'text': 'tool desconhecida'}]}

    def handle_put(self, h):
        aid = urlparse(h.path).path.rsplit('/', 1)[-1]
        data = h.rfile.read(int(h.headers['Content-Length']))
        self.puts.append({'asset': aid, 'auth': h.headers.get('Authorization'), 'type': h.headers.get('Content-Type'), 'size': len(data)})
        if aid not in self.assets or len(data) != self.assets[aid]['args']['sizeBytes']:
            h.send_response(400)
        else:
            self.assets[aid]['bytes'] = data
            h.send_response(200)
        h.send_header('Content-Length', '0')
        h.end_headers()


def media(folder):
    folder = Path(folder)
    image, audio = folder / 'rosto.png', folder / 'fala.wav'
    subprocess.run([M.FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=64x64', '-frames:v', '1', str(image)], check=True)
    subprocess.run([M.FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=330:duration=3', '-c:a', 'pcm_s16le', str(audio)], check=True)
    return image, audio


def job():
    return SimpleNamespace(cancel=False, step='', pct=0, progress=None, proc=None, log=[])


class Base(unittest.TestCase):
    slot = 'heygen:ed1'

    def setUp(self):
        self.fake = FakeHeyGen()
        self.addCleanup(self.fake.close)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.vault = {}
        patches = [patch.object(H, 'SERVER_URL', self.fake.base + '/mcp/v1/'), patch.object(H, 'PORTS', (0,)),
                   patch.object(H, 'RATES', self.dir / 'taxas.json'), patch.object(H, 'POLL_FIRST', .01),
                   patch.object(H, 'POLL_STEP', .01), patch.object(H, 'POLL_MAX', .02),
                   patch.object(H.segredos, 'get', side_effect=lambda k: self.vault.get(k)),
                   patch.object(H.segredos, 'set', side_effect=lambda k, v: self.vault.__setitem__(k, v)),
                   patch.object(H.segredos, 'delete', side_effect=lambda k: self.vault.pop(k, None)),
                   patch.object(H.webbrowser, 'open', side_effect=lambda url: self.opened.append(url))]
        self.opened = []
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        for store in (H._ACCESS, H._LOGINS, H._TOOLS):
            store.clear()
        self.addCleanup(lambda: [s.clear() for s in (H._ACCESS, H._LOGINS, H._TOOLS)])

    def seed(self, slot=None):
        """Conta já conectada: só o refresh_token no cofre (o access_token é obtido na primeira chamada)."""
        self.fake.clients['cli-x'] = {'redirect_uris': ['http://localhost:1/callback']}
        self.fake.refresh['rt-seed'] = 'cli-x'
        self.vault[slot or self.slot] = json.dumps({'refresh_token': 'rt-seed', 'client_id': 'cli-x', 'token_endpoint': self.fake.base + '/token',
                                                    'resource': self.fake.base + '/mcp/v1/', 'scope': 'mcp:tools offline_access',
                                                    'redirect_uri': 'http://localhost:1/callback'})


class OAuthTests(Base):
    def test_browser_login_registers_public_client_with_pkce_and_stores_only_refresh_data(self):
        started = H.login_start(self.slot)
        self.assertEqual(started['estado'], 'aguardando')
        self.assertEqual(self.opened, [started['url']])
        self.assertEqual(H.login_start(self.slot)['url'], started['url'])  # um login por vez
        q = parse_qs(urlparse(started['url']).query)
        self.assertEqual(q['code_challenge_method'], ['S256'])
        self.assertEqual(q['resource'], [self.fake.base + '/mcp/v1/'])
        self.assertEqual(q['scope'], ['mcp:tools offline_access'])
        self.assertEqual(q['prompt'], ['consent'])
        client = self.fake.clients[q['client_id'][0]]
        self.assertEqual(client['token_endpoint_auth_method'], 'none')
        redirect = q['redirect_uri'][0]
        self.assertRegex(redirect, r'^http://localhost:\d+/callback$')
        with OPENER.open(started['url'], timeout=20) as page:  # o "navegador": segue o redirect até o servidor local
            text = page.read().decode()
        self.assertIn('Conta HeyGen conectada.', text)
        self.assertIn('Pode voltar ao Ripagem Maker.', text)
        for _ in range(100):
            if H.status(self.slot)['login']['estado'] == 'ok':
                break
            time.sleep(.05)
        state = H.status(self.slot)
        self.assertTrue(state['conectado'])
        self.assertEqual(state['login']['estado'], 'ok')
        saved = json.loads(self.vault[self.slot])
        self.assertEqual(set(saved), {'refresh_token', 'client_id', 'token_endpoint', 'resource', 'scope', 'redirect_uri'})
        self.assertLess(len(self.vault[self.slot]), 2000)
        self.assertEqual(saved['redirect_uri'], redirect)
        self.assertNotIn('access_token', self.vault[self.slot])
        account = H.account(self.slot)
        self.assertEqual((account['email'], account['nome'], account['plano'], account['creditos']), ('editor@exemplo.com', 'Edi Tora', 'Creator', 120.0))

    def test_callback_with_wrong_state_is_refused_and_login_keeps_waiting(self):
        started = H.login_start(self.slot)
        redirect = parse_qs(urlparse(started['url']).query)['redirect_uri'][0]
        with OPENER.open(redirect + '?code=x&state=forjado', timeout=10) as page:
            self.assertIn('Não foi possível conectar', page.read().decode())
        self.assertEqual(H.status(self.slot)['login']['estado'], 'aguardando')
        H.logout(self.slot)
        self.assertIsNone(H.status(self.slot)['login']['estado'])

    def test_login_timeout_reports_error(self):
        with patch.object(H, 'LOGIN_TIMEOUT', .3):
            H.login_start(self.slot)
            for _ in range(60):
                if H.status(self.slot)['login']['estado'] == 'erro':
                    break
                time.sleep(.05)
        self.assertIn('5 minutos', H.status(self.slot)['login']['erro'])

    def test_missing_keyring_gives_clear_message(self):
        with patch.object(H.segredos, 'get', side_effect=RuntimeError('O cofre de credenciais não está disponível.')):
            with self.assertRaisesRegex(ValueError, 'cofre de credenciais'):
                H.login_start(self.slot)
            state = H.status(self.slot)
            self.assertFalse(state['conectado'])
            self.assertIn('cofre', state['erro'])
        self.assertEqual(self.opened, [])

    def test_not_connected_without_network_and_after_revoked_refresh(self):
        with patch.object(H.requests, 'request', side_effect=AssertionError('sem rede')):
            with self.assertRaises(H.NotConnected) as error:
                H.account(self.slot)
        self.assertEqual(str(error.exception), 'Conecte sua conta HeyGen em Ferramentas → Avatar HeyGen.')
        self.seed()
        self.fake.refresh.clear()
        with self.assertRaises(H.NotConnected):
            H.account(self.slot)
        self.assertNotIn(self.slot, self.vault)
        self.assertFalse(H.status(self.slot)['conectado'])

    def test_slots_per_editor(self):
        self.assertEqual(H.slot_for(None), 'heygen')
        self.assertEqual(H.slot_for({'id': 'u1', 'email': 'a@b'}), 'heygen:u1')
        self.assertEqual(H.slot_for({'email': 'a@b'}), 'heygen:a@b')


class SessionTests(Base):
    def test_refresh_on_401_and_reinitialize_on_expired_session(self):
        self.seed()
        sess = H.Session(self.slot)
        self.assertEqual(sess.call('get_current_user', {})['email'], 'editor@exemplo.com')
        first = sess.sid
        self.fake.expired.add(first)
        self.assertEqual(sess.call('get_current_user', {})['email'], 'editor@exemplo.com')
        self.assertNotEqual(sess.sid, first)
        self.fake.access.clear()  # token revogado no servidor: renova pelo refresh_token e repete a chamada
        self.assertEqual(sess.call('get_current_user', {})['email'], 'editor@exemplo.com')
        saved = json.loads(self.vault[self.slot])
        self.assertIn(saved['refresh_token'], self.fake.refresh)  # refresh_token rotacionado foi gravado

    def test_diagnose_and_engines_from_tool_schema(self):
        self.seed()
        self.assertEqual(H.diagnose(self.slot), {'ok': True, 'faltando': [], 'ferramentas': list(H.REQUIRED)})
        self.assertEqual([e['id'] for e in H.engines(self.slot)], ['heygen-avatar-6-turbo', 'heygen-avatar-6'])
        self.fake.missing = {'get_video'}
        result = H.diagnose(self.slot)
        self.assertFalse(result['ok'])
        self.assertEqual(result['faltando'], ['get_video'])
        tools = [{'name': 'create_video_from_image', 'inputSchema': {'properties': {
            'engine': {'oneOf': [{'properties': {'type': {'const': 'avatar_iv'}}}, {'properties': {'type': {'enum': ['heygen-avatar-6']}}}]},
            'resolution': {'enum': ['720p', '1080p', '4k']}}}}]
        H._TOOLS['x'] = tools
        found = {e['id']: e for e in H.engines('x')}
        self.assertEqual(list(found), ['heygen-avatar-6', 'avatar_iv'])
        self.assertEqual(found['avatar_iv']['resolucoes'], ['720p', '1080p', '4k'])
        self.assertFalse(found['avatar_iv']['menos_movimento'])
        self.assertTrue(found['heygen-avatar-6']['menos_movimento'])
        self.assertEqual([e['id'] for e in H.engines()], list(H.ENGINES))


class ParsingTests(unittest.TestCase):
    def test_credits_prefer_explicit_total_and_never_double_count(self):
        self.assertEqual(H._credits({'premium_credits': {'remaining': 100}, 'add_on_credits': {'remaining': 20}}), 120)
        self.assertEqual(H._credits({'premium_credits': {'remaining': 100}, 'add_on_credits': {'remaining': 20}, 'remaining_quota': 120}), 120)
        self.assertEqual(H._credits({'data': {'credits': {'remaining': 7.5}}}), 7.5)
        self.assertEqual(H._credits({'user': {'remaining_credits': '42'}}), 42)
        self.assertIsNone(H._credits({'email': 'x'}))
        self.assertEqual(H._credits({'quota': {'remaining': 3}}), 3)

    def test_results_errors_and_wrappers(self):
        text = lambda body: {'content': [{'type': 'text', 'text': json.dumps(body)}]}  # noqa: E731
        self.assertEqual(H._extract(text({'data': {'video_id': 'v'}})), {'video_id': 'v'})
        self.assertEqual(H._extract({'structuredContent': {'result': {'url': 'u'}}, 'content': []}), {'url': 'u'})
        self.assertEqual(H._extract({'content': [{'type': 'text', 'text': 'ok sem json'}]}), {'_text': 'ok sem json'})
        with self.assertRaisesRegex(ValueError, 'Saldo insuficiente'):
            H._extract(text({'error': True, 'message': 'Saldo insuficiente'}))
        with self.assertRaisesRegex(ValueError, 'quota'):
            H._extract(text({'error': {'code': 'q', 'message': 'quota'}}))
        with self.assertRaisesRegex(ValueError, 'Stored file type'):
            H._extract({'isError': True, 'content': [{'type': 'text', 'text': 'Stored file type not supported'}]})
        # chaves rasas vencem as aninhadas; "id" aninhado não é confundido com o vídeo
        self.assertEqual(H._find({'video': {'id': 'x', 'status': 'a'}, 'status': 'completed'}, 'status', kind=str), 'completed')
        self.assertEqual(H._find({'data': {'videoId': 'v1'}, 'id': 'outro'}, 'video_id', kind=str), 'v1')
        self.assertIsNone(H._find({'error': {'message': {'x': 1}}}, 'message', kind=str))

    def test_estimate_and_rate_learning_bounds(self):
        with tempfile.TemporaryDirectory() as d, patch.object(H, 'RATES', Path(d) / 'taxas.json'):
            self.assertEqual(H.estimate(30, 'heygen-avatar-6-turbo'), 10)
            self.assertEqual(H.estimate(1, 'heygen-avatar-6-turbo'), 1)
            self.assertEqual(H.estimate(0, 'heygen-avatar-6-turbo'), 1)
            self.assertEqual(H.estimate(61, 'heygen-avatar-6'), 41)
            self.assertEqual(H.estimate(30, 'heygen-avatar-6-turbo', copies=3), 30)
            self.assertIsNone(H._learn('heygen-avatar-6-turbo', 300, 60))   # 300/min: fora do limite
            self.assertIsNone(H._learn('heygen-avatar-6-turbo', 0, 60))
            self.assertIsNone(H._learn('motor-x', 10, 60))
            self.assertEqual(H.rate('heygen-avatar-6-turbo'), 20)
            self.assertAlmostEqual(H._learn('heygen-avatar-6-turbo', 5, 10), 30)
            self.assertEqual(H.rate('heygen-avatar-6-turbo'), 30)
            self.assertEqual(H.rate('heygen-avatar-6'), 40)
            (Path(d) / 'taxas.json').write_text('{"rates": {"heygen-avatar-6": 900, "heygen-avatar-6-turbo": "x"}}')
            self.assertEqual((H.rate('heygen-avatar-6'), H.rate('heygen-avatar-6-turbo')), (40, 20))

    def test_resolution_prices_4k_separately(self):
        with tempfile.TemporaryDirectory() as d, patch.object(H, 'RATES', Path(d) / 'taxas.json'):
            self.assertEqual(H.rate('avatar_iv', '4k'), 40)
            self.assertEqual(H.estimate(60, 'avatar_iv', resolution='4k'), 40)
            self.assertEqual(H.estimate(60, 'avatar_iv', resolution='1080p'), 20)
            H._learn('avatar_iv', 60, 60, '4k')
            self.assertEqual(H.rate('avatar_iv', '4k'), 60)
            self.assertEqual(H.rate('avatar_iv'), 20)   # 4k não contamina o 1080p

    def test_wait_survives_transient_network_errors(self):
        class Sess:
            def __init__(self, errors):
                self.errors, self.n = errors, 0

            def call(self, name, args):
                self.n += 1
                if self.n <= self.errors:
                    raise ValueError(H.OFFLINE)
                return {'status': 'completed', 'video_url': 'https://x/v.mp4'}
        job = M.Job('teste', 'Teste', None)
        with patch.object(H, 'POLL_FIRST', .01), patch.object(H, 'POLL_STEP', .01), patch.object(H, 'POLL_MAX', .02):
            self.assertEqual(H._wait(Sess(2), job, 'v1'), 'https://x/v.mp4')
            with self.assertRaisesRegex(ValueError, 'conexão'):
                H._wait(Sess(H.POLL_ERRORS), job, 'v1')

            class Failed(Sess):
                def call(self, name, args):
                    raise ValueError(H.FAILED_PREFIX + ': x')
            with self.assertRaises(ValueError):
                H._wait(Failed(0), job, 'v1')

    def test_download_refuses_redirect_to_plain_http(self):
        class R:
            def __init__(self, code, loc=None):
                self.status_code, self.headers = code, ({'Location': loc} if loc else {})

            def close(self):
                pass
        seen = []

        def get(url, **kw):
            seen.append((url, kw.get('allow_redirects')))
            return R(302, 'http://cdn.exemplo.com/v.mp4') if len(seen) == 1 else R(200)
        with patch.object(H.requests, 'get', side_effect=get):
            with self.assertRaises(ValueError):
                H._get_following('https://api.exemplo.com/v.mp4')
        self.assertEqual(seen, [('https://api.exemplo.com/v.mp4', False)])
        seen.clear()

        def get2(url, **kw):
            seen.append(url)
            return R(302, '/outro.mp4') if len(seen) == 1 else R(200)
        with patch.object(H.requests, 'get', side_effect=get2):
            self.assertEqual(H._get_following('https://api.exemplo.com/v.mp4').status_code, 200)
        self.assertEqual(seen, ['https://api.exemplo.com/v.mp4', 'https://api.exemplo.com/outro.mp4'])

    def test_login_callback_handler_has_socket_timeout(self):
        self.assertTrue(0 < (H._Catcher()._handler().timeout or 0) <= 30)

    def test_unsafe_urls_are_refused(self):
        for bad in ('http://exemplo.com/x', 'file:///etc/passwd', 'https://user:pw@exemplo.com/', 'ftp://x'):
            with self.assertRaises(ValueError):
                H._safe_url(bad)
        self.assertEqual(H._safe_url('http://127.0.0.1:9/x'), 'http://127.0.0.1:9/x')


class GenerateTests(Base):
    def setUp(self):
        super().setUp()
        self.seed()
        self.image, self.audio = media(self.dir)
        self.dest = self.dir / 'saida' / 'rosto_AVATAR_HEYGEN.mp4'
        self.dest.parent.mkdir()

    def test_full_generation_with_sse_uploads_poll_download_and_credit_learning(self):
        created = []
        j = job()
        result = H.generate(j, self.slot, self.image, self.audio, self.dest, engine='heygen-avatar-6', aspect='9:16', resolution='1080p',
                            less_motion=True, title='Teste', on_created=created.append)
        self.assertEqual(created, ['vid1'])
        self.assertEqual(result, {'video_id': 'vid1', 'arquivo': str(self.dest), 'creditos_antes': 120.0, 'creditos_depois': 118.0, 'creditos_usados': 2.0})
        self.assertEqual(self.dest.read_bytes(), VIDEO)
        payload = self.fake.payloads[0]
        self.assertEqual(payload, {'image': {'type': 'url', 'url': self.fake.base + '/asset/as0'}, 'resolution': '1080p', 'aspectRatio': '9:16',
                                   'title': 'Teste', 'engine': {'type': 'heygen-avatar-6'}, 'motionExpressiveness': 'less', 'audioAssetId': 'as1'})
        image_args, audio_args = self.fake.assets['as0']['args'], self.fake.assets['as1']['args']
        self.assertEqual(image_args['contentType'], 'image/png')
        self.assertEqual(audio_args['contentType'], 'audio/wav')
        self.assertTrue(self.fake.assets['as1']['bytes'].startswith(b'RIFF'))
        self.assertTrue(all(p['auth'] is None for p in self.fake.puts))  # o token nunca vai para o endereço de upload
        self.assertEqual(self.fake.polls['vid1'], 2)  # "processing" com link não é aceito como pronto
        self.assertEqual(sorted(p.name for p in self.dest.parent.iterdir()), [self.dest.name])  # temporários apagados
        self.assertEqual(self.fake.calls.count('get_current_user'), 2)
        self.assertAlmostEqual(H.rate('heygen-avatar-6'), 40.0, places=1)  # 2 créditos em 3 s → 40/min medido
        self.assertTrue(H.RATES.exists())
        self.assertEqual(len(self.fake.sessions), 1)  # uma sessão MCP para a operação toda

    def test_less_motion_covers_avatar_6_family_and_other_images_are_converted(self):
        bmp = self.dir / 'rosto.bmp'
        subprocess.run([M.FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=red:s=32x32', '-frames:v', '1', '-c:v', 'bmp', str(bmp)], check=True)
        H.generate(job(), self.slot, bmp, self.audio, self.dest, engine='heygen-avatar-6-turbo', aspect='16:9', resolution='720p', less_motion=True)
        self.assertEqual(self.fake.payloads[0]['motionExpressiveness'], 'less')  # Avatar 6 Turbo também é Avatar 6
        self.assertEqual(self.fake.assets['as0']['args']['contentType'], 'image/png')
        self.assertTrue(self.fake.assets['as0']['bytes'].startswith(b'\x89PNG'))

    def test_wav_rejected_falls_back_to_clean_mp3(self):
        self.fake.reject_wav = True
        H.generate(job(), self.slot, self.image, self.audio, self.dest, engine='heygen-avatar-6-turbo', aspect='16:9', resolution='1080p')
        audio = self.fake.assets['as1']
        self.assertEqual(audio['args']['contentType'], 'audio/mpeg')
        self.assertEqual(H.sniff(self.dest), 'mp4')
        self.assertFalse(any('.parcial.' in p.name for p in self.dest.parent.iterdir()))

    def test_session_expiry_and_token_refresh_during_generation(self):
        original = self.fake.tool

        def flaky(name, args):
            if name == 'get_video' and not getattr(self, 'tripped', False):
                self.tripped = True
                self.fake.expired.update(self.fake.sessions)
                self.fake.access.clear()
            return original(name, args)
        self.fake.tool = flaky
        result = H.generate(job(), self.slot, self.image, self.audio, self.dest, engine='heygen-avatar-6-turbo', aspect='16:9', resolution='1080p')
        self.assertEqual(result['video_id'], 'vid1')
        self.assertGreaterEqual(len(self.fake.sessions), 2)

    def test_missing_tools_cancel_and_resume(self):
        self.fake.missing = {'complete_asset_upload'}
        with self.assertRaisesRegex(ValueError, 'O HeyGen mudou a API: faltam as ferramentas complete_asset_upload'):
            H.generate(job(), self.slot, self.image, self.audio, self.dest, engine='heygen-avatar-6-turbo', aspect='16:9', resolution='1080p')
        self.assertEqual(self.fake.payloads, [])
        self.fake.missing = set()
        j = job()

        def created(video_id):
            self.saved = video_id
            j.cancel = True
        with self.assertRaises(M.Cancelled):
            H.generate(j, self.slot, self.image, self.audio, self.dest, engine='heygen-avatar-6-turbo', aspect='16:9', resolution='1080p',
                       on_created=created)
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.saved, 'vid1')
        result = H.resume(job(), self.slot, self.saved, self.dest)
        self.assertEqual((result['video_id'], result['creditos_usados']), ('vid1', None))
        self.assertEqual(self.dest.read_bytes(), VIDEO)
        self.assertEqual(len(self.fake.payloads), 1)  # retomar não cria outro vídeo

    def test_remote_failure_and_invalid_options(self):
        self.fake.fail_video = True
        with self.assertRaisesRegex(ValueError, 'O HeyGen não conseguiu gerar o vídeo: Rosto não encontrado'):
            H.generate(job(), self.slot, self.image, self.audio, self.dest, engine='heygen-avatar-6-turbo', aspect='16:9', resolution='1080p')
        for kwargs, message in (({'engine': 'x'}, 'Motor'), ({'aspect': '4:3'}, 'Proporção'), ({'resolution': '4k'}, 'Resolução')):
            options = {'engine': 'heygen-avatar-6-turbo', 'aspect': '16:9', 'resolution': '1080p'} | kwargs
            with self.assertRaisesRegex(ValueError, message):
                H.generate(job(), self.slot, self.image, self.audio, self.dest, **options)
        with self.assertRaisesRegex(ValueError, 'Resolução'):
            H.generate(job(), self.slot, self.image, self.audio, self.dest, engine='heygen-avatar-6-turbo', aspect='16:9', resolution='4k')


class RouteTests(Base):
    def setUp(self):
        super().setUp()
        import app
        self.root = self.dir / 'principal'
        current, roots = S.current, S.roots
        for p in (patch.object(S, 'current', side_effect=lambda k: self.root / S.SUB[k] if k == 'ferramentas' else current(k)),
                  patch.object(S, 'roots', side_effect=lambda k: [(self.root / S.SUB[k]).resolve()] if k == 'ferramentas' else roots(k)),
                  patch.object(FERR, 'SESSIONS', self.dir / 'sessoes.json')):
            p.start()
            self.addCleanup(p.stop)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), app.H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f'http://127.0.0.1:{self.server.server_port}'
        self.image, self.audio = media(self.dir)

    def call(self, path, body=None, method=None, data=None, headers=None):
        payload = data if data is not None else (json.dumps(body).encode() if body is not None else None)
        req = Request(self.base + path, data=payload, method=method or ('POST' if payload is not None else 'GET'),
                      headers={'Content-Type': 'application/json', **(headers or {})})
        try:
            with OPENER.open(req, timeout=30) as r:
                return r.status, json.load(r)
        except HTTPError as e:
            return e.code, json.load(e)

    def upload(self, path, kind, session=''):
        return self.call(f'/api/ferramentas/heygen/upload?tipo={kind}', data=Path(path).read_bytes(),
                         headers={'X-Filename': quote(Path(path).name), 'X-Sessao': session, 'Content-Type': 'application/octet-stream'})

    def wait(self, jid):
        for _ in range(200):
            j = M.JOBS[jid]
            if j.status in ('concluido', 'erro', 'cancelado'):
                return j
            time.sleep(.05)
        self.fail('tarefa não terminou')

    def test_token_from_another_tool_is_refused(self):
        other = self.root / S.SUB['ferramentas'] / 'Separacao de voz' / 'x'
        other.mkdir(parents=True)
        (other / 'fala.wav').write_bytes(Path(self.audio).read_bytes())
        FERR._save_sessions({'abcdef012345': str(other)})
        code, refused = self.call('/api/ferramentas/heygen/estimar', {'sessao': 'abcdef012345', 'motor': 'heygen-avatar-6-turbo', 'audio': 'fala.wav'})
        self.assertEqual(code, 400)
        self.assertIn('inválida', refused['error'] if 'error' in refused else json.dumps(refused, ensure_ascii=False))
        self.assertFalse((other / 'heygen.json').exists())

    def test_catalog_capability_account_and_engines(self):
        code, catalog = self.call('/api/ferramentas')
        tool = next(t for t in catalog['ferramentas'] if t['id'] == 'heygen')
        self.assertEqual((tool['nome'], tool['avulsa'], tool['custo']), ('Avatar HeyGen', True, 'Créditos da sua conta HeyGen'))
        self.assertEqual(self.call('/api/recursos')[1]['heygen'], 1)
        code, account = self.call('/api/ferramentas/heygen/conta?saldo=1')
        self.assertEqual((code, account['conectado']), (200, False))
        self.seed('heygen')
        code, account = self.call('/api/ferramentas/heygen/conta?saldo=1')
        self.assertEqual((account['conectado'], account['email'], account['creditos']), (True, 'editor@exemplo.com', 120.0))
        code, engines = self.call('/api/ferramentas/heygen/motores')
        self.assertEqual(engines['termo'], H.TERMO)
        self.assertEqual(engines['motores'][0]['id'], 'heygen-avatar-6-turbo')
        self.assertEqual(self.call('/api/ferramentas/heygen/diagnostico', {})[1]['ok'], True)
        code, left = self.call('/api/ferramentas/heygen/sair', {})
        self.assertEqual((code, left['conectado']), (200, False))
        self.assertNotIn('heygen', self.vault)
        self.fake.access.clear()
        code, started = self.call('/api/ferramentas/heygen/conectar', {})
        self.assertEqual(started['estado'], 'aguardando')
        self.assertEqual(self.opened, [started['url']])
        H.logout('heygen')

    def test_refused_large_upload_still_returns_the_message(self):
        """Arquivo do tipo errado: a rota recusa sem ler o envio. A mensagem tem de chegar, não "conexão interrompida" (Mac)."""
        big = self.dir / 'grande.wav'
        big.write_bytes(b'\0' * (8 * 1024 * 1024))
        for _ in range(3):
            code, bad = self.upload(big, 'foto')
            self.assertEqual(code, 400)
            self.assertIn('foto', bad['erro'])

    def test_uploads_consent_credit_authorization_and_generation_record(self):
        code, bad = self.upload(self.audio, 'foto')
        self.assertEqual(code, 400)
        self.assertIn('foto', bad['erro'])
        code, photo = self.upload(self.image, 'foto')
        self.assertEqual(code, 200, photo)
        session = photo['sessao']
        video = self.dir / 'fala.mp4'
        subprocess.run([M.FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=64x64:d=2', '-f', 'lavfi', '-i', 'sine=d=2',
                        '-shortest', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(video)], check=True)
        code, from_video = self.upload(video, 'audio', session)
        self.assertEqual((code, from_video['arquivo']), (200, 'fala_audio.wav'), from_video)
        folder = Path(photo['pasta'])
        self.assertFalse((folder / 'fala.mp4').exists())
        code, sound = self.upload(self.audio, 'audio', session)
        self.assertEqual(sound['sessao'], session)
        code, estimate = self.call('/api/ferramentas/heygen/estimar', {'sessao': session, 'motor': 'heygen-avatar-6-turbo', 'audio': 'fala.wav'})
        self.assertEqual((code, estimate['segundos'], estimate['creditos']), (200, 3.0, 1))
        body = {'sessao': session, 'foto': 'rosto.png', 'audio': 'fala.wav', 'motor': 'heygen-avatar-6-turbo', 'proporcao': '16:9',
                'resolucao': '1080p', 'autoriza_creditos': 1}
        code, refused = self.call('/api/ferramentas/heygen/gerar', body)
        self.assertEqual(code, 400)
        self.assertIn('autorizou', refused['erro'])
        code, refused = self.call('/api/ferramentas/heygen/gerar', body | {'autoriza_imagem': True})
        self.assertEqual(refused['erro'], H.NOT_CONNECTED)
        self.seed('heygen')
        for wrong in (2, True, '1', None):
            code, refused = self.call('/api/ferramentas/heygen/gerar', body | {'autoriza_imagem': True, 'autoriza_creditos': wrong})
            self.assertEqual((code, refused['erro']), (400, 'O custo mudou: confira a estimativa e autorize de novo.'))
        self.assertFalse((folder / 'heygen.json').exists())
        seen = {}

        def fake_generate(job, slot, image, audio, dest, **kw):
            seen.update(kw, slot=slot)
            kw['on_created']('vid-42')
            seen['durante'] = json.loads((folder / 'heygen.json').read_text())
            Path(dest).write_bytes(VIDEO)
            return {'video_id': 'vid-42', 'arquivo': str(dest), 'creditos_antes': 10, 'creditos_depois': 9, 'creditos_usados': 1}
        with patch.object(H, 'generate', side_effect=fake_generate):
            code, started = self.call('/api/ferramentas/heygen/gerar', body | {'autoriza_imagem': True, 'menos_movimento': True})
            self.assertEqual(code, 200, started)
            self.assertEqual(started['params'], {'pasta': S.tool_relative(folder)})
            done = self.wait(started['id'])
        self.assertEqual(done.status, 'concluido', done.error)
        self.assertEqual(done.result['arquivo'], 'rosto_AVATAR_HEYGEN.mp4')
        self.assertEqual((seen['slot'], seen['engine'], seen['less_motion'], seen['resolution']), ('heygen', 'heygen-avatar-6-turbo', True, '1080p'))
        self.assertEqual((seen['durante']['status'], seen['durante']['video_id']), ('gerando', 'vid-42'))
        record = json.loads((folder / 'heygen.json').read_text())
        self.assertEqual((record['status'], record['arquivo'], record['creditos_usados']), ('pronto', 'rosto_AVATAR_HEYGEN.mp4', 1))
        self.assertEqual(record['autorizacao']['termo'], H.TERMO_VERSAO)
        self.assertTrue(record['autorizacao']['autoriza_imagem'])
        self.assertNotIn('rt-', json.dumps(done.to_dict()))  # nenhum token nos parâmetros/resultado persistidos
        code, again = self.call('/api/ferramentas/heygen/retomar', {'sessao': session})
        self.assertEqual((code, again['erro']), (400, 'Este vídeo já foi baixado.'))

    def test_interrupted_generation_must_be_resumed_not_paid_again(self):
        self.seed('heygen')
        code, photo = self.upload(self.image, 'foto')
        session = photo['sessao']
        self.upload(self.audio, 'audio', session)
        folder = Path(photo['pasta'])
        body = {'sessao': session, 'foto': 'rosto.png', 'audio': 'fala.wav', 'motor': 'heygen-avatar-6-turbo', 'autoriza_imagem': True,
                'autoriza_creditos': 1}

        def dies(job, slot, image, audio, dest, **kw):
            kw['on_created']('vid-9')
            raise ValueError('O download do vídeo do HeyGen foi interrompido. Use “Retomar” para tentar de novo.')
        with patch.object(H, 'generate', side_effect=dies):
            done = self.wait(self.call('/api/ferramentas/heygen/gerar', body)[1]['id'])
        self.assertEqual(done.status, 'erro')
        record = json.loads((folder / 'heygen.json').read_text())
        self.assertEqual((record['status'], record['video_id']), ('gerando', 'vid-9'))
        code, refused = self.call('/api/ferramentas/heygen/gerar', body)
        self.assertEqual(code, 400)
        self.assertIn('Retomar', refused['erro'])

        def resume(job, slot, video_id, dest):
            Path(dest).write_bytes(VIDEO)
            return {'video_id': video_id, 'arquivo': str(dest), 'creditos_antes': None, 'creditos_depois': 5, 'creditos_usados': None}
        with patch.object(H, 'resume', side_effect=resume):
            code, started = self.call('/api/ferramentas/heygen/retomar', {'sessao': session})
            done = self.wait(started['id'])
        self.assertEqual((done.status, done.result['video_id']), ('concluido', 'vid-9'))
        record = json.loads((folder / 'heygen.json').read_text())
        self.assertEqual(record['status'], 'pronto')
        self.assertTrue((folder / record['arquivo']).is_file())


if __name__ == '__main__':
    unittest.main()
