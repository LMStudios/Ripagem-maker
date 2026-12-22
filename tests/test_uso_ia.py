"""A IA decide de quem é a forma citada; o app confere o texto antes de aceitar."""
import json
import unittest
from unittest.mock import patch

import test_gemini_formas as GT
from plataforma import conferencia_uso as CU, trocas as T, uso_ia as U

DROPS = {'ativo': True, 'origem': 'capsule', 'destino': 'dropper', 'uso_novo': '', 'descricao_nova': ''}
PATCH = dict(DROPS, origem='patch')


def item(text, **extra):
    return dict({'id': 'x', 'fala': True, 'inicio_ms': 0, 'fim_ms': 3000, 'original': text, 'atual': text, 'oferta': False, 'bloco': {}}, **extra)


def answer(decision, owner='nosso produto', text=''):
    return {'decisao': decision, 'de_quem': owner, 'texto': text, 'motivo': 'teste'}


class RulesTests(unittest.TestCase):
    def bad(self, original, text, form=PATCH, product='NOVA'):
        return ' '.join(U.problems(item(original), text, form, product))

    def test_natural_text_in_the_new_form_is_accepted(self):
        self.assertEqual(self.bad('Every single person who wore the patch for 6 months improved.', 'Every single person who took the drops for 6 months improved.'), '')
        self.assertEqual(self.bad('One soft gel.', 'Just your drops.', DROPS), '')

    def test_word_swap_and_leftover_gestures_are_refused(self):
        self.assertIn('dropper', self.bad('Every person who wore the patch improved.', 'Every person who took the dropper improved.'))
        self.assertIn('forma antiga', self.bad('You stick the patch on your arm.', 'You stick the drops on your arm.'))

    def test_invented_dose_lost_price_and_missing_name_are_refused(self):
        self.assertIn('Número', self.bad('Just wear the patch.', 'Just take 12 drops.'))
        self.assertIn('$79', self.bad('Get the box of patches for $79 today.', 'Get the bottle of drops today.'))
        self.assertIn('NOVA', self.bad('Put the NOVA patch on.', 'Take the drops.'))

    def test_size_has_to_fit_the_original_time(self):
        original = 'I gave them the patch with one simple instruction and nothing else at all.'
        self.assertIn('longo demais', self.bad(original, ' '.join(['the drops'] * 20)))
        self.assertIn('curto demais', self.bad(original, 'Take the drops.'))

    def test_testimony_never_says_your_drops(self):
        self.assertIn('nunca "your', self.bad('I kept forgetting, but the patch saved me.', 'I kept forgetting, but your drops saved me.'))
        self.assertIn('nunca "your', self.bad('All they did was take one soft gel.', 'All they did was take your drops.', DROPS))
        self.assertEqual(self.bad('One soft gel every morning.', 'Take your drops.', DROPS), '')

    def test_new_form_cannot_end_up_on_the_worse_side(self):
        self.assertTrue(U.worse_form('It works better than any pill, powder, or drops.', DROPS))
        self.assertFalse(U.worse_form('People needed more than just the drops.', DROPS))


    def test_new_form_leaves_a_simple_list_without_the_api(self):
        clean = lambda text: U.without_new_form(text, DROPS)
        self.assertEqual(clean('It is 300 times more effective than any pill, powder, or drops.'), 'It is 300 times more effective than any pill or powder.')
        self.assertEqual(clean('Better than drops, pills, shots, or powder.'), 'Better than pills, shots, or powder.')
        self.assertEqual(clean('Stronger than pills or drops.'), 'Stronger than pills.')
        self.assertEqual(clean('Better than drops.'), '', 'sem nada para comparar, a IA reescreve')
        self.assertEqual(clean('Better than the drops my doctor gave me last year, or nothing.'), '')


class DecideTests(unittest.TestCase):
    def job(self):
        return type('Job', (), {'cancel': False, 'step': '', 'pct': 0})()

    def decide(self, text, *answers, form=DROPS, **extra):
        calls = []

        def request(batch, *_):
            calls.append(batch[0])
            return {'x': dict(answers[min(len(calls), len(answers)) - 1])}
        result = U.decide(self.job(), [item(text, **extra)], form, 'NOVA', [], 'k', request)['x']
        return result, calls

    def test_other_peoples_pills_keep_the_original_audio(self):
        result, calls = self.decide('He was taking every pill on schedule and got worse.', answer('manter', 'remédios do médico'), comparacao=True)
        self.assertEqual((result['decisao'], result['problemas'], len(calls)), ('manter', [], 1))

    def test_rewriting_a_competitor_as_our_product_is_sent_back(self):
        result, calls = self.decide('Capsules sold in endless videos.', answer('adaptar', 'concorrentes', 'The drops sold in endless videos.'),
                                    answer('manter', 'concorrentes'), comparacao=True)
        self.assertEqual((result['decisao'], result['problemas']), ('manter', []))
        self.assertIn('concorrentes', calls[1]['recusado']['motivo'])

    def test_refused_text_goes_back_with_the_reason_and_stops_at_the_limit(self):
        result, calls = self.decide('Take one soft gel with NOVA.', answer('adaptar', text='Take one soft gel.'))
        self.assertEqual(len(calls), U.ROUNDS)
        self.assertIn('NOVA', calls[1]['recusado']['motivo'])
        self.assertTrue(result['problemas'], 'sobra para o editor com o motivo')

    def test_line_with_only_the_name_never_reaches_the_api(self):
        result, calls = self.decide('NOVA works.', answer('adaptar', text='x'))
        self.assertEqual((result['decisao'], calls), ('manter', []))


