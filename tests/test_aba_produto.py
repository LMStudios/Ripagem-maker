"""Aba Produto da tela da VSL: o nome do produto antigo conferido e corrigido a qualquer momento (caso GLPro)."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_esteira as esteira_base
import test_nome_produto as NPT
from plataforma import automatico as A, esteira as E, nome_produto as NP, projetos as PROJ

GLPRO = ['GLPro', 'GL Pro', 'GLP Pro', 'GLPro', 'Gel Pro']


class ProductTabTests(NPT.Isolated):
    run_job = NPT.RunJobTests.run_job

    def setUp(self):
        NPT.Isolated.setUp(self)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.video = self.root / 'fonte.mp4'
        esteira_base.make_video(self.video)
        config = mock.patch.object(NPT.STORAGE, 'CONFIG', self.root / 'ajustes.json')
        config.start()
        self.addCleanup(config.stop)
        self.projects = self.root / 'projetos'
        self.projects.mkdir()

    def test_tab_shows_the_name_in_use_and_how_the_transcript_wrote_it(self):
        out, _, _, _ = self.run_job(GLPRO, {'product': 'GLPro', 'novo': 'GLYCORESET PRO'})
        card = NP.current(out)
        self.assertEqual((card['origem'], card['nome']), ('atual', 'GLPro'))
        self.assertGreater(card['mencoes'], 0)
        self.assertTrue(card['exemplos'])
        offered = {c['texto'] for c in card['opcoes']}
        self.assertIn('GLPro', offered)
        self.assertTrue(offered - {'GLPro'}, 'as outras grafias da transcrição aparecem para marcar')
        self.assertEqual(card['novo'], 'GLYCORESET PRO')

    def test_pending_confirmation_shows_the_same_card(self):
        out, _, _, _ = self.run_job(NPT.SCENARIOS['A'], {'product': '', 'novo': 'NewBrand'})
        card = NP.current(out)
        self.assertTrue(card['pendente'])
        self.assertEqual(card['nome'], 'Arigami')

    def test_correcting_the_name_searches_again_and_continues(self):
        out, _, _, _ = self.run_job(NPT.SCENARIOS['A'], {'product': 'Arigami', 'novo': 'NewBrand',
                                                         'automatico': {'vozes': {}}})
        with mock.patch.object(E, '_card_folder', return_value=out), mock.patch.object(A, 'submit') as submit:
            result = E.confirm_product('squad-x', 'Eregummy', ['Arigami', 'Origami'])
        self.assertEqual(result['produto'], 'Eregummy')
        self.assertGreater(result['frases'], 0)
        self.assertEqual(PROJ.read_meta(out)['produto'], 'Eregummy')
        submit.assert_called_once()
        self.assertEqual(NP.current(out)['nome'], 'Eregummy')

    def test_paused_by_the_editor_stays_paused(self):
        out, _, _, _ = self.run_job(NPT.SCENARIOS['A'], {'product': 'Arigami', 'novo': 'NewBrand',
                                                         'automatico': {'vozes': {}}})
        from plataforma import trocas as T
        state = A.load(out)
        state.update(estado='pausado', pausa_manual=True)
        T.write(A.path(out), state)
        with mock.patch.object(E, '_card_folder', return_value=out), mock.patch.object(A, 'submit') as submit:
            E.confirm_product('squad-x', 'Eregummy', [])
        submit.assert_not_called()


if __name__ == '__main__':
    unittest.main()
