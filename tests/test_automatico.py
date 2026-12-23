import json
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
import xml.etree.ElementTree as ET

import test_trocas_completas as base
from plataforma import (
    automatico as A, deteccao_visual as D, finalizacao as F, legendas as L, ml_core as M,
    trocas as T, visuais as VIS, vozes as V,
)


class AutomaticFlowTests(unittest.TestCase):
    setUpClass = classmethod(base.FlowTests.setUpClass.__func__)
    tearDownClass = classmethod(base.FlowTests.tearDownClass.__func__)
    tearDown = base.FlowTests.tearDown

    def setUp(self):
        base.FlowTests.setUp(self)
        # Os tons sintéticos não têm fala: a conferência das falas geradas "ouve" o texto aprovado.
        from plataforma import conferencia_falas as CFA
        heard = patch.object(CFA, '_heard', return_value='Try Newbrand works.')
        heard.start()
        self.addCleanup(heard.stop)
        self.library = self.out / 'takes'
        self.library.mkdir()
        shutil.copy2(self.source, self.library / 'PRODUTO.mp4')
        subprocess.run([M.FFMPEG, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=red:s=160x90:r=25:d=8',
                        '-c:v', 'libx264', str(self.library / 'PRODUTO LATERAL.mp4')], check=True)
        self.config = A.validate({'pasta': str(self.library), 'autoriza': True,
                                  'vozes': {'A': 'voice_a', 'B': 'voice_b'}}, False)
        T.write(A.path(self.out), {'config': self.config, 'produto': 'Oldbrand',
                                  'estado': 'preparando', 'fase': 'textos', 'mensagem': '', 'textos': False})
        D.write(self.out, D.load(self.out) | {'automatico': False})
        VIS.save(self.out, {'modo_takes': 'recortes'})
        # A fala original preservada, fora das janelas trocadas, também entra no SRT.
        raw_path = self.out / 'transcricao_bruta.json'
        raw = json.loads(raw_path.read_text())
        raw['words'].append({'text': 'Today.', 'start': 7500, 'end': 7800, 'speaker': 'B'})
        T.write(raw_path, raw)

    def job(self):
        job = M.Job(A.KIND, 'Teste automático', A.run, out=str(self.out))
        job.status = 'executando'
        return job

    def voice(self, job, out, options, key):
        for row in V.selected_rows(T.load(out), options, out):
            target = T.audio_path(out, row, 'TESTE', '.mp3')
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.tts, target)
            T.record_audio(out, row['id'], T.fit(job, out, row, target))
        return {'resultados': []}

    def heard(self, job, out):
        # Recognition of generated synthetic tones is mocked; assembly and export are real.
        return [[{'w': word, 's': start, 'e': start + .2} for word, start in line]
                for line in [[('Newbrand', 1.05), ('works.', 1.45)], [('Try', 5.1), ('Newbrand.', 5.5)]]]

    def test_background_visual_reader_allows_automatic_resume(self):
        early = M.Job('deteccao_preparacao', 'Leitura visual', None, out=str(self.out))
        early.status = 'executando'
        with patch.object(M, 'JOBS', {early.id: early}), patch.object(M, 'submit') as submit:
            self.assertIs(A.submit(self.out), submit.return_value)
            self.assertEqual(submit.call_args.args[0], A.KIND)

    @patch.object(A, 'CAPTIONS', True)
    def test_one_job_prepares_real_takes_subtitles_and_xml(self):
        job = self.job()
        with patch.object(M, 'JOBS', {job.id: job}), patch.object(V, 'validate', return_value='TEST_ONLY'), \
             patch.object(V, 'generate', side_effect=self.voice), patch.object(L, 'clip_words', side_effect=lambda job,out,tmap: self.heard(job,out)):
            result = A.run(job, self.out)
        self.assertEqual(A.load(self.out)['estado'], 'concluido', result)
        self.assertTrue(result['completa'])
        self.assertTrue((self.out / result['legenda']).is_file())
        xml = ET.parse(self.out / result['xml'])
        self.assertEqual(len(xml.findall('.//sequence/media/audio/track')[2].findall('clipitem')), 2)
        self.assertTrue(VIS.valid_prepared(self.out))
        report = json.loads((self.out / result['json']).read_text())['entrega_final']
        self.assertTrue(report['conferencia_automatica'])
        self.assertEqual(report['falas_aprovadas_automaticamente'], 2)
        self.assertEqual(A.view(self.out)['entrega']['xml'], result['xml'])

    def test_default_delivers_xml_without_captions(self):
        job = self.job()
        with patch.object(M, 'JOBS', {job.id: job}), patch.object(V, 'validate', return_value='TEST_ONLY'), \
             patch.object(V, 'generate', side_effect=self.voice), patch.object(L, 'clip_words', side_effect=lambda job,out,tmap: self.heard(job,out)), \
             patch.object(L, 'generate_job') as captions, patch.object(F, 'deliver') as full_delivery:
            result = A.run(job, self.out)
        self.assertEqual(A.load(self.out)['estado'], 'concluido', result)
        captions.assert_not_called()
        full_delivery.assert_not_called()
        self.assertNotIn('legenda', result)
        xml = ET.parse(self.out / result['xml'])
        self.assertEqual(len(xml.findall('.//sequence/media/audio/track')[2].findall('clipitem')), 2)
        self.assertEqual(A.view(self.out)['entrega']['xml'], result['xml'])
        self.assertEqual(T.load(self.out)['entrega']['xml'], result['xml'])

    def test_squad_prices_stop_only_when_there_is_a_doubt(self):
        from plataforma import oferta_auto as OA
        T.build(self.out, 'Oldbrand')
        plan = T.load(self.out)
        for row in plan['itens']:
            row['origem'] = 'produto_e_preco'
        T.write(T.plan_path(self.out), plan)
        start = A.load(self.out)

        def run(verdict, **config):
            T.write(T.plan_path(self.out), plan)
            T.write(A.path(self.out), dict(start, textos=True, config=dict(start['config'], fluxo_squad=True, aguardar_vozes=True, **config)))
            with patch.object(OA, 'review', return_value=verdict) as review, patch.object(V, 'validate', return_value='TEST_ONLY'):
                A.run(self.job(), self.out)
            return A.load(self.out), review.called
        for verdict, config in (({plan['itens'][0]['id']: ['Motivo']}, {}), (None, {}), ({}, {'confirmar_precos': False})):
            with self.subTest(verdict=verdict, config=config):
                state, checked = run(verdict, **config)
                self.assertIn('A oferta requer conferência', state['mensagem'])
                self.assertFalse(state.get('preparada'))
                self.assertEqual(checked, not config)
        state, _ = run({})
        self.assertTrue(state['preparada'], state['mensagem'])
        self.assertEqual(state['precos_confirmados'], len(plan['itens']))
        self.assertTrue(all(row['aprovado'] for row in T.load(self.out)['itens']))

    def test_price_setting_reaches_the_automatic_flow(self):
        from plataforma import esteira as E
        body = {'autoriza': True, 'vozes': {}, 'pasta_opcional': True}
        self.assertNotIn('confirmar_precos', A.validate({**body, 'confirmar_precos': True}, False))
        self.assertIs(A.validate({**body, 'confirmar_precos': False}, False)['confirmar_precos'], False)
        self.assertIs(E.DEFAULTS['confirmar_precos'], True)
        self.assertIs(E.automatic_config({'oferta': 'x', 'tipo_trabalho': 'otimizacao'}, {**E.DEFAULTS, 'confirmar_precos': False})['confirmar_precos'], False)

    def test_voice_account_refusal_pauses_with_settings_message_not_row_failures(self):
        refused = 'A chave do serviço de voz é inválida. Atualize a chave em Ajustes → Integrações. (HTTP 401 · invalid_api_key)'
        def refuse(job, out, options, key):
            return {'resultados': [{'id': r['id'], 'speaker': r['speaker'], 'erro': refused}
                                   for r in V.selected_rows(T.load(out), options, out)]}
        state = A.load(self.out)
        state['config'] = dict(state['config'], fluxo_squad=True)
        T.write(A.path(self.out), state)
        with patch.object(V, 'validate', return_value='TEST_ONLY'), patch.object(V, 'generate', side_effect=refuse):
            A.run(self.job(), self.out)
        saved = A.load(self.out)
        self.assertEqual(saved['estado'], 'pausado')
        self.assertIn('Ajustes', saved['mensagem'])
        self.assertFalse(saved.get('falhas_voz'))
        # Com a chave corrigida, falhas antigas de conta não prendem os trechos.
        T.write(A.path(self.out), dict(saved, falhas_voz={'x': refused}))
        job = self.job()
        with patch.object(M, 'JOBS', {job.id: job}), patch.object(V, 'validate', return_value='TEST_ONLY'), \
             patch.object(V, 'generate', side_effect=self.voice) as generate, \
             patch.object(L, 'clip_words', side_effect=lambda job, out, tmap: self.heard(job, out)):
            A.run(job, self.out)
        generate.assert_called()
        self.assertNotIn('x', A.load(self.out).get('falhas_voz') or {})

    def test_passing_failure_is_retried_by_the_app_not_by_a_button(self):
        def down(job, out, options, key):
            raise ConnectionError('Connection reset by peer')
        scheduled = []
        with patch.object(V, 'validate', return_value='TEST_ONLY'), patch.object(V, 'generate', side_effect=down), \
             patch.object(A, 'later', side_effect=lambda delay, fn: scheduled.append(delay)):
            for _ in A.RETRY_DELAYS_S:
                A.run(self.job(), self.out)
                saved = A.load(self.out)
                self.assertTrue(saved['falha_passageira'])
                self.assertIn('tenta de novo sozinho', saved['mensagem'])
            # Depois da última tentativa, a VSL para e mostra o erro ao editor.
            A.run(self.job(), self.out)
        self.assertEqual(len(scheduled), len(A.RETRY_DELAYS_S))
        saved = A.load(self.out)
        self.assertFalse(saved['falha_passageira'])
        self.assertIsNone(saved['nova_tentativa_em'])

    def test_retry_fires_only_when_due_and_not_after_manual_pause(self):
        state = A.load(self.out)
        T.write(A.path(self.out), dict(state, estado='pausado', falha_passageira=True, nova_tentativa_em=1000))
        with patch.object(A, 'submit') as submit:
            self.assertFalse(A.retry_due(self.out, now=999))
            self.assertTrue(A.retry_due(self.out, now=1001))
            T.write(A.path(self.out), dict(A.load(self.out), pausa_manual=True))
            self.assertFalse(A.retry_due(self.out, now=1001))
        submit.assert_called_once()

    def test_transient_classification(self):
        self.assertTrue(A.transient(TimeoutError('read timed out')))
        self.assertTrue(A.transient(V.Transient('Serviço de voz instável (HTTP 503).')))
        self.assertTrue(A.transient(RuntimeError('Serviço de voz instável (HTTP 502).')))
        self.assertFalse(A.transient(ValueError('A chave do serviço de voz é inválida. (HTTP 401)')))
        self.assertFalse(A.transient(ValueError('Há menções com grafia aproximada.')))

    def test_voice_refused_by_the_service_asks_for_another_voice_and_uses_it(self):
        """ElevenLabs recusa a voz salva (amostra curta): a VSL pede outra voz do speaker em vez de repetir o erro."""
        from plataforma import esteira as E
        refused = V.Refused(V.REFUSALS['voice_sample_too_short'][0] + ' (HTTP 400 · voice_sample_too_short)', 400, 'voice_sample_too_short')
        self.assertTrue(V.unusable_voice(str(refused)))
        plan = T.load(self.out)
        # Voz antiga do speaker B salva na etapa Falas: vale mais que a da automação.
        plan['preferencias_voz'] = {'voices': {'A': '', 'B': 'voice_b_old'}}
        T.write(T.plan_path(self.out), plan)
        used = []
        def refuse_b(job, out, options, key):
            used.append(dict(options['voices']))
            rows = V.selected_rows(T.load(out), options, out)
            return {'resultados': [{'id': r['id'], 'speaker': r['speaker'], 'erro': str(refused)} for r in rows if r['speaker'] == 'B']}
        with patch.object(V, 'validate', return_value='TEST_ONLY'), patch.object(V, 'generate', side_effect=refuse_b), \
             patch.object(T, 'check_generation_voices'):
            result = A.run(self.job(), self.out)
        self.assertEqual(used[0]['B'], 'voice_b_old')
        self.assertEqual(result['fase'], 'vozes')
        self.assertIn('Defina a voz para speaker B em Gerar falas por speaker.', result['pendencia'])
        self.assertIn('curta demais', result['pendencia'])
        self.assertNotIn('HTTP 400', result['pendencia'])
        review = E.review_for(self.out, result['pendencia'])
        self.assertEqual(review['tipo'], 'vozes')
        self.assertIn('curta demais', review['motivo'])
        self.assertEqual(review['speakers'][0]['speaker'], 'B')
        self.assertEqual(review['speakers'][0]['voz_recusada'], 'voice_b_old')
        self.assertEqual(review['speakers'][0]['atual'], '')
        # A voz escolhida na tela da VSL passa a valer, mesmo com a voz antiga salva na etapa Falas.
        with patch.object(A, 'submit'), patch.object(E, 'preferences'):
            E.apply_review(self.out, 'vozes', {'vozes': {'B': 'voice_b_new'}, 'padrao': False})
        self.assertEqual(T.load(self.out)['preferencias_voz']['voices'], {'A': '', 'B': 'voice_b_new'})
        self.assertEqual(A.load(self.out)['config']['vozes']['B'], 'voice_b_new')
        used.clear()
        with patch.object(V, 'validate', return_value='TEST_ONLY'), patch.object(V, 'generate', side_effect=refuse_b), \
             patch.object(T, 'check_generation_voices'):
            A.run(self.job(), self.out)
        self.assertEqual(used[0]['B'], 'voice_b_new')

    def test_ambiguous_usage_pauses_before_voices_and_keeps_manual_edit(self):
        plan = T.load(self.out)
        row = plan['itens'][0]
        row.update(forma_detectada=True, forma_pendente=True, forma_confirmada=False)
        T.write(T.plan_path(self.out), plan)
        with patch.object(V, 'generate') as generate:
            result = A.run(self.job(), self.out)
        self.assertEqual(result['fase'], 'textos')
        self.assertIn('modo de uso', result['pendencia'])
        generate.assert_not_called()
        T.save(self.out, [{'id': row['id'], 'novo': 'Edited Newbrand text.', 'forma_confirmada': True}])
        with patch.object(V, 'validate', side_effect=ValueError('Chave de voz ausente.')):
            result = A.run(self.job(), self.out)
        self.assertEqual(result['fase'], 'vozes')
        self.assertEqual(T.load(self.out)['itens'][0]['novo'], 'Edited Newbrand text.')

    def test_missing_voice_does_not_request_credits(self):
        state = A.load(self.out)
        state['config']['vozes'] = {'A': 'voice_a'}
        T.write(A.path(self.out), state)
        with patch.object(V, 'validate') as validate, patch.object(T, 'sample_job') as samples:
            result = A.run(self.job(), self.out)
        self.assertEqual(result['fase'], 'vozes')
        self.assertIn('speaker B', result['pendencia'])
        validate.assert_not_called()
        samples.assert_called_once()

    def test_speaker_marked_to_clone_uses_its_sample_once(self):
        sample = self.out / 'trocas/amostras/b.mp3'
        sample.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.tts, sample)
        plan = T.load(self.out)
        plan['samples'] = {'B': {'arquivo': 'trocas/amostras/b.mp3'}}
        T.write(T.plan_path(self.out), plan)
        state = A.load(self.out)
        state['config']['vozes'] = {'A': 'voice_a', 'B': '33'}
        state['config']['clonar'] = ['B']
        T.write(A.path(self.out), state)
        seen = {}

        def generate(job, out, options, key):
            seen.update(options)
            result = self.voice(job, out, options, key)
            return result | {'vozes_criadas': {'B': 'clone_do_b_123'}}

        job = self.job()
        with patch.object(M, 'JOBS', {job.id: job}), patch.object(V, 'validate', return_value='TEST_ONLY'), \
             patch.object(V, 'generate', side_effect=generate), patch.object(L, 'clip_words', side_effect=lambda job,out,tmap: self.heard(job,out)):
            A.run(job, self.out)
        self.assertNotIn('B', seen['voices'], 'o ID inválido do B não é usado')
        self.assertTrue(seen['autoriza_clonagem'])
        saved = A.load(self.out)['config']
        self.assertEqual(saved['vozes']['B'], 'clone_do_b_123', 'a próxima tentativa usa a voz clonada')
        self.assertEqual(saved['clonar'], [])

    def test_clone_that_needs_verification_goes_back_to_the_voice_choice(self):
        self.check_refused_voice('Esta voz exige verificação no ElevenLabs.', 'verificação')

    def test_blocked_voice_goes_back_to_the_voice_choice(self):
        self.check_refused_voice('O ElevenLabs bloqueou esta voz. (HTTP 403 · detected_blocked_voice)', 'bloqueou')

    def test_short_clone_sample_offers_voice_choice_or_original(self):
        self.check_refused_voice('A amostra é curta demais. (HTTP 400 · voice_sample_too_short)', 'Amostra curta')

    def check_refused_voice(self, error, expected_warning):
        sample = self.out / 'trocas/amostras/b.mp3'
        sample.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.tts, sample)
        plan = T.load(self.out)
        plan['samples'] = {'B': {'arquivo': 'trocas/amostras/b.mp3'}}
        T.write(T.plan_path(self.out), plan)
        state = A.load(self.out)
        state['config']['clonar'] = ['B']
        T.write(A.path(self.out), state)

        def generate(job, out, options, key):
            rows = V.selected_rows(T.load(out), options, out)
            return {'resultados': [{'id': r['id'], 'speaker': r['speaker'], 'erro': error}
                                   for r in rows if r['speaker'] == 'B'], 'vozes_criadas': {'B': 'clone_preso'}}

        job = self.job()
        with patch.object(M, 'JOBS', {job.id: job}), patch.object(V, 'validate', return_value='TEST_ONLY'), \
             patch.object(V, 'generate', side_effect=generate):
            result = A.run(job, self.out)
        self.assertIn('Defina a voz para speaker B em ', result['pendencia'])
        saved = A.load(self.out)['config']
        self.assertNotIn('B', saved['vozes'], 'o clone preso não fica como voz do speaker')
        self.assertEqual(saved['clone_recusado'], ['B'])
        from plataforma import esteira as E
        review = E.review_for(self.out, result['pendencia'])
        speaker = next(x for x in review['speakers'] if x['speaker'] == 'B')
        self.assertFalse(speaker['clonavel'], 'não sugere clonar de novo')
        self.assertIn(expected_warning, speaker['aviso'])
        self.assertEqual(speaker['atual'], '')

        with self.assertRaisesRegex(ValueError, 'Confirme'):
            E.apply_review(self.out, 'pular-voz-recusada', {'speaker': 'B'})
        with patch.object(A, 'submit') as resume:
            E.apply_review(self.out, 'pular-voz-recusada', {'speaker': 'B', 'aceita_audio_original': True})
        resume.assert_called_once_with(self.out)
        rows = T.load(self.out)['itens']
        self.assertTrue(any(r.get('falha_voz_aceita') for r in rows if r['speaker'] == 'B'))
        self.assertFalse(any(r.get('falha_voz_aceita') for r in rows if r['speaker'] != 'B'))

    def test_interrupt_and_deduplicate(self):
        job = self.job()
        with patch.object(M, 'JOBS', {job.id: job}), patch.object(M, 'submit') as enqueue:
            self.assertIs(A.submit(self.out), job)
            enqueue.assert_not_called()
        job.cancel = True
        with self.assertRaises(M.Cancelled):
            A.run(job, self.out)
        self.assertEqual(A.view(self.out)['estado'], 'pausado')

    def test_configuration_validates_consent_and_kit_arithmetic(self):
        with self.assertRaisesRegex(ValueError, 'Autorize'):
            A.validate({'pasta': str(self.library)}, False)
        with self.assertRaisesRegex(ValueError, 'deve ser igual'):
            A.validate({'pasta': str(self.library), 'autoriza': True,
                        'demanda': '2/3/6 para 1/3/6 ($59/$39/$29 - $59/$117/$175)'}, True)

    def test_saved_resolution_requeues_but_manual_pause_does_not(self):
        state = A.load(self.out)
        state.update(estado='pausado', fase='vozes')
        T.write(A.path(self.out), state)
        with patch.object(A, 'submit') as submit:
            A.resume_on_edit(self.out, 'preferencias-voz-salvar')
            submit.assert_called_once_with(self.out)
            state['pausa_manual'] = True
            T.write(A.path(self.out), state)
            A.resume_on_edit(self.out, 'preferencias-voz-salvar')
            self.assertEqual(submit.call_count, 1)

    @patch.object(A, 'CAPTIONS', True)
    def test_generated_line_that_does_not_match_is_generated_again_once(self):
        from plataforma import conferencia_falas as CFA
        job = self.job()
        heard = iter(['Blah works.', 'Try blah.', 'Newbrand works.'] + ['Try Newbrand.'] * 5)
        with (
            patch.object(M, 'JOBS', {job.id: job}), patch.object(V, 'validate', return_value='TEST_ONLY'),
            patch.object(V, 'generate', side_effect=self.voice) as generate,
            patch.object(CFA, '_heard', side_effect=lambda *a: next(heard)),
            patch.object(L, 'clip_words', side_effect=lambda job, out, tmap: self.heard(job, out)),
        ):
            result = A.run(job, self.out)
        self.assertTrue(result.get('completa'), result)
        self.assertEqual(generate.call_count, 2)
        again = generate.call_args_list[1].args[2]
        self.assertTrue(again['regenerar'])
        self.assertEqual(len(again['row_ids']), 2)

    def test_line_still_wrong_after_retry_goes_to_the_listen_queue(self):
        from plataforma import conferencia_falas as CFA, esteira as E
        job = self.job()
        with (
            patch.object(M, 'JOBS', {job.id: job}), patch.object(V, 'validate', return_value='TEST_ONLY'),
            patch.object(V, 'generate', side_effect=self.voice) as generate,
            patch.object(CFA, '_heard', return_value='Blah blah.'),
        ):
            paused = A.run(job, self.out)
        self.assertEqual(paused['fase'], 'vozes')
        self.assertTrue(paused['pendencia'].startswith('Um áudio tem alertas'))
        self.assertEqual(generate.call_count, 2)
        review = E.review_for(self.out, paused['pendencia'])
        self.assertEqual(review['tipo'], 'audios')
        self.assertIn('Newbrand', review['itens'][0]['alertas'][0])

    def test_offer_audio_pauses_when_one_price_is_wrong(self):
        from types import SimpleNamespace
        item = {'inicio': 60, 'fim': 65, 'row': {'novo': '$39 per bottle. The total is $117.'}}
        def heard(total):
            return [{'w': '$39', 's': 61}, {'w': total, 's': 63}]
        with (
            patch.object(L, 'TimeMap', return_value=SimpleNamespace(replaced=lambda: [item])),
            patch.object(L, 'clip_words', side_effect=[[heard('$177')], [heard('$117')]]),
        ):
            with self.assertRaisesRegex(ValueError, '01:00'):
                A.verify_offer_audio(self.job(), self.out)
            A.verify_offer_audio(self.job(), self.out)

    def test_price_the_editor_confirmed_is_not_asked_again(self):
        from types import SimpleNamespace
        from plataforma import esteira as E
        plan = T.load(self.out)
        row = plan['itens'][0]
        row.update(novo='$39 per bottle.', audio={'fit': 'x.mp3', 'texto_hash': 'h1'})
        T.write(T.plan_path(self.out), plan)
        item = {'inicio': 60, 'fim': 65, 'row': row}
        heard = [[{'w': '$49', 's': 61}]]
        with patch.object(L, 'TimeMap', return_value=SimpleNamespace(replaced=lambda: [item])), \
                patch.object(L, 'clip_words', return_value=heard):
            with self.assertRaisesRegex(ValueError, 'preços'):
                A.verify_offer_audio(self.job(), self.out)
        review = E.review_for(self.out, 'Não consegui confirmar todos os preços no áudio em 01:00.')
        self.assertEqual(review['tipo'], 'precos')
        self.assertEqual(review['itens'][0]['ouvido'], '$49')
        with patch.object(A, 'submit'):
            E.apply_review(self.out, 'precos', {'decisoes': {row['id']: 'ok'}, 'hashes': {row['id']: 'h1'}})
        row = T.load(self.out)['itens'][0]
        self.assertEqual(row['audio']['preco_conferido'], 'h1')
        item['row'] = row
        with patch.object(L, 'TimeMap', return_value=SimpleNamespace(replaced=lambda: [item])), \
                patch.object(L, 'clip_words', return_value=heard):
            A.verify_offer_audio(self.job(), self.out)
        with patch.object(A, 'submit'):
            with self.assertRaises(ValueError):
                E.apply_review(self.out, 'precos', {'decisoes': {row['id']: 'talvez'}})

    @patch.object(A, 'CAPTIONS', True)
    def test_caption_confirmation_resumes_without_reshuffling_coverage(self):
        job = self.job()
        with (
            patch.object(M, 'JOBS', {job.id: job}),
            patch.object(V, 'validate', return_value='TEST_ONLY'),
            patch.object(V, 'generate', side_effect=self.voice) as generate,
            patch.object(L, 'clip_words', return_value=[[], []]),
        ):
            paused = A.run(job, self.out)
            self.assertEqual(paused['fase'], 'legendas')
            self.assertIn('alertas', paused['pendencia'])
            F.confirm(self.out, True, automatic_job=job)
            signature = VIS.load(self.out)['prepared']['signature']
            result = A.run(job, self.out)
            self.assertTrue(result.get('completa'), result)
            self.assertEqual(VIS.load(self.out)['prepared']['signature'], signature)
            generate.assert_called_once()
