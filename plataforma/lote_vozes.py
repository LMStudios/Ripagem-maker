"""Ferramenta avulsa: gera uma lista de falas de uma vez, com voz existente ou clonada de uma amostra.

Cada linha da lista vira um MP3 numerado. O estado fica em lote.json na pasta da sessão, para que
frases com erro ou escolhidas possam ser refeitas sem gerar (e cobrar) o lote inteiro de novo.
A chave do serviço nunca é gravada: é lida do cofre e capturada apenas pela função do job.
"""
import json
import re
import subprocess
import unicodedata
import zipfile
from pathlib import Path

from . import banco_vozes as BV
from . import credenciais as C
from . import ml_core as M
from . import vozes as V

STATE = 'lote.json'
MAX_LINES = 300
LIMITS = {'elevenlabs': 5000, 'eleven_v3': 3000, 'minimax': 5000}
NAMED = re.compile(r'^\s*\[([^\[\]]{1,60})\]\s*(.+)$')
VOICE_ID = re.compile(r'[A-Za-z0-9_-]{1,256}')
SAMPLE_MAX_S = 180


def slug(text, size=40):
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode()
    text = re.sub(r'[^A-Za-z0-9]+', '_', text).strip('_')
    return text[:size].rstrip('_') or 'fala'


def parse(text):
    """Uma fala por linha. Linhas vazias são ignoradas; '[nome] texto' define o nome do arquivo."""
    if not isinstance(text, str):
        raise ValueError('Cole a lista de falas, uma por linha.')
    items = []
    for line in text.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        line = ' '.join(line.split())
        if not line:
            continue
        match = NAMED.match(line)
        name, speech = (match.group(1).strip(), match.group(2).strip()) if match else ('', line)
        if speech:
            items.append({'nome': name, 'texto': speech})
    if not items:
        raise ValueError('Cole pelo menos uma fala (uma por linha).')
    if len(items) > MAX_LINES:
        raise ValueError(f'A lista tem {len(items)} falas. Envie no máximo {MAX_LINES} por vez.')
    return items


def limit(provider, model):
    return LIMITS['eleven_v3'] if model == 'eleven_v3' else LIMITS[provider]


def file_name(n, item, total):
    width = max(2, len(str(total)))
    return f'{n:0{width}d}_{slug(item["nome"] or item["texto"])}.mp3'


