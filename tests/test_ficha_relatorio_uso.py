"""Ficha do produto novo (perfil) e relatório do modo de uso."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_conferencia_uso as base_uso
from plataforma import conferencia_uso as CU, formas as F, perfis as P, trocas as T


class SheetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        guard = patch.object(P, 'PATH', Path(self.tmp.name) / 'perfis.json')
        guard.start()
        self.addCleanup(guard.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_sheet_is_validated_and_kept_with_profile(self):
        row = P.save_sheet({'nome': 'Newbrand gomas', 'ficha': {'destino': 'gummy', 'via_uso': 'oral', 'uso_novo': 'Chew two gummies a day.',
                                                                 'embalagem': '60 gummies, 30-day supply', 'sabor': 'Strawberry', 'extra': 'ignorado'}})
        self.assertEqual(row['dados']['ficha'], {'destino': 'gummy', 'via_uso': 'oral', 'uso_novo': 'Chew two gummies a day.',
                                                 'embalagem': '60 gummies, 30-day supply', 'sabor': 'Strawberry'})
        P.save_sheet({'id': row['id'], 'ficha': {'destino': 'capsule'}})
        self.assertEqual(P.read()[0]['dados']['ficha'], {'destino': 'capsule'})

    def test_invalid_sheet_is_refused(self):
        with self.assertRaisesRegex(ValueError, 'forma do produto novo'):
            P.save_sheet({'nome': 'X', 'ficha': {'destino': 'tablet'}})
        with self.assertRaisesRegex(ValueError, 'via de uso'):
            P.save_sheet({'nome': 'X', 'ficha': {'destino': 'patch', 'via_uso': 'oral'}})
        with self.assertRaisesRegex(ValueError, 'Perfil não encontrado'):
            P.save_sheet({'id': 'nada', 'ficha': {'destino': 'gummy'}})

    def test_full_profile_save_accepts_sheet(self):
        row = P.save({'nome': 'Completo', 'dados': {'produto': 'Old', 'ficha': {'destino': 'gummy', 'sabor': 'Lemon'}}})
        self.assertEqual(row['dados']['ficha'], {'destino': 'gummy', 'sabor': 'Lemon'})


class SheetInAdaptationTests(unittest.TestCase):
    def config(self, **extra):
        return F.normalize(dict(ativo=True, origem='capsule', destino='gummy', **extra))

    def test_empty_extras_do_not_change_saved_config(self):
        self.assertNotIn('embalagem', self.config(embalagem='  '))

    def test_confirmed_package_count_is_not_residue(self):
        c = self.config(embalagem='60 gummies, 30-day supply')
        self.assertEqual(F.residue('Each bottle has 60 gummies.', c), [])
        self.assertTrue(F.residue('Each bottle has 90 gummies.', c))

    def test_pending_notes_show_confirmed_package_and_flavor(self):
        _, notes = F.adapt('Each bottle contains 60 capsules, a 30-day supply.', self.config(embalagem='60 gummies'))
        self.assertIn('Conteúdo confirmado do produto novo: 60 gummies', notes)
        _, notes = F.adapt('The capsules taste like nothing.', self.config(sabor='Strawberry'))
        self.assertIn('Sabor/textura confirmados do produto novo: Strawberry', notes)


class UsageReportTests(unittest.TestCase):
    job = base_uso.FinalUsageScanTests.job
    setUpClass = classmethod(base_uso.FinalUsageScanTests.setUpClass.__func__)
    tearDownClass = classmethod(base_uso.FinalUsageScanTests.tearDownClass.__func__)
    setUp = base_uso.FinalUsageScanTests.setUp
    tearDown = base_uso.FinalUsageScanTests.tearDown

    def test_report_lists_adaptations_and_decisions(self):
        pending = CU.scan(self.out)['pendencias']
        CU.dismiss(self.out, pending[0]['id'], 'Coberto por B-roll durante a edição.')
        result = CU.report(self.out)
        page = (self.out / result['arquivo']).read_text()
        self.assertFalse(result['pronto'])
        self.assertIn('Relatório do modo de uso', page)
        self.assertIn('Adesivo (patch)', page)
        self.assertIn('Coberto por B-roll durante a edição.', page)
        self.assertIn('Wear it while you sleep.', page)
        self.assertEqual(result['totais']['conferencia_final'].get('descartada'), 1)

    def test_report_escapes_text(self):
        plan = T.load(self.out)
        row = next(r for r in plan['itens'] if r['original'] == 'This patch changed my life.')
        T.save(self.out, [{'id': row['id'], 'novo': '<script>x</script> capsule'}])
        page = (self.out / CU.report(self.out)['arquivo']).read_text()
        self.assertNotIn('<script>x', page)

    def test_report_requires_active_form(self):
        T.build(self.out, 'Oldbrand', form_config={'ativo': False})
        with self.assertRaisesRegex(ValueError, 'não está ativa'):
            CU.report(self.out)


if __name__ == '__main__':
    unittest.main()
