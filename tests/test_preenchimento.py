import random
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from plataforma import montagem as MT, takes_completos as C, trocas as T, visuais as V


def change(rid, a, b, extra, offset=0):
    """Troca no formato de montagem.edits: a..b no original, start..end na sequência final."""
    return {'a': a, 'b': b, 'start': a + offset, 'end': b + offset + extra, 'extra': extra, 'row': {'id': rid}}


class ZoomFilterTests(unittest.TestCase):
    def test_zoom_in_grows_and_zoom_out_shrinks_within_ten_percent(self):
        info = {'width': 1920, 'height': 1080, 'fps': 30}
        zin = MT.zoom_filter(31, info, 'in')
        zout = MT.zoom_filter(31, info, 'out')
        self.assertIn("z='1+0.1*on/30'", zin)
        self.assertIn("z='1.1-0.1*on/30'", zout)
        self.assertIn('s=1920x1080', zin)
        self.assertIn('scale=3840:2160', zin)

    def test_first_move_is_drawn_per_project_and_holds_alternate(self):
        self.assertIn(MT.first_move('a.mp4'), MT.MOVES)
        self.assertEqual(MT.first_move('a.mp4'), MT.first_move('a.mp4'))
        moves = []

        def hold(job, out, path, frame, length, info, movement='in'):
            moves.append(movement)
            return Path('hold-' + movement + '.mp4')
        changes = [change('r1', 10, 20, 5), change('r2', 40, 50, 5, 5), change('r3', 70, 80, 5, 10)]
        with patch.object(MT, 'edits', return_value=changes), patch.object(MT, 'hold', side_effect=hold), \
                patch.object(T, 'source', return_value=Path('source.mp4')):
            layout = MT.parts(None, Path('.'), [], [], {'fps': 25, 'duration': 10, 'video': True})
        self.assertEqual(len(moves), 3)
        self.assertNotEqual(moves[0], moves[1])
        self.assertNotEqual(moves[1], moves[2])
        self.assertEqual([p['movimento'] for p in layout['video'] if 'movimento' in p], moves)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'precisa do FFmpeg')
    def test_motion_clip_has_exact_frames(self):
        with tempfile.TemporaryDirectory() as folder:
            still = Path(folder) / 'still.png'
            subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:d=1', '-frames:v', '1', str(still)], check=True)
            target = Path(folder) / 'zoom.mp4'
            info = {'width': 320, 'height': 180, 'fps': 25}
            with patch.object(MT.M, 'FFMPEG', 'ffmpeg'), patch.object(MT.M, 'run_proc', side_effect=lambda job, cmd, **k: subprocess.run(cmd, check=True)):
                MT.motion_clip(None, still, target, 12, info, 'out')
            frames = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-select_streams', 'v', '-show_entries',
                                     'stream=nb_read_frames,width,height', '-of', 'csv=p=0', str(target)], capture_output=True, text=True).stdout.strip()
            self.assertEqual(frames, '320,180,12')


class FillGapTests(unittest.TestCase):
    def fill(self, changes, segments=(), assets=None, first_frame=0, avatars=None):
        state = {'assets': assets if assets is not None else [
            {'id': 'img1', 'kind': 'imagem', 'categoria': 'potes', 'kit': 3, 'duration': 0},
            {'id': 'img2', 'kind': 'imagem', 'categoria': 'produto', 'kit': None, 'duration': 0},
            {'id': 'seta', 'kind': 'imagem', 'categoria': 'seta', 'kit': None, 'duration': 0},
            {'id': 'vid', 'kind': 'video', 'uso': 'produto', 'kit': 3, 'duration': 8}], 'modo_takes': 'inteiro'}
        with patch.object(T, 'source', return_value=Path('source.mp4')), \
                patch('plataforma.avatares.approved_takes', return_value=avatars or {}):
            return C.fill_gaps(Path('.'), state, {'itens': []}, changes, [], first_frame, list(segments), 25, random.Random(1))

    def test_extra_time_after_the_presentation_gets_a_product_image_with_zoom(self):
        result = self.fill([change('r1', 100, 150, 20), change('r2', 300, 350, 30, 20)])
        self.assertEqual([(s['start_frame'], s['end_frame']) for s in result], [(150, 170), (370, 400)])
        self.assertTrue(all(s['preenchimento'] and s['asset'] in ('img1', 'img2') for s in result))
        self.assertNotEqual(result[0]['asset'], result[1]['asset'])
        self.assertNotEqual(result[0]['movimento'], result[1]['movimento'])
        self.assertEqual([s['troca'] for s in result], ['r1', 'r2'])

    def test_before_the_presentation_and_under_takes_nothing_is_added(self):
        self.assertEqual(self.fill([change('r1', 100, 150, 20)], first_frame=200), [])
        take = {'start_frame': 140, 'end_frame': 175, 'asset': 'vid'}
        self.assertEqual(self.fill([change('r1', 100, 150, 20)], segments=[take]), [])
        partly = self.fill([change('r1', 100, 150, 20)], segments=[{'start_frame': 140, 'end_frame': 160, 'asset': 'vid'}])
        self.assertEqual([(s['start_frame'], s['end_frame']) for s in partly], [(160, 170)])

    def test_tiny_slivers_avatars_and_no_material_are_skipped(self):
        self.assertEqual(self.fill([change('r1', 100, 150, 3)]), [])
        self.assertEqual(self.fill([change('r1', 100, 150, 20)], avatars={'r1': Path('a.mp4')}), [])
        self.assertEqual(self.fill([change('r1', 100, 150, 20)], assets=[]), [])

    def test_without_images_a_frame_of_a_product_video_is_used(self):
        result = self.fill([change('r1', 100, 150, 20)], assets=[{'id': 'vid', 'kind': 'video', 'uso': 'produto', 'kit': 3, 'duration': 8}])
        self.assertEqual(result[0]['asset'], 'vid')
        self.assertEqual(result[0]['quadro_s'], 4.0)

    def test_schedule_keeps_segments_in_order_with_fills(self):
        rows = [{'id': 'm', 'start': 0, 'end': 2000, 'kit': 3, 'selected': True}]
        state = {'assets': [{'id': 'v1', 'kit': 3, 'kind': 'video', 'uso': 'produto', 'duration': 2},
                            {'id': 'v2', 'kit': 3, 'kind': 'video', 'uso': 'produto', 'duration': 2},
                            {'id': 'img', 'kind': 'imagem', 'categoria': 'produto', 'kit': None, 'duration': 0}],
                 'modo_takes': 'inteiro', 'segments': [], 'issues': []}
        with tempfile.TemporaryDirectory() as directory, patch('plataforma.workflow.require_takes'), \
                patch.object(T, 'source', return_value=Path(directory) / 'source.mp4'), \
                patch.object(T, 'probe', return_value={'fps': 25, 'duration': 50}), patch.object(T, 'load', return_value={'itens': []}), \
                patch.object(C.MT, 'edits', return_value=[change('r9', 500, 550, 25)]), patch.object(V, 'covered_mentions', return_value=rows), \
                patch.object(V, 'first_product_mention', return_value=0), patch.object(V, 'write'):
            result = C.schedule(Path(directory), state, seed=1)
        starts = [s['start_frame'] for s in result['segments']]
        self.assertEqual(starts, sorted(starts))
        self.assertEqual([s['asset'] for s in result['segments'] if s.get('preenchimento')], ['img'])


if __name__ == '__main__':
    unittest.main()
