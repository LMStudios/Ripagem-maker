"""Pasta vigiada de exportações do Premiere.

Cada projeto tem a pasta "Exportações do Premiere". Quando o editor exporta ali o vídeo final
ou o SRT da sequência, o app detecta o arquivo assim que ele para de crescer e:
- vídeo (MP4, MOV, M4V, MKV, WEBM): inicia a conferência final (áudio e imagem, local);
- SRT: corrige o nome do produto e grava o SRT corrigido com o relatório.

A detecção acontece enquanto o projeto está aberto na tela (a página consulta o estado a cada
poucos segundos) e também ao reabrir o projeto, para o que foi exportado com o app fechado.
"""
import json
import threading
import time
from pathlib import Path

from .diagnostico import atomic_text, redact

FOLDER = 'Exportações do Premiere'
STATE = Path('entregas') / 'exportacoes.json'
VIDEO = {'.mp4', '.mov', '.m4v', '.mkv', '.webm'}
STABLE_S = 4  # sem mudança de tamanho ou data por esse tempo, o Premiere terminou de gravar
LOCK = threading.Lock()


def folder(out):
    return Path(out) / FOLDER


def kind(path):
    name = path.name
    if name.startswith(('.', '~')) or not path.is_file():
        return None
    suffix = path.suffix.lower()
    return 'video' if suffix in VIDEO else 'srt' if suffix == '.srt' else None


