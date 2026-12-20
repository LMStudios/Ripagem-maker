import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from plataforma import fichas as FI


class FakeTeam:
    def __init__(self, rows=None, fail=False):
        self.rows = rows or {}
        self.fail = fail
        self.sent = []

    def get_sheet(self, key):
        if self.fail:
            raise OSError('sem rede')
        return self.rows.get(key)

    def put_sheet(self, key, product, data):
        if self.fail:
            raise OSError('sem rede')
        self.sent.append((key, product, data))
        self.rows[key] = {'chave': key, 'produto': product, 'dados': data}
        return {'ok': True}


class SheetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, {'RIPAGEM_FICHAS': temp.name})
        env.start()
        self.addCleanup(env.stop)
        later = patch.object(FI, 'sync_later')  # sem threads: cada teste chama sync quando quer
        self.later = later.start()
        self.addCleanup(later.stop)
        FI._SYNCED.clear()

    def team(self, **kwargs):
        team = FakeTeam(**kwargs)
        patcher = patch.object(FI, '_team', return_value=team)
        patcher.start()
        self.addCleanup(patcher.stop)
        return team

    def test_save_keeps_valid_fields_with_their_time_and_asks_to_send(self):
        sheet = FI.save('Origami', {'forma': 'gummy', 'uso_novo': ' Take two gummies daily. ', 'preco_cheio': 197,
                                    'pasta_takes': '/Users/ana/Takes/Origami', 'desconhecido': 'x'})
        self.assertEqual(sheet['forma'], 'gummy')
        self.assertEqual(sheet['uso_novo'], 'Take two gummies daily.')
        self.assertEqual(sheet['preco_cheio'], '197')
        self.assertEqual(sheet['pasta_takes'], 'Origami')
        self.assertNotIn('desconhecido', sheet)
        self.assertEqual(set(sheet['campos']), {'forma', 'uso_novo', 'preco_cheio', 'pasta_takes'})
        self.assertTrue(json.loads((self.root / 'origami.json').read_text())['enviar'])
        self.later.assert_called_once_with('Origami', force=True)
        with self.assertRaisesRegex(ValueError, 'Forma'):
            FI.save('Origami', {'forma': 'potion'})

    def test_merge_takes_the_newest_change_field_by_field_and_adds_spellings(self):
        local = {'produto': 'Origami', 'forma': 'gummy', 'uso_novo': 'old', 'grafias': ['Origammy'],
                 'campos': {'forma': '2026-12-10T10:00:00', 'uso_novo': '2026-12-01T10:00:00', 'grafias': '2026-12-01T10:00:00'}}
        remote = {'forma': 'capsule', 'uso_novo': 'Take two gummies daily.', 'grafias': ['Oregami', 'origammy'],
                  'campos': {'forma': '2026-12-05T10:00:00', 'uso_novo': '2026-12-08T10:00:00', 'grafias': '2026-12-02T10:00:00'}}
        merged = FI.merge(local, remote)
        self.assertEqual(merged['forma'], 'gummy')
        self.assertEqual(merged['uso_novo'], 'Take two gummies daily.')
        self.assertEqual(merged['grafias'], ['Origammy', 'Oregami'])

    def test_sync_brings_the_team_sheet_and_sends_local_changes(self):
        team = self.team(rows={'origami': {'chave': 'origami', 'produto': 'Origami', 'dados': {
            'uso_novo': 'Take two gummies daily.', 'campos': {'uso_novo': '2026-12-08T10:00:00'}}}})
        FI.save('Origami', {'preco_cheio': '197'})
        sheet = FI.sync('Origami', force=True)
        self.assertEqual(sheet['uso_novo'], 'Take two gummies daily.')
        self.assertEqual(sheet['preco_cheio'], '197')
        self.assertEqual(team.sent[-1][2]['preco_cheio'], '197')
        self.assertNotIn('enviar', json.loads((self.root / 'origami.json').read_text()))
        sent = len(team.sent)
        FI.sync('Origami', force=True)
        self.assertEqual(len(team.sent), sent, 'nada mudou: não envia de novo')

    def test_adaptations_survive_sync_and_keep_product_and_usage_scope(self):
        team = self.team()
        plan = {'produto': 'Adesivo anterior', 'produto_novo': 'Origami',
                'forma': {'ativo': True, 'origem': 'patch', 'destino': 'dropper'}}
        row = {'original': 'It was on the skin.', 'novo': 'It was under the tongue.',
               'forma_confirmada': True, 'forma_justificativa': 'Procedimento confirmado pelo editor.'}
        FI.remember_adaptation(plan, row)
        FI.sync('Origami', force=True)
        self.assertEqual(team.sent[-1][2]['adaptacoes_uso'][0]['final'], row['novo'])
        with tempfile.TemporaryDirectory() as other:
            with patch.object(FI, 'root', return_value=Path(other)):
                FI.sync('Origami', force=True)
                memory = FI.adaptations_for(plan)
                self.assertEqual([entry['final'] for entry in memory], [row['novo']])
                self.assertTrue(memory[0]['revisar'])
                self.assertEqual(FI.adaptations_for(plan | {'produto_novo': 'Outro produto'}), [])
                self.assertEqual(FI.adaptations_for(plan | {'forma': plan['forma'] | {'via_uso': 'oral'}}), [])

    def test_without_network_the_local_sheet_still_works_and_is_sent_later(self):
        self.team(fail=True)
        FI.save('Origami', {'forma': 'gummy'})
        self.assertEqual(FI.sync('Origami', force=True)['forma'], 'gummy')
        self.assertTrue(json.loads((self.root / 'origami.json').read_text())['enviar'])
        team = self.team()
        FI.sync('Origami', force=True)
        self.assertEqual(team.rows['origami']['dados']['forma'], 'gummy')

    def test_team_data_is_cleaned_before_use(self):
        self.team(rows={'origami': {'chave': 'origami', 'produto': 'Origami', 'dados': {
            'forma': 'potion', 'uso_novo': {'x': 1}, 'grafias': ['Oregami', 7, None, 'x' * 900], 'outro': 'y',
            'campos': {'grafias': 'ontem'}}}})
        sheet = FI.sync('Origami', force=True)
        self.assertNotIn('forma', sheet)
        self.assertNotIn('uso_novo', sheet)
        self.assertNotIn('outro', sheet)
        self.assertEqual(sheet['grafias'][:2], ['Oregami', '7'])
        self.assertEqual(len(sheet['grafias'][2]), 500)

    def test_usage_only_comes_from_a_sheet_of_the_same_form(self):
        FI.save('Origami', {'forma': 'gummy', 'uso_novo': 'Take two gummies daily.', 'via_uso': 'oral'})
        self.assertEqual(FI.usage_for('Origami', 'gummy'), {'uso_novo': 'Take two gummies daily.', 'via_uso': 'oral'})
        self.assertEqual(FI.usage_for('Origami', 'capsule'), {})
        self.assertEqual(FI.usage_for('Outro', 'gummy'), {})

    def test_spellings_are_learned_once_without_the_name_itself(self):
        FI.learn_spellings('Prostavive', ['Prosta Vive', 'Prostavive', 'prosta vive', 'Prost a vive'])
        self.assertEqual(FI.get('Prostavive')['grafias'], ['Prosta Vive', 'Prost a vive'])
        self.assertIsNone(FI.learn_spellings('Prostavive', ['PROSTA VIVE']))


class SheetInPipelineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        env = patch.dict(os.environ, {'RIPAGEM_FICHAS': str(self.temp / 'fichas')})
        env.start()
        self.addCleanup(env.stop)
        later = patch.object(FI, 'sync_later')
        later.start()
        self.addCleanup(later.stop)

    def test_known_spellings_include_the_team_sheet(self):
        from plataforma import conferencia_mencoes as CM
        FI.save('Prostavive', {'grafias': ['Prosta Vive']})
        spellings = CM.known_spellings(self.temp, {'produto': 'Prostavive', 'itens': []})
        self.assertIn('Prosta Vive', spellings)

    def test_takes_folder_from_the_sheet_is_found_even_with_another_name(self):
        from plataforma import esteira as E
        root = self.temp / 'takes'
        (root / 'ORIGAMI gomas 2026').mkdir(parents=True)
        (root / 'Origami antigo').mkdir()
        prefs = {'pasta_takes': str(root)}
        self.assertEqual(E.find_takes({'produto_novo': 'Origami'}, prefs), '')
        FI.remember_takes('Origami', str(root / 'ORIGAMI gomas 2026'))
        self.assertEqual(E.find_takes({'produto_novo': 'Origami'}, prefs), str((root / 'ORIGAMI gomas 2026').resolve()))

    def test_form_conflict_asks_once_and_each_answer_updates_the_right_side(self):
        from plataforma import esteira as E
        FI.save('Origami', {'forma': 'gummy'})
        store = {'d1': {'id': 'd1', 'produto_novo': 'Origami', 'forma': {'origem': 'capsule', 'destino': 'dropper'}}}
        with patch.object(E, 'load', return_value=store), patch.object(E, 'save'):
            self.assertEqual(E.form_conflict(store['d1']), ('gummy', 'dropper'))
            E.resolve_form_conflict('d1', 'ficha')
            self.assertEqual(store['d1']['forma'], {'origem': 'capsule', 'destino': 'gummy'})
            self.assertIsNone(E.form_conflict(store['d1']))
            store['d1'].update(forma={'origem': 'capsule', 'destino': 'dropper'}, forma_conferida=None)
            E.resolve_form_conflict('d1', 'demanda')
            self.assertEqual(FI.get('Origami')['forma'], 'dropper')
            self.assertIsNone(E.form_conflict(store['d1']))


if __name__ == '__main__':
    unittest.main()
