"""Telemetria de uso para otimizar o Ripagem Maker.

Registra, neste computador e (com login da equipe) no Supabase:
  - cliques em botões, links e abas (id, texto curto, etapa e tela);
  - entrada e saída de cada etapa do fluxo, com tempo ativo e tempo ocioso;
  - cada tarefa (transcrição, vozes, busca visual, takes, XML…): espera na fila, duração,
    resultado, erro e a linha do tempo dos passos;
  - fases internas medidas pelo código (ex.: leitura dos quadros na busca visual);
  - erros de JavaScript na interface;
  - perfil do computador (sistema, núcleos, memória), sem nome de usuário nem de máquina.

Nunca registra conteúdo de transcrição, textos digitados, chaves, e-mails ou caminhos de arquivos.
"""
import json
import re
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import armazenamento

FOLDER = armazenamento.PROJECT / 'plataforma/workspace/telemetria'
OUTBOX = FOLDER / 'pendentes.jsonl'
_DEFAULT_FOLDER = FOLDER
LOCK = threading.RLock()
SYNC_LOCK = threading.Lock()
SESSION = str(uuid.uuid4())
TYPES = frozenset(('sessao', 'clique', 'etapa', 'tarefa', 'fase', 'erro_js', 'ocioso', 'produto_corrigido', 'navegacao', 'aviso'))
MAX_TEXT = 120
MAX_DATA = 3500
BATCH = 400
_PATH = re.compile(r"(?:[A-Za-z]:[\\/]|/(?:Users|home|Volumes|private|tmp|var|mnt)/)[^\s'\"<>]*")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_started = False


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def _version():
    try:
        return (armazenamento.PROJECT / 'VERSION').read_text(encoding='utf-8').strip()
    except OSError:
        return ''


def clean_text(value, limit=MAX_TEXT):
    text = _EMAIL.sub('<email>', _PATH.sub('<caminho>', str(value)))
    text = re.sub(r'\s+', ' ', text).strip()
    return text[:limit]


def clean(value, depth=0):
    """Mantém só tipos simples, textos curtos e sem caminhos ou e-mails."""
    if depth > 4:
        return None
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value if value == value and abs(value) < 1e15 else None
    if isinstance(value, str):
        return clean_text(value)
    if isinstance(value, (list, tuple)):
        return [clean(v, depth + 1) for v in list(value)[:60]]
    if isinstance(value, dict):
        return {clean_text(k, 40): clean(v, depth + 1) for k, v in list(value.items())[:40]}
    return clean_text(value)


def project_id(out):
    """Id da equipe (projeto_id) ou, sem login, um id só do relatório de uso guardado no projeto."""
    if not out:
        return None
    try:
        from . import projetos
        meta = projetos.read_meta(Path(out))
        for key in ('projeto_id', 'telemetria_id'):
            value = meta.get(key)
            if isinstance(value, str) and _UUID.match(value):
                return value
        if not meta:
            return None
        return projetos.write_meta(Path(out), telemetria_id=str(uuid.uuid4()))['telemetria_id']
    except Exception:  # noqa: BLE001
        return None


_SAFE_STEPS = (
    'Aguardando', 'Extraindo somente o áudio', 'Enviando arquivo', 'Transcrevendo',
    'Salvando transcrição', 'Preparando áudio', 'Fatiando trechos', 'Identificando o produto',
    'Achando as frases', 'Cortando frases', 'Juntando as falas', 'Pronto',
    'Lendo material visual', 'Lendo o nome nos quadros', 'Preparando a leitura do vídeo',
    'Montando os intervalos', 'Conferindo rótulos', 'Ajustando a entrada e a saída',
    'Biblioteca visual pronta', 'Preparando visual', 'Distribuindo takes',
    'Gerando prévia', 'Gerando áudio', 'Concluído', 'Erro',
)


def step_label(value):
    return next((label for label in _SAFE_STEPS if str(value).startswith(label)), 'Processamento')


# Paradas de propósito: o app interrompe e mostra ao editor o que falta (material, seleção, revisão).
# Não são defeitos; no relatório ficam separadas das falhas.
EDITOR_STOPS = (
    'há menções sem takes suficientes', 'escolha uma pasta existente com os materiais', 'escolha a pasta dos takes',
    'selecione as falas', 'identifique as menções', 'não está mais selecionada', 'as pendências mudaram',
    'os takes mudaram', 'sem substituição concluída', 'prepare os vídeos do plano visual', 'não localizei a primeira menção',
    'a pasta não contém imagens ou vídeos', 'associe os materiais',
)


