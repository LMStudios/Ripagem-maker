"""ML com vídeos escolhidos no computador (link do Drive sem acesso) e otimização só de preços quando a VSL já fala do
produto novo (ex.: VSL MOD do próprio funil)."""
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import test_esteira as esteira_base
import test_nome_produto as NPT
import test_squad_fluxo as SFT
from plataforma import automatico as A, demandas as D, esteira as E, nome_produto as NP, otimizacao as OT
from plataforma import projetos as PROJ, squad_fluxo as SF


class MlLocalFilesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.start, self.end = self.root / 'abertura.mp4', self.root / 'base.mov'
        self.start.write_bytes(b'a')
        self.end.write_bytes(b'b')

    def test_chosen_files_replace_the_links(self):
        drive = {'start': {'link': 'https://drive.google.com/file/d/abc/view', 'from': '', 'to': '01:13'},
                 'end': {'link': 'https://drive.google.com/file/d/def/view', 'from': '', 'to': ''}}
        plan = SF.ml_plan(SFT.row(ml_cut=drive, pitch_time='12:00'), SFT.PEOPLE,
                          {'arquivos': {'inicio': str(self.start), 'fim': str(self.end)}})
        self.assertEqual((plan['base_arquivo'], plan['variacoes'][0]['arquivo']), (str(self.end), str(self.start)))
        D.validate(plan)

    def test_files_alone_are_enough_and_missing_file_is_explained(self):
        empty = {'start': {'link': '', 'to': '01:13'}, 'end': {'link': ''}}
        with self.assertRaisesRegex(ValueError, 'VSL do início e da VSL do fim'):
            SF.ml_plan(SFT.row(ml_cut=empty, pitch_time='12:00'), SFT.PEOPLE)
        plan = SF.ml_plan(SFT.row(ml_cut=empty, pitch_time='12:00'), SFT.PEOPLE,
                          {'arquivos': {'inicio': str(self.start), 'fim': str(self.end)}})
        D.validate(plan)
        self.end.unlink()
        with self.assertRaisesRegex(ValueError, 'VSL base: o vídeo escolhido no computador não foi encontrado'):
            D.validate(plan)

    def test_execute_uses_the_local_files_without_downloading(self):
        plan = SF.ml_plan(SFT.row(pitch_time='50:40'), SFT.PEOPLE, {'arquivos': {'inicio': str(self.start), 'fim': str(self.end)}})
        durations = {'lead': 150.0, 'base': 1500.0}
        specs = []
        job = SimpleNamespace(cancel=False, id='job1', context='', step='', result=None)
        with tempfile.TemporaryDirectory() as out, \
                mock.patch.object(D, 'download', side_effect=AssertionError('não baixa: o arquivo foi escolhido')), \
                mock.patch.object(D, 'local_video', side_effect=lambda job, file, label: 'base' if file.endswith('.mov') else 'lead') as local, \
                mock.patch.object(D.M, 'read_meta', side_effect=lambda vid: {'probe': {'duracao': durations[vid]}}), \
                mock.patch.object(D.M, 'render_job', side_effect=lambda job, spec: specs.append(spec) or {'arquivo': 'x.mp4'}), \
                mock.patch.object(D.M, 'OUT_DIR', Path(out)):
            D.execute(job, plan)
        self.assertEqual(local.call_count, 2)
        self.assertEqual((specs[0]['lead']['video'], specs[0]['body']['video']), ('lead', 'base'))

    def test_local_video_enters_the_library(self):
        job = SimpleNamespace(cancel=False, step='', context='')
        with tempfile.TemporaryDirectory() as lib, mock.patch.object(D.M, 'vdir', side_effect=lambda vid: Path(lib) / vid), \
                mock.patch.object(D.M, 'probe', return_value={'duracao': 3.0}), \
                mock.patch.object(D.M, 'write_meta') as meta, mock.patch.object(D, 'phase'):
            vid = D.local_video(job, str(self.end), 'VSL base')
            copied = Path(lib) / vid / 'original.mov'
            self.assertEqual(copied.read_bytes(), b'b')
        self.assertEqual(meta.call_args.kwargs['origem_arquivo'], str(self.end))

    def test_failed_download_says_which_video(self):
        plan = SF.ml_plan(SFT.row(pitch_time='50:40'), SFT.PEOPLE)
        job = SimpleNamespace(cancel=False, id='job1', context='', step='', result=None)
        with mock.patch.object(D, 'download', side_effect=ValueError('O Drive pediu login.')):
            with self.assertRaisesRegex(ValueError, '^VSL base: O Drive pediu login'):
                D.execute(job, plan)

    def test_drive_html_pages_explain_the_reason(self):
        drive = 'https://drive.google.com/uc?export=download&id=x'
        self.assertIn('não está compartilhado', D.html_error('<a href="https://accounts.google.com/ServiceLogin">', drive))
        self.assertIn('excesso de acessos', D.html_error('Too many users have viewed or downloaded this file', drive))
        self.assertIn('escolha o arquivo aqui', D.html_error('<html>player</html>', 'https://site.example.com/v'))