def load(out):
    try:
        data = json.loads((Path(out) / STATE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data.setdefault('automatico', True)
    data.setdefault('arquivos', {})
    return data


def save(out, data):
    atomic_text(Path(out) / STATE, json.dumps(data, ensure_ascii=False, indent=2))


def _identity(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


def _plan(out):
    from . import trocas as T
    return T.load(out) if T.plan_path(out).exists() else {}


def _submit_video(out, path):
    from . import conferencia_final as CF, ml_core as M
    video = CF.check_path(str(path))
    return M.submit('conferencia_final', 'Conferência final do vídeo exportado', CF.check_job, 'asr',
                    dedupe_key=str(out) + ':final', out=str(out), caminho=str(video), automatico=True)


def _correct_srt(out, path):
    from . import srt_corretor as SRT
    plan = _plan(out)
    if not plan.get('produto'):
        raise ValueError('Identifique o produto antigo do projeto antes de corrigir o SRT.')
    if not plan.get('produto_novo'):
        raise ValueError('Informe o produto novo do projeto antes de corrigir o SRT.')
    text = path.read_bytes().decode('utf-8-sig', errors='replace')
    from . import conferencia_mencoes as CM
    aliases = ', '.join(CM.known_spellings(out, plan)) or plan.get('produto_aliases', '')
    return SRT.correct_project(out, text, plan['produto'], plan['produto_novo'], aliases, path.name)


def _process(out, path, entry, submit_video, correct_srt):
    entry['erro'] = ''
    try:
        if entry['tipo'] == 'video':
            job = submit_video(out, path)
            entry.update(estado='conferindo', tarefa=job.id)
        else:
            result = correct_srt(out, path)
            entry.update(estado='concluido', resultado={k: result[k] for k in ('arquivo', 'relatorio', 'alterados', 'blocos', 'resquicios') if k in result})
    except (ValueError, OSError) as error:
        entry.update(estado='erro', erro=redact(str(error)))


def _follow_job(entry, jobs):
    job = jobs.get(entry.get('tarefa'))
    if job is None:
        # Tarefa de outra sessão do app: o resultado fica na conferência final, se terminou.
        entry.update(estado='erro', erro='A conferência foi interrompida ao fechar o app. Use Tentar de novo.')
    elif job.status == 'concluido':
        result = job.result or {}
        entry.update(estado='concluido', resultado={k: result[k] for k in ('aprovado', 'pontos', 'relatorio') if k in result})
    elif job.status in ('erro', 'cancelado'):
        entry.update(estado='erro', erro=job.error or 'Conferência cancelada.')


def scan(out, *, now=time.time, submit_video=_submit_video, correct_srt=_correct_srt, jobs=None, paused=False):
    """Confere a pasta, inicia o que ficou pronto e devolve o estado para a tela."""
    out = Path(out)
    target = folder(out)
    target.mkdir(exist_ok=True)
    if jobs is None:
        from . import ml_core as M
        jobs = M.JOBS
    with LOCK:
        data = load(out)
        files = data['arquivos']
        present = set()
        for path in sorted(target.iterdir()):
            what = kind(path)
            if not what:
                continue
            present.add(path.name)
            identity = _identity(path)
            entry = files.get(path.name)
            if entry is None or entry.get('identidade') != identity:
                # Arquivo novo ou ainda sendo gravado: espera parar de mudar.
                files[path.name] = {'tipo': what, 'identidade': identity, 'visto': now(), 'estado': 'gravando'}
                continue
            if entry['estado'] == 'gravando' and identity[0] > 0 and now() - entry['visto'] >= STABLE_S:
                entry['estado'] = 'pronto'
            if entry['estado'] == 'pronto' and data['automatico'] and not paused:
                _process(out, path, entry, submit_video, correct_srt)
            if entry['estado'] == 'conferindo':
                _follow_job(entry, jobs)
        for name in [n for n in files if n not in present]:
            del files[name]
        save(out, data)
        return view(out, data)


def process(out, name, *, submit_video=_submit_video, correct_srt=_correct_srt):
    """Processa um arquivo da pasta agora: modo manual ou nova tentativa depois de um erro."""
    out = Path(out)
    path = folder(out) / Path(str(name)).name
    if not kind(path):
        raise ValueError('Arquivo não encontrado na pasta de exportações.')
    with LOCK:
        data = load(out)
        entry = data['arquivos'].get(path.name) or {'tipo': kind(path), 'visto': time.time()}
        entry['identidade'] = _identity(path)
        _process(out, path, entry, submit_video, correct_srt)
        data['arquivos'][path.name] = entry
        save(out, data)
        return view(out, data)


def configure(out, automatic):
    with LOCK:
        data = load(out)
        data['automatico'] = bool(automatic)
        save(out, data)
        return view(out, data)


def view(out, data=None):
    data = data or load(out)
    rows = [{'nome': name, **{k: v for k, v in entry.items() if k != 'identidade'}}
            for name, entry in sorted(data['arquivos'].items(), key=lambda item: -item[1].get('visto', 0))]
    return {'pasta': str(folder(out)), 'pasta_relativa': FOLDER, 'automatico': data['automatico'], 'arquivos': rows}


_WATCHED = {}
WATCH_EVERY_S = 5


def watch(out, *, now=time.time, **kwargs):
    """Situação da conferência do vídeo final para o cartão da VSL, sem o editor abrir nada.

    A pasta é lida no máximo a cada poucos segundos por projeto. Um vídeo novo na pasta já começa a ser conferido.
    """
    out = Path(out)
    key = str(out.resolve())
    try:
        if now() - _WATCHED.get(key, 0) >= WATCH_EVERY_S:
            _WATCHED[key] = now()
            data = scan(out, now=now, **kwargs)
        else:
            data = view(out)
    except OSError:
        return {'estado': 'indisponivel'}
    videos = [r for r in data['arquivos'] if r.get('tipo') == 'video']
    if not videos:
        return {'estado': 'aguardando', 'pasta': FOLDER}
    latest = videos[0]
    base = {'arquivo': latest['nome'], 'pasta': FOLDER}
    if latest['estado'] in ('gravando', 'pronto'):
        return base | {'estado': 'recebendo'}
    if latest['estado'] == 'conferindo':
        return base | {'estado': 'conferindo'}
    if latest['estado'] == 'erro':
        return base | {'estado': 'erro', 'erro': latest.get('erro', '')}
    result = latest.get('resultado') or {}
    if result.get('aprovado'):
        return base | {'estado': 'aprovado', 'relatorio': result.get('relatorio', '')}
    return base | {'estado': 'pontos', 'pontos': result.get('pontos', 0), 'relatorio': result.get('relatorio', '')}
