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
from plataforma import projetos as PROJ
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
        # Material, configuração das tasks e projetos ficam numa pasta temporária.
        self.storage = tempfile.TemporaryDirectory()
        self.addCleanup(self.storage.cleanup)
        base = Path(self.storage.name).resolve()
        from plataforma import esteira
        self.patches += [patch.object(SQ.STORAGE, 'current', lambda kind: base / kind),
                         patch.object(SQ.STORAGE, 'roots', lambda kind: [base / kind]),
                         patch.object(esteira, 'ROOT', base / 'esteira')]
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
        self.assertEqual(by['VSL 1']['material'], {'baixado': False, 'link': 'https://cdn.example.com/a.m3u8', 'aviso': '',
                                                   'projeto': None, 'baixando': '', 'origem': 'CDN · cdn.example.com'})
        self.assertEqual(by['VSL 2']['material']['aviso'], 'A task não tem link da VSL. Peça ao gestor para preencher o link no Squad.')

    def test_all_open_demands_still_respect_preparation_permissions(self):
        own = task(1, funnel='CLEANLUNG', vsl_number=2, pitch_time='00:43:49:12')
        other = task(2, editor_ids=[OTHER], editor_id=OTHER)
        closed = task(3, status='concluido')
        self.remote.tasks = {t['id']: t for t in (own, other, closed)}
        self.login()

        all_open = {item['id']: item for item in SQ.demands('todas')['tasks']}
        self.assertEqual(set(all_open), {own['id'], other['id']})
        self.assertIn('FUNIL VSL 02 MOD - CLEANLUNG', all_open[own['id']]['nome_final'])
        self.assertEqual(all_open[own['id']]['pitch_curto'], '43:49')
        self.assertTrue(all_open[own['id']]['pode_preparar'])
        self.assertFalse(all_open[other['id']]['pode_preparar'])
        with self.assertRaises(SQ.SquadError) as denied:
            SQ.raw(other['id'])
        self.assertEqual(denied.exception.status_code, 403)
        self.assertEqual(self.remote.patches, [])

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
        from plataforma import esteira
        esteira.save({'squad-' + t['id']: {'id': 'squad-' + t['id'], 'tipo_trabalho': 'ripagem'}})
        self.assertEqual(SQ.perform(t['id'], 'iniciar', data, 'a_iniciar')['status'], 'em_edicao')
        self.assertTrue(esteira.load()['squad-' + t['id']].get('previsao_enviada'), 'a tela da VSL para de pedir a previsão')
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


