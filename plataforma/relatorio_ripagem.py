"""Relatório local e fila de sincronização por editor, sem mídias ou caminhos no resumo remoto."""
import hashlib
import json
import math
import os
import platform
import re
import threading
import time
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import armazenamento, projetos
from .diagnostico import atomic_text

OUTBOX = armazenamento.PROJECT / 'plataforma/workspace/relatorios_pendentes'
LOCK = threading.RLock()
SYNC_LOCK = threading.Lock()
MAX_MS = 30 * 24 * 60 * 60 * 1000
REPORT = 'relatorio_ripagem.json'
STAGES = {
    'transcricao': 'transcricao', 'vozes': 'voz', 'deteccao_visual': 'busca_visual',
    'visual_preparo': 'takes', 'visual_fresta': 'takes', 'visual_automatico': 'takes',
    'entrega_rapida': 'exportacao', 'entrega_final': 'exportacao',
    # Avatar HeyGen é parte da etapa de takes (o resumo remoto só aceita as etapas já conhecidas).
    'avatar': 'takes', 'heygen': 'takes', 'cena': 'takes',
}
FEEDBACK_STAGES = set(STAGES.values()) | {'legenda', 'outro'}
# Etapas exibidas na lista de projetos -> etapa do contrato. 'Entregue' na lista significa XML gerado;
# ele só vira 'entregue' quando o XML é salvo (medição encerrada).
PROJECT_STAGES = {'Transcrição': 'transcricao', 'Falas': 'falas', 'Takes / entrega': 'takes', 'Entregue': 'entrega'}
FEATURES = ('automatico', 'clonagem', 'gemini_forma', 'gemini_uso', 'troca_forma')
VIDEO_MAX_MS = 2592000000
BACKFILL = armazenamento.PROJECT / 'plataforma/workspace/relatorios_backfill.json'
BACKFILL_MAX = 500
BACKFILL_LOCK = threading.Lock()
BACKFILL_RUNNING = set()
TOUCH_LOCK = threading.Lock()
TOUCH_PENDING = set()
TOUCH_DELAY_S = 2.0


def _read(path, default=None):
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else default
    except (OSError, ValueError):
        return default


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_text(path, json.dumps(data, ensure_ascii=False, indent=2))


def _timestamp():
    return datetime.now(timezone.utc).isoformat()


def review_decisions(out):
    path = Path(out) / 'trocas' / 'decisoes_revisao.json'
    return _read(path, {}).get('itens', [])


def record_review_decisions(out, decisions):
    if not decisions:
        return
    from .identidade_entrega import clock
    path = Path(out) / 'trocas' / 'decisoes_revisao.json'
    with LOCK:
        timestamp = _timestamp()
        events = [dict(decision, decidido_em=timestamp,
                       timecode_inicio=clock(decision['inicio_ms'] / 1000),
                       timecode_fim=clock(decision['fim_ms'] / 1000))
                  for decision in decisions]
        _write(path, {'itens': review_decisions(out) + events})


def record_voice_failure(out, row, spoken, provider, model, stage, message):
    from .diagnostico import redact
    path = Path(out) / 'trocas' / 'falhas_geracao_voz.json'
    event = {'id_fala': row['id'], 'inicio_ms': row['inicio_ms'], 'fim_ms': row['fim_ms'],
             'texto': spoken, 'speaker': row['speaker'], 'servico': provider, 'modelo': model,
             'fase': stage, 'erro': redact(message)[:600], 'quando': _timestamp()}
    status = re.search(r'HTTP\s+(\d{3})', message)
    event['http'] = int(status[1]) if status else None
    with LOCK:
        data = _read(path, {'itens': []})
        data['itens'].append(event)
        _write(path, data)


def voice_failure_events(out):
    path = Path(out) / 'trocas' / 'falhas_geracao_voz.json'
    return _read(path, {}).get('itens', [])


