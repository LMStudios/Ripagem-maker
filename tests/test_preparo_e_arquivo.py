"""Opção 'Preparar sozinho quando a task chega' (para antes das vozes) e arquivar demandas pela tela inicial."""
import time
import unittest
from unittest.mock import patch

import test_automatico as auto_base
import test_esteira as base
from plataforma import automatico as A, esteira as E, ml_core as M, squad as S, trocas as T, vozes as V


def inbox(*tasks):
    return {'tasks': [{'id': tid, 'name': name, 'task_type': kind, 'status': status, 'deadline': prazo, 'tipo_nome': 'Ripagem'}
                      for tid, name, kind, status, prazo in tasks]}


class EsteiraCase(unittest.TestCase):
    """Mesmo ambiente isolado de test_esteira.FlowTests, sem herdar (e repetir) os testes de lá."""
    tearDown = base.FlowTests.tearDown
    fake_start = base.FlowTests.fake_start
    wait_prepare = base.FlowTests.wait_prepare

    def setUp(self):
        base.FlowTests.setUp(self)
        E._SQUAD_AUTO['at'] = 0.0


class PrepareOnArrivalTests(EsteiraCase):

    def candidates(self, tasks):
        E._SQUAD_AUTO['at'] = 0.0
        with patch.object(S, 'demands', return_value=tasks):
            return E.squad_candidates()

    def test_option_is_off_by_default_and_only_new_tasks_start(self):
        old = ('t-old', 'VSL velha', 'ripagem', 'a_iniciar', '2030-01-01')
        self.assertFalse(E.preferences()['preparar_ao_chegar'])
        self.assertEqual(self.candidates(inbox(old)), [], 'desligada: nada começa sozinho')
        E.preferences({'preparar_ao_chegar': True})
        self.assertEqual(self.candidates(inbox(old)), [], 'o que já estava na caixa é histórico')
        new = ('t-new', 'VSL nova', 'ripagem', 'a_iniciar', '2030-01-02')
        editing = ('t-edit', 'Em edição', 'ripagem', 'em_edicao', '2030-01-02')
        ml = ('t-ml', 'Microlead', 'ml', 'a_iniciar', '2030-01-02')
        self.assertEqual(self.candidates(inbox(old, new, editing, ml)), ['t-new'])
        # Limite de leitura: dentro do intervalo, não consulta o Squad de novo.
        with patch.object(S, 'demands', side_effect=AssertionError('não deveria consultar')):
            self.assertEqual(E.squad_candidates(), [])

    def test_batch_arrival_starts_one_per_sync_without_losing_the_rest(self):
        E.preferences({'preparar_ao_chegar': True})
        self.assertEqual(self.candidates(inbox()), [])
        both = inbox(('a', 'A', 'ripagem', 'a_iniciar', '2030-01-01'), ('b', 'B', 'ripagem', 'a_iniciar', '2030-01-02'))
        self.assertEqual(self.candidates(both), ['a'])
        E._mark_seen('a')  # começou (squad_auto_start marca depois do início)
        self.assertEqual(self.candidates(both), ['b'], 'a segunda task nova não vira histórico')
        # Se o início falhar (sem marcar), tenta de novo na próxima leitura.
        self.assertEqual(self.candidates(both), ['b'])

    def test_restored_history_task_waits_for_the_click(self):
        old = inbox(('x', 'X', 'ripagem', 'a_iniciar', '2030-01-01'))
        with patch.object(S, 'demands', return_value=old):
            E.dismiss_squad('x', True, 'X')
        E.preferences({'preparar_ao_chegar': True})
        self.assertEqual(self.candidates(old), [])
        with patch.object(S, 'demands', return_value=old):
            E.dismiss_squad('x', False)
        self.assertEqual(self.candidates(old), [], 'restaurada é histórico: espera o clique')

    def test_due_today_starts_even_if_it_was_already_there(self):
        today = time.strftime('%Y-%m-%d')
        E.preferences({'preparar_ao_chegar': True})
        self.assertEqual(self.candidates(inbox(('t-hoje', 'Hoje', 'otimizacao', 'a_iniciar', today))), ['t-hoje'])

    def test_turning_on_again_resets_history(self):
        E.preferences({'preparar_ao_chegar': True})
        self.candidates(inbox(('a', 'A', 'ripagem', 'a_iniciar', None)))
        E.preferences({'preparar_ao_chegar': False})
        E.preferences({'preparar_ao_chegar': True})
        self.assertEqual(self.candidates(inbox(('a', 'A', 'ripagem', 'a_iniciar', None), ('b', 'B', 'ripagem', 'a_iniciar', None))), [],
                         'o que chegou com a opção desligada também é histórico')

    def test_prepared_task_transcribes_without_authorization_and_waits_for_voices(self):
        from test_squad_fluxo import PEOPLE, row
        source = self.root / 'VSL 01 Glycowise.mp4'
        base.make_video(source)
        E.preferences({'pasta_vsls': str(self.root), 'preparar_ao_chegar': True})
        task = row(task_type='ripagem', name='VSL 01 Glycowise', funnel='Glycowise', vsl_number=1, pitch_time='00:00:03:00',
                   creation_obs='Modo de uso: adesivo para cápsulas')
        with patch.object(S, 'raw', return_value=(task, PEOPLE)), patch.object(S, 'save_setup'):
            E.squad_auto_start([task['id']])
        did = 'squad-' + task['id']
        self.assertTrue(E.load()[did]['preparo_automatico'])
        state = self.wait_prepare(did)
        self.assertEqual(state['status'], 'transcrevendo', state)
        self.assertTrue(self.started[0][3]['automatico']['aguardar_vozes'])
        # Com "gerar vozes sem pedir" ligado, nada espera.
        E.preferences({'autoriza_consumo': True})
        self.assertFalse(E.automatic_config(E.load()[did], E.preferences())['aguardar_vozes'])

    def test_clicked_task_does_not_wait_and_needs_authorization(self):
        E.preferences({'preparar_ao_chegar': True})
        demand = {'squad_identidade': {}, 'tipo_trabalho': 'ripagem'}
        self.assertFalse(E.may_spend(demand))
        self.assertFalse(E.automatic_config(demand, E.preferences())['aguardar_vozes'])


