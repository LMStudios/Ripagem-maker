"""Conjunto de VSLs de teste: roda o app de novo em VSLs já aprovadas e compara com o que foi aprovado.

Uso:
    python qa/conjunto_vsls.py "<pasta do conjunto>"            # falas e takes
    python qa/conjunto_vsls.py "<pasta do conjunto>" --so-falas # só falas (mais rápido)

A pasta do conjunto tem uma subpasta por VSL: a cópia da pasta do projeto aprovado (a pasta do trabalho em
Saídas, com transcricao_bruta.json, _fonte.* e trocas/). Nada nela é alterado; o app trabalha numa cópia em
<VSL>/_conferencia/, apagada ao fim de cada VSL.

Na primeira vez, o que foi aprovado é guardado em <VSL>/gabarito.json. As próximas rodadas comparam com esse
gabarito. Para trocar o gabarito, apague o arquivo.

O que é comparado
  falas   quais trechos o app escolhe trocar e o texto novo de cada um (produto, preço/kit e modo de uso),
          rodando a busca das frases e a etapa de textos da ripagem automática a partir da transcrição.
  takes   os momentos da VSL que o app cobre com takes (menções que recebem imagem do produto).

Não gera voz nem chama o Gemini (não gasta créditos): a rodada para logo depois da etapa de textos, que é toda
local. A única rede é a ficha do produto da equipe, como na ripagem normal (sem conta ou rede, vale a local).
A leitura visual aprovada (produto antigo na imagem) é reaproveitada.

A publicação roda este conjunto isolado (distribuicao/trava_conjunto.py) e bloqueia versão pior que a anterior.

Sai com código 1 se alguma VSL tiver diferença ou erro.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import sys
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

WORK = '_conferencia'
GABARITO = 'gabarito.json'
TOLERANCE_MS = 500
TEXT_FILES = {'.json', '.txt', '.srt', '.xml', '.md'}
CATEGORIES = {'produto': 'produto', 'produto_e_preco': 'preço/kit', 'preco_kit': 'preço/kit', 'forma': 'modo de uso'}


# ------------------------------------------------------------------ cópia de trabalho
def _link_or_copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() in TEXT_FILES:
        shutil.copy2(src, dst)  # o app regrava JSON: nunca compartilhar com o aprovado
        return
    try:
        os.link(src, dst)  # mídia nunca é regravada no lugar; o vínculo não ocupa espaço
    except OSError:
        shutil.copy2(src, dst)


def copy_project(case, target, keep=None):
    """Cópia do projeto aprovado. `keep(rel)` escolhe os arquivos; sem ele, copia tudo (menos _conferencia)."""
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    for src in case.rglob('*'):
        rel = src.relative_to(case)
        if rel.parts[0] == WORK or rel.name == GABARITO or not src.is_file():
            continue
        if keep and not keep(rel):
            continue
        _link_or_copy(src, target / rel)
    return target


INPUTS = ('transcricao_bruta.json', 'resumo.json', 'otimizacao.json', 'trocas/automatico.json', 'trocas/forma_video.json')


def is_input(rel):
    text = rel.as_posix()
    return (rel.parts[0].startswith('_fonte.') or text in INPUTS
            or text.startswith('trocas/visuais/deteccao/'))


# ------------------------------------------------------------------ leitura do que foi decidido
def _norm(text):
    text = unicodedata.normalize('NFC', str(text or '')).casefold()
    return ' '.join(re.sub(r'[^\w$€£%.,/]+', ' ', text).split())


def category(row):
    if row.get('forma_detectada') or row.get('origem') == 'forma':
        return 'modo de uso'
    return CATEGORIES.get(row.get('origem'), row.get('origem') or 'produto')


def falas(out, *, chosen):
    """Falas a trocar: as aprovadas (gabarito) ou as que a ripagem automática escolhe (nova rodada)."""
    from plataforma import trocas as T
    plan = T.load(out)
    if chosen == 'aprovadas':
        rows = [r for r in plan['itens'] if r.get('aprovado')]
    else:
        from plataforma import automatico as A
        rows = A.candidates(plan)
    return sorted(({'inicio_ms': r['inicio_ms'], 'fim_ms': r['fim_ms'], 'speaker': r.get('speaker'),
                    'original': r.get('original', ''), 'novo': r.get('novo', ''), 'tipo': category(r)} for r in rows),
                  key=lambda r: (r['inicio_ms'], r['fim_ms']))


def takes(out, state=None):
    """Momentos da VSL original (ms) que recebem takes."""
    from plataforma import visuais as VIS
    state = state or VIS.load(out)
    if state.get('sem_takes'):
        return []
    rows = VIS.covered_mentions(out, state)
    merged = []
    for row in sorted(rows, key=lambda r: r['start']):
        if merged and row['start'] <= merged[-1]['fim_ms']:
            merged[-1]['fim_ms'] = max(merged[-1]['fim_ms'], row['end'])
            merged[-1]['texto'] += ' · ' + str(row.get('text') or '')
        else:
            merged.append({'inicio_ms': row['start'], 'fim_ms': row['end'], 'texto': str(row.get('text') or '')})
    return merged


def snapshot(case, work, with_takes):
    """Gabarito: o que foi aprovado, lido numa cópia (a pasta aprovada não é tocada)."""
    copy = copy_project(case, work / 'aprovado')
    result = {'criado_em': datetime.datetime.now().isoformat(timespec='seconds'), 'versao_app': version(),
              'falas': falas(copy, chosen='aprovadas')}
    if with_takes:
        try:
            result['takes'] = takes(copy)
        except Exception as error:  # noqa: BLE001 - projeto sem takes: compara só as falas
            result['takes_erro'] = str(error)
    return result


# ------------------------------------------------------------------ nova rodada
class StopBeforeVoices:
    """Job que para a ripagem automática logo depois da etapa de textos (nenhuma voz é gerada)."""

    def __new__(cls):
        from plataforma import ml_core as M

        class Job(M.Job):
            def __setattr__(self, name, value):
                super().__setattr__(name, value)
                if name == 'step' and value == 'Falas identificadas':
                    object.__setattr__(self, 'cancel', True)

        return Job('conjunto_vsls', 'Conjunto de VSLs', None)


def rerun(case, work, with_takes):
    import app
    from plataforma import automatico as A, trocas as T, visuais as VIS
    out = copy_project(case, work / 'nova', keep=is_input)
    phrases = max(case.glob('frases_*.json'), key=lambda f: f.stat().st_mtime, default=None)
    if not phrases:
        raise ValueError('O projeto aprovado não tem a busca do produto (frases_*.json).')
    meta = json.loads(phrases.read_text(encoding='utf-8'))
    raw = json.loads((out / 'transcricao_bruta.json').read_text(encoding='utf-8'))
    app.write_phrases(out, raw, meta['produto'], meta.get('produto_aliases') or '', meta.get('produto_novo') or '', False, 0)
    state = A.load(out)
    if not state:
        raise ValueError('O projeto aprovado não foi feito pela ripagem automática (falta trocas/automatico.json).')
    state = {'config': state['config'], 'produto': state.get('produto') or meta['produto'], 'estado': 'executando',
             'fase': 'textos', 'mensagem': '', 'textos': False}
    T.write(A.path(out), state)
    from plataforma import ml_core as M
    try:
        result = A.run(StopBeforeVoices(), out)
    except M.Cancelled:
        result = None  # parou antes das vozes, como pedido
    data = {'parada': result.get('pendencia') if isinstance(result, dict) else None}
    data['falas'] = falas(out, chosen='nova') if T.plan_path(out).exists() else []
    if with_takes and T.plan_path(out).exists():
        try:
            approved = VIS.load(case)
            plan = T.load(out)
            chosen = {(r['inicio_ms'], r['fim_ms']) for r in data['falas']}
            changes = [{'id': r['id'], 'aprovado': (r['inicio_ms'], r['fim_ms']) in chosen} for r in plan['itens']
                       if bool(r.get('aprovado')) != ((r['inicio_ms'], r['fim_ms']) in chosen)]
            if changes:
                T.save(out, changes)
            visual = VIS.load(out)
            visual.update({k: approved[k] for k in ('root', 'modo_takes', 'ajustar_janela', 'cobrir_falas', 'mapa_meses',
                                                     'nomes_livres', 'sem_takes', 'max_clip_s') if k in approved})
            VIS.write(out, visual)
            data['takes'] = [] if visual.get('sem_takes') else takes(out, VIS.detect(out))
        except Exception as error:  # noqa: BLE001
            data['takes_erro'] = str(error)
    return data


# ------------------------------------------------------------------ comparação
def _overlap(a, b):
    return min(a['fim_ms'], b['fim_ms']) - max(a['inicio_ms'], b['inicio_ms'])


def _pair(old, new):
    pairs, left = [], list(new)
    for row in old:
        match = max(left, key=lambda r: _overlap(row, r), default=None)
        if match is not None and _overlap(row, match) > 0:
            left.remove(match)
            pairs.append((row, match))
        else:
            pairs.append((row, None))
    return pairs + [(None, row) for row in left]


def compare_falas(old, new):
    out = []
    for a, b in _pair(old, new):
        if b is None:
            out.append({'tipo': a['tipo'], 'diferenca': 'fala aprovada que o app não trocou', 'aprovado': a})
        elif a is None:
            out.append({'tipo': b['tipo'], 'diferenca': 'fala trocada que não foi aprovada', 'agora': b})
        elif _norm(a['novo']) != _norm(b['novo']):
            out.append({'tipo': a['tipo'], 'diferenca': 'texto novo diferente', 'aprovado': a, 'agora': b})
        elif abs(a['inicio_ms'] - b['inicio_ms']) > TOLERANCE_MS or abs(a['fim_ms'] - b['fim_ms']) > TOLERANCE_MS:
            out.append({'tipo': a['tipo'], 'diferenca': 'trecho com outro início ou fim', 'aprovado': a, 'agora': b})
    return out


def compare_takes(old, new):
    out = []
    for a, b in _pair(old, new):
        if b is None:
            out.append({'diferenca': 'momento aprovado sem take', 'aprovado': a})
        elif a is None:
            out.append({'diferenca': 'take num momento que não foi aprovado', 'agora': b})
        elif abs(a['inicio_ms'] - b['inicio_ms']) > TOLERANCE_MS or abs(a['fim_ms'] - b['fim_ms']) > TOLERANCE_MS:
            out.append({'diferenca': 'take com outro início ou fim', 'aprovado': a, 'agora': b})
    return out


def check_case(case, with_takes=True):
    work = case / WORK
    work.mkdir(exist_ok=True)
    file = case / GABARITO
    if file.exists():
        gabarito = json.loads(file.read_text(encoding='utf-8'))
    else:
        gabarito = snapshot(case, work, with_takes)
        file.write_text(json.dumps(gabarito, ensure_ascii=False, indent=2), encoding='utf-8')
    started = time.time()
    now = rerun(case, work, with_takes)
    result = {'vsl': case.name, 'gabarito_de': gabarito.get('criado_em'), 'parada': now.get('parada'),
              'falas_aprovadas': len(gabarito['falas']), 'falas_agora': len(now['falas']),
              'falas': compare_falas(gabarito['falas'], now['falas']), 'segundos': round(time.time() - started, 1)}
    if with_takes:
        if 'takes' in gabarito and 'takes' in now:
            result['takes'] = compare_takes(gabarito['takes'], now['takes'])
            result['takes_aprovados'] = len(gabarito['takes'])
        else:
            result['takes_nao_conferidos'] = gabarito.get('takes_erro') or now.get('takes_erro') or 'sem dados de takes'
    result['igual'] = not result['falas'] and not result.get('takes') and not result['parada']
    return result


# ------------------------------------------------------------------ relatório
def version():
    try:
        return (ROOT / 'VERSION').read_text().strip()
    except OSError:
        return '?'


def ts(ms):
    s = int(ms) // 1000
    return f'{s // 60:02d}:{s % 60:02d}'


def render(results):
    lines = [f'# Conjunto de VSLs · versão {version()} · {datetime.datetime.now():%d/%m/%Y %H:%M}', '']
    same = sum(r.get('igual', False) for r in results)
    lines += [f'{same} de {len(results)} VSLs iguais ao aprovado.', '']
    for r in results:
        if 'erro' in r:
            lines += [f'## {r["vsl"]} · ERRO', '', r['erro'], '']
            continue
        lines += [f'## {r["vsl"]} · {"IGUAL" if r["igual"] else "DIFERENTE"}', '']
        lines.append(f'Falas: {r["falas_aprovadas"]} aprovadas, {r["falas_agora"]} agora, {len(r["falas"])} diferenças.')
        if 'takes' in r:
            lines.append(f'Takes: {r["takes_aprovados"]} momentos aprovados, {len(r["takes"])} diferenças.')
        elif 'takes_nao_conferidos' in r:
            lines.append(f'Takes não conferidos: {r["takes_nao_conferidos"]}')
        if r['parada']:
            lines.append(f'A ripagem automática pararia para perguntar: {r["parada"]}')
        for d in r['falas']:
            row = d.get('aprovado') or d['agora']
            lines.append(f'- [{d["tipo"]}] {ts(row["inicio_ms"])} · {d["diferenca"]}')
            if 'aprovado' in d:
                lines.append(f'  - aprovado: {d["aprovado"]["novo"]}')
            if 'agora' in d:
                lines.append(f'  - agora: {d["agora"]["novo"]}')
        for d in r.get('takes', []):
            row = d.get('aprovado') or d['agora']
            lines.append(f'- [take] {ts(row["inicio_ms"])}–{ts(row["fim_ms"])} · {d["diferenca"]} · "{row["texto"][:90]}"')
        lines.append('')
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('pasta', help='pasta do conjunto (uma subpasta por VSL aprovada)')
    parser.add_argument('--so-falas', action='store_true', help='não confere os takes')
    args = parser.parse_args(argv)
    root = Path(args.pasta).expanduser().resolve()
    cases = sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(('.', '_'))
                   and (p / 'transcricao_bruta.json').is_file())
    if not cases:
        print('Nenhuma VSL encontrada: cada subpasta deve ser a pasta de um projeto aprovado (com transcricao_bruta.json).')
        return 1
    results = []
    for case in cases:
        print(f'· {case.name}…', flush=True)
        try:
            results.append(check_case(case, not args.so_falas))
        except Exception as error:  # noqa: BLE001 - uma VSL com problema não para as outras
            results.append({'vsl': case.name, 'erro': f'{type(error).__name__}: {error}', 'igual': False})
        finally:
            shutil.rmtree(case / WORK, ignore_errors=True)  # a cópia de trabalho não se acumula a cada rodada
    text = render(results)
    (root / 'relatorio_conjunto.md').write_text(text, encoding='utf-8')
    (root / 'relatorio_conjunto.json').write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    print('\n' + text)
    print(f'Relatório salvo em {root / "relatorio_conjunto.md"}')
    return 0 if all(r.get('igual') for r in results) else 1


if __name__ == '__main__':
    sys.exit(main())
