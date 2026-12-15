import unittest
from unittest.mock import patch

from plataforma import produto_detectado as PD


def transcript(text):
    words, ms = [], 0
    for token in text.split():
        words.append({'text': token, 'start': ms, 'end': ms + 200, 'speaker': 'A'})
        ms += 250
    return {'words': words}


class ProductDetectionTests(unittest.TestCase):
    """Casos vindos de VSLs reais: nomes de pessoas e nacionalidades não podem vencer o produto."""

    def detect(self, text):
        from app import detect_product
        # Simula o Windows: sem /usr/share/dict.
        with patch('app.DICT', set()), patch('app.NAMES', set()):
            return detect_product(transcript(text))

    def test_contextual_variants_stay_in_review_without_picking_up_a_competitor(self):
        from app import find_phrases

        raw = transcript('Buy two bottles of Olacept. I found Oliscept. Try Oliscept. '
                         'Taking Olisep daily. Try Olisep now. Aricept is a competitor.')
        rows, _ = find_phrases(raw, 'Olacept', '', 'GoldenBrain')
        self.assertEqual(len(rows), 5)
        self.assertEqual({v.rstrip('.') for row in rows for v in row.get('mencoes_revisar', [])},
                         {'Oliscept', 'Olisep'})
        self.assertFalse(any('Aricept' in row['text'] for row in rows))

    def test_person_brand_like_ford_does_not_win(self):
        story = 'Back in 1913, Henry Ford changed everything. Ford built cars for everyone. Then Ford said no. ' * 8
        offer = ('That is why I created Soda Peak. Two bottles of Soda Peak changed my life. '
                 'Soda Peak works fast. Try Soda Peak today. ')
        found = self.detect(story + offer)
        self.assertEqual(found['product'], 'Soda Peak')
        self.assertNotIn('Ford', [a['nome'] for a in found['alternativas']])

    def test_nationalities_do_not_win(self):
        chatter = ('This Korean pink gelatin is stronger. The Brazilian man eats it. '
                   'Korean women love the Korean recipe. ') * 10
        offer = 'I named it Gelagen. Take Gelagen daily. Three bottles of Gelagen. Gelagen works. '
        self.assertEqual(self.detect(chatter + offer)['product'], 'Gelagen')

    def test_character_names_and_possessives_lose_to_product_context(self):
        story = "Tom's boat was huge. Jenna said hello. Tom's wife smiled. Jenna looked at me. " * 10
        offer = 'You can order Nerve Alive now. Nerve Alive works. Six bottles of NervaLive. Start taking Nerva Live. '
        found = self.detect(story + offer)
        self.assertIn(compact(found['product']), {'nervealive', 'nervalive'})
        self.assertNotIn(compact(found['product']), {'tom', 'toms', 'jenna'})

    def test_three_word_name_is_not_cut(self):
        text = 'The formula became known as Soda Honey Boost. Take Soda Honey Boost daily. Soda Honey Boost works. ' * 3
        self.assertEqual(self.detect(text)['product'], 'Soda Honey Boost')

    def test_sound_alike_spellings_are_summed(self):
        ranked = PD.rank(transcript('Take Gelagen now. Try Jellagen today. Order Gelagen. Bottles of Jellagen help. ')['words'])
        self.assertEqual(ranked[0]['mencoes'], 4)

    def test_close_race_asks_for_confirmation(self):
        text = 'Take Alpha Max now. Take Beta Max now. Alpha Max works. Beta Max works. Alpha Max helps. Beta Max helps. '
        self.assertTrue(self.detect(text)['confirmar'])


class SoundAlikeMentionTests(unittest.TestCase):
    def test_vowel_errors_go_to_review(self):
        from plataforma.mencoes import spans
        for heard in ('Soda Pick', 'Soda Pique', 'Soda Pic', 'Sodapick'):
            with self.subTest(heard=heard):
                found = spans(heard.split(), ['Soda Peak'])
                self.assertTrue(found)
                self.assertLess(found[0][2], 1)  # revisão do editor, nunca troca automática

    def test_unrelated_words_are_not_flagged(self):
        from plataforma.mencoes import spans
        for heard in ('Soda Park', 'Breath Then', 'Pro Denton'):
            with self.subTest(heard=heard):
                self.assertEqual(spans(heard.split(), ['Soda Peak', 'Breath Zen', 'ProDentim']), [])


def compact(value):
    return ''.join(c for c in value.casefold() if c.isalnum())


if __name__ == '__main__':
    unittest.main()
