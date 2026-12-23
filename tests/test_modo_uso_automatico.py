"""Troca de modo de uso sem o editor: o Gemini adapta e o que passa na conferência fica confirmado."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_gemini_formas as GT
from plataforma import automatico as A, credenciais as C, formas as F, gemini_formas as G, leitura_uso as LU, trocas as T


class AutoUsageTests(unittest.TestCase):
    setUpClass = classmethod(GT.B.FlowTests.setUpClass.__func__)
    tearDownClass = classmethod(GT.B.FlowTests.tearDownClass.__func__)
    tearDown = GT.GeminiTests.tearDown
    job = GT.GeminiTests.job

    def setUp(self):
        GT.GeminiTests.setUp(self)
        reading = patch.object(LU, 'read', return_value={})  # a leitura do roteiro inteiro tem teste próprio
        self.read = reading.start()
        self.addCleanup(reading.stop)
        story = patch.object(LU, 'story', return_value={'historia': 'x', 'descoberta': -1})
        story.start()
        self.addCleanup(story.stop)

    def pending(self):
        plan = T.load(self.out)
        for row, text in zip(plan['itens'], ('You stick the Newbrand patch on your arm.', 'Just wear the patch every day.')):
            row.update(original=text.replace('Newbrand', 'Oldbrand'), novo=text, base_novo=text, forma_pendente=True, forma_confirmada=False)
        T.write(T.plan_path(self.out), plan)

    def reply(self, texts):
        def response(*_a, **kwargs):
            data = json.loads(kwargs['json']['contents'][0]['parts'][0]['text'])
            chosen = [texts[-1] if 'wear' in r['trecho'] else texts[0] for r in data['trechos']]
            rows = [{'id': r['id'], 'de_quem': 'nosso produto', 'decisao': 'adaptar' if text else 'falta_dado',
                     'texto': text, 'motivo': 'Adaptado.'} for r, text in zip(data['trechos'], chosen)]
            return SimpleNamespace(ok=True, status_code=200, json=lambda: {'candidates': [{'finishReason': 'STOP', 'content': {
                'parts': [{'text': json.dumps({'itens': rows})}]}}]})
        return response

    def test_adapted_lines_are_confirmed_without_the_editor(self):
        self.pending()
        with patch.object(C, 'key', return_value='TEST_ONLY'), \
                patch.object(G.requests, 'post', side_effect=self.reply(['Use Newbrand according to the label.'])) as api:
            plan, note = A.adapt_usage(self.job(), self.out, T.load(self.out), {})
        self.assertEqual(note, '')
        self.assertTrue(all(r['forma_confirmada'] and r['forma_ia_aplicada'] for r in plan['itens']))
        self.assertTrue(all(r['novo'] == 'Use Newbrand according to the label.' for r in plan['itens']))
        # Já adaptadas: uma nova volta do piloto não manda as falas de novo ao Gemini.
        with patch.object(C, 'key', return_value='TEST_ONLY'), patch.object(G.requests, 'post') as again:
            A.adapt_usage(self.job(), self.out, plan, {})
        again.assert_not_called()
        self.assertEqual(api.call_count, 1)
        self.assertEqual(self.read.call_count, 2, 'lê o original e relê o adaptado, uma vez cada')

    def test_what_the_gemini_could_not_adapt_stays_for_the_editor(self):
        self.pending()
        with patch.object(C, 'key', return_value='TEST_ONLY'), \
                patch.object(G.requests, 'post', side_effect=self.reply(['Use Newbrand according to the label.', ''])) as api:
            plan, _ = A.adapt_usage(self.job(), self.out, T.load(self.out), {})
        self.assertEqual(sorted(bool(r.get('forma_confirmada')) for r in plan['itens']), [False, True])
        self.assertEqual(api.call_count, 3, 'a primeira escrita e duas correções; depois fica para o editor')

    def test_without_gemini_key_says_how_to_turn_it_on(self):
        self.pending()
        with patch.object(C, 'key', side_effect=RuntimeError('sem chave')):
            _, note = A.adapt_usage(self.job(), self.out, T.load(self.out), {})
        self.assertIn('chave do Gemini', note)

    def test_quota_error_is_reported_and_nothing_confirmed(self):
        self.pending()
        quota = SimpleNamespace(ok=False, status_code=429, json=lambda: {})
        with patch.object(C, 'key', return_value='TEST_ONLY'), patch.object(G.requests, 'post', return_value=quota):
            plan, note = A.adapt_usage(self.job(), self.out, T.load(self.out), {})
        self.assertIn('HTTP 429', note)
        self.assertTrue(A.transient(note), 'limite por minuto: o app tenta de novo sozinho')
        self.assertFalse(any(r.get('forma_confirmada') for r in plan['itens']))


class DoseWordsTests(unittest.TestCase):
    """Texto do editor na troca adesivo → conta-gotas (caso GLYCORESET PRO)."""
    LINES = [
        "Once your box arrives, open a bottle, place a few drops under your tongue, and then forget about it.",
        "You place the tasteless drops under your tongue.",
        "Picture the moment you place the last drops under your tongue.",
        "I gave them the dropper with one simple instruction: don't change your diet, don't change your routine, "
        "just place a few drops under your tongue and go to sleep.",
    ]

    def test_once_as_when_is_not_a_frequency(self):
        self.assertFalse(F.DOSE.search('Once your box arrives, open a bottle.'))
        self.assertFalse(F.DOSE.search('Once you try it, you will see.'))
        self.assertTrue(F.DOSE.search('Use it once a day.'))
        self.assertTrue(F.DOSE.search('Just once.'))

    def test_confirmed_instruction_under_the_tongue_sets_the_route(self):
        config = F.normalize({'ativo': True, 'origem': 'patch', 'destino': 'dropper',
                              'uso_novo': 'Place a few drops under your tongue.'})
        self.assertEqual(config['via_uso'], 'sublingual')
        for line in self.LINES:
            self.assertEqual(F.rewrite_issue('Apply the patch to your skin.', line, config), '', line)
        # Via escolhida pelo editor prevalece.
        self.assertEqual(F.normalize({'ativo': True, 'origem': 'patch', 'destino': 'dropper', 'via_uso': 'oral',
                                      'uso_novo': 'Place a few drops under your tongue.'})['via_uso'], 'oral')


if __name__ == '__main__':
    unittest.main()