def voice_failures(out):
    from .identidade_entrega import clock
    events = voice_failure_events(out)
    groups = {}
    terms = {}
    causes = {}
    for event in events:
        words = re.findall(r'[^\W_]+', event['texto'].casefold())
        key = (event['id_fala'], ' '.join(words))
        groups.setdefault(key, []).append(event)
        cause = (event['servico'], event['modelo'], event['fase'], event['http'], event['erro'])
        causes.setdefault(cause, set()).add(event['id_fala'])
        for phrase in {' '.join(words[i:i + 2]) for i in range(len(words) - 1)}:
            terms.setdefault(phrase, set()).add(event['id_fala'])
    repeated = []
    for failures in groups.values():
        if len(failures) < 2:
            continue
        last = failures[-1]
        repeated.append({'id_fala': last['id_fala'], 'timecode': clock(last['inicio_ms'] / 1000),
                         'texto': last['texto'], 'falhas': len(failures),
                         'erros': list(dict.fromkeys(f['erro'] for f in failures))})
    expressions = sorted(((phrase, ids) for phrase, ids in terms.items() if len(ids) >= 2),
                         key=lambda group: (-len(group[1]), group[0]))
    return {'total_falhas': len(events), 'falas_reincidentes': sorted(repeated, key=lambda r: -r['falhas']),
            'expressoes_em_comum': [{'texto': phrase, 'falas': len(ids)} for phrase, ids in expressions[:20]],
            'falhas_em_varias_falas': [
                {'servico': service, 'modelo': model, 'fase': phase, 'http': http, 'erro': error, 'falas': len(ids)}
                for (service, model, phase, http, error), ids in causes.items() if len(ids) >= 2
            ],
            'falhas': events,
            'nota': 'Palavras em comum indicam coincidência entre os textos. O erro do serviço é registrado separadamente.'}


def _milliseconds(seconds):
    if not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds < 0:
        return None
    return min(MAX_MS, round(seconds * 1000))


def record_operation(out, identifier, kind, status, seconds, *, inicio=None, repeticao=False):
    stage = STAGES.get(kind)
    if not stage or not out or status not in ('concluido', 'erro', 'cancelado'):
        return
    out = Path(out).resolve()
    if not armazenamento.is_job(out):
        return
    path = out / 'trocas/metricas_ripagem.json'
    with LOCK:
        operations = _read(path, {})
        started = round(inicio * 1000) if isinstance(inicio, (int, float)) and math.isfinite(inicio) else None
        operations[str(identifier)] = {'etapa': stage, 'estado': status, 'duracao_ms': _milliseconds(seconds),
                                       'inicio_ms': started, 'retrabalho': bool(repeticao)}
        _write(path, operations)


def _metrics(out):
    operations = _read(out / 'trocas/metricas_ripagem.json', {})
    durations = {}
    failures = {}
    rework = []
    for operation in operations.values():
        if not isinstance(operation, dict) or operation.get('etapa') not in STAGES.values():
            continue
        stage, elapsed = operation['etapa'], operation.get('duracao_ms')
        if isinstance(elapsed, int) and 0 <= elapsed <= MAX_MS:
            durations[stage] = min(MAX_MS, durations.get(stage, 0) + elapsed)
        if operation.get('estado') == 'erro':
            failures[stage] = failures.get(stage, 0) + 1
        start = operation.get('inicio_ms')
        if operation.get('retrabalho') and isinstance(start, int) and isinstance(elapsed, int) and elapsed >= 0:
            rework.append((start, start + elapsed))
    return durations, failures, len(operations), _union(rework) if rework else None


def _union(intervals):
    """Duração coberta por intervalos que podem se sobrepor, sem contar o mesmo trecho duas vezes."""
    total = 0
    previous = 0
    for a, b in sorted(intervals):
        total += max(0, b - max(a, previous))
        previous = max(previous, b)
    return min(MAX_MS, total)


def _waiting(out):
    """Tempo em que alguma tarefa automática (transcrição, vozes, busca visual, exportação) estava rodando.

    Tarefas paralelas contam uma vez só. Operações antigas, gravadas sem o instante de início,
    ficam de fora; sem nenhuma medição, o valor continua desconhecido (None).
    """
    intervals = []
    for operation in _read(out / 'trocas/metricas_ripagem.json', {}).values():
        if not isinstance(operation, dict) or operation.get('etapa') not in STAGES.values():
            continue
        start, elapsed = operation.get('inicio_ms'), operation.get('duracao_ms')
        if isinstance(start, int) and isinstance(elapsed, int) and 0 <= elapsed <= MAX_MS:
            intervals.append((start, start + elapsed))
    return _union(intervals) if intervals else None