class SquadProjectTests(Base):
    TABLE = {'id': 'x', 'name': '2/3/6 V1', 'quantities': [2, 3, 6], 'unit_prices': [79, 69, 49]}

    def start(self, t):
        self.remote.tasks = {t['id']: t}
        self.login()
        data = {'potChange': 'sim', 'needsMaterial': 'nao', 'usageChange': 'nao', 'mentionsCount': 2,
                'complexity': 'simples', 'expectedDelivery': self.future()}
        SQ.perform(t['id'], 'iniciar', data, 'a_iniciar')

    def project(self, name='Projeto_2026'):
        folder = SQ.STORAGE.current('fatiador') / name
        folder.mkdir(parents=True)
        (folder / 'transcricao_bruta.json').write_text('{}')
        PROJ.create_meta(folder, 'Velho', 'Erehoney')
        return folder

    def test_name_and_price_table_from_the_task(self):
        self.assertEqual(SQ.split_name('FUNIL VSL 03 MOD - EREHONEY'), ('FUNIL VSL 03 MOD', 'Erehoney'))
        self.assertEqual(SQ.split_name('VSL 02 – Golden Nerves'), ('VSL 02', 'Golden Nerves'))
        self.assertEqual(SQ.split_name('Sem produto'), ('Sem produto', ''))
        self.assertEqual(SQ.price_table(self.TABLE), {'nome': '2/3/6 V1', 'kits': [
            {'quantidade': 2, 'unitario': '79', 'total': '158'}, {'quantidade': 3, 'unitario': '69', 'total': '207'},
            {'quantidade': 6, 'unitario': '49', 'total': '294'}]})
        self.assertEqual(SQ.price_table({'quantities': [1], 'unit_prices': [39.9]})['kits'][0]['unitario'], '39.9')
        for bad in (None, {'quantities': [1, 2], 'unit_prices': [10]}, {'quantities': [0], 'unit_prices': [10]},
                    {'quantities': ['x'], 'unit_prices': [10]}, {'quantities': [1], 'unit_prices': [-1]}):
            self.assertIsNone(SQ.price_table(bad))

    def test_start_edit_prepares_the_project_of_the_task(self):
        t = task(1, name='FUNIL VSL 03 MOD - EREHONEY', price_table=self.TABLE, old_product_name='Velho',
                 creation_obs='Atenção aos valores', deadline='2026-12-10', task_link='https://app.clickup.com/t/1',
                 vsl_link='https://drive.google.com/file/d/abc/view')
        self.start(t)
        setup = SQ.load_setup(t['id'])
        self.assertEqual((setup['nome'], setup['funil'], setup['produto_novo'], setup['produto_antigo']),
                         ('FUNIL VSL 03 MOD - EREHONEY', 'FUNIL VSL 03 MOD', 'Erehoney', 'Velho'))
        self.assertEqual((setup['tipo'], setup['prazo'], setup['obs']), ('ripagem', '2026-12-10', 'Atenção aos valores'))
        self.assertEqual(setup['oferta'], 'para 2/3/6 (79/69/49 - 158/207/294)')
        # Sem material baixado, a demanda ainda não aparece em Projetos recentes.
        self.assertEqual(SQ.pending(), {'itens': []})
        info = SQ.project_info(t['id'])
        self.assertEqual((info['config']['produto_novo'], info['material'], info['projeto']), ('Erehoney', None, None))
        self.assertEqual(SQ.material_state(t)['origem'], 'Google Drive')

        # Baixando: aparece carregando.
        job = M.Job('squad_material', 'teste', None, task_id=t['id'])
        job.status, job.pct, job.step = 'executando', .4, 'Baixando a VSL da task'
        with patch.dict(M.JOBS, {job.id: job}):
            [row] = SQ.pending()['itens']
            self.assertEqual((row['estado'], row['pct'], row['nome']), ('baixando', .4, 'FUNIL VSL 03 MOD - EREHONEY'))
            self.assertEqual(SQ.material_state(t)['baixando'], job.id)
        # Baixada: pronta para ripar.
        folder = SQ.STORAGE.current('ferramentas') / SQ.FOLDER / t['id']
        (folder / 'vsl.mp4').write_bytes(b'video')
        (folder / 'material.json').write_text(json.dumps({'arquivo': 'vsl.mp4', 'url': t['vsl_link'], 'tamanho': 5,
                                                          'baixado_em': SQ._now_iso()}))
        [row] = SQ.pending()['itens']
        self.assertEqual((row['estado'], row['arquivo']), ('pronto', 'vsl.mp4'))

        # Transcrição que falha depois de criar a pasta: "em preparação" só enquanto ela roda.
        failed = SQ.STORAGE.current('fatiador') / 'Falhou'
        failed.mkdir(parents=True)
        PROJ.create_meta(failed, 'Velho', 'Erehoney')
        SQ.link_project(failed, t['id'])
        self.assertEqual(SQ.project_of(t['id']), {'pasta': 'Falhou', 'pronto': False})
        self.assertEqual(SQ.pending(), {'itens': []})
        SQ.preparation_ended(t['id'].upper())
        self.assertIsNone(SQ.project_of(t['id']))
        self.assertEqual(SQ.pending()['itens'][0]['estado'], 'pronto')

        # A transcrição cria o projeto e liga à task: nome da demanda e selo Squad.
        out = self.project()
        SQ.link_project(out, t['id'])
        SQ.preparation_ended(t['id'])
        self.assertEqual(SQ.pending(), {'itens': []})
        self.assertEqual(SQ.project_of(t['id']), {'pasta': out.name, 'pronto': True})
        self.assertEqual(SQ.material_state(t)['projeto'], {'pasta': out.name, 'pronto': True})
        row = PROJ.summary(out)
        self.assertEqual((row['nome'], row['produto'], row['squad']['task_id']), ('FUNIL VSL 03 MOD - EREHONEY', 'Erehoney', t['id']))
        local = SQ.local_config(out.name)['config']
        self.assertEqual((local['tabela']['nome'], local['oferta']), ('2/3/6 V1', 'para 2/3/6 (79/69/49 - 158/207/294)'))
        # Atualizar a configuração (ex.: gestor mudou a obs) mantém o projeto ligado.
        SQ.save_setup(t | {'creation_obs': 'Nova obs'})
        self.assertEqual((SQ.load_setup(t['id'])['obs'], SQ.load_setup(t['id'])['projeto']), ('Nova obs', out.name))
        self.assertIsNone(SQ.local_config(self.project('Outro').name)['config'])

    def test_project_info_works_offline_with_the_saved_setup(self):
        t = task(2, name='VSL - Produto', task_type='otimizacao')
        self.start(t)
        self.remote.tasks = {}
        with patch.object(SQ.requests, 'request', side_effect=SQ.requests.ConnectionError()):
            info = SQ.project_info(t['id'])
        self.assertEqual((info['config']['tipo'], info['config']['produto_novo']), ('otimizacao', 'Produto'))
        self.assertIn('internet', info['aviso'])
        with self.assertRaises(SQ.SquadError) as missing:
            SQ.project_info(task(3)['id'])
        self.assertEqual(missing.exception.status_code, 404)


