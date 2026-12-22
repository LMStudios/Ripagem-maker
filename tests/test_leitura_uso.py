"""A leitura do roteiro inteiro cobre todas as linhas e não recomeça do zero quando o Gemini cai."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from plataforma import automatico as AUTO, leitura_uso as LU, uso_ia as U

FORM = {'ativo': True, 'origem': 'patch', 'destino': 'dropper', 'uso_novo': '', 'descricao_nova': ''}


def reply(rows):
    return SimpleNamespace(ok=True, status_code=200, json=lambda: {'candidates': [{'finishReason': 'STOP', 'content': {
        'parts': [{'text': json.dumps({'argumento': 'x', 'linhas': rows})}]}}]})


class ReadingTests(unittest.TestCase):
    def setUp(self):
        LU._READ.clear()
        self.addCleanup(LU._READ.clear)

    def test_every_line_is_read_once_and_context_lines_do_not_count(self):
        seen = []

        def post(_url, _key, payload, *_):
            head, script = payload['contents'][0]['parts'][0]['text'].split('\n\nROTEIRO\n')
            numbers = [int(line.split('|')[0]) for line in script.split('\n')]
            seen.append(json.loads(head))
            return reply([{'n': n, 'tipo': 'so_antiga', 'problema': 'p'} for n in numbers] + [{'n': 1, 'tipo': 'outro', 'problema': 'p'}])
        lines = [f'Line {n}.' for n in range(LU.WINDOW * 2 + 10)]
        with patch.object(LU, 'gemini_post', side_effect=post):
            found = LU.read(lines, FORM, 'k')
        self.assertEqual((sorted(found), len(seen)), (list(range(len(lines))), 3))
        self.assertIn('gotas', seen[0]['forma_nova'])

    def test_wrong_line_number_is_fixed_by_the_copied_words(self):
        lines = ['Wow, Martha!', 'It exploded, thousands of women asking.', 'What gummy is that?', 'Yes.']
        rows = [{'n': 1, 'inicio': 'What gummy is that', 'tipo': 'referencia', 'problema': 'certa'}, {'n': 3, 'inicio': 'algo que não existe', 'tipo': 'referencia', 'problema': 'sem par'},
                {'n': 9, 'inicio': 'fora', 'tipo': 'referencia', 'problema': 'x'}]
        with patch.object(LU, 'gemini_post', return_value=reply(rows)):
            found = LU.read(lines, FORM, 'k')
        self.assertEqual({n: note['problema'] for n, note in found.items()}, {2: 'certa', 3: 'sem par'})

    def test_retry_after_a_failure_only_reads_what_is_missing(self):
        lines, state = [f'Line {n}.' for n in range(LU.WINDOW * 2)], {'down': True, 'calls': 0}

        def post(_url, _key, payload, *_):
            state['calls'] += 1
            if state['down'] and 'linhas 150' in payload['contents'][0]['parts'][0]['text']:
                return SimpleNamespace(ok=False, status_code=503)
            return reply([])
        with patch.object(LU, 'gemini_post', side_effect=post):
            with self.assertRaisesRegex(ValueError, '503'):
                LU.read(lines, FORM, 'k')
            state.update(down=False, calls=0)
            self.assertEqual(LU.read(lines, FORM, 'k'), {})
        self.assertEqual(state['calls'], 1)

    def test_minute_limit_waits_and_daily_limit_does_not(self):
        quota = lambda text: SimpleNamespace(ok=False, status_code=429, text=text)
        for text, calls, said in (('quotaId: GenerateRequestsPerMinute', 3, '429'),
                                  ('quotaId: GenerateRequestsPerDay, "retryDelay": "66967s"', 1, r'cota gratuita do dia.* às \d\d:\d\d\.'),
                                  ('quotaId: GenerateRequestsPerDay', 1, 'renova uma vez por dia')):
            with self.subTest(text=text), patch.object(LU, 'WAITS', (1, 2)), patch.object(LU.time, 'sleep') as sleep, \
                    patch.object(LU, 'gemini_post', return_value=quota(text)) as post:
                with self.assertRaisesRegex(ValueError, said) as stop:
                    LU.ask('s', 't', {}, 'k')
                self.assertEqual(AUTO.transient(stop.exception), calls > 1, 'cota do dia não entra na repetição automática')
                self.assertEqual((post.call_count, sleep.call_count), (calls, calls - 1))

    def test_story_ignores_an_impossible_line(self):
        def told(line):
            return SimpleNamespace(ok=True, status_code=200, json=lambda: {'candidates': [{'finishReason': 'STOP', 'content': {
                'parts': [{'text': json.dumps({'historia': 'O médico criou.', 'descoberta': line})}]}}]})
        for line, expected in ((1, 1), (99, -1), (-1, -1)):
            with patch.object(LU, 'gemini_post', return_value=told(line)):
                self.assertEqual(LU.story(['a', 'b'], FORM, 'k')['descoberta'], expected)

    def test_every_form_has_facts_and_a_family(self):
        self.assertEqual(set(LU.FACTS), set(LU.F.FORMS))
        self.assertEqual(set(U.FAMILY), set(LU.F.FORMS))
        for form, rivals in LU.RIVALS.items():
            self.assertNotRegex(rivals, r'(?<!\\w)(?:' + U.FAMILY[form] + r')(?!\\w)', 'a crítica nunca volta para a forma nova')
        self.assertEqual(set(LU.RIVALS), set(LU.F.FORMS))


if __name__ == '__main__':
    unittest.main()