def error_category(error):
    text = str(error).casefold()
    if any(stop in text for stop in EDITOR_STOPS):
        return 'pendencia_do_editor'
    checks = (
        ('permissao', ('acesso negado', 'permission', 'winerror 5', 'winerror 32')),
        ('espaco_em_disco', ('espaço em disco', 'no space')),
        ('timeout', ('timeout', 'tempo limite', 'timed out', 'demorou demais')),
        ('cota', ('cota', 'crédito', 'quota', '429', 'rate limit')),
        ('chave_api', ('chave', 'api key', 'unauthorized', '401', '403')),
        ('rede', ('rede', 'conexão', 'connection', 'offline', 'getaddrinfo')),
        ('resposta_invalida', ('json', 'resposta inválida', 'resposta vazia', 'invalid response')),
        ('arquivo_ausente', ('não encontrado', 'not found', 'no such file', 'pasta existente', 'arquivo ausente')),
        ('midia', ('ffmpeg', 'ffprobe', 'codec', 'decod')),
        ('memoria', ('memória', 'memory', 'memoryerror')),
        ('falta_material', ('materiais', 'nenhum take', 'nenhum pote', 'sem material', 'transcrição')),
        ('fechado_durante', ('foi fechado durante',)),
    )
    return next((label for label, words in checks if any(w in text for w in words)), 'erro_de_processamento')


_QUOTED = re.compile(r'(["“«\'])(?:(?!\1).){2,}?(["”»\'])')


def error_summary(error, limit=120):
    """Mensagem curta para o relatório: tira trechos entre aspas (podem ser falas), caminhos e e-mails."""
    return clean_text(_QUOTED.sub('<texto>', str(error or '')), limit) or None


def _system():
    from . import maquina
    return maquina.system_name()


def _outbox_for_current_editor():
    from . import equipe_auth
    profile = equipe_auth.cached_profile() or {}
    owner = profile.get('id')
    return (owner, OUTBOX.with_name(f'pendentes-{owner}.jsonl')) if isinstance(owner, str) and _UUID.fullmatch(owner) else (None, None)


def record(kind, data=None, *, out=None, project=None, stage=None, when=None, session=None):
    """Grava um evento. Nunca lança erro: medir não pode atrapalhar o trabalho."""
    if kind not in TYPES:
        return None
    if 'unittest' in sys.modules and FOLDER == _DEFAULT_FOLDER:
        return None  # testes automáticos não entram no relatório real
    try:
        payload = clean(data or {})
        raw = json.dumps(payload, ensure_ascii=False)
        if len(raw.encode('utf-8')) > MAX_DATA:
            payload.pop('passos', None)
            payload['truncado'] = True
            if len(json.dumps(payload, ensure_ascii=False).encode('utf-8')) > MAX_DATA:
                payload = {'truncado': True}
        event = {
            'id': str(uuid.uuid4()), 'quando': when or _now(), 'sessao': session or SESSION, 'tipo': kind,
            'etapa': clean_text(stage, 40) if stage else None,
            'projeto_id': project if isinstance(project, str) and _UUID.match(project) else project_id(out),
            'dados': payload, 'versao_app': _version(), 'sistema': _system(),
        }
        line = json.dumps(event, ensure_ascii=False) + '\n'
        _, outbox = _outbox_for_current_editor()
        with LOCK:
            FOLDER.mkdir(parents=True, exist_ok=True)
            month = (FOLDER / ('eventos-' + event['quando'][:7] + '.jsonl'))
            with month.open('a', encoding='utf-8') as stream:
                stream.write(line)
            if outbox is not None:
                with outbox.open('a', encoding='utf-8') as stream:
                    stream.write(line)
        return event
    except Exception:  # noqa: BLE001
        return None


def evento(kind, data=None, **kw):
    return record(kind, data, **kw)


def fase(out, etapa, nome, segundos, extra=None):
    record('fase', dict(extra or {}, fase=nome, segundos=round(float(segundos), 2)), out=out, stage=etapa)


def start_session():
    global _started
    if _started:
        return
    _started = True
    from . import maquina
    record('sessao', {'acao': 'inicio', **maquina.profile()})


# ---------------------------------------------------------------- tarefas (ml_core)

STAGE_OF_KIND = {
    'transcricao': 'transcricao', 'asr': 'transcricao', 'vozes': 'voz', 'amostras': 'voz',
    'deteccao_visual': 'busca_visual', 'visual_preparo': 'takes', 'visual_fresta': 'takes', 'visual_automatico': 'takes',
    'entrega_rapida': 'exportacao', 'entrega_final': 'exportacao',
}


def job_step(job, step):
    """Linha do tempo dos passos de uma tarefa (chamado quando o texto do passo muda)."""
    try:
        timeline = job.__dict__.setdefault('_telemetria_passos', [])
        label = step_label(step)
        if not timeline or timeline[-1][0] != label:
            timeline.append((label, time.time()))
            if len(timeline) > 80:
                del timeline[1:2]
    except Exception:  # noqa: BLE001
        pass


