"""Transcrição local na placa NVIDIA: detecção, download verificado, volta para a CPU e prioridade baixa."""
import hashlib
import io
import json
import os
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import importlib.util  # noqa: E402
_spec = importlib.util.spec_from_file_location('asr_worker_teste', ROOT / 'plataforma' / 'asr_worker.py')
W = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(W)
from plataforma import asr_servico as S, ml_core as M, transcricao_gpu as G  # noqa: E402


def job():
    return SimpleNamespace(cancel=False, pct=0.0, step='', proc=None, log=[])


def wheel(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buffer.getvalue()


class Response:
    def __init__(self, data):
        self.data = data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, size):
        for i in range(0, len(self.data), 7):
            yield self.data[i:i + 7]


class DetectionTests(unittest.TestCase):
    def setUp(self):
        G._CARD.clear()
        self.addCleanup(G._CARD.clear)

    def smi(self, stdout, code=0):
        return patch.object(G.subprocess, 'run', return_value=SimpleNamespace(returncode=code, stdout=stdout, stderr=''))

    def test_reads_nvidia_card_from_driver(self):
        with patch.object(G, 'kind', return_value='cuda'), patch.object(G, '_smi', return_value='nvidia-smi'), \
                self.smi('NVIDIA GeForce RTX 4060, 560.94, 8188\n'):
            self.assertEqual(G.card(), {'nome': 'NVIDIA GeForce RTX 4060', 'driver': '560.94', 'memoria_mb': 8188})

    def test_no_nvidia_driver_means_no_card_and_a_clear_reason(self):
        with patch.object(G, 'kind', return_value='cuda'), patch.object(G, '_smi', return_value=None):
            self.assertIsNone(G.card(refresh=True))
            with self.assertRaisesRegex(ValueError, 'Intel e AMD'):
                G.enable(True)

    def test_mac_already_uses_its_gpu(self):
        with patch.object(G, 'kind', return_value='mlx'):
            self.assertIsNone(G.card(refresh=True))
            with self.assertRaisesRegex(ValueError, 'placa de vídeo do Mac'):
                G.enable(True)

    def test_enable_runs_download_and_test_as_background_task(self):
        with patch.object(G, 'kind', return_value='cuda'), patch.object(G, 'card', return_value={'nome': 'RTX'}), \
                patch.object(M, 'submit') as submit, patch.object(G, 'status', return_value={}):
            G.enable(True)
        self.assertEqual(submit.call_args.args[0], G.JOB_KIND)
        self.assertIs(submit.call_args.args[2], G.prepare)
        self.assertEqual(submit.call_args.args[3], 'componentes')

    def test_environment_follows_the_saved_choice(self):
        for saved, ready, expected in [({'ativo': True}, True, '1'), ({'ativo': True}, False, '0'), ({}, True, '0')]:
            with self.subTest(saved=saved, ready=ready), patch.object(G, 'kind', return_value='cuda'), \
                    patch.object(G, 'settings', return_value=saved), patch.object(G, 'libraries_ready', return_value=ready), \
                    patch.dict(os.environ, {}, clear=False):
                G.apply_env()
                self.assertEqual(os.environ['RIPAGEM_ASR_GPU'], expected)
                self.assertEqual(os.environ['RIPAGEM_CUDA_DIR'], str(G.DIR))


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cublas = wheel({'nvidia/cublas/bin/cublas64_12.dll': b'a', 'nvidia/cublas/bin/cublasLt64_12.dll': b'b',
                             'nvidia/cublas/bin/nvblas64_12.dll': b'skip', 'nvidia/cublas/include/cublas.h': b'h',
                             'nvidia_cublas_cu12-1.dist-info/License.txt': b'licenca'})
        self.cudnn = wheel({f'nvidia/cudnn/bin/{name}': b'c' for name in
                            ('cudnn64_9.dll', 'cudnn_ops64_9.dll', 'cudnn_cnn64_9.dll', 'cudnn_adv64_9.dll')})
        self.packages = tuple(dict(p, sha256=hashlib.sha256(data).hexdigest(), tamanho=len(data))
                              for p, data in zip(G.PACKAGES, (self.cublas, self.cudnn)))
        self.bodies = {p['url']: data for p, data in zip(G.PACKAGES, (self.cublas, self.cudnn))}

    def install(self, packages=None):
        fake = types.ModuleType('requests')
        fake.get = lambda url, **kw: Response(self.bodies[url])
        with patch.dict(sys.modules, {'requests': fake}), patch.object(G, 'PACKAGES', packages or self.packages), \
                patch.object(G, 'DIR', self.root / 'cuda12'), patch.object(G.sys, 'platform', 'win32'), \
                patch.object(G, '_restart_service'):
            G.install(job())

    def test_extracts_only_the_needed_libraries_after_checking_the_hash(self):
        self.install()
        files = sorted(p.name for p in (self.root / 'cuda12').iterdir())
        self.assertEqual(files, ['LICENCA-cuBLAS-12.txt', 'cublas64_12.dll', 'cublasLt64_12.dll', 'cudnn64_9.dll',
                                 'cudnn_adv64_9.dll', 'cudnn_cnn64_9.dll', 'cudnn_ops64_9.dll'])
        self.assertFalse((self.root / 'cuda12.baixando').exists())
        with patch.object(G, 'DIR', self.root / 'cuda12'), patch.object(G.sys, 'platform', 'win32'):
            self.assertTrue(G.libraries_ready())

    def test_tampered_download_is_refused_and_nothing_is_installed(self):
        bad = (dict(self.packages[0], sha256='0' * 64), self.packages[1])
        with self.assertRaisesRegex(ValueError, 'diferente do publicado'):
            self.install(bad)
        self.assertFalse((self.root / 'cuda12').exists())
        self.assertFalse((self.root / 'cuda12.baixando').exists())

    def test_pinned_packages_are_official_nvidia_wheels_for_windows(self):
        for package in G.PACKAGES:
            self.assertTrue(package['url'].startswith('https://files.pythonhosted.org/'))
            self.assertTrue(package['url'].endswith(package['arquivo']))
            self.assertIn('win_amd64', package['arquivo'])
            self.assertRegex(package['sha256'], r'^[0-9a-f]{64}$')


