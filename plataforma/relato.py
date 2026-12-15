"""Relato de problema de uma VSL: um texto pronto para colar na conversa com o suporte.

Substitui o print da tela. Traz o que é preciso para achar a causa sem pedir mais nada ao editor:
versão, sistema, etapa, a mensagem exata, a próxima ação pedida, as falhas de voz agrupadas
(ex.: "HTTP 401 × 18") e as últimas tarefas do projeto com o erro de cada uma.

Nunca leva chaves, e-mails nem caminhos de arquivos (diagnostico.redact e _no_paths), nem o texto
da transcrição: só contagens. O editor vê o texto inteiro antes de copiar.
"""
import json
import platform
import re
import sys
import time
from collections import Counter
from pathlib import Path

from . import armazenamento as STORAGE, diagnostico

MAX_TEXT = 6000
_PATHS = [
    re.compile(r'(?i)\b[a-z]:[\\/][^\s"\'<>|]*'),                       # C:\Users\..., D:/Videos/...
    re.compile(r'\\\\[^\s"\'<>|]+'),                                    # \\servidor\pasta
    re.compile(r'(?<![\w.])/(?:Users|home|Volumes|mnt|media|private|var|tmp|opt|root)/[^\s"\'<>|]*'),
    re.compile(r'(?<![\w.])~/[^\s"\'<>|]*'),
]


def _no_paths(text):
    for pattern in _PATHS:
        text = pattern.sub('[caminho]', text)
    return text


def clean(text):
    return _no_paths(diagnostico.redact(str(text or '')))


def _version():
    try:
        return (STORAGE.PROJECT / 'VERSION').read_text().strip()
    except OSError:
        return '?'


def _system():
    name = {'Darwin': 'macOS', 'Windows': 'Windows', 'Linux': 'Linux'}.get(platform.system(), platform.system())
    release = platform.mac_ver()[0] if name == 'macOS' else platform.release()
    return f'{name} {release} · {platform.machine()} · Python {sys.version.split()[0]}'


def _gpu():
    try:
        from . import transcricao_gpu as G
        card = G.card()
        if G.kind() == 'mlx':
            return 'Transcrição local: GPU do Mac (MLX)'
        if not card:
            return 'Transcrição local: processador (sem placa NVIDIA)'
        return f"Transcrição local: {'placa de vídeo' if G.active() else 'processador'} · placa {card['nome']}"
    except Exception:  # noqa: BLE001 - o relato nunca falha por causa da placa
        return ''


def _folder(card_id):
    from . import esteira as E
    if card_id.startswith('projeto:'):
        out = STORAGE.job_folder(card_id.split(':', 1)[1])
    else:
        out = E.project_dir(E.load().get(card_id) or {})
    return Path(out) if out and STORAGE.is_job(out) else None


def _voice_failures(raw):
    stored = (raw or {}).get('falhas_voz') or {}
    groups = Counter(clean(error)[:220] for error in stored.values())
    return [f'{text} × {count}' if count > 1 else text for text, count in groups.most_common(5)]


def _plan_summary(out):
    from . import trocas as T
    try:
        plan = T.load(out)
    except (OSError, ValueError, KeyError):
        return []
    rows = plan.get('itens') or []
    approved = [r for r in rows if r.get('aprovado')]
    with_audio = [r for r in approved if (r.get('audio') or {}).get('fit')]
    origins = Counter(r.get('origem') or 'fala' for r in approved)
    lines = [f"Produto antigo: {plan.get('produto') or '(não identificado)'}"
             + (f" · grafias: {plan['produto_aliases']}" if plan.get('produto_aliases') else ''),
             f"Produto novo: {plan.get('produto_novo') or '(não informado)'}",
             f'Falas: {len(rows)} encontradas · {len(approved)} aprovadas · {len(with_audio)} com áudio'
             + (f" · origens {dict(origins)}" if origins else '')]
    if plan.get('somente_valores'):
        lines.append('Tipo: otimização só de preços')
    return lines


def _transcript(out):
    file = Path(out) / 'transcricao_bruta.json'
    if not file.is_file():
        return 'Transcrição: ainda não existe'
    try:
        raw = json.loads(file.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return 'Transcrição: arquivo ilegível'
    words = raw.get('words') or []
    duration = raw.get('audio_duration')
    parts = [f'{len(words)} palavras']
    if isinstance(duration, (int, float)):
        parts.append(f'{duration / 60:.1f} min')
    if raw.get('language_code') or raw.get('language'):
        parts.append(f"idioma {raw.get('language_code') or raw.get('language')}")
    if raw.get('recorte_transcricao'):
        parts.append('só parte da VSL')
    return 'Transcrição: ' + ' · '.join(parts)


def _jobs(out):
    from . import ml_core as M
    mine = [j for j in list(M.JOBS.values()) if str((j.params or {}).get('out') or '') == str(out)]
    mine.sort(key=lambda j: j.created or 0)
    lines = []
    for job in mine[-6:]:
        when = time.strftime('%d/%m %H:%M', time.localtime(job.finished or job.started or job.created))
        line = f'- {when} · {job.title} · {job.status} · {job.step}'
        if job.error:
            line += f' · erro: {job.error}'
        lines.append(clean(line)[:400])
    return lines


def build(card_id):
    """Texto do relato e um resumo para a tela."""
    from . import automatico as AUTO, esteira as E
    item = E.detail(card_id)
    out = _folder(card_id)
    raw = AUTO.load(out) if out else {}
    lines = [f'Ripagem Maker {_version()} · {_system()}', _gpu(),
             f"VSL: {item.get('titulo') or item.get('demanda') or '?'}"
             + (f" · demanda {item['demanda']}" if item.get('demanda') else ''),
             f"Situação: {item.get('status', '?')}" + (f" · etapa {item['fase']}" if item.get('fase') else '')
             + (' · modo automático' if item.get('automatico') else ''),
             f"Mensagem na tela: {item.get('mensagem') or '(nenhuma)'}"]
    action = item.get('acao') or {}
    if action.get('rotulo'):
        lines.append(f"Ação pedida: {action['rotulo']}" + (f" (ou {item['secundaria']['rotulo']})" if item.get('secundaria') else ''))
    if item.get('revisao'):
        lines.append(f"Revisão aberta: {item['revisao'].get('tipo')}")
    if raw:
        lines.append(f"Automático: {raw.get('estado', '?')} · fase {raw.get('fase', '?')}"
                     + (' · pausado pelo editor' if raw.get('pausa_manual') else ''))
        if raw.get('mensagem') and raw.get('mensagem') != item.get('mensagem'):
            lines.append(f"Mensagem gravada: {raw['mensagem']}")
        failures = _voice_failures(raw)
        if failures:
            lines.append(f"Falhas de voz ({len(raw.get('falhas_voz') or {})} falas):")
            lines += [f'- {text}' for text in failures]
    if out:
        lines += _plan_summary(out)
        lines.append(_transcript(out))
        stages = [f"{row.get('rotulo')}{' ✓' if row.get('feito') else ''}" for row in item.get('etapas') or []]
        if stages:
            lines.append('Etapas: ' + ' → '.join(stages))
        jobs = _jobs(out)
        if jobs:
            lines.append('Últimas tarefas:')
            lines += jobs
    lines.append('Gerado em ' + time.strftime('%d/%m/%Y %H:%M'))
    text = clean('\n'.join(line for line in lines if line))[:MAX_TEXT]
    return {'texto': text, 'versao': _version()}
