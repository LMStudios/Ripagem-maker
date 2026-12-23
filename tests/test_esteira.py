"""Esteira de demandas: leitura da task, início sem cliques extras, pendências e andamento real."""
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from plataforma import armazenamento as STORAGE, automatico as A, esteira as E, ml_core as M, trocas as T

TASK = """VSL 12 - Emagrecimento lead nova
Squad: Ripagem 2
ID: RIP-482
Produto antigo: Glucoshield
Produto novo: Glycowise
Link da VSL: https://drive.google.com/file/d/abc123/view
Modo de uso: cápsulas para gotas
Oferta: 2/3/6 para 1/3/6 ($59/$39/$29 - $59/$117/$174)
Prazo: 12/12/2026
Obs: manter a trilha original
"""


def make_video(path, seconds=2):
    subprocess.run([M.FFMPEG, '-y', '-v', 'error', '-f', 'lavfi', '-i', f'color=black:s=160x90:r=25:d={seconds}',
                    '-f', 'lavfi', '-i', f'sine=frequency=440:duration={seconds}', '-shortest',
                    '-c:v', 'libx264', '-c:a', 'aac', str(path)], check=True)


class ParseTests(unittest.TestCase):
    def test_squad_task_fields_are_read_without_inventing(self):
        d = E.parse_task(TASK)
        self.assertEqual(d['squad'], 'Ripagem 2')
        self.assertEqual(d['demanda'], 'RIP-482')
        self.assertEqual(d['produto_antigo'], 'Glucoshield')
        self.assertEqual(d['produto_novo'], 'Glycowise')
        self.assertEqual(d['vsl_url'], 'https://drive.google.com/file/d/abc123/view')
        self.assertEqual(d['forma'], {'origem': 'capsule', 'destino': 'dropper'})
        self.assertIn('2/3/6', d['oferta'])
        self.assertEqual(d['prazo'], '12/12/2026')
        self.assertEqual(d['instrucoes'], 'manter a trilha original')
        self.assertEqual(d['titulo'], 'VSL 12 - Emagrecimento lead nova')
        self.assertEqual(d['video_local'], '')

    def test_deadline_formats(self):
        from datetime import date
        today = date(2026, 12, 11)
        cases = {'12/12/2026': 1, '11/12': 0, 'hoje': 0, 'Amanhã 18h': 1, '2026-12-10T18:00:00Z': -1, '10/12 às 18h': -1,
                 '15 de dezembro': 4, '05/01': 25, '': None, 'sem prazo': None, '31/02': None}
        for text, days in cases.items():
            self.assertEqual(E.deadline_days(text, today), days, text)
        self.assertEqual(E.parse_task('VSL X\nProduto novo: A\nData de entrega: 11/12')['prazo'], '11/12')

    def test_free_text_says_the_products(self):
        cases = {
            'baixar e começar o projeto da Golden Brain\nhttps://drive.google.com/file/d/x/view': ('Golden Brain', ''),
            'Trocar o Neurotonix pela Golden Brain': ('Golden Brain', 'Neurotonix'),
            'VSL da Neurotonix para a Golden Brain': ('Golden Brain', 'Neurotonix'),
            'Neurotonix -> Golden Brain': ('Golden Brain', 'Neurotonix'),
            'ripar VSL da Neurotonix': ('', ''),
            'preciso da VSL 12 com urgência': ('', ''),
        }
        for text, (new, old) in cases.items():
            d = E.parse_task(text)
            self.assertEqual((d['produto_novo'], d['produto_antigo']), (new, old), text)
        self.assertEqual(E.parse_task('VSL: https://drive.google.com/file/d/x/view\nProduto novo: Golden Brain')['titulo'], 'VSL Golden Brain')

    def test_download_errors_are_plain(self):
        import requests
        response = requests.Response()
        response.status_code = 403
        self.assertIn('Qualquer pessoa com o link', M.friendly_error(requests.HTTPError(response=response)))
        self.assertIn('internet', M.friendly_error(requests.ConnectionError('proxy')))
        self.assertNotIn('disco', M.friendly_error(requests.ConnectionError('proxy')))

    def test_plain_product_is_the_new_product_and_missing_stays_empty(self):
        d = E.parse_task('Produto: Hemoprime\nVSL: https://example.com/v.mp4')
        self.assertEqual(d['produto_novo'], 'Hemoprime')
        self.assertEqual(d['produto_antigo'], '')
        self.assertEqual(d['squad'], '')
        self.assertEqual(d['vsl_url'], 'https://example.com/v.mp4')

    def test_json_task_and_local_path(self):
        d = E.parse_task(json.dumps({'id': 'T-9', 'titulo': 'VSL 3', 'produto_novo': 'Nova', 'arquivo': '/videos/vsl 3.mp4'}))
        self.assertEqual((d['demanda'], d['produto_novo'], d['video_local']), ('T-9', 'Nova', '/videos/vsl 3.mp4'))

    def test_video_link_prefers_the_video_and_never_a_folder(self):
        text = ('VSL 9\nProduto novo: Nova\nPágina: https://loja.exemplo.com/oferta\n'
                'Takes: https://drive.google.com/drive/folders/pasta123\nhttps://drive.google.com/file/d/vid456/view?usp=sharing')
        self.assertEqual(E.parse_task(text)['vsl_url'], 'https://drive.google.com/file/d/vid456/view?usp=sharing')
        only_folder = E.parse_task('VSL 9\nProduto novo: Nova\nhttps://drive.google.com/drive/folders/pasta123')
        self.assertEqual(only_folder['vsl_url'], '')

    def test_product_pair_in_one_line(self):
        d = E.parse_task('VSL 3\nProduto: Glucoshield -> Glycowise')
        self.assertEqual((d['produto_antigo'], d['produto_novo']), ('Glucoshield', 'Glycowise'))
        d = E.parse_task('VSL 3\nProduto: Prostavive')
        self.assertEqual((d['produto_antigo'], d['produto_novo']), ('', 'Prostavive'))

    def test_ambiguous_form_change_is_not_guessed(self):
        self.assertEqual(E.form_change('trocar a forma'), {})
        self.assertEqual(E.form_change('spray para spray'), {})


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.patches = [patch.object(STORAGE, 'CONFIG', self.root / 'ajustes.json'), patch.object(E, 'ROOT', self.root / 'esteira'),
                        patch.object(E, 'UPLOADS', self.root / 'uploads'), patch.object(E, 'TRANSCRIPTIONS', {}),
                        patch.object(E, 'STARTER', self.fake_start)]
        for item in self.patches:
            item.start()
        self.started = []
        E._SYNC['at'] = 0

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def fake_start(self, src, name, lang, prod, speakers=None):
        self.started.append((Path(src), name, lang, prod))
        self.speakers = speakers
        jid = 'j' + str(len(self.started))
        E.TRANSCRIPTIONS[jid] = {'status': 'running', 'step': 'Transcrevendo', 'pct': 40}
        return jid

    def test_manual_project_needs_no_squad_and_has_its_own_identity(self):
        fields = {'titulo': 'Minha VSL', 'produto_novo': 'Nova'}
        first = E.add_manual(fields)
        second = E.add_manual(fields)
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual((first['titulo'], first['produto_novo'], first['squad'], first['origem']),
                         ('Minha VSL', 'Nova', '', 'manual'))
        self.assertEqual(E.view(first['id'])['status'], 'nova')

    def test_pause_during_transcription_prevents_automatic_handoff(self):
        demand = E.add_manual({'titulo': 'Minha VSL', 'produto_novo': 'Nova'})
        did = demand['id']
        E.update(did, transcricao_job='transcript')
        E.TRANSCRIPTIONS['transcript'] = {'status': 'running', 'pct': 50}
        self.assertEqual(E.view(did)['acao']['tipo'], 'pausar')
        self.assertIn('transcrição', E.pause(did)['mensagem'])
        self.assertEqual(E.open_demand(did)['acao']['tipo'], 'retomar')
        out = self.root / 'projeto'
        out.mkdir()
        with patch.object(A, 'submit') as submit:
            E.initialize_transcribed(did, out, {'vozes': {}}, 'Original')
        submit.assert_not_called()
        self.assertTrue(A.load(out)['pausa_manual'])

    def test_pause_cancels_queued_video_preparation(self):
        demand = E.add_manual({'titulo': 'Minha VSL', 'produto_novo': 'Nova'})
        job = M.Job('esteira_preparar', 'Preparando o vídeo', lambda job: None)
        E.update(demand['id'], preparo_job=job.id)
        with patch.dict(M.JOBS, {job.id: job}):
            self.assertEqual(E.pause(demand['id'])['acao']['tipo'], 'retomar')
        self.assertTrue(job.cancel)
        self.assertEqual(job.status, 'cancelado')

    def wait_prepare(self, did):
        for _ in range(600):
            state = E.view(did)
            if state['status'] not in ('preparando', 'baixando'):
                return state
            time.sleep(.05)
        self.fail('preparo não terminou')

    def start_squad_fixture(self, kind, **extra):
        from plataforma import squad as S
        from test_squad_fluxo import PEOPLE, row

        task = row(task_type=kind, name='VSL 01 Glycowise', funnel='Glycowise', vsl_number=1,
                   pitch_time='00:00:03:00', **extra)
        with patch.object(S, 'raw', return_value=(task, PEOPLE)), patch.object(S, 'save_setup') as setup:
            state = E.start_squad(task['id'])
            self.assertEqual(setup.call_count, int(kind != 'ml'))
        return state, task

    def test_squad_ripagem_prefills_form_offer_and_naming(self):
        from plataforma import squad as S
        source = self.root / 'VSL 01 Glycowise.mp4'
        make_video(source)
        E.preferences({'pasta_vsls': str(self.root), 'autoriza_consumo': True})
        state, task = self.start_squad_fixture(
            'ripagem', creation_obs='Modo de uso: adesivo para cápsulas\nInstrução de uso: Follow the label.',
            price_table={'quantities': [1, 3, 6], 'unit_prices': [79, 59, 35]})
        ready = self.wait_prepare(state['id'])
        self.assertEqual(ready['status'], 'transcrevendo', ready)
        prod = self.started[0][3]
        self.assertEqual((prod['product'], prod['novo']), ('Glucovita', 'Glycowise'))
        self.assertEqual(prod['squad_identidade']['editor'], 'EV12')
        cfg = prod['automatico']
        self.assertEqual((cfg['forma']['origem'], cfg['forma']['destino'], cfg['forma']['uso_novo']),
                         ('patch', 'capsule', 'Follow the label.'))
        self.assertIn('79-59-35', cfg['demanda'])
        with patch.object(S, 'raw', return_value=(task, {})), patch.object(S, 'save_setup') as setup:
            E.start_squad(task['id'])
            setup.assert_not_called()
        self.assertEqual(len(self.started), 1)

    def test_speaker_count_from_the_task_reaches_the_transcription(self):
        source = self.root / 'VSL 01 Glycowise.mp4'
        make_video(source)
        E.preferences({'pasta_vsls': str(self.root), 'autoriza_consumo': True})
        state, _task = self.start_squad_fixture('ripagem', creation_obs='Speakers: 9\nModo de uso: adesivo para cápsulas')
        ready = self.wait_prepare(state['id'])
        self.assertEqual(ready['status'], 'transcrevendo', ready)
        self.assertEqual(self.speakers, 9)

    def test_squad_microlead_resumes_with_both_ranges_and_delivery(self):
        from plataforma import demandas as D
        from types import SimpleNamespace

        job = SimpleNamespace(id='ml-squad-e2e', status='executando', step='Montando', pct=.35)
        cut = {'start': {'link': 'https://cdn.example.com/a.mp4', 'from': '00:01', 'to': '00:02'},
               'end': {'link': 'https://cdn.example.com/b.mp4', 'from': '00:03', 'to': '00:05'}}
        with patch.object(M, 'JOBS', {job.id: job}), patch.object(D, 'submit', return_value=job) as submit:
            state, _ = self.start_squad_fixture('ml', ml_cut=cut)
            self.assertEqual((state['status'], state['progresso']), ('processando', 35))
            plan = submit.call_args.args[0]
            self.assertEqual(plan['entrega'], 'ambos')
            self.assertEqual((plan['corte_original'], plan['fim_original']), ('00:03', '00:05'))
            self.assertEqual((plan['variacoes'][0]['inicio'], plan['variacoes'][0]['fim']), ('00:01', '00:02'))
            job.status = 'concluido'
            job.result = {'versoes': [{'arquivo': 'pronta.mp4', 'xml': 'pronta.xml'}]}
            done = E.view(state['id'])
            self.assertEqual(done['ml_entrega'], job.result['versoes'])
            self.assertEqual(done['status'], 'concluida')
            self.assertFalse(self.started)

    def test_squad_price_optimization_requests_only_second_half(self):
        from plataforma import kits_otimizacao as K
        source = self.root / 'VSL 01 Glycowise.mp4'
        make_video(source)
        E.preferences({'pasta_vsls': str(self.root), 'autoriza_consumo': True})
        state, _ = self.start_squad_fixture('otimizacao', price_table={'quantities': [1, 3, 6], 'unit_prices': [79, 59, 35]})
        ready = self.wait_prepare(state['id'])
        self.assertEqual(ready['status'], 'transcrevendo', ready)
        prod = self.started[0][3]
        self.assertEqual(prod['product'], prod['novo'])
        self.assertTrue(prod['precos_segunda_metade'])
        cfg = prod['automatico']
        self.assertFalse(cfg['forma']['ativo'])
        self.assertEqual([str(k['unitario']) for k in K.parse_task(cfg['demanda'])['kits']], ['79', '59', '35'])

    def test_one_click_needs_authorization_then_starts_with_automatic_config(self):
        vsls = self.root / 'vsls'
        vsls.mkdir()
        make_video(vsls / 'RIP-482 versao final.mp4')
        E.preferences({'pasta_vsls': str(vsls), 'vozes': 'A=voz_a'})
        did = E.add(TASK)['id']
        state = E.act(did, 'abrir')
        self.assertEqual(state['status'], 'pendencia')
        self.assertEqual(state['acao']['tipo'], 'autorizar')
        self.assertFalse(self.started)
        E.act(did, 'autorizar')
        state = self.wait_prepare(did)
        self.assertEqual(state['status'], 'transcrevendo')
        self.assertGreater(state['progresso'], 5)
        src, name, lang, prod = self.started[0]
        self.assertTrue(src.is_file())
        self.assertTrue((vsls / 'RIP-482 versao final.mp4').is_file(), 'o original do editor não pode ser movido')
        self.assertEqual((prod['product'], prod['novo'], prod['esteira']), ('Glucoshield', 'Glycowise', did))
        self.assertEqual(prod['automatico']['vozes'], {'A': 'voz_a'})
        self.assertEqual(prod['automatico']['pasta'], '')
        self.assertEqual(prod['automatico']['forma']['destino'], 'dropper')
        self.assertGreater(E.usage(), 0)
        # Novo clique enquanto transcreve não inicia outra transcrição.
        E.act(did, 'abrir')
        self.assertEqual(len(self.started), 1)

    def test_missing_video_and_missing_product_ask_only_what_is_needed(self):
        E.preferences({'autoriza_consumo': True})
        did = E.add('VSL 7 da Ana\nSquad: Alfa')['id']
        state = E.act(did, 'abrir')
        self.assertEqual(state['acao']['tipo'], 'dados')
        self.assertEqual([c['campo'] for c in state['acao']['campos']], ['produto_novo', 'troca_uso'])
        state = E.act(did, 'dados', {'valores': {'produto_novo': 'Nova', 'troca_uso': 'nao'}})
        self.assertEqual(state['acao']['tipo'], 'video')
        self.assertFalse(self.started)

    def test_usage_change_is_asked_before_starting(self):
        """Sem a resposta, o projeto terminaria sem adaptar o modo de uso (relato do Thomas, VSL de origami)."""
        video = self.root / 'v.mp4'
        make_video(video)
        E.preferences({'autoriza_consumo': True})
        did = E.add(f'Produto novo: Nova\nArquivo: {video}')['id']
        state = E.act(did, 'abrir')
        self.assertEqual((state['status'], state['acao']['tipo']), ('pendencia', 'dados'))
        self.assertEqual(state['mensagem'], E.USAGE_QUESTION)
        question = state['acao']['campos'][0]
        self.assertEqual((question['campo'], question['tipo']), ('troca_uso', 'modo_uso'))
        self.assertIn({'valor': 'capsule', 'rotulo': 'Cápsulas'}, question['formas'])
        self.assertFalse(self.started, 'nada começa sem a resposta')
        with self.assertRaisesRegex(ValueError, 'forma original'):
            E.act(did, 'dados', {'valores': {'troca_uso': 'sim', 'forma_origem': 'dropper'}})
        state = E.act(did, 'dados', {'valores': {'troca_uso': 'sim', 'forma_origem': 'dropper', 'forma_destino': 'capsule',
                                                 'uso_novo': 'Tome 2 cápsulas por dia'}})
        self.wait_prepare(did)
        form = self.started[0][3]['automatico']['forma']
        self.assertEqual((form['ativo'], form['origem'], form['destino'], form['uso_novo']), (True, 'dropper', 'capsule', 'Tome 2 cápsulas por dia'))
        self.assertEqual(E.load()[did]['modo_uso'], 'Conta-gotas → Cápsulas')

    def test_answer_no_starts_without_usage_change(self):
        video = self.root / 'v.mp4'
        make_video(video)
        E.preferences({'autoriza_consumo': True})
        did = E.add(f'Produto novo: Nova\nArquivo: {video}')['id']
        E.act(did, 'abrir')
        E.act(did, 'dados', {'valores': {'troca_uso': 'nao'}})
        self.wait_prepare(did)
        self.assertEqual(self.started[0][3]['automatico']['forma'], {'ativo': False})

    def test_usage_question_skipped_when_the_task_already_answers(self):
        for text, asked in (('Modo de uso: cápsulas para gotas', False), ('Modo de uso: mesmo modo de uso', False),
                            ('Modo de uso: sem troca', False), ('Modo de uso: tomar 2 por dia', True), ('', True)):
            with self.subTest(text=text):
                demand = E.parse_task(f'Produto novo: Nova\n{text}')
                self.assertEqual(E.usage_question_open(demand), asked)
        self.assertFalse(E.usage_question_open({'tipo_trabalho': 'otimizacao'}), 'só preços não troca modo de uso')
        self.assertFalse(E.usage_question_open({'tipo_trabalho': 'ml', 'produto_novo': 'Nova'}))
        self.assertFalse(E.usage_question_open({'produto_novo': 'Nova', 'troca_uso': 'nao'}))

    def test_monthly_limit_blocks_before_consuming(self):
        video = self.root / 'v.mp4'
        make_video(video, 3)
        E.preferences({'autoriza_consumo': True, 'limite_minutos_mes': 0.01})
        did = E.add(f'Produto novo: Nova\nModo de uso: sem troca\nArquivo: {video}')['id']
        state = E.act(did, 'abrir')
        self.assertEqual(state['acao']['tipo'], 'ajustes')
        self.assertIn('Limite mensal', state['mensagem'])
        self.assertFalse(self.started)

    def test_transcription_done_links_project_and_shows_real_stages(self):
        E.preferences({'autoriza_consumo': True})
        video = self.root / 'v.mp4'
        make_video(video)
        did = E.add(f'Produto novo: Nova\nArquivo: {video}')['id']
        E.act(did, 'abrir')
        self.wait_prepare(did)
        projects = self.root / 'Fatiador'
        out = projects / 'Velho_para_Nova'
        out.mkdir(parents=True)
        (out / 'transcricao_bruta.json').write_text('{}')
        T.write(T.plan_path(out), {'produto': 'Velho', 'produto_novo': 'Nova', 'speakers': ['A'],
                                   'itens': [{'id': '1', 'aprovado': True, 'original': 'Velho', 'novo': 'Nova', 'speaker': 'A'}]})
        T.write(A.path(out), {'config': {'pasta': ''}, 'estado': 'pausado', 'fase': 'takes', 'textos': True,
                              'mensagem': 'Escolha a pasta dos takes deste produto para montar as sobreposições.'})
        with patch.object(STORAGE, 'roots', return_value=[projects.resolve()]):
            E.transcription_done(did, out.name)
            state = E.detail(did)
            self.assertEqual(state['status'], 'revisao')
            self.assertEqual(state['acao']['tipo'], 'takes')
            done = {s['chave']: s['feito'] for s in state['etapas']}
            self.assertTrue(done['transcricao'] and done['produto_antigo'] and done['textos'])
            self.assertFalse(done['falas'] or done['takes'] or done['entrega'])
            self.assertTrue(0 < state['progresso'] < 100)
            board = E.board()['itens']
            self.assertEqual(board[0]['id'], did)
            self.assertFalse(any(c['id'] == 'projeto:' + out.name for c in board), 'projeto da demanda não aparece duplicado')

    def test_squad_prevision_is_asked_after_transcription(self):
        """A previsão vai ao Squad depois da transcrição (menções já contadas); a task fica 'A iniciar' até lá."""
        E.preferences({'autoriza_consumo': True})
        video = self.root / 'v.mp4'
        make_video(video)
        did = E.add(f'Produto novo: Nova\nModo de uso: cápsulas para gotas\nArquivo: {video}', 'squad', 'squad-11111111-2222-3333-4444-555555555555')['id']
        E.update(did, tipo_trabalho='ripagem')
        E.act(did, 'abrir')
        self.wait_prepare(did)
        self.assertNotIn('squad_previsao', E.view(did), 'antes da transcrição não pede a previsão')
        projects = self.root / 'Fatiador'
        out = projects / 'Velho_para_Nova'
        out.mkdir(parents=True)
        (out / 'transcricao_bruta.json').write_text('{}')
        with patch.object(STORAGE, 'roots', return_value=[projects.resolve()]):
            E.transcription_done(did, out.name)
            state = E.view(did)
            self.assertEqual(state['squad_previsao'], {'task_id': '11111111-2222-3333-4444-555555555555', 'troca_uso': 'sim'})
            E.act(did, 'previsao-enviada')
            self.assertNotIn('squad_previsao', E.view(did))
            self.assertTrue(E.load()[did]['previsao_enviada'])
        self.assertNotIn('squad_previsao', E.view(E.add(TASK)['id']), 'demanda que não é do Squad não pede previsão')
        self.assertEqual(E.usage_answer({'modo_uso': 'sem troca'}), 'nao')
        self.assertEqual(E.usage_answer({'troca_uso': 'nao', 'modo_uso': 'Sem troca de modo de uso'}), 'nao')
        self.assertEqual(E.usage_answer({'modo_uso': 'tomar 2 por dia'}), '', 'sem resposta, o editor marca na previsão')

    def test_same_vsl_asks_before_reusing_the_previous_transcription(self):
        from plataforma import projetos as P
        E.preferences({'autoriza_consumo': True})
        video = self.root / 'v.mp4'
        make_video(video)
        projects = self.root / 'Fatiador'
        old = projects / 'Velho_para_Antigo'
        old.mkdir(parents=True)
        (old / 'transcricao_bruta.json').write_text('{"utterances": []}')
        P.create_meta(old, 'Velho', 'Antigo')
        P.record_source(old, video, E.preferences()['idioma'])
        with patch.object(STORAGE, 'roots', return_value=[projects.resolve()]):
            did = E.add(f'Produto novo: Nova\nModo de uso: sem troca\nArquivo: {video}')['id']
            state = E.act(did, 'abrir')
            self.assertEqual((state['status'], state['acao']['tipo'], state['secundaria']['tipo']), ('pendencia', 'reaproveitar', 'transcrever-de-novo'))
            self.assertIn('já foi transcrita', state['mensagem'])
            self.assertFalse(self.started, 'nada começa antes da resposta')
            E.act(did, 'reaproveitar')
            self.wait_prepare(did)
            self.assertEqual(Path(self.started[0][3]['reaproveitar']).resolve(), old.resolve())
            self.assertEqual(E.usage(), 0, 'transcrição reaproveitada não conta minutos')
            # Outra demanda da mesma VSL: o editor prefere transcrever de novo.
            other = E.add(f'Produto novo: Outra\nModo de uso: sem troca\nArquivo: {video}')['id']
            E.act(other, 'abrir')
            E.act(other, 'transcrever-de-novo')
            self.wait_prepare(other)
            self.assertNotIn('reaproveitar', self.started[1][3])
            self.assertGreater(E.usage(), 0)

    def test_shared_folder_source(self):
        inbox = self.root / 'inbox'
        inbox.mkdir()
        (inbox / 'task-1.txt').write_text(TASK, encoding='utf-8')
        E.preferences({'pasta_demandas': str(inbox)})
        E.sync_sources(force=True)
        rows = list(E.load().values())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['origem'], 'pasta')
        # Edição do editor prevalece sobre a releitura do arquivo.
        E.set_fields(rows[0]['id'], {'produto_novo': 'Outro'})
        (inbox / 'task-1.txt').write_text(TASK + '\n', encoding='utf-8')
        E.sync_sources(force=True)
        self.assertEqual(E.load()[rows[0]['id']]['produto_novo'], 'Outro')

    def test_takes_folder_matches_product_subfolder_only_when_unique(self):
        takes = self.root / 'takes'
        (takes / 'GLYCOWISE').mkdir(parents=True)
        (takes / 'Outro').mkdir()
        E.preferences({'pasta_takes': str(takes)})
        self.assertEqual(E.find_takes({'produto_novo': 'Glycowise'}), str((takes / 'GLYCOWISE').resolve()))
        self.assertEqual(E.find_takes({'produto_novo': 'Inexistente'}), '')

    def fake_download(self, gate=None):
        sample = self.root / 'baixado.mp4'
        make_video(sample)

        def download(job, url):
            if gate is not None:
                gate.wait(10)
            vid = 'teste' + str(time.monotonic_ns())[-8:]
            M.vdir(vid).mkdir(parents=True)
            (M.vdir(vid) / 'original.mp4').write_bytes(sample.read_bytes())
            M.write_meta(vid, id=vid, arquivo='original.mp4')
            return vid
        return download

    def test_video_downloads_while_waiting_for_authorization(self):
        with patch.object(E, 'download_video', self.fake_download()):
            did = E.add(TASK)['id']
            E.act(did, 'abrir')
            state = self.wait_prepare(did)
            self.assertEqual((state['status'], state['acao']['tipo']), ('pendencia', 'autorizar'))
            self.assertTrue(state['etapas'][0]['feito'], 'o vídeo já está baixado')
            self.assertFalse(self.started, 'sem autorização não transcreve')
            kept = Path(E.load()[did]['video_local'])
            self.assertTrue(kept.is_file() and kept.is_relative_to(E.ROOT / 'videos'))
            E.act(did, 'autorizar')
            state = self.wait_prepare(did)
            self.assertEqual(state['status'], 'transcrevendo')
            self.assertEqual(len(self.started), 1)

    def test_free_text_task_downloads_while_asking_only_the_product(self):
        import threading
        gate = threading.Event()
        E.preferences({'autoriza_consumo': True})
        with patch.object(E, 'download_video', self.fake_download(gate)):
            did = E.add('baixar e começar a VSL 3\nhttps://drive.google.com/file/d/abc123/view')['id']
            state = E.act(did, 'abrir')
            self.assertEqual((state['status'], state['acao']['tipo']), ('pendencia', 'dados'), 'a pergunta aparece durante o download')
            self.assertIn('baixando', state['aviso'])
            gate.set()
            state = self.wait_prepare(did)
            self.assertEqual(state['acao']['tipo'], 'dados')
            self.assertFalse(self.started, 'sem o produto novo não transcreve')
            state = E.act(did, 'dados', {'valores': {'produto_novo': 'Golden Brain', 'troca_uso': 'nao'}})
            state = self.wait_prepare(did)
            self.assertEqual(state['status'], 'transcrevendo')
            self.assertEqual(self.started[0][3]['novo'], 'Golden Brain')

    def test_known_product_is_suggested(self):
        takes = self.root / 'takes'
        (takes / 'Golden Brain').mkdir(parents=True)
        (takes / 'UGC').mkdir()
        E.preferences({'pasta_takes': str(takes), 'autoriza_consumo': True})
        did = E.add('Golden Brain urgente\nhttps://drive.google.com/file/d/abc123/view')['id']
        with patch.object(E, 'download_video', self.fake_download()):
            state = E.act(did, 'abrir')
            self.wait_prepare(did)
        self.assertEqual(state['acao']['campos'][0].get('sugestao'), 'Golden Brain')

    def test_authorizing_during_download_starts_when_download_ends(self):
        import threading
        gate = threading.Event()
        with patch.object(E, 'download_video', self.fake_download(gate)):
            did = E.add(TASK)['id']
            state = E.act(did, 'abrir')
            self.assertEqual(state['status'], 'baixando')
            self.assertEqual(state['acao']['tipo'], 'autorizar')
            state = E.act(did, 'autorizar')
            self.assertEqual(state['status'], 'baixando')
            gate.set()
            state = self.wait_prepare(did)
            self.assertEqual(state['status'], 'transcrevendo')
            self.assertEqual(len(self.started), 1)

    def test_new_squad_task_starts_alone_but_old_ones_wait(self):
        video = self.root / 'v.mp4'
        make_video(video)
        inbox = self.root / 'inbox'
        inbox.mkdir()
        (inbox / 'antiga.txt').write_text(f'VSL antiga\nProduto novo: Velha\nModo de uso: mesmo\nArquivo: {video}', encoding='utf-8')
        E.preferences({'pasta_demandas': str(inbox), 'autoriza_consumo': True})
        E.sync_sources(force=True)
        self.assertEqual(E.auto_candidates(), [], 'o que já estava na pasta não começa sozinho')
        (inbox / 'nova.txt').write_text(f'VSL nova\nProduto novo: Nova\nModo de uso: mesmo\nArquivo: {video}', encoding='utf-8')
        E.sync_sources(force=True)
        waiting = E.auto_candidates()
        self.assertEqual([E.load()[d]['titulo'] for d in waiting], ['VSL nova'])
        E.auto_start(waiting)
        self.wait_prepare(waiting[0])
        self.assertEqual(len(self.started), 1)
        self.assertEqual(self.started[0][3]['novo'], 'Nova')
        E.preferences({'iniciar_automaticamente': False})
        self.assertEqual(E.auto_candidates(), [])

    def test_old_task_due_today_starts_alone_and_shows_in_today(self):
        video = self.root / 'v.mp4'
        make_video(video)
        inbox = self.root / 'inbox'
        inbox.mkdir()
        (inbox / 'antiga.txt').write_text(f'VSL antiga\nProduto novo: Velha\nArquivo: {video}\nPrazo: 01/01/2020', encoding='utf-8')
        (inbox / 'hoje.txt').write_text(f'VSL de hoje\nProduto novo: Hoje\nArquivo: {video}\nEntrega: hoje', encoding='utf-8')
        E.preferences({'pasta_demandas': str(inbox), 'autoriza_consumo': True})
        E.sync_sources(force=True)
        waiting = E.auto_candidates()
        self.assertEqual([E.load()[d]['titulo'] for d in waiting], ['VSL de hoje'], 'histórico espera; a entrega do dia começa')
        cards = {c['titulo']: c for c in E.board()['itens']}
        self.assertEqual(cards['VSL de hoje']['prazo_dias'], 0)
        self.assertLess(cards['VSL antiga']['prazo_dias'], 0)
        self.assertFalse(cards['VSL antiga']['recebida_hoje'], 'primeira leitura da pasta não é "recebida hoje"')

    def test_review_on_vsl_screen_uses_studio_rules_and_resumes(self):
        out = self.root / 'projeto'
        plan = {'produto': 'Glucoshield', 'produto_novo': 'Glycowise', 'speakers': ['A'], 'samples': {'A': {'arquivo': 'trocas/amostras/a.mp3'}},
                'itens': [{'id': 'r1', 'inicio_ms': 41000, 'fim_ms': 43000, 'original': 'Try Glukashield today', 'novo': 'Try Glycowise today',
                           'speaker': 'A', 'aprovado': False, 'mencoes_revisar': ['Glukashield']}]}
        with patch.object(T, 'load', return_value=plan), patch.object(T, 'source', return_value=out / '_fonte.mp4'):
            review = E.review_for(out, 'Há menções com grafia aproximada. Confira os trechos marcados em Falas.')
            self.assertEqual(review['tipo'], 'mencoes')
            self.assertEqual(review['itens'][0]['mencoes'], ['Glukashield'])
            self.assertEqual(review['fonte'], '_fonte.mp4')
            voices = E.review_for(out, 'Defina a voz para speaker A em Gerar falas por speaker. As amostras locais estão disponíveis.')
            [speaker] = voices['speakers']
            self.assertEqual({k: speaker[k] for k in ('speaker', 'amostra', 'clonavel', 'atual', 'aviso')},
                             {'speaker': 'A', 'amostra': 'trocas/amostras/a.mp3', 'clonavel': False, 'atual': '', 'aviso': ''})
            self.assertIn(voices['provider'], ('elevenlabs', 'minimax'))
            self.assertIsNone(E.review_for(out, 'A legenda ficou vazia.'))
        with patch.object(T, 'save') as save, patch.object(A, 'submit') as submit:
            E.apply_review(out, 'mencoes', {'decisoes': {'r1': True, 'r2': False}})
            save.assert_called_once_with(out, [{'id': 'r1', 'aprovado': True}, {'id': 'r2', 'mencao_descartada': True}])
            submit.assert_called_once_with(out)
            with self.assertRaises(ValueError):
                E.apply_review(out, 'mencoes', {'decisoes': {}})
        state = {'config': {'vozes': {'B': 'vb'}}}
        with patch.object(A, 'load', return_value=state), patch.object(T, 'write') as write, patch.object(A, 'submit'):
            E.apply_review(out, 'vozes', {'vozes': {'A': ' voz_a '}, 'padrao': True})
            self.assertEqual(state['config']['vozes'], {'B': 'vb', 'A': 'voz_a'})
            write.assert_called_once()
            self.assertEqual(E.preferences()['vozes'], {'A': 'voz_a'})
            with self.assertRaises(ValueError):
                E.apply_review(out, 'vozes', {'vozes': {'A': 'id com espaço'}})

    def test_voice_review_clones_from_the_speaker_sample_without_an_id(self):
        out = self.root / 'clone'
        (out / 'trocas/amostras').mkdir(parents=True)
        (out / 'trocas/amostras/a.mp3').write_bytes(b'x')
        plan = {'speakers': ['A', 'B'], 'samples': {'A': {'arquivo': 'trocas/amostras/a.mp3'}}, 'itens': []}
        state = {'config': {'vozes': {'A': '1', 'B': 'vb_antiga_voz'}}}
        with patch.object(T, 'load', return_value=plan), patch.object(A, 'load', return_value=state), \
                patch.object(T, 'write'), patch.object(A, 'submit'):
            review = E.review_for(out, 'Defina a voz para speaker A, B em Gerar falas por speaker.')
            self.assertEqual([(x['speaker'], x['clonavel'], x['atual']) for x in review['speakers']],
                             [('A', True, ''), ('B', False, 'vb_antiga_voz')], 'ID inválido não aparece como voz atual')
            E.apply_review(out, 'vozes', {'vozes': {'A': 'CLONAR', 'B': 'voz_da_conta_b'}, 'padrao': ['A', 'B']})
            self.assertEqual(state['config']['vozes'], {'B': 'voz_da_conta_b'}, 'o ID inválido do A sai')
            self.assertEqual(state['config']['clonar'], ['A'])
            self.assertEqual(E.preferences()['vozes'], {'B': 'voz_da_conta_b'}, 'clone não vira voz padrão')
            with self.assertRaisesRegex(ValueError, 'amostra'):
                E.apply_review(out, 'vozes', {'vozes': {'B': 'CLONAR'}})
            E.apply_review(out, 'vozes', {'vozes': {'A': 'voz_da_conta_a'}})
            self.assertEqual(state['config']['clonar'], [], 'escolher uma voz desfaz a clonagem')

    def test_opened_project_accepts_the_takes_folder_on_the_panel(self):
        out = self.root / 'projeto_aberto'
        out.mkdir()
        takes = self.root / 'takes_produto'
        takes.mkdir()
        (takes / '1 POTE.mp4').write_bytes(b'x')
        state = {'config': {'pasta': ''}}
        with patch.object(E.STORAGE, 'job_folder', return_value=out), patch.object(E.STORAGE, 'is_job', return_value=True), \
                patch.object(A, 'load', return_value=state), patch.object(T, 'write'), patch.object(A, 'submit') as submit, \
                patch.object(E, 'detail', return_value={}):
            E.act('projeto:projeto_aberto', 'takes', {'pasta': str(takes)})
            self.assertEqual(state['config']['pasta'], str(takes.resolve()))
            submit.assert_called_once_with(out)
            with self.assertRaisesRegex(ValueError, 'pasta'):
                E.act('projeto:projeto_aberto', 'takes', {'pasta': str(self.root / 'nao_existe')})

    def test_product_without_folder_uses_the_single_ugc_folder(self):
        takes = self.root / 'takes'
        (takes / 'Outro produto').mkdir(parents=True)
        (takes / 'Takes UGC').mkdir()
        E.preferences({'pasta_takes': str(takes)})
        self.assertEqual(E.find_takes({'produto_novo': 'Produto Novo'}), str((takes / 'Takes UGC').resolve()))
        (takes / 'Genericos').mkdir()
        self.assertEqual(E.find_takes({'produto_novo': 'Produto Novo'}), '')

    def test_automatic_reviews_stay_on_vsl_when_offer_masks_pending_speaker(self):
        out = self.root / 'projeto'
        plan = {'speakers': ['A', 'B'], 'itens': [
            dict(id='r', original='Old', novo='New', aprovado=True, speaker='A',
                 speaker_pendente=True, speaker_sugerido='B', inicio_ms=1, fim_ms=900)]}
        T.write(T.plan_path(out), plan)
        state = dict(estado='pausado', fase='textos', textos=False,
                     config={'demanda': 'Valores: 2/3/6 → [79-69-49]'},
                     mensagem='A VSL oferece o kit de 1, que não está na task (2/3/6).')
        T.write(A.path(out), state)
        result = E.project_state(out)
        self.assertEqual(result['acao']['tipo'], 'speakers')
        self.assertEqual(result['revisao']['itens'][0]['sugestao'], 'B')
        with patch.object(A, 'submit'):
            E.apply_review(out, 'speakers', {'speakers': {'r': 'B'}})
        self.assertEqual(T.load(out)['itens'][0]['speaker'], 'B')
        result = E.project_state(out)
        self.assertEqual(result['acao']['tipo'], 'kits')
        kits = result['revisao']['kits']
        self.assertEqual([k['total'] for k in kits], ['158', '207', '294'])
        for bad in ([], ['1', '3', '0'], ['1', '1', '6']):
            with self.assertRaises(ValueError):
                E.apply_review(out, 'kits', dict(originais=bad, kits=kits))
        self.assertFalse((out / 'trocas/ofertas.json').exists())
        for message, expected in [('Informe o produto original em Falas.', 'identificar'),
                                  ('Erro inesperado', 'retomar')]:
            T.write(A.path(out), dict(state, mensagem=message))
            self.assertEqual(E.project_state(out)['acao']['tipo'], expected)

    def test_states_that_need_the_editor_do_not_offer_a_blind_retry(self):
        out = self.root / 'projeto'
        T.write(T.plan_path(out), {'produto': 'Olacept', 'produto_novo': 'Novo', 'speakers': ['A'], 'itens': []})
        base = dict(fase='takes', textos=False, config={})
        # Produto ainda não confirmado para a busca na imagem: pede a confirmação, não "Tentar novamente".
        T.write(A.path(out), dict(base, estado='pausado', mensagem='Confirme o nome do produto original em Falas antes da busca visual.'))
        result = E.project_state(out)
        self.assertEqual(result['acao']['tipo'], 'identificar')
        self.assertTrue(result['revisao']['so_visual'])
        with self.assertRaisesRegex(ValueError, 'Olacept'):
            E.apply_review(out, 'identificar', {'produto': 'Outro', 'aliases': '', 'novo': 'Novo'})
        # Chave ou créditos do serviço de voz: leva aos Ajustes e mantém a nova tentativa como secundária.
        T.write(A.path(out), dict(base, estado='pausado', mensagem='A chave do serviço de voz é inválida ou expirou (HTTP 401).'))
        result = E.project_state(out)
        self.assertEqual(result['acao']['tipo'], 'ajustes')
        self.assertEqual(result['secundaria']['tipo'], 'retomar')
        # Entrega invalidada depois de pronta: não mostra "Entrega pronta" sem arquivo.
        T.write(A.path(out), dict(base, estado='concluido', entrega={'xml': 'x.xml'}, mensagem='Entrega pronta.'))
        with patch.object(A, 'view', return_value={'ativo': True, 'estado': 'concluido', 'fase': 'takes', 'entrega': None,
                                                     'mensagem': 'A montagem ou os arquivos mudaram. Prepare uma nova entrega na etapa Entrega.', 'job': None}):
            result = E.project_state(out)
        self.assertEqual(result['status'], 'revisao')
        self.assertEqual(result['acao']['rotulo'], 'Preparar nova entrega')

    def test_what_the_app_can_repeat_shows_no_button(self):
        out = self.root / 'projeto'
        T.write(T.plan_path(out), {'produto': 'Olacept', 'produto_novo': 'Novo', 'speakers': ['A'], 'itens': []})
        base = dict(fase='vozes', textos=False, config={}, estado='pausado')
        # Falha passageira com nova tentativa marcada: "continuando", sem "Tentar novamente".
        T.write(A.path(out), dict(base, mensagem='Serviço de voz instável (HTTP 503). O app tenta de novo sozinho em 30 s.',
                                  falha_passageira=True, nova_tentativa_em=4102444800))
        with patch.object(A, 'submit') as submit:
            result = E.project_state(out)
        submit.assert_not_called()
        self.assertEqual(result['status'], 'processando')
        self.assertIsNone(result['acao'])
        # App fechado no meio: continua sozinho uma vez, sem botão.
        E._AUTO_RESUMED.discard(str(out))
        T.write(A.path(out), dict(base, estado='executando', mensagem='Gerando vozes'))
        with patch.object(A, 'submit') as submit:
            result = E.project_state(out)
            self.assertEqual(result['status'], 'processando')
            submit.assert_called_once()
            # Parou de novo na mesma abertura: volta a oferecer "Continuar".
            self.assertEqual(E.project_state(out)['acao']['rotulo'], 'Continuar')
        E._AUTO_RESUMED.discard(str(out))

    def test_voice_key_refusal_points_to_settings_and_resumes_after_new_key(self):
        from plataforma import projetos as PROJ
        out = self.root / 'projeto'
        T.write(T.plan_path(out), {'produto': 'Olacept', 'produto_novo': 'Novo', 'speakers': ['A'], 'itens': []})
        refused = 'A chave do serviço de voz é inválida. Atualize a chave em Ajustes → Integrações. (HTTP 401 · invalid_api_key)'
        # Pausa gravada antes da correção: uma fala por vez, todas recusadas pela conta.
        old = dict(fase='vozes', textos=False, config={}, estado='pausado',
                   mensagem='Não foi possível gerar esta fala. Regere o trecho ou importe uma gravação.',
                   falhas_voz={f'r{i}': refused for i in range(18)})
        T.write(A.path(out), old)
        result = E.project_state(out)
        self.assertEqual(result['acao']['tipo'], 'ajustes')
        self.assertIn('Ajustes', result['mensagem'] if 'mensagem' in result else json.dumps(result, ensure_ascii=False))
        # Uma falha da própria fala (não da conta) continua pedindo a revisão do trecho.
        T.write(A.path(out), dict(old, falhas_voz={'r1': refused, 'r2': 'Texto vazio para esta voz.'}))
        self.assertNotEqual(E.project_state(out)['acao']['tipo'], 'ajustes')
        # Chave nova salva: a VSL parada pela conta volta a andar sozinha; pausa manual fica como está.
        T.write(A.path(out), old)
        manual = self.root / 'manual'
        T.write(A.path(manual), dict(old, pausa_manual=True))
        listing = [{'caminho': str(out)}, {'caminho': str(manual)}]
        with patch.object(E, 'load', return_value={}), patch.object(PROJ, 'listing', return_value=listing), \
                patch.object(A, 'active', return_value=False), patch.object(A, 'submit') as submit:
            self.assertEqual(E.resume_after_voice_key(), 1)
        submit.assert_called_once_with(out)

    def test_account_errors_are_recognized_without_matching_text_failures(self):
        self.assertTrue(A.account_error('Os créditos do serviço de voz acabaram.'))
        self.assertTrue(A.account_error('A chave do serviço de voz é inválida.'))
        self.assertFalse(A.account_error('Texto vazio para esta voz.'))
        self.assertFalse(A.account_error(None))

    def test_overlap_choice_survives_automatic_selection(self):
        out = self.root / 'projeto'
        short = dict(id='curta', original='Old', novo='New', inicio_ms=100, fim_ms=200, aprovado=True)
        long = dict(id='longa', original='Old deal', novo='New deal', inicio_ms=100, fim_ms=300, aprovado=True)
        T.write(T.plan_path(out), {'itens': [short, long]})
        review = E.review_for(out, 'Há frases aprovadas sobrepostas.')
        self.assertEqual(review['sugestao'], 'longa')
        with patch.object(A, 'submit'):
            E.apply_review(out, 'sobreposicao', {'manter': 'longa', 'ids': ['curta', 'longa']})
        saved = T.load(out)
        self.assertEqual([r['id'] for r in A.candidates(saved)], ['longa'])
        self.assertFalse(saved['itens'][0]['aprovado'])

    def test_script_alert_can_create_replacement_for_original_audio(self):
        from plataforma import coerencia
        out = self.root / 'projeto'
        T.write(T.plan_path(out), {'speakers': ['A'], 'itens': [], 'produto_novo': 'New'})
        T.write(out / 'transcricao_bruta.json', {'words': [{'text': 'Price', 'speaker': 'A', 'start': 100, 'end': 500}]})
        pending = {'id': 'alerta', 'inicio_ms': 100, 'fim_ms': 500, 'texto': 'Price', 'id_fala': None}
        with patch.object(coerencia, 'check', return_value={'pendencias': [pending]}), patch.object(A, 'submit'):
            E.apply_review(out, 'alerta-roteiro', {'alerta': 'alerta', 'decisao': 'editar', 'texto': 'New price'})
        plan = T.load(out)
        [row] = plan['itens']
        self.assertEqual((row['novo'], row['speaker'], row['aprovado']), ('New price', 'A', True))
        self.assertEqual(plan['recuperadas_visuais'][0]['origem'], 'revisao_roteiro')

    def test_speaker_and_audio_review_one_excerpt_at_a_time(self):
        out = self.root / 'projeto'
        audio = {'fit': 'trocas/audio/r2.wav', 'aprovado': False, 'texto_hash': 'h2', 'analise': {'alertas': [{'texto': 'today today'}]}}
        plan = {'speakers': ['A', 'B', 'A_CONFIRMAR'], 'samples': {'B': {'arquivo': 'trocas/amostras/b.mp3'}},
                'itens': [{'id': 'r1', 'inicio_ms': 1000, 'fim_ms': 2000, 'original': 'Hi', 'novo': 'Hi', 'speaker': 'A_CONFIRMAR', 'aprovado': True},
                          {'id': 'r2', 'inicio_ms': 3000, 'fim_ms': 4000, 'original': 'Go', 'novo': 'Go now', 'speaker': 'A', 'aprovado': True, 'audio': audio},
                          {'id': 'r3', 'inicio_ms': 5000, 'fim_ms': 6000, 'original': 'Ok', 'novo': 'Ok', 'speaker': 'B', 'aprovado': True, 'speaker_pendente': True}]}
        with patch.object(T, 'load', return_value=plan), patch.object(T, 'source', return_value=out / '_fonte.mp4'):
            review = E.review_for(out, 'Há speaker a confirmar. Ouça o original e confirme a pessoa na etapa Falas.')
            self.assertEqual(review['tipo'], 'speakers')
            self.assertEqual([x['id'] for x in review['itens']], ['r1', 'r3'])
            self.assertEqual([x['sugestao'] for x in review['itens']], ['', 'B'])
            self.assertEqual([x['speaker'] for x in review['speakers']], ['A', 'B'])
            audios = E.review_for(out, 'Um áudio tem alertas. Ouça e aprove em Falas antes de retomar.')
            self.assertEqual(audios['tipo'], 'audios')
            self.assertEqual(audios['itens'][0]['alertas'], ['today today'])
            self.assertEqual(audios['itens'][0]['speaker'], 'A')
        from plataforma import editorial as ED
        with patch.object(T, 'load', return_value=plan), patch.object(ED, 'assign') as assign, patch.object(T, 'approve_audio') as approve, \
                patch.object(A, 'submit') as submit:
            E.apply_review(out, 'speakers', {'speakers': {'r1': 'A', 'r3': 'B'}})
            self.assertEqual(sorted(c.args[1]['speaker'] for c in assign.call_args_list), ['A', 'B'])
            assign.reset_mock()
            E.apply_review(out, 'audios', {'aprovar': {'r2': 'h2'}, 'speaker': {'r3': 'B'}})
            approve.assert_called_once_with(out, 'r2', 'h2')
            assign.assert_called_once_with(out, {'speaker': 'B', 'ids': ['r3']})
            self.assertEqual(submit.call_count, 2)
            for body in ({'speakers': {'r1': 'Z'}}, {'speakers': {'r1': 'A_CONFIRMAR'}}, {}):
                with self.assertRaises(ValueError):
                    E.apply_review(out, 'speakers', body)

    def test_automatic_validation_accepts_missing_takes_folder_only_when_optional(self):
        with self.assertRaises(ValueError):
            A.validate({'pasta': '', 'autoriza': True}, False)
        self.assertEqual(A.validate({'pasta': '', 'autoriza': True, 'pasta_opcional': True}, False)['pasta'], '')


if __name__ == '__main__':
    unittest.main()