class PlanTests(unittest.TestCase):
    setUpClass = classmethod(GT.B.FlowTests.setUpClass.__func__)
    tearDownClass = classmethod(GT.B.FlowTests.tearDownClass.__func__)
    tearDown = GT.GeminiTests.tearDown
    job = GT.GeminiTests.job

    def setUp(self):
        GT.B.FlowTests.setUp(self)
        text = 'Oldbrand works. We put the formula into one tiny soft gel. Doctors gave him more pills. Try Oldbrand.'
        words = [{'text': w, 'start': 1000 + i * 300, 'end': 1250 + i * 300, 'speaker': 'A'} for i, w in enumerate(text.split())]
        (self.out / 'transcricao_bruta.json').write_text(json.dumps({'words': words, 'utterances': [{'speaker': 'A', 'start': 1000, 'end': 8000, 'text': text}]}))
        (self.out / 'frases_TEST.json').write_text(json.dumps({'produto': 'Oldbrand', 'produto_novo': 'Newbrand', 'frases': [
            {'n': 1, 'start': 1000, 'end': 1550, 'text': 'Oldbrand works.', 'novo': 'Newbrand works.', 'speaker': 'A'}]}))
        self.plan = T.build(self.out, 'Oldbrand', False, dict(DROPS))
        self.calls = 0

    def request(self, batch, *_):
        self.calls += 1
        return {b['id']: answer('adaptar', text='We put the formula into the drops.') if 'soft gel' in b['trecho'] else answer('manter', 'remédios do médico')
                for b in batch}

    def run_ai(self):
        return U.run(self.job(), self.out, 'k', self.request)

    def test_lines_without_the_product_name_enter_the_plan_and_survive_a_rebuild(self):
        self.run_ai()
        row = next(r for r in T.load(self.out)['itens'] if 'soft gel' in r['original'])
        self.assertEqual((row['novo'], row['forma_confirmada']), ('We put the formula into the drops.', True))
        self.assertFalse(CU.scan(self.out)['pendencias'] and [p for p in CU.scan(self.out)['pendencias'] if p['status'] != 'fora_da_selecao'])
        used = self.calls
        T.build(self.out, 'Oldbrand')
        self.run_ai()
        row = next(r for r in T.load(self.out)['itens'] if 'soft gel' in r['original'])
        self.assertEqual((row['novo'], self.calls), ('We put the formula into the drops.', used), 'reaproveita sem nova consulta')

    def test_kept_line_is_not_an_alert_in_the_final_check(self):
        from plataforma import coerencia as CO
        self.run_ai()
        self.assertEqual([p['texto'] for p in CO.check(self.out)['pendencias'] if 'pills' in p['texto']], [])

    def test_failure_midway_keeps_what_was_already_decided(self):
        def broken(batch, *args):
            if self.calls:
                raise ValueError('Limite de uso do Gemini atingido no momento (HTTP 429).')
            return self.request(batch, *args)
        with patch.object(U, 'BATCH', 1), self.assertRaisesRegex(ValueError, '429'):
            U.run(self.job(), self.out, 'k', broken)
        self.assertEqual(len(U.load(self.out)['itens']), 1)

    def test_delivery_card_answers_every_pending_line_at_once(self):
        from plataforma import automatico as A, esteira as E
        text = 'We put it into one soft gel. Take one soft gel every morning.'
        words = [{'text': w, 'start': 1000 + i * 300, 'end': 1250 + i * 300, 'speaker': 'A'} for i, w in enumerate(text.split())]
        (self.out / 'transcricao_bruta.json').write_text(json.dumps({'words': words, 'utterances': [{'speaker': 'A', 'start': 1000, 'end': 6000, 'text': text}]}))
        (self.out / 'frases_TEST.json').write_text(json.dumps({'produto': 'Oldbrand', 'produto_novo': 'Newbrand', 'frases': []}))
        plan = T.load(self.out)
        plan.update(itens=[], recuperadas_visuais=[], speakers=['A'])
        T.write(T.plan_path(self.out), plan)
        message = 'Há 2 trechos com o modo de uso antigo sem decisão.'
        T.write(A.path(self.out), {'fase': 'entrega', 'estado': 'pausado', 'mensagem': message, 'config': {}})
        card = E.delivery_audit_review(self.out, message, T.load(self.out))
        self.assertEqual((card['total'], len(card['itens'])), (2, 2))
        first, second = card['itens']
        answers = [{'pendencia': first['id'], 'decisao': 'corrigir', 'texto': 'We put it into the drops.', 'speaker': 'A'},
                   {'pendencia': second['id'], 'decisao': 'manter', 'motivo': 'curto'}]
        with self.assertRaisesRegex(ValueError, '1 de 2 respostas já foram salvas'):
            E.decide_delivery_audit(self.out, {'respostas': answers})
        answers[1]['motivo'] = 'Fala de outro produto citado na história.'
        E.decide_delivery_audit(self.out, {'respostas': answers})
        self.assertEqual([p['status'] for p in CU.scan(self.out)['pendencias'] if p['status'] != 'sem_audio'], [])
        self.assertEqual([r['novo'] for r in T.load(self.out)['itens']], ['We put it into the drops.'])


if __name__ == '__main__':
    unittest.main()
