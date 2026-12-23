"""Escolha automática das vozes. Nenhum teste chama o serviço de voz: nada é clonado nem gerado de verdade."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import test_automatico as base
from plataforma import (automatico as A, banco_vozes as BV, comparar_amostras as CA, esteira as E, ml_core as M, trocas as T,
                        vozes as V, vozes_auto as VA)


def notes(pairs, speakers):
    table = {s: {o: .1 for o in speakers if o != s} for s in speakers}
    for (a, b), note in pairs.items():
        table[a][b] = table[b][a] = note
    return table


class ChooseTests(unittest.TestCase):
    # Segundos e notas medidos nas amostras reais da VSL 04 (GlycoReset), em que o app pediu 17 vozes de uma vez.
    LENGTHS = {'A': 60.1, 'C': 60.3, 'B': 6.8, 'I': 3.7, 'J': 3.5, 'K': 3.0, 'N': 8.6, 'M': 12.9, 'L': 2.0, 'Q': 3.1, 'S': 3.1, 'U': 5.0}
    NOTES = notes({('M', 'A'): .87, ('L', 'M'): .82, ('L', 'A'): .81, ('Q', 'C'): .75, ('N', 'J'): .85, ('N', 'K'): .81,
                   ('N', 'I'): .76, ('I', 'J'): .75, ('I', 'K'): .78, ('J', 'K'): .79, ('I', 'A'): .63, ('N', 'A'): .60,
                   ('U', 'J'): .60, ('U', 'N'): .57}, LENGTHS)

    def test_real_speakers_leave_only_the_unknown_short_one_to_the_editor(self):
        own, same, doubts = VA.choose(set(self.LENGTHS) - {'A', 'C'}, self.LENGTHS, self.NOTES, {'A': 'va', 'C': 'vc'})
        self.assertEqual(same, {'M': 'A', 'L': 'A', 'Q': 'C', 'I': 'N', 'J': 'N', 'K': 'N'})
        self.assertEqual(own, {'B', 'N', 'U'})
        self.assertEqual(list(doubts), ['S'])
        self.assertIn('3,1 s', doubts['S']['motivo'])

    def test_speaker_without_voice_lends_its_sample_and_is_cloned_once(self):
        own, same, doubts = VA.choose({'M'}, self.LENGTHS, self.NOTES, {})
        self.assertEqual((own, same, doubts), ({'A'}, {'M': 'A'}, {}))

    def test_good_samples_keep_their_own_voice(self):
        lengths = {'A': 60, 'H': 60}
        self.assertEqual(VA.choose({'A', 'H'}, lengths, notes({('A', 'H'): .9}, 'AH'), {})[0], {'A', 'H'})

    def test_resemblance_below_the_line_is_a_question_with_the_reason(self):
        _, _, doubts = VA.choose({'I'}, {'A': 60, 'I': 3.7}, notes({('A', 'I'): .63}, 'AI'), {'A': 'va'})
        self.assertEqual(doubts['I']['parecido'], 'A')
        self.assertIn('não dá para afirmar', doubts['I']['motivo'])

    def test_short_pieces_of_one_person_are_enough_together(self):
        lengths, table = {'I': 3.7, 'J': 3.5}, notes({('I', 'J'): .75}, 'IJ')
        self.assertEqual(VA.choose({'I', 'J'}, lengths, table, {}), ({'I'}, {'J': 'I'}, {}))
        self.assertEqual(set(VA.choose({'I', 'J'}, lengths, table, {}, provider='minimax')[2]), {'I', 'J'}, 'o MiniMax exige 10 s')

    def test_refused_voice_uses_the_same_person_or_asks(self):
        lengths = {'A': 60, 'L': 3.5, 'S': 6}
        table = notes({('L', 'A'): .85}, 'ALS')
        self.assertEqual(VA.choose({'L'}, lengths, table, {'A': 'va'}, refused={'L'})[1], {'L': 'A'})
        own, same, doubts = VA.choose({'S'}, lengths, table, {'A': 'va'}, refused={'S'})
        self.assertFalse(own or same)
        self.assertIn('recusou', doubts['S']['motivo'])

    def test_person_blocked_by_the_service_is_not_cloned_under_another_letter(self):
        own, same, doubts = VA.choose({'A', 'M'}, {'A': 60, 'M': 12}, notes({('A', 'M'): .9}, 'AM'), {}, refused={'A'}, blocked={'A'})
        self.assertFalse(own or same)
        self.assertEqual(set(doubts), {'A', 'M'})
        self.assertIn('speaker A', doubts['M']['motivo'])

    def test_without_the_comparison_only_good_samples_go_alone(self):
        own, same, doubts = VA.choose({'A', 'I', 'X'}, {'A': 60, 'I': 9}, {}, {})
        self.assertEqual((own, same), ({'A'}, {}))
        self.assertIn('não está disponível', doubts['I']['motivo'])
        self.assertIn('trecho limpo', doubts['X']['motivo'])

    def test_owner_survives_a_loop(self):
        self.assertEqual(VA.owner({'A': 'B', 'B': 'C'}, 'A'), 'C')
        VA.owner({'A': 'B', 'B': 'A'}, 'A')

    def test_summary_groups_the_choices(self):
        self.assertEqual(VA.summary({'A': {'modo': 'propria'}, 'C': {'modo': 'propria'}, 'L': {'modo': 'mesma', 'de': 'A'}}),
                         'voz própria: A, C · mesma voz do A: L')


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.out = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.out, True)
        for name in 'ab':
            (self.out / f'{name}.mp3').write_bytes(b'x' * 10)
        self.samples = {'A': {'arquivo': 'a.mp3'}, 'B': {'arquivo': 'b.mp3'}}

    def test_notes_are_saved_and_follow_the_files(self):
        with patch.object(CA, 'voice', side_effect=[np.array([1., 0]), np.array([.8, .6])]) as voice:
            self.assertEqual(CA.comparar(self.out, self.samples), {'A': {'B': .8}, 'B': {'A': .8}})
            self.assertEqual(CA.comparar(self.out, self.samples)['A'], {'B': .8})
            self.assertEqual(voice.call_count, 2, 'a segunda leitura vem do arquivo salvo')
        self.assertEqual(CA.parecidos(CA.ler(self.out, self.samples), 'A'), ['B'])
        (self.out / 'a.mp3').write_bytes(b'outra amostra')
        self.assertEqual(CA.ler(self.out, self.samples), {})

    def test_missing_model_means_unknown_and_nothing_is_saved(self):
        with patch.object(CA.PV, 'decode', return_value=np.random.default_rng(1).normal(0, .1, 32000).astype(np.float32)), \
             patch.object(CA, '_SESSION', {}):
            self.assertEqual(CA.comparar(self.out, self.samples), {})
            self.assertIsNone(CA.mesma_pessoa('v.mp4', [(0, 9)], []))
        self.assertFalse((self.out / CA.FILE).exists())

    def test_sample_keeps_only_the_person_that_will_be_recorded_again(self):
        """VSL 04, speaker H: 31 s de um depoimento e o narrador no mesmo speaker; as falas trocadas são do narrador."""
        narrator, guest = np.array([1., 0]), np.array([0, 1.])
        who = {10: guest, 100: narrator, 200: narrator, 201: narrator}
        with patch.object(CA.PV, 'decode', side_effect=lambda tool, src, start, length: start), \
             patch.object(CA, 'vector', side_effect=lambda start, job=None: who[start]):
            self.assertEqual(CA.mesma_pessoa('v', [(10, 31), (100, 15), (200, 11)], [(201, 4)]), [(100, 15), (200, 11)])
            self.assertEqual(CA.mesma_pessoa('v', [(10, 31), (100, 15), (200, 11)], []), [(10, 31)], 'sem falas: quem mais fala')
            self.assertIsNone(CA.mesma_pessoa('v', [(100, 3)], [(201, 4)]), 'pouca voz: fica como antes')

    def test_features_have_the_shape_the_model_expects(self):
        tone = np.sin(np.arange(16000) * .1).astype(np.float32)
        table = CA.fbank(tone)
        self.assertEqual(table.shape, (100, 80))
        self.assertLess(abs(float(table.mean())), 1e-3)
        self.assertIsNone(CA.vector(np.zeros(16000, np.float32)), 'silêncio não tem voz')


class FlowTests(base.AutomaticFlowTests):
    """A automação inteira com o serviço de voz simulado."""
    __test__ = True

    def prepare(self, voices=None, lengths=(60, 3), near=.9, **config):
        folder = self.out / 'trocas/amostras'
        folder.mkdir(parents=True, exist_ok=True)
        plan = T.load(self.out)
        plan['samples'] = {}
        for speaker, length in zip('AB', lengths):
            shutil.copy2(self.tts, folder / f'{speaker}.mp3')
            plan['samples'][speaker] = {'arquivo': f'trocas/amostras/{speaker}.mp3', 'duracao_s': length}
        T.write(T.plan_path(self.out), plan)
        state = A.load(self.out)
        state['config'].update(vozes=voices or {}, **config)
        T.write(A.path(self.out), state)
        for target, name, value in ((T, 'sample_job', None), (T, 'check_generation_voices', None),
                                    (CA, 'comparar', notes({('A', 'B'): near}, 'AB'))):
            mock = patch.object(target, name, return_value=value)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def execute(self, clone=None, speech=None, heard=None):
        """Roda a automação com V.clone e V.speech simulados; devolve (resultado, clones pedidos, vozes usadas)."""
        clones, spoken = [], []

        def add(provider, key, path, label, job=None):
            clones.append(Path(path).stem)
            return (clone or (lambda name: (f'clone_{name}_{len(clones)}', False)))(Path(path).stem)

        def say(provider, key, voice, text, model, *args, **kwargs):
            spoken.append(voice)
            if speech:
                speech(voice)
            return self.tts.read_bytes()

        job = self.job()
        with patch.object(M, 'JOBS', {job.id: job}), patch.object(V, 'validate', return_value='TEST_ONLY'), \
             patch.object(V, 'clone', side_effect=add), patch.object(V, 'speech', side_effect=say), \
             patch.object(A, '_visual_read', side_effect=ValueError('PAROU NOS TAKES')):
            return A.run(job, self.out), clones, spoken

    def test_same_person_gets_one_clone_and_the_flow_continues(self):
        self.prepare()
        result, clones, spoken = self.execute()
        self.assertEqual(result['fase'], 'takes', result)
        self.assertEqual(clones, ['A'], 'um clone só para as duas letras da mesma pessoa')
        self.assertEqual(set(spoken), {'clone_A_1'})
        saved = A.load(self.out)
        self.assertEqual(saved['config']['vozes'], {'A': 'clone_A_1', 'B': 'clone_A_1'})
        self.assertEqual(saved['config']['clonar'], [])
        self.assertEqual(VA.summary(saved['vozes_escolhidas']), 'voz própria: A · mesma voz do A: B')
        self.sample_job.assert_called_once()

    def test_existing_voice_is_lent_without_any_clone(self):
        self.prepare({'A': 'voice_a'})
        result, clones, spoken = self.execute()
        self.assertEqual((result['fase'], clones, set(spoken)), ('takes', [], {'voice_a'}))

    def test_only_the_doubtful_speaker_is_asked_and_the_answer_can_reuse_a_voice(self):
        self.prepare(near=.6)
        result, clones, spoken = self.execute()
        self.assertEqual((result['fase'], clones, spoken), ('vozes', [], []), 'nada é gasto antes da resposta')
        self.assertIn('Defina a voz para speaker B em ', result['pendencia'])
        review = E.review_for(self.out, result['pendencia'])
        [card] = review['speakers']
        self.assertIn('Só esta voz ficou em dúvida', review['titulo'])
        self.assertEqual((card['speaker'], card['referencia'], card['iguais'], card['duvida']), ('B', 'A', ['A'], True))
        self.assertIn('3,0 s', card['aviso'])
        with patch.object(A, 'submit'):
            with self.assertRaisesRegex(ValueError, 'emprestar'):
                E.apply_review(self.out, 'vozes', {'vozes': {'B': 'MESMA_Z'}})
            E.apply_review(self.out, 'vozes', {'vozes': {'B': 'MESMA_A'}, 'padrao': ['B']})
        self.assertEqual(E.preferences()['vozes'], {}, 'voz emprestada não vira padrão')
        result, clones, spoken = self.execute()
        self.assertEqual((result['fase'], clones, set(spoken)), ('takes', ['A'], {'clone_A_1'}))

    def test_refused_clone_switches_to_the_same_person_without_asking(self):
        short = V.Refused(V.REFUSALS['voice_sample_too_short'][0] + ' (HTTP 400 · voice_sample_too_short)', 400, 'voice_sample_too_short')
        self.prepare({'A': 'voice_a'}, clonar=['B'])

        def refuse(name):
            raise short
        result, clones, spoken = self.execute(clone=refuse)
        self.assertEqual((result['fase'], clones), ('takes', ['B']))
        self.assertEqual(set(spoken), {'voice_a'})
        self.assertEqual(A.load(self.out)['config']['clone_recusado'], ['B'])

    def test_voice_that_needs_verification_stops_once_and_does_not_loop(self):
        self.prepare()
        result, clones, spoken = self.execute(clone=lambda name: ('presa', True))
        self.assertEqual((result['fase'], clones, spoken), ('vozes', ['A'], []))
        self.assertIn('Defina a voz para speaker A, B em ', result['pendencia'])
        saved = A.load(self.out)['config']
        self.assertEqual((saved['vozes'], saved['clonar'], saved['mesma_voz']), ({}, [], {}))
        self.assertEqual(saved['voz_bloqueada'], ['A', 'B'])

    def bank(self, account):
        """Liga o banco de vozes numa pasta de teste, com a conta simulada em `account` (voz -> espera verificação)."""
        listed = lambda provider, refresh=False: [{'id': i, 'nome': 'Voz ' + i, **({'verificar': True} if check else {})} for i, check in account.items()]
        ana = np.array([1, 0], dtype=np.float32)
        for mock in (patch.object(BV, 'file', return_value=self.out.parent / 'banco.json'), patch.object(BV, 'seed'),
                     patch.object(BV, 'KEEP_S', 0), patch.object(BV, 'HEAR_S', 0), patch.object(CA, 'available', return_value=True),
                     patch.object(CA, 'voice', return_value=ana), patch.object(CA, 'one_person', return_value=ana),
                     patch.object(V, 'account_voices', side_effect=listed)):
            mock.start()
            self.addCleanup(mock.stop)

    def test_voice_waiting_for_verification_is_offered_and_works_after_it_without_another_clone(self):
        voice = 'VozDaAna000000000001'
        account = {voice: True}
        self.bank(account)
        self.prepare()
        result, clones, _ = self.execute(clone=lambda name: (voice, True))
        self.assertEqual((result['fase'], len(clones)), ('vozes', 1), result)
        self.assertIn('exigem verificação', result['pendencia'])
        review = E.review_for(self.out, result['pendencia'])
        self.assertEqual({(c['atual'], c['verificar'], c['clonavel']) for c in review['speakers']}, {(voice, 'Voz ' + voice, False)}, review)
        answer = {'vozes': {c['speaker']: voice for c in review['speakers']}}
        with patch.object(A, 'submit'):
            with self.assertRaisesRegex(ValueError, 'ainda pede a verificação'):
                E.apply_review(self.out, 'vozes', answer)
            account[voice] = False
            E.apply_review(self.out, 'vozes', answer)
        result, clones, spoken = self.execute()
        self.assertEqual((result['fase'], clones, set(spoken)), ('takes', [], {voice}), result)
        self.assertEqual(BV.load()[0]['situacao'], 'pronta')

    def test_next_vsl_uses_the_same_voice_without_any_clone(self):
        self.bank({'velha': False})
        self.prepare()
        BV.save([{'provider': 'elevenlabs', 'voz': 'velha', 'vetor': [1, 0], 'situacao': 'pronta', 'vsl': 'VSL 1', 'usada': 1}])
        result, clones, spoken = self.execute()
        self.assertEqual((result['fase'], clones, set(spoken)), ('takes', [], {'velha'}), result)
        self.assertIn('voz já usada em VSL 1', VA.summary(A.load(self.out)['vozes_escolhidas']))

    def test_prepared_vsl_warns_before_spending(self):
        self.bank({'velha': True})
        self.prepare()
        BV.save([{'provider': 'elevenlabs', 'voz': 'velha', 'vetor': [1, 0], 'situacao': 'verificar', 'vsl': 'VSL 1', 'usada': 1}])
        config = A.load(self.out)['config']
        before = json.dumps(config, sort_keys=True)
        self.assertEqual(A.voices_ahead(self.job(), self.out, config, T.load(self.out)), ['A', 'B'])
        self.assertEqual(json.dumps(config, sort_keys=True), before, 'só avisa, não escolhe')

    def test_lent_voice_refused_marks_the_owner_too(self):
        blocked = V.Refused(V.REFUSALS['detected_blocked_voice'][0] + ' (HTTP 403 · detected_blocked_voice)', 403, 'detected_blocked_voice')
        self.prepare({'A': 'voice_a'})

        def refuse(voice):
            raise blocked
        result, clones, _ = self.execute(speech=refuse)
        self.assertEqual((result['fase'], clones), ('vozes', []))
        self.assertEqual(A.load(self.out)['config']['clone_recusado'], ['A', 'B'])

    def test_line_made_again_after_the_text_check_uses_the_new_clone(self):
        from plataforma import conferencia_falas as CFA
        self.prepare(lengths=(60, 60), near=.1)
        row = T.load(self.out)['itens'][0]
        with patch.object(CFA, 'check', side_effect=[{row['id']: 'ouvi outra coisa'}, {}]):
            result, clones, spoken = self.execute()
        self.assertEqual(result['fase'], 'takes', result)
        self.assertEqual(sorted(clones), ['A', 'B'], 'regerar a fala não cria outro clone na conta')
        self.assertEqual(spoken[-1], A.load(self.out)['config']['vozes'][row['speaker']])

    def test_turned_off_in_settings_asks_for_every_speaker(self):
        self.prepare(escolher_vozes=False)
        result, clones, _ = self.execute()
        self.assertEqual((result['fase'], clones), ('vozes', []))
        self.assertIn('Defina a voz para speaker A, B em ', result['pendencia'])
        self.assertIs(E.DEFAULTS['escolher_vozes'], True)
        self.assertIs(A.validate({'pasta': str(self.library), 'autoriza': True, 'escolher_vozes': False}, False)['escolher_vozes'], False)
        self.assertIs(E.automatic_config({}, {**E.DEFAULTS, 'escolher_vozes': False})['escolher_vozes'], False)

    def test_short_samples_of_one_person_are_joined_for_the_clone(self):
        self.prepare(lengths=(3.5, 3))
        result, clones, _ = self.execute()
        self.assertEqual(result['fase'], 'takes', result)
        self.assertEqual(len(clones), 1)
        self.assertTrue(clones[0].startswith('juntas_'))
        file = self.out / A.load(self.out)['config']['amostras_juntas']['A']
        self.assertAlmostEqual(T.probe(file)['duration'], 2 * T.probe(self.tts)['duration'], delta=.2)


# Só os testes novos: os herdados já rodam em test_automatico.
for name in dir(base.AutomaticFlowTests):
    if name.startswith('test_') and name not in FlowTests.__dict__:
        setattr(FlowTests, name, None)

if __name__ == '__main__':
    unittest.main()
