"""O app não pode tomar o computador: modo leve, placa de vídeo do Mac e memória devolvida."""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from plataforma import acelerador_ocr as AC, armazenamento as S, asr_servico as ASR, ml_core as M, recursos_leitura as RL
from plataforma import sessao_leve as SL, trilha_continua as TC


def machine(system, cores, arch='x86_64', mode=RL.LIGHT, tight=False, free=None):
    stack = [patch.object(RL.sys, 'platform', system), patch.object(RL.os, 'cpu_count', return_value=cores), patch.object(SL.platform, 'machine', return_value=arch),
             patch.object(RL, 'mode', return_value=mode), patch.object(RL, 'tight_memory', return_value=tight),
             patch.object(RL, 'available_mb', return_value=free), patch.object(AC, 'active', return_value=None)]

    class All:
        def __enter__(self):
            for item in stack:
                item.start()

        def __exit__(self, *_):
            for item in reversed(stack):
                item.stop()
    return All()


class ModeTests(unittest.TestCase):
    def test_light_is_the_default_and_the_choice_is_saved(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(S, 'CONFIG', Path(tmp) / 'ajustes.json'):
            self.assertEqual(RL.mode(), 'leve')
            S.write_config({'pasta_principal': '/x', 'anteriores': []})
            RL.set_mode('rapido')
            self.assertEqual((RL.mode(), S.read()['pasta_principal']), ('rapido', '/x'))
            with self.assertRaises(ValueError):
                RL.set_mode('turbo')
            self.assertEqual(RL.mode(), 'rapido')

    def test_light_mode_never_takes_more_than_half_of_the_cores(self):
        for system in ('win32', 'linux', 'darwin'):
            for cores in (1, 2, 4, 8, 10, 16, 32):
                for tasks in (1, 3, 60):
                    with machine(system, cores):
                        processes, threads = RL.budget(tasks)
                        self.assertLessEqual(processes * threads, max(1, cores // 2), (system, cores, tasks))

    def test_apple_chip_uses_one_process_and_the_fast_mode_two(self):
        with machine('darwin', 10, 'arm64'):
            self.assertEqual(RL.budget(60), (1, 2))
        with machine('darwin', 10, 'arm64', mode=RL.FAST):
            self.assertEqual(RL.budget(60), (2, 2))

    def test_mac_out_of_memory_uses_one_process_even_in_the_fast_mode(self):
        with machine('darwin', 10, 'arm64', mode=RL.FAST, tight=True):
            self.assertEqual(RL.budget(60)[0], 1)

    def test_every_heavy_process_gives_way_in_the_light_mode(self):
        for mode, expected in ((RL.LIGHT, True), (RL.FAST, False)):
            with patch.object(RL, 'mode', return_value=mode):
                self.assertEqual(RL.quieter(), expected)
                self.assertTrue(RL.quieter(background=True))

    @unittest.skipUnless(hasattr(os, 'getpriority'), 'prioridade do Unix')
    def test_run_proc_lowers_the_priority_only_in_the_light_mode(self):
        ask = [sys.executable, '-c', 'import os, time; time.sleep(.3); print(os.getpriority(os.PRIO_PROCESS, 0))']
        base = os.getpriority(os.PRIO_PROCESS, 0)
        for mode, expected in ((RL.LIGHT, max(10, base)), (RL.FAST, base)):
            seen = []
            with patch.object(RL, 'mode', return_value=mode):
                M.run_proc(SimpleNamespace(cancel=False, log=[]), ask, seen.append)
            self.assertEqual(int(seen[0]), expected)

    def test_transcriber_returns_its_memory_sooner_in_the_light_mode(self):
        with patch.object(RL, 'mode', return_value=RL.LIGHT):
            self.assertEqual(ASR._idle_limit(), ASR.IDLE_LIGHT_S)
        with patch.object(RL, 'mode', return_value=RL.FAST):
            self.assertEqual(ASR._idle_limit(), ASR.IDLE_S)


class FfmpegTests(unittest.TestCase):
    COMMAND = ['ffmpeg', '-y', '-i', 'a.mp4', '-i', 'b.wav', '-c:v', 'libx264', 'c.mp4']

    def test_inputs_and_output_are_limited(self):
        with machine('linux', 8):
            limited = RL.ffmpeg_limits(self.COMMAND)
        self.assertEqual(limited.count('-threads'), 3)
        self.assertEqual(limited[-3:], ['-threads', '4', 'c.mp4'])
        self.assertEqual([limited[i - 2:i] for i, item in enumerate(limited) if item == '-i'], [['-threads', '4']] * 2)

    def test_fast_mode_and_explicit_threads_stay_as_they_are(self):
        with machine('linux', 8, mode=RL.FAST):
            self.assertEqual(RL.ffmpeg_limits(self.COMMAND), self.COMMAND)
        with machine('linux', 8):
            explicit = ['ffmpeg', '-threads', '1', *self.COMMAND[1:]]
            self.assertEqual(RL.ffmpeg_limits(explicit), explicit)

    def test_limited_commands_still_run(self):
        if not M.FFMPEG or not Path(M.FFMPEG).exists():
            self.skipTest('ffmpeg ausente')
        with tempfile.TemporaryDirectory() as tmp, patch.object(RL, 'mode', return_value=RL.LIGHT):
            job, first, copy = SimpleNamespace(cancel=False, log=[]), str(Path(tmp) / 'a.mp4'), str(Path(tmp) / 'b.mp4')
            M.run_proc(job, [M.FFMPEG, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=s=64x64:d=0.4', '-f', 'lavfi', '-i', 'sine=d=0.4',
                             '-filter_complex', '[0:v]scale=32:32[v]', '-map', '[v]', '-map', '1:a', '-c:v', 'libx264', '-c:a', 'aac', first])
            M.run_proc(job, [M.FFMPEG, '-y', '-v', 'error', '-i', first, '-c', 'copy', copy])
            M.run_proc(job, [M.FFMPEG, '-v', 'error', '-i', copy, '-af', 'volumedetect', '-f', 'null', '-'])
            self.assertGreater(Path(copy).stat().st_size, 500)


class Fake:
    """Sessão de mentira: devolve a entrada somada a `shift` e conta as chamadas."""
    def __init__(self, shift=0.0, error=None):
        self.shift, self.error, self.calls = shift, error, 0

    def get_inputs(self):
        return [SimpleNamespace(name='x', shape=['n', 3])]

    def run(self, outputs, feeds, *extra):
        self.calls += 1
        if self.error:
            raise RuntimeError(self.error)
        return [feeds['x'] + self.shift]


class SessionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.model = Path(tmp.name) / 'modelo.onnx'
        self.model.write_bytes(b'modelo')
        for item in (patch.object(SL, 'CACHE', Path(tmp.name) / 'cache'), patch('sys.stderr', io.StringIO())):
            item.start()
            self.addCleanup(item.stop)
        SL.CACHE.mkdir()
        self.x = {'x': np.ones((2, 3), np.float32)}

    def session(self, gpu, **options):
        # measured=False: o caminho do Mac, também quando os testes rodam no Windows.
        self.cpu, self.opened = Fake(), []
        return SL.Session(self.cpu, self.model, opener=lambda path, shape: self.opened.append(shape) or gpu, measured=False, **options)

    def test_only_repeated_sizes_go_to_the_gpu_and_the_first_ones_are_checked(self):
        gpu = Fake()
        session = self.session(gpu)
        for width in range(4, 9):
            session.run(None, {'x': np.ones((width, 3), np.float32)})
        self.assertEqual((self.opened, gpu.calls), ([], 0))
        before = self.cpu.calls
        for _ in range(10):
            session.run(None, self.x)
        self.assertEqual(self.opened, [(2, 3)])
        self.assertEqual((gpu.calls, self.cpu.calls - before), (8, 2 + SL.CHECKS))

    def test_an_approved_size_skips_the_check_next_time(self):
        first = self.session(Fake())
        for _ in range(6):
            first.run(None, self.x)
        gpu = Fake()
        again = self.session(gpu)
        again.run(None, self.x)
        self.assertEqual((gpu.calls, self.cpu.calls), (1, 0))
        self.model.write_bytes(b'outro modelo')
        self.session(Fake()).run(None, self.x)
        self.assertEqual(self.cpu.calls, 1)

    def test_a_different_answer_or_a_failure_goes_back_to_the_cpu(self):
        for gpu in (Fake(shift=.5), Fake(shift=float('nan')), Fake(error='sem memória na placa')):
            session = self.session(gpu)
            for _ in range(6):
                np.testing.assert_array_equal(session.run(None, self.x)[0], self.x['x'])
            self.assertTrue(session.off)
            self.assertEqual(gpu.calls, 1)
            self.assertEqual(list(SL.CACHE.glob('conferido-*')), [])

    def test_a_gpu_that_does_not_open_is_not_tried_again(self):
        tries = []

        def opener(path, shape):
            tries.append(shape)
            raise RuntimeError('Failed to create MLModel')
        session = SL.Session(Fake(), self.model, opener=opener, measured=False)
        for _ in range(8):
            session.run(None, self.x)
        self.assertEqual(len(tries), 1)
        self.assertIn('MLModel', session.off)

    def test_compiled_models_do_not_pile_up(self):
        for index in range(SL.KEEP + 4):
            folder = SL._folder(self.model, (1, 3, index, 960))
            folder.mkdir()
            os.utime(folder, (index + 1, index + 1))
        current = SL._folder(self.model, (1, 3, 0, 960))
        SL._prune(current)
        left = {d.name for d in SL.CACHE.iterdir()}
        self.assertEqual(len(left), SL.KEEP)
        self.assertIn(current.name, left)


class WindowsSessionTests(unittest.TestCase):
    """No Windows a placa entra pela medição. Aqui o tempo e a placa são de mentira: falta provar num PC de verdade."""
    setUp = SessionTests.setUp

    def session(self, gpu, gpu_s=.1, cpu_s=1.0, **options):
        self.cpu, self.opened, clock = Fake(), [], [0.0]
        for fake, spent in ((self.cpu, cpu_s), (gpu, gpu_s)):
            if not hasattr(fake, 'timed'):
                original = fake.run
                fake.run = lambda o, f, *e, run=original, s=spent: (clock.__setitem__(0, clock[0] + s), run(o, f, *e))[1]
                fake.timed = True
        mock = patch.object(SL.time, 'perf_counter', side_effect=lambda: clock[0])
        mock.start()
        self.addCleanup(mock.stop)
        return SL.Session(self.cpu, self.model, opener=lambda path, shape: self.opened.append(shape) or gpu, measured=True, **options)

    def read(self, session, times=8):
        for _ in range(times):
            np.testing.assert_array_equal(session.run(None, self.x)[0], self.x['x'])

    def test_a_fast_card_stays_and_the_measure_is_remembered(self):
        session = self.session(Fake())
        self.assertFalse(session.whole, 'antes de medir, continua lendo só o recorte')
        self.read(session)
        self.assertEqual((session.off, session.whole, self.cpu.calls), ('', True, 2 + SL.WARM_CHECKS))
        self.assertEqual(SL.situation(), {'placa': True, 'vezes': 10.0})
        self.assertEqual(list(SL.CACHE.glob('tentando-*')), [])
        again = self.session(Fake())
        self.read(again, 1)
        self.assertEqual((self.cpu.calls, again.whole), (0, True))

    def test_a_card_that_only_helps_a_little_leaves_the_partial_reading_alone(self):
        session = self.session(Fake(), gpu_s=.4)
        self.read(session)
        self.assertEqual((session.off, session.whole), ('', False))

    def test_a_slow_card_is_refused_and_not_measured_again_for_a_week(self):
        session = self.session(Fake(), gpu_s=.8)
        self.read(session)
        self.assertIn('80%', session.off)
        self.assertEqual(SL.situation()['placa'], False)
        again = self.session(Fake(), gpu_s=.8)
        self.read(again)
        self.assertEqual((self.opened, again.off), ([], session.off))
        [mark] = SL.CACHE.glob('recusado-*')
        old = mark.stat().st_mtime - (SL.BAD_DAYS + 1) * 86400
        os.utime(mark, (old, old))
        self.read(self.session(Fake()))
        self.assertEqual(self.opened, [(2, 3)], 'driver novo ganha outra chance')

    def test_wrong_answer_or_failure_is_refused(self):
        for gpu in (Fake(shift=.5), Fake(error='device removed')):
            session = self.session(gpu)
            self.read(session)
            self.assertTrue(session.off)
            [mark] = SL.CACHE.glob('recusado-*')
            mark.unlink()

    def test_a_card_that_kills_the_process_is_left_alone_on_the_retry(self):
        def dies(path, shape):
            raise SystemExit('driver')
        session = self.session(Fake())
        session._opener = dies
        with self.assertRaises(SystemExit):
            self.read(session)
        self.assertTrue(SL.died())
        self.assertFalse(SL.died(), 'só uma nova tentativa')
        after = self.session(Fake())
        self.read(after)
        self.assertEqual(self.opened, [])
        self.assertIn('fechou', after.off)

    def test_the_reading_runs_again_on_the_processor_after_a_crash(self):
        calls = []

        def run(job, commands, *args, **options):
            calls.append(commands)
            if len(calls) == 1:
                (SL.CACHE / 'tentando-abc-1').touch()
                raise RuntimeError('a leitura fechou')
            return 3
        with patch.object(RL, '_run_many', side_effect=run):
            self.assertEqual(RL.run_many(None, ['x'], 3), 3)
            self.assertEqual(len(calls), 2)
        with patch.object(RL, '_run_many', side_effect=RuntimeError('vídeo ruim')) as failed, self.assertRaises(RuntimeError):
            RL.run_many(None, ['x'], 3)
        self.assertEqual(failed.call_count, 1)

    def test_turning_it_off_in_settings_reaches_the_reader(self):
        from plataforma import acelerador_ocr as AC
        for value, expected in (({}, []), ({'ativo': False, 'verificacao': {'motivo': 'Não ficou mais rápida.'}}, []),
                                ({'ativo': False, 'verificacao': {'motivo': ''}}, ['--acelerador', 'cpu']),
                                ({'ativo': False, 'desligado': True, 'verificacao': {'motivo': 'x'}}, ['--acelerador', 'cpu']), ({'ativo': True, 'tipo': 'dml'}, ['--acelerador', 'dml'])):
            with self.subTest(value=value), patch.object(AC.sys, 'platform', 'win32'), patch.object(AC, 'settings', return_value=value):
                self.assertEqual(AC.args(2), expected)


class MusicProcessTests(unittest.TestCase):
    """O separador roda fora do app. Aqui um processo pequeno faz o papel do modelo."""
    WORKER = ("import sys, os; sys.path.insert(0, {root!r}); from plataforma import trilha_continua as TC, trilha_worker as W;"
              "TC.separate = lambda mix: (print('aviso da biblioteca'), {action})[1]; W.main()")

    def use(self, action):
        code = self.WORKER.format(root=str(Path(M.BASE).parent), action=action)
        real = subprocess.Popen
        item = patch.object(subprocess, 'Popen', side_effect=lambda cmd, **options: real([sys.executable, '-c', code], **options))
        self.opened = item.start()
        self.addCleanup(item.stop)

    def test_the_audio_survives_the_trip_and_the_process_closes(self):
        self.use('mix * 2')
        apart, mix = TC.Apart(), np.random.default_rng(1).normal(size=(2, 5000)).astype(np.float32)
        for _ in range(2):
            np.testing.assert_array_equal(apart(mix), mix * 2)
        self.assertEqual(self.opened.call_count, 1)
        proc = apart._proc
        apart.close()
        self.assertIsNotNone(proc.poll())

    def test_a_crash_is_retried_without_the_gpu(self):
        self.use("mix if os.environ.get('RIPAGEM_SEM_PLACA') == '1' else os._exit(9)")
        apart, mix = TC.Apart(), np.ones((2, 100), np.float32)
        self.addCleanup(apart.close)
        with patch.dict(os.environ):
            os.environ.pop('RIPAGEM_SEM_PLACA', None)
            np.testing.assert_array_equal(apart(mix), mix)
        self.assertEqual(self.opened.call_count, 2)

    def test_two_crashes_become_an_error_instead_of_a_loop(self):
        self.use('os._exit(9)')
        with self.assertRaisesRegex(RuntimeError, 'separação da música'):
            TC.Apart()(np.ones((2, 100), np.float32))
        self.assertEqual(self.opened.call_count, 2)


if __name__ == '__main__':
    unittest.main()
