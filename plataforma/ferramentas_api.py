"""Rotas das ferramentas avulsas, projetos, armazenamento e tratamento de áudio."""
import json
import re
import shutil
import uuid
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import armazenamento as S
from . import ml_core as M

AUDIO = {'.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg', '.opus', '.mp4', '.mov', '.webm'}
MAX_UPLOAD = 2 * 1024 ** 3
HEYGEN_FOTO = {'.jpg', '.jpeg', '.png', '.webp', '.heic'}
HEYGEN_AUDIO = {'.mp3', '.wav', '.m4a', '.aac', '.mp4', '.mov'}
HEYGEN_PASTA = 'Avatar HeyGen'

TOOLS = [
    {'id': 'transcricao', 'nome': 'Transcrição de áudio e vídeo', 'recebe': 'Um vídeo ou áudio (MP4, MOV, WAV, MP3…).',
     'entrega': 'Transcrição por speaker (TXT, SRT e JSON) e os trechos de cada pessoa.', 'salva': 'Pasta do projeto, em Fatiador.',
     'etapa': 1, 'reaproveita': False, 'custo': 'Usa a chave do AssemblyAI (pode consumir créditos).'},
    {'id': 'mencoes', 'nome': 'Identificação e edição de menções', 'recebe': 'Uma transcrição já feita.',
     'entrega': 'Lista das frases com o produto antigo, editável.', 'salva': 'trocas/plano.json no projeto.', 'etapa': 3, 'reaproveita': True,
     'custo': 'Local, sem custo.'},
    {'id': 'adaptacao', 'nome': 'Adaptação de produto, forma e modo de uso', 'recebe': 'As menções identificadas.',
     'entrega': 'Frases reescritas com o produto novo, forma e modo de uso confirmados.', 'salva': 'trocas/plano.json no projeto.', 'etapa': 3,
     'reaproveita': True, 'custo': 'Local; a sugestão pelo Gemini é opcional e pede autorização.'},
    {'id': 'falas', 'nome': 'Geração de falas por speaker', 'recebe': 'Frases aprovadas e a voz de cada speaker.',
     'entrega': 'Um áudio por frase, gerado e encaixado na duração original.', 'salva': 'trocas/gerados e trocas/encaixados no projeto.', 'etapa': 3,
     'reaproveita': True, 'custo': 'Usa ElevenLabs ou MiniMax (consome créditos). Áudios já gerados são reaproveitados.'},
    {'id': 'tratamento', 'nome': 'Tratamento de áudio', 'recebe': 'Áudios de um projeto ou arquivos avulsos.',
     'entrega': 'Cópia com silêncio das bordas aparado e ruído reduzido; o original fica intacto.', 'salva': 'trocas/tratados no projeto, ou Ferramentas/Tratamento de audio.',
     'avulsa': True, 'reaproveita': True, 'custo': 'Local, sem custo.'},
    {'id': 'separacao', 'nome': 'Separação de voz e trilha', 'recebe': 'Um áudio ou vídeo com voz e música juntas.',
     'entrega': 'Dois arquivos: só a voz e só a trilha.', 'salva': 'Ferramentas/Separacao de voz.', 'avulsa': True, 'reaproveita': False,
     'custo': 'Local, sem custo (precisa do componente Demucs).'},
    {'id': 'lote-vozes', 'nome': 'Gerar áudios em lote', 'recebe': 'Uma lista de falas (uma por linha) e o ID de uma voz ou uma amostra para clonar.',
     'entrega': 'Um MP3 por fala, numerado, para ouvir, refazer, selecionar e baixar.', 'salva': 'Ferramentas/Audios em lote.', 'avulsa': True,
     'reaproveita': True, 'custo': 'Usa ElevenLabs ou MiniMax (consome créditos). Refazer gera só as falas escolhidas.'},
    {'id': 'broll', 'nome': 'Caçar B-rolls', 'recebe': 'Uma busca ou link de vídeo.',
     'entrega': 'Clipes para assistir e baixar, com avisos de texto na tela e marca-d’água.',
     'salva': 'Ferramentas/Caçar B-rolls.', 'avulsa': True, 'reaproveita': False, 'custo': 'Sem consumo de créditos do app.'},
    {'id': 'heygen', 'nome': 'Avatar HeyGen', 'recebe': 'Foto de rosto + áudio', 'entrega': 'Vídeo MP4 com lip-sync',
     'salva': 'Ferramentas/Avatar HeyGen.', 'avulsa': True, 'reaproveita': False, 'custo': 'Créditos da sua conta HeyGen'},
    {'id': 'takes', 'nome': 'Preparação dos takes', 'recebe': 'Um projeto com falas e a pasta de takes dos potes.',
     'entrega': 'Takes distribuídos em V2 cobrindo cada fala substituída.', 'salva': 'trocas/visuais no projeto (os takes originais não são copiados).',
     'etapa': 4, 'reaproveita': True, 'custo': 'Local, sem custo.'},
    {'id': 'premiere', 'nome': 'Exportação para o Premiere', 'recebe': 'Falas aprovadas e, se houver, os takes preparados.',
     'entrega': 'XML da sequência completa e manifesto JSON.', 'salva': 'trocas/ no projeto.', 'etapa': 6, 'reaproveita': True,
     'custo': 'Local, sem custo.'},
    {'id': 'srt', 'nome': 'Correção de legendas SRT', 'recebe': 'Um SRT e os nomes do produto antigo e novo.',
     'entrega': 'SRT corrigido e relatório das trocas.', 'salva': 'Pasta do projeto escolhido.', 'etapa': 7, 'reaproveita': True,
     'custo': 'Local, sem custo.'},
]


