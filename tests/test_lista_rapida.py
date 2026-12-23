"""A lista de VSLs não varre de novo a transcrição de quem está parada, e mostra a mudança na hora."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from plataforma import armazenamento as STORAGE, automatico as A, conferencia_guardada as SAVED, conferencia_mencoes as CM, esteira as E, trocas as T

MESSAGE = 'Há 1 menção(ões) do produto antigo sem substituição concluída na transcrição. Primeira em 00:00 do vídeo original.'


class SavedCheckTests(unittest.TestCase):
    def setUp(self):
        SAVED.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / 'trocas/encaixados').mkdir(parents=True)
        (self.root / 'trocas/plano.json').write_text('{}')
        self.calls = 0

    def read(self):
        def compute():
            self.calls += 1
            return {'itens': [self.calls]}
        return SAVED.get(self.root, 'x', compute)

    def test_reuses_until_something_in_the_project_changes(self):
        self.assertEqual(self.read(), {'itens': [1]})
        self.read()['itens'].append('mexido por quem recebeu')
        self.assertEqual(self.read(), {'itens': [1]}, 'quem recebe não altera o que ficou guardado')
        (self.root / 'trocas/plano.json').write_text('{"a": 1}')
        self.assertEqual(self.read(), {'itens': [2]})
        audio = self.root / 'trocas/encaixados/fala.wav'
        audio.write_bytes(b'x')
        self.assertEqual(self.read(), {'itens': [3]}, 'áudio novo muda a pasta')
        audio.unlink()
        self.assertEqual(self.read(), {'itens': [4]}, 'áudio apagado também')

    def test_audio_created_or_deleted_with_the_folder_date_unchanged_is_noticed(self):
        folder = self.root / 'trocas/encaixados'
        date = folder.stat().st_mtime_ns

        def same_date():
            os.utime(folder, ns=(date, date))
        same_date()
        self.read()
        (folder / 'fala.wav').write_bytes(b'x')
        same_date()
        self.assertEqual(self.read(), {'itens': [2]})
        (folder / 'fala.wav').unlink()
        same_date()
        self.assertEqual(self.read(), {'itens': [3]})
        self.assertEqual(self.read(), {'itens': [3]}, 'sem mudança, não recalcula')

    def test_rewrite_with_same_size_and_date_is_noticed(self):
        plan = self.root / 'trocas/plano.json'
        plan.write_text('{"a": 1}')
        self.read()
        before = plan.stat()
        other = plan.with_name('novo.tmp')
        other.write_text('{"a": 2}')
        os.utime(other, ns=(before.st_atime_ns, before.st_mtime_ns))
        os.replace(other, plan)
        self.read()
        self.assertEqual(self.calls, 2)

    def test_expires_and_errors_are_not_saved(self):
        self.read()
        with patch.object(SAVED.time, 'monotonic', return_value=SAVED.time.monotonic() + SAVED.MAX_AGE_S + 1):
            self.read()
        self.assertEqual(self.calls, 2)
        with self.assertRaises(ValueError):
            SAVED.get(self.root, 'y', lambda: (_ for _ in ()).throw(ValueError('x')))
        self.assertEqual(SAVED.get(self.root, 'y', lambda: 'ok'), 'ok')


class BoardTests(unittest.TestCase):
    def setUp(self):
        SAVED.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.out = root / 'projetos/Velho_para_Nova'
        self.out.mkdir(parents=True)
        words = [{'text': w, 'start': i * 400, 'end': i * 400 + 300, 'speaker': 'A', 'confidence': 1.0}
                 for i, w in enumerate('Buy Glucoshield today and feel better now.'.split())]
        T.write(self.out / 'transcricao_bruta.json', {'text': ' '.join(w['text'] for w in words), 'words': words, 'audio_duration': 5,
                                                      'utterances': [{'speaker': 'A', 'start': 0, 'end': 2800, 'words': words, 'text': 'x'}]})
        (self.out / '_fonte.mp4').write_bytes(b'x')
        T.write(T.plan_path(self.out), {'produto': 'Glucoshield', 'produto_novo': 'Nova', 'speakers': ['A'], 'fps': 25, 'duracao_s': 5, 'itens': []})
        T.write(A.path(self.out), {'config': {'pasta': ''}, 'estado': 'pausado', 'fase': 'entrega', 'textos': True, 'mensagem': MESSAGE})
        for target, value in ((E, root / 'esteira'),):
            patcher = patch.object(target, 'ROOT', value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for patcher in (patch.object(STORAGE, 'roots', return_value=[(root / 'projetos').resolve()]),
                        patch.object(E, 'follow_squad_tasks', lambda: None)):
            patcher.start()
            self.addCleanup(patcher.stop)
        E.save({'d1': {'id': 'd1', 'titulo': 'VSL', 'pasta': self.out.name, 'origem': 'local', 'criado': '2026-12-20T10:00:00',
                       'atualizado': '2026-12-20T10:00:00'}})

    def test_a_stopped_vsl_is_scanned_once(self):
        real, calls = CM.scan, []
        with patch.object(CM, 'scan', side_effect=lambda *a, **k: calls.append(1) or real(*a, **k)):
            E.board(E.views())  # a primeira leitura grava a conferência das falas
            first = E.board(E.views())
            after_first = len(calls)
            self.assertGreater(after_first, 0)
            for _ in range(3):
                self.assertEqual(E.board(E.views())['itens'], first['itens'])
            self.assertEqual(len(calls), after_first)
            card = first['itens'][0]
            self.assertEqual((card['status'], card['revisao']['total']), ('revisao', 1))
            CM.dismiss(self.out, 0, 5000, 'fica como está')
            self.assertNotIn('pendências da entrega', E.board(E.views())['itens'][0]['mensagem'], 'a decisão aparece na consulta seguinte')

    def test_list_and_automatic_start_share_the_same_reading(self):
        real, calls = E.view, []
        with patch.object(E, 'view', side_effect=lambda *a, **k: calls.append(1) or real(*a, **k)), \
             patch.object(E, 'preferences', return_value=E.DEFAULTS | {'iniciar_automaticamente': True}):
            states = E.views()
            E.auto_candidates(states)
            E.board(states)
        self.assertEqual(len(calls), 1)

    def test_a_damaged_vsl_does_not_hide_the_others(self):
        E.save(E.load() | {'d2': {'id': 'd2', 'titulo': 'Outra', 'origem': 'local', 'criado': '', 'atualizado': ''}})
        real = E.view
        with patch.object(E, 'view', side_effect=lambda did, *a, **k: (_ for _ in ()).throw(KeyError('x')) if did == 'd1' else real(did, *a, **k)), \
             patch('traceback.print_exception'):
            titles = [c['titulo'] for c in E.board()['itens']]
        self.assertIn('Outra', titles)


if __name__ == '__main__':
    unittest.main()
