"""Integração com o Squad: login, demandas, botões de etapa e material da VSL (Supabase simulado)."""
import functools
import json
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs

from plataforma import ml_core as M
from plataforma import squad as SQ

ME = '11111111-1111-4111-8111-111111111111'
OTHER = '22222222-2222-4222-8222-222222222222'
COPY = '33333333-3333-4333-8333-333333333333'


def task(i, **kw):
    base = {'id': f'aaaaaaaa-aaaa-4aaa-8aaa-{i:012d}', 'name': f'VSL {i}', 'date': '2026-12-04', 'status': 'a_iniciar',
            'editor_ids': [ME], 'editor_id': ME, 'copy_id': None, 'deadline': None, 'comments_count': 0,
            'alterations_completed': False, 'price_table': None, 'prevision': None, 'prevision_corrections': {},
            'vsl_link': None, 'pitches': [], 'task_type': 'ripagem'}
    return base | kw


class Response:
    def __init__(self, status, data):
        self.status_code = status
        self.content = b'' if data is None else json.dumps(data).encode()

    def json(self):
        return json.loads(self.content)


class FakeSquad:
    """Responde como o Supabase do Squad: Auth, profiles e tasks com RLS do editor."""

    def __init__(self):
        self.tasks = {}
        self.patches = []
        self.role = 'editor'
        self.status = 'approved'

    def __call__(self, method, url, headers=None, json=None, params=None, **_):
        route = url.split('.co', 1)[1]
        params = params or {}
        if route == '/auth/v1/token':
            if params['grant_type'] == 'password' and json['password'] != 'certa':
                return Response(400, {'error_code': 'invalid_credentials'})
            if params['grant_type'] == 'refresh_token' and json['refresh_token'] != 'refresh-ok':
                return Response(400, {'error_code': 'refresh_token_not_found'})
            return Response(200, {'access_token': 'access', 'refresh_token': 'refresh-ok', 'expires_in': 3600, 'user': {'id': ME}})
        if headers.get('Authorization') != 'Bearer access':
            return Response(401, {})
        if route == '/auth/v1/user':
            return Response(200, {'id': ME})
        if route == '/auth/v1/logout':
            return Response(204, None)
        if route == '/rest/v1/profiles':
            if params.get('id', '').startswith('in.'):
                return Response(200, [{'id': COPY, 'name': 'Copy Ana'}, {'id': ME, 'name': 'Editor Eu'}])
            return Response(200, [{'id': ME, 'name': 'Editor Eu', 'email': 'eu@x.com', 'role': self.role, 'status': self.status}])
        if route == '/rest/v1/tasks' and method == 'GET':
            if 'id' in params:
                found = self.tasks.get(params['id'][3:])
                return Response(200, [found] if found else [])
            return Response(200, list(self.tasks.values()))
        if route == '/rest/v1/tasks' and method == 'PATCH':
            row = self.tasks.get(params['id'][3:])
            if not row or row['status'] != params['status'][3:] or ME not in row['editor_ids']:
                return Response(200, [])
            if 'prevision_corrections' in json and json['prevision_corrections'].get('edicao', {}).get('reason') == 'x' * 10 + 'gatilho':
                return Response(400, {'code': 'P0001', 'message': 'A previsão desta etapa já foi corrigida uma vez.'})
            self.patches.append(json)
            row.update(json)
            return Response(200, [{'id': row['id'], 'status': row['status']}])
        raise AssertionError((method, route))


class Base(unittest.TestCase):
    def setUp(self):
        self.remote = FakeSquad()
        self.vault = {}
        self.patches = [
            patch.object(SQ.requests, 'request', self.remote),
            patch.object(SQ.segredos, 'get', lambda name: self.vault.get(name)),
            patch.object(SQ.segredos, 'set', lambda name, value: self.vault.__setitem__(name, value)),
            patch.object(SQ.segredos, 'delete', lambda name: self.vault.pop(name, None)),
            patch.object(SQ, 'SESSION', SQ._Session()),
        ]
        for p in self.patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.patches])

    def login(self):
        return SQ.SESSION.login('eu@x.com', 'certa')

    def future(self, hours=5):
        return (datetime.now(SQ.BRT) + timedelta(hours=hours)).strftime('%Y-%m-%dT%H:%M')


