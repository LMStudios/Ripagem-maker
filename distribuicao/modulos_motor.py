"""Módulos Python que o código do app importa e que o motor empacotado precisa ter.

O motor do Mac é congelado pelo PyInstaller a partir de electron/scripts/engine_entry.py. O app.py e a
pasta plataforma/ rodam por fora (runpy), então o PyInstaller não vê os imports deles. As atualizações
online trocam esse código sem refazer o motor. Um import novo de um módulo que o motor não traz
quebra só no Mac instalado (caso real: `filecmp` em "Preparar áudio e espaço na timeline", 9 falhas
seguidas em 01/12/2026).

Uso:
    python distribuicao/modulos_motor.py            # confere o motor do Mac desta pasta
    python distribuicao/modulos_motor.py --lista    # só lista os módulos exigidos
"""
import ast
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAC_ENGINE = ROOT / 'electron/engine/bin/ripagem-engine/ripagem-engine'
IMPORT_ERRORS = {'ImportError', 'ModuleNotFoundError', 'Exception', 'BaseException'}
# Opcionais cujo import fica fora de um try, mas que só rodam depois de um teste protegido.
OPTIONAL = {
    'mlx_whisper': 'asr_worker.run_mlx só roda quando o import em try no main deu certo; senão usa faster_whisper',
}


def code_files():
    return [ROOT / 'app.py', *sorted((ROOT / 'plataforma').glob('*.py'))]


def _guarded(node, parents):
    """O import está num try que trata ImportError (módulo opcional, com alternativa)?"""
    child = node
    while child in parents:
        parent = parents[child]
        if isinstance(parent, ast.Try) and child in parent.body:
            for handler in parent.handlers:
                names = [handler.type] if not isinstance(handler.type, ast.Tuple) else list(handler.type.elts)
                if handler.type is None or any(isinstance(n, ast.Name) and n.id in IMPORT_ERRORS for n in names):
                    return True
        child = parent
    return False


def required(files=None):
    """{módulo: [arquivos]} dos imports não opcionais de bibliotecas (padrão ou de terceiros)."""
    files = files or code_files()
    local = {p.stem for p in (ROOT / 'plataforma').glob('*.py')} | {'plataforma', 'app'}
    found = {}
    for f in files:
        tree = ast.parse(f.read_text(encoding='utf-8'))
        parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            if _guarded(node, parents):
                continue
            for name in names:
                if name.split('.')[0] not in local and name.split('.')[0] not in OPTIONAL:
                    found.setdefault(name, set()).add(f.name)
    return {k: sorted(v) for k, v in sorted(found.items())}


PROBE = '''import importlib, json, sys
missing = []
for name in json.loads(sys.argv[1]):
    try:
        importlib.import_module(name)
    except Exception as e:
        missing.append([name, type(e).__name__])
print("RESULTADO " + json.dumps(missing))
'''


def missing_in_mac_engine(engine=MAC_ENGINE, modules=None):
    """[(módulo, erro, arquivos)] que o motor congelado não consegue importar. None se não há motor para testar."""
    if sys.platform != 'darwin' or not Path(engine).is_file():
        return None
    modules = modules if modules is not None else required()
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / 'sonda_modulos.py'
        probe.write_text(PROBE, encoding='utf-8')
        done = subprocess.run([str(engine), str(probe), json.dumps(sorted(modules))], capture_output=True, text=True, timeout=300)
    line = next((l for l in done.stdout.splitlines() if l.startswith('RESULTADO ')), None)
    if line is None:
        raise RuntimeError('O motor não respondeu à sonda: ' + (done.stderr or done.stdout)[-400:])
    return [(name, error, modules.get(name, [])) for name, error in json.loads(line[len('RESULTADO '):])]


def hidden_imports(modules=None):
    """Argumentos --hidden-import para o PyInstaller incluir o que o código usa."""
    modules = modules if modules is not None else required()
    args = []
    for name in modules:
        args += ['--hidden-import', name]
    return args


def ensure_mac_engine_has_modules():
    """Para a geração da atualização se algum módulo exigido faltar no motor do Mac."""
    missing = missing_in_mac_engine()
    if missing:
        detail = '; '.join(f'{name} ({error}, usado em {", ".join(files)})' for name, error, files in missing)
        raise SystemExit('O motor do Mac não tem módulos que o código importa: ' + detail +
                         '. Troque o import por algo que o motor já tem, torne-o opcional (try/except ImportError) '
                         'ou gere um instalador novo com o motor recongelado.')
    return missing


if __name__ == '__main__':
    mods = required()
    if '--lista' in sys.argv:
        print(json.dumps(mods, ensure_ascii=False, indent=1))
        raise SystemExit(0)
    result = missing_in_mac_engine(modules=mods)
    if result is None:
        print('Sem motor do Mac para testar (só roda no Mac, com electron/engine congelado).')
    elif result:
        for name, error, files in result:
            print(f'FALTA {name}: {error} (usado em {", ".join(files)})')
        raise SystemExit(1)
    else:
        print(f'Motor do Mac tem os {len(mods)} módulos que o código importa.')
