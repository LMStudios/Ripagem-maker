"""Nomenclatura no formato do Squad de Ripagem (lib/naming.ts)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plataforma import squad_nomes as N

COPY = {'role': 'copy', 'code_number': 75}
EDITOR = {'role': 'editor', 'code_number': 12}


class NamingTests(unittest.TestCase):
    def test_examples_from_the_squad(self):
        ripagem = {'task_type': 'ripagem', 'funnel': 'CLEANLUNG', 'vsl_number': 1}
        self.assertEqual(N.final_name(ripagem, {'role': 'copy', 'code_number': 59}, {'role': 'editor', 'code_number': 11}, '00:43:49:12'),
                         {'nome': 'FUNIL VSL 01 MOD - CLEANLUNG - C59 - EV11 - PITCH 43:49', 'faltando': []})
        ml = {'task_type': 'ml', 'funnel': 'CLEANLUNG', 'vsl_number': 1, 'lead_number': 1, 'lead_version': 1, 'ml_number': 7}
        self.assertEqual(N.final_name(ml, COPY, EDITOR, '50:40')['nome'],
                         'FUNIL VSL 01 MOD - CLEANLUNG - LEAD 01 - V1 - ML07 - C75 - EV12 - PITCH 50:40')
        opt = dict(ml, task_type='otimizacao', price_table={'quantities': [1, 3, 6], 'unit_prices': [69, 59, 49]})
        self.assertEqual(N.final_name(opt, COPY, EDITOR, '50:40')['nome'],
                         'FUNIL VSL 01 MOD - CLEANLUNG - LEAD 01 - V1 - ML07 - C75 - EV12 - PITCH 50:40 (1/3/6)')

    def test_missing_parts_are_marked(self):
        ml = {'task_type': 'ml', 'funnel': 'CLEANLUNG', 'vsl_number': 3, 'lead_number': None, 'lead_version': 2, 'ml_number': None}
        result = N.final_name(ml, None, EDITOR, '')
        self.assertEqual(result['nome'], 'FUNIL VSL 03 MOD - CLEANLUNG - LEAD ? - V2 - ML? - C? - EV12 - PITCH ?')
        self.assertEqual(result['faltando'], ['lead', 'ml', 'copy', 'pitch'])
        self.assertIsNone(N.final_name({'task_type': 'ml', 'funnel': None}))

    def test_pitch_short_and_codes(self):
        self.assertEqual(N.pitch_short('01:02:10:00'), '01:02:10')
        self.assertEqual(N.pitch_short('1:5'), '01:05')
        self.assertEqual(N.pitch_short('12'), '')
        self.assertEqual(N.pitch_short('aa:10'), '')
        self.assertIsNone(N.person_code({'role': 'gestor', 'code_number': 3}))
        self.assertIsNone(N.person_code({'role': 'copy', 'code_number': None}))


if __name__ == '__main__':
    unittest.main()
