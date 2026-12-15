import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from plataforma import telemetria as TEL, telemetria_relatorio as TR

P1 = '11111111-1111-4111-8111-111111111111'
P2 = '22222222-2222-4222-8222-222222222222'


def ev(kind, data, when, *, stage=None, project=P1, system='Windows', user='u1', session='s1'):
    return {'id': when + kind, 'usuario': user, 'quando': when, 'sessao': session, 'tipo': kind, 'etapa': stage,
            'projeto_id': project, 'dados': data, 'versao_app': '3.16.29', 'sistema': system}


def sample():
    return [
        ev('sessao', {'acao': 'inicio', 'sistema': 'Windows', 'nucleos': 8, 'memoria_gb': 16, 'processador': 'Intel'}, '2026-12-01T10:00:00+00:00', project=None),
        ev('tarefa', {'tipo_tarefa': 'transcricao', 'estado': 'concluido', 'duracao_s': 300, 'espera_s': 0, 'audio_s': 3000,
                      'projeto_nome': 'FUNIL_VSL_SODA', 'passos': [{'passo': 'Transcrevendo', 'segundos': 250}]},
           '2026-12-01T10:05:00+00:00', stage='transcricao'),
        ev('tarefa', {'tipo_tarefa': 'deteccao_visual', 'estado': 'concluido', 'duracao_s': 2700, 'espera_s': 10,
                      'passos': [{'passo': 'Lendo o nome nos quadros', 'segundos': 2400}]}, '2026-12-01T11:00:00+00:00', stage='busca_visual'),
        ev('tarefa', {'tipo_tarefa': 'deteccao_visual', 'estado': 'concluido', 'duracao_s': 600, 'espera_s': 5},
           '2026-12-02T11:00:00+00:00', stage='busca_visual', project=P2, system='macOS', user='u2', session='s2'),
        ev('tarefa', {'tipo_tarefa': 'vozes', 'estado': 'erro', 'duracao_s': 20, 'erro': 'Cota da ElevenLabs esgotada'},
           '2026-12-01T11:10:00+00:00', stage='voz'),
        ev('fase', {'fase': 'Leitura dos quadros', 'segundos': 2400, 'minutos_video': 50, 'processos': 1}, '2026-12-01T11:00:00+00:00', stage='busca_visual'),
        *[ev('clique', {'alvo': 'op-correct-product', 'texto': 'Corrigir nome do produto', 'tag': 'button'},
             f'2026-12-01T11:20:0{i}.000+00:00', stage='passo_4') for i in range(4)],
        ev('clique', {'alvo': 'redo', 'texto': 'Buscar de novo', 'tag': 'button', 'desativado': True}, '2026-12-01T11:21:00+00:00', stage='passo_3'),
        ev('etapa', {'acao': 'saiu', 'ativo_s': 600, 'ocioso_s': 120, 'total_s': 720}, '2026-12-01T11:30:00+00:00', stage='passo_3'),
        ev('etapa', {'acao': 'entrou', 'anterior': 'passo_4'}, '2026-12-01T11:31:00+00:00', stage='passo_3'),
        ev('erro_js', {'mensagem': "Cannot read properties of null (reading 'focus')", 'arquivo': 'index.html'}, '2026-12-01T11:32:00+00:00', stage='passo_3'),
    ]