def load_state(folder):
    try:
        data = json.loads((Path(folder) / STATE).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(folder, state):
    target = Path(folder) / STATE
    partial = target.with_name('.' + STATE + '.parcial')
    partial.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    partial.replace(target)


def normalize(body, folder):
    """Valida o pedido e devolve (opções sem segredo, chave)."""
    provider, model = body.get('provider'), body.get('model')
    if provider not in V.MODELS or model not in V.MODELS[provider]:
        raise ValueError('Escolha um serviço e um modelo válidos.')
    items = parse(body.get('texto'))
    cap = limit(provider, model)
    long = [i for i, item in enumerate(items, 1) if len(item['texto']) > cap]
    if long:
        raise ValueError(f'A(s) fala(s) {", ".join(map(str, long[:10]))} passa(m) de {cap} caracteres, o limite deste modelo. Divida em linhas menores.')
    only = body.get('somente')
    if only is not None:
        if not isinstance(only, list) or not only or not all(isinstance(n, int) and 1 <= n <= len(items) for n in only):
            raise ValueError('Seleção de falas para refazer inválida.')
        only = sorted(set(only))
    voice = str(body.get('voz') or '').strip()
    sample = Path(str(body.get('amostra') or '')).name
    if voice:
        if not VOICE_ID.fullmatch(voice):
            raise ValueError('ID de voz inválido. Copie o ID exatamente como aparece no serviço.')
        sample = ''
    else:
        if not sample or not (Path(folder) / sample).is_file():
            raise ValueError('Informe o ID de uma voz ou envie uma amostra para clonar.')
        if not body.get('autoriza_clonagem'):
            raise ValueError('Confirme que você tem autorização da pessoa para clonar esta voz.')
    if not body.get('autoriza_envio'):
        raise ValueError('Confirme o envio das falas ao serviço e o consumo de créditos.')
    try:
        key = C.key(provider)
    except RuntimeError as error:
        raise ValueError(str(error)) from None
    options = {'provider': provider, 'model': model, 'itens': items, 'voz': voice, 'amostra': sample,
               'excluir_clone': bool(body.get('excluir_clone')), 'somente': only,
               'so_faltantes': bool(body.get('so_faltantes')) and only is None}
    return options, key


def prepare_sample(job, folder, name):
    """Converte a amostra (áudio ou vídeo) para MP3 mono de no máximo 3 minutos antes de clonar."""
    source = Path(folder) / name
    target = Path(folder) / ('amostra_clone_' + slug(source.stem) + '.mp3')
    if target.exists() and target.stat().st_mtime >= source.stat().st_mtime:
        return target
    job.step = 'Preparando a amostra para clonar'
    result = subprocess.run([M.FFMPEG, '-y', '-v', 'error', '-i', str(source), '-vn', '-ac', '1', '-ar', '44100',
                             '-t', str(SAMPLE_MAX_S), '-b:a', '128k', str(target)], capture_output=True, text=True, timeout=600)
    if result.returncode or not target.exists() or not target.stat().st_size:
        target.unlink(missing_ok=True)
        raise ValueError('Não foi possível ler a amostra enviada. Envie um áudio ou vídeo com a voz.')
    return target


def run(job, folder, options, key):
    folder = Path(folder)
    provider, model, items = options['provider'], options['model'], options['itens']
    previous = load_state(folder)
    # Linhas já geradas são reconhecidas pelo texto (não pela posição): inserir ou mover linhas não perde áudio.
    old = {}
    for row in previous.get('itens', []):
        if row.get('arquivo') or row.get('texto') not in old:
            old[row.get('texto')] = row
    todo = set(options['somente'] or range(1, len(items) + 1))
    if options.get('so_faltantes'):  # "Gerar o que falta": só linhas novas, alteradas ou com erro — não cobra de novo o que já existe
        todo = {n for n, item in enumerate(items, 1) if not old.get(item['texto'], {}).get('arquivo')}
    clone = previous.get('clone') or ({'voz': previous.get('voz_clonada'), 'amostra': previous.get('amostra'), 'provider': previous.get('provider')}
                                      if previous.get('voz_clonada') else {})
    voice, created, reused, unverified, warnings = options['voz'], '', '', '', []
    if not voice and clone.get('voz') and clone.get('amostra') == options['amostra'] and clone.get('provider') == provider:
        voice = reused = clone['voz']  # clone mantido da rodada anterior: não clona (nem cobra) de novo
    results = []
    for n, item in enumerate(items, 1):
        kept = old.get(item['texto'])
        if n not in todo and kept:
            results.append(dict(kept, n=n, nome=item['nome']))
        elif n not in todo:
            results.append({'n': n, 'texto': item['texto'], 'nome': item['nome'], 'status': 'nao_gerada'})
        else:
            results.append(None)
    pending = sorted(todo)

    def progress(stage):
        done = sum(1 for n in pending if results[n - 1] is not None)
        job.pct = done / max(1, len(pending))
        job.progress = {'tipo': 'lote_vozes', 'fase': stage, 'processadas': done, 'total': len(pending),
                        'erros': sum(1 for r in results if r and r.get('erro')), 'indeterminado': False}

    def persist():
        used = created or reused
        if unverified or (used and options['excluir_clone']):
            kept_clone = {}
        elif used:
            kept_clone = {'voz': used, 'amostra': options['amostra'], 'provider': provider}
        else:
            kept_clone = clone  # rodada com ID de voz: o clone anterior continua lembrado (e na sua conta)
        save_state(folder, {'provider': provider, 'model': model, 'clone': kept_clone, 'itens': [r for r in results if r]})

    progress('Preparando')
    try:
        if not voice:
            sample = prepare_sample(job, folder, options['amostra'])
            if job.cancel:
                raise M.Cancelled()
            # Repetir o pedido criava outra voz na conta, também à espera da verificação.
            ready, waiting, _ = BV.recognise(job, folder, {'amostra': {'arquivo': Path(sample).name}}, ['amostra'], provider)
            if waiting:
                raise ValueError(f'Esta voz já está na sua conta com o nome “{waiting["amostra"]["nome"]}” e exige verificação no ElevenLabs. '
                                 'Verifique em My Voices e gere de novo: o app usa essa voz, sem criar outra.')
            if (ready.get('amostra') or {}).get('situacao') == BV.VERIFY or (ready.get('amostra') or {}).get('verificada'):
                voice = ready['amostra']['voz']  # não é um clone deste lote: “excluir o clone” não apaga esta voz
                warnings.append('Usei a voz desta pessoa que você verificou no ElevenLabs.')
        if not voice:
            job.step = 'Clonando a voz da amostra'
            progress('Clonando a voz')
            voice, verification = V.clone(provider, key, sample, 'DR Studio · Lote · ' + job.id)
            created = voice
            if verification:
                unverified = voice
                BV.remember(folder, provider, voice, Path(sample).name, 'amostra', BV.VERIFY, job=job)
                raise ValueError(f'Esta voz ({voice}) exige verificação no ElevenLabs. Ela foi mantida na sua conta: verifique-a lá '
                                 'e depois use "Usar um ID de voz que já existe" com esse ID.')
        for n in pending:
            if job.cancel:
                raise M.Cancelled()
            item = items[n - 1]
            job.step = f'Gerando fala {n} de {len(items)}'
            progress('Gerando áudios')
            row = {'n': n, 'texto': item['texto'], 'nome': item['nome']}
            try:
                data = V.speech(provider, key, voice, item['texto'], model)
                if not data:
                    raise ValueError('O serviço devolveu um áudio vazio.')
                name = file_name(n, item, len(items))
                if (folder / name).exists():  # refazer: nova versão, sem sobrescrever a que você já ouviu
                    version = 2
                    while (folder / name.replace('.mp3', f'_v{version}.mp3')).exists():
                        version += 1
                    name = name.replace('.mp3', f'_v{version}.mp3')
                (folder / name).write_bytes(data)
                row.update(status='gerada', arquivo=name)
            except M.Cancelled:
                raise
            except Exception as error:  # noqa: BLE001 — uma fala com erro não derruba o lote
                row.update(status='erro', erro=str(error).replace(key, '[chave omitida]'))
            results[n - 1] = row
            persist()
            progress('Fala processada')
    except Exception as error:
        for n in pending:
            if results[n - 1] is None:
                results[n - 1] = {'n': n, 'texto': items[n - 1]['texto'], 'nome': items[n - 1]['nome'], 'status': 'erro',
                                  'erro': 'Cancelada.' if isinstance(error, M.Cancelled) else str(error).replace(key, '[chave omitida]')}
        persist()
        if isinstance(error, M.Cancelled):
            raise
        raise ValueError(str(error).replace(key, '[chave omitida]')) from None
    finally:
        used = created or reused
        if used and options['excluir_clone'] and not unverified:
            try:
                V.delete_created(provider, key, used)
            except Exception:  # noqa: BLE001
                warnings.append('Não foi possível excluir o clone criado. Confira a lista de vozes da sua conta: ' + used)
        elif created:
            warnings.append('O clone ficou salvo na sua conta e será reaproveitado ao refazer falas: ' + created)
    persist()
    errors = sum(1 for r in results if r.get('erro'))
    job.step = 'Lote concluído — ouça e selecione os áudios' if not errors else f'Lote concluído com {errors} fala(s) com erro'
    progress('Concluído')
    from . import armazenamento as S
    return {'pasta': str(folder), 'relativo': S.tool_relative(folder), 'itens': results, 'avisos': warnings,
            'voz': '' if (created or reused) and options['excluir_clone'] else voice, 'clonada': bool(created or reused)}


def package(folder, names):
    """Junta os áudios escolhidos num ZIP dentro da pasta da sessão."""
    folder = Path(folder)
    valid = {r.get('arquivo') for r in load_state(folder).get('itens', []) if r.get('arquivo')}
    files = []
    for name in names if isinstance(names, list) else []:
        name = Path(str(name)).name
        if name in valid and (folder / name).is_file() and name not in files:
            files.append(name)
    if not files:
        raise ValueError('Selecione pelo menos um áudio gerado.')
    target = folder / 'audios_selecionados.zip'
    partial = folder / '.audios_selecionados.zip.parcial'
    with zipfile.ZipFile(partial, 'w', zipfile.ZIP_STORED) as z:
        for name in files:
            z.write(folder / name, name)
    partial.replace(target)
    return {'arquivo': target.name, 'quantidade': len(files)}
