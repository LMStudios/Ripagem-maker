"""Banco de vozes: a mesma pessoa usa a mesma voz nas próximas VSLs. Nenhum teste chama o serviço de voz."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from plataforma import banco_vozes as BV, comparar_amostras as CA, lote_vozes as LV, trocas as T, vozes as V, vozes_auto as VA


def person(angle):
    """Vetor de voz inventado: ângulos próximos são a mesma pessoa."""
    return np.array([np.cos(angle), np.sin(angle)], dtype=np.float32)


ANA, BIA = person(0), person(1.5)


class Bank(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.voices = {}   # nome do arquivo da amostra -> pessoa
        self.account = {}  # voz na conta -> espera verificação?
        heard = lambda path, job=None: self.voices.get(Path(path).stem)
        for patcher in (patch.object(BV, 'file', return_value=self.root / 'banco.json'), patch.object(BV, 'seed'),
                        patch.object(CA, 'available', return_value=True), patch.object(CA, 'voice', side_effect=heard),
                        patch.object(CA, 'one_person', side_effect=heard), patch.object(T, 'probe', return_value={'duration': 30}),
                        patch.object(V, 'account_voices', side_effect=lambda provider, refresh=False: [
                            {'id': i, 'nome': 'Voz ' + i, 'tipo': 'clonada', **({'verificar': True} if check else {})} for i, check in self.account.items()])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def vsl(self, name, **people):
        out = self.root / name
        out.mkdir(exist_ok=True)
        (out / 'projeto.json').write_text(json.dumps({'nome': name}))
        samples = {}
        for speaker, who in people.items():
            (out / f'{name}_{speaker}.mp3').write_bytes(b'x')
            self.voices[f'{name}_{speaker}'] = who
            samples[speaker] = {'arquivo': f'{name}_{speaker}.mp3', 'duracao_s': 30}
        return out, samples

    def keep(self, out, samples, speaker, voice, situation=BV.READY, **more):
        self.assertTrue(BV.remember(out, 'elevenlabs', voice, samples[speaker]['arquivo'], speaker, situation, **more))

    def decide(self, out, samples, speakers, config=None):
        config = config if config is not None else {}
        with patch.object(T, 'load', return_value={'samples': samples}), patch.object(CA, 'comparar', return_value={s: {} for s in samples}):
            chosen, doubts = VA.decide(SimpleNamespace(cancel=False), out, config, speakers, {}, 'elevenlabs')
        return chosen, doubts, config

    def test_known_person_reuses_the_voice_and_the_new_one_is_cloned(self):
        first, s1 = self.vsl('VSL 1', A=ANA)
        self.keep(first, s1, 'A', 'v_ana')
        self.account = {'v_ana': False}
        out, samples = self.vsl('VSL 2', C=person(.1), D=BIA)
        chosen, doubts, config = self.decide(out, samples, ['C', 'D'])
        self.assertEqual((config['vozes'], config['clonar'], doubts), ({'C': 'v_ana'}, ['D'], {}))
        self.assertEqual(VA.summary(chosen), 'voz própria: D · voz já usada em VSL 1: C')

    def test_voice_deleted_from_the_account_is_forgotten(self):
        out, samples = self.vsl('VSL 1', A=ANA)
        self.keep(out, samples, 'A', 'apagada')
        self.assertEqual(self.decide(out, samples, ['A'])[2]['clonar'], ['A'])
        self.assertEqual(BV.load(), [])

    def test_voice_waiting_for_verification_is_not_cloned_again_and_is_used_after_it(self):
        first, s1 = self.vsl('VSL 1', A=ANA)
        self.keep(first, s1, 'A', 'v_ana', BV.VERIFY, library=True)
        self.account = {'v_ana': True}
        out, samples = self.vsl('VSL 2', C=ANA)
        chosen, doubts, config = self.decide(out, samples, ['C'])
        self.assertEqual((chosen, config['clonar'], VA.held(doubts)), ({}, [], ['C']))
        self.assertEqual(doubts['C']['verificar'], 'v_ana')
        self.assertIn('Voz v_ana', doubts['C']['motivo'])
        self.assertIn('Voice Library', doubts['C']['motivo'])
        self.account = {'v_ana': False}
        config.update(clone_recusado=['C'], voz_bloqueada=['C'])
        chosen, doubts, config = self.decide(out, samples, ['C'], config)
        self.assertEqual((doubts, config['vozes'], config['clone_recusado'], config['voz_bloqueada']), ({}, {'C': 'v_ana'}, [], []))

    def test_voice_refused_here_is_not_tried_twice(self):
        out, samples = self.vsl('VSL 1', A=ANA)
        self.keep(out, samples, 'A', 'v_ana', BV.VERIFY)
        self.account = {'v_ana': False}  # a lista diz que está liberada, mas o serviço recusou nesta VSL
        _, doubts, _ = self.decide(out, samples, ['A'], {'banco_recusado': ['v_ana'], 'clone_recusado': ['A']})
        self.assertEqual(VA.held(doubts), ['A'])

    def test_blocked_person_goes_to_the_editor_without_another_clone(self):
        first, s1 = self.vsl('VSL 1', A=ANA)
        self.keep(first, s1, 'A', 'v_ana', BV.BLOCKED)
        out, samples = self.vsl('VSL 2', B=ANA)
        chosen, doubts, config = self.decide(out, samples, ['B'])
        self.assertEqual((chosen, config['clonar']), ({}, []))
        self.assertIn('bloqueou', doubts['B']['motivo'])

    def test_latest_choice_of_the_editor_wins(self):
        out, samples = self.vsl('VSL 1', A=ANA)
        self.keep(out, samples, 'A', 'clone', when=1)
        self.keep(out, samples, 'A', 'escolhida', origin='escolhida', when=2)
        self.account = {'clone': False, 'escolhida': False}
        self.assertEqual(self.decide(out, samples, ['A'])[2]['vozes'], {'A': 'escolhida'})

    def test_two_voices_of_one_person_use_the_closest_sample(self):
        out, samples = self.vsl('VSL 1', A=ANA, P=person(.4))
        self.keep(out, samples, 'A', 'da_ana', when=1)
        self.keep(out, samples, 'P', 'do_trecho', when=2)
        self.account = {'da_ana': False, 'do_trecho': False}
        self.assertEqual(self.decide(out, samples, ['A'])[2]['vozes'], {'A': 'da_ana'})

    def test_without_the_account_list_nothing_is_reused_or_forgotten(self):
        out, samples = self.vsl('VSL 1', A=ANA)
        self.keep(out, samples, 'A', 'v_ana')
        with patch.object(V, 'account_voices', side_effect=ValueError('sem rede')):
            self.assertEqual(self.decide(out, samples, ['A'])[2]['clonar'], ['A'])
        self.assertEqual(len(BV.load()), 1)

    def test_bank_keeps_no_audio(self):
        out, samples = self.vsl('VSL 1', A=ANA)
        self.keep(out, samples, 'A', 'v_ana')
        self.assertEqual(set(BV.load()[0]), {'provider', 'voz', 'vetor', 'origem', 'situacao', 'vsl', 'pasta', 'speaker', 'usada'})

    def test_bulk_voices_do_not_create_a_second_voice_waiting_for_verification(self):
        folder = self.root / 'lote'
        folder.mkdir()
        (folder / 'voz.wav').write_bytes(b'x')
        self.voices['voz'] = ANA
        options = {'provider': 'elevenlabs', 'model': 'm', 'itens': [{'nome': '', 'texto': 'oi'}], 'voz': '', 'amostra': 'voz.wav',
                   'excluir_clone': True, 'somente': None}
        job = lambda: SimpleNamespace(cancel=False, step='', pct=0, progress=None, id='j')
        with patch.object(LV, 'prepare_sample', side_effect=lambda j, f, n: Path(f) / n), patch.object(V, 'clone', return_value=('v1', True)) as clone, \
             patch.object(V, 'speech', return_value=b'a'), patch.object(V, 'delete_created') as delete, \
             patch('plataforma.armazenamento.tool_relative', return_value='lote'):
            self.account = {'v1': True}
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, 'verificação'):
                    LV.run(job(), folder, options, 'k')
            self.assertEqual(clone.call_count, 1)
            self.account = {'v1': False}
            result = LV.run(job(), folder, options, 'k')
            self.assertEqual((result['voz'], clone.call_count), ('v1', 1))
            delete.assert_not_called()


class SampleTests(unittest.TestCase):
    def test_mixed_sample_describes_nobody(self):
        with patch.object(CA, '_pieces', return_value=[ANA, person(.1), BIA]):
            self.assertIsNone(CA.one_person('x'))
        with patch.object(CA, '_pieces', return_value=[ANA, person(.1), person(.2)]):
            self.assertGreater(float(CA.one_person('x') @ ANA), .98)

    def test_seed_learns_from_finished_vsls_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / 'p/trocas').mkdir(parents=True)
            (root / 'p/a.mp3').write_bytes(b'x')
            audio = lambda voice: {'speaker': 'A', 'audio': {'fit': 'f', 'voice_id': voice, 'provider': 'elevenlabs'}}
            (root / 'p/trocas/plano.json').write_text(json.dumps({'itens': [audio('v1'), audio('v2'), audio('v2')], 'samples': {'A': {'arquivo': 'a.mp3'}}}))
            with patch.object(BV, 'file', return_value=root / 'banco.json'), patch.object(CA, 'available', return_value=True), \
                 patch.object(CA, 'one_person', return_value=ANA) as heard, patch.object(T, 'probe', return_value={'duration': 30}), \
                 patch('plataforma.armazenamento.roots', return_value=[root]):
                BV.seed('elevenlabs')
                BV.seed('elevenlabs')
                self.assertEqual([(e['voz'], e['vsl']) for e in BV.load()], [('v2', 'p')])
                self.assertEqual(heard.call_count, 1)

    def test_account_with_more_than_500_voices_is_read_in_pages(self):
        calls = []

        def get(url, params=None, **_):
            calls.append((url.rsplit('.io', 1)[1], (params or {}).get('next_page_token')))
            if '/v1/' in url:
                return SimpleNamespace(ok=False, status_code=400, json=lambda: {'detail': {'status': 'too_many_voices'}})
            more = not (params or {}).get('next_page_token')
            return SimpleNamespace(ok=True, json=lambda: {'voices': [{'voice_id': 'a' if more else 'b'}], 'has_more': more, 'next_page_token': 't' if more else None})
        with patch.object(V.requests, 'get', side_effect=get):
            self.assertEqual([v['voice_id'] for v in V.eleven_voices('k')], ['a', 'b'])
        self.assertEqual(calls, [('/v1/voices', None), ('/v2/voices', None), ('/v2/voices', 't')])
        self.assertTrue(V.needs_verification({'voice_verification': {'requires_verification': True, 'is_verified': False}}))
        self.assertFalse(V.needs_verification({'voice_verification': {'requires_verification': True, 'is_verified': True}}))


if __name__ == '__main__':
    unittest.main()
