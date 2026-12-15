"""Gerador único de XML do Premiere: peças comuns e uso por todas as exportações."""
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from plataforma import xmeml as X


class BuilderTests(unittest.TestCase):
    def test_rate_marks_ntsc_only_for_fractional_fps(self):
        root = ET.Element('x')
        self.assertEqual([X.rate(root, f).findtext('ntsc') for f in (30, 29.97, 23.976, 25)], ['FALSE', 'TRUE', 'TRUE', 'FALSE'])
        self.assertEqual(root.findall('rate')[1].findtext('timebase'), '30')

    def test_windows_drive_gets_localhost_host(self):
        self.assertEqual(X.premiere_file_uri('file:///C:/VSL/a.mp4'), 'file://localhost/C:/VSL/a.mp4')
        self.assertEqual(X.premiere_file_uri('file:///Users/a/b.mp4'), 'file:///Users/a/b.mp4')

    def test_media_file_declares_layout_and_only_requested_media(self):
        root = ET.Element('clip')
        f = X.media_file(root, 'f1', '/tmp/a b.wav', fps=30, duration=90, audio={'channels': 1, 'sample_rate': 44100})
        self.assertEqual([c.tag for c in f], ['name', 'pathurl', 'rate', 'duration', 'media'])
        self.assertIn('a%20b.wav', f.findtext('pathurl'))
        self.assertIsNone(f.find('media/video'))
        self.assertEqual((f.findtext('media/audio/layout'), f.findtext('media/audio/samplecharacteristics/samplerate')), ('mono', '44100'))
        six = X.media_file(root, 'f2', '/tmp/x.wav', fps=30, duration=1, audio={'channels': 6, 'sample_rate': None})
        self.assertIsNone(six.find('media/audio/layout'))
        self.assertEqual(six.findtext('media/audio/samplecharacteristics/samplerate'), '48000')

    def test_clip_sequence_marker_and_filters(self):
        root = ET.Element('xmeml', version='4')
        seq = X.sequence(root, 's', 30, 'Nome', 300)
        self.assertEqual([c.tag for c in seq], ['name', 'duration', 'rate'])
        video = X.video_format(ET.SubElement(seq, 'media'), 30, 1920, 1080)
        clip = X.clipitem(ET.SubElement(video, 'track'), 'c1', name='a.mp4', start=0, end=10, ins=5, outs=15, duration=100, fps=30, enabled=False)
        self.assertEqual([c.tag for c in clip], ['name', 'enabled', 'duration', 'start', 'end', 'in', 'out', 'rate'])
        self.assertEqual(clip.findtext('enabled'), 'FALSE')
        X.audio_level(clip, .125)
        X.motion_scale(clip, 150)
        self.assertEqual([p.findtext('value') for p in clip.iter('parameter')], ['0.125', '150'])
        m = X.marker(seq, 'TROCA', 3, 9, 'a → b')
        self.assertEqual([c.tag for c in m], ['name', 'comment', 'in', 'out'])
        self.assertEqual([c.tag for c in X.marker(seq, 'SEM', 1, 2)], ['name', 'in', 'out'])

    def test_generators_use_the_shared_builder(self):
        # Nenhuma exportação volta a montar rate, file, marker ou clipitem à mão.
        for name in ('trocas.py', 'ml_premiere.py', 'validacao.py'):
            code = (ROOT / 'plataforma' / name).read_text(encoding='utf-8')
            self.assertIn('xmeml as X', code, name)
            for tag in ('rate', 'file', 'marker', 'clipitem', 'link', 'sourcetrack'):
                self.assertNotRegex(code, re.compile(r"SubElement\([^)]*'" + tag + "'"), f'{name} cria <{tag}> sem o xmeml')


if __name__ == '__main__':
    unittest.main()
