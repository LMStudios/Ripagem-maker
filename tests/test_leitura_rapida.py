"""Busca visual mais rápida sem mudar o resultado: paralelismo, leitura adiantada e placa de vídeo."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from plataforma import acelerador_ocr as AC, deteccao_visual as D, leitura_previa as PRE, ml_core as M, recursos_leitura as RL, trocas as T

HAS_OCR = importlib.util.find_spec('rapidocr') is not None


class FakeJob:
    def __init__(self, background=False):
        self.cancel, self.pct, self.step, self.progress = False, 0.0, '', None
        self.params = {'automatico': background}


class RunManyTests(unittest.TestCase):
    def test_progress_from_all_processes(self):
        job = FakeJob()
        commands = [[sys.executable, '-c', f'print("UNIDADE {i}a"); print("UNIDADE {i}b")'] for i in range(3)]
        self.assertEqual(RL.run_many(job, commands, 6, 'UNIDADE ', 'Lendo', 'Leitura', (0, 1), poll=.05), 6)

    def test_failure_stops_the_others_and_reports_the_error(self):
        job = FakeJob()
        slow = [sys.executable, '-c', 'import time; time.sleep(30)']
        broken = [sys.executable, '-c', 'import sys; print("falhou de verdade", file=sys.stderr); sys.exit(3)']
        started = time.monotonic()
        with self.assertRaisesRegex(RuntimeError, 'falhou de verdade'):
            RL.run_many(job, [slow, broken], 2, 'UNIDADE ', 'Lendo', 'Leitura', (0, 1), poll=.05)
        self.assertLess(time.monotonic() - started, 15)

    def test_cancel_kills_processes(self):
        job = FakeJob()
        job.cancel = True
        with self.assertRaises(M.Cancelled):
            RL.run_many(job, [[sys.executable, '-c', 'import time; time.sleep(30)']], 1, 'X', 'L', 'P', (0, 1), poll=.05)

    def test_background_processes_get_lower_priority(self):
        flags = RL.creationflags(True)
        self.assertEqual(flags & getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0), getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
        if hasattr(os, 'getpriority'):
            proc = RL.spawn([sys.executable, '-c', 'import time; time.sleep(2)'], background=True)
            try:
                self.assertGreaterEqual(os.getpriority(os.PRIO_PROCESS, proc.pid), 10)
            finally:
                proc.kill(); proc.wait(); proc.stdout.close(); proc.stderr.close()

    def test_memory_limits_processes(self):
        with patch.object(RL.sys, 'platform', 'linux'), patch.object(RL.os, 'cpu_count', return_value=16), \
             patch.object(AC, 'active', return_value=None):
            with patch.object(RL, 'available_mb', return_value=2500):
                self.assertEqual(RL.budget(20)[0], 1)
            with patch.object(RL, 'available_mb', return_value=4200):
                self.assertEqual(RL.budget(20), (3, 5))
            with patch.object(RL, 'available_mb', return_value=64000):
                self.assertEqual(RL.budget(20), (4, 4))
                self.assertEqual(RL.budget(3), (3, 5))

    def test_accelerator_limits_processes(self):
        with patch.object(RL.sys, 'platform', 'darwin'), patch.object(RL.os, 'cpu_count', return_value=16), \
             patch.object(RL, 'available_mb', return_value=None), patch.object(AC, 'active', return_value='coreml'):
            self.assertEqual(RL.budget(20), (2, 8))


class LimitsSplitTests(unittest.TestCase):
    def test_every_chunk_gets_the_editor_references_when_any_group_needs_them(self):
        from plataforma import referencias_visuais as RV
        requests = []

        def fake(job, commands, total, *args):
            for command in commands:
                requests.append(json.loads(Path(command[command.index('--limites') + 1]).read_text()))
        raw = lambda a, b, **extra: {'inicio_ms': a, 'fim_ms': b, 'primeiro_s': a / 1000, 'ultimo_s': b / 1000, 'ancora_s': a / 1000,
                                     'caixa': [.5, .5, .2, .2], 'referencia_visual': False, 'evidencias': ['nome_lido'], 'referencias': [],
                                     'local': 'imagem', 'leituras': 2, 'legenda_ms': [], 'nota': 1, 'texto': 'x', 'ocr_confianca': 1} | extra
        raws = [raw(1000, 2000, caixa=None), raw(5000, 6000), raw(9000, 9500)]
        with tempfile.TemporaryDirectory() as temp, patch.object(D, 'source_key', return_value='k'), \
             patch.object(D.T, 'source', return_value=Path(temp) / '_fonte.mp4'), patch.object(RV, 'request_items', return_value=[{'id': 'r1'}]), \
             patch.object(RV, 'signature', return_value='s'), patch.object(RL, 'budget', return_value=(3, 1)), patch.object(D, '_run_tracked', side_effect=fake):
            D.refine_limits(FakeJob(), Path(temp), raws, {'width': 960, 'height': 540, 'fps': 25}, ['nome'], [])
            self.assertEqual(sorted(p.name for p in (D.folder(Path(temp)) / 'limites').iterdir()), [])
        self.assertEqual(len(requests), 3)
        self.assertTrue(all(r['referencias'] == [{'id': 'r1'}] for r in requests))


class AcceleratorTests(unittest.TestCase):
    def test_only_enabled_when_used_identical_and_faster(self):
        good = {'disponivel': True, 'igual': True, 'cpu_s': 1.0, 'acelerado_s': .4}
        self.assertEqual(AC.verdict(good), '')
        self.assertIn('não está disponível', AC.verdict(good | {'disponivel': False}))
        self.assertIn('diferente', AC.verdict(good | {'igual': False, 'diferencas': ['texto']}))
        self.assertIn('mais rápida', AC.verdict(good | {'acelerado_s': .9}))

    def test_args_follow_the_saved_and_verified_choice(self):
        with patch.object(AC, 'kind', return_value='dml'):
            with patch.object(AC, 'settings', return_value={'ativo': True, 'tipo': 'dml'}):
                self.assertEqual(AC.args(), ['--acelerador', 'dml'])
            with patch.object(AC, 'settings', return_value={'ativo': True, 'tipo': 'coreml'}):
                self.assertEqual(AC.args(), [])  # verificado em outro sistema: não vale aqui
            with patch.object(AC, 'settings', return_value={}):
                self.assertEqual(AC.args(), [])

    def test_failed_check_keeps_cpu(self):
        saved = {}
        with patch.object(AC, 'kind', return_value='coreml'), patch.object(AC, '_save', side_effect=saved.update), \
             patch.object(AC, 'settings', side_effect=lambda: dict(saved)), \
             patch.object(AC, 'check', return_value={'disponivel': True, 'igual': False, 'diferencas': ['posição'], 'cpu_s': 1, 'acelerado_s': .3}):
            state = AC.enable(True)
        self.assertFalse(state['ativo'])
        self.assertIn('diferente', saved['verificacao']['motivo'])

    def test_worker_engine_parameters(self):
        sys.path.insert(0, str(Path(M.BASE)))
        import ocr_worker as W
        self.assertTrue(W.engine_params(2, 'dml')['EngineConfig.onnxruntime.use_dml'])
        self.assertTrue(W.engine_params(2, 'coreml')['EngineConfig.onnxruntime.use_coreml'])
        self.assertNotIn('EngineConfig.onnxruntime.use_dml', W.engine_params(2))

    @unittest.skipUnless(HAS_OCR, 'rapidocr indisponível neste Python')
    def test_self_check_reports_cpu_fallback(self):
        done = subprocess.run([sys.executable, str(M.BASE / 'ocr_worker.py'), 'verificar-acelerador', '--acelerador',
                               'coreml' if sys.platform != 'darwin' else 'dml', '--threads', '2'],
                              capture_output=True, text=True, timeout=600)
        result = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertFalse(result['disponivel'])
        self.assertTrue(result['igual'])
        self.assertTrue(AC.verdict(result))


class OrderTests(unittest.TestCase):
    def test_reads_from_the_middle_to_the_end_first(self):
        units = D.units(0, 600)
        self.assertEqual(PRE.order(units, 600), [180.0, 240.0, 300.0, 360.0, 420.0, 480.0, 540.0, 120.0, 60.0, 0.0])

    def test_not_started_without_visual_search(self):
        self.assertIsNone(PRE.start('x.mp4', None))
        self.assertIsNone(PRE.start('x.mp4', {'otimizacao': True}))
        self.assertIsNone(PRE.start('x.mp4', {'product': 'X', 'auto_visual': False}))


def make_video(path, seconds=8):
    subprocess.run([M.FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', f'testsrc2=size=640x360:rate=25:duration={seconds}',
                    '-f', 'lavfi', '-i', f'sine=frequency=220:duration={seconds}', '-t', str(seconds), '-c:v', 'libx264',
                    '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(path)], check=True)


@unittest.skipUnless(HAS_OCR, 'rapidocr indisponível neste Python')
class PreReadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.upload = self.root / 'upload.mp4'
        make_video(self.upload)
        self.out = self.root / 'projeto'
        self.out.mkdir()

    def tearDown(self): self.temp.cleanup()

    def wait(self, pre):
        pre.thread.join(240)
        self.assertFalse(pre.thread.is_alive())
        self.assertIsNone(pre.error)

    def test_read_units_move_to_the_project_and_are_reused(self):
        pre = PRE.start(self.upload, {'product': 'Golden Brain'})
        self.wait(pre)
        self.assertEqual(pre.read_units(), 1)
        shutil.move(str(self.upload), str(self.out / '_fonte.mp4'))
        self.assertEqual(pre.adopt(self.out), 1)
        self.assertFalse(pre.staging.exists())
        self.assertTrue(D.unit_file(D.cache(self.out), 0.0).is_file())
        self.assertEqual(D.view(self.out)['leitura_adiantada_min'], 1)

    def test_timestamp_precision_lost_on_another_disk_still_reuses(self):
        pre = PRE.start(self.upload, {'product': 'Golden Brain'})
        self.wait(pre)
        target = self.out / '_fonte.mp4'
        shutil.move(str(self.upload), str(target))
        mtime = target.stat().st_mtime_ns
        os.utime(target, ns=(mtime, mtime - mtime % 2_000_000_000))  # FAT32: 2 s
        self.assertEqual(pre.adopt(self.out), 1)
        self.assertTrue(D.unit_file(D.cache(self.out), 0.0).is_file())

    def test_waits_while_a_visual_search_runs(self):
        busy = [True]
        with patch.object(PRE, 'visual_busy', side_effect=lambda: busy[0]):
            pre = PRE.start(self.upload, {'product': 'Golden Brain'})
            time.sleep(3)
            self.assertEqual(pre.read_units(), 0)
            busy[0] = False
            self.wait(pre)
        self.assertEqual(pre.read_units(), 1)
        pre.discard()

    def test_different_video_discards_the_reading(self):
        pre = PRE.start(self.upload, {'product': 'Golden Brain'})
        self.wait(pre)
        make_video(self.out / '_fonte.mp4', 9)
        self.assertEqual(pre.adopt(self.out), 0)
        self.assertFalse(pre.staging.exists())
        self.assertFalse(D.cache(self.out).exists() and any(D.cache(self.out).iterdir()))

    def test_stop_releases_the_video_quickly(self):
        long = self.root / 'longo.mp4'
        make_video(long, 150)
        pre = PRE.start(long, {'product': 'Golden Brain'})
        time.sleep(2)
        started = time.monotonic()
        self.assertTrue(pre.stop())
        self.assertLess(time.monotonic() - started, 10)
        shutil.move(str(long), str(self.out / '_fonte.mp4'))  # nada mais segura o arquivo
        pre.discard()
        self.assertFalse(pre.staging.exists())


@unittest.skipUnless(HAS_OCR, 'rapidocr indisponível neste Python')
class TranscriptionFlowTests(unittest.TestCase):
    def test_reading_during_transcription_lands_in_the_project(self):
        import app
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / 'out'
            out.mkdir()
            src = root / 'input.mp4'
            make_video(src, 70)
            jid = 'test-leitura-previa'
            app.JOBS[jid] = {'status': 'running'}
            staging = src.with_name(src.name + '.leitura')

            def fake_transcribe(jid, path, *args, keyterms=()):
                # A nuvem demora: enquanto isso, a leitura da imagem avança neste computador.
                deadline = time.monotonic() + 240
                while time.monotonic() < deadline and len(list(staging.glob('ocr_*/unidade_*.jsonl'))) < 2:
                    time.sleep(.5)
                # Tempos relativos ao trecho enviado (a segunda metade começa em 35 s).
                words = [{'text': 'Golden', 'start': 5500, 'end': 5800, 'speaker': 'A'}, {'text': 'Brain.', 'start': 5900, 'end': 6200, 'speaker': 'A'}]
                return {'words': words, 'utterances': [{'speaker': 'A', 'start': 5500, 'end': 6200, 'text': 'Golden Brain.', 'words': words}],
                        'text': 'Golden Brain.', 'language_code': 'en', 'audio_duration': 35}
            with patch.object(app.STORAGE, 'current', return_value=out), patch.object(app, 'transcribe', side_effect=fake_transcribe), \
                 patch.object(D, 'automatic', return_value={'situacao': 'teste'}):
                app.run_job(jid, src, 'VSL_TESTE.mp4', 'en', '', 0, 100, 0, {'product': 'Golden Brain', 'novo': 'New Product', 'cut': True}, True)
            state = app.JOBS.pop(jid)
            self.assertEqual(state['status'], 'done', state)
            project = out / state['folder']
            self.assertFalse(staging.exists())
            units = sorted(p.name for p in D.cache(project).glob('unidade_*.jsonl'))
            self.assertEqual(units, ['unidade_00000.000.jsonl', 'unidade_00060.000.jsonl'])
            self.assertEqual(D.view(project)['leitura_adiantada_min'], 2)
