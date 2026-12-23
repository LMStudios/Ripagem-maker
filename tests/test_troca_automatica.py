"""Menos paradas e texto mais limpo: forma detectada sozinha, nome, preço dentro da fala, vozes e alertas numa tela só."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_coerencia as TC
import test_esteira as TE
from test_kits_otimizacao import raw
from plataforma import automatico as A, coerencia as CO, conferencia_falas as CF, esteira as E, fichas as FI, kits_otimizacao as K
from plataforma import mencoes as MC, nome_produto as NP, ofertas as O, perfil_voz as PV, trocas as T, valores as V


class NameTests(unittest.TestCase):
    def test_new_name_containing_the_old_one_is_not_doubled(self):
        self.assertEqual(MC.swap_name('GLYCORESET PRO works. GlycoReset works.', ['GlycoReset'], 'GLYCORESET PRO'), 'GLYCORESET PRO works. GLYCORESET PRO works.')

    def test_article_of_the_old_form_leaves_with_the_name(self):
        self.assertEqual(MC.swap_name('With the GL Patch you sleep.', ['GL Patch'], 'NOVA'), 'With NOVA you sleep.')
        self.assertEqual(MC.swap_name('Start the GL Patch treatment.', ['GL Patch'], 'NOVA'), 'Start the NOVA treatment.')

    def test_known_drug_is_never_a_spelling_of_the_product(self):
        self.assertEqual(MC.names('GL Patch', 'GL patch pro, Ozempic, Metformin'), ['GL Patch', 'GL patch pro'])
        self.assertNotIn('Ozempic', NP.clean_spellings(['Ozempic', 'Gee El Patch'], 'GL Patch'))


class PriceTests(unittest.TestCase):
    TASK = '2/3/6 para 2/3/6 (79/69/49 - 158/207/294)'

    def preview(self, *lines):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            (out / 'trocas').mkdir()
            (out / 'transcricao_bruta.json').write_text(json.dumps(raw([(line, 'A') for line in lines])))
            T.write(T.plan_path(out), {'produto': 'Velho', 'produto_novo': 'Novo', 'itens': [], 'forma': {}})
            with patch.object(O, 'fingerprint', return_value='f'):
                return O.preview(out, {'demanda': self.TASK}, V.RX_PRICE, V.price_key, combined=True)

    def test_only_the_number_changes_inside_the_original_sentence(self):
        blocks = self.preview('The 2-bottle kit is $89 per bottle.', 'The 3-bottle kit is $79 per bottle.', 'The 6-bottle kit drops to $59 per bottle, and shipping is on us.',
                              'When that number hits zero, the price snaps back to $99.')['blocos']
        texts = {b['text']: b['novo'] for b in blocks}
        self.assertEqual(texts['The 6-bottle kit drops to $59 per bottle, and shipping is on us.'], 'The 6-bottle kit drops to $49 per bottle, and shipping is on us.')
        self.assertNotIn('When that number hits zero, the price snaps back to $99.', texts)

    def test_launch_price_is_history(self):
        blocks = self.preview('When we first launched, the 6-bottle kit was $185 per bottle.', 'Today the 6-bottle kit is $59 per bottle.')['blocos']
        self.assertEqual([b['novo'] for b in blocks if '$185' in b['text']], [])

    def test_loose_bottle_outside_the_task_keeps_its_price_without_stopping(self):
        def adapt(price):
            return K.adapt(raw([(f'A single bottle is {price} at retail, but the 6-bottle kit drops to $59 per bottle.', 'A')]),
                           K.parse_task('Valores: 2/3/6 → [79-69-49]'), O.sentences, insert_kits=False)
        result = adapt('$79')
        self.assertEqual([b['novo'] for b in result['blocos']], ['A single bottle is $79 at retail, but the 6-bottle kit drops to $49 per bottle.'])
        self.assertIn('frasco avulso', result['revisar'][0]['motivo'])
        with self.assertRaisesRegex(ValueError, 'não está na task'):
            adapt('$39')  # avulso mais barato que o kit novo: a oferta deixaria de fazer sentido, o editor decide

    def test_difference_between_kits_follows_the_new_offer(self):
        lines = ('Two bottles cost just $89, and one bottle costs $79.', 'For just $10 more, you get the second bottle.',
                 'And for another $10, you unlock the complete three-bottle protocol.', 'The 6-bottle kit is $59 per bottle.')
        blocks = K.adapt(raw([(x, 'A') for x in lines]), K.parse_task('Valores: 2/3/6 → [79-69-49]'), O.sentences, insert_kits=False)['blocos']
        self.assertEqual([b['novo'] for b in blocks][1:3], ['For just $79 more, you get the second bottle.',
                                                          'And for another $49, you unlock the complete three-bottle protocol.'])

    def test_bonus_and_other_treatments_are_not_the_offer(self):
        script = [{'texto': t} for t in ('The 6-bottle kit is $49 per bottle.', 'Bonus 1, the Cookbook.', 'Normally $67, yours free.', 'A dietitian costs $300 a session.', 'It was $69 per bottle.')]
        self.assertEqual([CO.other_price(script, i, 'Novo') for i in range(5)], [False, True, True, True, False])


class SheetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for item in (patch.dict(os.environ, {'RIPAGEM_FICHAS': str(self.root / 'fichas')}), patch.object(FI, 'sync_later')):
            item.start()
            self.addCleanup(item.stop)

    def video(self, *lines):
        out = self.root / 'projeto'
        out.mkdir(exist_ok=True)
        words, _ = TC.words(lines)
        (out / 'transcricao_bruta.json').write_text(json.dumps({'words': words}))
        return out

    CAPSULE = ('Take one capsule every morning.', 'Each capsule has the full dose.', 'Just swallow one capsule with water.', 'Our capsules are made in the USA.')

    def test_known_form_different_from_the_video_turns_the_change_on(self):
        FI.save('Nova', {'forma': 'dropper'})
        form = A.discover_form(self.video(*self.CAPSULE), {}, 'Nova')
        self.assertEqual((form['ativo'], form['origem'], form['destino']), (True, 'capsule', 'dropper'))

    def test_same_form_unknown_form_or_editor_choice_change_nothing(self):
        out = self.video(*self.CAPSULE)
        self.assertIsNone(A.discover_form(out, {}, 'Nova'), 'sem forma conhecida')
        FI.save('Nova', {'forma': 'capsule'})
        self.assertIsNone(A.discover_form(out, {}, 'Nova'), 'mesma forma')
        FI.save('Outra', {'forma': 'dropper'})
        self.assertIsNone(A.discover_form(out, {'manter_uso': True}, 'Outra'), 'o editor pediu para trocar só o nome')

    def test_question_disappears_after_the_product_form_is_known(self):
        self.assertTrue(E.usage_question_open({'produto_novo': 'Nova'}))
        FI.save('Nova', {'forma': 'dropper'})
        self.assertFalse(E.usage_question_open({'produto_novo': 'Nova'}))


class QuestionTests(TE.FlowTests):
    """Uma pergunta só, com uma resposta que vale para as próximas VSLs do produto."""

    def test_one_answer_starts_the_job_and_is_remembered(self):
        with patch.dict(os.environ, {'RIPAGEM_FICHAS': str(self.root / 'fichas')}), patch.object(FI, 'sync_later'):
            video = self.root / 'v.mp4'
            TE.make_video(video)
            E.preferences({'autoriza_consumo': True})
            did = E.add(f'Produto novo: Nova\nArquivo: {video}')['id']
            E.act(did, 'abrir')
            with self.assertRaisesRegex(ValueError, 'forma do produto novo'):
                E.act(did, 'dados', {'valores': {'troca_uso': 'auto'}})
            E.act(did, 'dados', {'valores': {'troca_uso': 'auto', 'forma_destino': 'dropper'}})
            self.wait_prepare(did)
            config = self.started[0][3]['automatico']
            self.assertEqual((config['forma_nova'], bool(config.get('manter_uso'))), ('dropper', False))
            self.assertEqual(FI.get('Nova')['forma'], 'dropper')
            self.assertFalse(E.usage_question_open({'produto_novo': 'Nova'}), 'a próxima VSL não pergunta')


for name in [n for n in dir(TE.FlowTests) if n.startswith('test_')]:
    setattr(QuestionTests, name, None)  # só reaproveita a preparação, não repete a suíte da esteira


class VoiceTests(unittest.TestCase):
    def profiles(self, centers):
        import numpy as np
        prof = PV.Profiles.__new__(PV.Profiles)
        prof.ok, prof.scale = True, np.ones(2)
        prof.center = {k: np.array(v, float) for k, v in centers.items()}
        prof.spread = {k: .4 for k in centers}
        return prof

    def test_same_person_split_in_two_speakers_is_not_a_doubt(self):
        import numpy as np
        between = np.array([.3, .3])
        self.assertFalse(self.profiles({'A': [0, 0], 'H': [.6, .6]}).ambiguous(between, 'A'))
        self.assertTrue(self.profiles({'A': [0, 0], 'B': [1.4, 1.4]}).ambiguous(np.array([.7, .7]), 'A'))

    def test_sentence_inside_a_long_speech_keeps_the_speaker(self):
        row = {'speaker': 'A', 'inicio_ms': 5000, 'fim_ms': 7000}
        self.assertTrue(T._long_speech(row, [{'speaker': 'A', 'start': 0, 'end': 60000}]))
        self.assertFalse(T._long_speech(row, [{'speaker': 'A', 'start': 4900, 'end': 7100}]))
        self.assertFalse(T._long_speech(row, [{'speaker': 'B', 'start': 0, 'end': 60000}]))

    def test_name_cut_short_is_regenerated_once_but_never_stops_the_job(self):
        found = CF.compare('GLYCORESET PRO works.', 'Glyco Reset works.', 'GLYCORESET PRO')
        self.assertEqual([p['tipo'] for p in found], [CF.SHORT_NAME])
        self.assertEqual(CF.compare('GLYCORESET PRO works.', 'Glycor Set Pro works.', 'GLYCORESET PRO'), [])
        with patch.object(T, 'load') as load:
            CF.flag('x', {'r1': found})
        load.assert_not_called()


class AlertCardTests(TC.Base):
    ALERTS = [{'id': 'a1', 'inicio_ms': 0, 'fim_ms': 500, 'texto': 'Old $89 price', 'motivo': 'Preço antigo.', 'id_fala': 'r1'},
              {'id': 'a2', 'inicio_ms': 0, 'fim_ms': 500, 'texto': 'Old $89 price', 'motivo': 'Kit antigo.', 'id_fala': 'r1'},
              {'id': 'b1', 'inicio_ms': 900, 'fim_ms': 1500, 'texto': 'Take a pill', 'motivo': 'Forma antiga.', 'id_fala': 'r2'}]

    def resolve(self, answers):
        with patch.object(CO, 'check', return_value={'pendencias': self.ALERTS}), patch.object(T, 'load', return_value={'itens': []}), \
                patch.object(CO, 'ignore') as ignore, patch.object(T, 'save') as save:
            E._resolve_script_alerts(self.out, {'alertas': answers})
        return [c.args[1] for c in ignore.call_args_list], [c.args[1] for c in save.call_args_list]

    def test_all_answers_are_saved_at_once(self):
        kept, edited = self.resolve([{'alerta': 'a1', 'decisao': 'manter'}, {'alerta': 'b1', 'decisao': 'editar', 'texto': 'Take the drops'}])
        self.assertEqual(kept, ['a1', 'a2'], 'a mesma frase com dois motivos é respondida uma vez')
        self.assertEqual(edited, [[{'id': 'r2', 'novo': 'Take the drops'}]])

    def test_one_invalid_answer_saves_nothing(self):
        with patch.object(CO, 'ignore') as ignore, patch.object(CO, 'check', return_value={'pendencias': self.ALERTS}), patch.object(T, 'load', return_value={}):
            with self.assertRaisesRegex(ValueError, 'Edite o texto'):
                E._resolve_script_alerts(self.out, {'alertas': [{'alerta': 'a1', 'decisao': 'manter'}, {'alerta': 'b1', 'decisao': 'editar', 'texto': 'Take a pill'}]})
        ignore.assert_not_called()


if __name__ == '__main__':
    unittest.main()
