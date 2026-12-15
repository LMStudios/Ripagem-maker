import json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace

from plataforma import exportacoes as E


class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t


class WatchedFolderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.out = Path(self.tmp.name)
        self.clock = Clock(); self.videos = []; self.srts = []; self.jobs = {}
        def submit(out, path):
            job = SimpleNamespace(id='j%d' % len(self.videos), status='executando', result=None, error=None)
            self.videos.append(path.name); self.jobs[job.id] = job; return job
        def correct(out, path):
            self.srts.append(path.name); return {'arquivo': 'x_corrigido.srt', 'relatorio': 'x.json', 'alterados': 3, 'blocos': 10, 'resquicios': []}
        self.kw = dict(now=self.clock, submit_video=submit, correct_srt=correct, jobs=self.jobs)

    def tearDown(self): self.tmp.cleanup()

    def scan(self, **extra): return E.scan(self.out, **(self.kw | extra))

    def test_waits_until_file_stops_changing_then_processes_once(self):
        d = self.scan(); folder = Path(d['pasta']); self.assertTrue(folder.is_dir())
        (folder / 'final.mp4').write_bytes(b'abc')
        self.assertEqual(self.scan()['arquivos'][0]['estado'], 'gravando')
        self.clock.t += 2; (folder / 'final.mp4').write_bytes(b'abcdef')   # ainda crescendo
        self.clock.t += 3; self.scan()
        self.assertEqual(self.videos, [])
        self.clock.t += E.STABLE_S; row = self.scan()['arquivos'][0]
        self.assertEqual((row['estado'], self.videos), ('conferindo', ['final.mp4']))
        self.clock.t += 10; self.scan()
        self.assertEqual(self.videos, ['final.mp4'])

    def test_finished_job_result_is_shown(self):
        folder = Path(self.scan()['pasta']); (folder / 'final.mov').write_bytes(b'v')
        self.scan(); self.clock.t += E.STABLE_S; self.scan()
        self.jobs['j0'].status = 'concluido'; self.jobs['j0'].result = {'aprovado': True, 'pontos': 0, 'relatorio': 'entregas/r.html', 'json': 'x'}
        row = self.scan()['arquivos'][0]
        self.assertEqual(row['estado'], 'concluido'); self.assertEqual(row['resultado'], {'aprovado': True, 'pontos': 0, 'relatorio': 'entregas/r.html'})

    def test_srt_is_corrected_and_other_files_ignored(self):
        folder = Path(self.scan()['pasta'])
        (folder / 'legenda.srt').write_text('1\n00:00:00,000 --> 00:00:01,000\nOi\n')
        (folder / 'projeto.prproj').write_text('x'); (folder / '.oculto.mp4').write_bytes(b'x')
        self.scan(); self.clock.t += E.STABLE_S; d = self.scan()
        self.assertEqual([r['nome'] for r in d['arquivos']], ['legenda.srt'])
        self.assertEqual(d['arquivos'][0]['resultado']['alterados'], 3); self.assertEqual(self.srts, ['legenda.srt'])

    def test_manual_mode_and_paused_automation_wait_for_the_editor(self):
        folder = Path(E.configure(self.out, False)['pasta']); folder.mkdir(exist_ok=True)
        (folder / 'final.mp4').write_bytes(b'v'); self.scan(); self.clock.t += E.STABLE_S
        self.assertEqual(self.scan()['arquivos'][0]['estado'], 'pronto')
        E.configure(self.out, True)
        self.assertEqual(self.scan(paused=True)['arquivos'][0]['estado'], 'pronto')
        d = E.process(self.out, 'final.mp4', submit_video=self.kw['submit_video'], correct_srt=self.kw['correct_srt'])
        self.assertEqual(d['arquivos'][0]['estado'], 'conferindo')

    def test_errors_are_kept_and_removed_files_disappear(self):
        def broken(out, path): raise ValueError('Identifique o produto antigo do projeto antes de corrigir o SRT.')
        folder = Path(self.scan()['pasta']); (folder / 'a.srt').write_text('x')
        self.scan(correct_srt=broken); self.clock.t += E.STABLE_S
        row = self.scan(correct_srt=broken)['arquivos'][0]
        self.assertEqual(row['estado'], 'erro'); self.assertIn('produto antigo', row['erro'])
        (folder / 'a.srt').unlink(); self.assertEqual(self.scan()['arquivos'], [])

    def test_job_lost_after_restart_asks_to_check_again(self):
        folder = Path(self.scan()['pasta']); (folder / 'final.mp4').write_bytes(b'v')
        self.scan(); self.clock.t += E.STABLE_S; self.scan(); self.jobs.clear()
        row = self.scan()['arquivos'][0]
        self.assertEqual(row['estado'], 'erro'); self.assertIn('Tentar de novo', row['erro'])


if __name__ == '__main__':
    unittest.main()


class WatchTests(WatchedFolderTests):
    """Cartão da VSL: a conferência do vídeo final acontece sem o editor abrir o estúdio."""

    def watch(self):
        self.clock.t += E.WATCH_EVERY_S
        return E.watch(self.out, **self.kw)

    def test_states_from_waiting_to_points(self):
        self.assertEqual(self.watch()['estado'], 'aguardando')
        folder = E.folder(self.out)
        (folder / 'final.mp4').write_bytes(b'abc')
        self.assertEqual(self.watch()['estado'], 'recebendo')
        self.assertEqual(self.watch()['estado'], 'conferindo')
        self.jobs['j0'].status = 'concluido'
        self.jobs['j0'].result = {'aprovado': False, 'pontos': 2, 'relatorio': 'entregas/conferencia_final/x/relatorio.html'}
        final = self.watch()
        self.assertEqual((final['estado'], final['pontos'], final['arquivo']), ('pontos', 2, 'final.mp4'))
        self.assertEqual(self.videos, ['final.mp4'])

    def test_reads_the_folder_at_most_every_few_seconds(self):
        E.watch(self.out, **self.kw)
        (E.folder(self.out) / 'final.mp4').write_bytes(b'abc')
        self.assertEqual(E.watch(self.out, **self.kw)['estado'], 'aguardando')  # mesma janela: não leu a pasta
        self.assertEqual(self.watch()['estado'], 'recebendo')


class CardTests(unittest.TestCase):
    def test_card_messages(self):
        from unittest.mock import patch
        from plataforma import esteira as ES
        cases = {
            'aguardando': ('Entrega pronta.', None),
            'conferindo': ('Conferindo o vídeo exportado', None),
            'aprovado': ('Pronta para enviar à revisão', None),
            'pontos': ('achou 3 pontos', 'revisao'),
        }
        for state, (text, status) in cases.items():
            with self.subTest(state=state), patch.object(E, 'watch', return_value={'estado': state, 'pontos': 3, 'relatorio': 'r.html'}):
                card = ES._final_check(Path('.'))
                self.assertIn(text, card['mensagem'])
                self.assertEqual(card.get('status'), status)
                if state == 'pontos':
                    self.assertEqual(card['acao'], {'tipo': 'relatorio-final', 'rotulo': 'Ver pontos', 'arquivo': 'r.html'})
