import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from plataforma import esteira as E


class CorruptFileTests(unittest.TestCase):
    def test_corrupt_file_recovers_last_good_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'demandas.json'
            E._write(path, {'a': {'titulo': 'primeira'}})
            E._write(path, {'a': {'titulo': 'primeira'}, 'b': {'titulo': 'segunda'}})
            path.write_text('{"a": {"titu', encoding='utf-8')  # gravação interrompida
            data = E._read(path, {})
            self.assertEqual(sorted(data), ['a', 'b'])
            self.assertTrue(any(p.name.startswith('demandas.json.ilegivel-') for p in Path(tmp).iterdir()))
            self.assertEqual(json.loads(path.read_text(encoding='utf-8')), data)

    def test_missing_file_returns_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(E._read(Path(tmp) / 'nada.json', {}), {})


if __name__ == '__main__':
    unittest.main()
