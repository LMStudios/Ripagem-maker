"""Explicitly replace a WAV referenced by the latest exported Premiere sequence."""
import json
import shutil
import uuid
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

from . import trocas as T


def _file(out, relative, directory, suffix):
    if not isinstance(relative, str):
        raise ValueError('Arquivo da entrega não localizado.')
    path = out / relative
    root = out / directory
    if path.suffix.lower() != suffix or not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError('Arquivo da entrega não localizado na pasta do projeto.')
    return path


def _find(out, plan, row):
    candidates = []
    for delivery in (plan.get('entrega'), plan.get('entrega_revisao')):
        if not delivery:
            continue
        try:
            xml = _file(out, delivery.get('xml'), 'trocas', '.xml')
            manifest = _file(out, delivery.get('json'), 'trocas', '.json')
            data = json.loads(manifest.read_text())
            entry = next((r for r in data['itens'] if r['id'] == row['id']), None)
            if not entry or (entry['inicio_ms'], entry['fim_ms']) != (row['inicio_ms'], row['fim_ms']):
                continue
            linked = _file(out, entry['audio'].get('fit'), 'trocas/encaixados', '.wav')
            url = T.premiere_file_uri(linked.resolve().as_uri())
            if not any(node.text == url for node in ET.parse(xml).iter('pathurl')):
                continue
            candidates.append((xml.stat().st_mtime_ns, xml, manifest, linked, data))
        except (OSError, ValueError, TypeError, KeyError, ET.ParseError):
            continue
    return max(candidates, key=lambda item: item[0], default=None)


def _context(out, rowid, expected):
    plan = T.load(out)
    row = next((r for r in plan['itens'] if r['id'] == rowid), None)
    audio = (row or {}).get('audio') or {}
    if not row or not audio.get('aprovado') or audio.get('fit') != expected or audio.get('texto_hash') != T.digest([row['novo'], row['speaker']]):
        raise ValueError('Ouça e aprove a gravação atual desta fala antes de atualizar o Premiere.')
    media = _find(out, plan, row)
    if not media:
        raise ValueError('A fala não tem um WAV vinculado em uma entrega salva deste projeto.')
    _, xml, manifest, linked, report = media
    replacement = _file(out, audio['fit'], 'trocas/encaixados', '.wav')
    if replacement.resolve() == linked.resolve():
        raise ValueError('O WAV desta fala já é o arquivo vinculado à entrega.')
    if any(r['id'] != rowid and (r.get('audio') or {}).get('fit') == str(linked.relative_to(out)) for r in report['itens']):
        raise ValueError('O mesmo WAV é usado por outras falas desta sequência. Salve a correção como nova versão.')
    return plan, row, replacement, xml, manifest, linked, report


def _formats(old, new):
    before, after = old.getparams(), new.getparams()
    if before[:3] != after[:3] or before.comptype != 'NONE' or after.comptype != 'NONE':
        raise ValueError('O formato ou os canais do WAV mudaram. Salve a correção como nova versão.')
    if after.nframes > before.nframes:
        raise ValueError('O áudio novo passa da duração do clipe já editado. Ajuste o corte no Premiere ou gere outro XML.')
    return before, after


def status(out, rowid, expected):
    out = Path(out)
    with T.LOCK:
        try:
            _, _, replacement, xml, _, linked, _ = _context(out, rowid, expected)
            with wave.open(str(linked), 'rb') as old, wave.open(str(replacement), 'rb') as new:
                _formats(old, new)
            return {'disponivel': True, 'xml': xml.name, 'wav': linked.name, 'entrega': str(xml.relative_to(out))}
        except (ValueError, OSError, wave.Error, EOFError) as error:
            return {'disponivel': False, 'motivo': str(error)}


def replace(out, rowid, expected, delivery):
    out = Path(out)
    with T.LOCK:
        plan, row, replacement, xml, manifest, linked, report = _context(out, rowid, expected)
        if delivery != str(xml.relative_to(out)):
            raise ValueError('A entrega mudou. Confira o WAV vinculado novamente antes de substituir.')
        archive = out / 'trocas' / 'backups' / 'premiere'
        archive.mkdir(parents=True, exist_ok=True)
        backup = archive / f'{linked.stem}_{uuid.uuid4().hex[:12]}.wav'
        temporary = linked.with_name(f'.{uuid.uuid4().hex}.tmp')
        linked_relative = str(linked.relative_to(out))
        backup_relative = str(backup.relative_to(out))
        replaced = False
        original_report = json.loads(manifest.read_text())
        try:
            with wave.open(str(linked), 'rb') as old, wave.open(str(replacement), 'rb') as new:
                before, after = _formats(old, new)
                with wave.open(str(temporary), 'wb') as stream:
                    stream.setparams(before)
                    remaining = after.nframes
                    while remaining:
                        frames = min(remaining, 8192)
                        chunk = new.readframes(frames)
                        if len(chunk) != frames * before.nchannels * before.sampwidth:
                            raise ValueError('WAV novo incompleto. A gravação vinculada foi preservada.')
                        stream.writeframesraw(chunk)
                        remaining -= frames
                    remaining = before.nframes - after.nframes
                    silence = b'\x80' if before.sampwidth == 1 else b'\x00'
                    while remaining:
                        frames = min(remaining, 8192)
                        stream.writeframesraw(silence * frames * before.nchannels * before.sampwidth)
                        remaining -= frames
            shutil.copy2(linked, backup)
            try:
                temporary.replace(linked)
            except PermissionError as error:
                raise ValueError('O WAV está em uso ou sem permissão de gravação. Feche o projeto no Premiere e tente novamente.') from error
            replaced = True
            for old_audio in row.get('historico_audio', []):
                if old_audio.get('fit') == linked_relative:
                    old_audio['fit'] = backup_relative
            event = {'id': rowid, 'inicio_ms': row['inicio_ms'], 'speaker': row['speaker'],
                     'anterior': backup_relative, 'atual': linked_relative, 'xml': xml.name}
            row['audio'].update(fit=linked_relative, substituiu_audio=backup_relative,
                                atualizacao_premiere=event)
            report.setdefault('audios_atualizados_no_premiere', []).append(event)
            T.write(manifest, report)
            T.write(T.plan_path(out), plan)
        except Exception:
            if replaced:
                shutil.copyfile(backup, temporary)
                temporary.replace(linked)
                T.write(manifest, original_report)
            elif backup.exists():
                backup.unlink()
            raise
        finally:
            temporary.unlink(missing_ok=True)
        return {'plano': plan, 'wav': linked.name}
