import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from plataforma import armazenamento as S
from plataforma import demonstracao as DEMO


class DemoMediaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def test_synthetic_voice_has_requested_duration(self):
        dst = self.dir / 'fala.wav'
        self.assertEqual(DEMO.speak('Nutrivo em cápsulas', 'A', dst, duration=2.0, prefer_system=False), 'sintetico')
        with wave.open(str(dst)) as w:
            self.assertEqual(w.getframerate(), DEMO.RATE)
            self.assertAlmostEqual(w.getnframes() / w.getframerate(), 2.0, delta=0.05)

    def test_word_times_stay_inside_the_utterance(self):
        words = DEMO._words('tome um pote de Vitaflex', 'B', 1000, 3000)
        self.assertEqual([w['text'] for w in words], ['tome', 'um', 'pote', 'de', 'Vitaflex'])
        self.assertTrue(all(1000 <= w['start'] < w['end'] <= 3000 for w in words))
        self.assertEqual(sorted(w['start'] for w in words), [w['start'] for w in words])

    def test_transcript_is_ready_without_external_services(self):
        def fake_video(wav, dst, duration):
            Path(dst).write_bytes(b'video')
        with patch.object(DEMO, '_system_voice', side_effect=OSError('sem voz')), patch.object(DEMO, '_render_video', side_effect=fake_video):
            video, raw, kind = DEMO.build_media(self.dir)
        self.assertEqual(kind, 'sintetico')
        self.assertTrue(video.is_file())
        self.assertEqual(raw['language_code'], 'pt')
        self.assertEqual({u['speaker'] for u in raw['utterances']}, {'A', 'B'})
        self.assertIn(DEMO.PRODUTO.lower(), raw['text'].lower())
        self.assertGreater(raw['audio_duration'], 10)
        ends = [u['end'] for u in raw['utterances']]
        self.assertEqual(ends, sorted(ends))

    def test_demo_flag_routes_voice_generation_locally(self):
        from plataforma import vozes as V
        with patch.object(DEMO, 'is_demo', return_value=True), patch.object(DEMO, 'submit_voices', return_value={'id': 'job'}) as local, \
                patch.object(V, 'validate', side_effect=AssertionError('não deve pedir chave')):
            self.assertEqual(V.submit(self.dir, {'provider': 'elevenlabs'}), {'id': 'job'})
        local.assert_called_once()


class VoiceDefaultTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        cfg = patch.object(S, 'CONFIG', Path(self.temp.name) / 'ajustes.json')
        cfg.start()
        self.addCleanup(cfg.stop)

    def test_defaults_and_saved_price(self):
        self.assertEqual(S.voice_defaults(), {'provider': 'elevenlabs', 'model': 'eleven_multilingual_v2', 'custo_1k': {}})
        result = S.save_voice_defaults({'provider': 'minimax', 'model': 'speech-2.8-turbo', 'custo_1k': {'elevenlabs': 0.3, 'minimax': ''}})
        self.assertEqual(result['voz_padrao'], {'provider': 'minimax', 'model': 'speech-2.8-turbo', 'custo_1k': {'elevenlabs': 0.3}})
        saved = json.loads(S.CONFIG.read_text())
        self.assertEqual(saved['preferencias_voz']['provider'], 'minimax')

    def test_invalid_values_are_rejected(self):
        for value in ({'provider': 'outro', 'model': 'x'}, {'provider': 'elevenlabs', 'model': 'speech-2.8-hd'},
                      {'provider': 'elevenlabs', 'model': 'eleven_v3', 'custo_1k': {'elevenlabs': -1}},
                      {'provider': 'elevenlabs', 'model': 'eleven_v3', 'custo_1k': {'elevenlabs': True}}):
            with self.assertRaises(ValueError):
                S.save_voice_defaults(value)
        self.assertFalse(S.CONFIG.exists())

    def test_project_choice_does_not_change_the_default_service(self):
        from plataforma import experiencia as X, trocas as T
        S.save_voice_defaults({'provider': 'elevenlabs', 'model': 'eleven_v3'})
        out = Path(self.temp.name) / 'trabalho'
        out.mkdir()
        T.write(T.plan_path(out), {'produto': 'A', 'produto_novo': 'B', 'speakers': ['A'], 'itens': [], 'samples': {}})
        self.assertEqual(X.preferences(out)['model'], 'eleven_v3')
        X.preferences(out, {'provider': 'minimax', 'model': 'speech-2.8-hd', 'voices': {}})
        self.assertEqual(S.voice_defaults()['provider'], 'elevenlabs')
        self.assertEqual(X.preferences(out)['provider'], 'minimax')


if __name__ == '__main__':
    unittest.main()
