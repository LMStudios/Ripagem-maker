"""Conferência automática da fala gerada: número, moeda e nome do produto."""
import tempfile
import unittest
from pathlib import Path

from plataforma import conferencia_falas as C, ml_core as M, trocas as T


class CompareTests(unittest.TestCase):
    def test_spelled_or_digits_are_the_same_value(self):
        expected = 'That works out to $49 a bottle, for a total of $294.'
        self.assertEqual(C.compare(expected, 'That works out to forty-nine dollars a bottle, for a total of two hundred ninety-four dollars.'), [])
        self.assertEqual(C.compare(expected, 'That works out to $49 a bottle, for a total of $294.'), [])
        self.assertEqual(C.compare('Grab six bottles today.', 'Grab 6 bottles today.'), [])

    def test_wrong_number_and_foreign_currency(self):
        expected = 'That works out to $49 a bottle, for a total of $294.'
        self.assertEqual([p['tipo'] for p in C.compare(expected, 'That works out to $49 a bottle, for a total of $249.')], ['numero_divergente'])
        self.assertEqual([p['tipo'] for p in C.compare(expected, 'That works out to $49 a bottle, for a total of 294 Australian dollars.')],
                         ['moeda_divergente'])

    def test_product_name_tolerates_transcription(self):
        self.assertEqual(C.compare('Glycowise is the one.', 'Glycal wise is the one.', 'Glycowise'), [])
        self.assertEqual([p['tipo'] for p in C.compare('Glycowise is the one.', 'Blah blah is the one.', 'Glycowise')], ['nome_divergente'])
        self.assertEqual(C.compare('It is the one.', 'Blah blah is the one.', 'Glycowise'), [])


class CheckTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)
        (self.out / 'a.wav').write_bytes(b'x')
        (self.out / 'b.wav').write_bytes(b'x')
        rows = [
            {'id': 'r1', 'novo': 'Only $49 a bottle.', 'speaker': 'A', 'aprovado': True, 'inicio_ms': 0, 'fim_ms': 1000,
             'audio': {'fit': 'a.wav', 'texto_hash': 'h1'}},
            {'id': 'r2', 'novo': 'It works.', 'speaker': 'A', 'aprovado': True, 'inicio_ms': 2000, 'fim_ms': 3000,
             'audio': {'fit': 'b.wav', 'texto_hash': 'h2'}},
        ]
        T.write(T.plan_path(self.out), {'produto': 'Old', 'produto_novo': 'Glycowise', 'itens': rows})
        self.calls = []

    def hear(self, text):
        def transcribe(job, path, language='auto'):
            self.calls.append(path.name)
            return text
        return transcribe

    def test_only_risky_lines_are_heard_and_results_are_cached(self):
        job = M.Job('teste', 'Teste', None)
        self.assertEqual(list(C.check(job, self.out, transcribe=self.hear('Only $59 a bottle.'))), ['r1'])
        self.assertEqual(self.calls, ['a.wav'])  # "It works." não tem número nem nome
        self.assertEqual(list(C.check(job, self.out, transcribe=self.hear('Only $49 a bottle.'))), ['r1'])
        self.assertEqual(self.calls, ['a.wav'])  # mesmo arquivo: não transcreve de novo

    def test_flag_feeds_the_listen_queue(self):
        job = M.Job('teste', 'Teste', None)
        C.flag(self.out, C.check(job, self.out, transcribe=self.hear('Only $59 a bottle.')))
        alerts = T.load(self.out)['itens'][0]['audio']['analise']['alertas']
        self.assertEqual([a['tipo'] for a in alerts], ['numero_divergente'])

    def test_transcription_failure_changes_nothing(self):
        def broken(job, path, language='auto'):
            raise RuntimeError('sem modelo')
        self.assertEqual(C.check(M.Job('teste', 'Teste', None), self.out, transcribe=broken), {})
        self.assertNotIn('conferencia', T.load(self.out)['itens'][0]['audio'])


if __name__ == '__main__':
    unittest.main()


class ListenQueueTests(CheckTests):
    def test_alert_text_and_generate_again(self):
        from plataforma import esteira as E
        self.assertEqual(E._audio_alert({'tipo': 'possivel_repeticao_final', 'texto': 'today today'}), 'Possível repetição: “today today”')
        self.assertEqual(E._audio_alert({'tipo': 'numero_divergente', 'texto': 'Número diferente do texto: esperado 49.'}),
                         'Número diferente do texto: esperado 49.')
        E._discard_audio(self.out, ['r1'])
        row = T.load(self.out)['itens'][0]
        self.assertNotIn('audio', row)
        self.assertEqual(row['historico_audio'][0]['fit'], 'a.wav')
        with self.assertRaises(ValueError):
            E._discard_audio(self.out, ['desconhecida'])
