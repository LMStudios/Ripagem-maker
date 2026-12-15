"""Classificador local: aprende com o editor, sem piorar a prova e sem esconder trechos da checagem."""
import os
import tempfile
import unittest

from plataforma import aprendizado as A, classificador as C, papeis as P

TEACH = ['Pills are overrated.', 'Capsules are so overrated.', 'Patches are overrated nowadays.', 'Gummies are overrated.',
         'Sprays are overrated.', 'Tablets are totally overrated.', 'Liquids are overrated.', 'Pills are honestly overrated.',
         'Capsules are overrated, trust me.', 'Patches are really overrated.', 'Gummies are completely overrated.',
         'Droppers are overrated.']


class ClassifierTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        os.environ['RIPAGEM_APRENDIZADO'] = temp.name
        self.addCleanup(os.environ.pop, 'RIPAGEM_APRENDIZADO', None)
        C._cache.clear()

    def teach(self, sentences):
        for text in sentences:
            form = P.mentions(text)[0][2]
            A.record(None, 'papel_corrigido', {'original': text, 'forma': form, 'papel': 'rival'})

    def test_rules_pass_the_fixed_test_set(self):
        state = C.public()
        self.assertFalse(state['ativo'])
        self.assertEqual(state['prova']['regras_prova'], 1.0)
        self.assertGreaterEqual(state['prova']['frases_prova'], 40)

    def test_needs_enough_editor_labels(self):
        self.teach(TEACH[:5])
        self.assertFalse(C.public()['ativo'])
        self.assertEqual(P.analyze('Powders are overrated.')[0]['papel'], 'produto')

    def test_learns_pattern_from_editor_without_breaking_the_test_set(self):
        self.assertEqual(P.analyze('Powders are overrated.', learned=False)[0]['papel'], 'produto')
        self.teach(TEACH)
        state = C.public()
        self.assertTrue(state['ativo'], state)
        self.assertGreaterEqual(state['prova']['modelo_validacao_cruzada'], state['prova']['regras_total'])
        learned = P.analyze('Powders are overrated.')[0]
        self.assertEqual((learned['papel'], learned['fonte'], learned['papel_regra']), ('rival', 'aprendido', 'produto'))
        # A prova fixa continua certa com o modelo ativo.
        self.assertEqual(state['prova']['modelo_prova'], 1.0)

    def test_model_that_breaks_the_test_set_stays_off(self):
        # Marcações que contradizem a prova (elogio marcado como crítica) não podem ativar o modelo.
        self.teach(['Our drops are pure.', 'These capsules changed my life.', 'Our gummies taste amazing.', 'Our drops are natural.',
                    'These drops changed my life.', 'Our patches are great.', 'Our capsules work.', 'These gummies are tasty.',
                    'Our spray is gentle.', 'These patches are thin.', 'Our powder dissolves.'])
        state = C.public()
        self.assertFalse(state['ativo'])
        self.assertEqual(P.analyze('Our drops are pure.')[0]['papel'], 'produto')

    def test_ignored_check_becomes_a_label(self):
        A.record(None, 'coerencia_ignorada', {'checagem': 'forma_nova_criticada', 'original': 'Capsules are bad for nothing.', 'forma_produto': 'capsule'})
        self.assertEqual(C.editor_labels(), [{'texto': 'Capsules are bad for nothing.', 'papeis': ['produto']}])


if __name__ == '__main__':
    unittest.main()
