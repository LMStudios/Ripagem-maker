import json
import tempfile
import unittest
from pathlib import Path

from plataforma import kits_otimizacao as K, ofertas as O, valores as V

GLYCORESET_TASK = ('GLYCORESET 06 - OTIMIZAÇÃO DE FORMATO\nValores: 1/3/6 → [79-59-35]\n'
                   'QTD DE POTES\tVALOR DO POTE\tVALOR TOTAL\n1 pote\t$79 /pote\t$79\n'
                   '3 potes\t$59 /pote\t$177\n6 potes\t$35 /pote\t$210')
GLYCORESET_VSL = [
    ('Bonus 1, the Sarah Cookbook, normally $67, yours free.', 'A'),
    ('Normally $97, yours free.', 'A'),
    ('A single bottle of GlycoReset is $79 at retail, but while this batch lasts, the 6-bottle kit drops to $49 per bottle.', 'A'),
    ("That's almost $180 back in your pocket, a price that doesn't survive the next round of inventory.", 'A'),
    ("And while all of this happens, you'll keep handing over $1,500 a month for an injection that the FDA is investigating.", 'A'),
    ("$49 per bottle means you're still in the window.", 'A'),
    ('A registered dietitian costs $300 a session.', 'A'),
    ("You've already got $474 in bonuses.", 'A'),
]


def raw(sentences):
    words, time = [], 0
    for text, speaker in sentences:
        for token in text.split():
            words.append({'text': token, 'start': time, 'end': time + 150, 'speaker': speaker})
            time += 200
        time += 600
    return {'words': words}


def adapt(sentences, task):
    return K.adapt(raw(sentences), K.parse_task(task), O.sentences)