def _send(h, code, body):
    data = json.dumps(body, ensure_ascii=False).encode()
    h.send_response(code)
    h.send_header('Content-Type', 'application/json; charset=utf-8')
    h.send_header('Content-Length', str(len(data)))
    h.send_header('Cache-Control', 'no-store')
    h.end_headers()
    h.wfile.write(data)


def _body(h, limit=65536):
    n = int(h.headers.get('Content-Length', 0) or 0)
    if n > limit:
        raise ValueError('Solicitação grande demais.')
    return json.loads(h.rfile.read(n) or b'{}') if n else {}


def _busy():
    return any(j.status in ('na_fila', 'executando') for j in M.JOBS.values())


def separation_available():
    import importlib.util
    import sys
    return not getattr(sys, 'frozen', False) and importlib.util.find_spec('demucs') is not None


def catalog():
    from . import projetos as P
    tools = [dict(t) for t in TOOLS]
    for t in tools:
        if t['id'] == 'separacao':
            t['disponivel'] = separation_available()
            if not t['disponivel']:
                t['aviso'] = 'O componente de separação (Demucs) não está instalado nesta versão. Nada é enviado para fora do computador.'
    return {'ferramentas': tools, 'projetos': P.listing(False)[:30]}


def _upload(h, folder, allowed=AUDIO, refused='Envie um arquivo de áudio ou vídeo (WAV, MP3, M4A, MP4…).'):
    name = Path(unquote(h.headers.get('X-Filename', 'audio.wav'))).name
    if Path(name).suffix.lower() not in allowed:
        raise ValueError(refused)
    size = int(h.headers.get('Content-Length', 0) or 0)
    if not 0 < size <= MAX_UPLOAD:
        raise ValueError('Arquivo vazio ou maior que 2 GB.')
    target = Path(folder) / name
    n = 2
    while target.exists():  # nunca sobrescreve um envio anterior com o mesmo nome
        target = Path(folder) / f'{Path(name).stem}_{n}{Path(name).suffix}'
        n += 1
    partial = target.with_name('.' + target.name + '.parcial')
    left = size
    with partial.open('wb') as f:
        while left > 0:
            chunk = h.rfile.read(min(1 << 20, left))
            if not chunk:
                raise ValueError('Upload incompleto. Envie o arquivo novamente.')
            f.write(chunk)
            left -= len(chunk)
    partial.replace(target)
    return target


def _tool_session(kind, token):
    """Pasta de uma sessão da ferramenta avulsa (criada no primeiro envio)."""
    if token:
        if not re.fullmatch(r'[0-9a-f]{12}', token):
            raise ValueError('Sessão inválida.')
        index = _sessions()
        if token not in index:
            raise ValueError('Sessão expirada. Envie os arquivos novamente.')
        folder = Path(index[token])
        if folder.parent.name != kind:
            raise ValueError('Sessão inválida para esta ferramenta.')
        return token, folder
    folder = S.tool_folder(kind)
    token = uuid.uuid4().hex[:12]
    index = _sessions()
    index[token] = str(folder)
    _save_sessions(index)
    return token, folder