class MlCardTests(unittest.TestCase):
    """Tela da VSL de ML: links para baixar e vídeos escolhidos no computador."""
    tearDown = esteira_base.FlowTests.tearDown
    fake_start = esteira_base.FlowTests.fake_start

    def setUp(self):
        esteira_base.FlowTests.setUp(self)
        self.did = 'squad-ml1'
        cut = {'start': {'link': 'https://drive.google.com/file/d/abc/view', 'to': '01:13'},
               'end': {'link': 'https://drive.google.com/file/d/def/view'}}
        demands = E.load()
        demands[self.did] = {'id': self.did, 'titulo': 'FUNIL VSL 02 - YOBURN - ML 267', 'origem': 'squad', 'tipo_trabalho': 'ml',
                             'produto_novo': 'Yoburn', 'ml_task': {'ml_cut': cut, 'name': 'ML 267'}, 'campos': {},
                             'bloqueio': {'tipo': 'ml', 'mensagem': 'VSL base: O Drive pediu login.'}}
        E.save(demands)

    def card(self):
        return E.ml_view(E.load()[self.did], {'id': self.did})

    def test_error_card_shows_links_then_chosen_file_clears_the_error(self):
        card = self.card()
        self.assertEqual(card['status'], 'pendencia')
        self.assertEqual([(v['papel'], v['link'], v['arquivo']) for v in card['ml_videos']],
                         [('inicio', 'https://drive.google.com/file/d/abc/view', ''), ('fim', 'https://drive.google.com/file/d/def/view', '')])
        data = b'video-bytes'
        E.receive_ml_video(self.did, 'fim', io.BytesIO(data), len(data), 'VSL base.mov')
        card = self.card()
        self.assertEqual(card['status'], 'nova')
        self.assertEqual(card['ml_videos'][1]['arquivo'], 'VSL base.mov')
        self.assertIn('Vídeo escolhido: VSL base', card['mensagem'])
        # Trocar o arquivo substitui o anterior (sem acumular cópias).
        E.receive_ml_video(self.did, 'fim', io.BytesIO(data), len(data), 'outro.mp4')
        kept = sorted(p.name for p in (E.ROOT / 'videos').glob(f'{self.did}-ml-fim*'))
        self.assertEqual(kept, [f'{self.did}-ml-fim.mp4'])

    def test_upload_refuses_wrong_role_or_type(self):
        with self.assertRaisesRegex(ValueError, 'abertura ou da VSL base'):
            E.receive_ml_video(self.did, 'meio', io.BytesIO(b'x'), 1, 'a.mp4')
        with self.assertRaisesRegex(ValueError, 'mp4, mov'):
            E.receive_ml_video(self.did, 'fim', io.BytesIO(b'x'), 1, 'a.txt')


