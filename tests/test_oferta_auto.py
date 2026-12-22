"""Preço que bate com a tabela da task segue sozinho; qualquer dúvida continua com o editor."""
import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from plataforma import kits_otimizacao as K, oferta_auto as OA, ofertas as O, relatorio_ripagem as R, trocas as T

TASK = 'Valores: 2/3/6 → [79-69-49]'
OLD = ['The 6-bottle kit is just $39 per bottle.', 'The 3-bottle kit is $59 per bottle.', 'And the 2-bottle kit is $69 per bottle.']


def transcript(lines):
    words, at = [], 60000
    for line in lines:
        for token in line.split():
            words.append({'text': token, 'start': at, 'end': at + 200, 'speaker': 'A'})
            at += 250
        at += 400
    return {'words': words}


class OfferCase(unittest.TestCase):
    def prepare(self, lines, task=TASK):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        out = Path(folder.name)
        (out / 'trocas').mkdir()
        raw = transcript(lines)
        (out / 'transcricao_bruta.json').write_text(json.dumps(raw))
        parsed = K.parse_task(task)
        result = K.adapt(raw, parsed, O.sentences)
        result['config'] = {**parsed, 'moeda': result['moeda'], 'mapa_precos': result['mapa_precos'], 'mantidos': result['mantidos']}
        T.write(out / 'trocas/ofertas.json', result)
        rows = [{'id': b['id'], 'inicio_ms': b['start'], 'fim_ms': b['end'], 'original': b['text'], 'novo': b['novo'],
                 'origem': 'preco_kit', 'speaker': 'A', 'aprovado': False} for b in result['blocos']]
        return out, {'itens': rows, 'produto': 'Old', 'produto_novo': 'New'}, rows

    def review(self, lines, task=TASK):
        out, plan, rows = self.prepare(lines, task)
        found = OA.review(out, plan, rows)
        return {row['original']: found.get(row['id'], []) for row in rows}


class ReadingTests(unittest.TestCase):
    def prices(self, lines):
        return {q: str(info['unitario']) for q, info in K._old_prices(K.scan(O.sentences(transcript(lines)['words']))).items()}

    def test_each_bottle_before_the_value_is_the_unit_price(self):
        # GoldenBrain: "$49" virava o total de 6 e a fala nova dizia "each bottle comes out to just $294".
        self.assertEqual(self.prices(['You lock in the 6-bottle kit and each bottle comes out to just $49.']), {6: '49'})
        self.assertEqual(self.prices(['Start with the 2-bottle package, each bottle is just $79.']), {2: '79'})
        self.assertEqual(self.prices(['No kit de 3 frascos, cada frasco sai por apenas R$ 97.']), {3: '97'})

    def test_smaller_kit_never_costs_less_per_bottle_than_the_bigger_one(self):
        lines = ['In the 6-bottle kit each bottle comes out to $49.', "There's the 3-bottle kit at $59."]
        self.assertEqual(self.prices(lines), {6: '49', 3: '59'})

    def test_total_without_per_bottle_is_still_a_total(self):
        self.assertEqual(self.prices(['Get the 6-bottle kit for $294.', 'The 3-bottle kit is $69 per bottle.']), {6: '49', 3: '69'})