SESSIONS = M.WS / 'ferramentas_sessoes.json'
HEYGEN_LOCK = __import__('threading').RLock()


def _sessions():
    try:
        return json.loads(SESSIONS.read_text())
    except (OSError, ValueError):
        return {}


def _save_sessions(index):
    from . import projetos as P
    P._write_json(SESSIONS, dict(list(index.items())[-100:]))


def _heygen_record(folder):
    try:
        data = json.loads((Path(folder) / 'heygen.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _heygen_save(folder, record):
    from . import projetos as P
    P._write_json(Path(folder) / 'heygen.json', record)


def _heygen_update(folder, **values):
    with HEYGEN_LOCK:
        record = _heygen_record(folder)
        record.update(values)
        _heygen_save(folder, record)
        return record


def _heygen_failed(folder, error):
    """Vídeo já criado e não baixado continua retomável (sem cobrar de novo); antes disso, nada foi cobrado."""
    from . import heygen as H
    record = _heygen_record(folder)
    failed_remotely = isinstance(error, ValueError) and str(error).startswith(H.FAILED_PREFIX)
    if record.get('video_id') and not failed_remotely:
        state = 'gerando'
    else:
        state = 'cancelado' if error is None else 'erro'
    _heygen_update(folder, status=state, erro=None if error is None else M.friendly_error(error))


def _heygen_file(folder, name, what):
    name = Path(str(name or '')).name
    if not name or not (Path(folder) / name).is_file():
        raise ValueError(f'Envie {what} antes de continuar.')
    return Path(folder) / name


def _heygen_seconds(path):
    from . import trocas as T
    try:
        seconds = T.probe(path, require_audio=True)['duration']
    except (ValueError, KeyError, OSError, RuntimeError):
        raise ValueError('Não consegui ler a duração do áudio. Envie um MP3, WAV ou M4A válido.') from None
    if not seconds or seconds <= 0:
        raise ValueError('O áudio enviado está vazio.')
    return float(seconds)


def _heygen_engine(H, slot, motor):
    found = {e['id']: e for e in H.engines(slot)}
    motor = str(motor or H.DEFAULT_ENGINE)
    if motor not in found:
        raise ValueError('Motor de avatar inválido.')
    return motor, found[motor]


def _heygen_running(token):
    key = 'heygen:' + token
    return next((j for j in list(M.JOBS.values()) if j.kind == 'heygen' and j.status in ('na_fila', 'executando')
                 and not j.cancel and getattr(j, 'dedupe_key', None) == key), None)


def _heygen_dest(folder, foto):
    stem = re.sub(r'[^\w.-]+', '_', Path(foto).stem)[:40].strip('._') or 'avatar'
    target = Path(folder) / f'{stem}_AVATAR_HEYGEN.mp4'
    n = 2
    while target.exists():
        target = Path(folder) / f'{stem}_AVATAR_HEYGEN_V{n:02d}.mp4'
        n += 1
    return target


def _heygen_audio_from_video(target):
    """Vídeo com fala: fica só o áudio (WAV), o vídeo enviado é descartado."""
    out = target.with_name(target.stem + '_audio.wav')
    n = 2
    while out.exists():
        out = target.with_name(f'{target.stem}_audio_{n}.wav')
        n += 1
    partial = out.with_name(out.stem + '.parcial.wav')
    try:
        from types import SimpleNamespace
        job = SimpleNamespace(cancel=False, proc=None)
        M.run_proc(job, [M.FFMPEG, '-v', 'error', '-y', '-i', str(target), '-map', '0:a:0', '-vn', '-ac', '1', '-ar', '48000',
                         '-c:a', 'pcm_s16le', str(partial)])
        partial.replace(out)
    except RuntimeError:
        raise ValueError('O vídeo enviado não tem áudio que dê para usar. Envie um MP3, WAV ou M4A.') from None
    finally:
        partial.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
    return out


def _heygen(h, method, path, q):
    """Ferramenta avulsa Avatar HeyGen e a conta HeyGen do editor (token só no cofre e na memória)."""
    from . import heygen as H
    action = path[len('/api/ferramentas/heygen/'):]
    profile = getattr(h, 'editor_profile', None)
    slot = H.slot_for(profile)
    if method == 'GET' and action == 'conta':
        result = H.status(slot)
        if q.get('saldo', [''])[0] == '1' and result['conectado']:
            try:
                result.update(H.account(slot))
            except H.NotConnected as e:
                result = H.status(slot) | {'erro': str(e)}
            except ValueError as e:
                result['erro'] = str(e)
        return result
    if method == 'GET' and action == 'motores':
        return {'motores': H.engines(slot), 'termo': H.TERMO, 'termo_versao': H.TERMO_VERSAO, 'padrao': H.DEFAULT_ENGINE}
    if method != 'POST':
        raise ValueError('Ação do Avatar HeyGen inválida.')
    if action == 'conectar':
        return H.login_start(slot)
    if action == 'sair':
        H.logout(slot)
        return {'ok': True} | H.status(slot)
    if action == 'diagnostico':
        return H.diagnose(slot)
    if action == 'upload':
        kind = q.get('tipo', [''])[0]
        if kind not in ('foto', 'audio'):
            raise ValueError('Tipo de arquivo inválido.')
        allowed, refused = ((HEYGEN_FOTO, 'Envie uma foto (JPG, PNG, WEBP ou HEIC).') if kind == 'foto'
                            else (HEYGEN_AUDIO, 'Envie um áudio (MP3, WAV, M4A, AAC) ou um vídeo com a fala (MP4, MOV).'))
        name = Path(unquote(h.headers.get('X-Filename', ''))).name
        if Path(name).suffix.lower() not in allowed:
            raise ValueError(refused)
        token, folder = _tool_session(HEYGEN_PASTA, h.headers.get('X-Sessao', ''))
        target = _upload(h, folder, allowed, refused)
        if kind == 'audio' and target.suffix.lower() in ('.mp4', '.mov'):
            target = _heygen_audio_from_video(target)
        return {'sessao': token, 'arquivo': target.name, 'tipo': kind, 'pasta': str(folder), 'relativo': S.tool_relative(folder)}
    body = _body(h)
    if not body.get('sessao'):
        raise ValueError('Envie a foto e o áudio antes de continuar.')
    token, folder = _tool_session(HEYGEN_PASTA, str(body['sessao']))
    if action == 'estimar':
        motor, _ = _heygen_engine(H, slot, body.get('motor'))
        seconds = _heygen_seconds(_heygen_file(folder, body.get('audio'), 'o áudio'))
        resolution = body.get('resolucao') or '1080p'
        return {'segundos': round(seconds, 2), 'creditos': H.estimate(seconds, motor, resolution=resolution),
                'creditos_por_minuto': H.rate(motor, resolution)}
    if action == 'gerar':
        running = _heygen_running(token)
        if running:
            return running.to_dict()
        if body.get('autoriza_imagem') is not True:
            raise ValueError('Confirme que a pessoa da foto autorizou, por contrato, o uso da imagem e da voz. Nada foi enviado ao HeyGen.')
        foto = _heygen_file(folder, body.get('foto'), 'a foto')
        audio = _heygen_file(folder, body.get('audio'), 'o áudio')
        if foto.suffix.lower() not in HEYGEN_FOTO or audio.suffix.lower() not in HEYGEN_AUDIO:
            raise ValueError('Envie uma foto e um áudio válidos antes de continuar.')
        motor, engine = _heygen_engine(H, slot, body.get('motor'))
        aspect = body.get('proporcao') or '16:9'
        if aspect not in ('16:9', '9:16'):
            raise ValueError('Proporção inválida: use 16:9 ou 9:16.')
        resolution = body.get('resolucao') or '1080p'
        if resolution not in engine['resolucoes']:
            raise ValueError('Resolução inválida para este motor.')
        less = body.get('menos_movimento') is True and engine['menos_movimento']
        if not H.status(slot)['conectado']:
            raise H.NotConnected()
        expected = H.estimate(_heygen_seconds(audio), motor, resolution=resolution)
        allowed = body.get('autoriza_creditos')
        if isinstance(allowed, bool) or not isinstance(allowed, int) or allowed != expected:
            raise ValueError('O custo mudou: confira a estimativa e autorize de novo.')
        old = _heygen_record(folder)
        if old.get('video_id') and old.get('status') in ('enviando', 'gerando'):
            raise ValueError('Um vídeo desta sessão já foi criado no HeyGen e ainda não foi baixado. Use “Retomar” para não gastar créditos de novo.')
        dest = _heygen_dest(folder, foto.name)
        record = {'status': 'enviando', 'video_id': None, 'destino': dest.name, 'arquivo': None, 'erro': None,
                  'foto': foto.name, 'audio': audio.name, 'motor': motor, 'proporcao': aspect, 'resolucao': resolution,
                  'menos_movimento': bool(less), 'creditos_estimados': expected, 'creditos_usados': None,
                  'autorizacao': {'autoriza_imagem': True, 'confirmado_em': H.now_iso(), 'editor': str((profile or {}).get('email') or ''),
                                  'termo': H.TERMO_VERSAO},
                  'criado_em': H.now_iso(), 'historico': (old.get('historico') or [])[-20:] + ([{k: old.get(k) for k in ('video_id', 'arquivo', 'status', 'criado_em')}] if old.get('status') else [])}
        with HEYGEN_LOCK:
            _heygen_save(folder, record)

        def run(job, pasta):
            def created(video_id):
                _heygen_update(folder, video_id=video_id, status='gerando')
            try:
                result = H.generate(job, slot, foto, audio, dest, engine=motor, aspect=aspect, resolution=resolution,
                                    less_motion=less, title=f'{foto.stem} + {audio.stem}', on_created=created)
            except M.Cancelled:
                _heygen_failed(folder, None)
                raise
            except Exception as e:  # noqa: BLE001
                _heygen_failed(folder, e)
                raise
            _heygen_update(folder, status='pronto', arquivo=dest.name, erro=None, creditos_usados=result.get('creditos_usados'))
            return {'pasta': str(folder), 'relativo': pasta, 'arquivo': dest.name, 'video_id': result['video_id'],
                    'creditos_usados': result.get('creditos_usados'), 'creditos_depois': result.get('creditos_depois')}
        return M.submit('heygen', 'Avatar HeyGen', run, 'avatar', dedupe_key='heygen:' + token, pasta=S.tool_relative(folder)).to_dict()
    if action == 'retomar':
        running = _heygen_running(token)
        if running:
            return running.to_dict()
        record = _heygen_record(folder)
        if not record.get('video_id'):
            raise ValueError('Nenhum vídeo desta sessão foi criado no HeyGen. Gere o vídeo primeiro.')
        if record.get('status') == 'pronto' and record.get('arquivo') and (folder / record['arquivo']).is_file():
            raise ValueError('Este vídeo já foi baixado.')
        dest = folder / Path(str(record.get('destino') or f'avatar_{record["video_id"]}.mp4')).name
        video_id = record['video_id']

        def resume(job, pasta):
            try:
                result = H.resume(job, slot, video_id, dest)
            except M.Cancelled:
                _heygen_failed(folder, None)
                raise
            except Exception as e:  # noqa: BLE001
                _heygen_failed(folder, e)
                raise
            _heygen_update(folder, status='pronto', arquivo=dest.name, erro=None)
            return {'pasta': str(folder), 'relativo': pasta, 'arquivo': dest.name, 'video_id': result['video_id'],
                    'creditos_usados': None, 'creditos_depois': result.get('creditos_depois')}
        return M.submit('heygen', 'Retomar Avatar HeyGen', resume, 'avatar', dedupe_key='heygen:' + token, pasta=S.tool_relative(folder)).to_dict()
    if action == 'estado':
        return {'sessao': token, 'relativo': S.tool_relative(folder), 'registro': _heygen_record(folder)}
    raise ValueError('Ação do Avatar HeyGen inválida.')


def separate_job(job, source, folder):
    import subprocess
    import sys
    if not separation_available():
        raise ValueError('O componente de separação (Demucs) não está instalado nesta versão.')
    job.step = 'Separando voz e trilha (pode levar alguns minutos)'
    job.progress = {'tipo': 'separacao', 'fase': 'Separando voz e trilha', 'indeterminado': True}
    work = Path(folder) / '.demucs'
    M.run_proc(job, [sys.executable, '-m', 'demucs', '--two-stems=vocals', '-n', 'htdemucs', '-o', str(work), str(source)])
    stem = Path(source).stem
    produced = next(work.rglob(stem), None)
    if not produced:
        raise RuntimeError('A separação terminou sem gerar arquivos. O original foi preservado.')
    voice = Path(folder) / f'{stem}_VOZ.wav'
    music = Path(folder) / f'{stem}_TRILHA.wav'
    shutil.move(str(produced / 'vocals.wav'), voice)
    shutil.move(str(produced / 'no_vocals.wav'), music)
    shutil.rmtree(work, ignore_errors=True)
    job.pct = 1
    job.step = 'Separação concluída'
    return {'pasta': str(folder), 'relativo': S.tool_relative(folder), 'voz': voice.name, 'trilha': music.name}


def handle(h, method, legacy_jobs):
    from . import limpeza as L
    from . import projetos as P
    from . import tratamento_audio as TA
    p = urlparse(h.path)
    path, q = p.path, parse_qs(p.query)
    if not (path.startswith('/api/ferramentas') or path.startswith('/api/projetos') or path.startswith('/api/armazenamento')
            or path.startswith('/api/tratamento') or path.startswith('/ferramentas/arquivo/')):
        return False
    try:
        if method == 'GET' and path.startswith('/ferramentas/arquivo/'):
            from . import api as PLATAFORMA
            rel = unquote(path[len('/ferramentas/arquivo/'):])
            f = S.resolve('ferramentas', rel)
            if not any(f.is_relative_to(r) for r in S.roots('ferramentas')) or not f.is_file():
                _send(h, 404, {'erro': 'Arquivo não encontrado.'})
            else:
                PLATAFORMA._send_file(h, f, download='dl' in q)
            return True
        if method == 'GET' and path == '/api/ferramentas':
            result = catalog()
        elif path.startswith('/api/ferramentas/heygen/'):
            result = _heygen(h, method, path, q)
        elif method == 'POST' and path.startswith('/api/ferramentas/broll/'):
            from . import broll as BR
            action = path.rsplit('/', 1)[-1]
            body = _body(h)
            out = S.current('ferramentas') / 'Caçar B-rolls'
            args = {'out': str(out), 'frase': BR.LIBRARY_ROW, 'library': True}
            if action == 'broll-estado':
                result = BR.view(out, library=True)
                result['pasta'] = S.tool_relative(out)
            elif action == 'broll-buscar':
                result = M.submit('broll', 'Buscar B-rolls', BR.search_job, 'visual',
                                  dedupe_key=str(out), consulta=str(body.get('consulta') or ''), **args).to_dict()
            elif action == 'broll-link':
                url = str(body.get('url') or '')
                BR.source_of(url)
                result = M.submit('broll', 'Adicionar B-roll pelo link', BR.link_job, 'visual',
                                  dedupe_key=str(out) + ':' + url, url=url, **args).to_dict()
            elif action == 'broll-links':
                urls = body.get('urls')
                if not isinstance(urls, list):
                    raise ValueError('Lista de vídeos inválida.')
                result = M.submit('broll', 'Baixar B-rolls coletados', BR.links_job, 'visual',
                                  dedupe_key=str(out), urls=urls[:20], consulta=str(body.get('consulta') or '')[:120],
                                  fonte=str(body.get('fonte') or '')[:20], **args).to_dict()
            else:
                raise ValueError('Ação de B-roll inválida.')
        elif method == 'GET' and path == '/api/projetos':
            result = {'projetos': P.listing(False), 'pasta_novos': str(S.current('fatiador'))}
        elif method == 'POST' and path == '/api/projetos/favorito':
            b = _body(h)
            result = P.set_favorite(b.get('pasta', ''), b.get('favorito'))
        elif method == 'POST' and path == '/api/projetos/local':
            b = _body(h)
            out = P.find(b.get('pasta', ''))
            result = {'pasta': out.name, 'caminho': str(out.resolve()), 'pasta_novos': str(S.current('fatiador')), 'xmls_a_refazer': P.stale_xmls(out),
                      'em_uso': P.summary(out)['em_uso']}
        elif method == 'POST' and path == '/api/projetos/abrir-pasta':
            from .sistema import abrir
            body = _body(h)
            out = P.find(body.get('pasta', ''))
            if body.get('subpasta') == 'exportacoes':
                from . import exportacoes as EXP
                out = EXP.folder(out)
                out.mkdir(exist_ok=True)
            abrir(out)
            result = {'ok': True, 'caminho': str(out.resolve())}
        elif method == 'POST' and path == '/api/projetos/verificar-destino':
            b = _body(h)
            result = P.check_destination(b.get('pasta', ''), b.get('destino', ''))
        elif method == 'POST' and path == '/api/projetos/mover':
            b = _body(h)
            with S.LOCK:
                if S.MAINTENANCE:
                    raise ValueError('A limpeza está em andamento. Mova o projeto quando ela terminar.')
                P.check_destination(b.get('pasta', ''), b.get('destino', ''))
                result = M.submit('mover_projeto', 'Mover projeto', P.move_job, 'render', dedupe_key='mover:' + b.get('pasta', ''),
                                  name=b.get('pasta', ''), destination=b.get('destino', ''), out=str(P.find(b.get('pasta', '')))).to_dict()
        elif method == 'GET' and path == '/api/armazenamento':
            result = L.storage_status()
        elif method == 'POST' and path == '/api/armazenamento/regras':
            result = S.save_cleanup_settings(_body(h))
        elif method == 'POST' and path in ('/api/armazenamento/medir', '/api/armazenamento/conferir', '/api/armazenamento/limpar'):
            b = _body(h)
            with S.LOCK:
                if L.active(legacy=legacy_jobs()) and path != '/api/armazenamento/medir':
                    raise ValueError('Aguarde as tarefas em andamento antes de limpar. A medição pode ser feita a qualquer momento.')
                if path == '/api/armazenamento/medir':
                    result = M.submit('armazenamento', 'Medir espaço ocupado', L.usage, 'visual', dedupe_key='medir').to_dict()
                else:
                    def clean(job):
                        work = (lambda: L.build_plan(job, b)) if path.endswith('conferir') else (lambda: L.run_plan(job, b.get('token'), b.get('itens')))
                        return L.maintenance(job, work, legacy_jobs)
                    result = M.submit('limpeza', 'Conferir o que pode ser limpo' if path.endswith('conferir') else 'Limpar materiais selecionados',
                                      clean, 'render').to_dict()
        elif method == 'POST' and path in ('/api/armazenamento/rapida/conferir', '/api/armazenamento/rapida/limpar'):
            b = _body(h)
            with S.LOCK:
                if L.active(legacy=legacy_jobs()):
                    raise ValueError('Aguarde as tarefas em andamento antes de limpar.')
                checking = path.endswith('conferir')
                if checking and b.get('modo') not in ('cache', 'antigos'):
                    raise ValueError('Limpeza rápida inválida.')

                def quick(job):
                    work = (lambda: L.quick_plan(job, b.get('modo'))) if checking else (lambda: L.quick_run(job, b.get('token')))
                    return L.maintenance(job, work, legacy_jobs)
                title = ('Conferir cache' if b.get('modo') == 'cache' else 'Conferir materiais antigos') if checking else 'Limpeza rápida'
                result = M.submit('limpeza', title, quick, 'render').to_dict()
        elif method == 'GET' and path == '/api/tratamento/padrao':
            result = S.treatment_settings()
        elif method == 'POST' and path == '/api/tratamento/padrao':
            result = S.save_treatment_settings(_body(h))
        elif method == 'POST' and path in ('/api/tratamento/projeto', '/api/tratamento/desfazer'):
            b = _body(h)
            out = P.find(b.get('pasta', ''))
            if path.endswith('desfazer'):
                result = M.submit('tratamento_audio', 'Desfazer tratamento do áudio', TA.undo_row, 'render', dedupe_key='desfazer:' + str(out) + b.get('id', ''),
                                  out=str(out), rid=b.get('id', '')).to_dict()
            else:
                ids = [str(i) for i in (b.get('ids') or [])][:500]
                if not ids:
                    raise ValueError('Escolha pelo menos uma fala com áudio.')
                options = TA.normalize(b.get('opcoes') or S.treatment_settings())
                result = M.submit('tratamento_audio', 'Tratar áudios gerados', TA.treat_rows, 'render', dedupe_key='tratar:' + str(out),
                                  out=str(out), ids=ids, options=options).to_dict()
        elif method == 'POST' and path in ('/api/ferramentas/tratamento/enviar', '/api/ferramentas/separacao/enviar', '/api/ferramentas/lote-vozes/enviar'):
            kind = 'Tratamento de audio' if 'tratamento' in path else 'Audios em lote' if 'lote-vozes' in path else 'Separacao de voz'
            token, folder = _tool_session(kind, h.headers.get('X-Sessao', ''))
            target = _upload(h, folder)
            result = {'sessao': token, 'arquivo': target.name, 'pasta': str(folder)}
        elif method == 'POST' and path == '/api/ferramentas/tratamento/processar':
            b = _body(h)
            token, folder = _tool_session('Tratamento de audio', b.get('sessao', ''))
            names = [Path(n).name for n in b.get('arquivos') or [] if (folder / Path(n).name).is_file()]
            if not names:
                raise ValueError('Envie pelo menos um arquivo antes de tratar.')
            result = M.submit('tratamento_avulso', 'Tratar áudios avulsos', TA.standalone_job, 'render', dedupe_key='avulso:' + token,
                              files=names, options=TA.normalize(b.get('opcoes') or {}), folder=str(folder)).to_dict()
        elif method == 'POST' and path == '/api/ferramentas/separacao/processar':
            b = _body(h)
            token, folder = _tool_session('Separacao de voz', b.get('sessao', ''))
            name = Path(str(b.get('arquivo', ''))).name
            if not (folder / name).is_file():
                raise ValueError('Envie o arquivo antes de separar.')
            result = M.submit('separacao', 'Separar voz e trilha', separate_job, 'render', dedupe_key='separar:' + token,
                              source=str(folder / name), folder=str(folder)).to_dict()
        elif method == 'GET' and path == '/api/ferramentas/lote-vozes/estado':
            from . import credenciais as C
            from . import lote_vozes as LV
            from . import vozes as V
            result = {'chaves': {p: C.status(p)['configurada'] for p in V.MODELS}, 'modelos': {p: sorted(m) for p, m in V.MODELS.items()},
                      'limites': LV.LIMITS, 'max_linhas': LV.MAX_LINES}
        elif method == 'GET' and path == '/api/ferramentas/lote-vozes/resultado':
            from . import lote_vozes as LV
            token, folder = _tool_session('Audios em lote', (q.get('sessao') or [''])[0] or 'x')
            state = LV.load_state(folder)
            result = {'pasta': str(folder), 'relativo': S.tool_relative(folder), 'itens': state.get('itens', []),
                      'voz': (state.get('clone') or {}).get('voz') or state.get('voz_clonada', '')}
        elif method == 'POST' and path in ('/api/ferramentas/lote-vozes/processar', '/api/ferramentas/lote-vozes/zip'):
            from . import lote_vozes as LV
            b = _body(h, 1 << 20)
            token, folder = _tool_session('Audios em lote', str(b.get('sessao') or ''))
            if path.endswith('/zip'):
                result = LV.package(folder, b.get('arquivos'))
                result.update(relativo=S.tool_relative(folder))
            else:
                options, key = LV.normalize(b, folder)
                if any(getattr(j, 'dedupe_key', None) == 'lote:' + token and j.status in ('na_fila', 'executando') and not j.cancel
                       for j in list(M.JOBS.values())):
                    raise ValueError('Já há uma geração em andamento neste lote. Aguarde terminar (ou cancele) antes de gerar ou refazer outras falas.')
                result = M.submit('lote_vozes', 'Gerar áudios em lote', lambda job, folder=str(folder): LV.run(job, folder, options, key), 'render',
                                  dedupe_key='lote:' + token, folder=str(folder))
                result = result.to_dict()
                result['sessao'] = token
        elif method == 'POST' and path == '/api/ferramentas/abrir':
            from .sistema import abrir
            target = Path(str(_body(h).get('caminho', ''))).resolve()
            allowed = S.roots('ferramentas') + S.roots('fatiador') + S.roots('montagens')
            if not any(target.is_relative_to(r) for r in allowed) or not target.exists():
                raise ValueError('Pasta ou arquivo fora das pastas do app.')
            abrir(target, revelar=target.is_file())
            result = {'ok': True, 'caminho': str(target)}
        else:
            _send(h, 404, {'erro': 'rota inválida'})
            return True
        _send(h, 200, result)
    except (ValueError, KeyError, TypeError) as e:
        _send(h, 400, {'erro': str(e)})
    except OSError as e:
        _send(h, 400, {'erro': M.friendly_error(e)})
    except Exception as e:  # noqa: BLE001
        _send(h, 500, {'erro': M.friendly_error(e)})
    return True
