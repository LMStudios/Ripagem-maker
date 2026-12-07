"""O pente fino estático roda junto com os testes: rota sem handler, script faltando, id repetido etc. quebram a suíte."""
import contextlib
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'qa'))
import pente_fino as P  # noqa: E402


class PenteFinoTests(unittest.TestCase):
    def test_static_scan_has_no_errors(self):
        with contextlib.redirect_stdout(io.StringIO()):
            code = P.main([])
        errors = [f for f in P.findings if f['nivel'] == 'ERRO']
        self.assertEqual(code, 0, '\n'.join(f"{f['verificacao']} {f['onde']}: {f['mensagem']}" for f in errors))

    def test_detectors_catch_planted_problems(self):
        P.findings.clear()
        lits = {'/api/ferramentas', '/api/ml/job/'}
        src = "fetch('/api/inventada'); api('/api/ferramentas'); post(`/api/ml/job/${id}/cancelar`);"
        orig = P.js_sources
        P.js_sources = lambda: {P.ROOT / 'x.js': src}
        try:
            P.check_routes(lits)
        finally:
            P.js_sources = orig
        self.assertEqual([f['mensagem'] for f in P.findings], ['endpoint sem handler no servidor: /api/inventada'])


if __name__ == '__main__':
    unittest.main()