class VoicesWaitTests(unittest.TestCase):
    setUpClass = classmethod(auto_base.AutomaticFlowTests.setUpClass.__func__)
    tearDownClass = classmethod(auto_base.AutomaticFlowTests.tearDownClass.__func__)
    setUp = auto_base.AutomaticFlowTests.setUp
    tearDown = auto_base.AutomaticFlowTests.tearDown
    job = auto_base.AutomaticFlowTests.job

    def test_run_stops_before_voices_and_release_continues(self):
        state = A.load(self.out)
        state['config'] = dict(state['config'], aguardar_vozes=True)
        T.write(A.path(self.out), state)
        job = self.job()
        with patch.object(M, 'JOBS', {job.id: job}), patch.object(V, 'generate') as generate:
            result = A.run(job, self.out)
        generate.assert_not_called()
        self.assertEqual(result, {'preparada': True, 'fase': 'vozes'})
        saved = A.load(self.out)
        self.assertEqual((saved['estado'], saved['fase'], saved['preparada']), ('pausado', 'vozes', True))
        self.assertTrue(saved['textos'])
        card = E.project_state(self.out)
        self.assertEqual(card['acao']['tipo'], 'gerar-vozes')
        self.assertTrue(card['preparada'])
        # Reabrir pelo sistema (retomada automática) não gasta créditos: para de novo.
        with patch.object(M, 'JOBS', {job.id: job}), patch.object(V, 'generate') as generate:
            A.run(job, self.out)
        generate.assert_not_called()
        with patch.object(A, 'submit') as submit:
            A.release_voices(self.out)
        submit.assert_called_once()
        saved = A.load(self.out)
        self.assertTrue(saved['vozes_liberadas'])
        self.assertNotIn('preparada', saved)
        self.assertNotEqual(E.project_state(self.out)['acao']['tipo'], 'gerar-vozes')


