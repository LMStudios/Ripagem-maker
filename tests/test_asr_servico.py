"""Transcrição local com o modelo carregado uma vez (asr_worker --serve + asr_servico)."""
import json
import sys
import tempfile
import textwrap
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from plataforma import asr_servico as S
from plataforma import ml_core as M

FAKE = textwrap.dedent('''
    import json, os, sys
    loaded = False
    for line in sys.stdin:
        r = json.loads(line)
        if r["wav"] == "crash":
            sys.stderr.write("Sem memória para o modelo\\n"); sys.exit(3)
        if r["wav"] == "erro":
            print("ERROR Áudio ilegível", flush=True); continue
        if not loaded:
            print("STEP Carregando modelo", flush=True); loaded = True
        print("PROGRESS 0.5", flush=True)
        if r["wav"] == "lento":
            print("PROGRESS 0.6", flush=True)
            sys.stdin.readline()
        json.dump({"pid": os.getpid(), "cuts": r["cuts"], "lang": r["lang"]}, open(r["out"], "w"))
        print("DONE 1", flush=True)
''')


def job():
    return SimpleNamespace(cancel=False, proc=None, log=[])


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        script = self.dir / 'fake_worker.py'
        script.write_text(FAKE, encoding='utf-8')
        self.command = patch.object(S, '_command', return_value=[sys.executable, str(script)])
        self.command.start()
        S.stop()

    def tearDown(self):
        S.stop()
        self.command.stop()
        self.tmp.cleanup()

    def run_one(self, wav='ok', j=None, lines=None):
        out = self.dir / 'out.json'
        S.run(j or job(), wav, out, 'fw', 'en', [180.5, 361], (lines.append if lines is not None else None))
        return json.loads(out.read_text())

    def test_model_stays_loaded_between_transcriptions(self):
        first_lines, second_lines = [], []
        first = self.run_one(lines=first_lines)
        second = self.run_one(lines=second_lines)
        self.assertEqual(first['pid'], second['pid'])
        self.assertEqual((first['cuts'], first['lang']), ([180.5, 361.0], 'en'))
        self.assertIn('STEP Carregando modelo', first_lines)
        self.assertNotIn('STEP Carregando modelo', second_lines)

    def test_error_in_one_request_keeps_the_service(self):
        pid = self.run_one()['pid']
        with self.assertRaisesRegex(RuntimeError, 'Áudio ilegível'):
            self.run_one('erro')
        self.assertEqual(self.run_one()['pid'], pid)

    def test_crash_reports_stderr_and_next_request_restarts(self):
        pid = self.run_one()['pid']
        j = job()
        with self.assertRaisesRegex(RuntimeError, 'Sem memória'):
            self.run_one('crash', j)
        self.assertIsNone(j.proc)
        self.assertNotEqual(self.run_one()['pid'], pid)

    def test_cancel_kills_the_process_like_before(self):
        j = job()
        seen = threading.Event()

        def on_line(line):
            if line == 'PROGRESS 0.5':
                seen.set()
                j.cancel = True
                j.proc.kill()  # o que M.cancel_job faz com o processo da tarefa
        with self.assertRaises(M.Cancelled):
            S.run(j, 'lento', self.dir / 'x.json', 'fw', 'auto', [], on_line)
        self.assertTrue(seen.is_set())
        self.assertFalse(S._alive())

    def test_busy_service_falls_back_to_a_separate_process(self):
        self.assertTrue(S._LOCK.acquire(blocking=False))
        try:
            with patch.object(M, 'run_proc') as one_shot:
                S.run(job(), 'a.wav', 'b.json', 'mlx', 'auto', [240, 480], None)
        finally:
            S._LOCK.release()
        command = one_shot.call_args[0][1]
        self.assertEqual(command[2:], ['a.wav', 'b.json', '--engine', 'mlx', '--lang', 'auto', '--cuts', '240.0,480.0'])

    def test_can_be_disabled(self):
        with patch.dict('os.environ', {'RIPAGEM_ASR_PERSISTENTE': '0'}), patch.object(M, 'run_proc') as one_shot:
            S.run(job(), 'a.wav', 'b.json')
        one_shot.assert_called_once()

    def test_idle_service_is_closed_but_never_mid_transcription(self):
        self.run_one()
        self.assertFalse(S._close_if_idle())  # usado agora há pouco
        with patch.object(S, 'IDLE_S', -1):
            S._LOCK.acquire()
            try:
                self.assertFalse(S._close_if_idle())  # em uso
            finally:
                S._LOCK.release()
            self.assertTrue(S._close_if_idle())
        self.assertFalse(S._alive())


class RealWorkerProtocolTests(unittest.TestCase):
    def test_serve_mode_answers_error_and_keeps_running(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / 'bad.wav'
            import wave
            with wave.open(str(bad), 'wb') as w:
                w.setnchannels(2); w.setsampwidth(2); w.setframerate(44100); w.writeframes(b'\0' * 400)
            proc = subprocess.Popen([sys.executable, str(ROOT / 'plataforma/asr_worker.py'), '--serve'], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, text=True, encoding='utf-8')
            try:
                for _ in range(2):
                    proc.stdin.write(json.dumps({'wav': str(bad), 'out': str(Path(tmp) / 'o.json')}) + '\n')
                    proc.stdin.flush()
                    self.assertTrue(proc.stdout.readline().startswith('ERROR O WAV precisa ser 16 kHz'))
                self.assertIsNone(proc.poll())
            finally:
                proc.stdin.close()
                self.assertEqual(proc.wait(timeout=10), 0)
                proc.stdout.close()


if __name__ == '__main__':
    unittest.main()
