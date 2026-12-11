"""Rotas da esteira de produção (VSL / Demandas). Ligadas ao servidor do app.py."""
import json
from urllib.parse import parse_qs, unquote, urlsplit

from . import esteira as E
from .api import _send


def _body(handler, limit=64_000):
    size = int(handler.headers.get('Content-Length', '0') or 0)
    if not 0 <= size <= limit:
        raise ValueError('Solicitação muito grande.')
    if not size:
        return {}
    data = json.loads(handler.rfile.read(size) or b'{}')
    if not isinstance(data, dict):
        raise ValueError('Solicitação inválida.')
    return data


# Ações que podem criar um projeto novo: o perfil da equipe é conferido online, como no envio manual.
STARTS = {'abrir', 'autorizar', 'dados', 'reiniciar', 'video_local', 'mencoes', 'vozes', 'audios', 'speakers'}


def _fresh_profile(handler):
    from . import equipe_auth as auth
    return auth.require_active(online=True)


def handle(handler, method, path):
    if not path.startswith('/api/esteira'):
        return False
    profile = getattr(handler, 'editor_profile', None)
    try:
        query = parse_qs(urlsplit(handler.path).query)
        if method == 'GET' and path == '/api/esteira':
            E.sync_sources()
            waiting = E.auto_candidates()
            if waiting:
                # Demanda nova vinda do squad começa sozinha, com as mesmas permissões do clique do editor.
                try:
                    E.auto_start(waiting, _fresh_profile(handler))
                except Exception:  # noqa: BLE001 - sem sessão ativa a demanda espera o clique; a lista não pode cair
                    pass
            _send(handler, 200, E.board())
        elif method == 'GET' and path == '/api/esteira/item':
            _send(handler, 200, E.detail(query.get('id', [''])[0]))
        elif method == 'GET' and path == '/api/esteira/ajustes':
            _send(handler, 200, E.preferences() | {'consumo_mes': E.usage()})
        elif method == 'POST' and path == '/api/esteira/ajustes':
            _send(handler, 200, E.preferences(_body(handler)) | {'consumo_mes': E.usage()})
        elif method == 'POST' and path == '/api/esteira/demandas':
            body = _body(handler)
            text = body.get('texto')
            if not isinstance(text, str) or not text.strip():
                raise ValueError('Cole o texto da task do squad.')
            record = E.add(text.strip(), 'colada')
            _send(handler, 200, E.detail(record['id']))
        elif method == 'POST' and path == '/api/esteira/sincronizar':
            warning = E.sync_sources(force=True)
            _send(handler, 200, E.board() | {'aviso': warning})
        elif method == 'POST' and path == '/api/esteira/acao':
            body = _body(handler)
            action = str(body.get('acao', ''))
            if action in STARTS:
                profile = _fresh_profile(handler)
            _send(handler, 200, E.act(str(body.get('id', '')), action, body, profile))
        elif method == 'POST' and path == '/api/esteira/video':
            did = unquote(query.get('id', [''])[0])
            name = unquote(handler.headers.get('X-Filename', 'video.mp4'))
            profile = _fresh_profile(handler)
            _send(handler, 200, E.receive_video(did, handler.rfile, handler.headers.get('Content-Length', 0), name, profile))
        else:
            _send(handler, 404, {'erro': 'rota inválida'})
    except Exception as error:  # noqa: BLE001 - classificada abaixo
        from . import equipe_auth as auth
        if isinstance(error, auth.AuthError):
            _send(handler, error.status_code, {'erro': str(error), 'estado': error.estado})
        elif isinstance(error, (ValueError, KeyError, TypeError)):
            _send(handler, 400, {'erro': str(error)})
        elif isinstance(error, RuntimeError):
            _send(handler, 409, {'erro': str(error)})
        elif isinstance(error, OSError):
            from .diagnostico import redact
            _send(handler, 500, {'erro': redact('Não foi possível ler ou gravar os arquivos da esteira: ' + (error.strerror or str(error)))})
        else:
            raise
    return True

