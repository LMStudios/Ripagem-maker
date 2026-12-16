"""A fala nova recebe o desenho de som do mesmo speaker no vídeo original (EQ limitado, só quando melhora)."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from plataforma import ml_core as M, trocas as T, tratamento_audio as TA


def noise(path, seconds, af, seed=1):
    subprocess.run([M.FFMPEG, '-y', '-v', 'error', '-f', 'lavfi', '-i', f'anoisesrc=d={seconds}:c=white:a=0.2:r=48000:s={seed}',
                    '-af', af, '-ar', '48000', '-ac', '1', str(path)], check=True)


def Job():
    return M.Job('teste', 'Teste', None)


class TimbreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name) / 'projeto'
        self.out.mkdir()
        TA._TIMBRE_CACHE.clear()

    def project(self, source_af, rows=None):
        noise(self.out / '_fonte.wav', 12, source_af)
        rows = rows or [{'id': 'r1', 'inicio_ms': 2000, 'fim_ms': 5000, 'novo': 'texto', 'speaker': 'A'},
                        {'id': 'r2', 'inicio_ms': 6000, 'fim_ms': 11000, 'novo': 'outro', 'speaker': 'A'}]
        T.write(T.plan_path(self.out), {'fps': 30, 'produto': 'Old', 'produto_novo': 'New', 'itens': rows})
        return rows

    def test_gains_are_shape_only_bounded_and_skip_small_bands(self):
        reference = [0, 0, 0, 0, -10, -20, -30]
        candidate = [0, 0, 0, 0, 0, 0, 0]
        gains = TA.timbre_gains(reference, candidate)
        self.assertTrue(all(abs(g) <= TA.TIMBRE_MAX_DB for g in gains))
        self.assertEqual(gains[-1], -TA.TIMBRE_MAX_DB)
        self.assertEqual(TA.timbre_gains([5] * 7, [0] * 7), [0.0] * 7)  # só volume: fica para o ajuste de nível
        self.assertEqual(TA.timbre_chain([0.0] * 7), '')
        self.assertIn('equalizer=f=8000', TA.timbre_chain(gains))
        self.assertEqual(TA.timbre_gains([0, -80, -90, -95, -100, -110, -120], [-90, 0, -80, -95, -100, -110, -120]), [0.0] * 7)  # tons puros

    def test_bright_voice_is_darkened_like_the_original_speaker(self):
        rows = self.project('lowpass=f=1500,lowpass=f=1500')
        raw = self.out / 'gerado.wav'
        noise(raw, 3, 'anull', seed=7)
        result = T.fit(Job(), str(self.out), rows[0], raw)
        timbre = result['timbre']
        self.assertTrue(timbre['aplicado'])
        self.assertLess(timbre['distancia_depois_db'], timbre['distancia_antes_db'] - TA.TIMBRE_GAIN_S)
        self.assertLess(timbre['ganhos_db'][5], 0)  # agudos (4 kHz) reduzidos
        # o volume final continua o do trecho original
        self.assertAlmostEqual(TA.speech_level(self.out / result['fit']), TA.speech_level(self.out / '_fonte.wav', 2, 3), delta=1.2)

    def test_matching_voice_is_left_alone(self):
        rows = self.project('anull')
        raw = self.out / 'gerado.wav'
        noise(raw, 3, 'anull', seed=9)
        self.assertNotIn('timbre', T.fit(Job(), str(self.out), rows[0], raw))

    def test_other_speaker_or_silence_has_no_reference(self):
        rows = self.project('lowpass=f=1500', [{'id': 'r1', 'inicio_ms': 2000, 'fim_ms': 2500, 'novo': 'x', 'speaker': 'B'}])
        raw = self.out / 'gerado.wav'
        noise(raw, 3, 'anull')
        self.assertEqual(TA.timbre_match(str(self.out), dict(rows[0], speaker='A'), raw), ('', {}, 0.0))
        self.assertEqual(TA.timbre_match(str(self.out), rows[0], raw), ('', {}, 0.0))  # menos de 2 s do speaker

    def test_without_source_keeps_the_audio(self):
        raw = self.out / 'gerado.wav'
        noise(raw, 3, 'anull')
        row = {'id': 'r1', 'inicio_ms': 0, 'fim_ms': 2000, 'novo': 'x', 'speaker': 'A'}
        T.write(T.plan_path(self.out), {'fps': 30, 'produto': 'Old', 'produto_novo': 'New', 'itens': [row]})
        self.assertEqual(TA.timbre_match(str(self.out), row, raw), ('', {}, 0.0))


if __name__ == '__main__':
    unittest.main()
