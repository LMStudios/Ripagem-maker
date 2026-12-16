import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import requests
from plataforma import ml_core as M
from plataforma import vozes as V


def resp(status=200,body=b'audio',headers=None,data=None):
    return SimpleNamespace(ok=200<=status<300,status_code=status,headers=headers or {},content=body,json=lambda:data or {})


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.waits=[]
        self.sleep=patch.object(V.time,'sleep',side_effect=lambda s:self.waits.append(s));self.sleep.start()
        clock=[0.0]
        def mono():
            clock[0]+=.25;return clock[0]
        self.mono=patch.object(V.time,'monotonic',side_effect=mono);self.mono.start()

    def tearDown(self):
        self.sleep.stop();self.mono.stop()

    def test_speech_retries_rate_limit_and_server_errors(self):
        job=SimpleNamespace(step='',cancel=False)
        calls=[resp(429,headers={'Retry-After':'2'}),resp(503),resp(200,b'ok')]
        with patch.object(V.requests,'post',side_effect=calls) as post:
            self.assertEqual(V.speech('elevenlabs','k','v','texto','m',job=job),b'ok')
        self.assertEqual(post.call_count,3);self.assertIn('3 de 4',job.step)

    def test_permanent_errors_are_not_repeated(self):
        with patch.object(V.requests,'post',return_value=resp(401)) as post:
            with self.assertRaisesRegex(ValueError,'HTTP 401'):V.speech('elevenlabs','k','v','texto','m')
        self.assertEqual(post.call_count,1)
        refused=resp(200,data={'base_resp':{'status_code':2049}})
        with patch.object(V.requests,'post',return_value=refused) as post:
            with self.assertRaisesRegex(ValueError,'2049'):V.speech('minimax','k','v','texto','m')
        self.assertEqual(post.call_count,1)

    def test_voice_with_short_sample_is_refused_once_with_a_clear_message(self):
        short=resp(400,data={'detail':{'status':'voice_sample_too_short','message':'sample too short'}})
        with patch.object(V.requests,'post',return_value=short) as post:
            with self.assertRaises(V.Refused) as caught:V.speech('elevenlabs','k','v','texto','m')
        self.assertEqual(post.call_count,1)
        self.assertEqual((caught.exception.scope,caught.exception.code),('voz','voice_sample_too_short'))
        self.assertIn('curta demais',str(caught.exception))
        self.assertTrue(V.unusable_voice(str(caught.exception)))

    def test_gives_up_with_friendly_message(self):
        with patch.object(V.requests,'post',side_effect=requests.ConnectionError('queda')) as post:
            with self.assertRaisesRegex(ValueError,'Tentamos 4 vezes'):V.speech('elevenlabs','k','v','texto','m')
        self.assertEqual(post.call_count,4)

    def test_minimax_busy_code_is_retried(self):
        busy=resp(200,data={'base_resp':{'status_code':1002}})
        good=resp(200,data={'base_resp':{'status_code':0},'data':{'audio':'6f6b'}})
        with patch.object(V.requests,'post',side_effect=[busy,good]) as post:
            self.assertEqual(V.speech('minimax','k','v','texto','m'),b'ok')
        self.assertEqual(post.call_count,2)

    def test_clone_only_repeats_when_nothing_was_created(self):
        path=Path(__file__)
        with patch.object(V.T, 'probe', return_value={'duration': 20}), patch.object(V.requests,'post',side_effect=[resp(429),resp(200,data={'voice_id':'nova'})]) as post:
            self.assertEqual(V.clone('elevenlabs','k',path,'rotulo'),('nova',False))
        self.assertEqual(post.call_count,2)
        with patch.object(V.T, 'probe', return_value={'duration': 20}), patch.object(V.requests,'post',return_value=resp(502)) as post:
            with self.assertRaisesRegex(ValueError,'502'):V.clone('elevenlabs','k',path,'rotulo')
        self.assertEqual(post.call_count,1)

    def test_retry_after_is_capped_and_cancel_interrupts(self):
        job=SimpleNamespace(step='',cancel=False)
        def cancel(_):job.cancel=True
        V.time.sleep.side_effect=cancel
        with patch.object(V.requests,'post',return_value=resp(429,headers={'Retry-After':'9999'})):
            with self.assertRaises(M.Cancelled):V.speech('elevenlabs','k','v','texto','m',job=job)
        self.assertIn('60 s',job.step)


if __name__=='__main__':
    unittest.main()
