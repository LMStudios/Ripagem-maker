import unittest
from unittest.mock import patch, MagicMock

from plataforma import vozes as V


def response(payload, status=200):
    r = MagicMock()
    r.ok = status < 400
    r.status_code = status
    r.json.return_value = payload
    return r


class AccountVoicesTests(unittest.TestCase):
    def setUp(self):
        V.ACCOUNT_CACHE.clear()

    def test_elevenlabs_lists_own_voices_first_by_name(self):
        payload = {'voices': [{'voice_id': 'p' * 20, 'name': 'Rachel', 'category': 'premade'},
                              {'voice_id': 'c' * 20, 'name': 'Narrador GoldenBrain', 'category': 'cloned'},
                              {'name': 'sem id'}]}
        with patch.object(V.C, 'key', return_value='k'), patch.object(V.requests, 'get', return_value=response(payload)) as get:
            voices = V.account_voices('elevenlabs')
            V.account_voices('elevenlabs')
        self.assertEqual([v['nome'] for v in voices], ['Narrador GoldenBrain', 'Rachel'])
        self.assertEqual(voices[0]['tipo'], 'clonada')
        self.assertEqual(get.call_count, 1, 'a lista fica em cache por alguns minutos')

    def test_minimax_groups(self):
        payload = {'base_resp': {'status_code': 0}, 'system_voice': [{'voice_id': 'English_Narrator', 'voice_name': 'Narrator'}],
                   'voice_cloning': [{'voice_id': 'DRStudioabc'}]}
        with patch.object(V.C, 'key', return_value='k'), patch.object(V.requests, 'post', return_value=response(payload)):
            voices = V.account_voices('minimax')
        self.assertEqual([(v['id'], v['tipo']) for v in voices], [('DRStudioabc', 'clonada'), ('English_Narrator', 'biblioteca')])

    def test_invalid_key_is_a_clear_message(self):
        with patch.object(V.C, 'key', return_value='k'), \
                patch.object(V.requests, 'get', return_value=response({'detail': {'status': 'invalid_api_key'}}, 401)):
            with self.assertRaises(ValueError):
                V.account_voices('elevenlabs')

    def test_missing_key(self):
        with patch.object(V.C, 'key', side_effect=RuntimeError('Configure a chave em Ajustes.')):
            with self.assertRaisesRegex(ValueError, 'Ajustes'):
                V.account_voices('elevenlabs')


if __name__ == '__main__':
    unittest.main()


class VerificationRefusalTests(unittest.TestCase):
    def test_voice_that_needs_verification_is_a_voice_problem_not_the_key(self):
        r = response({'detail': {'type': 'authorization_error', 'code': 'voice_access_denied',
                                 'status': 'detected_captcha_voice', 'message': 'This voice requires verification.'}}, 401)
        with self.assertRaises(V.Refused) as caught:
            V.response_ok(r, 'k')
        self.assertEqual(caught.exception.scope, 'voz', 'não bloqueia o lote inteiro nem manda para a chave')
        self.assertIn('exige verificação', str(caught.exception))
        self.assertNotIn('chave', str(caught.exception))


    def test_blocked_voice_stops_only_that_speaker(self):
        r = response({'detail': {'status': 'detected_blocked_voice'}}, 403)
        with self.assertRaises(V.Refused) as caught:
            V.response_ok(r, 'k')
        self.assertEqual(caught.exception.scope, 'voz')
        self.assertEqual(caught.exception.code, 'detected_blocked_voice')
        self.assertIn('Escolha outra voz autorizada', str(caught.exception))
