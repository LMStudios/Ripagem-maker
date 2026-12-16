import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from plataforma import light_leaks as LL, trocas as T, visuais as V


class PlacementTests(unittest.TestCase):
    def test_touching_takes_form_one_block(self):
        self.assertEqual(LL.blocks([(100, 200), (200, 260), (262, 300), (500, 600)], 25), [(100, 300), (500, 600)])

    def test_each_block_gets_a_leak_at_the_start_and_at_the_end(self):
        spots = LL.placements([(100, 300), (500, 600)], 1000, 25)
        self.assertEqual([(a, b, m) for a, b, m in spots], [(90, 110, 'entrada'), (290, 310, 'saida'), (490, 510, 'entrada'), (590, 610, 'saida')])

    def test_close_leaks_keep_only_the_first_and_edges_are_skipped(self):
        spots = LL.placements([(0, 100), (110, 200), (900, 1000)], 1000, 25)
        self.assertEqual([m for _, _, m in spots], ['saida', 'saida', 'entrada'])
        self.assertEqual([a for a, _, _ in spots], [90, 190, 890])

    def test_layout_follows_the_closed_timeline_like_the_takes(self):
        changes = [{'a': 200, 'b': 250, 'start': 200, 'end': 250, 'extra': 0, 'row': {'id': 'r'}, 'price_start_frame': 0}]
        overlays = [{'start': 300, 'end': 400}]
        info = {'video': True, 'fps': 25, 'width': 160, 'height': 90}
        with patch.object(LL.FC, 'windows', return_value=[(190, 200)]), patch.object(LL, 'sources', return_value=[Path('a.mov'), Path('b.mov')]), \
                patch.object(T, 'source', return_value=Path('source.mp4')):
            pieces = LL.layout(None, Path('.'), overlays, changes, 1000, info)
        self.assertEqual([(p['start'], p['end'], p['momento']) for p in pieces], [(290, 310, 'entrada'), (390, 410, 'saida')])
        self.assertNotEqual(pieces[0]['path'], pieces[1]['path'])
        self.assertTrue(all(p['light_leak'] for p in pieces))

    def test_no_takes_no_leaks(self):
        self.assertEqual(LL.layout(None, Path('.'), [], [], 100, {'video': True, 'fps': 25, 'width': 160, 'height': 90}), [])


class FolderTests(unittest.TestCase):
    def test_team_leak_folder_is_found_and_left_out_of_the_takes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'Takes' / 'Origami'
            (root / '3 potes').mkdir(parents=True)
            (root / '3 potes' / 'take.mp4').write_bytes(b'x')
            (Path(folder) / 'Takes' / 'Light Leaks').mkdir()
            (Path(folder) / 'Takes' / 'Light Leaks' / 'leak 01.mov').write_bytes(b'x')
            (root / 'Transições').mkdir()
            (root / 'Transições' / 'flash.mp4').write_bytes(b'x')
            names = sorted(p.name for p in LL.custom_files(root))
            self.assertEqual(names, ['flash.mp4', 'leak 01.mov'])
            self.assertEqual([Path(p).name for p, *_ in V.inventory(root)], ['take.mp4'])
        for name in ('light leaks', 'Light_Leak', 'LEAKS', 'transicoes', 'Transitions'):
            self.assertTrue(LL.is_leak_folder(name), name)
        self.assertFalse(LL.is_leak_folder('3 potes'))


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'precisa do FFmpeg')
class RenderTests(unittest.TestCase):
    def run_ffmpeg(self, job, cmd, **kwargs):
        subprocess.run(cmd, check=True)

    def probe(self, file):
        text = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v', '-show_entries',
                               'stream=nb_read_frames,width,height,pix_fmt', '-of', 'default=nw=1', str(file)],
                              capture_output=True, text=True).stdout
        return dict(line.split('=', 1) for line in text.split())

    def test_builtin_and_team_leaks_have_transparency_and_exact_frames(self):
        info = {'video': True, 'fps': 25, 'width': 160, 'height': 90}
        with tempfile.TemporaryDirectory() as folder, patch.object(LL.M, 'WS', Path(folder)), patch.object(LL.M, 'FFMPEG', 'ffmpeg'), \
                patch.object(LL.M, 'run_proc', side_effect=self.run_ffmpeg):
            leak = LL.builtin(None, info, 1)
            meta = self.probe(leak)
            self.assertEqual((meta['width'], meta['height'], meta['nb_read_frames']), ('160', '90', '20'))
            self.assertTrue(meta['pix_fmt'].startswith('yuva'))
            self.assertEqual(LL.builtin(None, info, 1), leak, 'reaproveita o modelo gerado')
            source = Path(folder) / 'leak.mp4'
            subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:d=2:r=25', '-pix_fmt', 'yuv420p', str(source)], check=True)
            with patch.object(T, 'probe', return_value={'duration': 2}):
                converted = LL.custom(None, Path(folder), source, info)
            meta = self.probe(converted)
            self.assertTrue(meta['pix_fmt'].startswith('yuva'))
            self.assertEqual((meta['width'], meta['nb_read_frames']), ('160', '20'))


if __name__ == '__main__':
    unittest.main()
