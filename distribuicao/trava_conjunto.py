"""Trava de publicação: nenhuma versão sai pior que a anterior no conjunto de VSLs aprovadas.

Roda qa/conjunto_vsls.py isolado (aprendizado e fichas vazios, sem banco da equipe) e compara as diferenças com as da
última versão publicada (<pasta>/base_publicada.json). Erro ou diferença nova bloqueia; diferença que sumiu é melhoria.
A rodada aprovada fica em <pasta>/base_pendente.json e só vira base depois da publicação completa (promover).

Pasta do conjunto: variável RIPAGEM_CONJUNTO_VSLS ou distribuicao/conjunto_vsls.json com {"pasta": "..."} (fora do Git).
Emergência: RIPAGEM_PUBLICAR_SEM_CONJUNTO="<motivo>" publica sem conferir; o motivo vai para o latest.json e a base
não muda.
"""
import datetime
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / 'distribuicao/conjunto_vsls.json'
SCRIPT = ROOT / 'qa/conjunto_vsls.py'
BASE = 'base_publicada.json'
PENDENTE = 'base_pendente.json'
RELATORIO = 'relatorio_conjunto.json'
ENV_PASTA = 'RIPAGEM_CONJUNTO_VSLS'
ENV_PULAR = 'RIPAGEM_PUBLICAR_SEM_CONJUNTO'
ENV_OK = 'RIPAGEM_TRAVA_CONJUNTO_OK'  # gerar_executaveis → gerar_atualizacao: código já conferido, não roda de novo
CONFIGURAR = ('Configure a pasta do conjunto: export RIPAGEM_CONJUNTO_VSLS="<pasta>" ou crie '
              'distribuicao/conjunto_vsls.json com {"pasta": "<pasta>"}.')


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ------------------------------------------------------------------ código conferido
def arquivos():
    """Arquivos do ZIP de atualização (nome no pacote → arquivo). Os instaladores levam a mesma cópia do código."""
    pack = _load('pack', ROOT / 'distribuicao/empacotar.py')
    files = {p.relative_to(ROOT).as_posix(): p for p in pack.files()}
    for name in ('iniciar.py', 'requirements.txt'):
        files[name] = ROOT / 'distribuicao' / name
    for name in ('desktop_boot.py', 'desktop_win.py', 'prepare_windows.py'):
        files[name] = ROOT / 'distribuicao/windows' / name
    return files


def codigo():
    """sha256 do código empacotado e do comparador: muda se qualquer um desses arquivos mudar."""
    entries = {**arquivos(), 'qa/conjunto_vsls.py': SCRIPT}
    digest = hashlib.sha256()
    for name in sorted(entries):
        digest.update(name.encode() + b'\0' + hashlib.sha256(entries[name].read_bytes()).digest())
    return digest.hexdigest()


def _versao():
    return (ROOT / 'VERSION').read_text().strip()


# ------------------------------------------------------------------ pasta do conjunto
def pasta():
    raw, origem = os.environ.get(ENV_PASTA, '').strip(), ENV_PASTA
    if not raw and CONFIG.is_file():
        origem = 'distribuicao/conjunto_vsls.json'
        try:
            raw = str(json.loads(CONFIG.read_text(encoding='utf-8')).get('pasta') or '').strip()
        except (OSError, ValueError, AttributeError):
            raise SystemExit(f'Publicação bloqueada: {CONFIG} está inválido. ' + CONFIGURAR) from None
    if not raw:
        raise SystemExit('Publicação bloqueada: falta a pasta do conjunto de VSLs. ' + CONFIGURAR)
    root = Path(raw).expanduser()
    if not root.is_dir():
        raise SystemExit(f'Publicação bloqueada: pasta do conjunto de VSLs não encontrada ({root}, de {origem}). '
                         'Conecte o disco ou corrija o caminho.')
    return root.resolve()


def casos(root):
    """Mesmo critério do qa/conjunto_vsls.py: uma subpasta com transcricao_bruta.json por VSL."""
    return sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(('.', '_'))
                  and (p / 'transcricao_bruta.json').is_file())


def _ler(file):
    if not file.exists():
        return None
    try:
        data = json.loads(file.read_text(encoding='utf-8'))
        if not isinstance(data, dict) or not isinstance(data.get('vsls'), dict):
            raise ValueError
        return data
    except (OSError, ValueError):
        raise SystemExit(f'Publicação bloqueada: {file} está inválido. Restaure o arquivo; apagá-lo faz a próxima '
                         'rodada virar a base sem comparar com a versão anterior.') from None


