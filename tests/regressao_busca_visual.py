"""Regressão da busca visual com projetos já revisados pelos editores.

Uso: python3 tests/regressao_busca_visual.py <pasta do projeto> [<outra pasta> ...] [--relatorio arquivo.json]

Para cada projeto, refaz a busca do zero numa cópia temporária (o projeto original não é alterado;
o vídeo entra por link, sem cópia) e compara com as decisões salvas pelo editor:
- toda aparição aprovada que a busca tinha sugerido precisa continuar coberta por uma sugestão nova;
- as marcadas à mão (que a busca não achava) são contadas à parte: achá-las agora é ganho;
- as bordas das aprovadas não marcadas à mão são comparadas com as novas, em ms;
- sugestões novas que não tocam nenhuma revisão anterior aparecem como "novas" para conferência.
Sai com código 1 se alguma aparição aprovada deixou de ser encontrada.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from plataforma import deteccao_visual as D, ml_core as M, trocas as T  # noqa: E402

LARGE = 50 * 1024 * 1024
CACHES = ('ocr_', 'refino_', 'aparencia_')
SKIP = {'estado.json', 'limites', 'miniaturas', 'leitura_adiantada.json'}


def copy_project(source, target):
    """Cópia leve: sem caches nem estado da busca, sem arquivos grandes; o vídeo vira link."""
    detection = (source / 'trocas/visuais/deteccao').resolve()

    def ignore(folder, names):
        here = Path(folder).resolve()
        skipped = set()
        for name in names:
            path = here / name
            if here == detection and (name in SKIP or name.startswith(CACHES)):
                skipped.add(name)
            elif name.startswith('_fonte.') or path.is_file() and path.stat().st_size > LARGE:
                skipped.add(name)
        return skipped
    shutil.copytree(source, target, ignore=ignore, symlinks=False)
    video = T.source(source)
    link = target / video.name
    try:
        os.symlink(video.resolve(), link)
    except (OSError, NotImplementedError):
        try:
            os.link(video, link)
        except OSError:
            shutil.copy2(video, link)


def overlap(a, b):
    return min(a['fim_ms'], b['fim_ms']) - max(a['inicio_ms'], b['inicio_ms'])


def compare(reviewed, fresh):
    approved = [i for i in reviewed if i.get('status') == 'aprovado' and i.get('origem') != 'manual']
    manual = [i for i in reviewed if i.get('origem') == 'manual']
    missing, edges = [], []
    for item in approved:
        hits = [f for f in fresh if overlap(item, f) > 0]
        if not hits:
            missing.append({'inicio_ms': item['inicio_ms'], 'fim_ms': item['fim_ms']})
        else:
            best = max(hits, key=lambda f: overlap(item, f))
            edges.append((abs(best['inicio_detectado_ms'] - item.get('inicio_detectado_ms', item['inicio_ms'])),
                          abs(best['fim_detectado_ms'] - item.get('fim_detectado_ms', item['fim_ms']))))
    new = [{'inicio_ms': f['inicio_ms'], 'fim_ms': f['fim_ms'], 'confianca': f['confianca'], 'texto': f['texto']}
           for f in fresh if not any(overlap(f, r) > 0 for r in reviewed)]
    discarded_again = sum(1 for r in reviewed if r.get('status') == 'descartado' and any(overlap(r, f) > 0 for f in fresh))
    return {
        'aprovadas': len(approved), 'aprovadas_perdidas': missing,
        'manuais': len(manual), 'manuais_achadas_agora': sum(1 for m in manual if any(overlap(m, f) > 0 for f in fresh)),
        'bordas_ms': {'maior': max((max(e) for e in edges), default=0),
                      'media': round(sum(sum(e) for e in edges) / (2 * len(edges))) if edges else 0},
        'sugestoes': len(fresh), 'novas_sem_revisao': new, 'descartadas_que_voltaram': discarded_again,
    }


def run(project):
    project = Path(project).resolve()
    reviewed = D.load(project)
    if not reviewed.get('analise'):
        return {'projeto': project.name, 'erro': 'Projeto sem busca visual concluída.'}
    with tempfile.TemporaryDirectory(prefix='regressao_visual_') as temp:
        work = Path(temp) / project.name
        copy_project(project, work)
        state = D.load(work)
        state.update(nome=reviewed.get('nome', ''), aliases=reviewed.get('aliases', ''), janela=reviewed.get('janela', 'apos_mencao'),
                     cobrir_antes_da_mencao=reviewed.get('cobrir_antes_da_mencao', False))
        D.write(work, state)
        job = M.Job('deteccao_visual', 'Regressão', None)
        job.params = {'automatico': True}
        started = time.perf_counter()
        D.analyze_job(job, work, automatico=True)
        elapsed = time.perf_counter() - started
        fresh_state = D.load(work)
        fresh = [i for i in fresh_state['intervalos'] if i.get('origem') != 'manual']
    previous = reviewed['analise']
    return {'projeto': project.name, 'tempo_s': round(elapsed, 1), 'tempo_anterior_s': previous.get('tempo_s'),
            'fases_s': fresh_state['analise'].get('fases_s'), 'minutos': fresh_state['analise'].get('minutos'),
            **compare(reviewed.get('intervalos', []), fresh)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('projetos', nargs='+')
    ap.add_argument('--relatorio')
    args = ap.parse_args()
    results = []
    for project in args.projetos:
        print(f'… {project}', flush=True)
        result = run(project)
        results.append(result)
        if 'erro' in result:
            print(f'  {result["erro"]}')
            continue
        print(f'  {result["tempo_s"]} s (antes: {result["tempo_anterior_s"]} s) · {result["aprovadas"]} aprovada(s), '
              f'{len(result["aprovadas_perdidas"])} perdida(s) · {result["manuais_achadas_agora"]} de {result["manuais"]} marcada(s) à mão achada(s) agora · bordas: média {result["bordas_ms"]["media"]} ms, maior {result["bordas_ms"]["maior"]} ms · '
              f'{len(result["novas_sem_revisao"])} sugestão(ões) nova(s) · {result["descartadas_que_voltaram"]} descartada(s) sugerida(s) de novo')
    if args.relatorio:
        Path(args.relatorio).write_text(json.dumps(results, ensure_ascii=False, indent=2))
    lost = sum(len(r.get('aprovadas_perdidas', [])) for r in results)
    print(f'\n{len(results)} projeto(s) · {lost} aparição(ões) aprovada(s) perdida(s)')
    return 1 if lost else 0


if __name__ == '__main__':
    sys.exit(main())
