"""Transforma uma VSL real em caso de teste (tests/casos_reais/<nome>.json).

Uso:
    python distribuicao/exportar_caso.py "<pasta do projeto>" <nome> --descricao "o que deu errado"
        [--primeira-ms 41230] [--mencoes 12] [--tudo]

O caso leva só o necessário para os testes: as palavras com tempo e speaker, o produto antigo e o novo,
as grafias e as falas aprovadas (origem, tempos, texto original e novo). Não leva vídeo, áudio,
caminhos, nomes de editores, chaves nem IDs do projeto.

Por padrão, as palavras longe das menções e das falas trocadas viram "…" (o tempo fica): o caso
fica pequeno e não carrega o roteiro inteiro. Use --tudo para manter a transcrição completa.

Os valores esperados precisam ser os CERTOS, conferidos por quem conhece a VSL, e não o que o app
respondeu. Sem --primeira-ms e --mencoes, o script grava o que o app calcula agora e marca o caso
como "conferido": false. O teste ignora esses casos até alguém conferir e mudar para true.
"""
import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DEST = ROOT / 'tests' / 'casos_reais'
CONTEXT = 8  # palavras mantidas antes e depois de cada menção ou fala trocada
ROW_FIELDS = ('id', 'origem', 'aprovado', 'mencao_descartada', 'inicio_ms', 'fim_ms', 'original', 'novo', 'speaker')
PLAN_FIELDS = ('produto', 'produto_aliases', 'produto_novo', 'somente_valores', 'modo_duracao')


def slug(name):
    value = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
    if not value:
        raise SystemExit('Use um nome com letras ou números.')
    return value[:60]


def _words(raw):
    from plataforma.mencoes import transcript_words
    return [{'text': w['text'], 'start': int(w['start']), 'end': int(w['end']), 'speaker': w.get('speaker')}
            for w in transcript_words(raw)]


def _plan(out):
    from plataforma import trocas as T
    plan = T.load(out)
    keep = {k: plan[k] for k in PLAN_FIELDS if plan.get(k) not in (None, '')}
    keep['itens'] = [{k: row[k] for k in ROW_FIELDS if k in row} for row in plan.get('itens') or []
                     if row.get('aprovado') or row.get('mencao_descartada')]
    return keep


def _trim(words, plan):
    """Troca por "…" as palavras longe das menções do produto e das falas aprovadas."""
    from plataforma.mencoes import names, timed_spans
    keep = set()
    terms = names(plan.get('produto') or '', plan.get('produto_aliases') or '')
    for i, size, _ in timed_spans(words, terms, approximate=True, field='text', time='start', end='end', max_pause=850) if terms else []:
        keep.update(range(max(0, i - CONTEXT), min(len(words), i + size + CONTEXT)))
    for row in plan['itens']:
        a, b = row.get('inicio_ms'), row.get('fim_ms')
        if a is None or b is None:
            continue
        inside = [i for i, w in enumerate(words) if w['end'] > a and w['start'] < b]
        if inside:
            keep.update(range(max(0, inside[0] - CONTEXT), min(len(words), inside[-1] + 1 + CONTEXT)))
    return [w if i in keep else dict(w, text='…') for i, w in enumerate(words)]


def measure(case):
    """O que o app responde hoje para o caso (usado pelo teste e para preencher um caso novo)."""
    from plataforma import conferencia_mencoes as CM, trocas as T, visuais as V
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder)
        (out / '_fonte.mp4').write_bytes(b'caso')
        T.write(out / 'transcricao_bruta.json', case['transcricao'])
        plan = dict(case['plano'], itens=[dict(r) for r in case['plano'].get('itens') or []])
        T.write(T.plan_path(out), plan)
        first = V.first_product_mention(out, plan=plan)
        count = None
        if plan.get('produto') and not plan.get('somente_valores'):
            scan_plan = plan if plan.get('produto_novo') else dict(plan, produto_novo=plan['produto'] + ' (novo)')
            count = sum(r['status'] != 'descartada' for r in CM.scan(out, scan_plan)['itens'])
        return {'primeira_mencao_ms': first, 'mencoes': count}


def export(folder, name, description, first=None, mentions=None, full=False):
    out = Path(folder).expanduser().resolve()
    raw_file = out / 'transcricao_bruta.json'
    if not raw_file.is_file():
        raise SystemExit('A pasta não tem transcricao_bruta.json: transcreva a VSL antes de exportar o caso.')
    raw = json.loads(raw_file.read_text(encoding='utf-8'))
    plan = _plan(out)
    words = _words(raw)
    if not full:
        words = _trim(words, plan)
    transcript = {'words': words}
    if isinstance(raw.get('audio_duration'), (int, float)):
        transcript['audio_duration'] = raw['audio_duration']
    case = {'nome': slug(name), 'descricao': description, 'origem': 'real',
            'versao': (ROOT / 'VERSION').read_text().strip(), 'plano': plan, 'transcricao': transcript}
    measured = measure(case)
    checked = first is not None and mentions is not None
    case['esperado'] = {'primeira_mencao_ms': first if first is not None else measured['primeira_mencao_ms'],
                        'mencoes': mentions if mentions is not None else measured['mencoes']}
    case['conferido'] = checked
    DEST.mkdir(parents=True, exist_ok=True)
    target = DEST / f"{case['nome']}.json"
    target.write_text(json.dumps(case, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return target, case, measured


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('pasta')
    ap.add_argument('nome')
    ap.add_argument('--descricao', required=True, help='O que deu errado nesta VSL, em uma frase.')
    ap.add_argument('--primeira-ms', type=int, help='Onde o produto é falado pela primeira vez (ms), conferido no vídeo.')
    ap.add_argument('--mencoes', type=int, help='Quantas vezes o produto é falado, conferido no vídeo.')
    ap.add_argument('--tudo', action='store_true', help='Manter a transcrição inteira.')
    a = ap.parse_args()
    target, case, measured = export(a.pasta, a.nome, a.descricao, a.primeira_ms, a.mencoes, a.tudo)
    print(f'Caso gravado em {target.relative_to(ROOT)}')
    print(f"O app responde hoje: primeira menção {measured['primeira_mencao_ms']} ms, {measured['mencoes']} menções.")
    if not case['conferido']:
        print('Confira "esperado" no arquivo com o valor CERTO e mude "conferido" para true. '
              'Até lá o teste ignora este caso.')


if __name__ == '__main__':
    main()
