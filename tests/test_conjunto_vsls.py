"""Conjunto de VSLs de teste: refaz a ripagem de uma VSL aprovada e compara com o gabarito."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'qa'))
import conjunto_vsls as CJ  # noqa: E402
import app  # noqa: E402
from plataforma import automatico as A, ml_core as M, trocas as T, visuais as VIS  # noqa: E402


class ConjuntoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.source = Path(cls.temp.name) / 'source.mp4'
        subprocess.run([M.FFMPEG, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=blue:s=160x90:r=25:d=8', '-f', 'lavfi',
                        '-i', 'sine=frequency=220:duration=8', '-c:v', 'libx264', '-c:a', 'aac', '-shortest', str(cls.source)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.case = self.root / 'VSL Teste'
        self.case.mkdir()
        shutil.copy(self.source, self.case / '_fonte.mp4')
        words = [{'text': t, 'start': s, 'end': s + 300, 'speaker': sp} for t, s, sp in
                 [('Oldbrand', 1000, 'A'), ('works.', 1400, 'A'), ('Get', 2500, 'A'), ('three', 2800, 'A'), ('bottles.', 3100, 'A'),
                  ('Try', 5000, 'B'), ('Oldbrand.', 5400, 'B'), ('Grab', 6200, 'B'), ('six', 6500, 'B'), ('bottles.', 6800, 'B')]]
        raw = {'words': words, 'utterances': [{'speaker': 'A', 'start': 1000, 'end': 3400}, {'speaker': 'B', 'start': 5000, 'end': 7100}],
               'audio_duration': 8}
        (self.case / 'transcricao_bruta.json').write_text(json.dumps(raw))
        app.write_phrases(self.case, raw, 'Oldbrand', '', 'Newbrand', False, 0)
        plan = T.build(self.case, 'Oldbrand')
        T.save(self.case, [{'id': r['id'], 'aprovado': True} for r in plan['itens']])
        config = A.validate({'pasta': '', 'pasta_opcional': True, 'autoriza': True, 'vozes': {'A': 'voice_a', 'B': 'voice_b'}}, False)
        T.write(A.path(self.case), {'config': config, 'produto': 'Oldbrand', 'estado': 'concluido', 'fase': 'entrega', 'textos': True})
        VIS.save(self.case, {'sem_takes': True})

    def test_same_result_is_equal_and_approved_folder_is_untouched(self):
        before = (T.plan_path(self.case)).read_bytes()
        result = CJ.check_case(self.case)
        self.assertTrue(result['igual'], result)
        self.assertEqual(result['falas_aprovadas'], 2)
        self.assertEqual(result['takes'], [])
        self.assertEqual(T.plan_path(self.case).read_bytes(), before)
        self.assertTrue((self.case / CJ.GABARITO).is_file())

    def test_text_the_editor_changed_shows_as_difference(self):
        plan = T.load(self.case)
        T.save(self.case, [{'id': plan['itens'][1]['id'], 'novo': 'Try Newbrand today.'}])
        result = CJ.check_case(self.case)
        self.assertFalse(result['igual'])
        [diff] = result['falas']
        self.assertEqual(diff['diferenca'], 'texto novo diferente')
        self.assertEqual(diff['aprovado']['novo'], 'Try Newbrand today.')
        self.assertIn('DIFERENTE', CJ.render([result]))

    def test_frozen_gabarito_is_reused(self):
        CJ.check_case(self.case)
        gabarito = json.loads((self.case / CJ.GABARITO).read_text())
        gabarito['falas'] = gabarito['falas'][:1]
        (self.case / CJ.GABARITO).write_text(json.dumps(gabarito))
        result = CJ.check_case(self.case)
        self.assertEqual([d['diferenca'] for d in result['falas']], ['fala trocada que não foi aprovada'])

    def test_takes_moments_are_compared(self):
        library = self.root / 'takes'
        library.mkdir()
        shutil.copy(self.source, library / 'PRODUTO.mp4')
        VIS.save(self.case, {'sem_takes': False, 'root': str(library)})
        state = VIS.detect(self.case)
        self.assertTrue([m for m in state['mentions'] if m['selected']])
        result = CJ.check_case(self.case)
        self.assertTrue(result['igual'], result)
        self.assertGreater(result['takes_aprovados'], 0)
        # O editor tirou o take de uma menção: o app ainda cobre esse momento.
        (self.case / CJ.GABARITO).unlink()
        state = VIS.load(self.case)
        state['mentions'][0]['selected'] = False
        VIS.write(self.case, state)
        result = CJ.check_case(self.case)
        self.assertIn('take num momento que não foi aprovado', [d['diferenca'] for d in result['takes']])

    def test_main_writes_report_and_exit_code(self):
        self.assertEqual(CJ.main([str(self.root), '--so-falas']), 0)
        self.assertIn('1 de 1 VSLs iguais', (self.root / 'relatorio_conjunto.md').read_text())
        self.assertFalse((self.case / CJ.WORK).exists())  # a cópia de trabalho não se acumula
        self.assertTrue((self.case / CJ.GABARITO).is_file())
        (self.root / 'quebrada').mkdir()
        (self.root / 'quebrada' / 'transcricao_bruta.json').write_text('{}')
        self.assertEqual(CJ.main([str(self.root), '--so-falas']), 1)
        self.assertIn('ERRO', (self.root / 'relatorio_conjunto.md').read_text())
        self.assertFalse((self.root / 'quebrada' / CJ.WORK).exists())


if __name__ == '__main__':
    unittest.main()