def _visuals(out):
    from . import conferencia_visual
    try:
        state = conferencia_visual.summary(out)
    except (ValueError, OSError, KeyError):
        return {}, 0
    a, c = state['aparicoes'], state['cobertura']
    return ({
        'sugeridas': max(0, a.get('total', 0) - a.get('manuais', 0)),
        'aprovadas': a.get('aprovadas', 0), 'descartadas': a.get('descartadas', 0),
        'manuais': a.get('manuais', 0), 'marcadas': c.get('aparicoes_marcadas', 0),
    }, c.get('frestas', 0) + c.get('marcadas', 0))


def _queue(summary):
    path = OUTBOX / summary['usuario'] / (summary['projeto_id'] + '.json')
    _write(path, summary)


def _product(value):
    text = ''.join(char for char in str(value or '') if unicodedata.category(char) != 'Cc')
    text = re.sub(r'\s+', ' ', text).strip()[:120].strip()
    return text or None


def _oldest_file_time(out):
    times = []
    for name in ('transcricao_bruta.json', 'trocas/plano.json', projetos.META):
        try:
            times.append((Path(out) / name).stat().st_mtime)
        except OSError:
            pass
    return min(times) if times else None


def _started(meta, out=None):
    value = meta.get('criado')
    try:
        moment = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        moment = None
    if moment is None and out is not None:
        # Pastas antigas sem 'criado': a data do arquivo mais antigo do projeto, nunca a hora do envio.
        oldest = _oldest_file_time(out)
        moment = datetime.fromtimestamp(oldest).astimezone() if oldest else None
    if moment is None:
        return None
    # A meta grava a hora local sem fuso; o fuso do computador completa a data.
    moment = moment.astimezone() if moment.tzinfo is None else moment
    return moment.isoformat() if 2000 <= moment.year <= 2100 else None


def _video_ms(out):
    # Só o número da duração: a transcrição (texto do roteiro) nunca entra no resumo.
    try:
        text = (out / 'transcricao_bruta.json').read_text(encoding='utf-8')
    except (OSError, UnicodeError):
        return None
    found = re.findall(r'"audio_duration"\s*:\s*([0-9]+(?:\.[0-9]+)?)', text)
    if not found:
        return None
    value = round(float(found[-1]) * 1000)
    return value if 0 <= value <= VIDEO_MAX_MS else None


def _cloned(plan):
    # Clonagem: algum áudio gerado tem voz de um speaker sem ID de voz informado, com amostra preparada e
    # clonagem autorizada nas preferências salvas (é o caminho em que vozes.generate clona). Sem os três sinais, 0.
    preferences = plan.get('preferencias_voz') if isinstance(plan.get('preferencias_voz'), dict) else {}
    voices = preferences.get('voices') if isinstance(preferences.get('voices'), dict) else {}
    samples = plan.get('samples') if isinstance(plan.get('samples'), dict) else {}
    if preferences.get('autoriza_clonagem') is not True:
        return False
    for row in plan.get('itens') or []:
        audio = row.get('audio') if isinstance(row, dict) else None
        if not isinstance(audio, dict) or not audio.get('voice_id'):
            continue
        speaker = row.get('speaker')
        if speaker in samples and not voices.get(speaker):
            return True
    return False


def _features(out, plan):
    features = dict.fromkeys(FEATURES, 0)
    # automatico: o modo automático foi configurado neste projeto (trocas/automatico.json com configuração).
    auto = _read(out / 'trocas/automatico.json', {})
    features['automatico'] = int(isinstance(auto.get('config'), dict))
    # gemini_uso: a varredura do modo de uso pelo Gemini analisou pelo menos uma parte do roteiro.
    usage = _read(out / 'trocas/gemini_uso.json', {})
    features['gemini_uso'] = int(isinstance(usage.get('lotes'), int) and usage['lotes'] > 0)
    if isinstance(plan, dict):
        # troca_forma: o plano tem troca de forma ativa.
        features['troca_forma'] = int(isinstance(plan.get('forma'), dict) and plan['forma'].get('ativo') is True)
        rows = [row for row in plan.get('itens') or [] if isinstance(row, dict)]
        # gemini_forma: alguma fala recebeu a adaptação do Gemini (marca forma_ia_aplicada no plano).
        features['gemini_forma'] = int(any(row.get('forma_ia_aplicada') is True for row in rows))
        features['clonagem'] = int(_cloned(plan))
    return features