class KeepsProductTests(unittest.TestCase):
    """A VSL já fala do produto novo: só preços. Produtos diferentes (mesmo parecidos) continuam sendo troca."""

    def test_given_old_name_equal_to_new(self):
        d = NPT.transcript(['Erehoney'])[0]
        self.assertTrue(NP.keeps_product(d, {'product': 'EREHONEY', 'novo': 'Erehoney'}))
        self.assertTrue(NP.keeps_product(d, {'product': 'Ere Honey', 'novo': 'Erehoney'}))
        self.assertFalse(NP.keeps_product(d, {'product': 'Honey Power', 'novo': 'Erehoney'}))
        self.assertFalse(NP.keeps_product(d, {'product': 'GlucoTrust', 'novo': 'GlucoTrust Pro'}))

    def test_no_name_and_the_vsl_speaks_of_the_new_product(self):
        d = NPT.transcript(['Erehoney', 'EreHoney', 'Erehoney'])[0]
        self.assertTrue(NP.keeps_product(d, {'product': '', 'novo': 'EREHONEY'}))
        other = NPT.transcript(NPT.SCENARIOS['A'])[0]
        self.assertFalse(NP.keeps_product(other, {'product': '', 'novo': 'Erehoney'}))

    def test_never_for_optimization_or_without_new_product(self):
        d = NPT.transcript(['Erehoney'])[0]
        self.assertFalse(NP.keeps_product(d, {'product': '', 'novo': ''}))
        self.assertFalse(NP.keeps_product(d, {'product': 'Erehoney', 'novo': 'Erehoney', 'otimizacao': True}))


class PricesOnlyRunJobTests(NPT.Isolated):
    """run_job: VSL do próprio funil vira otimização sozinha (sem perguntar o nome e sem trocar o produto)."""
    run_job = NPT.RunJobTests.run_job

    def setUp(self):
        NPT.Isolated.setUp(self)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.video = self.root / 'fonte.mp4'
        esteira_base.make_video(self.video)
        config = mock.patch.object(NPT.STORAGE, 'CONFIG', self.root / 'ajustes.json')
        config.start()
        self.addCleanup(config.stop)
        self.projects = self.root / 'projetos'
        self.projects.mkdir()

    def test_vsl_of_the_new_product_becomes_price_optimization(self):
        out, final, _, _ = self.run_job(['Erehoney'], {'product': '', 'novo': 'Erehoney'})
        self.assertFalse(NP.pending(out), 'não pergunta o nome')
        self.assertIsNone(final['produto_confirmar'])
        self.assertTrue(OT.active(out))
        self.assertEqual(final['frases'], [])
        self.assertFalse(list(out.glob('frases_EREHONEY.json')), 'nenhuma menção ao produto é trocada')
        self.assertEqual(PROJ.read_meta(out)['tipo'], 'otimizacao')
        self.assertIn('só os preços', str(final))

    def test_confirming_the_new_products_name_turns_into_prices(self):
        # Nome detectado (Arigami) e o editor confirma o próprio produto novo: vira otimização, não erro.
        out, _, _, _ = self.run_job(NPT.SCENARIOS['A'], {'product': '', 'novo': 'NewBrand'})
        self.assertTrue(NP.pending(out))
        result = NP.confirm(out, 'Newbrand', [])
        self.assertTrue(result['otimizacao'])
        self.assertTrue(OT.active(out))
        self.assertFalse(NP.pending(out))
        self.assertEqual(PROJ.read_meta(out)['tipo'], 'otimizacao')

    def test_automatic_waiting_project_continues_as_prices(self):
        out, _, _, _ = self.run_job(NPT.SCENARIOS['A'], {'product': '', 'novo': 'NewBrand', 'automatico': {'vozes': {}}})
        self.assertTrue(A.waiting_name(A.load(out)))
        with mock.patch.object(A, 'submit') as submit:
            result = NP.confirm(out, 'NewBrand', [])
        submit.assert_called_once()
        self.assertTrue(result['automatico_retomado'])
        state = A.load(out)
        self.assertFalse(A.waiting_name(state))
        self.assertEqual(state['produto'], 'NewBrand')


