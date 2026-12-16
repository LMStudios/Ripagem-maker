import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from plataforma import equipe_auth as auth, projetos, relatorio_ripagem as reports


class ReportTests(unittest.TestCase):
    def test_report_separates_phrase_retries_from_provider_errors(self):
        with TemporaryDirectory() as root:
            out = Path(root)
            first = {'id': 'a', 'inicio_ms': 2622000, 'fim_ms': 2625000, 'speaker': 'A'}
            second = dict(first, id='b', inicio_ms=2630000, fim_ms=2632000)
            for row, text in [(first, 'GoldenBrain carries four compounds'),
                              (first, 'GoldenBrain carries four compounds'),
                              (second, 'GoldenBrain carries a new formula')]:
                reports.record_voice_failure(out, row, text, 'elevenlabs', 'eleven_v3',
                                             'gerar_audio', 'Serviço respondeu HTTP 404.')
            report = reports.voice_failures(out)
            self.assertEqual(report['total_falhas'], 3)
            [repeated] = report['falas_reincidentes']
            self.assertEqual((repeated['timecode'], repeated['falhas']), ('43:42', 2))
            [shared] = report['falhas_em_varias_falas']
            self.assertEqual((shared['http'], shared['falas']), (404, 2))
            self.assertIn({'texto': 'goldenbrain carries', 'falas': 2}, report['expressoes_em_comum'])

    def test_time_owner_and_revision_preserved_and_sensitive_feedback_local(self):
        with TemporaryDirectory() as root:
            out = Path(root) / 'projeto'
            out.mkdir()
            owner = {'id': str(uuid4()), 'funcao': 'editor'}
            colleague = {'id': str(uuid4()), 'funcao': 'editor'}
            project_id = str(uuid4())
            projetos.write_meta(out, projeto_id=project_id)
            report = {'medicao_encerrada': True, 'completa': True, 'app_min': 6,
                      'xml_de_revisao': True, 'xml_salvo': 'trocas/Review.xml'}
            queue = Path(root) / 'outbox'
            with patch.object(reports, 'OUTBOX', queue), patch.object(reports, 'schedule_sync'), \
                 patch.object(reports, '_visuals', return_value=({'manuais': 3}, 1)):
                reports.saved(out, owner, report, 'EV08')
                reports.saved(out, colleague, dict(report, xml_de_revisao=False, app_min=20,
                                                   xml_salvo='trocas/Final.xml'), 'EV08')
                changed = reports.feedback(out, owner, {'etapa': 'voz', 'minutos': 12, 'comentario': '/pessoal/arquivo.wav'})
                self.assertEqual(changed['resumo']['revisao'], 3)
                self.assertEqual(changed['resumo']['tempo_ripagem_ms'], 360000)
                self.assertEqual(changed['resumo']['usuario'], owner['id'])
                self.assertEqual(changed['ultimo_salvamento']['usuario'], colleague['id'])
                self.assertEqual(changed['resumo']['fora_app_ms'], 720000)
                self.assertIsNone(changed['resumo']['espera_ms'])
                self.assertIn('/pessoal/arquivo.wav', (out/reports.REPORT).read_text())
                self.assertNotIn('/pessoal/arquivo.wav', (queue/owner['id']/(project_id+'.json')).read_text())
                self.assertEqual(len(list(queue.rglob('*.json'))), 1)
                with self.assertRaises(PermissionError):
                    reports.read(out, colleague)

    def test_measured_regenerations_do_not_count_parallel_time_twice(self):
        with TemporaryDirectory() as root:
            out = Path(root)
            with patch.object(reports.armazenamento, 'is_job', return_value=True):
                reports.record_operation(out, '1', 'vozes', 'concluido', 5, inicio=100, repeticao=True)
                reports.record_operation(out, '2', 'vozes', 'erro', 5, inicio=103, repeticao=True)
                reports.record_operation(out, '3', 'visual_automatico', 'concluido', 4, inicio=103)
            stages, errors, count, rework = reports._metrics(out)
            self.assertEqual(stages, {'voz': 10000, 'takes': 4000})
            self.assertEqual(errors, {'voz': 1})
            self.assertEqual(rework, 8000)
            self.assertEqual(count, 3)
            # 100–108 s de vozes e 103–107 s de takes: 8 s em que o editor esperava alguma tarefa.
            self.assertEqual(reports._waiting(out), 8000)

    def test_waiting_is_unknown_without_measured_start(self):
        with TemporaryDirectory() as root:
            out = Path(root)
            with patch.object(reports.armazenamento, 'is_job', return_value=True):
                reports.record_operation(out, '1', 'vozes', 'concluido', 5)
            self.assertIsNone(reports._waiting(out))



class ProjectProgressTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.queue = self.root / 'outbox'
        self.owner = {'id': str(uuid4()), 'funcao': 'editor'}
        self.colleague = {'id': str(uuid4()), 'funcao': 'editor'}
        for item in (patch.object(reports, 'OUTBOX', self.queue), patch.object(reports, 'schedule_sync'),
                     patch.object(reports, 'BACKFILL', self.root / 'backfill.json'),
                     patch.object(reports, '_visuals', return_value=({}, 0))):
            item.start()
            self.addCleanup(item.stop)

    def project(self, name='projeto', **meta):
        out = self.root / 'projetos' / name
        (out / 'trocas').mkdir(parents=True)
        (out / 'transcricao_bruta.json').write_text(json.dumps({'words': [{'text': 'Roteiro secreto'}], 'audio_duration': 61.5}))
        projetos.write_meta(out, produto='Golden  Brain', produto_novo='Neuro Max', criado='2026-03-04T10:20:30', **meta)
        return out

    def queued(self, profile=None):
        return [json.loads(p.read_text()) for p in sorted((self.queue / (profile or self.owner)['id']).glob('*.json'))]

    def test_progress_creates_valid_payload_and_skips_unchanged(self):
        out = self.project()
        plan = {'produto': 'Golden Brain', 'produto_novo': 'Neuro Max', 'forma': {'ativo': True, 'origem': 'capsule', 'destino': 'patch'},
                'itens': [{'id': 'a', 'speaker': 'A', 'aprovado': True, 'forma_ia_aplicada': True,
                           'audio': {'voice_id': 'clone1', 'aprovado': False}}],
                'samples': {'A': {'arquivo': 'trocas/a.wav'}},
                'preferencias_voz': {'autoriza_clonagem': True, 'voices': {}}}
        (out / 'trocas/plano.json').write_text(json.dumps(plan))
        (out / 'trocas/gemini_uso.json').write_text(json.dumps({'lotes': 1, 'itens': []}))
        self.assertTrue(reports.progress(out, self.owner))
        meta = projetos.read_meta(out)
        self.assertEqual(meta['criado_por'], self.owner['id'])
        [summary] = self.queued()
        self.assertEqual(summary['projeto_id'], meta['projeto_id'])
        self.assertIsNone(summary['tempo_ripagem_ms'])
        self.assertIsNone(summary['entregue_em'])
        self.assertEqual((summary['etapa'], summary['forma_origem'], summary['forma_destino']), ('falas', 'capsule', 'patch'))
        self.assertEqual((summary['produto_original'], summary['produto_novo']), ('Golden Brain', 'Neuro Max'))
        self.assertEqual(summary['duracao_video_ms'], 61500)
        self.assertEqual(summary['recursos'], {'automatico': 0, 'clonagem': 1, 'gemini_forma': 1, 'gemini_uso': 1, 'troca_forma': 1})
        self.assertTrue(summary['iniciado_em'].startswith('2026-03-04T10:20:30'))
        self.assertNotIn(str(out), json.dumps(summary))
        self.assertNotIn('Roteiro secreto', json.dumps(summary))
        payload = auth._report_payload(summary, summary['projeto_id'])
        self.assertEqual(payload['recursos']['clonagem'], 1)
        with self.assertRaises(ValueError):
            reports.read(out, self.owner)
        # Sem mudança nos campos do projeto: nada é reenfileirado.
        (self.queue / self.owner['id'] / (summary['projeto_id'] + '.json')).unlink()
        self.assertFalse(reports.progress(out, self.owner))
        self.assertEqual(self.queued(), [])
        plan['forma'] = {'ativo': False}
        (out / 'trocas/plano.json').write_text(json.dumps(plan))
        self.assertTrue(reports.progress(out, self.owner))
        [changed] = self.queued()
        self.assertEqual(changed['revisao'], 2)
        self.assertIsNone(changed['forma_origem'])
        self.assertEqual(changed['recursos']['troca_forma'], 0)

    def test_progress_does_not_touch_another_editors_project(self):
        out = self.project(projeto_id=str(uuid4()), criado_por=self.colleague['id'])
        self.assertFalse(reports.progress(out, self.owner))
        self.assertFalse((out / reports.REPORT).exists())
        self.assertTrue(reports.progress(out, self.colleague))
        before = (out / reports.REPORT).read_text()
        projetos.write_meta(out, criado_por=None)
        self.assertFalse(reports.progress(out, self.owner))
        self.assertEqual((out / reports.REPORT).read_text(), before)
        self.assertFalse((self.queue / self.owner['id']).exists())

    def test_saved_sets_delivery_once_and_keeps_it_on_revisions(self):
        out = self.project()
        reports.progress(out, self.owner)
        studio = {'medicao_encerrada': True, 'completa': True, 'app_min': 3, 'xml_de_revisao': False, 'xml_salvo': 'trocas/A.xml'}
        reports.saved(out, self.owner, studio, 'EV08')
        first = json.loads((out / reports.REPORT).read_text())['resumo']
        self.assertEqual(first['etapa'], 'entregue')
        self.assertEqual(first['tempo_ripagem_ms'], 180000)
        self.assertTrue(first['entregue_em'])
        self.assertEqual(reports.read(out, self.owner)['resumo']['usuario'], self.owner['id'])
        reports.saved(out, self.colleague, dict(studio, app_min=9, completa=False), 'EV09')
        second = json.loads((out / reports.REPORT).read_text())['resumo']
        self.assertEqual((second['entregue_em'], second['tempo_ripagem_ms'], second['medicao_completa']),
                         (first['entregue_em'], 180000, True))
        self.assertEqual(second['revisao'], first['revisao'] + 1)
        self.assertEqual(second['usuario'], self.owner['id'])
        auth._report_payload(second, second['projeto_id'])

    def test_review_return_after_delivery_updates_quality_and_requeues(self):
        from plataforma import ciclo_revisao as CR
        out = self.project()
        reports.progress(out, self.owner)
        CR.record_decision(out, 'modo-uso')
        studio = {'medicao_encerrada': True, 'completa': True, 'app_min': 3, 'xml_de_revisao': False, 'xml_salvo': 'trocas/A.xml'}
        reports.saved(out, self.owner, studio, 'EV08')
        first = json.loads((out / reports.REPORT).read_text())['resumo']
        self.assertEqual(first['qualidade'], {'paradas': 0, 'decisoes': 1, 'retornos': 0, 'alteracoes': 0})
        CR.record_return(out, {'status': 'em_ajustes', 'review_note': 'Volume da voz baixo', 'comments_count': 2})
        second = json.loads((out / reports.REPORT).read_text())
        self.assertEqual(second['resumo']['qualidade']['alteracoes'], 2)
        self.assertEqual(second['resumo']['qualidade']['audio'], 1)
        self.assertEqual(second['resumo']['revisao'], first['revisao'] + 1)
        self.assertEqual(self.queued()[-1]['qualidade']['retornos'], 1)
        auth._report_payload(second['resumo'], second['resumo']['projeto_id'])

    def test_backfill_respects_limit_author_and_runs_once(self):
        mine = [self.project('meu%d' % n) for n in range(3)]
        other = self.project('outro', projeto_id=str(uuid4()), criado_por=self.colleague['id'])
        with patch.object(projetos, 'all_projects', return_value=mine + [other]):
            reports.backfill(self.owner, limit=2).join(5)
            self.assertEqual(len(self.queued()), 2)
            self.assertFalse((other / reports.REPORT).exists())
            self.assertIsNone(reports.backfill(self.owner, limit=2))
            reports.backfill(self.colleague).join(5)
        # Com outro editor já usando esta máquina, o colega só pega o projeto dele: projeto sem autor fica sem dono.
        self.assertEqual(len(self.queued(self.colleague)), 1)
        claimed = [folder for folder in mine if (folder / reports.REPORT).exists()]
        self.assertEqual(len(claimed), 2)
        self.assertEqual({json.loads((f / reports.REPORT).read_text())['resumo']['usuario'] for f in claimed}, {self.owner['id']})
        [left] = [folder for folder in mine if folder not in claimed]
        self.assertFalse(projetos.read_meta(left).get('criado_por'))
        self.assertEqual(len(self.queued()), 2)

    def test_claim_keeps_project_order_and_legacy_start(self):
        import os
        out = self.project()
        old = 1_700_000_000
        os.utime(out / 'projeto.json', (old, old))
        self.assertTrue(reports.progress(out, self.owner, legacy=True))
        self.assertEqual(int((out / 'projeto.json').stat().st_mtime), old)
        self.assertEqual(projetos.read_meta(out)['criado_por'], self.owner['id'])
        [summary] = self.queued()
        self.assertTrue(summary['iniciado_em'])

    def test_hook_never_breaks_the_action(self):
        out = self.project()
        reports.touch(out, None)
        reports.touch(None, self.owner)
        import threading
        called = threading.Event()

        def failing(*args):
            called.set()
            raise RuntimeError('falhou')
        with patch.object(reports, 'progress', side_effect=failing):
            reports.touch(out, self.owner, delay=0)
            self.assertTrue(called.wait(5))
            for _ in range(100):
                if not reports.TOUCH_PENDING:
                    break
                called.wait(0.01)
        self.assertEqual(reports.TOUCH_PENDING, set())
        from plataforma import trocas_api

        class Handler:
            pass
        trocas_api._report_progress(Handler(), out)
        with patch.object(reports, 'touch', side_effect=RuntimeError('falhou')):
            handler = Handler()
            handler.editor_profile = self.owner
            trocas_api._report_progress(handler, out)
        self.assertFalse((out / reports.REPORT).exists())
