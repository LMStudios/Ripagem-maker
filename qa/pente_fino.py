"""Pente fino do Ripagem Maker: varredura automática do que pode dar errado.

Uso:
    python qa/pente_fino.py            # só verificações estáticas (rápido, sem servidor)
    python qa/pente_fino.py --telas    # também abre cada tela no navegador e coleta erros

Verificações estáticas
  1. python-sintaxe     todo .py compila
  2. python-nomes       nomes indefinidos e erros de import (pyflakes, se instalado)
  3. js-sintaxe         todo .js do app passa em `node --check`
  4. html-scripts       todo <script src> das páginas existe e não está repetido
  5. rotas              todo endpoint chamado no JS existe em algum handler Python
  6. acoes-troca        toda ação da troca de potes chamada no JS existe em trocas_api.py
  7. ids-html           ids repetidos dentro de uma mesma página HTML
  8. ids-orfaos         ids buscados no JS (getElementById / $('#id')) que não existem em lugar nenhum
  9. segredos-em-jobs   chave de API passada como parâmetro de job (seria gravada em disco)
 10. dados-sem-escape   innerHTML montado com ${...} de dados do servidor sem esc() (aviso)
 12. motor-modulos      todo módulo importado pelo código existe no motor congelado do Mac (só no Mac)

Verificação dinâmica (--telas)
 11. telas              cada rota do painel e cada etapa do fluxo: erros de JS, console e respostas 5xx/404

Sai com código 1 se houver qualquer ERRO; AVISOS não falham.
"""
import argparse
import ast
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / 'plataforma' / 'static'
PAGES = [ROOT / 'index.html', STATIC / 'index.html', STATIC / 'entrar.html']
SKIP_DIRS = {'node_modules', '__pycache__', '.git', 'saidas', 'workspace', 'distribuicao', 'electron', 'mac_app', 'relatorios'}

findings = []


def report(level, check, where, message):
    findings.append({'nivel': level, 'verificacao': check, 'onde': where, 'mensagem': message})


def rel(path):
    try:
        return str(Path(path).relative_to(ROOT))
    except ValueError:
        return str(path)


def py_files():
    files = [ROOT / 'app.py']
    for p in (ROOT / 'plataforma').rglob('*.py'):
        if not SKIP_DIRS & set(p.parts):
            files.append(p)
    return files


def js_files():
    return sorted(p for p in STATIC.glob('*.js'))


def page_sources():
    """Fonte JS de cada página: scripts inline + arquivos incluídos."""
    out = {}
    for page in PAGES:
        if page.exists():
            out[page] = page.read_text(encoding='utf-8')
    return out


# ------------------------------------------------------------------ 1-2 python
def check_python():
    trees = {}
    for f in py_files():
        try:
            trees[f] = ast.parse(f.read_text(encoding='utf-8'), filename=str(f))
        except SyntaxError as e:
            report('ERRO', 'python-sintaxe', f'{rel(f)}:{e.lineno}', e.msg)
    try:
        import pyflakes  # noqa: F401
    except ImportError:
        report('INFO', 'python-nomes', '-', 'pyflakes não instalado; rode `pip install pyflakes` para checar nomes indefinidos.')
        return trees
    r = subprocess.run([sys.executable, '-m', 'pyflakes', *map(str, py_files())], capture_output=True, text=True)
    serious = re.compile(r"undefined name|undefined local|referenced before assignment|syntax error|invalid syntax|"
                         r"is not callable|import \* used|duplicate argument|'return' outside")
    for line in (r.stdout + r.stderr).splitlines():
        if serious.search(line):
            m = re.match(r'(.+?):(\d+):(?:\d+:)?\s*(.*)', line)
            if m:
                report('ERRO', 'python-nomes', f'{rel(m.group(1))}:{m.group(2)}', m.group(3))
    return trees


def py_literals(trees):
    lits = set()
    for tree in trees.values():
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith(('/', '^/')):
                value = node.value.lstrip('^')
                static = re.split(r'[\\(\[.*+?$]', value, maxsplit=1)[0]
                lits.add(value)
                lits.add(static)
    return lits


# ------------------------------------------------------------------ 3 js
def node_error(stderr):
    lines = stderr.strip().splitlines()
    where = next((l for l in lines if re.search(r':\d+$', l)), '')
    error = next((l for l in lines if re.match(r'\w*Error\b', l)), lines[-1] if lines else 'erro')
    return f"{error} ({where.rsplit('/', 1)[-1]})" if where else error


