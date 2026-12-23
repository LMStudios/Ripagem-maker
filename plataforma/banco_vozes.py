"""Banco de vozes: a pessoa que já teve voz pronta em uma VSL usa a mesma voz nas próximas, sem outro clone.

Fica só neste computador (vozes/banco.json): o ID da voz na conta, um vetor que descreve a voz e de qual VSL ela
veio. Nenhum áudio é guardado nem enviado. Antes de reaproveitar, o app confere na conta se a voz ainda existe.
A verificação que o ElevenLabs pede continua com o editor: voz à espera dela não é usada nem clonada de novo.
"""
import json
import threading
import time
from pathlib import Path

import numpy as np

from . import comparar_amostras as CA, ml_core as M, trocas as T

# Medido em três VSLs: pessoas diferentes ficaram em até 0,49 e metades da mesma pessoa, acima de 0,95.
SAME = .80
KEEP_S = 10          # amostra mínima para guardar uma pessoa
HEAR_S = 3           # e para reconhecê-la
MAX = 400
SEED_PROJECTS = 40   # primeira vez: aprende com as VSLs já feitas neste computador
SEED_SECONDS = 60
READY, VERIFY, BLOCKED = 'pronta', 'verificar', 'bloqueada'
LOCK = threading.RLock()


def file():
    return M.WS / 'vozes' / 'banco.json'


def load():
    try:
        data = json.loads(file().read_text(encoding='utf-8'))
        return [e for e in data['vozes'] if e.get('voz') and e.get('vetor')]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []


def save(entries):
    T.write(file(), {'versao': 1, 'vozes': sorted(entries, key=lambda e: e.get('usada') or 0)[-MAX:]})


def _name(out):
    try:
        return str(json.loads((Path(out) / 'projeto.json').read_text(encoding='utf-8')).get('nome') or Path(out).name)
    except (OSError, ValueError, AttributeError):
        return Path(out).name


def _near(entry, vector):
    return float(np.dot(np.array(entry['vetor'], dtype=np.float32), vector))


def remember(out, provider, voice, sample, speaker, situation=READY, origin='clonada', job=None, when=None, library=False):
    """Guarda a voz de uma pessoa. Falha aqui nunca atrapalha a geração: só deixa de lembrar."""
    try:
        path = Path(out) / sample
        if not voice or not CA.available() or not path.is_file() or T.probe(path)['duration'] < KEEP_S:
            return False
        vector = CA.one_person(path, job)
        if vector is None:
            return False  # duas pessoas na mesma amostra: não descreve ninguém
        with LOCK:
            entries = load()
            known = next((e for e in entries if (e['provider'], e['voz']) == (provider, voice) and _near(e, vector) >= SAME), None)
            if known is None:
                known = {'provider': provider, 'voz': voice, 'vetor': [round(float(x), 4) for x in vector], 'origem': origin}
                entries.append(known)
            elif known.get('situacao') == VERIFY and situation == READY:
                known['verificada'] = True
            known.update(situacao=situation, vsl=_name(out), pasta=Path(out).name, speaker=speaker, usada=when or time.time())
            if library:
                known['biblioteca'] = True
            save(entries)
        return True
    except M.Cancelled:
        raise
    except Exception:  # noqa: BLE001
        return False


def refused(provider, voice, situation):
    """O serviço recusou a voz: '' tira do banco (não existe mais ou não serve); os outros ficam anotados."""
    with LOCK:
        entries = load()
        mine = [e for e in entries if (e['provider'], e['voz']) == (provider, voice)]
        if not mine:
            return
        for entry in mine:
            if situation:
                entry['situacao'] = situation
            else:
                entries.remove(entry)
        try:
            save(entries)
        except OSError:
            pass