class TaskParsingTests(unittest.TestCase):
    def test_compact_line_and_table_compute_totals(self):
        task = K.parse_task(GLYCORESET_TASK)
        self.assertEqual([(k['quantidade'], k['unitario'], k['total']) for k in task['kits']],
                         [(1, '79', '79'), (3, '59', '177'), (6, '35', '210')])
        self.assertEqual(task['moeda_informada'], '$')

    def test_variants_of_the_compact_line(self):
        for text in ('1/3/6 → [79-59-35]', 'Valores: 1/3/6 -> 79/59/35', '1/3/6: $79 - $59 - $35', '2/6 → [69-49]'):
            with self.subTest(text=text):
                self.assertTrue(K.is_task(text))
                K.parse_task(text)

    def test_table_only_and_reais(self):
        task = K.parse_task('1 pote | R$ 197,00 /pote | R$ 197,00\n3 potes | R$ 147,00 /pote | R$ 441,00')
        self.assertEqual([k['total'] for k in task['kits']], ['197', '441'])
        self.assertEqual(task['moeda_informada'], 'R$')

    def test_inconsistent_tasks_are_rejected(self):
        for text in ('1/3/6 → [79-59]', '1 pote | $79 | $79\n3 potes | $59 /pote | $170', '1/1/6 → [79-59-35]',
                     '1/3/6 → [79-59-35]\n1 pote | $79 | $79\n3 potes | $55 /pote | $165\n6 potes | $35 | $210'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                K.parse_task(text)

    def test_old_explicit_format_stays_with_offer_config(self):
        self.assertFalse(K.is_task('2/3/6 para 1/3/6 (59/39/29 - 59/117/174)'))
        self.assertFalse(K.is_task('Trocar 2/3/6 para 1/3/6 ($59/$39/$29 - $59/$117/$174)'))


class KitMapTests(unittest.TestCase):
    def test_glycoreset_two_kits_in_vsl_three_in_task(self):
        result = adapt(GLYCORESET_VSL, GLYCORESET_TASK)
        by_text = {b['text']: b for b in result['blocos']}
        offer = by_text[GLYCORESET_VSL[2][0]]
        self.assertEqual(offer['novo'], "A single bottle of GlycoReset is $79 at retail. There's also the 3-bottle kit, "
                                        'at $59 per bottle, for a total of $177. But while this batch lasts, the 6-bottle kit '
                                        'drops to $35 per bottle.')
        self.assertEqual(offer['ofertas_incluidas'], [1, 3, 6])
        self.assertEqual(offer['kits_inseridos'], [3])
        self.assertEqual(by_text[GLYCORESET_VSL[5][0]]['novo'], "$35 per bottle means you're still in the window.")
        self.assertEqual(len(result['blocos']), 2, 'bônus, injeção e consultas não podem ser alterados')
        self.assertEqual([o['identificada'] for o in result['ofertas']], [True, False, True])
        self.assertEqual(result['ofertas'][2]['unitario_original'], '49')
        self.assertEqual(result['ofertas'][1]['inserido_apos'], 1)
        savings = [r for r in result['revisar'] if r['valor'] == '180']
        self.assertEqual(savings[0]['sugestao'], '$264')

    def test_classic_three_kits_unit_and_total(self):
        vsl = [('Choose the 2-bottle kit.', 'A'), ('That costs $89 per bottle, for a total of $178.', 'A'),
               ('Or grab the 3-bottle kit.', 'A'), ('That works out to sixty-nine dollars per bottle.', 'A'),
               ('Or the 6-bottle kit.', 'A'), ('That works out to just $49 a bottle.', 'A'), ('The total is $294.', 'A'),
               ('Bonus two is worth $49 on its own.', 'A')]
        result = adapt(vsl, '2/3/6 → [79-59-39]')
        novos = [b['novo'] for b in result['blocos']]
        self.assertIn('That costs $79 per bottle, for a total of $158.', novos)
        self.assertIn('That works out to $59 per bottle.', novos)
        self.assertIn('That works out to just $39 a bottle.', novos)
        self.assertIn('The total is $234.', novos)
        self.assertFalse(any('Bonus' in b['text'] for b in result['blocos']))

    def test_missing_smallest_kit_opens_the_smallest_offer(self):
        vsl = [('Grab the 3-bottle kit for $59 per bottle.', 'A'), ('Or the 6-bottle kit for $49 per bottle.', 'A')]
        result = adapt(vsl, '1/3/6 → [69-59-49]')
        self.assertEqual(len(result['blocos']), 1)
        self.assertTrue(result['blocos'][0]['novo'].startswith("And if you'd rather start small, there's also a single bottle for $69."))
        self.assertTrue(result['blocos'][0]['novo'].endswith('Grab the 3-bottle kit for $59 per bottle.'))

    def test_missing_largest_kit_after_last_offer_in_portuguese(self):
        vsl = [('Escolha o kit de 2 frascos por R$ 197 cada frasco.', 'A'), ('Ou o kit de 3 frascos por R$ 167 cada frasco.', 'A')]
        result = adapt(vsl, '2/3/6 → [R$ 197 - R$ 167 - R$ 127]')
        self.assertEqual(result['blocos'][0]['novo'],
                         'Ou o kit de 3 frascos por R$ 167 cada frasco. Também existe o kit de 6 frascos, por R$127 cada frasco, totalizando R$762.')

    def test_pay_for_only_numbers_are_not_kits(self):
        vsl = [('When you secure the full 6-month supply of Brand, you pay for only 3 bottles.', 'B'),
               ("They'll cover the other 3.", 'B'), ('That works out to just $49 a bottle.', 'B')]
        result = adapt(vsl, '3/6 → [59-39]')
        self.assertEqual(result['ofertas'][1]['unitario_original'], '49')
        self.assertIn('just $39 a bottle', result['blocos'][-1]['novo'])

    def test_kit_in_vsl_not_in_task_asks_for_explicit_format(self):
        with self.assertRaisesRegex(ValueError, 'kit de 2'):
            adapt([('Choose the 2-bottle kit for $89 per bottle.', 'A')], '1/3/6 → [79-59-35]')

    def test_no_offer_found_changes_nothing(self):
        with self.assertRaisesRegex(ValueError, 'Não encontrei a oferta'):
            adapt([('There are 69 happy customers.', 'A'), ('Normally $97, yours free.', 'A')], '1/3/6 → [79-59-35]')

    def test_bare_value_equal_to_kit_price_is_only_flagged(self):
        vsl = [('Grab the 6-bottle kit for $49 per bottle.', 'A'), ('The guide alone is normally $49.', 'A')]
        result = adapt(vsl, '6 potes | $39 /pote | $234\n3 potes | $59 /pote | $177')
        self.assertFalse(any('guide' in b['text'] for b in result['blocos']))
        self.assertTrue(any(r['valor'] == '49' for r in result['revisar']))


class TaskPreviewApplyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name)
        from plataforma import otimizacao as OT, trocas as T
        self.T = T
        OT.prepare(self.out, 'GlycoReset')
        T.write(self.out / 'trocas/plano.json', {'produto': 'GlycoReset', 'produto_novo': 'GlycoReset', 'itens': []})
        T.write(self.out / 'transcricao_bruta.json', raw(GLYCORESET_VSL))

    def test_preview_uses_task_format_and_explains_insertion(self):
        result = O.preview(self.out, {'demanda': GLYCORESET_TASK}, V.RX_PRICE, V.price_key)
        self.assertEqual(result['config']['formato'], 'task')
        self.assertEqual(result['novas_ofertas'], [3])
        self.assertIn('kit de 3 não aparece na VSL', result['observacao'])
        self.assertEqual(len(result['blocos']), 2)

    def test_old_format_still_uses_offer_blocks(self):
        try:
            result = O.preview(self.out, {'demanda': '2/3/6 para 1/3/6 (59/39/29 - 59/117/174)'}, V.RX_PRICE, V.price_key)
        except ValueError as error:
            self.assertNotIn('task', str(error))
        else:
            self.assertNotIn('formato', result['config'])

    def test_stale_task_preview_is_rejected(self):
        result = O.preview(self.out, {'demanda': GLYCORESET_TASK}, V.RX_PRICE, V.price_key)
        changed = raw(GLYCORESET_VSL[:-1])
        self.T.write(self.out / 'transcricao_bruta.json', changed)
        with self.assertRaisesRegex(ValueError, 'mudou'):
            O.apply(self.out, result)
        self.assertFalse((self.out / 'precos_TROCA.json').exists())