def project_fields(out, *, meta=None, report=None, delivered=False, legacy=False):
    """Campos de acompanhamento do projeto: nomes de produto, forma, etapa, datas e recursos. Sem caminhos nem roteiro."""
    out = Path(out)
    meta = projetos.read_meta(out) if meta is None else meta
    plan = _read(out / 'trocas/plano.json')
    plan = plan if isinstance(plan, dict) else None
    source = plan or {}
    form = source.get('forma') if isinstance(source.get('forma'), dict) else {}
    active = form.get('ativo') is True
    shape = {key: value if active and isinstance(value, str) and re.fullmatch(r'[a-z_]{1,30}', value) else None
             for key, value in (('forma_origem', form.get('origem')), ('forma_destino', form.get('destino')))}
    summary = (report or {}).get('resumo') or {}
    stage = projetos.plan_stage(plan)
    # Projeto antigo (backfill) com XML já gerado foi entregue fora da medição: não pode virar 'em andamento' parado.
    delivered = delivered or bool(meta.get('ultimo_xml_salvo_por')) or bool(summary.get('entregue_em')) or (legacy and stage == 'Entregue')
    return {
        'produto_original': _product(source.get('produto') or meta.get('produto')),
        'produto_novo': _product(source.get('produto_novo') or meta.get('produto_novo')),
        **shape,
        'etapa': 'entregue' if delivered else PROJECT_STAGES[stage],
        'iniciado_em': _started(meta, out),
        'duracao_video_ms': _video_ms(out),
        'recursos': _features(out, plan),
    }