def check_js_syntax():
    if not shutil.which('node'):
        report('INFO', 'js-sintaxe', '-', 'node não encontrado; sintaxe JS não verificada.')
        return
    for f in js_files():
        r = subprocess.run(['node', '--check', str(f)], capture_output=True, text=True)
        if r.returncode:
            report('ERRO', 'js-sintaxe', rel(f), node_error(r.stderr))
    for page, html in page_sources().items():
        for i, block in enumerate(re.findall(r'<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>', html, re.S)):
            if not block.strip():
                continue
            tmp = ROOT / 'qa' / f'.inline_{page.stem}_{i}.js'
            tmp.write_text(block, encoding='utf-8')
            try:
                r = subprocess.run(['node', '--check', str(tmp)], capture_output=True, text=True)
                if r.returncode:
                    report('ERRO', 'js-sintaxe', f'{rel(page)} (script inline {i + 1})', node_error(r.stderr))
            finally:
                tmp.unlink(missing_ok=True)


# ------------------------------------------------------------------ 4 html scripts
def check_html_scripts():
    for page, html in page_sources().items():
        seen = set()
        for src in re.findall(r'<script[^>]+src="([^"]+)"', html):
            name = src.split('?')[0]
            if name in seen:
                report('ERRO', 'html-scripts', rel(page), f'script incluído duas vezes: {name}')
            seen.add(name)
            if name.startswith('/static/') and not (STATIC / name[len('/static/'):]).exists():
                report('ERRO', 'html-scripts', rel(page), f'script não existe: {name}')
        for href in re.findall(r'<link[^>]+href="(/static/[^"?]+)', html):
            if not (STATIC / href[len('/static/'):]).exists():
                report('ERRO', 'html-scripts', rel(page), f'arquivo não existe: {href}')


# ------------------------------------------------------------------ 5-6 rotas
ENDPOINT = re.compile(r"""['"`](/(?:api|fatiador|ferramentas|files|ml|static)/[^'"`\s]*)""")


def js_sources():
    out = {f: f.read_text(encoding='utf-8') for f in js_files()}
    for page, html in page_sources().items():
        out[page] = html
    return out


def check_routes(lits):
    # prefixos genéricos ('/api/', '/fatiador/') casariam com qualquer coisa: só valem prefixos com 2+ níveis
    prefixes = {l for l in lits if l.endswith('/') and l.count('/') >= 3}
    for f, src in js_sources().items():
        for m in ENDPOINT.finditer(src):
            raw = m.group(1)
            static = re.split(r'\$\{|\?|#', raw, maxsplit=1)[0]
            if raw.startswith('/static/'):
                name = static[len('/static/'):]
                if name and not name.endswith('/') and not (STATIC / name).exists():
                    report('ERRO', 'rotas', f'{rel(f)}:{src[:m.start()].count(chr(10)) + 1}', f'arquivo estático não existe: {static}')
                continue
            dynamic = static != raw or static.endswith('/')
            ok = static in lits or any(static.startswith(p) for p in prefixes) or \
                (dynamic and static.count('/') >= 3 and any(l.startswith(static) for l in lits))
            if not ok:
                report('ERRO', 'rotas', f'{rel(f)}:{src[:m.start()].count(chr(10)) + 1}', f'endpoint sem handler no servidor: {raw}')


SWAP_CALL = re.compile(r"""\b(?:U|SwapUX|UX|S|window\.SwapUX)\.call\(\s*['"]([a-z0-9-]+)['"]""")


