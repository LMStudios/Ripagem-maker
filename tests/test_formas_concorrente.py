"""Forma de outro remédio não é a forma do produto: "he took Viagra… take the pill" fica como está."""
import unittest

from plataforma import formas as F
from test_formas_continuacao import words

CONFIG = F.normalize({'ativo': True, 'origem': 'capsule', 'destino': 'gummy', 'uso_novo': 'Chew two gummies a day.'})
STORY = [("My doctor gave me Viagra and it cost a fortune.", 'A'),
         ("Every night I had to take the pill an hour before.", 'A'),
         ("And the pills gave me headaches.", 'A'),
         ("That is why I created Origami.", 'A'),
         ("Just take one capsule every morning with water.", 'A')]


def product_row(raw, text, new):
    spoken = [w for w in raw['words'] if w['text'] in text.split()]
    return {'start': spoken[0]['start'], 'end': spoken[-1]['end'], 'text': text, 'novo': new, 'origem': 'produto'}


class RivalPillTests(unittest.TestCase):
    def rows(self, script):
        raw = {'words': words(script)}
        start = next(i for i, (t, _) in enumerate(script) if 'Origami' in t)
        before = sum(len(t.split()) for t, _ in script[:start])
        w = raw['words'][before:before + len(script[start][0].split())]
        product = [{'start': w[0]['start'], 'end': w[-1]['end'], 'text': script[start][0],
                    'novo': script[start][0].replace('Origami', 'Nova'), 'origem': 'produto'}]
        return F.augment(product, raw, CONFIG, ['Origami'], 'Nova')

    def test_pill_of_a_named_rival_is_not_the_product(self):
        rows = self.rows(STORY)
        detected = [r for r in rows if r.get('forma_detectada')]
        self.assertTrue(all('Viagra' not in r['text'] and 'the pill' not in r['text'] and 'the pills' not in r['text'] for r in detected), detected)
        own = next(r for r in detected if 'every morning' in r['text'])
        self.assertNotIn('capsule', own['novo'].lower())

    def test_rival_in_the_same_clause(self):
        texts = ['Viagra is a pill that never worked for me.']
        sentences = [words([(texts[0], 'A')])]
        self.assertTrue(F.rival_reference(texts, sentences, 0, CONFIG))
        texts = ['Unlike Viagra, you just take this capsule.']
        sentences = [words([(texts[0], 'A')])]
        self.assertFalse(F.rival_reference(texts, sentences, 0, CONFIG))

    def test_teaser_before_the_name_still_counts_as_the_product(self):
        script = [("This one capsule changed my nights.", 'A'), ("My doctor gave me Viagra.", 'A'),
                  ("That is why I created Origami.", 'A')]
        detected = [r for r in self.rows(script) if r.get('forma_detectada')]
        self.assertTrue(any('This one capsule' in r['text'] for r in detected))


if __name__ == '__main__':
    unittest.main()


class SheetUsageTests(unittest.TestCase):
    def test_answer_saved_for_the_product_fills_the_next_demand(self):
        from unittest.mock import patch
        from plataforma import esteira as E, fichas as FI
        prefs = dict(E.DEFAULTS, vozes={})
        demand = {'produto_novo': 'Nova', 'forma': {'origem': 'capsule', 'destino': 'gummy'}, 'pasta_takes': '/x'}
        with patch.object(FI, 'get', return_value={'forma': 'gummy', 'uso_novo': 'Chew two gummies a day.'}):
            self.assertEqual(E.automatic_config(demand, prefs)['forma']['uso_novo'], 'Chew two gummies a day.')
        with patch.object(FI, 'get', return_value={'forma': 'powder', 'uso_novo': 'Mix one scoop.'}):
            self.assertFalse(E.automatic_config(demand, prefs)['forma'].get('uso_novo'))
