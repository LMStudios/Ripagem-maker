"""Placa de vídeo: takes pelo NVENC com volta para a CPU, leitura automática em segundo plano e teste do DirectML no Windows."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from plataforma import acelerador_ocr as AC, deteccao_visual as DV, ml_core as M, notificacoes as N


class NvencTests(unittest.TestCase):
    def setUp(self):
        saved = dict(M._NVENC)
        self.addCleanup(lambda: (M._NVENC.clear(), M._NVENC.update(saved)))

    def test_cpu_arguments_without_nvidia(self):
        self.assertEqual(M.h264_args(gpu=False), ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '18'])
        self.assertEqual(M.h264_args(18, gpu=True)[:2], ['-c:v', 'h264_nvenc'])
        self.assertIn('19', M.h264_args(18, gpu=True), 'qualidade equivalente ao crf 18 da CPU')

    def test_listing_the_encoder_is_not_enough(self):
        """O FFmpeg do Windows traz o NVENC mesmo sem placa NVIDIA: vale só a gravação de teste."""
        M._NVENC.clear()
        with patch.object(M.sys, 'platform', 'win32'), patch.object(M.subprocess, 'run', return_value=SimpleNamespace(returncode=1)) as run:
            self.assertFalse(M.nvenc_available('ffmpeg-teste'))
            self.assertFalse(M.nvenc_available('ffmpeg-teste'))
        self.assertEqual(run.call_count, 1, 'testa uma vez só')
        self.assertIn('h264_nvenc', run.call_args[0][0])
        with patch.dict(os.environ, {'RIPAGEM_SEM_NVENC': '1'}):
            self.assertFalse(M.nvenc_available('outro'))

    def test_gpu_failure_falls_back_to_cpu_for_the_rest_of_the_session(self):
        commands = []

        def run(job, cmd):
            commands.append(cmd)
            if 'h264_nvenc' in cmd:
                raise RuntimeError('OpenEncodeSessionEx failed: out of memory')
            return ''
        M._NVENC[M.FFMPEG] = True
        with patch.object(M.sys, 'platform', 'win32'), patch.object(M, 'run_proc', side_effect=run):
            M.encode(None, lambda codec: ['ffmpeg', '-i', 'a.png', *codec, 'b.mp4'])
            M.encode(None, lambda codec: ['ffmpeg', '-i', 'c.png', *codec, 'd.mp4'])
        self.assertEqual([c[4] for c in commands], ['h264_nvenc', 'libx264', 'libx264'])
        self.assertFalse(M._NVENC[M.FFMPEG])

    def test_cancel_is_not_retried_on_the_cpu(self):
        M._NVENC[M.FFMPEG] = True
        with patch.object(M.sys, 'platform', 'win32'), patch.object(M, 'run_proc', side_effect=M.Cancelled()) as run:
            with self.assertRaises(M.Cancelled):
                M.encode(None, lambda codec: ['ffmpeg', *codec])
        self.assertEqual(run.call_count, 1)
        self.assertIn('h264_nvenc', run.call_args[0][1])


class BackgroundReadingTests(unittest.TestCase):
    def test_automatic_flow_and_export_folder_read_in_background(self):
        self.assertTrue(DV.background_job(SimpleNamespace(kind='ripagem_automatica', params={'out': 'x'})))
        self.assertTrue(DV.background_job(SimpleNamespace(kind='conferencia_final', params={'automatico': True})))
        self.assertFalse(DV.background_job(SimpleNamespace(kind='conferencia_final', params={})), 'clique do editor: prioridade normal')
        self.assertFalse(DV.background_job(SimpleNamespace(kind='deteccao', params={})))


class DirectMLCheckTests(unittest.TestCase):
    def test_windows_tests_the_card_once_and_quietly(self):
        with patch.object(AC, 'kind', return_value='dml'), patch.object(AC.S, 'read', return_value={}), \
                patch.object(AC.M, 'submit', return_value='job') as submit:
            self.assertEqual(AC.auto_check_once(), 'job')
        self.assertEqual(submit.call_args[0][3], 'componentes')
        with patch.object(AC, 'kind', return_value='dml'), patch.object(AC.S, 'read', return_value={AC.KEY: {'ativo': False}}), \
                patch.object(AC.M, 'submit') as again:
            self.assertIsNone(AC.auto_check_once(), 'já decidido (pelo teste ou pelo editor): não testa de novo')
        again.assert_not_called()
        with patch.object(AC, 'kind', return_value='coreml'), patch.object(AC.M, 'submit') as mac:
            self.assertIsNone(AC.auto_check_once(), 'no Mac continua opcional, em Ajustes')
        mac.assert_not_called()
        with patch.object(N, 'finished') as notify:
            N.queued_job(SimpleNamespace(kind='acelerador_ocr'))
        notify.assert_not_called()

    def test_failed_check_is_remembered_with_the_reason(self):
        saved = {}
        with patch.object(AC, 'kind', return_value='dml'), patch.object(AC.S, 'read', return_value={}), \
                patch.object(AC, 'check', side_effect=ValueError('A verificação demorou demais.')), \
                patch.object(AC, '_save', side_effect=saved.update), \
                patch.object(AC.M, 'submit', side_effect=lambda kind, title, fn, queue, **kw: fn(SimpleNamespace(step=''))):
            AC.auto_check_once()
        self.assertFalse(saved['ativo'])
        self.assertIn('demorou', saved['verificacao']['motivo'])


if __name__ == '__main__':
    unittest.main()