def squad_task(kind='otimizacao', **extra):
    return {'id': '7f1c2a9e-0b1d-4c55-9a77-3d2b8e1f0a01', 'name': 'FUNIL VSL 03 - GLUCOBASE', 'task_type': kind, 'status': 'em_edicao',
            'funnel': 'Glucobase', 'old_product_name': None, 'deadline': '2026-12-20',
            'price_table': {'name': '2/3/6', 'quantities': [2, 3, 6], 'unit_prices': [79, 69, 49]}, **extra}


class FollowSquadTests(unittest.TestCase):
    """A task mudou no Squad depois de a VSL começar: a demanda local acompanha."""
    tearDown = esteira_base.FlowTests.tearDown
    fake_start = esteira_base.FlowTests.fake_start

    def setUp(self):
        esteira_base.FlowTests.setUp(self)
        self.did = 'squad-7f1c2a9e-0b1d-4c55-9a77-3d2b8e1f0a01'
        demands = E.load()
        demands[self.did] = {'id': self.did, 'titulo': 'FUNIL VSL 03 - GLUCOBASE', 'origem': 'squad', 'tipo_trabalho': 'ripagem',
                             'produto_novo': 'Glucobase', 'produto_antigo': '', 'oferta': '', 'prazo': '2026-12-20',
                             'editados': {'oferta': True}, 'iniciada': '2026-12-17T10:00:00'}
        E.save(demands)
        save = mock.patch('plataforma.squad.save_setup')
        save.start()
        self.addCleanup(save.stop)

    def test_task_that_became_optimization_follows_with_the_prices(self):
        E.follow_squad(self.did, squad_task())
        demand = E.load()[self.did]
        self.assertEqual(demand['tipo_trabalho'], 'otimizacao')
        self.assertTrue(demand['oferta'], 'a tabela de preços da task vem junto')
        self.assertTrue(E.prices_only(demand))
        self.assertEqual(demand['squad_dados']['tipo_trabalho'], 'otimizacao')

    def test_only_what_changed_in_squad_overrides_local_fixes(self):
        E.follow_squad(self.did, squad_task('ripagem'))
        E.set_fields(self.did, {'produto_novo': 'GlucoBase Max'})
        E.follow_squad(self.did, squad_task('ripagem'))
        self.assertEqual(E.load()[self.did]['produto_novo'], 'GlucoBase Max', 'o Squad não mudou: fica a correção do editor')
        E.follow_squad(self.did, squad_task('ripagem', funnel='Glucoberry'))
        self.assertEqual(E.load()[self.did]['produto_novo'], 'Glucoberry')

    def test_detected_optimization_is_not_undone_by_an_unchanged_squad(self):
        E.update(self.did, tipo_trabalho='otimizacao', otimizacao_detectada=True)
        E.follow_squad(self.did, squad_task('ripagem'))
        self.assertEqual(E.load()[self.did]['tipo_trabalho'], 'otimizacao')

    def test_reviews_tracking_follows_the_task(self):
        with mock.patch.object(E, 'convert_later') as convert:
            E._track_reviews([squad_task()])
        self.assertEqual(E.load()[self.did]['tipo_trabalho'], 'otimizacao')
        convert.assert_called_once_with(self.did)

    def test_board_rereads_squad_tasks_at_most_once_a_minute(self):
        E._FOLLOW['at'] = 0.0
        with mock.patch('plataforma.squad.demands', return_value={'tasks': [squad_task()]}) as demands, \
                mock.patch.object(E, 'convert_later'), mock.patch.object(E.threading, 'Thread') as thread:
            thread.side_effect = lambda target, **_k: SimpleNamespace(start=target)
            E.follow_squad_tasks()
            E.follow_squad_tasks()
        demands.assert_called_once()
        self.assertEqual(E.load()[self.did]['tipo_trabalho'], 'otimizacao')


