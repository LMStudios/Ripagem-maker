import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from plataforma import montagem as MT, trilha_continua as TC, trocas as T


class SeparationMathTests(unittest.TestCase):
    def test_identity_model_gives_back_the_same_audio(self):
        rng = np.random.default_rng(1)
        mix = (rng.standard_normal((2, 44100 * 7)) * .1).astype(np.float32)
        back = TC.separate(mix, run=lambda spec: spec)
        self.assertEqual(back.shape, mix.shape)
        self.assertLess(TC.level_db(back - mix), TC.level_db(mix) - 40)

    def test_channels_are_kept_apart(self):
        t = np.arange(44100 * 3) / 44100
        mix = np.stack([np.sin(2 * np.pi * 220 * t), np.zeros_like(t)]).astype(np.float32) * .3
        back = TC.separate(mix, run=lambda spec: spec)
        self.assertLess(TC.level_db(back[1]), -60)

    def test_fades_and_level(self):
        audio = np.ones((2, 44100), dtype=np.float32)
        TC.fades(audio)
        self.assertEqual(audio[0, 0], 0)
        self.assertEqual(audio[0, 22050], 1)
        self.assertLess(TC.level_db(np.zeros((2, 10))), -100)


class GhostTests(unittest.TestCase):
    def test_old_name_or_two_words_of_the_old_line_reject_the_music(self):
        original = 'Order Prostavive today and get three bottles'
        self.assertTrue(TC.ghost('prosta vive', original, ['Prosta Vive']))
        self.assertTrue(TC.ghost('order today three bottles', original, ['Prostavive']))
        self.assertFalse(TC.ghost('thank you', original, ['Prostavive']))
        self.assertFalse(TC.ghost('', original, ['Prostavive']))


@unittest.skipUnless(shutil.which('ffmpeg'), 'precisa do FFmpeg')
class PrepareTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)
        (self.out / 'trocas').mkdir()
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'sine=f=500:d=2', '-ar', '44100', str(self.out / 'trocas' / 'fala.wav')], check=True)
        self.rows = [
            {'id': 'r1', 'inicio_ms': 1000, 'fim_ms': 3000, 'original': 'Order Prostavive today and get three bottles',
             'aprovado': True, 'audio': {'fit': 'trocas/fala.wav', 'texto_hash': 'h1'}},
            {'id': 'r2', 'inicio_ms': 5000, 'fim_ms': 7000, 'original': 'It changed my life completely',
             'aprovado': True, 'audio': {'fit': 'trocas/fala.wav', 'texto_hash': 'h2'}},
        ]
        self.changes = [{'a': 25, 'b': 75, 'start': 25, 'end': 85, 'extra': 10, 'row': self.rows[0]},
                        {'a': 125, 'b': 175, 'start': 135, 'end': 185, 'extra': 0, 'row': self.rows[1]}]

    def run_prepare(self, music_level, heard):
        plan = {'produto': 'Prostavive', 'itens': self.rows, 'trilha': {'modo': 'original'}}

        def read(path, start, length):
            return np.full((2, round(length * TC.RATE)), music_level, dtype=np.float32)

        def run(job, cmd, **kwargs):
            subprocess.run(cmd, check=True)
        with patch.object(T, 'load', return_value=plan), patch.object(T, 'approved', return_value=self.rows), \
                patch.object(T, 'source', return_value=self.out / 'vsl.mp4'), patch.object(T, 'source_identity', return_value=['vsl', 1]), \
                patch.object(T, 'probe', return_value={'fps': 25, 'duration': 10, 'has_audio': True}), \
                patch.object(MT, 'edits', return_value=self.changes), patch.object(TC, '_read', side_effect=read), \
                patch.object(TC.M, 'FFMPEG', 'ffmpeg'), patch.object(TC.M, 'run_proc', side_effect=run), \
                patch('plataforma.conferencia_mencoes.known_spellings', return_value=['Prostavive', 'Prosta Vive']):
            return TC.prepare(None, self.out, transcribe=lambda job, path: heard(path), separator=lambda mix: mix)

    def test_music_is_kept_under_the_new_line_and_mixed_for_the_montage(self):
        result = self.run_prepare(.05, lambda path: '')
        self.assertEqual(result, {'ok': 2})
        item = TC.bed(self.out, self.rows[0])
        self.assertTrue((self.out / item['arquivo']).is_file())
        duration = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0',
                                         str(self.out / item['arquivo'])], capture_output=True, text=True).stdout)
        self.assertAlmostEqual(duration, 60 / 25, places=2)
        self.assertEqual(TC.voice_file(self.out, self.rows[0]), self.out / item['mix'])
        state = json.loads(TC.state_path(self.out).read_text())
        self.assertEqual(state['itens']['r1']['janela_s'], 2.5, 'janela 25% maior que a frase original')
        changed = dict(self.rows[0], audio={'fit': 'trocas/fala.wav', 'texto_hash': 'outro'})
        self.assertIsNone(TC.bed(self.out, changed), 'fala gerada de novo: a música antiga não vale')
        self.assertEqual(TC.voice_file(self.out, changed), self.out / 'trocas/fala.wav')

    def test_silence_ghost_and_unverified_keep_todays_behaviour(self):
        self.assertEqual(self.run_prepare(0.0, lambda path: ''), {'sem_musica': 2})
        TC.state_path(self.out).unlink()
        self.assertEqual(self.run_prepare(.05, lambda path: 'order prosta vive today'), {'voz_antiga': 2})
        TC.state_path(self.out).unlink()

        def fail(path):
            raise RuntimeError('sem motor local')
        self.assertEqual(self.run_prepare(.05, fail), {'sem_conferencia': 2})
        self.assertIsNone(TC.bed(self.out, self.rows[0]))
        self.assertFalse(list((self.out / 'trocas' / 'trilha').glob('trilha_*.wav')), 'sem trilha usada, sem arquivo sobrando')

    def test_ready_items_are_not_separated_again(self):
        self.run_prepare(.05, lambda path: '')
        calls = []
        self.run_prepare(.05, lambda path: calls.append(path) or '')
        self.assertEqual(calls, [])

    def test_editor_separate_soundtrack_turns_it_off(self):
        self.assertFalse(TC.enabled({'trilha': {'modo': 'separada'}}))
        self.assertTrue(TC.enabled({'trilha': {'modo': 'original'}}))


if __name__ == '__main__':
    unittest.main()
