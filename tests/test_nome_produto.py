"""O nome do produto antigo é confirmado ANTES da busca das frases (caso real: Eregummy escrito 'Arigami' pela transcrição)."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import test_esteira as esteira_base
from plataforma import (armazenamento as STORAGE, automatico as A, deteccao_visual as DV, esteira as E, fichas as FI,
                        mencoes as MC, ml_core as M, nome_produto as NP, produto_detectado as PD, projetos as PROJ,
                        trocas as T)

STORY = ("My name is Robert and I was sixty two years old when my wife Linda stopped looking at me. "
         "I felt ashamed every single night. I tried the blue pill and it gave me headaches. "
         "Then I met Doctor Hamilton at the clinic in Ohio. He told me about a tiny gummy discovered by a team of scientists. "
         "It targets the real root cause of weak erections, the blood flow in the penile chamber. ")
SENTENCES = [
    "That is why I created {P}.", "Two bottles of {P} changed my life.", "{P} works in just minutes.",
    "Men are taking {P} every morning.", "You can order {P} today with a discount.",
    "Every bottle of {P} contains thirty gummies.", "Thousands of men already tried {P} and loved it.",
    "Click the button below to get {P} now.", "With {P} you will feel like twenty again.",
    "Six bottles of {P} is the best deal.", "{P} is backed by a sixty day guarantee.",
    "Secure your supply of {P} before it sells out.",
]
SCENARIOS = {
    'A': ['Arigami', 'Arigami', 'Arigami', 'Eregummy', 'Arigami', 'arigami'],
    'B': ['Arigami'],
    'C': ['Eregummy', 'Eregummy', 'Arigami', 'Eregummy', 'EreGummy', 'Arigami'],
    'D': ['Eregummy', 'EreGummy', 'Ere gummy', 'Eri gummy', 'Arigami', 'arigami', 'Origami', 'Erigami'],
    'E': ['Arigami', 'Origami', 'Arigami', 'Erigami', 'Arigami', 'Eregummy'],
}


def transcript(spellings):
    """Transcrição sintética: a história, e o produto escrito como a transcrição escreveu em cada frase."""
    chunks, truth = [STORY * 3], []
    for k, sentence in enumerate(SENTENCES):
        spelled = spellings[k % len(spellings)]
        text = sentence.format(P=spelled)
        text = text[0].upper() + text[1:]
        chunks.append(text)
        truth.append(text)
        if k % 3 == 2:
            chunks.append(STORY)
    words, ms = [], 0
    for token in ' '.join(chunks).split():
        words.append({'text': token, 'start': ms, 'end': ms + 200, 'speaker': 'A', 'confidence': .9})
        ms += 250
    utterances, current = [], []
    for w in words:
        current.append(w)
        if w['text'].endswith('.'):
            utterances.append(current)
            current = []
    if current:
        utterances.append(current)
    utts = [{'speaker': 'A', 'start': u[0]['start'], 'end': u[-1]['end'], 'text': ' '.join(w['text'] for w in u), 'words': u}
            for u in utterances]
    return {'words': words, 'utterances': utts, 'text': ' '.join(w['text'] for w in words), 'audio_duration': ms / 1000,
            'language_code': 'en'}, truth


def card_sends(suggestion, typed, extra_checked=(), typed_spellings=()):
    """O que o cartão (nome-produto.js read()) manda: nome digitado + valores dos botões marcados, sem o próprio nome."""
    checked = [c for c in NP.chips(suggestion) if c['marcada'] or c['texto'] in extra_checked]
    values = [v for c in checked for v in NP.chip_values(c)] + list(typed_spellings)
    return [v for v in values if MC.compact(v) != MC.compact(typed)]


class Isolated(unittest.TestCase):
    """Ficha do produto num diretório temporário e sem envio à equipe."""

    def setUp(self):
        self._fichas = tempfile.TemporaryDirectory()
        self._patches = [patch.dict(os.environ, {'RIPAGEM_FICHAS': self._fichas.name}), patch.object(FI, 'sync_later')]
        for item in self._patches:
            item.start()

    def tearDown(self):
        for item in reversed(self._patches):
            item.stop()
        self._fichas.cleanup()


class CheckTests(Isolated):
    """Os cenários do caso real: o nome nunca é aceito sozinho e o nome da task é conferido com a transcrição."""

    def detected(self, key):
        suggestion, learned = NP.check(transcript(SCENARIOS[key])[0], {'product': ''})
        self.assertEqual(learned, [])
        self.assertEqual(suggestion['origem'], 'detectado')
        return suggestion

    def test_A_mostly_arigami_without_name_asks_with_the_heard_name(self):
        s = self.detected('A')
        self.assertEqual((s['nome'], s['mencoes']), ('Arigami', 10))
        self.assertEqual(len(s['exemplos']), 3)
        first = s['exemplos'][0]
        # O destaque cobre só o nome: o espaço e a pontuação ficam fora.
        self.assertEqual(first['partes'], [['That is why I created ', False], ['Arigami', True], ['.', False]])
        self.assertIsInstance(first['inicio_ms'], int)

    def test_B_all_arigami_is_never_accepted_alone(self):
        # Antes: needs_confirmation=False e o app aceitava 'Arigami' sozinho.
        d = transcript(SCENARIOS['B'])[0]
        self.assertFalse(PD.needs_confirmation(PD.rank(MC.transcript_words(d))))
        s = self.detected('B')
        self.assertEqual((s['nome'], s['grafias'], s['mencoes']), ('Arigami', [], 12))

    def test_C_mostly_eregummy_suggests_eregummy_with_arigami_as_alternative(self):
        s = self.detected('C')
        self.assertEqual(s['nome'], 'Eregummy')
        chips = NP.chips(s)
        self.assertIn({'texto': 'Arigami', 'marcada': False, 'mencoes': 4}, chips)

    def test_D_full_mix_offers_every_spelling(self):
        s = self.detected('D')
        self.assertEqual(MC.compact(s['nome']), 'eregummy')
        chips = NP.chips(s)
        self.assertEqual([c['texto'] for c in chips], [s['nome'], 'Arigami'])
        # O botão da alternativa busca o grupo inteiro que o detector juntou.
        self.assertEqual(NP.chip_values(chips[1]), ['Arigami', 'Origami', 'Erigami'])
        self.assertFalse(chips[1]['marcada'])

    def test_E_group_spellings_are_checked_chips(self):
        s = self.detected('E')
        self.assertEqual((s['nome'], s['grafias']), ('Arigami', ['Origami', 'Erigami']))
        self.assertEqual(NP.chips(s), [{'texto': 'Arigami', 'marcada': True, 'mencoes': 10, 'nome': True},
                                       {'texto': 'Origami', 'marcada': True}, {'texto': 'Erigami', 'marcada': True}])

    def test_given_eregummy_with_arigami_transcript_asks_and_says_what_was_heard(self):
        d = transcript(SCENARIOS['E'])[0]
        s, _ = NP.check(d, {'product': 'Eregummy', 'squad': 'x'})
        self.assertEqual((s['origem'], s['nome'], s['mencoes']), ('demanda', 'Eregummy', 2))
        self.assertEqual((s['ouvido']['nome'], s['ouvido']['mencoes']), ('Arigami', 10))
        self.assertEqual([(c['texto'], c['marcada']) for c in NP.chips(s)],
                         [('Eregummy', True), ('Arigami', True), ('Origami', True), ('Erigami', True)])
        # Sem nenhuma ocorrência do nome dado também pergunta.
        s, _ = NP.check(transcript(SCENARIOS['B'])[0], {'product': 'Eregummy'})
        self.assertEqual((s['mencoes'], s['ouvido']['nome']), (0, 'Arigami'))
        self.assertEqual(NP.waiting_state({'squad': 'x'}, s)['fonte'], 'task')

    def test_corroborated_name_needs_no_question(self):
        for key, name in (('C', 'Eregummy'), ('D', 'Eregummy'), ('A', 'Arigami'), ('E', 'Arigami')):
            with self.subTest(key):
                self.assertEqual(NP.check(transcript(SCENARIOS[key])[0], {'product': name}), (None, []))
        # Otimização e projeto sem produto: nunca pergunta.
        d = transcript(SCENARIOS['B'])[0]
        self.assertEqual(NP.check(d, {'product': 'Eregummy', 'otimizacao': True}), (None, []))
        self.assertEqual(NP.check(d, None), (None, []))

    def test_spelling_learned_for_the_product_corroborates_the_next_vsl(self):
        d = transcript(SCENARIOS['B'])[0]
        FI.learn_spellings('Eregummy', ['Arigami'])
        self.assertEqual(NP.check(d, {'product': 'Eregummy'}), (None, ['Arigami']))
        # Sem nome: a ficha diz que 'Arigami' é como a transcrição escreve Eregummy.
        s, _ = NP.check(d, {'product': ''})
        self.assertEqual((s['nome'], s['grafias'], s.get('ficha')), ('Eregummy', ['Arigami'], True))


class FindTests(unittest.TestCase):
    def test_correction_with_checked_spellings_finds_every_sentence(self):
        import app
        d, truth = transcript(SCENARIOS['E'])
        rows, _ = app.find_phrases(d, 'Eregummy', 'Arigami, Origami, Erigami', 'NewBrand')
        found = [r['text'] for r in rows]
        self.assertEqual([t for t in truth if not any(t in f for f in found)], [])
        self.assertFalse([r for r in rows if r.get('mencoes_revisar')], 'grafias confirmadas não viram aproximadas')
        self.assertTrue(all('NewBrand' in r['novo'] for r in rows))
        # Mistura completa: a grafia em duas palavras entra digitada pelo editor.
        d, truth = transcript(SCENARIOS['D'])
        rows, _ = app.find_phrases(d, 'Eregummy', 'Arigami, Origami, Erigami, Eri gummy', 'NewBrand')
        found = [r['text'] for r in rows]
        self.assertEqual([t for t in truth if not any(t in f for f in found)], [])
        self.assertFalse([r for r in rows if r.get('mencoes_revisar')])


    def test_card_correction_keeps_what_the_transcript_wrote(self):
        """Caso real: o app sugere 'Arigami', o editor digita 'Eregummy' e não mexe nos botões."""
        import app
        for key in 'ABE':
            with self.subTest(key):
                d, truth = transcript(SCENARIOS[key])
                s, _ = NP.check(d, {'product': ''})
                self.assertEqual(s['nome'], 'Arigami')
                sent = card_sends(s, 'Eregummy')
                self.assertIn('Arigami', sent)
                rows, _ = app.find_phrases(d, 'Eregummy', ', '.join(sent), 'NewBrand')
                found = [r['text'] for r in rows]
                self.assertEqual([t for t in truth if not any(t in f for f in found)], [])
                self.assertFalse([r for r in rows if r.get('mencoes_revisar')])

    def test_checked_alternative_searches_its_whole_group(self):
        import app
        d, truth = transcript(SCENARIOS['D'])
        s, _ = NP.check(d, {'product': ''})
        sent = card_sends(s, s['nome'], extra_checked=('Arigami',))
        self.assertEqual(sent, ['Arigami', 'Origami', 'Erigami'])
        rows, _ = app.find_phrases(d, s['nome'], ', '.join(sent), 'NewBrand')
        found = [r['text'] for r in rows]
        # Só a grafia em duas palavras que o detector não juntou fica de fora; digitada em "Outra grafia", entra.
        self.assertEqual([t for t in truth if not any(t in f for f in found)], [t for t in truth if 'Eri gummy' in t])
        self.assertFalse([r for r in rows if r.get('mencoes_revisar') and 'Erigami' in str(r['mencoes_revisar'])])
        sent = card_sends(s, s['nome'], extra_checked=('Arigami',), typed_spellings=('Eri gummy',))
        rows, _ = app.find_phrases(d, s['nome'], ', '.join(sent), 'NewBrand')
        found = [r['text'] for r in rows]
        self.assertEqual([t for t in truth if not any(t in f for f in found)], [])
        self.assertFalse([r for r in rows if r.get('mencoes_revisar')])

    def test_hidden_group_keys_follow_the_chosen_spellings(self):
        saved = {'nome': 'Arigami', 'grafias': ['Origami'], 'chaves': ['arygami'],
                 'alternativas': [{'nome': 'Brainzen', 'grafias': [], 'chaves': ['breinzen']}]}
        self.assertEqual(NP._hidden_keys(saved, ['Eregummy', 'Arigami']), ['arygami'])
        self.assertEqual(NP._hidden_keys(saved, ['Eregummy']), [])
        self.assertEqual(NP._hidden_keys(saved, ['Brainzen']), ['breinzen'])
        self.assertEqual(NP.clean_spellings(['Arigami, Origami', 'Erigami'], 'Eregummy'), ['Arigami', 'Origami', 'Erigami'])


class RunJobTests(Isolated):
    """run_job: com nome pendente nada é buscado nem montado; a transcrição e o projeto ficam prontos."""

    def setUp(self):
        super().setUp()
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.video = self.root / 'fonte.mp4'
        esteira_base.make_video(self.video)
        self.config = patch.object(STORAGE, 'CONFIG', self.root / 'ajustes.json')
        self.config.start()
        self.projects = self.root / 'projetos'
        self.projects.mkdir()

    def tearDown(self):
        self.config.stop()
        self.temp.cleanup()
        super().tearDown()

    def run_job(self, spellings, prod):
        import app
        import shutil
        d, _ = transcript(spellings)
        src = self.root / ('upload_' + str(time.monotonic_ns()) + '.mp4')
        shutil.copy2(self.video, src)
        selection = {'inicio_ms': 0, 'fim_ms': int(d['audio_duration'] * 1000), 'duracao_original_s': d['audio_duration'], 'segunda_metade': False}
        states = []
        with patch.object(app.STORAGE, 'current', return_value=self.projects), \
                patch.object(app.RECORTE, 'prepare', side_effect=lambda media, *_a, **_k: (media, selection)), \
                patch.object(app.RECORTE, 'restore_times', return_value=d), patch.object(app, 'transcribe', return_value=d), \
                patch.object(app, 'cut'), patch.object(app, 'concat'), patch.object(app, 'cut_wav_then_mp3'), \
                patch.object(app, 'set_state', side_effect=lambda jid, **kw: states.append(kw)), \
                patch.object(A, 'submit') as submit, patch.object(DV, 'automatic') as visual:
            app.run_job('t', src, 'VSL.mp4', 'en', '', 0, 10, prod={'cut': False, 'auto_visual': False, **prod})
        final = states[-1]
        self.assertEqual(final['status'], 'done', final)
        return self.projects / final['folder'], final, submit, visual

    def test_detected_name_waits_without_phrases_or_plan(self):
        out, final, submit, visual = self.run_job(SCENARIOS['A'], {'product': '', 'novo': 'NewBrand'})
        self.assertTrue(NP.pending(out))
        saved = NP.load(out)
        self.assertEqual((saved['nome'], saved['origem'], saved['novo']), ('Arigami', 'detectado', 'NewBrand'))
        self.assertEqual(final['produto_confirmar']['nome'], 'Arigami')
        self.assertFalse(list(out.glob('frases_*.json')), 'nada é buscado antes da confirmação')
        self.assertFalse(T.plan_path(out).exists())
        self.assertIs(DV.load(out)['nome_confirmado'], False)
        self.assertEqual(PROJ.read_meta(out)['produto'], '')
        self.assertNotIn('Arigami', PROJ.read_meta(out)['nome'])
        self.assertTrue((out / 'resumo.json').is_file() and (out / 'transcricao_bruta.json').is_file())
        visual.assert_not_called()
        # Reabrir o projeto mostra a mesma sugestão (vem do arquivo, não da memória).
        self.assertEqual(NP.public(out)['nome'], 'Arigami')
        # Fluxo manual: o editor corrige o nome no cartão e não mexe nos botões (o que o cartão manda).
        sent = card_sends(NP.load(out), 'Eregummy')
        self.assertEqual(sent, ['Arigami'])
        with patch.object(DV, 'automatic') as visual:
            result = NP.confirm(out, 'Eregummy', sent)
        visual.assert_called_once()
        self.assertEqual(len(result['frases']), 12)
        self.assertFalse(NP.pending(out))
        self.assertEqual(T.load(out)['produto'], 'Eregummy')
        self.assertEqual(PROJ.read_meta(out)['produto'], 'Eregummy')
        self.assertTrue(DV.load(out)['nome_confirmado'])
        self.assertEqual(FI.get('Eregummy')['grafias'], ['Arigami'])
        self.assertFalse(FI.get('Arigami'), 'nome não confirmado nunca vira ficha')

    def test_corroborated_given_name_runs_as_before(self):
        out, final, _, _ = self.run_job(SCENARIOS['C'], {'product': 'Eregummy', 'novo': 'NewBrand'})
        self.assertFalse(NP.pending(out))
        self.assertIsNone(final['produto_confirmar'])
        self.assertTrue((out / 'frases_EREGUMMY.json').is_file())
        self.assertTrue(T.plan_path(out).exists())

    def test_given_name_not_in_transcript_waits(self):
        out, final, _, _ = self.run_job(SCENARIOS['E'], {'product': 'Eregummy', 'novo': 'NewBrand'})
        self.assertEqual(final['produto_confirmar']['ouvido']['nome'], 'Arigami')
        self.assertFalse(list(out.glob('frases_*.json')))
        self.assertEqual(PROJ.read_meta(out)['produto'], '')

    def test_automatic_project_waits_paused_then_confirmation_continues(self):
        out, _, submit, _ = self.run_job(SCENARIOS['B'], {'product': '', 'novo': 'NewBrand', 'automatico': {'vozes': {}}})
        submit.assert_not_called()
        state = A.load(out)
        self.assertEqual((state['estado'], state['fase'], state['produto'], state['aguardando_nome'], state.get('pausa_manual')),
                         ('pausado', 'textos', '', True, False))
        self.assertIn('Confirme o nome do produto original', state['mensagem'])
        self.assertTrue(A.view(out)['aguardando_nome'])
        # Nenhum caminho de retomada passa por cima da confirmação.
        with patch.object(M, 'submit') as engine:
            for resume in (lambda: A.submit(out), lambda: A.release_voices(out)):
                with self.assertRaisesRegex(ValueError, 'Confirme o nome do produto original'):
                    resume()
            A.resume_on_edit(out, 'plano')
            T.write(A.path(out), A.load(out) | {'nova_tentativa_em': 1, 'falha_passageira': True})
            self.assertFalse(A.retry_due(out, now=time.time()))
            card = E.project_state(out)
            E._resume_if_possible(card)
            with patch.object(E, 'load', return_value={}), patch.object(PROJ, 'listing', return_value=[{'caminho': str(out)}]):
                self.assertEqual(E.resume_after_voice_key(), 0)
        engine.assert_not_called()
        self.assertEqual((card['status'], card['acao']['tipo'], card['revisao']['tipo']), ('revisao', 'identificar', 'identificar'))
        self.assertTrue(card['aguardando_nome'])
        self.assertEqual(card['revisao']['nome'], 'Arigami')
        # Confirmar (corrigindo o nome) busca, monta o plano e continua sozinho.
        with patch.object(A, 'submit') as submit:
            E.apply_review(out, 'identificar', {'nome': 'Eregummy', 'grafias': ['Arigami'], 'novo': 'NewBrand'})
        submit.assert_called_once()
        state = A.load(out)
        self.assertNotIn('aguardando_nome', state)
        self.assertEqual((state['produto'], state['textos']), ('Eregummy', False))
        self.assertEqual(T.load(out)['produto'], 'Eregummy')
        self.assertEqual(len([r for r in T.load(out)['itens'] if 'NewBrand' in r['novo']]), 12)

    def test_waiting_state_without_the_saved_suggestion_still_asks_for_the_name(self):
        out, _, _, _ = self.run_job(SCENARIOS['B'], {'product': '', 'novo': 'NewBrand', 'automatico': {'vozes': {}}})
        NP.clear(out)
        card = E.project_state(out)
        self.assertEqual((card['acao']['tipo'], card['revisao']['nome'], card['revisao']['novo']), ('identificar', '', 'NewBrand'))
        with patch.object(A, 'submit') as submit:
            E.apply_review(out, 'identificar', {'nome': 'Eregummy', 'grafias': ['Arigami']})
        submit.assert_called_once()
        self.assertNotIn('aguardando_nome', A.load(out))

    def test_archived_project_keeps_holding_after_confirmation(self):
        out, _, _, _ = self.run_job(SCENARIOS['B'], {'product': '', 'novo': 'NewBrand', 'automatico': {'vozes': {}}})
        A.hold(out)
        with patch.object(A, 'submit') as submit:
            NP.confirm(out, 'Arigami', [])
        submit.assert_not_called()
        self.assertTrue(A.load(out)['pausa_manual'])
        self.assertNotIn('aguardando_nome', A.load(out))
        # O aviso de confirmar o nome não fica na tela depois da confirmação.
        self.assertEqual(A.load(out)['mensagem'], 'Nome confirmado. Clique em Continuar para seguir.')
        card = E.project_state(out)
        self.assertFalse(card.get('aguardando_nome'))
        self.assertNotIn('Confirme o nome', card.get('mensagem', ''))

    def test_demand_paused_by_editor_keeps_paused_with_a_new_message(self):
        out, _, _, _ = self.run_job(SCENARIOS['B'], {'product': '', 'novo': 'NewBrand', 'automatico': {'vozes': {}}})
        T.write(A.path(out), A.load(out) | {'pausa_manual': True})
        with patch.object(A, 'submit') as submit:
            NP.confirm(out, 'Eregummy', ['Arigami'])
        submit.assert_not_called()
        self.assertEqual((A.load(out)['estado'], A.load(out)['mensagem']), ('pausado', 'Nome confirmado. Clique em Continuar para seguir.'))

    def test_automatic_confirmation_does_not_cut_audio(self):
        import app
        out, _, _, _ = self.run_job(SCENARIOS['B'], {'product': '', 'novo': 'NewBrand', 'cut': True, 'automatico': {'vozes': {}}})
        self.assertFalse(NP.load(out)['cortar'])
        with patch.object(NP, 'SEARCH_PRODUCT', wraps=app.write_phrases) as search, patch.object(app, 'cut_wav_then_mp3') as cutter, \
                patch.object(A, 'submit'):
            NP.confirm(out, 'Eregummy', ['Arigami'])
        self.assertIs(search.call_args.args[5], False)
        cutter.assert_not_called()

    def test_manual_confirmation_cuts_with_the_job_padding(self):
        import app
        out, _, _, _ = self.run_job(SCENARIOS['B'], {'product': '', 'novo': 'NewBrand', 'cut': True})
        self.assertEqual((NP.load(out)['cortar'], NP.load(out)['pad_ms']), (True, 0))
        with patch.object(NP, 'SEARCH_PRODUCT', wraps=app.write_phrases) as search, patch.object(app, 'cut_wav_then_mp3'), \
                patch.object(DV, 'automatic'):
            NP.confirm(out, 'Eregummy', ['Arigami'])
        self.assertEqual(search.call_args.args[5:7], (True, 0))

    def test_suggestion_is_saved_only_after_the_project_is_ready(self):
        # Antes disso uma confirmação seria desfeita pelo próprio processamento (nome_confirmado voltando a False).
        from plataforma import studio as STUDIO
        create, write, seen = STUDIO.create, DV.write, []

        def record(original):
            def wrapper(out, *args, **kwargs):
                seen.append(NP.pending(out))
                return original(out, *args, **kwargs)
            return wrapper
        with patch.object(STUDIO, 'create', side_effect=record(create)), patch.object(DV, 'write', side_effect=record(write)):
            out, _, _, _ = self.run_job(SCENARIOS['A'], {'product': '', 'novo': 'NewBrand'})
        self.assertTrue(seen)
        self.assertFalse(any(seen), 'a sugestão só é salva depois do estúdio e da busca visual')
        self.assertTrue(NP.pending(out))

    def test_optimization_is_never_gated(self):
        # Otimização não busca o nome do produto: nunca fica esperando (o detector nem é chamado).
        import app
        with patch.object(app, 'detect_product', side_effect=AssertionError('otimização não procura o produto')):
            out, final, _, _ = self.run_job(SCENARIOS['B'], {'product': '', 'otimizacao': True, 'novo': ''})
        self.assertFalse(NP.pending(out))
        self.assertIsNone(final['produto_confirmar'])
        self.assertFalse(A.waiting_name(A.load(out)))
        self.assertEqual(final['frases'], [])

    def test_project_card_and_squad_prevision_while_waiting(self):
        out, _, _, _ = self.run_job(SCENARIOS['A'], {'product': '', 'novo': 'NewBrand'})
        card = E.project_state(out)
        self.assertEqual((card['status'], card['acao'], card['secundaria']), ('revisao', {'tipo': 'identificar', 'rotulo': 'Confirmar e buscar'}, None))
        self.assertEqual(card['revisao']['novo'], 'NewBrand')
        # Só o próprio nome (escondido no cartão enquanto o campo mostra esse nome).
        self.assertEqual(card['revisao']['opcoes'], [{'texto': 'Arigami', 'marcada': True, 'mencoes': 10, 'nome': True}])
        self.assertFalse(next(r for r in card['etapas'] if r['chave'] == 'produto_antigo')['feito'])
        # Projeto da lista (sem demanda): a ação da tela da VSL usa a mesma confirmação.
        with patch.object(E.STORAGE, 'job_folder', return_value=out), patch.object(E.STORAGE, 'is_job', return_value=True), \
                patch.object(E, 'detail', side_effect=lambda card_id: E.project_state(out)):
            with self.assertRaisesRegex(ValueError, 'Confirme o nome do produto original|Este projeto foi iniciado'):
                E.act('projeto:' + out.name, 'retomar')
            after = E.act('projeto:' + out.name, 'identificar', {'nome': 'Arigami', 'grafias': []})
        self.assertNotEqual(after.get('acao', {}).get('tipo'), 'identificar')
        self.assertEqual(T.load(out)['produto'], 'Arigami')


class SquadPrevisionTests(unittest.TestCase):
    def test_prevision_does_not_count_with_an_unconfirmed_name(self):
        from plataforma import squad as SQ
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            NP.save(out, {'nome': 'Arigami', 'origem': 'detectado'})
            task = '7b0c6f8e-2f1e-4a55-9a8d-1f8f7f1e2d3c'
            with patch.object(SQ, '_project_index', return_value={task: out}):
                hint = SQ.prevision_hint(task)
        self.assertIsNone(hint['mencoes'])
        self.assertIn('Confirme o nome do produto antigo', hint['motivo'])


if __name__ == '__main__':
    unittest.main()


class EsteiraInitializeTests(unittest.TestCase):
    """Demanda da esteira: espera o nome sem enviar nada; arquivada continua arquivada."""
    tearDown = esteira_base.FlowTests.tearDown
    fake_start = esteira_base.FlowTests.fake_start

    def setUp(self):
        esteira_base.FlowTests.setUp(self)

    def test_waiting_demand_is_not_submitted_and_shows_in_today(self):
        demand = E.add_manual({'titulo': 'VSL Eregummy', 'produto_novo': 'NewBrand'})
        out = self.root / 'projeto'
        out.mkdir()
        with patch.object(A, 'submit') as submit:
            E.initialize_transcribed(demand['id'], out, {'vozes': {}}, '', name_pending=True)
        submit.assert_not_called()
        state = A.load(out)
        self.assertTrue(state['aguardando_nome'])
        self.assertFalse(state['pausa_manual'])
        archived = E.add_manual({'titulo': 'Outra', 'produto_novo': 'NewBrand'})
        E.archive(archived['id'])
        other = self.root / 'outro'
        other.mkdir()
        with patch.object(A, 'submit') as submit:
            E.initialize_transcribed(archived['id'], other, {'vozes': {}}, '', name_pending=True)
        submit.assert_not_called()
        self.assertTrue(A.load(other)['pausa_manual'] and A.load(other)['aguardando_nome'])