if __name__ == '__main__':
    unittest.main()


class TaskAfterTranscriptionTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        from plataforma import otimizacao as OT, trocas as T
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.out = Path(self.temp.name)
        self.OT, self.T = OT, T
        OT.prepare(self.out, 'GlycoReset')
        T.write(self.out / 'transcricao_bruta.json', raw(GLYCORESET_VSL))
        T.write(self.out / '_fonte.mp4', {})
        probe = patch.object(T, 'probe', return_value={'fps': 30, 'duration': 60})
        probe.start()
        self.addCleanup(probe.stop)

    def test_task_is_adapted_without_any_click(self):
        data = self.OT.adapt_task(self.out, GLYCORESET_TASK)
        self.assertTrue(data['adaptado'])
        plan = self.T.load(self.out)
        self.assertTrue(plan['somente_valores'])
        self.assertEqual(len(plan['itens']), 2)
        self.assertEqual(plan['modo_duracao'], 'expandir')
        offer = next(r for r in plan['itens'] if r.get('kits_inseridos'))
        self.assertEqual(offer['kits_inseridos'], [3])
        prices = json.loads((self.out / 'precos_TROCA.json').read_text())
        self.assertEqual(prices['mapa_precos'], {'49': '35', '294': '210'})
        state = self.OT.state(self.out)
        self.assertEqual(state['tarefa'], GLYCORESET_TASK)
        self.assertTrue(state['adaptado'])

    def test_failed_task_keeps_the_error_for_the_screen(self):
        data = self.OT.adapt_task(self.out, '1/3/6 → [79-59]')
        self.assertFalse(data['adaptado'])
        self.assertIn('3 kits e 2 preços', self.OT.state(self.out)['erro_tarefa'])