class AggregateTests(unittest.TestCase):
    def setUp(self):
        self.report = TR.aggregate(sample(), {'u1': 'Thomas', 'u2': 'Luiz'}, source='equipe')

    def test_per_vsl_times_and_names(self):
        vsl = {v['id']: v for v in self.report['vsls']}
        soda = vsl[P1]
        self.assertEqual(soda['nome'], 'FUNIL_VSL_SODA')
        self.assertEqual(soda['processamento_s'], 300 + 2700 + 20)
        self.assertEqual(soda['ativo_s'], 600)
        self.assertEqual(soda['editores'], ['Thomas'])
        self.assertEqual(soda['erros'], 2)
        self.assertAlmostEqual(soda['min_por_min_video'], round((600 + 3020) / 3000, 2))

    def test_slowest_process_and_os_comparison(self):
        first = self.report['processos'][0]
        self.assertEqual(first['chave'], 'deteccao_visual')
        self.assertEqual(first['por_sistema'], {'Windows': 2700, 'macOS': 600})
        self.assertTrue(any('Windows' in tip and '4,5×' in tip for tip in self.report['recomendacoes']))

    def test_buttons_repeated_and_disabled(self):
        buttons = {b['alvo']: b for b in self.report['botoes']}
        self.assertEqual(buttons['op-correct-product']['cliques'], 4)
        self.assertEqual(buttons['op-correct-product']['repetidos'], 1)
        self.assertEqual(buttons['redo']['desativado'], 1)

    def test_back_navigation_errors_and_machines(self):
        stage = {s['chave']: s for s in self.report['etapas']}
        self.assertEqual(stage['passo_3']['voltas'], 1)
        self.assertEqual(self.report['erros_tarefas'][0]['mensagem'], 'Cota da ElevenLabs esgotada')
        self.assertEqual(self.report['maquinas'][0]['memoria_gb'], 16)

    def test_html_renders_every_section(self):
        page = TR.render(self.report)
        for anchor in ('recomendacoes', 'vsls', 'processos', 'passos', 'fases', 'botoes', 'etapas', 'equipe', 'recorrentes', 'erros', 'maquinas'):
            self.assertIn(f'id="{anchor}"', page)
        self.assertIn('FUNIL_VSL_SODA', page)
        self.assertIn('Corrigir nome do produto', page)

    def test_same_editor_stop_in_several_vsls_is_flagged_as_likely_defect(self):
        stop = {'tipo_tarefa': 'automatico', 'estado': 'erro', 'erro': 'pendencia_do_editor', 'parada_esperada': True,
                'erro_resumo': 'Não localizei a primeira menção ao produto.'}
        projects = ['33333333-3333-4333-8333-33333333333' + str(i) for i in range(3)]
        events = sample() + [ev('tarefa', stop, f'2026-12-03T1{i}:00:00+00:00', stage='takes', project=pid, user=f'u{i % 2 + 1}')
                             for i, pid in enumerate(projects)]
        report = TR.aggregate(events, {'u1': 'Thomas', 'u2': 'Luiz'}, source='equipe')
        top = report['recorrentes'][0]
        self.assertEqual((top['tipo'], top['vsls'], top['vezes'], top['versao'], top['editores']),
                         ('parada', 3, 3, '3.16.29', 2))
        self.assertTrue(any('3 VSLs na versão 3.16.29' in tip and 'primeira menção' in tip for tip in report['recomendacoes']))
        self.assertIn('Não localizei a primeira menção', TR.render(report))
        # Uma ocorrência isolada não entra na lista.
        self.assertFalse(any(r['mensagem'] == 'Cota da ElevenLabs esgotada' for r in report['recorrentes']))

    def test_empty_report_renders(self):
        page = TR.render(TR.aggregate([]))
        self.assertIn('Sem dados no período', page)


class RecordingTests(unittest.TestCase):
    def test_private_data_is_scrubbed(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(TEL, 'FOLDER', Path(tmp)), patch.object(TEL, 'OUTBOX', Path(tmp) / 'p.jsonl'):
            event = TEL.record('clique', {'texto': 'Abrir /Users/thomas/Desktop/VSL.mp4', 'email': 'a@b.com', 'x': 'C:\\Users\\T\\a.mp4'})
            self.assertNotIn('/Users/thomas', json.dumps(event))
            self.assertNotIn('a@b.com', json.dumps(event))
            self.assertNotIn('C:\\', json.dumps(event))
            self.assertEqual(len(TEL.local_events()), 1)

    def test_browser_batch_rejects_server_only_types(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(TEL, 'FOLDER', Path(tmp)), patch.object(TEL, 'OUTBOX', Path(tmp) / 'p.jsonl'), \
                patch.object(TEL, 'schedule_sync'):
            result = TEL.from_browser({'eventos': [{'tipo': 'clique', 'dados': {'alvo': 'go'}}, {'tipo': 'tarefa', 'dados': {}}, {'tipo': 'x'}]})
            self.assertEqual(result['recebidos'], 1)

    def test_job_timeline_is_recorded(self):
        from plataforma import ml_core as M
        with tempfile.TemporaryDirectory() as tmp, patch.object(TEL, 'FOLDER', Path(tmp)), patch.object(TEL, 'OUTBOX', Path(tmp) / 'p.jsonl'):
            job = M.Job('deteccao_visual', 'Busca', lambda job: None)
            job.started = job.created
            job.step = 'Lendo o nome nos quadros · 3 de 50 minuto(s)'
            job.step = 'Montando os intervalos'
            job.status, job.finished = 'concluido', job.created + 10
            TEL.job_finished(job)
            event = TEL.local_events()[-1]
            self.assertEqual(event['tipo'], 'tarefa')
            self.assertEqual([p['passo'] for p in event['dados']['passos']][-2:], ['Lendo o nome nos quadros', 'Montando os intervalos'])


if __name__ == '__main__':
    unittest.main()