class VoicesReleaseOnlyAtTheStop(VoicesWaitTests):
    def test_retry_before_the_stop_does_not_release_voices(self):
        state = A.load(self.out)
        state['config'] = dict(state['config'], aguardar_vozes=True)
        T.write(A.path(self.out), state)
        with patch.object(A, 'submit') as submit:
            A.release_voices(self.out)
        submit.assert_called_once()
        self.assertFalse(A.load(self.out).get('vozes_liberadas'), '"Tentar novamente" em outra etapa não gasta créditos de voz')

    def test_archived_during_transcription_stays_paused(self):
        config = A.load(self.out)['config']
        with patch.object(A, 'submit') as submit:
            A.initialize(self.out, config, 'Oldbrand', hold=True)
        submit.assert_not_called()
        state = A.load(self.out)
        self.assertEqual((state['estado'], state['pausa_manual']), ('pausado', True))

    def test_hold_stops_automatic_retries(self):
        state = A.load(self.out)
        state.update(estado='pausado', pausa_manual=False, nova_tentativa_em=time.time() - 1, falha_passageira=True)
        T.write(A.path(self.out), state)
        A.hold(self.out)
        state = A.load(self.out)
        self.assertTrue(state['pausa_manual'])
        self.assertIsNone(state['nova_tentativa_em'])
        with patch.object(A, 'submit') as submit:
            A.retry_due(self.out)
        submit.assert_not_called()


class ArchiveTests(EsteiraCase):
    def test_new_voice_key_does_not_resume_an_archived_vsl(self):
        from plataforma import projetos as PROJ
        demand = E.add(base.TASK)
        out = self.root / 'proj'
        out.mkdir()
        T.write(A.path(out), {'config': {}, 'estado': 'pausado', 'fase': 'vozes', 'pausa_manual': False,
                              'mensagem': 'A chave do serviço de voz é inválida. (HTTP 401 · invalid_api_key)'})
        E.update(demand['id'], arquivada=True)
        with patch.object(E, 'project_dir', side_effect=lambda d: out), \
             patch.object(PROJ, 'listing', return_value=[{'caminho': str(out)}]), \
             patch.object(A, 'submit') as submit:
            self.assertEqual(E.resume_after_voice_key(), 0)
            submit.assert_not_called()
            E.update(demand['id'], arquivada=False)
            self.assertEqual(E.resume_after_voice_key(), 1)

    def test_archive_from_home_hides_pauses_and_restores(self):
        demand = E.add(base.TASK)
        out = self.root / 'proj'
        out.mkdir()
        E.update(demand['id'], pasta=out.name)
        with patch.object(E, 'project_dir', return_value=out), patch.object(A, 'hold') as hold:
            E.act(demand['id'], 'arquivar', {'valor': True})
        hold.assert_called_once_with(out)
        card = next(c for c in E.board()['itens'] if c['id'] == demand['id'])
        self.assertTrue(card['arquivada'])
        self.assertNotIn(demand['id'], E.auto_candidates())
        E.act(demand['id'], 'arquivar', {'valor': False})
        self.assertFalse(E.load()[demand['id']]['arquivada'])

    def test_archived_squad_demand_comes_back_when_review_asks_for_changes(self):
        did = 'squad-t1'
        E.add(base.TASK, 'squad', did)
        E.update(did, arquivada=True, squad_status='em_revisao')
        E._track_reviews([{'id': 't1', 'status': 'em_revisao'}])
        self.assertTrue(E.load()[did]['arquivada'])
        E._track_reviews([{'id': 't1', 'status': 'em_ajustes'}])
        self.assertFalse(E.load()[did]['arquivada'])

    def test_dismissed_squad_task_leaves_the_inbox_and_can_return(self):
        tasks = inbox(('t1', 'VSL 1', 'ripagem', 'a_iniciar', None), ('t2', 'VSL 2', 'ripagem', 'a_iniciar', None))
        with patch.object(S, 'demands', return_value=tasks):
            E.dismiss_squad('t1', True, 'VSL 1')
            self.assertEqual([t['id'] for t in E.squad_inbox()['demandas']], ['t2'])
            self.assertEqual([t['titulo'] for t in E.dismissed_squad()], ['VSL 1'])
            E.preferences({'preparar_ao_chegar': True})
            E._SQUAD_AUTO['at'] = 0.0
            E.squad_candidates()
            tasks['tasks'].append({'id': 't3', 'name': 'VSL 3', 'task_type': 'ripagem', 'status': 'a_iniciar'})
            E.dismiss_squad('t3', True, 'VSL 3')
            E._SQUAD_AUTO['at'] = 0.0
            self.assertEqual(E.squad_candidates(), [], 'task dispensada nunca começa sozinha')
            E.dismiss_squad('t1', False)
            self.assertEqual([t['id'] for t in E.squad_inbox()['demandas']], ['t1', 't2'])
        with self.assertRaises(ValueError):
            E.dismiss_squad('')


if __name__ == '__main__':
    unittest.main()
