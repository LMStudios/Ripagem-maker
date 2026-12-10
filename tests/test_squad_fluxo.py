"""Cada tipo de task do squad vai para o fluxo certo (sem rede e sem gravar nada no squad)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from plataforma import demandas as D  # noqa: E402
from plataforma import identidade_entrega as ID  # noqa: E402
from plataforma import ofertas as O  # noqa: E402
from plataforma import squad_fluxo as SF  # noqa: E402

COPY, EDITOR = 'c' * 8 + '-0000-0000-0000-' + 'c' * 12, 'e' * 8 + '-0000-0000-0000-' + 'e' * 12
PEOPLE = {COPY: {'id': COPY, 'role': 'copy', 'code_number': 75}, EDITOR: {'id': EDITOR, 'role': 'editor', 'code_number': 12}}


def row(**extra):
    base = {'id': '1' * 8 + '-0000-0000-0000-' + '1' * 12, 'name': 'CleanLung ML07', 'task_type': 'ml', 'status': 'a_iniciar',
            'funnel': 'CLEANLUNG', 'vsl_number': 1, 'lead_number': 1, 'lead_version': 1, 'ml_number': 7,
            'copy_id': COPY, 'editor_ids': [EDITOR], 'old_product_name': 'Glucovita',
            'ml_cut': {'start': {'link': 'https://cdn.example.com/inicio.mp4', 'from': '00:10', 'to': '02:30'},
                       'end': {'link': 'https://cdn.example.com/fim.mp4', 'from': '03:05', 'to': ''}}}
    base.update(extra)
    return base


class MlPlanTests(unittest.TestCase):
    def test_plan_uses_both_links_and_ranges(self):
        plan = SF.ml_plan(row(), PEOPLE)
        self.assertEqual(plan['base_url'], 'https://cdn.example.com/fim.mp4')
        self.assertEqual((plan['corte_original'], plan['fim_original']), ('03:05', ''))
        item = plan['variacoes'][0]
        self.assertEqual((item['url'], item['inicio'], item['fim'], item['ate_o_fim']),
                         ('https://cdn.example.com/inicio.mp4', '00:10', '02:30', False))
        self.assertTrue(plan['validacao']['ativo'])  # sem pitch na task: detecta no vídeo final
        self.assertEqual(plan['validacao']['termos'], 'Glucovita')
        self.assertEqual(D.validate(plan), ['FUNIL VSL 01 MOD - CLEANLUNG - LEAD 01 - V1 - ML07 - C75 - EV12 - PITCH PENDENTE'])

    def test_known_pitch_names_directly(self):
        plan = SF.ml_plan(row(pitches=[{'label': 'Pitch', 'time': '00:50:40:00'}]), PEOPLE)
        self.assertFalse(plan['validacao']['ativo'])
        self.assertEqual(D.validate(plan), ['FUNIL VSL 01 MOD - CLEANLUNG - LEAD 01 - V1 - ML07 - C75 - EV12 - PITCH 50:40'])

    def test_empty_times_mean_whole_video(self):
        cut = {'start': {'link': 'https://a.example.com/1.mp4', 'from': '', 'to': ''},
               'end': {'link': 'https://a.example.com/2.mp4', 'from': '', 'to': '10:00'}}
        plan = SF.ml_plan(row(ml_cut=cut, pitch_time='12:00'), PEOPLE)
        self.assertEqual(plan['corte_original'], '00:00')  # encaixe no começo da VSL do fim
        D.validate(plan)
        self.assertEqual(D.ml_range(plan['variacoes'][0], 95.5), (0.0, 95.5))
        self.assertEqual(D.ml_range(plan['variacoes'][0]), (0.0, None))
        manual = dict(plan, squad=None)
        with self.assertRaisesRegex(ValueError, 'maior que zero'):
            D.validate(manual)

    def test_missing_link_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'VSL do início e da VSL do fim'):
            SF.ml_plan(row(ml_cut={'start': {'link': ''}, 'end': {'link': 'https://x.example.com/v.mp4'}}), PEOPLE)

    def test_execute_cuts_both_videos(self):
        plan = SF.ml_plan(row(pitch_time='50:40', ml_cut={
            'start': {'link': 'https://a.example.com/1.mp4', 'from': '00:10', 'to': ''},
            'end': {'link': 'https://a.example.com/2.mp4', 'from': '03:05', 'to': '20:00'}}), PEOPLE)
        specs = []
        durations = {'lead': 150.0, 'base': 1500.0}
        job = SimpleNamespace(cancel=False, id='job1', context='', step='', result=None)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(D, 'download', side_effect=lambda job, url, label: 'base' if url.endswith('2.mp4') else 'lead'), \
                mock.patch.object(D.M, 'read_meta', side_effect=lambda vid: {'probe': {'duracao': durations[vid]}}), \
                mock.patch.object(D.M, 'render_job', side_effect=lambda job, spec: specs.append(spec) or {'arquivo': 'x.mp4'}), \
                mock.patch.object(D.M, 'OUT_DIR', Path(tmp)):
            result = D.execute(job, plan)
        spec = specs[0]
        self.assertEqual((spec['lead']['inicio'], spec['lead']['fim']), (10.0, 150.0))
        self.assertEqual((spec['body']['inicio'], spec['body']['fim']), (185.0, 1200.0))
        self.assertEqual(spec['opcoes']['nome'], 'FUNIL VSL 01 MOD - CLEANLUNG - LEAD 01 - V1 - ML07 - C75 - EV12 - PITCH 50-40')
        self.assertEqual(result['versoes'][0]['nomenclatura'],
                         'FUNIL VSL 01 MOD - CLEANLUNG - LEAD 01 - V1 - ML07 - C75 - EV12 - PITCH 50:40')

    def test_file_name_is_safe_everywhere(self):
        self.assertEqual(D.file_name('A - C? - PITCH 50:40'), 'A - C- - PITCH 50-40')


class PriceTableTests(unittest.TestCase):
    def test_demand_matches_offer_format(self):
        table = {'name': 'Padrão', 'quantities': [1, 3, 6], 'unit_prices': [59, 39.9, 29]}
        self.assertEqual(SF.price_demand(table), '?/?/? para 1/3/6 (59/39.90/29 - 59/119.70/174)')
        demand = SF.price_demand(table, [2, 3, 6])
        config = O.config({'demanda': demand})
        self.assertEqual([(k['original'], k['quantidade'], k['unitario'], k['total']) for k in config['kits']],
                         [(2, 1, '59', '59'), (3, 3, '39.9', '119.7'), (6, 6, '29', '174')])

    def test_incomplete_table_has_no_suggestion(self):
        self.assertIsNone(SF.price_demand({'quantities': [1, 3], 'unit_prices': [59, 39]}))
        self.assertIsNone(SF.price_demand({'quantities': [1, 3, 6], 'unit_prices': [59, 'x', 29]}))


class ProjectTests(unittest.TestCase):
    def test_project_options_per_type(self):
        ripagem = SF.project_options(row(task_type='ripagem', vsl_link='https://a.example.com/v.mp4', pitch_time='43:49'), PEOPLE)
        self.assertEqual((ripagem['product'], ripagem['novo'], ripagem['otimizacao']), ('Glucovita', 'CLEANLUNG', False))
        self.assertEqual(ripagem['nomenclatura']['copy'], 'C75')
        self.assertEqual(ripagem['nomenclatura']['editor'], 'EV12')
        self.assertEqual(ripagem['nomenclatura']['pitch_manual'], '43:49')
        otim = SF.project_options(row(task_type='otimizacao', vsl_link='https://a.example.com/v.mp4'), PEOPLE)
        self.assertTrue(otim['otimizacao'])
        self.assertEqual(otim['product'], otim['novo'])

    def test_delivery_name_follows_squad(self):
        task = row(task_type='otimizacao', price_table={'quantities': [1, 3, 6], 'unit_prices': [59, 39, 29]})
        with tempfile.TemporaryDirectory() as tmp:
            SF.save_task(tmp, SF.identity(task, PEOPLE))
            plan = {'produto_novo': 'CLEANLUNG', 'nomenclatura': {'numero_vsl': '02', 'copy': 'C75', 'editor': 'EV12', 'pitch_manual': '41:10'}}
            self.assertEqual(ID.identity(plan, tmp)['nome_sequencia'],
                             'FUNIL VSL 02 MOD - CLEANLUNG - LEAD 01 - V1 - ML07 - C75 - EV12 - PITCH 41:10 (1/3/6)')
            plan['nomenclatura']['pitch_manual'] = ''
            self.assertIn('PITCH A IDENTIFICAR (1/3/6)', ID.identity(plan, tmp)['nome_sequencia'])
            (Path(tmp) / 'transcricao_bruta.json').write_text(json.dumps({'words': []}))
            suggestion = SF.offer_suggestion(tmp)
        self.assertEqual(suggestion['demanda'], '?/?/? para 1/3/6 (59/39/29 - 59/117/174)')
        self.assertFalse(suggestion['kits_originais_identificados'])

    def test_project_without_task_keeps_app_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = {'produto_novo': 'Novo', 'nomenclatura': {'numero_vsl': '1', 'copy': 'C1', 'editor': 'EV1', 'pitch_manual': '10:00'}}
            self.assertEqual(ID.identity(plan, tmp)['nome_sequencia'], 'FUNIL VSL 01 MOD - NOVO - C1 - EV1 - PITCH 10:00')
            self.assertIsNone(SF.offer_suggestion(tmp))

    def test_download_moves_video_into_project_upload(self):
        task = row(task_type='ripagem', vsl_link='https://a.example.com/v.mp4')
        started = []
        job = SimpleNamespace(cancel=False, step='')
        with tempfile.TemporaryDirectory() as tmp:
            library, uploads = Path(tmp) / 'lib', Path(tmp) / 'up'

            def fake_download(job, url, label):
                (library / 'vid').mkdir(parents=True)
                (library / 'vid' / 'original.mp4').write_bytes(b'video')
                return 'vid'
            with mock.patch.object(SF.D, 'download', side_effect=fake_download), \
                    mock.patch.object(SF.M, 'vdir', side_effect=lambda vid: library / vid), \
                    mock.patch.object(SF.M, 'read_meta', return_value={'arquivo': 'original.mp4', 'probe': {'tem_audio': True}}), \
                    mock.patch.object(SF, 'UPLOADS', uploads), \
                    mock.patch.object(SF, 'PROJECT_STARTER', side_effect=lambda src, name, prod: started.append((src, name, prod)) or 'abc'):
                result = SF._download_project(job, task, PEOPLE, None)
            self.assertEqual(result, {'tipo': 'ripagem', 'transcricao': 'abc'})
            src, name, prod = started[0]
            self.assertEqual(src.read_bytes(), b'video')
            self.assertEqual(src.parent, uploads)
            self.assertFalse((library / 'vid').exists())  # não fica cópia na biblioteca
            self.assertEqual(name, 'CleanLung ML07.mp4')
            self.assertEqual(prod['squad']['id'], task['id'])

    def test_start_routes_by_type(self):
        submitted = []
        job = SimpleNamespace(to_dict=lambda: {'id': 'j1'})
        with mock.patch.object(SF.S, 'raw', return_value=(row(), PEOPLE)), \
                mock.patch.object(SF.D, 'submit', side_effect=lambda plan: submitted.append(plan) or job):
            self.assertEqual(SF.start('x'), {'tipo': 'ml', 'job': {'id': 'j1'}})
        self.assertEqual(submitted[0]['variacoes'][0]['inicio'], '00:10')
        queued = []
        with mock.patch.object(SF.S, 'raw', return_value=(row(task_type='otimizacao', vsl_link='https://a.example.com/v.mp4'), PEOPLE)), \
                mock.patch.object(SF.M, 'submit', side_effect=lambda *a, **k: queued.append((a, k)) or job):
            self.assertEqual(SF.start('x')['tipo'], 'otimizacao')
        self.assertEqual(queued[0][0][0], 'squad')
        with mock.patch.object(SF.S, 'raw', return_value=(row(task_type=None), PEOPLE)):
            with self.assertRaisesRegex(ValueError, 'fluxo manual'):
                SF.start('x')
        with mock.patch.object(SF.S, 'raw', return_value=(row(task_type='ripagem', vsl_link=''), PEOPLE)):
            with self.assertRaisesRegex(ValueError, 'link da VSL'):
                SF.start('x')


if __name__ == '__main__':
    unittest.main()
