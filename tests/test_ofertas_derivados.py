"""Economia, custo por dia, desconto e brindes acompanham a tabela nova de kits."""
import unittest

from plataforma import ofertas as O, valores as V

PITCH = ('The 6-bottle kit is our best value. That works out to just $49 a bottle, for a total of $294. '
         'You save $300 compared to the regular price. That is less than $2 a day. '
         'The 3-bottle kit is our most popular option. That works out to $69 a bottle, for a total of $207. '
         'That is 30% off. Plus you get 2 free bottles with the 6-bottle kit.')


def raw(text):
    words, t = [], 0
    for w in text.split():
        words.append({'text': w, 'start': t, 'end': t + 300, 'speaker': 'A'})
        t += 350
    return {'words': words}


def run(demand, **extra):
    data = raw(PITCH)
    cfg = O.config({'demanda': demand, **extra})
    tiers = {r['original']: r for r in cfg['kits']}
    source = O.blocks(data, V.RX_PRICE, V.price_key)
    items, allowed = O.derived(data, source, tiers, cfg, V.RX_PRICE, V.price_key, '$')
    return {i['text']: i for i in items}, allowed


class DerivedTests(unittest.TestCase):
    def test_recalculated_with_confirmed_data(self):
        items, allowed = run('1/3/6 para 1/3/6 (79/59/39 - 79/177/234)', preco_cheio='99', dias_por_frasco='30')
        self.assertEqual(items['You save $300 compared to the regular price.']['novo'], 'You save $360 compared to the regular price.')
        self.assertEqual(items['That is less than $2 a day.']['novo'], 'That is less than $2 a day.')
        self.assertEqual(items['That is 30% off.']['novo'], 'That is 40% off.')
        self.assertFalse(any(i['pendente'] for i in items.values()))
        self.assertTrue({'360', '2'} <= allowed)

    def test_missing_data_stays_pending(self):
        items, _ = run('1/3/6 para 1/3/6 (79/59/39 - 79/177/234)')
        saving = items['You save $300 compared to the regular price.']
        self.assertEqual(saving['novo'], saving['text'])
        self.assertTrue(saving['pendente'])
        self.assertIn('preço cheio', saving['revisar'][0])

    def test_changed_kit_with_free_bottles_needs_review(self):
        items, _ = run('1/3/6 para 1/3/4 (79/59/45 - 79/177/180)', preco_cheio='99', dias_por_frasco='30')
        free = items['Plus you get 2 free bottles with the 6-bottle kit.']
        self.assertEqual(free['novo'], 'Plus you get 2 free bottles with the 4-bottle kit.')
        self.assertTrue(free['pendente'])

    def test_full_price_validation(self):
        with self.assertRaises(ValueError):
            O.config({'demanda': '1/3/6 para 1/3/6 (79/59/39 - 79/177/234)', 'preco_cheio': 'abc'})


if __name__ == '__main__':
    unittest.main()
