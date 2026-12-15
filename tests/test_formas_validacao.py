"""Validação do modo de uso: frases reais de VSL que não podem passar com a instrução antiga."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_trocas_completas as base
from plataforma import formas as F, gemini_formas as G, trocas as T


def cfg(source, target, **extra):
    return F.normalize(dict(ativo=True, origem=source, destino=target, **extra))


# Frases que não citam a forma, mas descrevem o uso antigo (precisam ser detectadas).
DETECTED = [
    ('patch', 'dropper', 'Você cola na pele e pronto.'),
    ('patch', 'capsule', 'Nobody will even notice you are wearing it.'),
    ('powder', 'capsule', 'Simply stir one scoop into your smoothie.'),
    ('powder', 'capsule', 'Just add it to your morning coffee.'),
    ('liquid', 'capsule', 'Just add 10 drops to a glass of water.'),
    ('capsule', 'gummy', 'Basta tomar duas por dia.'),
    ('gummy', 'capsule', 'Chew them slowly.'),
]

# Frases que precisam ficar pendentes (sem troca automática de palavra).
PENDING = [
    ('spray', 'capsule', 'Two quick sprays and you are done.', {}),
    ('dropper', 'capsule', 'The drops taste like lemon.', {}),
    ('gummy', 'capsule', 'Delicious gummies your kids will love to steal.', {}),
    ('capsule', 'gummy', 'Each bottle contains 60 capsules, a 30-day supply.', {}),
    ('capsule', 'gummy', 'Each bottle contains 60 capsules, a 30-day supply.', {'uso_novo': 'Chew two gummies a day.'}),
    ('capsule', 'gummy', 'Take two capsules 30 minutes before breakfast.', {'uso_original': 'Take two capsules', 'uso_novo': 'Chew two gummies'}),
    ('patch', 'dropper', 'Você cola na pele e pronto.', {}),
    ('powder', 'capsule', 'Just add it to your morning coffee.', {}),
]


class DetectionTests(unittest.TestCase):
    def test_usage_without_form_word_is_detected(self):
        for source, target, text in DETECTED:
            with self.subTest(text=text):
                self.assertTrue(F.match(text, cfg(source, target)))

    def test_risky_sentences_stay_pending_and_unchanged(self):
        for source, target, text, extra in PENDING:
            with self.subTest(text=text, extra=extra):
                new, notes = F.adapt(text, cfg(source, target, **extra))
                self.assertTrue(F.pending(notes), notes)
                self.assertEqual(new, text)

    def test_quantity_inside_kit_sentence_is_not_overflagged(self):
        new, notes = F.adapt('Our capsules are made in the USA.', cfg('capsule', 'gummy'))
        self.assertEqual(new, 'Our gummies are made in the USA.')
        self.assertFalse(F.pending(notes))


class ResidueTests(unittest.TestCase):
    def test_residue_lists_each_leftover(self):
        c = cfg('patch', 'capsule')
        self.assertTrue(F.residue('Aplique o adesivo no braço!', c))
        self.assertTrue(F.residue('Peel it off after 24 hours.', c))
        self.assertTrue(F.residue('Take three capsules daily.', c))
        self.assertEqual(F.residue('Newbrand comes in capsule form.', c), [])

    def test_confirmed_instruction_is_not_residue(self):
        c = cfg('dropper', 'capsule', uso_novo='Take one capsule a day with water.')
        self.assertEqual(F.residue('Take one capsule a day with water.', c), [])
        self.assertTrue(F.residue('Take two capsules a day with water.', c))

    def test_generic_verbs_shared_with_new_form_are_allowed(self):
        self.assertEqual(F.residue('Simply use Newbrand in capsule form.', cfg('dropper', 'capsule')), [])
        self.assertEqual(F.residue('Take Newbrand with your breakfast.', cfg('capsule', 'gummy')), [])


class ConfirmationTests(unittest.TestCase):
    job = base.FlowTests.job
    setUpClass = classmethod(base.FlowTests.setUpClass.__func__)
    tearDownClass = classmethod(base.FlowTests.tearDownClass.__func__)
    setUp = base.FlowTests.setUp
    tearDown = base.FlowTests.tearDown

    def pending_row(self, **extra):
        plan = T.load(self.out)
        plan['forma'] = cfg('patch', 'capsule')
        row = plan['itens'][0]
        row.update(forma_detectada=True, forma_pendente=True, novo='Aplique o adesivo no braço.', base_novo='Aplique o adesivo no braço.', **extra)
        T.write(T.plan_path(self.out), plan)
        return row['id']

    def test_trivial_edit_does_not_unlock_confirmation(self):
        rid = self.pending_row()
        with self.assertRaisesRegex(ValueError, 'sinais do modo de uso antigo'):
            T.save(self.out, [{'id': rid, 'novo': 'Aplique o adesivo no braço!', 'forma_confirmada': True}])
        self.assertFalse(T.load(self.out)['itens'][0].get('forma_confirmada'))

    def test_gemini_text_is_checked_too(self):
        rid = self.pending_row(forma_ia_aplicada=True)
        with self.assertRaisesRegex(ValueError, 'sinais do modo de uso antigo'):
            T.save(self.out, [{'id': rid, 'forma_confirmada': True}])

    def test_justification_unlocks_only_the_same_text(self):
        rid = self.pending_row()
        plan = T.save(self.out, [{'id': rid, 'novo': 'Aplique o adesivo no braço!', 'forma_confirmada': True,
                                  'forma_justificativa': 'Cliente confirmou que o produto novo também é adesivo.'}])
        row = plan['itens'][0]
        self.assertTrue(row['forma_confirmada'])
        self.assertEqual(row['forma_residuos'], [])
        plan = T.save(self.out, [{'id': rid, 'novo': 'Aplique dois adesivos no braço!'}])
        row = plan['itens'][0]
        self.assertFalse(row['forma_confirmada'])
        self.assertNotIn('forma_justificativa', row)
        self.assertTrue(row['forma_residuos'])

    def test_justification_unlocks_unchanged_false_alarm(self):
        rid = self.pending_row()
        plan = T.save(self.out, [{'id': rid, 'forma_confirmada': True, 'forma_justificativa': 'O produto novo continua sendo aplicado no braço.'}])
        self.assertTrue(plan['itens'][0]['forma_confirmada'])
        self.assertTrue(T.load(self.out)['itens'][0]['forma_confirmada'])

    def test_short_justification_is_refused(self):
        rid = self.pending_row()
        with self.assertRaisesRegex(ValueError, '10 a 500'):
            T.save(self.out, [{'id': rid, 'forma_confirmada': True, 'forma_justificativa': 'ok'}])

    def test_old_confirmations_with_residue_are_reopened(self):
        rid = self.pending_row(forma_confirmada=True, forma_ia_aplicada=True)
        row = next(r for r in T.load(self.out)['itens'] if r['id'] == rid)
        self.assertFalse(row['forma_confirmada'])
        self.assertTrue(row['forma_residuos'])


class GeminiResidueTests(unittest.TestCase):
    def ask(self, text, config):
        data = {'itens': [{'id': 'r1', 'texto': text, 'pendente': False, 'motivo': 'Teste.'}]}
        response = SimpleNamespace(ok=True, status_code=200, json=lambda: {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': json.dumps(data)}]}}]})
        with patch.object(G.requests, 'post', return_value=response):
            return G.request([{'id': 'r1', 'original': 'x'}], 'Newbrand', config, 'TEST_ONLY')[0]

    def test_old_verb_without_form_word_is_rejected(self):
        self.assertTrue(self.ask('Swallow it with water.', cfg('capsule', 'gummy'))['pendente'])

    def test_invented_dose_is_rejected_even_with_confirmed_usage(self):
        c = cfg('capsule', 'gummy', uso_novo='Chew two gummies a day.')
        self.assertTrue(self.ask('Chew three gummies a day.', c)['pendente'])
        self.assertFalse(self.ask('Chew two gummies a day.', c)['pendente'])


if __name__ == '__main__':
    unittest.main()


class VslScreenUsageReviewTests(unittest.TestCase):
    """Tela da VSL: o sinal aparece no trecho antes de confirmar e a justificativa libera a confirmação."""
    setUpClass = classmethod(base.FlowTests.setUpClass.__func__)
    tearDownClass = classmethod(base.FlowTests.tearDownClass.__func__)
    setUp = base.FlowTests.setUp
    tearDown = base.FlowTests.tearDown

    def pending(self):
        plan = T.load(self.out)
        plan['forma'] = cfg('capsule', 'gummy', uso_novo='Chew two gummies a day.')
        text = 'You take one gummy each morning for 6 months and you never have to come back to this page again.'
        row = plan['itens'][0]
        row.update(original=text.replace('gummy', 'capsule'), novo=text, base_novo=text, aprovado=False,
                   forma_detectada=True, forma_pendente=True, forma_confirmada=False)
        T.write(T.plan_path(self.out), plan)
        return row['id'], text

    def test_issue_is_shown_upfront_and_justification_confirms(self):
        from plataforma import automatico as A, esteira as E
        rid, text = self.pending()
        review = E.review_for(self.out, 'modo de uso pendentes')
        self.assertEqual(review['tipo'], 'modo-uso')
        self.assertTrue(any('one gummy' in issue for issue in review['itens'][0]['residuos']))
        with patch.object(A, 'submit'):
            with self.assertRaisesRegex(ValueError, r'^Trecho 1 de 1: .*one gummy.*justifique'):
                E.apply_review(self.out, 'modo-uso', {'textos': {rid: text}})
            with self.assertRaisesRegex(ValueError, '^Trecho 1 de 1: .*10 a 500'):
                E.apply_review(self.out, 'modo-uso', {'textos': {rid: text}, 'justificativas': {rid: 'ok'}})
            E.apply_review(self.out, 'modo-uso', {'textos': {rid: text},
                                                  'justificativas': {rid: 'A dose de uma goma por dia é a do produto novo.'}})
        row = next(r for r in T.load(self.out)['itens'] if r['id'] == rid)
        self.assertTrue(row['forma_confirmada'])
        self.assertEqual(row['forma_residuos'], [])
        self.assertIsNone(E.review_for(self.out, 'modo de uso pendentes'))

    def test_usage_is_asked_once_and_saved_for_the_product(self):
        import os
        import tempfile
        from plataforma import automatico as A, esteira as E, fichas as FI
        rid, text = self.pending()
        plan = T.load(self.out)
        plan['forma'] = cfg('capsule', 'gummy')
        T.write(T.plan_path(self.out), plan)
        review = E.review_for(self.out, 'modo de uso pendentes')
        self.assertTrue(review['perguntar_uso'])
        self.assertEqual(review['itens'][0]['id'], rid)
        with tempfile.TemporaryDirectory() as sheets, patch.dict(os.environ, {'RIPAGEM_FICHAS': sheets}), \
             patch.object(A, 'submit'):
            with self.assertRaisesRegex(ValueError, '5 a 500'):
                E.apply_review(self.out, 'modo-uso', {'uso_novo': 'x'})
            E.apply_review(self.out, 'modo-uso', {'uso_novo': 'Chew two gummies a day.'})
            self.assertEqual(T.load(self.out)['forma']['uso_novo'], 'Chew two gummies a day.')
            self.assertEqual(FI.get(T.load(self.out).get('produto_novo') or T.load(self.out)['produto'])['uso_novo'],
                             'Chew two gummies a day.')
