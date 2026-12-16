"""Suprimento ("30-day supply", "6 month supply") reconhecido como kit em toda a cadeia da oferta."""
import json
import tempfile
import unittest
from pathlib import Path

from plataforma import coerencia as C, kits_otimizacao as K, trocas as T, validacao as VAL, valores as V


def sentences(*texts):
    return [{'text': t, 'start': i * 5000, 'end': i * 5000 + 4000, 'speaker': 'A'} for i, t in enumerate(texts)]


class SupplyParsingTests(unittest.TestCase):
    def test_days_months_and_portuguese(self):
        cases = {
            'You get a 30-day supply today': 1, 'The 90 day supply': 3, 'Grab the 180-day supply': 6,
            'a hundred and eighty day supply': 6, 'The 6 month supply': 6, 'a six-month supply': 6,
            'um suprimento de 90 dias': 3, 'tratamento completo de seis meses': 6,
        }
        for text, bottles in cases.items():
            with self.subTest(text=text):
                self.assertEqual([k[2] for k in V.supply_kits(text)], [bottles])

    def test_guarantee_and_odd_durations_are_not_kits(self):
        for text in ('our 60-day money-back guarantee', 'try it for 60 days', '365-day supply', 'a 45-day supply'):
            with self.subTest(text=text):
                self.assertEqual(V.supply_kits(text), [])

    def test_days_per_bottle_changes_the_count(self):
        self.assertEqual([k[2] for k in V.supply_kits('the 180-day supply', 60)], [3])


class SupplyKitMapTests(unittest.TestCase):
    def test_supply_without_bottles_is_the_kit(self):
        rows = K.scan(sentences('You can get a 30-day supply for just $69.', 'Or the 6-bottle kit, a 180-day supply, for $49 per bottle.'))
        self.assertEqual([(p['valor'], p['kit']) for r in rows for p in r['prices']], [('69', 1), ('49', 6)])

    def test_bottle_duration_comes_from_the_vsl(self):
        rows = K.scan(sentences('The 3-bottle kit, a 180-day supply, is $59 each.', 'The 360-day supply is just $49 per bottle.'))
        self.assertEqual([(p['valor'], p['kit']) for r in rows for p in r['prices']], [('59', 3), ('49', 6)])

    def test_pitch_accepts_a_six_month_supply(self):
        words = [{'w': w, 's': i * .5, 'e': i * .5 + .4} for i, w in enumerate('Grab the 180-day supply for only 49 dollars per bottle.'.split())]
        report = VAL.analyze(words, '')
        self.assertEqual((report['pitch']['valor'], report['status_pitch']), ('49', 'detectado_por_contexto'))


class SupplyCoherenceTests(unittest.TestCase):
    """Revisão: "passou batido o kit de 1 pote e 30 day supply" numa troca de 1/3/6 para 3/6."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / 'projeto'
        (self.out / 'trocas').mkdir(parents=True)

    def test_leftover_supply_after_the_offer_is_flagged(self):
        texts = ['The 6-bottle kit is our best value at $49 a bottle.', 'Most people choose it.',
                 'Remember, even the 30-day supply comes with our guarantee.']
        words, t, spans = [], 0, []
        for text in texts:
            start = t
            for w in text.split():
                words.append({'text': w, 'start': t, 'end': t + 300, 'speaker': 'A'})
                t += 350
            spans.append((start, t - 50))
            t += 1500
        (self.out / 'transcricao_bruta.json').write_text(json.dumps({'words': words}))
        T.write(self.out / 'trocas' / 'ofertas.json', {
            'config': {'kits': [{'original': 6, 'quantidade': 6, 'unitario': '49', 'total': '294'},
                                {'original': 3, 'quantidade': 3, 'unitario': '59', 'total': '177'}]},
            'blocos': [{'start': spans[0][0], 'end': spans[0][1], 'quantidade': 6, 'precos_detectados': ['49']}]})
        plan = {'produto': 'Old', 'produto_novo': 'New', 'speakers': ['A'], 'forma': {'ativo': False}, 'itens': []}
        T.write(T.plan_path(self.out), plan)
        report = C.check(self.out, plan)
        self.assertEqual([(i['tipo'], i['texto']) for i in report['pendencias']],
                         [('kit_antigo', texts[2])])
        self.assertIn('30 dias', report['pendencias'][0]['motivo'])


if __name__ == '__main__':
    unittest.main()
