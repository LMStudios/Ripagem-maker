"""Trava de publicação: nenhuma versão sai pior que a anterior no conjunto de VSLs aprovadas."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location('trava_conjunto', ROOT / 'distribuicao/trava_conjunto.py')
TC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TC)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_conjunto_vsls as TCV  # noqa: E402 - reaproveita a VSL sintética
from plataforma import trocas as T  # noqa: E402


def fala(inicio, novo, diferenca='texto novo diferente', tipo='produto'):
    row = {'inicio_ms': inicio, 'fim_ms': inicio + 1000, 'novo': novo, 'tipo': tipo}
    return {'tipo': tipo, 'diferenca': diferenca, 'agora': row, 'aprovado': {**row, 'novo': 'aprovado'}}


def resultado(vsl, *falas, parada=None):
    return {'vsl': vsl, 'parada': parada, 'falas': list(falas), 'takes': [], 'igual': not falas and not parada}


class Ambiente:
    """Pasta do conjunto configurada pela variável, sem arquivo de configuração e com o código fixo."""

    def ambiente(self, root):
        env = {k: v for k, v in os.environ.items() if k not in (TC.ENV_PASTA, TC.ENV_PULAR, TC.ENV_OK)}
        env[TC.ENV_PASTA] = str(root)
        for patcher in (mock.patch.dict(os.environ, env, clear=True),
                        mock.patch.object(TC, 'CONFIG', root / 'nao-existe.json'),
                        mock.patch.object(TC, 'codigo', lambda: self.code)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.code = 'codigo-1'


class TravaTests(Ambiente, unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ('VSL A', 'VSL B'):
            (self.root / name).mkdir()
            (self.root / name / 'transcricao_bruta.json').write_text('{}')
        self.ambiente(self.root)
        self.runs = 0
        self.results = [resultado('VSL A'), resultado('VSL B')]

        def rodar(root):
            self.runs += 1
            return json.loads(json.dumps(self.results))
        patcher = mock.patch.object(TC, '_rodar', rodar)
        patcher.start()
        self.addCleanup(patcher.stop)

    def publicar(self, versao='1.0'):
        record = TC.exigir(versao)
        self.assertTrue(TC.promover(versao))
        return record

    def test_first_run_becomes_pending_base_and_only_promotion_publishes_it(self):
        self.results = [resultado('VSL A', fala(12000, 'Try Newbrand today.')), resultado('VSL B')]
        record = TC.exigir('1.0')
        self.assertEqual(record, {'iguais': 1, 'total': 2, 'diferencas_aceitas': 1, 'primeira_base': True})
        self.assertTrue((self.root / TC.PENDENTE).is_file())
        self.assertFalse((self.root / TC.BASE).exists())  # gerar_atualizacao sozinho para aqui
        self.assertTrue(TC.promover('1.0'))
        base = json.loads((self.root / TC.BASE).read_text())
        self.assertEqual(base['versao'], '1.0')
        self.assertEqual(len(base['vsls']['VSL A']), 1)
        self.assertEqual(base['vsls']['VSL B'], [])
        self.assertFalse((self.root / TC.PENDENTE).exists())

    def test_clean_set_passes(self):
        self.publicar()
        self.assertEqual(TC.exigir('1.1'), {'iguais': 2, 'total': 2, 'diferencas_aceitas': 0})

    def test_difference_already_published_passes(self):
        self.results = [resultado('VSL A', fala(12000, 'Try Newbrand today.')), resultado('VSL B')]
        self.publicar()
        self.results[0]['falas'][0]['agora']['inicio_ms'] = 12100  # dentro do meio segundo
        self.assertEqual(TC.exigir('1.1')['diferencas_aceitas'], 1)

    def test_new_difference_blocks(self):
        self.publicar()
        self.results = [resultado('VSL A'), resultado('VSL B', fala(5000, 'Grab six Newbrand.', 'fala trocada que não foi aprovada'))]
        with self.assertRaises(SystemExit) as stop:
            TC.exigir('1.1')
        self.assertIn('1 diferenças novas', str(stop.exception))
        self.assertFalse((self.root / TC.PENDENTE).exists())

    def test_other_wrong_text_on_known_difference_blocks(self):
        self.results = [resultado('VSL A', fala(12000, 'Try Newbrand today.')), resultado('VSL B')]
        self.publicar()
        self.results[0]['falas'][0]['agora']['novo'] = 'Try Oldbrand today.'
        with self.assertRaises(SystemExit):
            TC.exigir('1.1')

    def test_new_stop_to_ask_blocks(self):
        self.publicar()
        self.results[1]['parada'] = 'Há menções com grafia aproximada.'
        with self.assertRaises(SystemExit):
            TC.exigir('1.1')

    def test_error_blocks_even_on_first_run(self):
        self.results = [resultado('VSL A'), {'vsl': 'VSL B', 'erro': 'ValueError: x', 'igual': False}]
        with self.assertRaises(SystemExit) as stop:
            TC.exigir('1.0')
        self.assertIn('1 VSLs com erro', str(stop.exception))

    def test_improvement_passes_and_is_reported(self):
        self.results = [resultado('VSL A', fala(12000, 'Try Newbrand today.')), resultado('VSL B')]
        self.publicar()
        self.results = [resultado('VSL A'), resultado('VSL B')]
        with mock.patch('builtins.print') as shown:
            record = TC.exigir('1.1')
        self.assertEqual(record, {'iguais': 2, 'total': 2, 'diferencas_aceitas': 0, 'melhorias': 1})
        self.assertIn('Melhorou', ' '.join(str(c.args[0]) for c in shown.call_args_list if c.args))
        self.publicar('1.1')
        self.assertEqual(json.loads((self.root / TC.BASE).read_text())['vsls']['VSL A'], [])

    def test_vsl_added_enters_base_and_vsl_removed_is_only_noted(self):
        self.publicar()
        (self.root / 'VSL C').mkdir()
        self.results = [resultado('VSL A'), resultado('VSL C', fala(3000, 'Newbrand.'))]
        record = TC.exigir('1.1')
        self.assertEqual(record['diferencas_aceitas'], 1)
        TC.promover('1.1')
        self.assertEqual(sorted(json.loads((self.root / TC.BASE).read_text())['vsls']), ['VSL A', 'VSL C'])

    def test_not_configured_blocks(self):
        del os.environ[TC.ENV_PASTA]
        with self.assertRaises(SystemExit) as stop:
            TC.exigir('1.0')
        self.assertIn('RIPAGEM_CONJUNTO_VSLS', str(stop.exception))
        self.assertIn('conjunto_vsls.json', str(stop.exception))

    def test_config_file_is_used(self):
        del os.environ[TC.ENV_PASTA]
        config = self.root / 'conjunto_vsls.json'
        config.write_text(json.dumps({'pasta': str(self.root)}))
        with mock.patch.object(TC, 'CONFIG', config):
            self.assertEqual(TC.pasta(), self.root.resolve())
            config.write_text('{')
            with self.assertRaises(SystemExit):
                TC.pasta()

    def test_missing_folder_or_empty_set_blocks(self):
        os.environ[TC.ENV_PASTA] = str(self.root / 'disco desconectado')
        with self.assertRaises(SystemExit) as stop:
            TC.exigir('1.0')
        self.assertIn('Conecte o disco', str(stop.exception))
        empty = self.root / 'vazia'
        empty.mkdir()
        os.environ[TC.ENV_PASTA] = str(empty)
        with self.assertRaises(SystemExit) as stop:
            TC.exigir('1.0')
        self.assertIn('nenhuma VSL', str(stop.exception))
        self.assertEqual(self.runs, 0)

    def test_bypass_needs_reason_and_is_recorded(self):
        os.environ[TC.ENV_PULAR] = '   '
        with self.assertRaises(SystemExit):
            TC.exigir('1.0')
        os.environ[TC.ENV_PULAR] = 'correção urgente do login'
        del os.environ[TC.ENV_PASTA]  # nem precisa do disco
        self.assertEqual(TC.exigir('1.0'), {'pulado': True, 'motivo': 'correção urgente do login'})
        self.assertEqual(self.runs, 0)

    def test_nested_run_reuses_check_only_for_same_code(self):
        record = TC.exigir('1.0')
        os.environ[TC.ENV_OK] = 'codigo-1'
        self.assertEqual(TC.exigir('1.0'), record)
        self.assertEqual(self.runs, 1)
        self.code = 'codigo-2'  # o código mudou entre a trava e a atualização
        os.environ[TC.ENV_OK] = 'codigo-1'
        TC.exigir('1.0')
        self.assertEqual(self.runs, 2)

    def test_promotion_refuses_other_code_or_no_check(self):
        self.assertFalse(TC.promover('1.0'))
        TC.exigir('1.0')
        self.code = 'codigo-2'
        self.assertFalse(TC.promover('1.0'))
        self.assertFalse((self.root / TC.BASE).exists())


class CodigoTests(unittest.TestCase):
    def test_hash_follows_packaged_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = Path(tmp) / 'a.py'
            a.write_text('x = 1')
            with mock.patch.object(TC, 'arquivos', lambda: {'a.py': a}):
                first = TC.codigo()
                self.assertEqual(first, TC.codigo())
                a.write_text('x = 2')
                self.assertNotEqual(first, TC.codigo())

    def test_packaged_list_has_code_and_extras(self):
        files = TC.arquivos()
        for name in ('app.py', 'VERSION', 'plataforma/automatico.py', 'iniciar.py', 'requirements.txt', 'desktop_win.py'):
            self.assertIn(name, files)
        self.assertFalse(any('relatorio_conjunto' in name for name in files))


class IsolamentoTests(unittest.TestCase):
    def test_run_has_no_learned_data_and_no_team_database(self):
        seen = {}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def fake(cmd, cwd, env):
                seen.update(env)
                (root / TC.RELATORIO).write_text(json.dumps([resultado('VSL A')]))
                return subprocess.CompletedProcess(cmd, 0)
            with mock.patch.object(TC.subprocess, 'run', fake):
                self.assertEqual(TC._rodar(root)[0]['vsl'], 'VSL A')
        self.assertEqual(seen['RIPAGEM_SUPABASE_URL'], '')
        self.assertEqual(seen['RIPAGEM_SUPABASE_CHAVE_PUBLICA'], '')
        for name in ('RIPAGEM_APRENDIZADO', 'RIPAGEM_FICHAS'):
            self.assertIn('ripagem-trava-', seen[name])
            self.assertFalse(Path(seen[name]).exists())  # apagada ao fim

    def test_empty_team_config_never_reaches_network(self):
        from plataforma import equipe_auth, fichas
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {'RIPAGEM_SUPABASE_URL': '', 'RIPAGEM_SUPABASE_CHAVE_PUBLICA': '',
                                             'RIPAGEM_FICHAS': tmp}), \
                mock.patch.object(equipe_auth.requests, 'request') as request, \
                mock.patch.object(equipe_auth, 'put_sheet') as put:
            fichas.sync('Oldbrand', force=True)
        request.assert_not_called()
        put.assert_not_called()

    def test_missing_report_blocks(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(TC.subprocess, 'run', lambda cmd, cwd, env: subprocess.CompletedProcess(cmd, 1)):
            with self.assertRaises(SystemExit):
                TC._rodar(Path(tmp))


class GerarAtualizacaoTests(unittest.TestCase):
    """O ZIP e o latest.json só saem depois da trava, e o latest.json leva o resultado."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / 'distribuicao').mkdir()
        (self.root / 'distribuicao/modulos_motor.py').write_text('def ensure_mac_engine_has_modules():\n    return None\n')
        (self.root / 'VERSION').write_text('9.9.9\n')
        (self.root / 'CHANGELOG.md').write_text('## 9.9.9\nNotas.\n', encoding='utf-8')
        (self.root / 'app.py').write_text('x = 1\n')
        spec = importlib.util.spec_from_file_location('gerar_atualizacao', ROOT / 'distribuicao/gerar_atualizacao.py')
        self.GA = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.GA)
        self.GA.ROOT = self.root

    def test_blocked_gate_writes_nothing(self):
        with mock.patch.object(self.GA.TC, 'exigir', side_effect=SystemExit('Publicação bloqueada')), \
                mock.patch.object(self.GA.TC, 'arquivos', side_effect=AssertionError('leu antes da trava')):
            with self.assertRaises(SystemExit):
                self.GA.build()
        self.assertFalse((self.root / 'distribuicao/pacotes').exists())

    def test_latest_records_gate(self):
        for record in ({'iguais': 3, 'total': 3, 'diferencas_aceitas': 0}, {'pulado': True, 'motivo': 'urgente'}):
            with mock.patch.object(self.GA.TC, 'exigir', return_value=record), \
                    mock.patch.object(self.GA.TC, 'arquivos', return_value={'app.py': self.root / 'app.py'}), \
                    mock.patch('builtins.print'):
                dest = self.GA.build()
            latest = json.loads(dest.with_suffix('.latest.json').read_text(encoding='utf-8'))
            self.assertEqual(latest['conjunto'], record)
            self.assertEqual(latest['versao'], '9.9.9')
            self.assertEqual([p.name for p in dest.parent.iterdir() if 'relatorio' in p.name], [])


