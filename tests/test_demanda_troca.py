"""Demanda já traz a troca de forma e de valores; a ficha do produto completa o resto."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from plataforma import automatico as AUTO, demanda_troca as D, fichas as FI

FULL = '''Produto: Nervelin
Produto novo: Nervecalm
Forma: gotas → cápsulas
Modo de uso: Take 2 capsules a day with water.
Vantagens:
- Capsules are easy to swallow.
- No taste at all.
Forma criticada: adesivo
Via de uso: oral
Kits: 2/3/6 para 1/3/6 (59/$39/29 - 59/117/174)
Preço cheio: $99
Dias por frasco: 30 dias'''


class ParseTests(unittest.TestCase):
    def test_full_demand(self):
        r = D.parse(FULL)
        self.assertEqual(r['forma'], {'origem': 'dropper', 'destino': 'capsule', 'uso_novo': 'Take 2 capsules a day with water.',
                                      'vantagens': ['Capsules are easy to swallow.', 'No taste at all.'], 'rival': 'patch',
                                      'via_uso': 'oral', 'ativo': True})
        self.assertEqual(r['ofertas'], {'demanda': '2/3/6 para 1/3/6 (59/$39/29 - 59/117/174)', 'preco_cheio': '$99', 'dias_por_frasco': '30'})
        self.assertEqual((r['produto'], r['produto_novo'], r['forma_produto'], r['avisos']), ('Nervelin', 'Nervecalm', 'capsule', []))

    def test_variants_and_warnings(self):
        self.assertEqual(D.parse('Forma: de drops para capsules')['forma']['destino'], 'capsule')
        self.assertEqual(D.parse('Trocar forma: patch -> spray')['forma']['origem'], 'patch')
        same = D.parse('Forma: cápsulas')
        self.assertFalse(same['forma']['ativo'])
        self.assertEqual(same['forma_produto'], 'capsule')
        missing = D.parse('Forma: gotas para cápsulas\n2/3/6 para 1/3/6 (59/39/29 - 59/117/174)')
        self.assertEqual(len(missing['avisos']), 3)
        self.assertIn('modo de uso', missing['avisos'][0])
        self.assertIn('Não reconheci', D.parse('Forma: chá para cápsulas')['avisos'][0])
        self.assertTrue(any('diferente' in a for a in D.parse('Forma: gotas para cápsulas\nForma criticada: cápsulas')['avisos']))
        self.assertEqual(D.parse('Vantagens: rápido; sem gosto\nForma: gotas para gomas')['forma']['vantagens'], ['rápido', 'sem gosto'])


class ProfileTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        os.environ['RIPAGEM_FICHAS'] = temp.name
        self.addCleanup(os.environ.pop, 'RIPAGEM_FICHAS', None)

    def test_profile_fills_missing_data(self):
        FI.save('Nervecalm', {'forma': 'capsule', 'uso_novo': 'Take 2 capsules.', 'preco_cheio': '99', 'vantagens': ['Easy.']})
        self.assertEqual(FI.get('NERVECALM ')['uso_novo'], 'Take 2 capsules.')
        parsed = D.parse('Forma: gotas para cápsulas\n2/3/6 para 1/3/6 (59/39/29 - 59/117/174)')
        filled = D.with_profile(parsed, FI.get('Nervecalm'))
        self.assertEqual(filled['forma']['uso_novo'], 'Take 2 capsules.')
        self.assertEqual(filled['forma']['vantagens'], ['Easy.'])
        self.assertEqual(filled['ofertas']['preco_cheio'], '99')
        self.assertEqual(len(filled['avisos']), 1)
        self.assertIn('dias por frasco', filled['avisos'][0])
        conflict = D.with_profile(D.parse('Forma: gotas para gomas'), FI.get('Nervecalm'))
        self.assertIn('ficha do produto', conflict['avisos'][-1])
        self.assertNotIn('uso_novo', conflict['forma'])

    def test_profile_from_confirmed_form(self):
        FI.from_form('Novo', {'ativo': True, 'destino': 'gummy', 'uso_novo': 'Chew one.', 'vantagens': []})
        self.assertEqual(FI.get('novo')['forma'], 'gummy')
        self.assertIsNone(FI.from_form('Novo', {'ativo': False}))
        with self.assertRaises(ValueError):
            FI.save('x', {'forma': 'chá'})


class AutomaticTests(unittest.TestCase):
    def test_demand_sets_form_and_offer_extras(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        with patch('plataforma.visuais.inventory', return_value=['take.mp4']):
            config = AUTO.validate({'autoriza': True, 'pasta': temp.name, 'demanda': FULL, 'forma': {'ativo': False}}, False)
        self.assertEqual((config['forma']['origem'], config['forma']['destino']), ('dropper', 'capsule'))
        self.assertEqual(config['forma']['rival'], 'patch')
        self.assertEqual((config['preco_cheio'], config['dias_por_frasco'], config['forma_produto']), ('$99', '30', 'capsule'))
        with patch('plataforma.visuais.inventory', return_value=['take.mp4']):
            screen = AUTO.validate({'autoriza': True, 'pasta': temp.name, 'demanda': FULL,
                                    'forma': {'ativo': True, 'origem': 'patch', 'destino': 'spray'}}, False)
        self.assertEqual(screen['forma']['destino'], 'spray')


if __name__ == '__main__':
    unittest.main()
