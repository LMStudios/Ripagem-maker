"""Reproduz a matriz de modo de uso e salva o resultado de cada caso de texto."""
import csv
import io
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from formas_matrix_cases import LANGS, cases
import test_formas_matriz as matrix
import test_formas_variantes as variants
from plataforma import formas as F


def main():
    stream = io.StringIO()
    suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(module)
                               for module in (matrix, variants))
    result = unittest.TextTestRunner(stream=stream).run(suite)
    if not result.wasSuccessful():
        print(stream.getvalue())
        return 1

    rows = []
    for case in cases():
        actual, notes = F.adapt(case['text'], F.normalize(case['config']))
        rows.append(dict(origem=case['source'], destino=case['target'], idioma=case['lang'],
                         categoria=case['kind'], original=case['text'], esperado=case['expected'],
                         resultado=actual, pendente_esperado=case['pending'], pendente_obtido=F.pending(notes)))

    version = (ROOT/'VERSION').read_text().strip()
    folder = ROOT/'tests/resultados'
    folder.mkdir(exist_ok=True)
    report = folder/f'formas-matriz-{version}'
    with report.with_name(report.name + '.csv').open('w', encoding='utf-8-sig', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    counts = Counter((row['origem'], row['destino']) for row in rows)
    directions = len(counts)
    combinations = directions * len(LANGS)
    lines = [
        f'# Matriz de modo de uso do Ripagem Maker {version}', '',
        f'Passaram os **{len(rows)} casos de texto** nas **{directions} trocas** em inglês, português e espanhol.',
        f'A suíte verifica também {combinations} continuidades de fala, {combinations} transcrições com estudo '
        f'e instrução implícita, e {combinations} planos salvos com speaker e tempos preservados.',
        f'Para cada combinação de troca e idioma, valida quatro respostas simuladas do Gemini e as mesmas '
        f'quatro na liberação de voz. São {combinations*4} verificações em cada etapa.', '',
        'A bateria de variações inclui caixa, espaços, acentos, homônimos, negações, '
        'mudanças de speaker, pausas, instruções que citam só a marca e recortes de menção que omitiam parte da orientação.', '',
        f'Passaram **{combinations*variants.STRESS_VARIANTS} transcrições sintéticas** no teste de estresse, '
        'com caixa, acentos, pontuação, horários e speakers variados de forma reproduzível.', '',
        '| Origem | Destino | Casos de texto |', '|---|---|---:|',
        *(f'| {source} | {target} | {count} |' for (source, target), count in sorted(counts.items())), '',
        'Os testes usam frases controladas e respostas simuladas. A taxa de aprovação mede esses cenários. '
        'O resultado em VSLs completas depende também da transcrição e da qualidade das adaptações.', '',
        'Para repetir, execute `python3 tests/gerar_relatorio_formas.py`.', '',
    ]
    report.with_name(report.name + '.md').write_text('\n'.join(lines), encoding='utf-8')
    print(f'{len(rows)} casos de texto aprovados em {directions} trocas. Relatório e CSV em {folder}.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