class ReviewTests(OfferCase):
    def test_every_price_matches_the_task(self):
        self.assertEqual(set(map(tuple, self.review(OLD).values())), {()})

    def test_kit_missing_from_the_vsl_asks_only_about_that_line(self):
        found = self.review([OLD[0], OLD[1]])
        self.assertEqual(found[OLD[0]], [])
        self.assertIn('não fala do kit de 2', ' '.join(found[OLD[1]]))

    def test_old_price_left_in_another_sentence_asks(self):
        found = self.review(OLD + ['After tonight you will wish you had paid $39 again.'])
        self.assertIn('O preço antigo $39 continua em', ' '.join(found[OLD[0]]))
        self.assertEqual(found[OLD[1]], [])

    def test_bonus_with_the_same_value_does_not_ask(self):
        self.assertEqual(self.review(OLD + ['You also get the recipe guide, a $39 value.'])[OLD[0]], [])

    def test_discount_or_stray_value_in_the_line_asks(self):
        line = 'The 6-bottle kit is just $39 per bottle, 50% off today.'
        self.assertIn('desconto', ' '.join(self.review([line, *OLD[1:]])[line]))
        line = 'The 6-bottle kit is just $39 per bottle, not $180.'
        self.assertIn('$180', ' '.join(self.review([line, *OLD[1:]])[line]))

    def test_misheard_price_asks(self):
        # AlphaSoda: "get 3, $59 per bottle" foi transcrito como "$359 per bottle".
        line = 'The 3-bottle kit is $359 per bottle.'
        self.assertIn('ouvido errado', ' '.join(self.review([OLD[0], line, OLD[2]])[line]))

    def test_any_wrong_number_is_caught(self):
        out, plan, rows = self.prepare(OLD)
        wrong = {'$49': ['$294', '$69', '$59', '$39', '$4.90', '€49'], 'The 6-bottle': ['The 3-bottle', 'The'], ' per bottle': [' per bottle, was $99']}
        for find, options in wrong.items():
            for other in options:
                row = dict(rows[0], novo=rows[0]['novo'].replace(find, other))
                self.assertNotEqual(row['novo'], rows[0]['novo'])
                with self.subTest(novo=row['novo']):
                    self.assertTrue(OA.review(out, {**plan, 'itens': [row, *rows[1:]]}, [row, *rows[1:]]).get(row['id']))

    def test_warning_about_another_line_stops_only_once(self):
        lines = OLD[:2] + ['The 2-bottle kit is $79 per bottle.', 'Or the 2-bottle kit, $20 or $30.']
        out, plan, rows = self.prepare(lines)
        doubts = {2: ['x']}
        with unittest.mock.patch.object(OA, 'kit_doubts', return_value=doubts):
            first = OA.review(out, plan, rows)
            self.assertEqual(len(first), 1)
            (rid, reasons), = first.items()
            self.assertEqual(reasons, [OA.ELSEWHERE + 'x'])
            for row in rows:
                row['aprovado'] = row['id'] == rid
            self.assertEqual(OA.review(out, plan, [r for r in rows if not r['aprovado']]), {})
            self.assertEqual(OA.review(out, plan, [r for r in rows if not r['aprovado']]), {})

    def test_without_the_task_table_nothing_is_confirmed(self):
        out, plan, rows = self.prepare(OLD)
        (out / 'trocas/ofertas.json').unlink()
        self.assertIsNone(OA.review(out, plan, rows))

    def test_quantity_swap_has_no_old_price_to_compare(self):
        out, plan, rows = self.prepare(OLD)
        saved = json.loads((out / 'trocas/ofertas.json').read_text())
        for offer in saved['ofertas']:
            offer.pop('unitario_original'), offer.pop('total_original')
        T.write(out / 'trocas/ofertas.json', saved)
        self.assertIsNone(OA.review(out, plan, rows))
        self.assertEqual(OA.saved(out), {})

    def test_card_lists_only_the_doubt_with_its_reason(self):
        from plataforma import esteira as E
        out, plan, rows = self.prepare(OLD[:2])
        T.write(T.plan_path(out), {**plan, 'somente_valores': False})
        OA.review(out, plan, rows)
        with unittest.mock.patch.object(E, '_plan', return_value=plan):
            card = E.review_for(out, 'A oferta requer conferência antes de gerar as falas.')
        self.assertEqual((card['tipo'], card['conferidas'], len(card['itens'])), ('oferta', 1, 1))
        self.assertIn('não fala do kit de 2', card['itens'][0]['motivos'][0])
        OA.clear(out)  # confirmação desligada: todas as falas, como antes
        with unittest.mock.patch.object(E, '_plan', return_value=plan):
            card = E.review_for(out, 'A oferta requer conferência antes de gerar as falas.')
        self.assertEqual((card['conferidas'], len(card['itens'])), (0, 2))

    def test_same_prices_need_no_line(self):
        same = ['The 6-bottle kit is $49 per bottle.', 'The 3-bottle kit is $69 per bottle.', 'The 2-bottle kit is $79 per bottle.']
        self.assertTrue(OA.same_prices(K.adapt(transcript(same), K.parse_task(TASK), O.sentences)))
        self.assertFalse(OA.same_prices(K.adapt(transcript(OLD), K.parse_task(TASK), O.sentences)))

    def test_report_keeps_what_the_app_confirmed_once(self):
        out, _plan, rows = self.prepare(OLD)
        OA.record(out, rows)
        OA.record(out, rows)
        saved = R.review_decisions(out)
        self.assertEqual([d['decisao'] for d in saved], ['confirmado_automatico'] * 3)


if __name__ == '__main__':
    unittest.main()