class SquadPricesProjectTests(NPT.Isolated):
    """Ripagem já começada que virou otimização no Squad: só preços, guardando o que tinha sido feito."""
    run_job = NPT.RunJobTests.run_job
    setUp = PricesOnlyRunJobTests.setUp

    def demand(self, **extra):
        return {'squad-gb1': {'id': 'squad-gb1', 'tipo_trabalho': 'otimizacao', 'produto_novo': 'Glucobase',
                              'oferta': 'para 2/3/6 (79/69/49 - 158/207/294)', **extra}}

    def test_transcription_finishing_after_the_change_goes_straight_to_prices(self):
        with mock.patch.object(E, 'load', return_value=self.demand()), mock.patch.object(E, 'update') as update:
            out, final, _, _ = self.run_job(NPT.SCENARIOS['A'], {'product': '', 'novo': 'Glucobase', 'esteira': 'squad-gb1'})
        self.assertFalse(NP.pending(out), 'não pergunta o nome')
        self.assertTrue(OT.active(out))
        self.assertEqual(final['frases'], [])
        self.assertEqual(PROJ.read_meta(out)['tipo'], 'otimizacao')
        self.assertNotIn('otimizacao_detectada', update.call_args.kwargs)

    def test_started_ripagem_is_converted_and_continues(self):
        out, _, _, _ = self.run_job(NPT.SCENARIOS['C'], {'product': 'Eregummy', 'novo': 'Glucobase',
                                                        'automatico': {'vozes': {}, 'pasta': '/takes', 'forma': {'ativo': False}}})
        from plataforma import trocas as T
        T.write(T.plan_path(out), {'produto': 'Eregummy', 'itens': [{'id': 'x', 'audio': {'arquivo': 'a.mp3'}}]})
        T.write(out / 'trocas' / 'ofertas.json', {'blocos': []})
        state = A.load(out)
        state.update(estado='pausado', fase='vozes', textos=True, falhas_voz={'x': 'erro'})
        T.write(A.path(out), state)
        with mock.patch.object(E, 'load', return_value=self.demand()), mock.patch.object(E, 'update'), \
                mock.patch.object(A, 'submit') as submit:
            self.assertTrue(E.to_prices('squad-gb1', out))
        submit.assert_called_once()
        self.assertTrue(OT.active(out))
        self.assertFalse(T.plan_path(out).exists(), 'as falas são montadas de novo, só com os preços')
        kept = out / 'trocas' / '_antes_da_otimizacao'
        self.assertTrue((kept / 'plano.json').is_file() and (kept / 'ofertas.json').is_file(), 'o trabalho anterior fica guardado')
        state = A.load(out)
        self.assertEqual((state['fase'], state['textos'], state['produto']), ('textos', False, 'Glucobase'))
        self.assertEqual(state['config']['pasta'], '')
        self.assertIn('79/69/49', state['config']['demanda'])
        self.assertNotIn('falhas_voz', state)
        self.assertIn('virou otimização', state['mensagem'])
        self.assertEqual(PROJ.read_meta(out)['tipo'], 'otimizacao')
        # Já convertida: uma nova leitura do Squad não mexe de novo.
        self.assertFalse(E.to_prices('squad-gb1', out))

    def test_paused_by_the_editor_waits_for_continue(self):
        out, _, _, _ = self.run_job(NPT.SCENARIOS['C'], {'product': 'Eregummy', 'novo': 'Glucobase', 'automatico': {'vozes': {}}})
        from plataforma import trocas as T
        state = A.load(out)
        state.update(estado='pausado', pausa_manual=True)
        T.write(A.path(out), state)
        with mock.patch.object(E, 'load', return_value=self.demand()), mock.patch.object(E, 'update'), \
                mock.patch.object(A, 'submit') as submit:
            E.to_prices('squad-gb1', out)
        submit.assert_not_called()
        self.assertIn('Clique em Continuar', A.load(out)['mensagem'])

    def test_after_delivery_asks_to_start_over(self):
        out, _, _, _ = self.run_job(NPT.SCENARIOS['C'], {'product': 'Eregummy', 'novo': 'Glucobase', 'automatico': {'vozes': {}}})
        from plataforma import trocas as T
        state = A.load(out)
        state['estado'] = 'concluido'
        T.write(A.path(out), state)
        with mock.patch.object(E, '_block') as block:
            self.assertFalse(E.to_prices('squad-gb1', out))
        self.assertIn('Recomeçar', block.call_args.args[2])
        self.assertFalse(OT.active(out))


if __name__ == '__main__':
    unittest.main()
