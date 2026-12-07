"""Gemini recebe papéis, roteiro das formas e exemplos; nunca devolve a forma nova criticada."""
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_gemini_formas as GT
from plataforma import aprendizado as A, gemini_formas as G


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
        A.record(self.out, 'forma_corrigida', {'original': 'Newbrand works great.', 'final': 'Newbrand drops work great.', 'destino_forma': 'dropper'})
        A.record(self.out, 'forma_corrigida', {'original': 'Newbrand works great.', 'final': 'outro destino', 'destino_forma': 'capsule'})
        self.answer(['Use Newbrand drops.'])
        sent = self.prompts[0]
        self.assertEqual([r['id'] for r in sent['roteiro_formas']], [r['id'] for r in sent['frases']])
        self.assertIn('papeis', sent['frases'][0])
        self.assertEqual(sent['frases'][0]['exemplos'], [{'original': 'Newbrand works great.', 'aprovado_pelo_editor': 'Newbrand drops work great.'}])
        self.assertIn('forma nova (forma.destino) nunca pode terminar criticada', G.SYSTEM)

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