class SquadTranscriptionTests(Base):
    """A transcrição iniciada por uma demanda cria o projeto já ligado à task."""

    @classmethod
    def setUpClass(cls):
        import test_trocas_completas as flow
        flow.FlowTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        import test_trocas_completas as flow
        flow.FlowTests.tearDownClass.__func__(cls)

    def test_new_project_carries_the_task(self):
        import shutil
        import app
        t = task(9, name='VSL 55 - GLYCOWISE', task_type='otimizacao',
                 price_table={'name': '1/3/6 V1', 'quantities': [1, 3, 6], 'unit_prices': [59, 39, 29]})
        SQ.save_setup(t)
        src = Path(self.storage.name) / 'upload.mp4'
        shutil.copy2(self.source, src)
        data = {'words': [{'text': 'GlycoWise', 'start': 1000, 'end': 1500, 'speaker': 'A'}],
                'utterances': [{'text': 'GlycoWise', 'start': 1000, 'end': 1500, 'speaker': 'A'}],
                'audio_duration': 8, 'language_code': 'en'}
        selection = {'inicio_ms': 0, 'fim_ms': 8000, 'duracao_original_s': 8, 'segunda_metade': False}
        states = []
        with patch.object(app.RECORTE, 'prepare', side_effect=lambda media, *_args, **_kw: (media, selection)), \
                patch.object(app.RECORTE, 'restore_times', return_value=data), patch.object(app, 'transcribe', return_value=data), \
                patch.object(app, 'set_state', side_effect=lambda jid, **kw: states.append(kw)):
            app.run_job('t', src, 'GlycoWise.mp4', 'en', '', 0, 10,
                        prod={'product': 'Glycowise', 'novo': 'Glycowise', 'otimizacao': True, 'squad': t['id']})
        self.assertEqual(states[-1]['status'], 'done', states[-1])
        out = SQ.STORAGE.current('fatiador') / states[-1]['folder']
        row = PROJ.summary(out)
        self.assertEqual((row['nome'], row['squad']['tipo']), ('VSL 55 - GLYCOWISE', 'Otimização'))
        self.assertEqual(SQ.project_of(t['id']), {'pasta': out.name, 'pronto': True})
        self.assertEqual(SQ.load_setup(t['id'])['projeto'], out.name)
        self.assertNotIn(t['id'], SQ.PREPARING)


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
                self.assertEqual(names, ['material.json', 'outro.mp4', 'squad.json'])

    def test_html_page_link_explains_how_to_fix(self):
        with tempfile.TemporaryDirectory() as tmp:
            storage = Path(tmp)
            page = Path(self.files.name) / 'pagina.html'
            page.write_text('<html>player</html>')
            with patch.object(SQ.STORAGE, 'current', lambda kind: storage), patch.object(SQ.STORAGE, 'roots', lambda kind: [storage]):
                t = task(8)
                with self.assertRaises(ValueError) as error:
                    SQ._download(M.Job('squad_material', 'teste', None), t['id'], self.url.replace('vsl.mp4', 'pagina.html'), 'a.mp4', 'x')
                self.assertIn('abriu uma página', str(error.exception))
                self.assertEqual([p.name for p in (storage / SQ.FOLDER / t['id']).iterdir()], [])


if __name__ == '__main__':
    unittest.main()


class PrevisionHintTests(unittest.TestCase):
    """A Previsão da task vem com a quantidade de menções contada na transcrição que o app já fez."""
    TASK = '1b4e28ba-2fa1-11d2-883f-0016d3cca427'

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name) / 'vsl'
        self.folder.mkdir()
        (self.folder / '_fonte.mp4').write_bytes(b'vsl')
        self.plan = {'produto': 'Eregummy', 'produto_novo': 'Novagummy', 'itens': []}

    def hint(self, index=True, plan=None):
        from plataforma import trocas as T
        with patch.object(SQ, '_project_index', return_value={self.TASK: self.folder} if index else {}), \
                patch.object(T, 'load', return_value=plan or self.plan):
            return SQ.prevision_hint(self.TASK)

    def test_counts_mentions_including_close_spellings(self):
        text = 'Meet Eregummy today. Eregummy works. Ask about Eregumy now.'
        words = [{'text': w, 'start': i * 300, 'end': i * 300 + 250, 'speaker': 'A'} for i, w in enumerate(text.split())]
        (self.folder / 'transcricao_bruta.json').write_text(json.dumps({'words': words}))
        result = self.hint()
        self.assertTrue(result['pronto'])
        self.assertEqual(result['produto_antigo'], 'Eregummy')
        self.assertEqual(result['mencoes'], 3)  # "Eregumy" também conta, como na tela da VSL

    def test_without_transcript_or_project_reports_preparing_or_not_ready(self):
        self.assertEqual(self.hint(), {'pronto': False, 'preparando': True})
        with patch.object(SQ, 'PREPARING', {}), patch.object(M, 'JOBS', {}):
            self.assertEqual(self.hint(index=False), {'pronto': False, 'preparando': False})
        with patch.object(SQ, 'PREPARING', {self.TASK: 'pasta'}):
            self.assertTrue(self.hint(index=False)['preparando'])

    def test_never_invents_a_count_without_the_old_product(self):
        result = self.hint(plan={'produto': '', 'itens': []})
        self.assertIsNone(result['mencoes'])
        self.assertIn('produto antigo', result['motivo'])
        self.assertEqual(self.hint(plan={'somente_valores': True, 'itens': []})['mencoes'], 0)