def job_finished(job):
    try:
        steps = getattr(job, '_telemetria_passos', [])
        end = job.finished or time.time()
        timeline = []
        for i, (label, at) in enumerate(steps):
            nxt = steps[i + 1][1] if i + 1 < len(steps) else end
            timeline.append({'passo': label, 'segundos': round(max(0.0, nxt - at), 2)})
        params = job.params or {}
        progress = getattr(job, 'progress', None) or {}
        data = {
            'tipo_tarefa': job.kind, 'titulo': job.title, 'estado': job.status,
            'espera_s': round(max(0.0, (job.started or end) - job.created), 2),
            'duracao_s': round(max(0.0, end - (job.started or end)), 2),
            'erro': error_category(job.error) if job.error else None,
            'parada_esperada': bool(job.error) and error_category(job.error) == 'pendencia_do_editor',
            'erro_resumo': error_summary(job.error) if job.error else None,
            'excecao': (getattr(job, '_telemetria_falha', None) or (None,))[0],
            'excecao_resumo': error_summary((getattr(job, '_telemetria_falha', None) or (None, None))[1]),
            'onde': (getattr(job, '_telemetria_falha', None) or (None, None, None))[2],
            'passos': timeline[-40:],
            'processos': progress.get('processos'), 'nucleos_por_processo': progress.get('nucleos_por_processo'),
            'automatico': bool(params.get('automatico')),
        }
        if job.kind == 'ripagem_automatica' and job.status == 'concluido':
            from . import paradas
            data.update(paradas.outcome(job.result))
        record('tarefa', data, out=params.get('out'), stage=STAGE_OF_KIND.get(job.kind, job.kind))
    except Exception:  # noqa: BLE001
        pass


def demand_stopped(did, kind):
    """A demanda parou antes de ter projeto (falta vídeo, dado, autorização). O id vai embaralhado."""
    from . import paradas
    import hashlib
    record('aviso', {'tipo_aviso': 'parada', 'motivo': paradas.BLOCKS.get(kind, ('outro',))[0],
                     'vsl': hashlib.sha256(str(did).encode()).hexdigest()[:12]}, stage='inicio')


# ---------------------------------------------------------------- eventos da interface

def from_browser(body):
    """Recebe o lote enviado pela interface (cliques, etapas, erros)."""
    events = body.get('eventos') if isinstance(body, dict) else None
    if not isinstance(events, list):
        raise ValueError('Lote inválido.')
    accepted = 0
    projects = {}

    def project_of(folder):
        if not isinstance(folder, str) or not folder:
            return None
        if folder not in projects:
            try:
                candidate = armazenamento.job_folder(folder)
                projects[folder] = project_id(candidate) if armazenamento.is_job(candidate) else None
            except Exception:  # noqa: BLE001
                projects[folder] = None
        return projects[folder]

    for item in events[:300]:
        if not isinstance(item, dict) or item.get('tipo') not in TYPES or item.get('tipo') in ('tarefa', 'fase', 'sessao'):
            continue
        project = project_of(item.get('pasta') or body.get('folder'))
        when = None
        stamp = item.get('quando')
        if isinstance(stamp, str):
            try:
                actual = datetime.now(timezone.utc)
                recorded = datetime.fromisoformat(stamp)
                if recorded.tzinfo and abs((actual - recorded).total_seconds()) <= 86400:
                    when = recorded.astimezone(timezone.utc).isoformat(timespec='milliseconds')
            except ValueError:
                pass
        if record(item['tipo'], item.get('dados') or {}, project=project, stage=item.get('etapa'), when=when):
            accepted += 1
    schedule_sync()
    return {'ok': True, 'recebidos': accepted}


# ---------------------------------------------------------------- envio ao Supabase

def _sync(owner, outbox):
    from . import equipe_auth
    try:
        while True:
            with LOCK:
                if not outbox.exists():
                    return
                lines = outbox.read_text(encoding='utf-8').splitlines()
            batch = []
            for line in lines[:BATCH]:
                try:
                    batch.append(json.loads(line))
                except ValueError:
                    continue
            if batch:
                try:
                    equipe_auth.sync_telemetry(batch, owner=owner)
                except Exception:  # noqa: BLE001 - sem rede ou sem login: tenta na próxima vez
                    return
            with LOCK:
                current = outbox.read_text(encoding='utf-8').splitlines() if outbox.exists() else []
                rest = current[len(lines[:BATCH]):]
                if rest:
                    outbox.write_text('\n'.join(rest) + '\n', encoding='utf-8')
                else:
                    outbox.unlink(missing_ok=True)
                    return
    finally:
        SYNC_LOCK.release()


def schedule_sync():
    try:
        owner, outbox = _outbox_for_current_editor()
    except Exception:  # noqa: BLE001
        return
    if outbox is not None and outbox.exists() and SYNC_LOCK.acquire(blocking=False):
        threading.Thread(target=_sync, args=(owner, outbox), name='ripagem-telemetria', daemon=True).start()


# ---------------------------------------------------------------- leitura local

def local_events(days=60):
    """Eventos gravados neste computador nos últimos `days` dias."""
    limit = datetime.now(timezone.utc).timestamp() - days * 86400
    events = []
    for path in sorted(FOLDER.glob('eventos-*.jsonl')):
        for line in path.read_text(encoding='utf-8').splitlines():
            try:
                event = json.loads(line)
                if datetime.fromisoformat(event['quando']).timestamp() >= limit:
                    events.append(event)
            except (ValueError, KeyError):
                continue
    return events
