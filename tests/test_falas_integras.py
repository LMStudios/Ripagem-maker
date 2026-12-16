"""Caso EREGUMMY: frase inteira virava "One gummy.", o nome saía "Origami" e o light leak não tinha som."""
import array
import shutil
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from plataforma import conferencia_falas as C, editorial as E, formas as F, light_leaks as LL, ml_core as M, trocas as T


def config(usage):
    return F.normalize({'ativo': True, 'origem': 'capsule', 'destino': 'gummy', 'uso_novo': usage})


class SentenceTests(unittest.TestCase):
    def test_bare_amount_never_replaces_the_sentence(self):
        for original, expected, pending in (
                ("You just take one capsule in the morning and you're done.", "You just take one gummy in the morning and you're done.", False),
                ('You wake up, take the capsule, go to work, and feel ready.', 'You wake up, take the gummy, go to work, and feel ready.', False),
                ('You take one capsule each morning for 6 months and you never have to come back to this page again.',
                 'You take one gummy each morning for 6 months and you never have to come back to this page again.', True),
                ('Take two capsules.', 'Take one gummy.', False)):
            text, notes = F.adapt(original, config('One gummy'))
            self.assertEqual((text, F.pending(notes)), (expected, pending), original)

    def test_old_mechanism_waits_for_the_editor_with_the_whole_text(self):
        text, notes = F.adapt("You take one capsule on an empty stomach, and there's a reason for that. On an empty stomach, collagen absorption goes up.", config('One gummy'))
        self.assertTrue(text.startswith('You take one gummy on an empty stomach') and text.endswith('absorption goes up.'))
        self.assertTrue(F.pending(notes))

    def test_full_instruction_keeps_the_argument_of_a_long_sentence(self):
        text, _ = F.adapt('You take one capsule each morning for 6 months and you never have to come back to this page again.', config('Take one gummy each morning.'))
        self.assertIn('never have to come back to this page again', text)
        self.assertEqual(F.adapt('Take one capsule daily.', config('Chew two gummies a day.'))[0], 'Chew two gummies a day.')


class OldProjectTests(unittest.TestCase):
    def test_reduced_line_gets_the_sentence_back_and_loses_the_audio(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            good = {'id': 'b', 'original': 'Old works.', 'novo': 'New works.', 'audio': {'fit': 'b.wav'}}
            T.write(T.plan_path(out), {'forma': config('One gummy'), 'itens': [
                {'id': 'a', 'original': "You just take one capsule in the morning and you're done.", 'novo': 'One gummy.', 'audio': {'fit': 'a.wav'}}, good]})
            self.assertEqual(T.restore_full_sentences(out), ['a'])
            row, other = T.load(out)['itens']
            self.assertEqual(row['novo'], "You just take one gummy in the morning and you're done.")
            self.assertNotIn('audio', row)
            self.assertEqual(row['historico_audio'], [{'fit': 'a.wav'}])
            self.assertEqual((other['novo'], other['audio']), (good['novo'], good['audio']))
            self.assertEqual(T.restore_full_sentences(out), [])


class NameTests(unittest.TestCase):
    def test_glued_name_is_split_only_in_the_text_sent(self):
        plan = {'produto_novo': 'EREGUMMY'}
        self.assertEqual(E.speakable(plan, 'EREGUMMY is $49.'), 'Ere Gummy is forty-nine dollars.')
        self.assertEqual(E.pronunciation(plan, 'EREGUMMY is here.'), 'EREGUMMY is here.')
        self.assertEqual(E.speakable(plan | {'editorial': {'pronuncia': 'Airy Gummy'}}, 'EREGUMMY is here.'), 'Airy Gummy is here.')
        self.assertEqual(E.speakable({'produto_novo': 'Glycowise'}, 'Glycowise is here.'), 'Glycowise is here.')

    def test_only_the_right_name_passes(self):
        for heard in ('Airy Gummy', 'Eerie Gummy', 'Ere gummy', 'Eregummy'):
            self.assertTrue(C.sounds_like(heard + ' works.', 'EREGUMMY'), heard)
        for heard in ('Origami', 'Irigami', 'eRegime', 'Eric Gummy', 'Yuri Gummy', 'E-regamy'):
            self.assertFalse(C.sounds_like(heard + ' works.', 'EREGUMMY'), heard)


class ShortSpeechTests(unittest.TestCase):
    def test_speech_that_would_become_silence_stops_for_the_editor(self):
        with tempfile.TemporaryDirectory() as folder:
            audio = {'fit': 'a.wav', 'texto_hash': 'h', 'duracao_s': .758, 'alvo_s': 11.8}
            T.write(T.plan_path(Path(folder)), {'produto': 'Old', 'produto_novo': 'New', 'itens': [
                {'id': 'r', 'novo': 'One gummy.', 'speaker': 'A', 'aprovado': True, 'inicio_ms': 0, 'fim_ms': 11800, 'audio': audio}]})
            found = C.check(M.Job('t', 't', None), folder)
        self.assertEqual([p['tipo'] for p in found['r']], ['fala_curta'])
        self.assertIsNone(C.duration_problem({'audio': {'duracao_s': 2.6, 'alvo_s': 3.7}}))


@unittest.skipUnless(shutil.which('ffmpeg'), 'precisa do FFmpeg')
class WhooshTests(unittest.TestCase):
    def test_whoosh_rises_and_falls_without_clipping(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(LL.M, 'WS', Path(folder)), patch.object(LL.M, 'FFMPEG', 'ffmpeg'), \
                patch.object(LL.M, 'run_proc', side_effect=lambda job, cmd, **k: subprocess.run(cmd, check=True)):
            with wave.open(str(LL.whoosh(None))) as sound:
                self.assertEqual((sound.getnchannels(), sound.getframerate()), (2, 48000))
                self.assertAlmostEqual(sound.getnframes() / 48000, LL.LEAK_S, places=2)
                data = array.array('h', sound.readframes(sound.getnframes()))
        third = len(data) // 5
        start, middle, end = (max(map(abs, data[i * third:(i + 1) * third])) for i in (0, 2, 4))
        self.assertGreater(middle, 3 * max(start, end))
        self.assertTrue(6000 < middle < 32000, middle)


if __name__ == '__main__':
    unittest.main()