def seed(provider, job=None, skip=None):
    """Na primeira vez, aprende com as VSLs já feitas: amostra do speaker + voz que gerou as falas dele."""
    from . import armazenamento as STORAGE
    if file().exists() or not CA.available():
        return
    save([])
    started, folders = time.time(), []
    for root in STORAGE.roots('fatiador'):
        try:
            folders += [p.parent.parent for p in root.glob('*/trocas/plano.json')]
        except OSError:
            continue
    dated = []
    for folder in folders:
        try:
            dated.append(((folder / 'trocas/plano.json').stat().st_mtime, folder))
        except OSError:
            continue
    for when, folder in sorted(dated, key=lambda x: -x[0])[:SEED_PROJECTS]:
        if skip is not None and folder == Path(skip):
            continue
        if job is not None and job.cancel:
            raise M.Cancelled()
        if time.time() - started > SEED_SECONDS:
            break
        try:
            plan = json.loads((folder / 'trocas/plano.json').read_text(encoding='utf-8'))
            used = {}
            for row in plan.get('itens') or []:
                audio = row.get('audio') or {}
                if audio.get('fit') and audio.get('voice_id') and audio.get('provider') == provider:
                    used.setdefault(row.get('speaker'), []).append(audio['voice_id'])
            samples = plan.get('samples') or {}
        except (OSError, ValueError, AttributeError, TypeError):
            continue
        for speaker, voices in used.items():
            sample = (samples.get(speaker) or {}).get('arquivo')
            if sample:
                if job is not None:
                    job.step = 'Reconhecendo vozes das VSLs anteriores'
                remember(folder, provider, max(set(voices), key=voices.count), sample, speaker, origin='projeto', job=job, when=when)


def recognise(job, out, samples, speakers, provider, tried=()):
    """(prontas, à espera, bloqueadas): {speaker: voz do banco} para quem o app já conhece.

    tried: vozes que o serviço já recusou nesta VSL; não são usadas de novo sem o editor.
    """
    ready, waiting, blocked = {}, {}, {}
    try:
        seed(provider, job, skip=out)
        entries = [e for e in load() if e['provider'] == provider]
        if not entries or not CA.available():
            return ready, waiting, blocked
        found = {}
        for speaker in sorted(speakers):
            path = Path(out) / ((samples.get(speaker) or {}).get('arquivo') or '-')
            if not path.is_file() or T.probe(path)['duration'] < HEAR_S:
                continue
            vector = CA.voice(path, job)
            if vector is None:
                continue
            alike = [(e, _near(e, vector)) for e in entries]
            alike = [e | {'nota': round(note, 2)} for e, note in alike if note >= SAME]
            if alike:
                # A VSL mais recente primeiro; dentro dela, a voz feita da amostra mais parecida.
                last = {}
                for e in alike:
                    last[e.get('pasta')] = max(last.get(e.get('pasta'), 0), e.get('usada') or 0)
                found[speaker] = sorted(alike, key=lambda e: (-last[e.get('pasta')], -e['nota'], -(e.get('usada') or 0)))
        if not found:
            return ready, waiting, blocked
        from . import vozes as V
        ids = {e['voz'] for rows in found.values() for e in rows if e.get('situacao') != BLOCKED}
        account = V.voice_status(provider, ids) if ids else {}
        for voice in ids - account.keys():
            refused(provider, voice, '')  # apagada da conta
        for speaker, rows in found.items():
            here = [e | {'nome': account[e['voz']]['nome']} for e in rows if e['voz'] in account]
            good = next((e for e in here if not account[e['voz']]['verificar'] and e['voz'] not in tried), None)
            held = next((e for e in here if account[e['voz']]['verificar'] or e.get('situacao') == VERIFY), None)
            stop = next((e for e in rows if e.get('situacao') == BLOCKED), None)
            if good:
                ready[speaker] = good
            elif held:
                waiting[speaker] = held
            elif stop:
                blocked[speaker] = stop
        return ready, waiting, blocked
    except M.Cancelled:
        raise
    except Exception:  # noqa: BLE001 - sem rede ou sem permissão de listar vozes: segue como antes do banco
        return {}, {}, {}