def _signature(fields, activity=None):
    return hashlib.sha256(json.dumps([fields, activity], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _activity_day(out):
    # Dia da última edição do plano: reenviar uma vez por dia de trabalho mantém 'atualizado_em' fiel à atividade.
    try:
        return datetime.fromtimestamp((Path(out) / 'trocas/plano.json').stat().st_mtime).date().isoformat()
    except OSError:
        return None


def _other_author(meta, owner):
    # Evidência de que o projeto é de outro editor: criou o projeto ou salvou um XML.
    saved_by = meta.get('ultimo_xml_salvo_por') if isinstance(meta.get('ultimo_xml_salvo_por'), dict) else {}
    return any(value and value != owner for value in (meta.get('criado_por'), saved_by.get('usuario')))


def _claim(out, meta, owner):
    """Grava projeto_id/criado_por sem mudar a data do projeto.json (a lista de projetos ordena por ela)."""
    meta_path = Path(out) / projetos.META
    try:
        stamp = meta_path.stat().st_mtime
    except OSError:
        stamp = _oldest_file_time(out)
    meta = projetos.write_meta(out, projeto_id=meta.get('projeto_id') or str(uuid.uuid4()), criado_por=meta.get('criado_por') or owner)
    if stamp:
        try:
            os.utime(meta_path, (stamp, stamp))
        except OSError:
            pass
    return meta


def _base_summary(project_id, owner):
    return {
        'projeto_id': project_id, 'usuario': owner, 'tempo_ripagem_ms': None, 'medicao_completa': False,
        'espera_ms': None, 'retrabalho_ms': None, 'fora_app_ms': None,
        'versao_app': (armazenamento.PROJECT / 'VERSION').read_text(encoding='utf-8').strip(),
        'feedback_etapa': None, 'entregue_em': None, 'revisao': 0,
        'sistema': {'Darwin': 'macOS', 'Windows': 'Windows', 'Linux': 'Linux'}.get(platform.system(), 'Outro'),
    }


def progress(out, profile, *, legacy=False, claim_unsigned=True):
    """Resumo de projeto em andamento. Só enfileira quando os campos do projeto mudaram desde o último envio.

    Autoria: o projeto é de quem o criou (ou do primeiro editor que trabalhou nele, se for anterior ao login).
    Nunca toma um projeto com sinal de outro editor (criado_por ou XML salvo por outra conta)."""
    if not profile or not profile.get('id'):
        return False
    out = Path(out)
    owner = profile['id']
    with LOCK, projetos.LOCK:
        meta = projetos.read_meta(out)
        path = out / REPORT
        report = _read(path, {})
        summary = report.get('resumo')
        if summary and summary.get('usuario') != owner:
            return False
        if not summary and _other_author(meta, owner):
            return False
        if not summary and not meta.get('criado_por') and not claim_unsigned:
            return False
        if not meta.get('projeto_id') or not meta.get('criado_por'):
            meta = _claim(out, meta, owner)
        fields = project_fields(out, meta=meta, report=report, legacy=legacy)
        signature = _signature(fields, _activity_day(out))
        if summary and report.get('assinatura_projeto') == signature:
            return False
        if not summary:
            summary = _base_summary(meta['projeto_id'], owner)
            report['origem'] = 'andamento'
        summary = dict(summary, **fields)
        summary['revisao'] = summary.get('revisao', 0) + 1
        report.update(resumo=summary, assinatura_projeto=signature)
        _write(path, report)
        _queue(summary)
    schedule_sync(owner)
    return True


def touch(out, profile, delay=TOUCH_DELAY_S):
    """Gancho das ações de edição: agrupa chamadas e roda progress fora da requisição. Nunca levanta erro."""
    try:
        if not out or not profile or not profile.get('id'):
            return
        key = str(Path(out).resolve())
        with TOUCH_LOCK:
            if key in TOUCH_PENDING:
                return
            TOUCH_PENDING.add(key)

        def run():
            try:
                time.sleep(delay)
                # Libera antes de ler o plano: uma edição que chegue durante o envio agenda outro.
                with TOUCH_LOCK:
                    TOUCH_PENDING.discard(key)
                progress(out, profile)
            except Exception:
                with TOUCH_LOCK:
                    TOUCH_PENDING.discard(key)
        threading.Thread(target=run, name='ripagem-andamento', daemon=True).start()
    except Exception:
        pass


def _recent_first(folder):
    try:
        return -max((folder / name).stat().st_mtime for name in ('trocas/plano.json', 'transcricao_bruta.json')
                    if (folder / name).exists())
    except (OSError, ValueError):
        return 0


def _backfill_run(profile, limit):
    owner = profile['id']
    try:
        count = 0
        with BACKFILL_LOCK:
            # Projetos sem autor só são assumidos se nenhuma outra conta já usou este computador.
            alone = not (set(_read(BACKFILL, {})) - {owner})
        for folder in sorted(projetos.all_projects(), key=_recent_first):
            if count >= limit:
                break
            meta = projetos.read_meta(folder)
            if _other_author(meta, owner) or (not meta.get('criado_por') and not alone):
                continue
            count += 1
            try:
                progress(folder, profile, legacy=True, claim_unsigned=alone)
            except (OSError, ValueError, KeyError, TypeError):
                continue
        with BACKFILL_LOCK:
            done = _read(BACKFILL, {})
            done[owner] = {'quando': _timestamp(), 'projetos': count}
            _write(BACKFILL, done)
    except OSError:
        pass
    finally:
        with BACKFILL_LOCK:
            BACKFILL_RUNNING.discard(owner)


def backfill(profile, limit=BACKFILL_MAX):
    """Reenvia uma vez por perfil os projetos locais (até `limit`), em thread. Devolve a thread ou None."""
    if not profile or not profile.get('id'):
        return None
    owner = profile['id']
    with BACKFILL_LOCK:
        if owner in BACKFILL_RUNNING or owner in _read(BACKFILL, {}):
            return None
        BACKFILL_RUNNING.add(owner)
    thread = threading.Thread(target=_backfill_run, args=(dict(profile), limit), name='ripagem-relatorios-backfill', daemon=True)
    thread.start()
    return thread


def saved(out, profile, studio, applied):
    """Primeiro XML fixa autor e duração; novas versões alimentam o mesmo relatório."""
    if not profile or not studio.get('medicao_encerrada'):
        return
    out = Path(out)
    with LOCK:
        meta = projetos.read_meta(out)
        path = out / REPORT
        old = _read(path, {})
        # Primeira entrega: não há resumo ou ele foi criado em andamento. Tempo, medição e entregue_em ficam fixos
        # a partir daqui; resumos antigos (anteriores a entregue_em) não recebem uma data inventada.
        first = not old.get('resumo') or old.get('origem') == 'andamento'
        # O relatório é do editor responsável pelo projeto (quem o criou). Se outro editor salvar a entrega neste
        # computador, ela entra no mesmo relatório (um projeto = uma linha no banco, autor imutável) e sincroniza
        # quando o responsável entrar.
        summary = dict(old.get('resumo') or _base_summary(meta['projeto_id'], profile['id']))
        if first:
            summary.update(tempo_ripagem_ms=_milliseconds(studio['app_min'] * 60) if studio['app_min'] is not None else None,
                           medicao_completa=studio['completa'], entregue_em=_timestamp())
            old.pop('origem', None)
        fields = project_fields(out, meta=meta, report=old, delivered=True)
        summary.update(fields)
        old['assinatura_projeto'] = _signature(fields, _activity_day(out))
        stages, failures, attempts, rework = _metrics(out)
        visuals, gaps = _visuals(out)
        summary.update(revisao=summary.get('revisao', 0) + 1, etapas_ms=stages, tentativas=attempts, retrabalho_ms=rework, espera_ms=_waiting(out), falhas=sum(failures.values()),
                       xml_revisao=studio.get('xml_de_revisao', False), pendencias_visuais=gaps, visuais=visuals)
        event = {'usuario': profile['id'], 'xml': Path(studio['xml_salvo']).name, 'quando': _timestamp()}
        old.update(resumo=summary, falhas_por_etapa=failures, codigo_aplicado=applied, ultimo_salvamento=event)
        decisions = review_decisions(out)
        if decisions:
            old['decisoes_revisao'] = decisions
        # Paradas da esteira e retornos da revisão: só no relatório local (o banco não tem esta coluna).
        from . import ciclo_revisao as CR
        quality = CR.load(out)
        if any(quality.values()):
            old['qualidade'] = quality
        summary['qualidade'] = CR.counts(out)
        voice = voice_failures(out)
        if voice['total_falhas']:
            old['falhas_geracao_voz'] = voice
        _write(path, old)
        _queue(summary)
    schedule_sync(summary['usuario'])


def read(out, profile):
    report = _read(Path(out) / REPORT)
    if not report or report.get('origem') == 'andamento':
        raise ValueError('Salve um XML deste projeto para criar o relatório.')
    if report['resumo']['usuario'] != profile['id'] and profile['funcao'] != 'administrador':
        raise PermissionError('O relatório pertence ao editor responsável por este projeto.')
    return report


def feedback(out, profile, body):
    with LOCK:
        report = read(out, profile)
        summary = report['resumo']
        if summary['usuario'] != profile['id']:
            raise PermissionError('Só o editor responsável por este projeto pode registrar o feedback.')
        stage = body.get('etapa') or None
        if stage is not None and stage not in FEEDBACK_STAGES:
            raise ValueError('Escolha uma etapa válida.')
        mins = body.get('minutos')
        if mins is not None and (isinstance(mins, bool) or not isinstance(mins, (int, float)) or not math.isfinite(mins) or not 0 <= mins <= MAX_MS / 60_000):
            raise ValueError('Informe os minutos de trabalho externo.')
        comment = body.get('comentario', '')
        if not isinstance(comment, str) or len(comment) > 1000:
            raise ValueError('Use até 1000 caracteres na observação.')
        report['observacao_local'] = comment.strip()
        summary.update(revisao=summary.get('revisao', 0) + 1, feedback_etapa=stage, fora_app_ms=round(mins * 60_000) if mins is not None else None)
        _write(Path(out) / REPORT, report)
        _queue(summary)
    schedule_sync(profile['id'])
    return report


def refresh_quality(out):
    """Retorno novo da revisão depois da entrega: atualiza as contagens do relatório e reenvia."""
    from . import ciclo_revisao as CR
    with LOCK:
        path = Path(out) / REPORT
        report = _read(path)
        summary = (report or {}).get('resumo')
        if not summary or report.get('origem') == 'andamento' or not summary.get('usuario'):
            return False
        quality = CR.counts(out)
        if summary.get('qualidade') == quality:
            return False
        summary.update(qualidade=quality, revisao=summary.get('revisao', 0) + 1)
        report['qualidade'] = CR.load(out)
        _write(path, report)
        _queue(summary)
    schedule_sync(summary['usuario'])
    return True


def _sync(owner):
    from . import equipe_auth
    try:
        for path in sorted((OUTBOX / owner).glob('*.json'))[:30]:
            pending = _read(path)
            if not pending or pending.get('usuario') != owner:
                continue
            try:
                equipe_auth.sync_report(pending)
            except equipe_auth.AuthError:
                return
            with LOCK:
                if _read(path) == pending:
                    path.unlink(missing_ok=True)
    finally:
        SYNC_LOCK.release()


def schedule_sync(owner):
    if not owner:
        return
    to_send = next((OUTBOX / owner).glob('*.json'), None)
    if to_send and SYNC_LOCK.acquire(blocking=False):
        threading.Thread(target=_sync, args=(owner,), name='ripagem-relatorios', daemon=True).start()
