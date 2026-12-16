import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from plataforma import ciclo_revisao as CR


class ClassifyTests(unittest.TestCase):
    def test_review_notes_become_reasons(self):
        self.assertEqual(CR.classify('O pote antigo aparece no minuto 3'), ['produto_antigo', 'imagem'])
        self.assertEqual(CR.classify('Kit de 6 com preço errado'), ['kit_oferta'])
        self.assertEqual(CR.classify('A voz ficou robótica e o volume baixo'), ['audio'])
        self.assertEqual(CR.classify('Trocar a voz errada do speaker B'), ['speaker'])
        self.assertIn('legenda', CR.classify('legenda com nome antigo do produto'))
        self.assertEqual(CR.classify('Mudar a cor do botão'), ['outro'])


class RecordTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / 'a'
        (self.out / 'trocas').mkdir(parents=True)

    def test_each_review_round_counts_once(self):
        task = {'status': 'em_ajustes', 'review_note': 'Preço do kit de 3 errado', 'comments_count': 2, 'sent_to_review_at': 't1'}
        self.assertEqual(CR.record_return(self.out, task)['categorias'], ['kit_oferta'])
        self.assertIsNone(CR.record_return(self.out, task))
        self.assertIsNone(CR.record_return(self.out, task | {'status': 'em_revisao', 'sent_to_review_at': 't2'}))
        self.assertTrue(CR.record_return(self.out, task | {'sent_to_review_at': 't2'}))
        self.assertEqual(len(CR.load(self.out)['retornos']), 2)
        self.assertEqual(CR.last_return(self.out)['rotulos'], ['Kits e preços'])

    def test_same_stop_in_a_row_counts_once(self):
        CR.record_stop(self.out, 'vozes', 'Um áudio tem alertas.')
        CR.record_stop(self.out, 'vozes', 'Um áudio tem alertas.')
        CR.record_stop(self.out, 'takes', 'Escolha a pasta dos takes.')
        self.assertEqual(len(CR.load(self.out)['paradas']), 2)

    def test_summary_counts_only_tracked_projects(self):
        clean, stopped, old = self.root / 'b', self.out, self.root / 'velho'
        for folder in (clean, old):
            (folder / 'trocas').mkdir(parents=True)
        CR.touch(clean)
        CR.record_stop(stopped, 'vozes', 'Um áudio tem alertas.')
        CR.record_decision(stopped, 'audios')
        CR.record_return(stopped, {'status': 'em_ajustes', 'review_note': 'Volume baixo na voz', 'comments_count': 3})
        result = CR.summary([clean, stopped, old])
        self.assertEqual(result['vsls'], 2)
        self.assertEqual(result['sem_parada_pct'], 50)
        self.assertEqual(result['alteracoes_por_vsl'], 1.5)
        self.assertEqual(result['decisoes_por_vsl'], 0.5)
        self.assertEqual(result['motivos'][0]['tipo'], 'audio')


class EsteiraHookTests(unittest.TestCase):
    def test_squad_return_is_recorded_on_the_linked_project(self):
        from plataforma import esteira as E
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'proj'
            (out / 'trocas').mkdir(parents=True)
            demands = {'squad-1': {'id': 'squad-1', 'pasta': str(out)}}
            updates = {}
            with patch.object(E, 'load', return_value=demands), patch.object(E, 'project_dir', return_value=out), \
                 patch.object(E, 'update', side_effect=lambda did, **kw: updates.setdefault(did, {}).update(kw)):
                E._track_reviews([{'id': '1', 'status': 'em_ajustes', 'review_note': 'Logo antigo na cena final', 'comments_count': 1},
                                  {'id': '2', 'status': 'em_ajustes', 'review_note': 'x'}])
            self.assertEqual(updates, {'squad-1': {'squad_status': 'em_ajustes'}})
            saved = json.loads((out / CR.FILE).read_text())
            self.assertEqual(saved['retornos'][0]['categorias'], ['imagem'])


if __name__ == '__main__':
    unittest.main()
