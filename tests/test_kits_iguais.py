import unittest

from plataforma import kits_otimizacao as K, ofertas as O


def words(text):
    return [{'text': w, 'start': i * 400, 'end': i * 400 + 300, 'speaker': 'A'} for i, w in enumerate(text.split())]


SPEECH = ('The price of one bottle is $147. If you choose the 6-bottle kit now, you pay $49 per bottle. '
          'If you want the 3-bottle kit, it is $69 per bottle. And there is the 2-bottle kit, $79 per bottle.')


class SameKitsTests(unittest.TestCase):
    def adapt(self, prices, **options):
        return K.adapt({'words': words(SPEECH)}, K.parse_task(f'Valores: 2/3/6 → [{prices}]'), O.sentences, **options)

    def test_single_bottle_still_asks_until_the_editor_confirms(self):
        with self.assertRaisesRegex(ValueError, 'não está na task'):
            self.adapt('79-69-49')

    def test_confirmed_same_offer_changes_nothing(self):
        result = self.adapt('79-69-49', keep_extra=True)
        self.assertEqual((result['blocos'], result['novas_ofertas'], result['mapa_precos']), ([], [], {}))

    def test_confirmed_kits_change_only_the_prices(self):
        text = ' '.join(b['novo'] for b in self.adapt('79-59-39', keep_extra=True)['blocos'])
        self.assertIn('$39', text)
        self.assertIn('$59', text)
        self.assertNotIn('$147', text)
        self.assertEqual(text.count('2-bottle'), 0)

    def test_unit_price_without_per_bottle_is_not_read_as_the_total(self):
        speech = SPEECH.replace('2-bottle kit, $79 per bottle.', '2-bottle kit, $79, 60 days.')
        result = K.adapt({'words': words(speech)}, K.parse_task('Valores: 2/3/6 → [79-69-49]'), O.sentences, keep_extra=True)
        self.assertEqual(result['blocos'], [])


if __name__ == '__main__':
    unittest.main()
