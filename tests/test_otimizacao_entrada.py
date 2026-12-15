"""Entrada da otimização: task do squad, conferência antes do envio e VSL pelo link."""
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

import app
from plataforma import entrada_tarefas as E, vsl_link as VL

TASK = ('GLYCORESET 06 - OTIMIZAÇÃO DE FORMATO\nValores: 1/3/6 → [79-59-35]\n'
        'VSL: https://drive.google.com/file/d/abc123/view')


class ClassifyTests(unittest.TestCase):
    def test_squad_optimization_task(self):
        result = E.classify(TASK)
        self.assertEqual(result['tipo'], 'otimizacao')
        self.assertEqual(result['produto'], 'Glycoreset')
        self.assertEqual(result['titulo'], 'GLYCORESET 06 - OTIMIZAÇÃO DE FORMATO')
        self.assertEqual(result['vsl_url'], 'https://drive.google.com/file/d/abc123/view')
        self.assertEqual([k['total'] for k in result['kits']], ['79', '177', '210'])

    def test_old_offer_format_and_word_only_are_optimization(self):
        self.assertEqual(E.classify('Trocar 2/3/6 para 1/3/6 (59/39/29 - 59/117/174)')['tipo'], 'otimizacao')
        self.assertEqual(E.classify('VSL 3 - Otimização de oferta, valores abaixo')['tipo'], 'otimizacao')

    def test_inconsistent_kits_still_route_with_the_error(self):
        result = E.classify('GLYCORESET 06 - OTIMIZAÇÃO\n1/3/6 → [79-59]')
        self.assertEqual(result['tipo'], 'otimizacao')
        self.assertIn('3 kits e 2 preços', result['erro_kits'])

    def test_microlead_and_full_ripagem_are_not_optimization(self):
        ml = ('VSL: https://x.com/a.mp4\nDELAY: 58:40\n'
              '1. https://x.com/ml.mp4 (pegar essa ML até 1:32 e trocar pela da VSL que termina em 1:57)')
        self.assertEqual(E.classify(ml)['tipo'], 'microlead')
        self.assertEqual(E.classify('Troca de potes: produto novo Brand X')['tipo'], 'ripagem')
        self.assertEqual(E.classify('Olá, tudo bem?')['tipo'], 'indefinido')

    def test_invalid_link_is_not_offered(self):
        self.assertEqual(E.classify('OTIMIZAÇÃO\n1/3 → [79-59]\nVSL: https://user:pw@x.com/a.mp4')['vsl_url'], '')


class ClassifyOrderTests(unittest.TestCase):
    def test_microlead_with_dates_is_not_optimization(self):
        text = ('Solicitação de TROCA DE LEAD\nDELAY: 58:40\n1. https://example.com/ml1 (pegar essa ML q está até 1:32)\n'
                '**Prazo:** 08/12 para 10/12')
        self.assertEqual(E.classify(text)['tipo'], 'microlead')

    def test_capsule_table_with_product_change_is_full_ripagem(self):
        self.assertEqual(E.classify('Troca de potes: produto novo\n2 potes de 30 cápsulas\n6 potes de 60 cápsulas')['tipo'], 'ripagem')


class LinkTokenTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_claim_moves_downloaded_file_once(self):
        token = 'a' * 32
        VL.folder(self.root).mkdir(parents=True)
        (VL.folder(self.root) / f'{token}.mp4').write_bytes(b'video')
        dst = VL.claim(self.root, token, self.root / 'up.mp4')
        self.assertEqual(dst.read_bytes(), b'video')
        with self.assertRaisesRegex(ValueError, 'não está mais disponível'):
            VL.claim(self.root, token, self.root / 'again.mp4')

    def test_claim_rejects_paths_and_unknown_tokens(self):
        for token in ('../../etc/passwd', 'a' * 31, '', 'A' * 32):
            with self.subTest(token=token), self.assertRaises(ValueError):
                VL.claim(self.root, token, self.root / 'x.mp4')

    def test_download_failure_leaves_nothing_behind(self):
        job = SimpleNamespace(cancel=False, step='', pct=0, progress=None)
        with patch.object(VL.D, 'fetch_to', side_effect=ValueError('Download exige acesso.')):
            with self.assertRaisesRegex(ValueError, 'exige acesso'):
                VL.download(job, 'https://drive.google.com/file/d/abc/view', self.root)
        self.assertEqual(list(VL.folder(self.root).iterdir()), [])


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), app.H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = 'http://127.0.0.1:' + str(self.server.server_port)

    def post(self, path, payload):
        request = Request(self.base + path, data=json.dumps(payload).encode(), headers={'Content-Type': 'application/json'}, method='POST')
        with urlopen(request) as response:
            return json.load(response)

    def test_task_check_returns_kits_product_and_link(self):
        result = self.post('/otimizacao/tarefa', {'texto': TASK})
        self.assertEqual([k['quantidade'] for k in result['kits']], [1, 3, 6])
        self.assertEqual(result['produto'], 'Glycoreset')
        self.assertTrue(result['vsl_url'].startswith('https://drive.google.com/'))

    def test_task_check_rejects_huge_body_with_a_clear_message(self):
        with self.assertRaises(HTTPError) as error:
            self.post('/otimizacao/tarefa', {'texto': 'x' * 500_000})
        self.assertEqual(error.exception.code, 413)
        self.assertIn('grande demais', json.load(error.exception)['erro'])

    def test_long_task_within_limit_is_read(self):
        result = self.post('/otimizacao/tarefa', {'texto': TASK + '\n' + 'é' * 15000})
        self.assertEqual([k['quantidade'] for k in result['kits']], [1, 3, 6])

    def test_task_check_explains_errors(self):
        with self.assertRaises(HTTPError) as error:
            self.post('/otimizacao/tarefa', {'texto': 'qualquer coisa'})
        self.assertEqual(error.exception.code, 400)
        self.assertIn('1/3/6', json.loads(error.exception.read())['erro'])

    def test_classify_route(self):
        self.assertEqual(self.post('/api/demanda/classificar', {'texto': TASK})['tipo'], 'otimizacao')

    def upload(self, headers, data=b'FAKE_FILE_NOT_TRANSCRIBED'):
        tasks = []

        class Fake:
            def __init__(self, **kw): tasks.append(kw)
            def start(self): pass
        request = Request(self.base + '/upload', data=data, headers={'X-Filename': 'vsl.mp4', 'X-Nomenclatura': quote('{}'), **headers}, method='POST')
        with patch.object(app, 'UPLOADS', Path(self.temp.name)), patch.object(app, 'JOBS', {}), \
                patch.object(app, 'threading', SimpleNamespace(Thread=Fake)):
            with urlopen(request) as response:
                self.assertEqual(response.status, 200)
        return tasks[0]['args']

    def test_upload_carries_task_and_product_from_title(self):
        args = self.upload({'X-Optimization': '1', 'X-Optimization-Task': quote(TASK)})
        prod = args[8]
        self.assertEqual(prod['tarefa'], TASK)
        self.assertEqual(prod['product'], 'Glycoreset')

    def test_invalid_task_is_rejected_before_receiving_the_video(self):
        request = Request(self.base + '/upload', data=b'NO_UPLOAD', method='POST',
                          headers={'X-Optimization': '1', 'X-Optimization-Task': quote('OTIMIZAÇÃO 1/3/6 → [79-59]'), 'X-Nomenclatura': quote('{}')})
        with patch.object(app, 'UPLOADS', Path(self.temp.name)):
            with self.assertRaises(HTTPError) as error:
                urlopen(request)
        self.assertEqual(error.exception.code, 400)
        self.assertIn('Confira a task', json.loads(error.exception.read())['erro'])
        self.assertFalse(list(Path(self.temp.name).iterdir()))

    def test_linked_source_replaces_the_request_body(self):
        token = 'b' * 32
        VL.folder(self.temp.name).mkdir(parents=True)
        (VL.folder(self.temp.name) / f'{token}.mp4').write_bytes(b'downloaded vsl')
        args = self.upload({'X-Optimization': '1', 'X-Linked-Source': token}, data=b'x')
        self.assertEqual(Path(args[1]).read_bytes(), b'downloaded vsl')

    def test_link_route_rejects_bad_urls(self):
        with self.assertRaises(HTTPError) as error:
            self.post('/upload/link', {'url': 'file:///etc/passwd'})
        self.assertEqual(error.exception.code, 400)


if __name__ == '__main__':
    unittest.main()