class WorkerTests(unittest.TestCase):
    def setUp(self):
        W.MODELS.clear()
        W.GPU['falhou'] = None
        self.addCleanup(W.MODELS.clear)
        self.lines = []
        patcher = patch.object(W, 'say', side_effect=lambda kind, value: self.lines.append(f'{kind} {value}'))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_gpu_failure_finishes_the_same_transcription_on_cpu(self):
        calls = []

        def fw_pass(model, audio, lang, where):
            calls.append(where)
            if where == 'placa de vídeo':
                raise RuntimeError('Library cublas64_12.dll is not found or cannot be loaded')
            return [{'w': 'ok', 's': 0, 'e': 1, 'p': 1}], 'pt'

        with patch.dict(os.environ, {'RIPAGEM_ASR_GPU': '1'}), patch.object(W, 'fw_model', return_value=object()), \
                patch.object(W, 'fw_pass', side_effect=fw_pass):
            words, lang = W.run_fw(None, 'pt')
            self.assertEqual((calls, lang), (['placa de vídeo', 'CPU'], 'pt'))
            self.assertTrue(any('Continuando no processador' in line for line in self.lines))
            calls.clear()
            W.run_fw(None, 'pt')  # depois da falha, o processo não tenta a placa de novo
            self.assertEqual(calls, ['CPU'])

    def test_cpu_is_default_without_the_setting(self):
        with patch.dict(os.environ, {'RIPAGEM_ASR_GPU': '0'}), patch.object(W, 'fw_model', return_value=object()) as model, \
                patch.object(W, 'fw_pass', return_value=([], 'en')):
            W.run_fw(None, 'en')
        model.assert_called_once_with('small.en', False)

    def test_worker_lowers_its_own_priority(self):
        if sys.platform == 'win32':
            self.skipTest('No Windows a prioridade usa SetPriorityClass.')
        with patch.object(W.os, 'nice') as nice:
            W.lower_priority()
        nice.assert_called_once_with(5)

    def test_cuda_folder_from_the_app_is_searched_first(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {'RIPAGEM_CUDA_DIR': folder}):
            self.assertEqual(W.cuda_dirs()[0], folder)


class ServiceRestartTests(unittest.TestCase):
    def test_changing_the_gpu_setting_reopens_the_shared_process(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / 'fake.py'
            script.write_text('import json, os, sys\n'
                              'for line in sys.stdin:\n'
                              '    r = json.loads(line)\n'
                              '    json.dump({"pid": os.getpid(), "gpu": os.environ.get("RIPAGEM_ASR_GPU")}, open(r["out"], "w"))\n'
                              '    print("DONE 1", flush=True)\n', encoding='utf-8')
            out = Path(folder) / 'out.json'
            seen = []
            with patch.object(S, '_command', return_value=[sys.executable, str(script)]), patch.dict(os.environ):
                try:
                    for value in ('0', '0', '1'):
                        with patch.object(G, 'apply_env', side_effect=lambda v=value: os.environ.update(RIPAGEM_ASR_GPU=v)):
                            S.run(job(), 'a.wav', out, 'fw', 'pt')
                        seen.append(json.loads(out.read_text()))
                finally:
                    S.stop()
            self.assertEqual(seen[0]['pid'], seen[1]['pid'])
            self.assertNotEqual(seen[1]['pid'], seen[2]['pid'])
            self.assertEqual(seen[2]['gpu'], '1')


if __name__ == '__main__':
    unittest.main()
