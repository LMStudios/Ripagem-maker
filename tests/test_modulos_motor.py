"""O motor congelado do Mac precisa ter todo módulo que o código importa (caso filecmp, 01/12/2026)."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('modulos_motor', ROOT / 'distribuicao/modulos_motor.py')
MM = importlib.util.module_from_spec(spec)
spec.loader.exec_module(MM)


class RequiredTests(unittest.TestCase):
    def scan(self, code):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / 'x.py'
            f.write_text(code, encoding='utf-8')
            return MM.required([f])

    def test_import_inside_function_counts(self):
        self.assertIn('filecmp', self.scan('def job():\n    from filecmp import cmp\n'))

    def test_import_guarded_by_import_error_is_optional(self):
        found = self.scan('try:\n    import mlx_whisper\nexcept ImportError:\n    pass\ntry:\n    import cv2\nexcept (OSError, ImportError):\n    cv2 = None\n')
        self.assertNotIn('mlx_whisper', found)
        self.assertNotIn('cv2', found)

    def test_import_in_try_with_unrelated_handler_still_counts(self):
        self.assertIn('filecmp', self.scan('try:\n    import filecmp\nexcept ValueError:\n    pass\n'))

    def test_local_modules_are_ignored(self):
        self.assertNotIn('trocas', self.scan('from plataforma import trocas\nimport trocas\n'))

    def test_hidden_imports_for_pyinstaller(self):
        self.assertEqual(MM.hidden_imports({'filecmp': ['a.py']}), ['--hidden-import', 'filecmp'])


@unittest.skipUnless(sys.platform == 'darwin' and MM.MAC_ENGINE.is_file(), 'precisa do motor congelado do Mac')
class MacEngineTests(unittest.TestCase):
    def test_detects_a_module_the_engine_lacks(self):
        missing = MM.missing_in_mac_engine(modules={'modulo_que_nao_existe_xyz': ['trocas.py'], 'json': ['app.py']})
        self.assertEqual([m[0] for m in missing], ['modulo_que_nao_existe_xyz'])

    def test_current_code_runs_on_the_current_engine(self):
        self.assertEqual(MM.missing_in_mac_engine(), [])


if __name__ == '__main__':
    unittest.main()
