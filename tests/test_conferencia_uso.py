"""Conferência final do modo de uso: o roteiro inteiro, inclusive o que fica com o áudio original."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_trocas_completas as base
from plataforma import conferencia_uso as CU, trocas as T, ml_core as M

SCRIPT = [
    ('Oldbrand works.', 'A'),
    ('This patch changed my life.', 'A'),
    ('Wear it while you sleep.', 'A'),
    ('My neighbor loved it too.', 'B'),
    ('Order today with free shipping.', 'B'),
    ('It works while you sleep.', 'B'),
]


def words(script, start=1000):
    result, t = [], start
    for text, speaker in script:
        for word in text.split():
            result.append({'text': word, 'start': t, 'end': t + 200, 'speaker': speaker})
            t += 250
        t += 600
    return result


class FinalUsageScanTests(unittest.TestCase):
    job = base.FlowTests.job
    setUpClass = classmethod(base.FlowTests.setUpClass.__func__)
    tearDownClass = classmethod(base.FlowTests.tearDownClass.__func__)

    def setUp(self):
        base.FlowTests.setUp(self)
        raw = {'words': words(SCRIPT)}
        (self.out / 'transcricao_bruta.json').write_text(json.dumps(raw))
        w = raw['words']
        meta = {'produto': 'Oldbrand', 'produto_novo': 'Newbrand',
                'frases': [{'n': 1, 'start': w[0]['start'], 'end': w[1]['end'], 'text': 'Oldbrand works.', 'novo': 'Newbrand works.', 'speaker': 'A'}]}
        (self.out / 'frases_TEST.json').write_text(json.dumps(meta))
        self.plan = T.build(self.out, 'Oldbrand', form_config={'ativo': True, 'origem': 'patch', 'destino': 'capsule'})

    tearDown = base.FlowTests.tearDown

    def test_inactive_form_is_ignored(self):
        plan = T.build(self.out, 'Oldbrand', form_config={'ativo': False})
        self.assertTrue(CU.scan(self.out, plan)['ignorado'])

    def test_detected_rows_outside_selection_and_contextual_sentence(self):
        report = CU.scan(self.out)
        texts = {r['texto']: r for r in report['itens']}
        self.assertIn('This patch changed my life.', texts)
        self.assertIn('Wear it while you sleep.', texts)
        # Sem sinal de uso nem forma por perto: fica para a varredura do Gemini.
        self.assertNotIn('It works while you sleep.', texts)
        self.assertNotIn('Order today with free shipping.', texts)
        self.assertEqual(texts['This patch changed my life.']['status'], 'fora_da_selecao')
        with self.assertRaisesRegex(ValueError, 'modo de uso antigo sem decisão'):
            CU.require(self.out)

    def test_dismiss_requires_reason_and_clears_pending(self):
        report = CU.scan(self.out)
        for row in report['pendencias']:
            with self.assertRaisesRegex(ValueError, '10 a 500'):
                CU.dismiss(self.out, row['id'], 'ok')
            CU.dismiss(self.out, row['id'], 'Trecho será coberto por B-roll e regravado na edição.')
        after = CU.scan(self.out)
        self.assertEqual(after['pendencias'], [])
        self.assertTrue(all(r['status'] == 'descartada' and r['motivo_descarte'] for r in after['itens']))
        CU.require(self.out)
        CU.restore(self.out, report['pendencias'][0]['id'])
        self.assertEqual(len(CU.scan(self.out)['pendencias']), 1)

    def test_include_creates_pending_row_that_survives_rebuild(self):
        # Varredura do Gemini aponta uma frase sem sinal local.
        plan = T.load(self.out)
        target = next(s for s in CU.sentences(json.loads((self.out / 'transcricao_bruta.json').read_text())) if s['texto'] == 'It works while you sleep.')
        T.write(self.out / CU.GEMINI, {'base': CU.gemini_basis(self.out, plan), 'modelo': 'x', 'concluido': True, 'lotes': 1,
                                       'itens': [{'id': target['id'], 'motivo': 'Uso noturno típico do adesivo.'}]})
        row = next(r for r in CU.scan(self.out)['itens'] if r['id'] == target['id'])
        self.assertEqual(row['status'], 'sem_fala')
        self.assertEqual(row['origem'], 'gemini')
        result = CU.include(self.out, target['id'])
        fresh = next(r for r in result['plano']['itens'] if r['id'] == result['id_fala'])
        self.assertTrue(fresh['forma_pendente'])
        self.assertFalse(fresh['aprovado'])
        self.assertEqual(next(r for r in result['conferencia']['itens'] if r['id'] == target['id'])['status'], 'fora_da_selecao')
        with self.assertRaisesRegex(ValueError, 'já tem uma fala'):
            CU.include(self.out, target['id'])
        rebuilt = T.build(self.out, 'Oldbrand')
        kept = next(r for r in rebuilt['itens'] if r['id'] == result['id_fala'])
        self.assertTrue(kept['forma_detectada'])
        self.assertTrue(kept['forma_pendente'])

    def test_approved_clean_row_counts_as_covered(self):
        plan = T.load(self.out)
        row = next(r for r in plan['itens'] if r['original'] == 'This patch changed my life.')
        T.save(self.out, [{'id': row['id'], 'novo': 'This capsule changed my life.', 'aprovado': True, 'forma_confirmada': True}])
        status = {r['texto']: r['status'] for r in CU.scan(self.out)['itens']}
        self.assertEqual(status['This patch changed my life.'], 'coberta')

    def test_delivery_is_blocked_with_pending_usage(self):
        job = M.Job('teste', 'Teste', None)
        with self.assertRaises(ValueError):
            CU.require(self.out, job=job)
        self.assertEqual(job.error_action['tipo'], 'revisar_uso')

    def test_gemini_scan_saves_progress_and_rejects_unknown_ids(self):
        sentences = CU.sentences(json.loads((self.out / 'transcricao_bruta.json').read_text()))
        target = next(s for s in sentences if s['texto'] == 'It works while you sleep.')
        def reply(items):
            data = {'itens': items}
            return SimpleNamespace(ok=True, status_code=200, json=lambda: {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': json.dumps(data)}]}}]})
        job = M.Job('teste', 'Teste', None)
        with patch.object(CU.requests, 'post', return_value=reply([{'id': 'desconhecido', 'motivo': 'x'}])):
            with self.assertRaisesRegex(ValueError, 'resposta inválida'):
                CU.gemini_scan(job, self.out, 'TEST_ONLY')
        with patch.object(CU.requests, 'post', return_value=reply([{'id': target['id'], 'motivo': 'Uso noturno do adesivo.'}])) as post:
            report = CU.gemini_scan(job, self.out, 'TEST_ONLY')
        self.assertEqual(post.call_count, 1)
        self.assertIn(target['id'], {r['id'] for r in report['itens']})
        self.assertTrue(report['gemini']['concluido'])
        payload = post.call_args.kwargs['json']['contents'][0]['parts'][0]['text']
        self.assertIn('It works while you sleep.', payload)

    def test_gemini_requires_authorization(self):
        with self.assertRaisesRegex(ValueError, 'Autorize'):
            CU.submit_gemini(self.out, False)


if __name__ == '__main__':
    unittest.main()
