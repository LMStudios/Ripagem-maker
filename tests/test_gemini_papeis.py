"""Gemini recebe papéis, roteiro das formas e exemplos; nunca devolve a forma nova criticada."""
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_gemini_formas as GT
from plataforma import automatico as AUTO, credenciais as C, fichas as FI, gemini_formas as G, trocas as T


class GeminiRoleTests(unittest.TestCase):
    setUpClass = classmethod(GT.B.FlowTests.setUpClass.__func__)
    tearDownClass = classmethod(GT.B.FlowTests.tearDownClass.__func__)
    tearDown = GT.GeminiTests.tearDown
    job = GT.GeminiTests.job

    def setUp(self):
        GT.GeminiTests.setUp(self)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        os.environ['RIPAGEM_APRENDIZADO'] = temp.name
        self.addCleanup(os.environ.pop, 'RIPAGEM_APRENDIZADO', None)

    def answer(self, texts):
        def respond(*args, **kwargs):
            data = json.loads(kwargs['json']['contents'][0]['parts'][0]['text'])
            self.prompts.append(data)
            rows = [{'id': r['id'], 'texto': texts[i % len(texts)], 'pendente': False, 'motivo': 'ok'} for i, r in enumerate(data['frases'])]
            return SimpleNamespace(ok=True, status_code=200, json=lambda: {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': json.dumps({'itens': rows})}]}}]})
        self.prompts = []
        with patch.object(G.requests, 'post', side_effect=respond):
            return G.generate(self.job(), self.out, 'TEST_ONLY')

    def test_prompt_has_roles_script_and_examples(self):
        plan = T.load(self.out)
        plan['produto_novo'] = 'Newbrand'
        T.write(T.plan_path(self.out), plan)
        original = plan['itens'][0]['original']
        row = {'original': original, 'novo': 'Newbrand drops work great.', 'forma_confirmada': True}
        with patch.object(FI, 'root', return_value=self.out / 'fichas'), patch.object(FI, 'sync_later'):
            FI.remember_adaptation(plan, row)
            FI.remember_adaptation(plan | {'produto_novo': 'Outro produto'}, row | {'novo': 'Outro produto.'})
            self.answer(['Use Newbrand drops.'])
        sent = self.prompts[0]
        self.assertEqual([r['id'] for r in sent['roteiro_formas']], [r['id'] for r in sent['frases']])
        self.assertIn('papeis', sent['frases'][0])
        self.assertEqual(sent['frases'][0]['exemplos'], [{'original': original, 'aprovado_pelo_editor': 'Newbrand drops work great.'}])
        self.assertIn('forma nova (forma.destino) nunca pode terminar criticada', G.SYSTEM)

    def test_exact_confirmed_example_reuses_without_gemini(self):
        plan = T.load(self.out)
        plan['produto_novo'] = 'Newbrand'
        row = plan['itens'][0]
        row.update(forma_pendente=True, forma_confirmada=False, novo=row['base_novo'])
        plan['itens'][1]['forma_confirmada'] = True  # só a primeira fala depende da memória
        T.write(T.plan_path(self.out), plan)
        revised = 'Use Newbrand according to the label.'
        with patch.object(FI, 'root', return_value=self.out / 'fichas'), patch.object(FI, 'sync_later'):
            T.save(self.out, [{'id': row['id'], 'novo': revised, 'forma_confirmada': True}])
            T.write(T.plan_path(self.out), plan)
            from plataforma import uso_ia as U
            with patch.object(C, 'key') as key, patch.object(U, 'reading_due', return_value=False):  # roteiro já lido
                result, _ = AUTO.adapt_usage(self.job(), self.out, T.load(self.out), {})
            key.assert_not_called()
        learned = next(item for item in result['itens'] if item['id'] == row['id'])
        self.assertTrue(learned['forma_confirmada'])
        self.assertEqual(learned['novo'], revised)

    def test_criticizing_the_new_form_is_rejected(self):
        result = self.answer(['Droppers are useless, Newbrand is better.'])
        self.assertTrue(all(r['pendente'] for r in result['itens']))
        self.assertIn('forma nova criticada', result['itens'][0]['motivo'])

    def test_old_form_may_stay_criticized_but_not_as_product(self):
        kept = self.answer(['Unlike patches, Newbrand drops work.'])
        self.assertFalse(any(r['pendente'] for r in kept['itens']))
        G.path(self.out).unlink()
        old = self.answer(['Our patches work.'])
        self.assertTrue(all(r['pendente'] for r in old['itens']))


if __name__ == '__main__':
    unittest.main()
