"""Comparador antes/depois: mesmo trecho com o áudio original e com a fala nova, no contexto."""
import subprocess
import unittest
from unittest.mock import patch

import numpy as np

from plataforma import comparador as CMP, ml_core as M, trocas as T
try:
    import test_trocas_completas as base
except ImportError:  # executado como tests.test_comparador
    from tests import test_trocas_completas as base


def pcm(path):
    raw = subprocess.run([M.FFMPEG, '-v', 'error', '-i', str(path), '-ac', '1', '-ar', '16000', '-f', 's16le', '-'],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32)


def tone(samples, a, b, rate=16000):
    """Frequência dominante (Hz) entre a e b segundos, por cruzamentos de zero."""
    part = samples[int(a * rate):int(b * rate)]
    crossings = np.count_nonzero(np.diff(np.signbit(part)))
    return crossings / 2 / (b - a)


class CompareTests(unittest.TestCase):
    # Mesmo projeto de teste da troca completa (vídeo de 8 s, duas frases, fala sintética).
    setUpClass = classmethod(base.FlowTests.setUpClass.__func__)
    tearDownClass = classmethod(base.FlowTests.tearDownClass.__func__)
    setUp, tearDown = base.FlowTests.setUp, base.FlowTests.tearDown
    job, approve, add_audio = base.FlowTests.job, base.FlowTests.approve, base.FlowTests.add_audio

    def test_before_and_after_share_the_context_and_swap_only_the_phrase(self):
        self.add_audio()
        rid = T.load(self.out)['itens'][0]['id']
        result = CMP.compare(self.out, rid)
        # Frase de 1 a 3 s; contexto de 2 s limitado pelo início do vídeo e pela troca seguinte (5 s).
        self.assertEqual((result['antes_s'], result['trecho_original_s'], result['trecho_novo_s'], result['depois_s']), (1.0, 2.0, 2.0, 2.0))
        before, after = pcm(self.out / result['original']), pcm(self.out / result['troca'])
        self.assertAlmostEqual(len(before) / 16000, 5, delta=.05)
        self.assertAlmostEqual(len(after) / 16000, 5, delta=.05)
        self.assertAlmostEqual(tone(before, 1.3, 2.7), 220, delta=15)
        self.assertAlmostEqual(tone(after, 1.3, 2.7), 1000, delta=30)
        for samples in (before, after):  # o contexto é o mesmo original nas duas versões
            self.assertAlmostEqual(tone(samples, .2, .8), 220, delta=15)
            self.assertAlmostEqual(tone(samples, 3.3, 4.7), 220, delta=15)
        with patch.object(M, 'run_proc', side_effect=AssertionError('deveria usar o cache')):
            self.assertEqual(CMP.compare(self.out, rid), result)

    def test_expand_mode_keeps_the_whole_new_line(self):
        self.add_audio()
        plan = T.load(self.out)
        plan['modo_duracao'] = 'expandir'
        row = plan['itens'][1]
        row['audio']['duracao_s'] = 2.6
        T.write(T.plan_path(self.out), plan)
        result = CMP.compare(self.out, row['id'])
        self.assertEqual(result['trecho_novo_s'], 2.6)
        self.assertAlmostEqual(len(pcm(self.out / result['troca'])) / 16000, result['antes_s'] + 2.6 + result['depois_s'], delta=.05)

    def test_row_without_audio_is_refused(self):
        rid = T.load(self.out)['itens'][0]['id']
        with self.assertRaisesRegex(ValueError, 'Gere ou importe'):
            CMP.compare(self.out, rid)
        with self.assertRaisesRegex(ValueError, 'não encontrada'):
            CMP.compare(self.out, 'nada')


if __name__ == '__main__':
    unittest.main()