def check_swap_actions(trees):
    api = ROOT / 'plataforma' / 'trocas_api.py'
    if api not in trees:
        return
    known = {n.value for n in ast.walk(trees[api]) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    known |= {k.rsplit('/', 1)[-1] for k in known if k.startswith('/fatiador/trocas/')}
    prefixes = {k.rsplit('/', 1)[-1] for k in known if k.startswith('/fatiador/trocas/') and k.endswith('-')}
    for f, src in js_sources().items():
        for m in SWAP_CALL.finditer(src):
            if m.group(1) not in known and not any(m.group(1).startswith(p) for p in prefixes):
                report('ERRO', 'acoes-troca', f'{rel(f)}:{src[:m.start()].count(chr(10)) + 1}', f'ação "{m.group(1)}" não existe em trocas_api.py')


# ------------------------------------------------------------------ 7-8 ids
def strip_scripts(html):
    return re.sub(r'<script\b.*?</script>', '', html, flags=re.S)


def check_ids():
    defined = set()
    for page, html in page_sources().items():
        markup = strip_scripts(html)
        ids = re.findall(r'\bid="([^"$]+)"', markup)
        dup = sorted({i for i in ids if ids.count(i) > 1})
        for i in dup:
            report('ERRO', 'ids-html', rel(page), f'id repetido na página: #{i}')
        defined |= set(ids)
    sources = js_sources()
    for src in sources.values():
        defined |= set(re.findall(r'\bid=\\?"([A-Za-z][\w-]*)', src))
        defined |= set(re.findall(r"\bid=\\?'([A-Za-z][\w-]*)", src))
        defined |= set(re.findall(r"\.id\s*=\s*['\"]([\w-]+)['\"]", src))
        defined |= set(re.findall(r"""id:\s*['"]([\w-]+)['"]""", src))
        defined |= set(re.findall(r"""setAttribute\(\s*['"]id['"]\s*,\s*['"]([\w-]+)""", src))
    # ids montados em tempo de execução: id="d-${k}", 'wizard-slot-' + n, ${prefix}-a-motor
    patterns = []
    for src in sources.values():
        for tpl in re.findall(r"""\bid=\\?["']([^"'<>\s]*\$\{[^"'<>]*)["']""", src):
            parts = re.split(r'\$\{[^}]*\}', tpl)
            if len(''.join(parts)) < 2:
                continue  # id="${x}" casaria com qualquer nome
            patterns.append(re.compile('^' + '.+'.join(map(re.escape, parts)) + '$'))
        for head in re.findall(r"""['"`]([A-Za-z][\w-]*-)['"`]\s*\+""", src):
            patterns.append(re.compile('^' + re.escape(head) + '.+$'))
    lookup = re.compile(r"""(?:getElementById\(\s*['"]([\w-]+)['"]|\$\(\s*['"]#([\w-]+)['"\s.:\[>]|querySelector(?:All)?\(\s*['"]#([\w-]+)['"\s.:\[>])""")
    for f, src in sources.items():
        for m in lookup.finditer(src):
            name = next(g for g in m.groups() if g)
            if name not in defined and not any(p.match(name) for p in patterns):
                report('AVISO', 'ids-orfaos', f'{rel(f)}:{src[:m.start()].count(chr(10)) + 1}', f'#{name} é buscado mas não é criado em lugar nenhum')


# ------------------------------------------------------------------ 9 segredos
SECRET_PARAM = re.compile(r'M\.submit\([^\n]*\b(key|chave|api_key|token|senha)\s*=', re.I)


def check_secrets():
    for f in py_files():
        for n, line in enumerate(f.read_text(encoding='utf-8').splitlines(), 1):
            m = SECRET_PARAM.search(line)
            if m and 'dedupe_key' not in line[m.start(1) - 7:m.end(1)]:
                report('ERRO', 'segredos-em-jobs', f'{rel(f)}:{n}', f'parâmetro "{m.group(1)}" vai para os jobs salvos em disco; capture o segredo numa função.')


# ------------------------------------------------------------------ 10 escape
def check_escape():
    risky = re.compile(r"""\$\{\s*\(?((?:[a-zA-Z_][\w]*\.)+(?:nome|name|texto|text|title|titulo|erro|error|mensagem|message|motivo|arquivo|caminho|speaker|produto|original|novo))\)?\s*\}""")
    for f, src in js_sources().items():
        for m in risky.finditer(src):
            line = src[:m.start()].count('\n') + 1
            text = src.splitlines()[line - 1]
            if 'innerHTML' not in text and re.search(r'toast\(|textContent|setRequestHeader|console\.|Error\(', text):
                continue  # vira texto puro, não HTML
            report('AVISO', 'dados-sem-escape', f'{rel(f)}:{line}', f'${{{m.group(1)}}} entra no HTML sem esc(); texto com < ou & quebra a tela')


# ------------------------------------------------------------------ 11 telas
def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


DEMO = '_QA_PenteFino'


def demo_project():
    """Projeto de exemplo (vídeo de 8 s, duas frases e forma ativa) para abrir todas as etapas do fluxo."""
    sys.path.insert(0, str(ROOT))
    from plataforma import armazenamento as S, ml_core as M, trocas as T
    out = S.current('fatiador') / DEMO
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    subprocess.run([M.FFMPEG, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=blue:s=160x90:r=25:d=8', '-f', 'lavfi', '-i',
                    'sine=frequency=220:duration=8', '-c:v', 'libx264', '-c:a', 'aac', '-shortest', str(out / '_fonte.mp4')], check=True)
    script = [('Oldbrand works.', 'A', 1000), ('Wear this patch while you sleep.', 'A', 3000), ('Try Oldbrand <today> & save.', 'B', 5000)]
    words = []
    for text, speaker, start in script:
        for i, w in enumerate(text.split()):
            words.append({'text': w, 'start': start + i * 250, 'end': start + i * 250 + 200, 'speaker': speaker})
    (out / 'transcricao_bruta.json').write_text(json.dumps({'words': words, 'utterances': [
        {'speaker': 'A', 'start': 0, 'end': 4500}, {'speaker': 'B', 'start': 4800, 'end': 7500}]}))
    phrases = [{'n': 1, 'start': 1000, 'end': 1450, 'text': 'Oldbrand works.', 'novo': 'Newbrand works.', 'speaker': 'A'},
               {'n': 2, 'start': 5000, 'end': 6450, 'text': 'Try Oldbrand <today> & save.', 'novo': 'Try Newbrand <today> & save.', 'speaker': 'B'}]
    (out / 'resumo.json').write_text(json.dumps({'speakers': ['A', 'B'], 'falas': []}))
    (out / 'frases_QA.json').write_text(json.dumps({'produto': 'Oldbrand', 'produto_novo': 'Newbrand', 'frases': phrases}))
    T.build(out, 'Oldbrand', form_config={'ativo': True, 'origem': 'patch', 'destino': 'capsule'})
    return out


def check_screens():
    if not shutil.which('node'):
        report('INFO', 'telas', '-', 'node não encontrado; telas não verificadas.')
        return
    try:
        demo = demo_project()
    except Exception as e:  # noqa: BLE001
        demo = None
        report('AVISO', 'telas', 'projeto de exemplo', f'não foi possível criar: {e}')
    try:
        _check_screens(demo)
    finally:
        if demo and demo.exists():
            shutil.rmtree(demo, ignore_errors=True)


def _check_screens(demo):
    port = free_port()
    env = dict(os.environ, PORT=str(port), DRSTUDIO_EMBED='1')
    server = subprocess.Popen([sys.executable, str(ROOT / 'app.py')], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        for _ in range(60):
            try:
                socket.create_connection(('127.0.0.1', port), timeout=0.5).close()
                break
            except OSError:
                time.sleep(0.25)
        else:
            report('ERRO', 'telas', 'app.py', 'servidor não subiu em 15 s')
            return
        r = subprocess.run(['node', str(ROOT / 'qa' / 'telas.cjs'), f'http://127.0.0.1:{port}', demo.name if demo else ''], capture_output=True, text=True, timeout=600)
        try:
            data = json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            report('ERRO', 'telas', 'qa/telas.cjs', (r.stderr or r.stdout).strip()[-500:] or 'sem saída')
            return
        for item in data:
            report(item['nivel'], 'telas', item['tela'], item['mensagem'])
    finally:
        server.terminate()
        try:
            _, err = server.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            _, err = server.communicate()
        for line in (err or '').splitlines():
            if 'Traceback' in line:
                report('ERRO', 'telas', 'servidor', 'exceção no servidor durante a navegação (veja o log)')
                break


def check_engine_modules():
    import importlib.util
    spec = importlib.util.spec_from_file_location('modulos_motor', ROOT / 'distribuicao/modulos_motor.py')
    mm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mm)
    try:
        missing = mm.missing_in_mac_engine()
    except Exception as e:  # noqa: BLE001
        report('AVISO', 'motor-modulos', 'electron/engine', f'não foi possível consultar o motor: {e}')
        return
    if missing is None:
        report('INFO', 'motor-modulos', '-', 'sem motor do Mac congelado nesta máquina; verificação pulada.')
        return
    for name, error, files in missing:
        report('ERRO', 'motor-modulos', ', '.join(files), f'o motor do Mac não importa {name} ({error}); a atualização online quebraria no Mac')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--telas', action='store_true', help='abre as telas no navegador (Playwright) e coleta erros')
    parser.add_argument('--json', action='store_true', help='saída em JSON')
    args = parser.parse_args(argv)
    findings.clear()
    trees = check_python()
    check_js_syntax()
    check_html_scripts()
    check_routes(py_literals(trees))
    check_swap_actions(trees)
    check_ids()
    check_secrets()
    check_escape()
    check_engine_modules()
    if args.telas:
        check_screens()
    if args.json:
        print(json.dumps(findings, ensure_ascii=False, indent=1))
    else:
        order = {'ERRO': 0, 'AVISO': 1, 'INFO': 2}
        for f in sorted(findings, key=lambda f: (order[f['nivel']], f['verificacao'], f['onde'])):
            print(f"[{f['nivel']}] {f['verificacao']:<18} {f['onde']}  {f['mensagem']}")
        counts = {k: sum(f['nivel'] == k for f in findings) for k in order}
        print(f"\nPente fino: {counts['ERRO']} erro(s), {counts['AVISO']} aviso(s), {counts['INFO']} informação(ões).")
    return 1 if any(f['nivel'] == 'ERRO' for f in findings) else 0


if __name__ == '__main__':
    sys.exit(main())
