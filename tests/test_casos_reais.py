"""VSLs que já deram problema (tests/casos_reais): o app precisa continuar respondendo o valor certo."""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'tests' / 'casos_reais'
_spec = importlib.util.spec_from_file_location('exportar_caso', ROOT / 'distribuicao' / 'exportar_caso.py')
X = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(X)


def cases():
    return [json.loads(p.read_text(encoding='utf-8')) for p in sorted(FOLDER.glob('*.json'))]


class RealCasesTests(unittest.TestCase):
    def test_checked_cases_keep_the_right_answer(self):
        checked = [case for case in cases() if case.get('conferido')]
        self.assertTrue(checked, 'Nenhum caso conferido em tests/casos_reais.')
        for case in checked:
            with self.subTest(caso=case['nome'], origem=case.get('origem')):
                result = X.measure(case)
                for key, expected in case['esperado'].items():
                    self.assertEqual(result[key], expected, f"{case['nome']}: {case['descricao']}")

    def test_cases_carry_no_paths_or_editor_data(self):
        for case in cases():
            with self.subTest(caso=case['nome']):
                text = json.dumps(case, ensure_ascii=False)
                for forbidden in (':\\\\', '/Users/', '/home/', '@', 'usuario', 'projeto_id', 'telemetria_id'):
                    self.assertNotIn(forbidden, text)

    def test_export_trims_far_words_and_keeps_timing(self):
        import tempfile
        from plataforma import trocas as T
        case = json.loads((FOLDER / 'exemplo-grafia-diferente.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / 'projeto'
            words = case['transcricao']['words']
            end = words[-1]['end']
            filler = [{'text': f'palavra{i}', 'start': end + 400 * (i + 1), 'end': end + 400 * (i + 1) + 300, 'speaker': 'A'}
                      for i in range(20)]
            T.write(out / 'transcricao_bruta.json', {'words': words + filler})
            T.write(T.plan_path(out), dict(case['plano'], usuario='x', itens=case['plano']['itens'] + [
                {'id': 'nao', 'aprovado': False, 'inicio_ms': 0, 'fim_ms': 10, 'original': 'a', 'novo': 'b'}]))
            original, X.DEST = X.DEST, Path(folder) / 'casos'
            try:
                target, saved, measured = X.export(out, 'Teste Exportado', 'teste')
            finally:
                X.DEST = original
        self.assertEqual(target.name, 'teste-exportado.json')
        self.assertFalse(saved['conferido'])  # sem valores conferidos, o teste ignora
        self.assertEqual(measured, case['esperado'])
        self.assertEqual([r['id'] for r in saved['plano']['itens']], ['f1', 'f2'])
        self.assertNotIn('usuario', saved['plano'])
        words = saved['transcricao']['words']
        self.assertEqual(len(words), len(case['transcricao']['words']) + 20)
        self.assertEqual(words[25]['text'], 'shipping.')  # perto da terceira menção
        self.assertEqual(words[-1]['text'], '…')  # longe de tudo: some o texto, fica o tempo
        self.assertEqual(words[-1]['start'], 9050 + 400 * 20)


if __name__ == '__main__':
    unittest.main()