class SquadTests(Base):

    def test_login_saves_session_and_restores_from_vault(self):
        with self.assertRaises(SQ.SquadError) as wrong:
            SQ.SESSION.login('eu@x.com', 'errada')
        self.assertIn('incorretos', str(wrong.exception))
        self.assertEqual(self.login()['nome'], 'Editor Eu')
        self.assertEqual(list(self.vault.values()), ['refresh-ok'])
        # Reabrir o app: a sessão volta pelo cofre, sem pedir senha.
        with patch.object(SQ, 'SESSION', SQ._Session()):
            self.assertTrue(SQ.SESSION.status()['conectado'])
            SQ.SESSION.logout()
            self.assertEqual(self.vault, {})
            self.assertEqual(SQ.SESSION.status()['estado'], 'desconectado')

    def test_unapproved_profile_cannot_enter(self):
        self.remote.status = 'pending'
        with self.assertRaises(SQ.SquadError) as error:
            self.login()
        self.assertIn('aprovado', str(error.exception))
        self.assertEqual(self.vault, {})

    def test_demands_show_my_tasks_by_deadline_with_site_buttons(self):
        today = datetime.now(SQ.BRT).date()
        self.remote.tasks = {t['id']: t for t in [
            task(1, deadline=(today + timedelta(days=3)).isoformat(), vsl_link='https://cdn.example.com/a.m3u8'),
            task(2, deadline=(today - timedelta(days=1)).isoformat(), status='em_edicao',
                 prevision={'expectedDelivery': '2030-01-01T12:00:00.000Z'}),
            task(3, status='revisado', comments_count=2, copy_id=COPY),
            task(4, status='revisado', comments_count=2, alterations_completed=True),
            task(5, editor_ids=[OTHER], editor_id=OTHER),
        ]}
        self.login()
        with tempfile.TemporaryDirectory() as tmp, patch.object(SQ.STORAGE, 'roots', lambda kind: [Path(tmp)]):
            result = SQ.demands()
        names = [t['name'] for t in result['tasks']]
        self.assertEqual(names[:2], ['VSL 2', 'VSL 1'])
        self.assertNotIn('VSL 5', names)
        by = {t['name']: t for t in result['tasks']}
        self.assertTrue(by['VSL 2']['atrasada'])
        self.assertEqual(by['VSL 1']['acoes'], ['iniciar'])
        self.assertEqual(by['VSL 2']['acoes'], ['enviar_revisao', 'corrigir_previsao'])
        self.assertEqual(by['VSL 3']['acoes'], ['concluir_alteracoes'])
        self.assertEqual(by['VSL 3']['copy'], 'Copy Ana')
        self.assertEqual(by['VSL 4']['acoes'], ['subir_vturb'])
        self.assertEqual(by['VSL 1']['material'], {'baixado': False, 'link': 'https://cdn.example.com/a.m3u8', 'aviso': ''})

    def test_start_edit_writes_prevision_only_if_status_unchanged(self):
        t = task(1)
        self.remote.tasks = {t['id']: t}
        self.login()
        data = {'potChange': 'sim', 'needsMaterial': 'nao', 'materialNote': 'ignorado', 'usageChange': 'nao',
                'mentionsCount': '3', 'complexity': 'simples', 'expectedDelivery': self.future(), 'obs': ' ok '}
        with self.assertRaises(SQ.SquadError) as stale:
            SQ.perform(t['id'], 'iniciar', data, 'em_edicao')
        self.assertEqual(stale.exception.status_code, 409)
        with self.assertRaises(SQ.SquadError):
            SQ.perform(t['id'], 'iniciar', data | {'complexity': None}, 'a_iniciar')
        with self.assertRaises(SQ.SquadError) as past:
            SQ.perform(t['id'], 'iniciar', data | {'expectedDelivery': '2020-01-01T10:00'}, 'a_iniciar')
        self.assertIn('futuro', str(past.exception))
        self.assertEqual(SQ.perform(t['id'], 'iniciar', data, 'a_iniciar')['status'], 'em_edicao')
        sent = self.remote.patches[-1]
        self.assertEqual(sent['status'], 'em_edicao')
        self.assertEqual(sent['prevision']['mentionsCount'], 3)
        self.assertEqual(sent['prevision']['materialNote'], '')
        self.assertEqual(sent['prevision']['obs'], 'ok')
        self.assertTrue(sent['prevision']['expectedDelivery'].endswith('Z'))
        expected = datetime.strptime(data['expectedDelivery'], '%Y-%m-%dT%H:%M').replace(tzinfo=SQ.BRT)
        self.assertEqual(datetime.fromisoformat(sent['prevision']['expectedDelivery'].replace('Z', '+00:00')), expected)
        # Botão já usado: a task não está mais em "A iniciar".
        with self.assertRaises(SQ.SquadError):
            SQ.perform(t['id'], 'iniciar', data, 'em_edicao')

    def test_send_to_review_requires_price_check_and_clears_copy(self):
        t = task(1, status='em_edicao', price_table={'name': 'Tabela A', 'quantities': [2], 'unit_prices': [69]}, copy_id=COPY)
        self.remote.tasks = {t['id']: t}
        self.login()
        data = {'frame_link': 'https://frame.io/r/1', 'review_start_time': '00:28:36:22', 'old_product_name': 'Velho',
                'transcription_enabled': True, 'send_review_obs': ''}
        with self.assertRaises(SQ.SquadError) as prices:
            SQ.perform(t['id'], 'enviar_revisao', data, 'em_edicao')
        self.assertIn('valores dos potes', str(prices.exception))
        SQ.perform(t['id'], 'enviar_revisao', data | {'precos_conferidos': True}, 'em_edicao')
        sent = self.remote.patches[-1]
        self.assertEqual((sent['status'], sent['copy_id'], sent['send_review_obs']), ('disponivel_revisao', None, None))
        self.assertNotIn('precos_conferidos', sent)

    def test_alterations_and_vturb_follow_site_rules(self):
        t = task(1, status='em_ajustes', comments_count=3)
        self.remote.tasks = {t['id']: t}
        self.login()
        with self.assertRaises(SQ.SquadError):
            SQ.perform(t['id'], 'subir_vturb', {}, 'em_ajustes')
        SQ.perform(t['id'], 'concluir_alteracoes', {}, 'em_ajustes')
        self.assertEqual(self.remote.patches[-1], {'alterations_completed': True, 'status': 'revisado'})
        vturb = {'pitches': [{'label': '', 'time': '00:12:30:05'}], 'drive_link': 'https://drive.google.com/x',
                 'vturb_configured': True, 'devcode_sent': True}
        for bad in ({'pitches': [{'label': '', 'time': '12:30'}]}, {'drive_link': 'drive'}, {'devcode_sent': False},
                    {'pitches': [{'label': 'A', 'time': '00:12:30:05'}, {'label': '', 'time': '00:20:00:00'}]}):
            with self.subTest(bad=bad), self.assertRaises(SQ.SquadError):
                SQ.perform(t['id'], 'subir_vturb', vturb | bad, 'revisado')
        SQ.perform(t['id'], 'subir_vturb', vturb, 'revisado')
        sent = self.remote.patches[-1]
        self.assertEqual((sent['status'], sent['pitch_time'], sent['drive_uploaded']), ('no_vturb', '00:12:30:05', True))

    def test_prevision_correction_sends_only_new_date_and_reason(self):
        t = task(1, status='em_edicao', prevision={'expectedDelivery': '2030-01-01T12:00:00.000Z'})
        self.remote.tasks = {t['id']: t}
        self.login()
        with self.assertRaises(SQ.SquadError):
            SQ.perform(t['id'], 'corrigir_previsao', {'newDelivery': self.future(), 'reason': 'curto'}, 'em_edicao')
        with self.assertRaises(SQ.SquadError) as trigger:
            SQ.perform(t['id'], 'corrigir_previsao', {'newDelivery': self.future(), 'reason': 'x' * 10 + 'gatilho'}, 'em_edicao')
        self.assertIn('já foi corrigida', str(trigger.exception))
        SQ.perform(t['id'], 'corrigir_previsao', {'newDelivery': self.future(), 'reason': 'Cliente atrasou o material'}, 'em_edicao')
        self.assertEqual(set(self.remote.patches[-1]['prevision_corrections']['edicao']), {'newDelivery', 'reason'})

    def test_other_editors_task_is_read_only(self):
        t = task(1, editor_ids=[OTHER], editor_id=OTHER)
        self.remote.tasks = {t['id']: t}
        self.login()
        with self.assertRaises(SQ.SquadError):
            SQ.perform(t['id'], 'iniciar', {}, 'a_iniciar')
        with self.assertRaises(SQ.SquadError):
            SQ.download(t['id'])


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class SquadMaterialTests(Base):
    @classmethod
    def setUpClass(cls):
        cls.files = tempfile.TemporaryDirectory()
        root = Path(cls.files.name)
        subprocess.run([M.FFMPEG, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=blue:s=160x90:r=25:d=2', '-f', 'lavfi',
                        '-i', 'sine=frequency=300:duration=2', '-c:v', 'libx264', '-c:a', 'aac', '-shortest',
                        str(root / 'vsl.mp4')], check=True)
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(QuietHandler, directory=str(root)))
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f'http://127.0.0.1:{cls.server.server_port}/vsl.mp4'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.files.cleanup()

    def test_download_material_and_use_it_as_ripagem_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            storage = Path(tmp) / 'Ferramentas'
            with patch.object(SQ.STORAGE, 'current', lambda kind: storage), patch.object(SQ.STORAGE, 'roots', lambda kind: [storage]):
                t = task(7, name='VSL: Produto / Nova', vsl_link=self.url)
                self.remote.tasks = {t['id']: t}
                self.login()
                with self.assertRaises(SQ.SquadError):
                    SQ.material_file(t['id'])
                job = SQ.download(t['id'])
                for _ in range(200):
                    if M.JOBS[job['id']].status not in ('na_fila', 'executando'):
                        break
                    time.sleep(.05)
                finished = M.JOBS[job['id']]
                self.assertEqual(finished.status, 'concluido', finished.error)
                meta = finished.result
                self.assertEqual(meta['arquivo'], 'VSL- Produto - Nova.mp4')
                self.assertAlmostEqual(meta['duracao'], 2, delta=.2)
                state = SQ.material_state(t)
                self.assertTrue(state['baixado'])
                self.assertFalse(state['desatualizado'])
                self.assertTrue(SQ.material_state(t | {'vsl_link': self.url + '?v=2'})['desatualizado'])
                target = Path(tmp) / 'upload.mp4'
                SQ.copy_material(t['id'], target)
                self.assertEqual(target.read_bytes(), (storage / SQ.FOLDER / t['id'] / meta['arquivo']).read_bytes())
                # Baixar de novo substitui o arquivo anterior em vez de acumular cópias.
                SQ._download(M.Job('squad_material', 'teste', None), t['id'], self.url, 'outro.mp4', t['name'])
                names = sorted(p.name for p in (storage / SQ.FOLDER / t['id']).iterdir())
                self.assertEqual(names, ['material.json', 'outro.mp4'])

    def test_html_page_link_explains_how_to_fix(self):
        with tempfile.TemporaryDirectory() as tmp:
            storage = Path(tmp)
            page = Path(self.files.name) / 'pagina.html'
            page.write_text('<html>player</html>')
            with patch.object(SQ.STORAGE, 'current', lambda kind: storage), patch.object(SQ.STORAGE, 'roots', lambda kind: [storage]):
                t = task(8)
                with self.assertRaises(ValueError) as error:
                    SQ._download(M.Job('squad_material', 'teste', None), t['id'], self.url.replace('vsl.mp4', 'pagina.html'), 'a.mp4', 'x')
                self.assertIn('página HTML', str(error.exception))
                self.assertEqual([p.name for p in (storage / SQ.FOLDER / t['id']).iterdir()], [])


if __name__ == '__main__':
    unittest.main()
