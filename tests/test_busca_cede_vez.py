"""A busca visual pedida pelo editor não espera a leitura em segundo plano terminar o vídeo inteiro."""
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from plataforma import deteccao_visual as D, ml_core as M, recursos_leitura as RL, telemetria


class FakeJob:
    def __init__(self, kind='deteccao_preparacao', out='', status='executando'):
        self.kind, self.status, self.cancel = kind, status, False
        self.pct, self.step, self.progress = 0.0, '', None
        self.params = {'out': out, 'automatico': True}


class YieldTests(unittest.TestCase):
    def test_requested_search_makes_background_reading_of_same_project_yield(self):
        with tempfile.TemporaryDirectory() as tmp:
            mine, other = FakeJob(out=tmp), FakeJob(out=tmp + '/outro')
            done = FakeJob(out=tmp, status='concluido')
            with patch.dict(M.JOBS, {'a': mine, 'b': other, 'c': done}, clear=True):
                D.yield_early(tmp)
            self.assertTrue(getattr(mine, 'ceder', False))
            self.assertFalse(getattr(other, 'ceder', False))
            self.assertFalse(getattr(done, 'ceder', False))
            self.assertFalse(mine.cancel)

    def test_yield_stops_processes_quickly(self):
        job = FakeJob()
        job.ceder = True
        started = time.monotonic()
        with self.assertRaises(M.Cancelled):
            RL.run_many(job, [[sys.executable, '-c', 'import time; time.sleep(30)']], 1, 'X', 'L', 'P', (0, 1), poll=.05)
        self.assertLess(time.monotonic() - started, 10)

    def test_yielded_reading_finishes_as_done_not_cancelled(self):
        job = FakeJob()
        job.ceder = True
        self.assertEqual(D.scan_early(job, Path('/nao/existe')), {'minutos_lidos': 0})

    def test_running_reading_that_yields_returns_normally(self):
        job = FakeJob()
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(D.T, 'probe', return_value={'video': True, 'duration': 120}), \
                patch.object(D.T, 'source', return_value=Path(tmp) / 'v.mp4'), \
                patch.object(D, 'cache', return_value=Path(tmp) / 'cache'), \
                patch.object(D, 'run_workers', side_effect=lambda *a, **k: (setattr(job, 'ceder', True), (_ for _ in ()).throw(M.Cancelled()))):
            result = D.scan_early(job, Path(tmp))
        self.assertEqual(result, {'minutos_lidos': 0})
        self.assertEqual(job.step, 'Leitura continuada pela busca')

    def test_real_cancel_still_propagates(self):
        job = FakeJob()
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(D.T, 'probe', return_value={'video': True, 'duration': 120}), \
                patch.object(D.T, 'source', return_value=Path(tmp) / 'v.mp4'), \
                patch.object(D, 'cache', return_value=Path(tmp) / 'cache'), \
                patch.object(D, 'run_workers', side_effect=M.Cancelled()):
            with self.assertRaises(M.Cancelled):
                D.scan_early(job, Path(tmp))


class FailureDetailTests(unittest.TestCase):
    def test_summary_hides_quoted_text_and_paths(self):
        text = telemetria.error_summary('Falhou ao trocar "take the blue pill daily" em /Users/ana/VSL/a.mp4')
        self.assertNotIn('blue pill', text)
        self.assertNotIn('/Users', text)

    def test_more_specific_categories(self):
        self.assertEqual(telemetria.error_category('[Errno 2] No such file or directory'), 'arquivo_ausente')
        self.assertEqual(telemetria.error_category('Resposta inválida do Gemini'), 'resposta_invalida')
        self.assertEqual(telemetria.error_category('401 Unauthorized'), 'chave_api')

    def test_intentional_stops_are_not_defects(self):
        for text in ('Há menções sem takes suficientes: Não há vídeo disponível para o kit 2. Associe os materiais ao kit correto.',
                     'Escolha uma pasta existente com os materiais dos potes.',
                     'Uma janela pendente não está mais selecionada.'):
            self.assertEqual(telemetria.error_category(text), 'pendencia_do_editor')
        self.assertEqual(telemetria.error_category('Gemini indisponível (HTTP 503)'), 'erro_de_processamento')

    def test_exception_location_is_recorded_without_path(self):
        try:
            D.units(None, 1)
        except TypeError as e:
            where = M._telemetria_onde(e)
        self.assertRegex(where, r'^deteccao_visual\.py:\d+$')


if __name__ == '__main__':
    unittest.main()