def _gravar(file, data):
    temp = file.with_name(file.name + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    temp.replace(file)


# ------------------------------------------------------------------ rodada isolada
def _rodar(root):
    """Roda o conjunto num processo à parte. O resultado depende do código, não dos dados deste computador."""
    report = root / RELATORIO
    report.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(prefix='ripagem-trava-') as tmp:
        env = {**os.environ,
               'RIPAGEM_APRENDIZADO': str(Path(tmp) / 'aprendizado'),  # sem correções aprendidas neste computador
               'RIPAGEM_FICHAS': str(Path(tmp) / 'fichas'),  # sem fichas locais
               # Configuração vazia é recusada antes de qualquer rede: a ficha da equipe não vem nem vai.
               'RIPAGEM_SUPABASE_URL': '', 'RIPAGEM_SUPABASE_CHAVE_PUBLICA': '',
               'PYTHONDONTWRITEBYTECODE': '1'}
        done = subprocess.run([sys.executable, str(SCRIPT), str(root)], cwd=ROOT, env=env)
    if not report.is_file():
        raise SystemExit(f'Publicação bloqueada: o conjunto de VSLs parou sem relatório (código {done.returncode}). '
                         'Veja a saída acima.')
    results = json.loads(report.read_text(encoding='utf-8'))
    if not isinstance(results, list) or not results:
        raise SystemExit(f'Publicação bloqueada: {report} veio vazio.')
    return results


# ------------------------------------------------------------------ regra: não sai pior que a anterior
def _segundo(ms):
    return round(float(ms or 0) / 500) / 2  # meio segundo: a mesma tolerância do comparador


def assinaturas(result):
    """Diferenças de uma VSL numa forma estável: [conferência, diferença, categoria, segundo, texto]."""
    norm = _load('conjunto_vsls_trava', SCRIPT)._norm
    sigs = set()
    for kind, field, key in (('falas', 'falas', 'novo'), ('takes', 'takes', 'texto')):
        for d in result.get(field) or []:
            row = d.get('agora') or d.get('aprovado') or {}
            sigs.add((kind, d.get('diferenca', ''), d.get('tipo', '') if kind == 'falas' else '',
                      _segundo(row.get('inicio_ms')), norm(row.get(key))))
    if result.get('takes_nao_conferidos'):
        sigs.add(('takes', 'takes não conferidos', '', None, ''))
    if result.get('parada'):
        sigs.add(('parada', 'a ripagem automática pararia para perguntar', '', None, norm(result['parada'])))
    return [list(s) for s in sorted(sigs, key=str)]


def avaliar(results, base):
    """Compara a rodada com a base publicada (None = primeira vez: tudo vira base)."""
    atual = {r['vsl']: assinaturas(r) for r in results if 'erro' not in r}
    anterior = (base or {}).get('vsls') or {}
    novas, melhorias, vsls_novas = [], [], []
    for vsl, sigs in atual.items():
        if base is None:
            continue
        if vsl not in anterior:
            vsls_novas.append(vsl)  # sem medida na versão anterior: entra na base como está
            continue
        old, now = {tuple(s) for s in anterior[vsl]}, {tuple(s) for s in sigs}
        novas += [(vsl, list(s)) for s in sorted(now - old, key=str)]
        melhorias += [(vsl, list(s)) for s in sorted(old - now, key=str)]
    return {'atual': atual, 'erros': [(r['vsl'], r['erro']) for r in results if 'erro' in r],
            'novas': novas, 'melhorias': melhorias, 'vsls_novas': vsls_novas,
            'fora_do_conjunto': sorted(set(anterior) - {r['vsl'] for r in results}),
            'primeira': base is None, 'iguais': sum(bool(r.get('igual')) for r in results), 'total': len(results)}


def _linha(vsl, sig):
    kind, diff, tipo, sec, text = sig
    when = f' {int(sec) // 60:02d}:{int(sec) % 60:02d}' if sec is not None else ''
    return f'  {vsl} · {kind}{f" [{tipo}]" if tipo else ""}{when} · {diff}{f" · {text[:90]}" if text else ""}'


def _mostrar(av, root, base):
    md = root / 'relatorio_conjunto.md'
    accepted = sum(len(s) for s in av['atual'].values())
    print(f'\nConjunto de VSLs: {av["iguais"]} de {av["total"]} iguais ao aprovado.')
    for vsl, error in av['erros']:
        print(f'  ERRO {vsl}: {error}')
    if av['novas']:
        print(f'PIOROU em relação à versão {base.get("versao", "anterior")} ({len(av["novas"])} diferenças novas):')
        for vsl, sig in av['novas']:
            print(_linha(vsl, sig))
    if av['melhorias']:
        print(f'Melhorou ({len(av["melhorias"])} diferenças da versão anterior sumiram):')
        for vsl, sig in av['melhorias']:
            print(_linha(vsl, sig))
    for vsl in av['vsls_novas']:
        print(f'  VSL nova no conjunto, entra na base com {len(av["atual"][vsl])} diferenças: {vsl}')
    for vsl in av['fora_do_conjunto']:
        print(f'  Saiu do conjunto (só aviso): {vsl}')
    if av['primeira'] and not av['erros']:
        print('=' * 72)
        print(f'PRIMEIRA CONFERÊNCIA: sem base publicada. Esta rodada vira a base com {accepted} diferenças aceitas em '
              f'{sum(1 for s in av["atual"].values() if s)} VSLs.')
        print(f'Confira antes de publicar: {md}')
        print('=' * 72)
    print(f'Relatório: {md}\n')


def exigir(versao=None):
    """Para a publicação se o conjunto de VSLs piorou. Devolve o registro que vai para o latest.json."""
    motivo = os.environ.get(ENV_PULAR)
    if motivo is not None:
        motivo = ' '.join(motivo.split())
        if not motivo:
            raise SystemExit(f'Publicação bloqueada: {ENV_PULAR} precisa do motivo, '
                             f'por exemplo {ENV_PULAR}="correção urgente do login".')
        print('!' * 72 + f'\nPUBLICANDO SEM CONFERIR O CONJUNTO DE VSLs. Motivo: {motivo}\n'
              'A base publicada não muda; rode o conjunto antes da próxima versão.\n' + '!' * 72)
        return {'pulado': True, 'motivo': motivo[:300]}
    code = codigo()
    root = pasta()
    if os.environ.get(ENV_OK) == code:
        pending = _ler(root / PENDENTE)
        if pending and pending.get('codigo') == code and isinstance(pending.get('registro'), dict):
            print('Conjunto de VSLs já conferido para este código nesta publicação.')
            return pending['registro']
    if not casos(root):
        raise SystemExit(f'Publicação bloqueada: nenhuma VSL em {root} (cada subpasta deve ser um projeto aprovado com '
                         'transcricao_bruta.json). Conecte o disco ou corrija o caminho.')
    base = _ler(root / BASE)
    av = avaliar(_rodar(root), base)
    _mostrar(av, root, base)
    if av['erros'] or av['novas']:
        raise SystemExit(f'Publicação bloqueada: {len(av["erros"])} VSLs com erro e {len(av["novas"])} diferenças '
                         f'novas no conjunto. Corrija o código ou veja {root / "relatorio_conjunto.md"}.')
    registro = {'iguais': av['iguais'], 'total': av['total'],
                'diferencas_aceitas': sum(len(s) for s in av['atual'].values())}
    if av['primeira']:
        registro['primeira_base'] = True
    if av['melhorias']:
        registro['melhorias'] = len(av['melhorias'])
    _gravar(root / PENDENTE, {'versao': versao or _versao(), 'codigo': code,
                              'conferido_em': datetime.datetime.now().isoformat(timespec='seconds'),
                              'registro': registro, 'vsls': av['atual']})
    return registro


def promover(versao):
    """Depois da publicação completa: a rodada conferida vira a base da próxima versão."""
    root = pasta()
    pending = _ler(root / PENDENTE)
    if not pending:
        print('Aviso: nenhuma conferência pendente do conjunto de VSLs; a base publicada não mudou.')
        return False
    if pending.get('codigo') != codigo():
        print('Aviso: o código mudou depois da conferência do conjunto de VSLs; a base publicada não mudou.')
        return False
    _gravar(root / BASE, {'versao': versao, 'publicada_em': datetime.datetime.now().isoformat(timespec='seconds'),
                          'codigo': pending['codigo'], 'registro': pending.get('registro'), 'vsls': pending['vsls']})
    (root / PENDENTE).unlink(missing_ok=True)
    print(f'Base do conjunto de VSLs atualizada para a versão {versao}.')
    return True


if __name__ == '__main__':
    print(json.dumps(exigir(), ensure_ascii=False))
