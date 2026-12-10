"""Leitura das tasks do Squad de Ripagem: login, sessão, consulta somente leitura e resumo por tipo."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plataforma import squad as S

KEY = 'sb_publishable_' + 'x' * 20
UID = '11111111-1111-1111-1111-111111111111'
COPY = '22222222-2222-2222-2222-222222222222'
TASK = {'id': '33333333-3333-3333-3333-333333333333', 'name': 'ML Cleanlung', 'task_type': 'ml', 'status': 'a_iniciar',
        'funnel': 'CLEANLUNG', 'vsl_number': 1, 'lead_number': 1, 'lead_version': 1, 'ml_number': 7,
        'copy_id': COPY, 'editor_ids': [UID], 'editor_id': UID, 'pitches': [], 'pitch_time': None,
        'ml_cut': {'start': {'link': 'https://cdn.example/vsl1.mp4', 'from': '', 'to': '01:43'},
                   'end': {'link': 'https://cdn.example/vsl2.mp4', 'from': '01:27', 'to': ''}}}


def response(data, status=200):
    return SimpleNamespace(status_code=status, ok=200 <= status < 300, content=b'x', json=lambda: data)


class FakeSquad:
    """Simula o Supabase do squad e registra cada chamada."""
    def __init__(self):
        self.calls = []

    def __call__(self, method, url, headers=None, json=None, params=None, **kw):
        route = url.split('.supabase.co', 1)[1]
        self.calls.append((method, route, params, headers))
        if route.startswith('/auth/v1/token'):
            if json.get('password') == 'errada':
                return response({'error': 'invalid_grant'}, 400)
            return response({'access_token': 'a', 'refresh_token': 'r', 'expires_in': 3600, 'user': {'id': UID}})
        if route == '/rest/v1/profiles' and params['id'].startswith('eq.'):
            return response([{'id': UID, 'name': 'Luiz', 'role': 'editor', 'status': 'approved', 'code_number': 8}])
        if route == '/rest/v1/profiles':
            return response([{'id': UID, 'role': 'editor', 'code_number': 8}, {'id': COPY, 'role': 'copy', 'code_number': 59}])
        if route == '/rest/v1/tasks':
            return response([TASK])
        return response({}, 404)


class SquadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vault = {}
        patches = [
            patch.object(S, 'CONFIG', Path(self.tmp.name) / 'squad.json'),
            patch.dict('os.environ', {}, clear=False),
            patch.object(S.segredos, 'set', side_effect=lambda k, v: self.vault.__setitem__(k, v)),
            patch.object(S.segredos, 'get', side_effect=lambda k: self.vault.get(k)),
            patch.object(S.segredos, 'delete', side_effect=lambda k: self.vault.pop(k, None)),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        import os
        os.environ.pop('RIPAGEM_SQUAD_CHAVE_PUBLICA', None)
        S.logout()
        self.fake = FakeSquad()
        p = patch.object(S.requests, 'request', side_effect=self.fake)
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        S.logout()
        self.tmp.cleanup()

    def test_needs_public_key_and_refuses_service_keys(self):
        self.assertEqual(S.status(), {'configurado': False, 'conectado': False})
        with self.assertRaisesRegex(S.SquadError, 'chave pública'):
            S.configure('eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.x')
        S.configure(KEY)
        self.assertEqual(S.status()['conectado'], False)

    def test_login_lists_my_open_tasks_with_codes_and_never_writes(self):
        S.configure(KEY)
        with self.assertRaisesRegex(S.SquadError, 'incorretos'):
            S.login('a@b.com', 'errada')
        S.login('a@b.com', 'certa')
        self.assertEqual(self.vault[S.CREDENTIAL], 'r')
        result = S.tasks()
        query = next(c[2] for c in self.fake.calls if c[1] == '/rest/v1/tasks')
        self.assertEqual(query['editor_ids'], 'cs.{' + UID + '}')
        self.assertEqual(query['status'], 'in.(a_iniciar,em_edicao,em_ajustes)')
        item = result['tasks'][0]
        self.assertEqual(item['nome_final'], 'FUNIL VSL 01 MOD - CLEANLUNG - LEAD 01 - V1 - ML07 - C59 - EV8 - PITCH ?')
        self.assertEqual(item['nome_faltando'], ['pitch'])
        self.assertEqual(item['ml_cut']['start'], {'link': 'https://cdn.example/vsl1.mp4', 'de': '', 'ate': '01:43'})
        self.assertEqual(item['avisos'], [])
        writes = [(m, r) for m, r, *_ in self.fake.calls if m != 'GET']
        self.assertTrue(all(r.startswith('/auth/v1/token') for _, r in writes), writes)
        self.assertTrue(all(h['apikey'] == KEY for *_, h in self.fake.calls))

    def test_session_is_restored_from_the_vault_after_restart(self):
        S.configure(KEY)
        S.login('a@b.com', 'certa')
        S._session = None  # app reaberto
        S._profile = None
        self.assertTrue(S.status()['conectado'])
        self.assertIn(('POST', '/auth/v1/token?grant_type=refresh_token'), [(m, r) for m, r, *_ in self.fake.calls])

    def test_guard_refuses_any_write_to_squad_data(self):
        S.configure(KEY)
        with self.assertRaisesRegex(S.SquadError, 'só lê'):
            S._request('PATCH', '/rest/v1/tasks', body={'status': 'em_edicao'})

    def test_summary_flags_missing_links_and_price_table(self):
        opt = dict(TASK, task_type='otimizacao', vsl_link='', price_table=None, ml_cut=None)
        self.assertEqual(S.describe(opt)['avisos'], ['A task não tem o link da VSL.', 'A task não tem tabela de preço.'])
        ml = dict(TASK, ml_cut={'start': {'link': '', 'from': '', 'to': ''}})
        self.assertEqual(len(S.describe(ml)['avisos']), 2)


if __name__ == '__main__':
    unittest.main()
