import tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

import app
from plataforma import transcricoes_pendentes as P


def response(status_code=200, body=None):
    r = MagicMock(); r.status_code = status_code; r.json.return_value = body or {}
    r.raise_for_status.return_value = None
    return r


class PendingTranscriptionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); root = Path(self.tmp.name)
        self.path = patch.object(P, 'PATH', root / 'pendentes.json'); self.path.start()
        self.audio = root / 'a.mp3'; self.audio.write_bytes(b'x' * 1000)
        app.JOBS['t'] = {'status': 'running'}

    def tearDown(self):
        self.path.stop(); self.tmp.cleanup(); app.JOBS.pop('t', None)

    def test_fingerprint_depends_on_content_and_options(self):
        a = P.fingerprint(self.audio, {'lang': 'en'})
        self.assertEqual(a, P.fingerprint(self.audio, {'lang': 'en'}))
        self.assertNotEqual(a, P.fingerprint(self.audio, {'lang': 'pt'}))
        self.audio.write_bytes(b'y' * 1000)
        self.assertNotEqual(a, P.fingerprint(self.audio, {'lang': 'en'}))

    def test_expired_entries_are_ignored(self):
        P.remember('k', 'tid')
        self.assertEqual(P.get('k'), 'tid')
        with patch.object(P.time, 'time', return_value=time.time() + P.KEEP_S + 1):
            self.assertIsNone(P.get('k'))

    def test_resume_skips_upload_and_new_transcript(self):
        P.remember('k', 'old')
        done = {'status': 'completed', 'utterances': []}
        with patch.object(app, 'api_key', return_value='key'), \
             patch.object(app.requests, 'get', return_value=response(body=done)) as get, \
             patch.object(app.requests, 'post') as post:
            self.assertEqual(app.transcribe('t', self.audio, 'en', 2, resume_key='k'), done)
        post.assert_not_called()
        self.assertTrue(all('/transcript/old' in c.args[0] for c in get.call_args_list))

    def test_new_transcript_is_remembered_and_error_forgets_it(self):
        posts = [response(body={'upload_url': 'u'}), response(body={'id': 'new'})]
        statuses = iter([response(body={'status': 'processing'}), response(body={'status': 'error', 'error': 'x'})])
        def get(url, **kw):
            self.assertEqual(P.get('k'), 'new')
            return next(statuses)
        with patch.object(app, 'api_key', return_value='key'), \
             patch.object(app.requests, 'post', side_effect=posts), \
             patch.object(app.requests, 'get', side_effect=get), \
             patch.object(app.time, 'sleep'):
            with self.assertRaises(RuntimeError):
                app.transcribe('t', self.audio, 'en', 2, resume_key='k')
        self.assertIsNone(P.get('k'))

    def test_failed_remote_transcript_is_sent_again(self):
        P.remember('k', 'gone')
        posts = [response(body={'upload_url': 'u'}), response(body={'id': 'new'})]
        gets = iter([response(404), response(body={'status': 'completed'})])
        with patch.object(app, 'api_key', return_value='key'), \
             patch.object(app.requests, 'post', side_effect=posts), \
             patch.object(app.requests, 'get', side_effect=lambda *a, **k: next(gets)):
            app.transcribe('t', self.audio, 'en', 2, resume_key='k')
        self.assertEqual(P.get('k'), 'new')


if __name__ == '__main__':
    unittest.main()