class ConjuntoRealTests(Ambiente, unittest.TestCase):
    """De ponta a ponta: a trava roda o qa/conjunto_vsls.py de verdade na VSL sintética."""
    setUpClass = classmethod(TCV.ConjuntoTests.setUpClass.__func__)
    tearDownClass = classmethod(TCV.ConjuntoTests.tearDownClass.__func__)

    def setUp(self):
        TCV.ConjuntoTests.setUp(self)
        self.ambiente(self.root)

    def test_gate_runs_real_comparator(self):
        # O editor reescreveu uma fala à mão: diferença permanente, aceita na primeira base.
        plan = T.load(self.case)
        T.save(self.case, [{'id': plan['itens'][1]['id'], 'novo': 'Try Newbrand today.'}])
        record = TC.exigir('1.0')
        self.assertEqual(record, {'iguais': 0, 'total': 1, 'diferencas_aceitas': 1, 'primeira_base': True})
        self.assertTrue((self.root / 'relatorio_conjunto.md').is_file())
        self.assertFalse((self.case / '_conferencia').exists())
        self.assertTrue(TC.promover('1.0'))
        # Mesma diferença na versão seguinte: passa.
        self.assertEqual(TC.exigir('1.1'), {'iguais': 0, 'total': 1, 'diferencas_aceitas': 1})
        # O app passa a trocar uma fala que não foi aprovada: bloqueia.
        file = self.case / 'gabarito.json'
        gabarito = json.loads(file.read_text())
        gabarito['falas'] = gabarito['falas'][1:]
        file.write_text(json.dumps(gabarito))
        with self.assertRaises(SystemExit) as stop:
            TC.exigir('1.1')
        self.assertIn('diferenças novas', str(stop.exception))


if __name__ == '__main__':
    unittest.main()
