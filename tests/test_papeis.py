"""Papel das menções de forma: a forma nova nunca fica criticada."""
import unittest

from plataforma import formas as F, papeis as P


def roles(text):
    return [(m['palavra'], m['papel']) for m in P.analyze(text)]


def config(source='dropper', target='capsule', **kw):
    return F.normalize({'ativo': True, 'origem': source, 'destino': target, **kw})


def words(text, speaker='A', gap=0):
    out, t = [], gap
    for w in text.split():
        out.append({'text': w, 'start': t, 'end': t + 300, 'speaker': speaker})
        t += 350
    return out


class RoleTests(unittest.TestCase):
    def test_product_and_rival(self):
        cases = {
            'Pills are a waste of money.': [('Pills', 'rival')],
            'Capsules simply do not work for nerve pain.': [('Capsules', 'rival')],
            'Our drops are absorbed in seconds under the tongue.': [('drops', 'produto')],
            'Our drops work, unlike pills.': [('drops', 'produto'), ('pills', 'rival')],
            'Drops are better than pills.': [('Drops', 'produto'), ('pills', 'rival')],
            'Pills are worse than drops.': [('Pills', 'rival'), ('drops', 'produto')],
            "Unlike pills, drops don't get destroyed.": [('pills', 'rival'), ('drops', 'produto')],
            'These capsules changed my life.': [('capsules', 'produto')],
            'I tried pills for years and nothing helped.': [('pills', 'rival')],
            'Capsules are full of fillers.': [('Capsules', 'rival')],
            'As cápsulas não funcionam, mas nossas gotas sim.': [('cápsulas', 'rival'), ('gotas', 'produto')],
            'Em vez de cápsulas, use nossas gotas.': [('cápsulas', 'rival'), ('gotas', 'produto')],
            'Los comprimidos no funcionan.': [('comprimidos', 'rival')],
            'Nothing could stop our drops.': [('drops', 'produto')],
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(roles(text), expected)

    def test_arguments_limit_rival_choice(self):
        self.assertEqual(P.rival_for('Pills are a waste of money.', config())[0], 'dropper')
        choice, reason = P.rival_for('Pills get destroyed by stomach acid.', config())
        self.assertIsNone(choice)
        self.assertIn('digestão', reason)
        # Argumento de gosto vale para gotas: a crítica passa para outra forma compatível.
        self.assertEqual(P.rival_for('Capsules taste bitter.', config(source='patch'))[0], 'dropper')
        self.assertEqual(P.rival_for('Pills are useless.', config(rival='patch'))[0], 'patch')


class AdaptTests(unittest.TestCase):
    def test_new_form_is_never_left_criticized(self):
        c = config()
        state = {'palavras': P.preferred_words(['Our drops are pure. Two drops are enough.'])}
        text, notes = F.adapt('Pills are a waste of money.', c, state)
        self.assertEqual(text, 'Drops are a waste of money.')
        self.assertFalse(F.pending(notes))
        text, _ = F.adapt('Our drops work, unlike pills.', c, state)
        self.assertEqual(text, 'Our capsules work, unlike drops.')

    def test_argument_that_hits_new_form_stays_pending(self):
        original = 'Unlike capsules, which get destroyed by stomach acid, our drops go straight to your bloodstream.'
        text, notes = F.adapt(original, config())
        self.assertEqual(text, original)
        self.assertTrue(F.pending(notes))

    def test_old_form_criticism_is_kept(self):
        original = 'Most drops on the market are diluted, ours are concentrated.'
        text, notes = F.adapt(original, config(uso_novo='Take two capsules a day.'))
        self.assertEqual(text, original)
        self.assertIn(F.OLD_RIVAL_KEPT, notes)

    def test_portuguese_agreement(self):
        state = {'palavras': P.preferred_words(['nossas gotas'])}
        self.assertEqual(F.adapt('As cápsulas não funcionam.', config(), state)[0], 'As gotas não funcionam.')
        self.assertEqual(F.adapt('Os conta-gotas não funcionam, mas nossas cápsulas sim.', config('capsule', 'dropper'))[0],
                         'As cápsulas não funcionam, mas nossos conta-gotas sim.')

    def test_advantages_rotate_instead_of_repeating(self):
        c = config(descricao_nova='Nervelin comes in capsules.', vantagens=['Capsules are easy to swallow.', 'Each capsule has the exact amount.'])
        state = {}
        first = F.adapt('Our drops are absorbed in seconds under the tongue.', c, state)[0]
        second = F.adapt('Our drops enter the bloodstream fast.', c, state)[0]
        self.assertEqual([first, second], ['Capsules are easy to swallow.', 'Each capsule has the exact amount.'])

    def test_config_validation(self):
        self.assertEqual(config(vantagens='A\n\nB')['vantagens'], ['A', 'B'])
        with self.assertRaises(ValueError):
            config(rival='capsule')
        with self.assertRaises(ValueError):
            config(rival='unknown')
        self.assertNotIn('vantagens', config())


class AugmentTests(unittest.TestCase):
    def test_sentence_criticizing_new_form_becomes_a_row(self):
        raw = {'words': words('Our drops are pure. Pills are a waste of money.')}
        rows = F.augment([], raw, config(), ['Nervelin'], 'Nervelin')
        texts = {r['text']: r for r in rows}
        self.assertIn('Pills are a waste of money.', texts)
        self.assertEqual(texts['Pills are a waste of money.']['novo'], 'Drops are a waste of money.')
        self.assertTrue(texts['Pills are a waste of money.']['forma_detectada'])


if __name__ == '__main__':
    unittest.main()
