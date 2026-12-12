"""Encontra (e opcionalmente remove) seletores CSS cujas classes/IDs não aparecem em nenhum HTML/JS/Python.

Uso: python3 tests/visual/css_morto.py . [--apply]  (confira as telas com capturar.cjs depois de aplicar)
Conservador: um nome é considerado vivo se aparece literalmente no código, ou se um prefixo dele
(até um hífen) aparece seguido de concatenação ('x-'+ , "x-"+ , `x-${ ).
"""
import re, sys
from pathlib import Path

repo = Path(sys.argv[1]); apply = '--apply' in sys.argv
static = repo / 'plataforma/static'
corpus = '\n'.join(p.read_text(encoding='utf-8', errors='ignore') for p in
                   [*repo.glob('*.html'), *static.glob('*.html'), *static.glob('*.js'), *repo.glob('plataforma/*.py'), repo / 'app.py', *repo.glob('electron/*.html'), *repo.glob('electron/*.cjs')])
words = set(re.findall(r'[A-Za-z_][\w-]*', corpus))
cache = {}

def alive_name(name):
    if name in cache: return cache[name]
    ok = name in words
    if not ok:
        parts = name.split('-')
        for i in range(1, len(parts)):
            prefix = '-'.join(parts[:i]) + '-'
            if re.search(re.escape(prefix) + r"""(['"]\s*\+|\$\{)""", corpus):
                ok = True; break
    cache[name] = ok
    return ok

def selector_alive(sel):
    s = re.sub(r':not\((?:[^()]|\([^()]*\))*\)', '', sel)  # :not(.x) com x inexistente ainda casa
    s = re.sub(r'\[[^\]]*\]', '', s)            # atributos
    s = re.sub(r'::?[\w-]+(\([^)]*\))?', lambda m: ' ' + (m.group(1) or ''), s)  # pseudo (mantém argumentos de :not/:has)
    names = re.findall(r'[.#]([A-Za-z_][\w-]*)', s)
    return all(alive_name(n) for n in names)

def split_selectors(text):
    out, depth, cur = [], 0, ''
    for ch in text:
        if ch in '([': depth += 1
        elif ch in ')]': depth -= 1
        if ch == ',' and depth == 0: out.append(cur); cur = ''
        else: cur += ch
    out.append(cur); return out

def process(css, report):
    """Percorre o texto preservando comentários e formatação; devolve o CSS sem seletores mortos."""
    out, i, n = [], 0, len(css)
    while i < n:
        if css.startswith('/*', i):
            j = css.index('*/', i) + 2; out.append(css[i:j]); i = j; continue
        if css[i].isspace(): out.append(css[i]); i += 1; continue
        # lê o prelúdio até { ou ;
        j = i
        while j < n and css[j] not in '{;':
            if css.startswith('/*', j): j = css.index('*/', j) + 2
            elif css[j] in '"\'':
                q = css[j]; j += 1
                while css[j] != q: j += 2 if css[j] == '\\' else 1
                j += 1
            else: j += 1
        if j >= n: out.append(css[i:]); break
        prelude = css[i:j]
        if css[j] == ';': out.append(css[i:j + 1]); i = j + 1; continue
        # bloco balanceado
        depth, k = 0, j
        while k < n:
            if css.startswith('/*', k): k = css.index('*/', k) + 2; continue
            if css[k] in '"\'':
                q = css[k]; k += 1
                while css[k] != q: k += 2 if css[k] == '\\' else 1
                k += 1; continue
            if css[k] == '{': depth += 1
            elif css[k] == '}':
                depth -= 1
                if depth == 0: break
            k += 1
        body = css[j + 1:k]
        p = prelude.strip()
        if p.startswith('@'):
            if re.match(r'@(media|supports|layer|container)', p):
                inner = process(body, report)
                if inner.strip(): out.append(prelude + '{' + inner + '}')
                else: report.append(('@vazio', p))
            else: out.append(css[i:k + 1])
        else:
            sels = split_selectors(prelude)
            keep = [s for s in sels if selector_alive(s)]
            for s in sels:
                if s not in keep: report.append(('morto', s.strip()))
            if keep:
                if len(keep) == len(sels): out.append(css[i:k + 1])
                else: out.append(','.join(keep).rstrip() + '{' + body + '}')
        i = k + 1
    return ''.join(out)

total = 0
for f in sorted(static.glob('*.css')):
    css = f.read_text(encoding='utf-8'); report = []
    new = process(css, report)
    total += len(report)
    print(f'{f.name}: {len(report)} seletores mortos, {len(css) - len(new)} bytes')
    for kind, s in report[:6]: print('    ', kind, s[:110])
    if apply and new != css: f.write_text(new, encoding='utf-8')
print('total', total)
