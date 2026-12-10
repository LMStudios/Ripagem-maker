import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from plataforma import demandas as D, validacao as V


def words(text, start=0.0, step=0.4):
    return [{'w': w, 's': start + i * step, 'e': start + i * step + step * .8} for i, w in enumerate(text.split())]


class BasePitchTests(unittest.TestCase):
    def job(self):
        return SimpleNamespace(step='', pct=0, cancel=False)

    def run_detect(self, transcript, cut=0, base_video=None, existing=None):
        meta = {'arquivo': 'original.mp4'}
        with patch.object(D, 'download', return_value='abcdef1234') as download, \
             patch.object(D, 'downloaded', return_value=existing), \
             patch.object(D.M, 'read_meta', return_value=meta), \
             patch.object(V, 'transcribe', return_value={'words': transcript}):
            result = D.detect_pitch_job(self.job(), 'https://cdn.example.com/vsl.mp4', cut, {'motor': 'faster', 'idioma': 'en', 'base_video': base_video})
        return result, download

    def test_finds_six_bottle_price_after_cut(self):
        speech = words('Today you can get six bottles of the formula for just 49 dollars each with free shipping', start=600)
        result, download = self.run_detect(speech, cut=30)
        self.assertEqual(result['pitch'], '10:04')  # "49" é a 12ª palavra: 600 + 11 × 0,4 s
        self.assertEqual(result['base_video'], 'abcdef1234')
        download.assert_called_once()

    def test_price_before_cut_is_ignored(self):
        speech = words('Get six bottles for just 49 dollars each', start=10)
        result, _ = self.run_detect(speech, cut=60)
        self.assertEqual(result['pitch'], '')
        self.assertEqual(result['candidatos'], [])

    def test_reuses_downloaded_base_video(self):
        speech = words('six bottles for 49 dollars each', start=100)
        _, download = self.run_detect(speech, existing='0123456789')
        download.assert_not_called()

    def test_downloaded_checks_url_and_file(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(D.M, 'read_meta', return_value={'arquivo': 'original.mp4', 'origem_url': 'https://a/v.mp4'}), \
             patch.object(D.M, 'vdir', return_value=Path(tmp)):
            self.assertIsNone(D.downloaded('0123456789', 'https://a/v.mp4'))  # arquivo ainda não existe
            (Path(tmp) / 'original.mp4').write_bytes(b'video')
            self.assertEqual(D.downloaded('0123456789', 'https://a/v.mp4'), '0123456789')
            self.assertIsNone(D.downloaded('0123456789', 'https://outra/v.mp4'))
            self.assertIsNone(D.downloaded('../x', 'https://a/v.mp4'))
            self.assertIsNone(D.downloaded(None, 'https://a/v.mp4'))

    def test_submit_validates_url(self):
        with self.assertRaises(ValueError):
            D.submit_pitch({'base_url': 'ftp://x/vsl.mp4'})


if __name__ == '__main__':
    unittest.main()
