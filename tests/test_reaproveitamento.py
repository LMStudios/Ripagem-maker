"""Mesma VSL aberta de novo: a transcrição e a leitura da imagem do projeto anterior são reaproveitadas (com a confirmação do editor)."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
from plataforma import armazenamento as STORAGE, projetos as P
from tests.test_esteira import make_video

TRANSCRIPT = {'text': 'Velho funciona.', 'utterances': [{'speaker': 'A', 'start': 0, 'end': 1500, 'text': 'Velho funciona.',
                                                          'words': [{'text': 'Velho', 'start': 0, 'end': 600, 'speaker': 'A'},
                                                                    {'text': 'funciona.', 'start': 600, 'end': 1500, 'speaker': 'A'}]}]}


class SameVideoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.projects = self.root / 'Fatiador'
        self.projects.mkdir()
        roots = patch.object(STORAGE, 'roots', return_value=[self.projects])
        roots.start()
        self.addCleanup(roots.stop)
        self.video = self.root / 'vsl.mp4'
        make_video(self.video)

    def project(self, name, video=None, second_half=False, created='2026-12-01T10:00:00'):
        out = self.projects / name
        out.mkdir()
        (out / 'transcricao_bruta.json').write_text(json.dumps(TRANSCRIPT))
        P.create_meta(out, 'Velho', 'Novo')
        P.write_meta(out, criado=created)
        if video:
            shutil.copy2(video, out / '_fonte.mp4')
            P.record_source(out, out / '_fonte.mp4', 'en', second_half)
        return out

    def test_same_content_is_found_even_with_another_name_and_date(self):
        old = self.project('Velho_para_Novo_1', self.video)
        copy = self.root / 'baixada de novo.mp4'
        shutil.copy(self.video, copy)  # cópia sem a data original: outro download da mesma VSL
        os.utime(copy, (1, 1))
        found = P.same_video(copy, lang='en')
        self.assertEqual((found['pasta'], found['caminho']), (old.name, str(old)))

    def test_newest_project_wins_and_mode_must_match(self):
        self.project('antigo', self.video, created='2026-11-01T10:00:00')
        self.project('recente', self.video, created='2026-12-10T10:00:00')
        self.assertEqual(P.same_video(self.video)['pasta'], 'recente')
        self.assertIsNone(P.same_video(self.video, second_half=True), 'só a segunda metade não serve para o vídeo inteiro')
        self.assertIsNone(P.same_video(self.video, lang='pt'), 'transcrição em outro idioma')

    def test_other_video_is_not_reused(self):
        self.project('outro', self.video)
        other = self.root / 'outra.mp4'
        make_video(other, 3)
        self.assertIsNone(P.same_video(other))

    def test_project_from_an_older_version_is_recognized_by_its_video(self):
        old = self.project('sem_identificacao')
        shutil.copy2(self.video, old / '_fonte.mp4')
        self.assertNotIn('fonte', P.read_meta(old))
        self.assertEqual(P.same_video(self.video)['pasta'], old.name)

    def test_reuse_copies_transcript_and_image_reading_with_the_same_identity(self):
        old = self.project('anterior', self.video)
        detection = old / 'trocas/visuais/deteccao'
        (detection / 'ocr_chave').mkdir(parents=True)
        (detection / 'ocr_chave/unidade_0.jsonl').write_text('{}')
        (detection / 'estado.json').write_text('{"intervalos": []}')
        new = self.projects / 'nova'
        new.mkdir()
        video = new / '_fonte.mp4'
        shutil.copy(self.video, video)
        os.utime(video, (1, 1))
        # A limpeza pode ter apagado o vídeo do projeto anterior: a identidade gravada no projeto basta.
        (old / '_fonte.mp4').unlink()
        transcript = app.reuse_project(new, video, old)
        self.assertEqual(transcript, TRANSCRIPT)
        self.assertEqual(P.source_identity_of(new), P.read_meta(old)['fonte']['identidade'], 'mesma chave: a leitura da imagem continua válida')
        self.assertTrue((new / 'trocas/visuais/deteccao/ocr_chave/unidade_0.jsonl').is_file())
        self.assertEqual(P.read_meta(new)['reaproveitamento'], {'de': 'anterior', 'nome': P.read_meta(old)['nome'], 'transcricao': True, 'leitura_imagem': True})

    def test_reuse_refuses_a_different_video(self):
        old = self.project('anterior', self.video)
        new = self.projects / 'nova'
        new.mkdir()
        make_video(new / '_fonte.mp4', 3)
        self.assertIsNone(app.reuse_project(new, new / '_fonte.mp4', old), 'transcreve de novo')
        self.assertIn('diferente', P.read_meta(new)['reaproveitamento']['erro'])
        self.assertFalse((new / 'trocas').exists())


if __name__ == '__main__':
    unittest.main()
