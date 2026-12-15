import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plataforma import vozes as V, esteira as E


class VoiceIdTests(unittest.TestCase):
    def test_list_positions_are_rejected(self):
        for bad in ('1', '33', '', 'ab'):
            self.assertTrue(V.voice_id_problem(bad), bad)

    def test_real_ids_pass(self):
        for ok in ('21m00Tcm4TlvDq8ikWAM', 'English_expressive_narrator', 'voz_a'):
            self.assertIsNone(V.voice_id_problem(ok), ok)

    def test_settings_refuse_numeric_voice(self):
        with self.assertRaisesRegex(ValueError, 'Speaker A'):
            E._clean_pref('vozes', 'A=1\nB=21m00Tcm4TlvDq8ikWAM')


if __name__ == '__main__':
    unittest.main()
