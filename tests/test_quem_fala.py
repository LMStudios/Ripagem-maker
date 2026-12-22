"""Quem fala em cada trecho. As vozes são simuladas: cada pessoa é uma direção, e nenhum modelo é baixado."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

import test_automatico as base
from plataforma import (automatico as A, comparar_amostras as CA, editorial as ED, esteira as E, ml_core as M,
                        quem_fala as QF, trocas as T, vozes as V)

PEOPLE = {name: np.eye(8)[i] for i, name in enumerate(['narrador', 'apresentadora', 'medico', 'cliente', 'mulher', 'homem'])}
# Outra pessoa de timbre próximo do narrador: .55 fica entre "é ele" e "não é".
PEOPLE['parecida'] = np.array([.55, 0, 0, 0, 0, 0, .835, 0])


class Job:
    cancel, proc, step = False, None, ''

    def __init__(self):
        self.log = []


def track(who):
    """Áudio simulado: `who` são (início, fim, pessoa) em segundos."""
    class Fake:
        def __init__(self, job, src):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def voice(self, start, length, most=12):
            length = min(length, most)
            if length < 1.2:
                return None
            total = sum((max(0, min(b, start + length) - max(a, start)) * PEOPLE[p] for a, b, p in who), np.zeros(8))
            size = float(np.linalg.norm(total))
            return total / size if size > .3 else None
    return Fake


class Case(unittest.TestCase):
    """VSL: (speaker da transcrição, pessoa real, início, fim, texto, troca?) por frase."""
    SCENE = [('A', 'narrador', 0, 10, 'Long story about my life.', False),
             ('A', 'narrador', 10, 14, 'Oldbrand is my formula.', True),
             ('A', 'cliente', 20, 24, 'I was tired every day.', False),
             ('A', 'cliente', 24, 28, 'Oldbrand saved my marriage.', True),
             ('A', 'cliente', 28, 33, 'My husband noticed it.', False),
             ('A', 'narrador', 40, 60, 'And that is why I made it.', False),
             ('B', 'apresentadora', 60, 75, 'Tell us more, doctor.', False)]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)
        (self.out / 'fonte.mp4').write_bytes(b'x')
        for target, name, value in ((CA, 'ensure_model', None), (T, 'source', self.out / 'fonte.mp4')):
            mock = patch.object(target, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)
        self.scene(self.SCENE)

    def scene(self, lines, **row):
        speeches = []
        for label, _, a, b, text, _ in lines:
            words = text.split()
            step = (b - a) * 1000 / len(words)
            words = [{'text': w, 'start': int(a * 1000 + i * step), 'end': int(a * 1000 + (i + 1) * step), 'speaker': label}
                     for i, w in enumerate(words)]
            if speeches and speeches[-1]['speaker'] == label and a * 1000 - speeches[-1]['end'] < 100:
                speeches[-1]['words'] += words
                speeches[-1]['end'] = b * 1000
            else:
                speeches.append({'speaker': label, 'start': a * 1000, 'end': b * 1000, 'words': words})
        T.write(self.out / 'transcricao_bruta.json', {'utterances': speeches})
        rows = [{'id': f'f{int(a)}', 'inicio_ms': int(a * 1000), 'fim_ms': int(b * 1000), 'duracao_s': b - a, 'original': text, 'novo': text,
                 'speaker': label, 'speaker_pendente': False, 'speaker_aviso': '', 'aprovado': True} | row
                for label, _, a, b, text, swap in lines if swap]
        T.write(T.plan_path(self.out), {'speakers': sorted({x[0] for x in lines}), 'itens': rows, 'samples': {}, 'revisao': 'x'})
        fake = patch.object(QF, 'Track', track([(a, b, who) for _, who, a, b, *_ in lines]))
        fake.start()
        self.addCleanup(fake.stop)

    def change(self, rid, **values):
        plan = T.load(self.out)
        next(r for r in plan['itens'] if r['id'] == rid).update(values)
        T.write(T.plan_path(self.out), plan)

    def row(self, rid):
        return next(r for r in T.load(self.out)['itens'] if r['id'] == rid)

    def resolve(self, **options):
        return QF.resolve(Job(), self.out, **options)


class ResolveTests(Case):
    def test_testimonial_inside_the_narrator_becomes_its_own_person(self):
        found = self.resolve()
        self.assertEqual([(m['id'], m['de'], m['para'], m['nova']) for m in found['mudou']], [('f24', 'A', 'C', True)])
        self.assertEqual(found['duvidas'], [])
        row = self.row('f24')
        self.assertEqual((row['speaker'], row['speaker_de'], row['speaker_pendente']), ('C', 'A', False))
        self.assertEqual(self.row('f10')['speaker'], 'A')
        plan = T.load(self.out)
        self.assertEqual(plan['speakers'], ['A', 'B', 'C'])
        self.assertIsNone(plan['revisao'], 'a conferência das falas precisa ser refeita')
        self.assertEqual(QF.people(self.out), {'C': [[20, 4], [24, 4], [28, 5]]}, 'a amostra usa as frases vizinhas da mesma pessoa')
        self.assertEqual(self.resolve(), {'mudou': [], 'duvidas': []}, 'não confere de novo o que já conferiu')

    def test_line_goes_to_the_speaker_who_is_talking(self):
        self.scene([*self.SCENE, ('A', 'apresentadora', 80, 84, 'What about Oldbrand, doctor?', True)])
        moved = {m['id']: (m['para'], m['nova']) for m in self.resolve()['mudou']}
        self.assertEqual(moved['f80'], ('B', False))

    def test_same_person_gets_one_letter_and_another_person_the_next(self):
        self.scene([*self.SCENE, ('B', 'cliente', 90, 94, 'Oldbrand works for him too.', True),
                    ('B', 'homem', 100, 105, 'Oldbrand gave me energy.', True)])
        self.assertEqual({m['id']: m['para'] for m in self.resolve()['mudou']}, {'f24': 'C', 'f90': 'C', 'f100': 'D'})

    def test_short_question_between_two_answers_stays_with_who_asked(self):
        # JellyGen 35:07: "And with Gelagen?" é da apresentadora; a cliente fala antes e depois.
        self.scene([*self.SCENE, ('A', 'cliente', 80, 86, 'I was scared of the mirror.', False),
                    ('B', 'apresentadora', 86, 86.9, 'And with Oldbrand?', True),
                    ('A', 'cliente', 87, 91, 'It firmed up in weeks.', False)])
        found = self.resolve()
        self.assertNotIn('f86', [m['id'] for m in found['mudou']] + found['duvidas'])
        self.assertEqual(self.row('f86')['speaker'], 'B')

    def test_short_sentence_follows_the_neighbours_of_the_same_speech(self):
        self.scene([*self.SCENE[:4], ('A', 'cliente', 28, 29, 'Oldbrand did it.', True), *self.SCENE[5:]])
        self.assertEqual({m['id']: m['para'] for m in self.resolve()['mudou']}, {'f24': 'C', 'f28': 'C'})

    def test_similar_voice_is_a_question_with_the_reason(self):
        for label, sentence in (('A', 'lembra a do speaker A'), ('B', 'parece ser do speaker A, não do B')):
            with self.subTest(label):
                self.scene([*self.SCENE, (label, 'parecida', 200, 206, 'Oldbrand saved my marriage.', True)])
                found = self.resolve()
                self.assertEqual((['f24'], ['f200']), ([m['id'] for m in found['mudou']], found['duvidas']))
                row = self.row('f200')
                self.assertEqual((row['speaker'], row['speaker_sugerido'], row['speaker_pendente']), (label, 'A', True))
                self.assertIn(sentence, row['speaker_aviso'])
                with self.assertRaisesRegex(ValueError, 'speaker a confirmar'):
                    T.approved(T.load(self.out))

    def test_one_second_of_voice_does_not_create_a_person(self):
        self.scene([*self.SCENE, ('B', 'homem', 200, 201.3, 'Oldbrand works.', True)])
        found = self.resolve()
        self.assertEqual(found['duvidas'], ['f200'])
        self.assertIn('curta demais', self.row('f200')['speaker_aviso'])

    def test_two_people_in_one_line_stay_with_the_editor(self):
        self.scene(self.SCENE)
        self.change('f24', speaker='A_CONFIRMAR', speaker_pendente=True, speaker_aviso='Há mais de um speaker neste trecho.', inicio_ms=58000, fim_ms=63000, duracao_s=5)
        self.assertEqual(self.resolve()['duvidas'], ['f24'])
        row = self.row('f24')
        self.assertEqual((row['speaker'], row['speaker_pendente'], row['speaker_aviso']), ('A_CONFIRMAR', True, 'Há mais de um speaker neste trecho.'))
        self.assertNotIn('speaker_sugerido', row)
        self.assertEqual(self.resolve()['duvidas'], [], 'a mesma dúvida não é conferida a cada retomada')

    def test_two_labels_with_one_voice_are_resolved(self):
        self.scene([*self.SCENE, ('A', 'mulher', 80, 83, 'My doctor told me', False), ('B', 'mulher', 83, 86, 'about Oldbrand last year.', False)])
        self.change('f24', speaker='A_CONFIRMAR', speaker_pendente=True, speaker_aviso='Há mais de um speaker', inicio_ms=80000, fim_ms=86000, duracao_s=6)
        found = self.resolve()
        self.assertEqual([(m['de'], m['para']) for m in found['mudou']], [('A_CONFIRMAR', 'C')])
        self.assertNotIn('A_CONFIRMAR', T.load(self.out)['speakers'])

    def test_editor_choice_and_paid_audio_never_change(self):
        for values in ({'speaker_confirmado': True}, {'audio': {'fit': 'x.wav'}}, {'aprovado': False}):
            with self.subTest(values):
                self.scene(self.SCENE)
                self.change('f24', **values)
                self.assertEqual(self.resolve()['mudou'], [])
                self.assertEqual(self.row('f24')['speaker'], 'A')

    def test_old_false_warning_is_cleared(self):
        self.change('f10', speaker_pendente=True, speaker_sugerido='A', voz_conferida='A', voz_versao='voz-2',
                    speaker_aviso='Há vozes parecidas neste trecho. Ouça a fala e a amostra antes de confirmar.')
        self.resolve()
        row = self.row('f10')
        self.assertEqual((row['speaker'], row['speaker_pendente'], row['speaker_aviso']), ('A', False, ''))
        self.assertNotIn('speaker_sugerido', row)

    def test_manual_flow_only_warns(self):
        found = self.resolve(apply=False)
        self.assertEqual((found['mudou'], found['duvidas']), ([], ['f24']))
        row = self.row('f24')
        self.assertEqual((row['speaker'], row['speaker_pendente'], row['speaker_sugerido']), ('A', True, 'A'))
        self.assertIn('não combina com nenhum speaker', row['speaker_aviso'])
        self.assertEqual(self.resolve(apply=False)['duvidas'], [], 'o mesmo aviso não é refeito')
        with self.assertRaisesRegex(ValueError, 'Há vozes parecidas'):
            self.change('f24', speaker_pendente=False, voz_versao='')
            T.check_generation_voices(Job(), self.out, T.load(self.out)['itens'])

    def test_automation_still_fixes_what_the_manual_flow_only_warned(self):
        self.resolve(apply=False)
        self.assertEqual([m['para'] for m in self.resolve()['mudou']], ['C'])
        self.assertEqual((self.row('f24')['speaker_pendente'], self.row('f24')['speaker_aviso']), (False, ''))

    def test_stale_sample_is_rebuilt_but_the_imported_one_stays(self):
        for origin, kept in (('', False), ('importada', True)):
            with self.subTest(origin):
                self.scene(self.SCENE)
                plan = T.load(self.out)
                plan['samples'] = {'A': {'arquivo': 'a.mp3', 'origem': origin}, 'B': {'arquivo': 'b.mp3'}}
                T.write(T.plan_path(self.out), plan)
                self.resolve()
                self.assertEqual('A' in T.load(self.out)['samples'], kept)
                self.assertIn('B', T.load(self.out)['samples'])

    def test_letter_survives_when_the_text_changes(self):
        self.resolve()
        # A lista foi remontada com outro texto: a fala volta com o speaker da transcrição.
        self.change('f24', speaker='A', voz_versao='', voz_conferida='')
        self.assertEqual([(m['para'], m['nova']) for m in self.resolve()['mudou']], [('C', False)])
        self.assertEqual(list(QF.people(self.out)), ['C'])

    def test_new_transcription_forgets_the_people(self):
        self.resolve()
        data = json.loads((self.out / 'transcricao_bruta.json').read_text())
        data['texto'] = 'outra chave não muda nada'
        T.write(self.out / 'transcricao_bruta.json', data)
        self.assertEqual(list(QF.people(self.out)), ['C'])
        data['utterances'][0]['end'] += 10
        T.write(self.out / 'transcricao_bruta.json', data)
        self.assertEqual(QF.people(self.out), {})

    def test_without_the_model_the_old_check_still_runs(self):
        job = Job()
        with patch.object(CA, 'ensure_model', side_effect=OSError('sem internet')):
            self.assertIsNone(QF.resolve(job, self.out))
        self.assertIn('sem internet', job.log[-1])
        self.assertEqual(self.row('f24')['speaker'], 'A')

        class Profiles:
            ok = True
            suggest = staticmethod(lambda vector, speaker: 'B')
            stranger = ambiguous = staticmethod(lambda vector, speaker: False)
        from plataforma import perfil_voz as PV
        with patch.object(CA, 'ensure_model', side_effect=OSError('sem internet')), patch.object(PV, 'build', return_value=(Profiles, {})), \
             patch.object(PV, 'decode'), patch.object(PV, 'features'), self.assertRaisesRegex(ValueError, 'Há vozes parecidas'):
            T.check_generation_voices(Job(), self.out, T.load(self.out)['itens'])
        self.assertEqual(self.row('f24')['voz_versao'], 'voz-2')

    def test_cancel_is_not_swallowed(self):
        with patch.object(CA, 'ensure_model', side_effect=M.Cancelled()), self.assertRaises(M.Cancelled):
            self.resolve()

    def test_speaker_created_by_the_editor_uses_the_neighbours_as_sample(self):
        ED.assign(self.out, {'speaker': 'DEPO_01', 'ids': ['f24']})
        spoken = json.loads((self.out / 'transcricao_bruta.json').read_text())['utterances']
        found = QF.excerpts(Job(), self.out, T.load(self.out), spoken, {'DEPO_01'})
        self.assertEqual(sorted(found['DEPO_01']), [(20, 4), (24, 4), (28, 5)])

    def test_summary_tells_what_changed(self):
        moves = [{'id': 'a', 'inicio_ms': 2266000, 'de': 'G', 'para': 'I', 'nova': True}, {'id': 'b', 'inicio_ms': 2581000, 'de': 'E', 'para': 'C', 'nova': False}]
        self.assertEqual(QF.summary(moves), '2 falas corrigidas · 1 pessoa separada: 37:46 G → I, 43:01 E → C')
        self.assertEqual(QF.summary(moves[1:]), '1 fala corrigida: 43:01 E → C')
        self.assertEqual(QF.summary([]), '')

    def test_onnxruntime_telemetry_is_off(self):
        self.assertEqual(os.environ.get('ORT_DISABLE_TELEMETRY'), '1')

    def test_next_letters(self):
        self.assertEqual(ED.next_speakers(['A', 'B', 'DEPO_01'], 2), ['C', 'D'])
        self.assertEqual(ED.next_speakers(['A', 'Z'], 2), ['AA', 'AB'])


class FlowTests(base.AutomaticFlowTests):
    """A automação inteira: a transcrição pôs as duas falas no speaker A, mas a segunda é de outra pessoa."""
    __test__ = True

    def prepare(self, second):
        raw = {'utterances': [
            {'speaker': 'A', 'start': 0, 'end': 3500, 'words': [{'text': 'Oldbrand', 'start': 1000, 'end': 2000, 'speaker': 'A'}, {'text': 'works.', 'start': 2000, 'end': 3000, 'speaker': 'A'}]},
            {'speaker': 'A', 'start': 4000, 'end': 8000, 'words': [{'text': 'Try', 'start': 5000, 'end': 6000, 'speaker': 'A'}, {'text': 'Oldbrand.', 'start': 6000, 'end': 7000, 'speaker': 'A'}]}]}
        raw['words'] = [w for u in raw['utterances'] for w in u['words']]
        T.write(self.out / 'transcricao_bruta.json', raw)
        frases = json.loads((self.out / 'frases_TEST.json').read_text())
        for phrase in frases['frases']:
            phrase['speaker'] = 'A'
        T.write(self.out / 'frases_TEST.json', frases)
        T.plan_path(self.out).unlink()
        state = A.load(self.out)
        state['config']['vozes'] = {'A': 'voz_do_narrador'}
        T.write(A.path(self.out), state)
        for target, name, value in ((CA, 'ensure_model', None), (CA, 'comparar', {'A': {'B': .1}, 'B': {'A': .1}})):
            mock = patch.object(target, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)
        for mock in (patch.object(QF, 'Track', track([(0, 3.5, 'narrador'), (4, 8, second)])),
                     patch.object(CA, 'mesma_pessoa', return_value=None)):
            mock.start()
            self.addCleanup(mock.stop)

    def execute(self):
        spoken, job = [], self.job()

        def say(provider, key, voice, text, model, *args, **kwargs):
            spoken.append((voice, text))
            return self.tts.read_bytes()

        with patch.object(M, 'JOBS', {job.id: job}), patch.object(V, 'validate', return_value='TEST_ONLY'), \
             patch.object(V, 'clone', return_value=('clone_novo', False)) as clone, patch.object(V, 'speech', side_effect=say), \
             patch.object(A, '_visual_read', side_effect=ValueError('PAROU NOS TAKES')):
            return A.run(job, self.out), clone, dict(spoken)

    def test_testimonial_is_not_spoken_by_the_narrator(self):
        self.prepare('cliente')
        result, clone, _ = self.execute()
        plan, state = T.load(self.out), A.load(self.out)
        self.assertEqual([r['speaker'] for r in plan['itens']], ['A', 'B'], result)
        self.assertEqual([(m['de'], m['para'], m['nova']) for m in state['speakers_corrigidos']], [('A', 'B', True)])
        # A amostra de 2 s da VSL sintética não dá para clonar: pergunta a voz, em vez de usar a do narrador.
        self.assertEqual(state['fase'], 'vozes', result)
        self.assertIn('B', state['duvidas_voz'])
        clone.assert_not_called()

    def test_rebuilt_list_keeps_the_person(self):
        self.prepare('cliente')
        self.execute()
        plan = T.build(self.out, 'Oldbrand')
        self.assertEqual([(r['speaker'], r['speaker_pendente']) for r in plan['itens']], [('A', False), ('B', False)])
        self.assertEqual(QF.resolve(Job(), self.out, apply=False), {'mudou': [], 'duvidas': []})

    def test_right_speaker_goes_straight_to_the_voices(self):
        self.prepare('narrador')
        result, _, spoken = self.execute()
        self.assertEqual(A.load(self.out)['fase'], 'takes', result)
        self.assertEqual(set(spoken), {'voz_do_narrador'})
        self.assertNotIn('speakers_corrigidos', A.load(self.out))

    def test_doubt_opens_the_card_with_samples_and_the_reason(self):
        self.prepare('parecida')
        with patch.object(QF, 'REACH_S', 0):  # sem frases vizinhas para tirar a dúvida
            _, _, spoken = self.execute()
        self.assertEqual(spoken, {}, 'nada é gerado enquanto há dúvida')
        state = A.load(self.out)
        self.assertIn('speaker a confirmar', state['mensagem'])
        card = E.review_for(self.out, state['mensagem'])
        self.assertEqual((card['tipo'], card['titulo'], card['novos_disponiveis']), ('speakers', 'Confirme quem fala em 1 trecho.', ['B']))
        self.assertIn('lembra a do speaker A', card['itens'][0]['aviso'])
        self.assertTrue(card['speakers'][0]['amostra'], 'o editor compara com a amostra')


# Só os testes novos: os herdados já rodam em test_automatico.
for name in dir(base.AutomaticFlowTests):
    if name.startswith('test_') and name not in FlowTests.__dict__:
        setattr(FlowTests, name, None)

if __name__ == '__main__':
    unittest.main()
