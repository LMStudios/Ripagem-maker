"""Limpeza rápida: cache apagado direto e materiais antigos (mantém os 2 projetos editados por último)."""
import json
import os
import time
from unittest.mock import patch

from plataforma import limpeza as L
from plataforma import ml_core as M
from plataforma import projetos as P
from test_modular import Isolated


class QuickCleanupTests(Isolated):
    def setUp(self):
        super().setUp()
        p = patch.object(L, 'cache_files', lambda: [])
        p.start()
        self.addCleanup(p.stop)

    def job(self):
        return M.Job('teste', 'Teste', None)

    def aged(self, name, days):
        out = self.project(name)
        when = time.time() - days * 86400
        for f in out.rglob('*'):
            os.utime(f, (when, when))
        P.write_meta(out, aberto_em=0)
        os.utime(out / P.META, (when, when))
        return out

    def test_keeps_two_most_recent_and_trashes_only_heavy_media(self):
        newest, second, old = self.aged('Novo', 1), self.aged('Segundo', 2), self.aged('Antigo', 30)
        (old / 'SPEAKER_A').mkdir()
        (old / 'SPEAKER_A/001.mp3').write_bytes(b'mp3' * 100)
        (old / 'trocas/x.xml').write_text('<xmeml/>')
        plan = L.quick_plan(self.job(), 'antigos')
        self.assertEqual([k['pasta'] for k in plan['mantidos']], ['Novo', 'Segundo'])
        self.assertEqual([r['pasta'] for r in plan['projetos']], ['Antigo'])
        report = L.quick_run(self.job(), plan['token'])
        self.assertEqual(report['removidos'][0]['arquivos'], 3)
        self.assertFalse((old / '_fonte.mp4').exists())
        self.assertFalse((old / 'SPEAKER_A/001.mp3').exists())
        self.assertTrue((old / 'transcricao_bruta.json').is_file())
        self.assertTrue((old / 'trocas/plano.json').is_file())
        self.assertTrue((old / 'trocas/x.xml').is_file())
        self.assertTrue(P.summary(old)['materiais_removidos'])
        for kept in (newest, second):
            self.assertTrue((kept / '_fonte.mp4').is_file())
        self.assertEqual(L.quick_plan(self.job(), 'antigos')['projetos'], [])

    def test_favorite_and_media_used_by_other_project_are_protected(self):
        self.aged('Novo', 1), self.aged('Segundo', 2)
        favorite, old = self.aged('Favorito', 40), self.aged('Antigo', 30)
        P.write_meta(favorite, favorito=True)
        os.utime(favorite / P.META, (time.time() - 40 * 86400,) * 2)
        shared = old / '_fonte.mp4'
        from plataforma import xmeml  # pathurl como o Premiere grava (file://localhost/C:/... no Windows)
        (favorite / 'trocas/y.xml').write_text(f'<xmeml><pathurl>{xmeml.path_url(shared)}</pathurl></xmeml>')
        plan = L.quick_plan(self.job(), 'antigos')
        self.assertEqual([p['pasta'] for p in plan['protegidos']], ['Favorito'])
        row = plan['projetos'][0]
        self.assertEqual(row['compartilhados'], 1)
        L.quick_run(self.job(), plan['token'])
        self.assertTrue(shared.is_file())
        self.assertFalse((old / 'trocas/encaixados/001_PRONTO.wav').exists())
        self.assertTrue((favorite / '_fonte.mp4').is_file())

    def test_cache_is_deleted_directly_and_current_preview_stays(self):
        out = self.aged('Projeto', 1)
        old_preview = out / 'trocas/previa_antiga'
        old_preview.mkdir()
        (old_preview / 'previa.mp4').write_bytes(b'x' * 100)
        current = out / 'trocas/previa_atual'
        current.mkdir()
        (current / 'previa.mp4').write_bytes(b'y' * 100)
        temp = out / 'trocas/mix-123'
        temp.mkdir()
        (out / 'trocas/expansoes').mkdir()
        (out / 'trocas/expansoes/abc.mp4').write_bytes(b'z')
        plan = L.quick_plan(self.job(), 'cache')
        self.assertEqual({i['categoria'] for i in plan['itens']}, {'previas', 'temporarios', 'caches'})
        with patch('plataforma.lixeira.to_trash', side_effect=AssertionError('cache não vai para a Lixeira')):
            report = L.quick_run(self.job(), plan['token'])
        self.assertTrue(all(r['destino'] == 'apagado' for r in report['removidos']))
        self.assertFalse(old_preview.exists())
        self.assertFalse(temp.exists())
        self.assertFalse((out / 'trocas/expansoes/abc.mp4').exists())
        self.assertTrue((current / 'previa.mp4').is_file())
        self.assertTrue((out / '_fonte.mp4').is_file())

    def test_changed_item_and_expired_token_are_not_removed(self):
        out = self.aged('Projeto', 1)
        old_preview = out / 'trocas/previa_antiga'
        old_preview.mkdir()
        plan = L.quick_plan(self.job(), 'cache')
        os.utime(old_preview, (time.time() + 5, time.time() + 5))
        report = L.quick_run(self.job(), plan['token'])
        self.assertTrue(old_preview.exists())
        self.assertTrue(report['ignorados'])
        with self.assertRaises(ValueError):
            L.quick_run(self.job(), plan['token'])
        with self.assertRaises(ValueError):
            L.quick_plan(self.job(), 'tudo')
