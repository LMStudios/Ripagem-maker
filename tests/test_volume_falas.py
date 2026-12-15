"""A fala nova entra no XML com o volume do trecho original (revisão: "os cortes baixam muito")."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from plataforma import ml_core as M, trocas as T, tratamento_audio as TA


def tone(path, seconds, volume_db, freq=220):
    subprocess.run([M.FFMPEG, '-y', '-v', 'error', '-f', 'lavfi', '-i', f'sine=frequency={freq}:duration={seconds}',
                    '-af', f'volume={volume_db}dB', '-ar', '48000', str(path)], check=True)


def Job():
    return M.Job('teste', 'Teste', None)


class LevelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def test_gain_is_bounded_and_ignores_small_differences(self):
        self.assertEqual(TA.level_gain(-20, -30), 10.0)
        self.assertEqual(TA.level_gain(-10, -40), 12.0)
        self.assertEqual(TA.level_gain(-40, -10), -24.0)
        self.assertEqual(TA.level_gain(-20, -20.5), 0.0)
        self.assertEqual(TA.level_gain(None, -20), 0.0)
        self.assertEqual(TA.gain_filter(0.0), '')
        self.assertIn('alimiter', TA.gain_filter(6.0))
        self.assertNotIn('alimiter', TA.gain_filter(-6.0))

    def test_speech_level_reads_a_segment(self):
        tone(self.dir / 'a.wav', 3, -20)
        level = TA.speech_level(self.dir / 'a.wav', 1, 1)
        self.assertAlmostEqual(level, -41, delta=1)  # seno do lavfi tem pico -18 dBFS; RMS 3 dB abaixo
        silent = self.dir / 's.wav'
        subprocess.run([M.FFMPEG, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=mono', '-t', '2', str(silent)], check=True)
        self.assertIsNone(TA.speech_level(silent))

    def test_fit_matches_the_original_segment(self):
        out = self.dir / 'projeto'
        out.mkdir()
        tone(out / '_fonte.wav', 6, -24)
        raw = out / 'gerado.wav'
        tone(raw, 1.9, -6, 330)
        row = {'id': 'r1', 'inicio_ms': 2000, 'fim_ms': 4000, 'novo': 'texto', 'speaker': 'A'}
        T.write(T.plan_path(out), {'fps': 30, 'produto': 'Old', 'produto_novo': 'New', 'itens': [row]})
        result = T.fit(Job(), str(out), row, raw)
        self.assertAlmostEqual(result['ganho_db'], -18, delta=1)
        self.assertAlmostEqual(TA.speech_level(out / result['fit']), TA.speech_level(out / '_fonte.wav', 2, 2), delta=1)

    def test_fit_without_reference_keeps_the_audio(self):
        out = self.dir / 'sem_fonte'
        out.mkdir()
        raw = out / 'gerado.wav'
        tone(raw, 1.9, -6)
        row = {'id': 'r1', 'inicio_ms': 0, 'fim_ms': 2000, 'novo': 'texto', 'speaker': 'A'}
        T.write(T.plan_path(out), {'fps': 30, 'produto': 'Old', 'produto_novo': 'New', 'itens': [row]})
        self.assertNotIn('ganho_db', T.fit(Job(), str(out), row, raw))


if __name__ == '__main__':
    unittest.main()
