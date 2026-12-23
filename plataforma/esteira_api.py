"""Rotas da esteira de produção (VSL / Demandas). Ligadas ao servidor do app.py."""
import json
import threading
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
STARTS = {'abrir', 'autorizar', 'dados', 'reiniciar', 'video_local', 'montar-ml', 'regenerar'} | E.REVIEWS


def _fresh_profile(handler):
    from . import equipe_auth as auth
    return auth.require_active(online=True)


_AUTO = threading.Lock()


def _auto_start_in_background(waiting, handler, squad=False):
    """Demanda nova vinda do squad começa sozinha, com as mesmas permissões do clique do editor.
    Fora da resposta da lista: conferir a sessão online e procurar o vídeo em pastas grandes não pode travar a tela.
    squad=True: também procura tasks novas do Squad (opção 'Preparar sozinho quando a task chega')."""
    if not _AUTO.acquire(blocking=False):
        return

    def run():
        try:
            profile = None
            if waiting:
                profile = _fresh_profile(handler)
                E.auto_start(waiting, profile)
            if squad:
                tasks = E.squad_candidates()
                if tasks:
                    E.squad_auto_start(tasks, profile or _fresh_profile(handler))
        except Exception:  # noqa: BLE001 - sem sessão ativa a demanda espera o clique
            pass
        finally:
            _AUTO.release()
    threading.Thread(target=run, name='esteira-auto', daemon=True).start()


def handle(handler, method, path):
    if not path.startswith('/api/esteira'):
        return False
    profile = getattr(handler, 'editor_profile', None)
    try:
        query = parse_qs(urlsplit(handler.path).query)
        if method == 'GET' and path == '/api/esteira':
            E.sync_sources()
            states = E.views()
            waiting = E.auto_candidates(states)
            squad = E.preferences()['preparar_ao_chegar']
            if waiting or squad:
                _auto_start_in_background(waiting, handler, squad)
            _send(handler, 200, E.board(states))
        elif method == 'GET' and path == '/api/esteira/qualidade':
            _send(handler, 200, E.quality())
        elif method == 'GET' and path == '/api/esteira/squad':
            from .squad import SquadError
            try:
                _send(handler, 200, E.squad_inbox())
            except SquadError as error:
                _send(handler, 200, {'demandas': [], 'conexao': error.state})
        elif method == 'POST' and path == '/api/esteira/squad/dispensar':
            body = _body(handler)
            _send(handler, 200, E.dismiss_squad(body.get('id'), body.get('valor', True) is not False, body.get('titulo')))
        elif method == 'GET' and path == '/api/esteira/squad/dispensadas':
            _send(handler, 200, {'dispensadas': E.dismissed_squad()})
        elif method == 'POST' and path == '/api/esteira/squad':
            body = _body(handler)
            _send(handler, 200, E.start_squad(body.get('id'), _fresh_profile(handler)))
        elif method == 'GET' and path == '/api/esteira/produto':
            _send(handler, 200, E.product_card(query.get('id', [''])[0]))
        elif method == 'POST' and path == '/api/esteira/produto':
            body = _body(handler)
            _send(handler, 200, E.confirm_product(body.get('id'), body.get('nome'), body.get('grafias') or []))
        elif method == 'GET' and path == '/api/esteira/item':
            _send(handler, 200, E.detail(query.get('id', [''])[0]))
        elif method == 'GET' and path == '/api/esteira/relato':
            from . import relato
            _send(handler, 200, relato.build(query.get('id', [''])[0]))
        elif method == 'GET' and path == '/api/esteira/ajustes':
            _send(handler, 200, E.preferences() | {'consumo_mes': E.usage()})
        elif method == 'POST' and path == '/api/esteira/ajustes':
            _send(handler, 200, E.preferences(_body(handler)) | {'consumo_mes': E.usage()})
        elif method == 'POST' and path == '/api/esteira/projetos':
            record = E.add_manual(_body(handler))
            _send(handler, 200, E.detail(record['id']))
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
        elif method == 'GET' and path == '/api/esteira/vozes-conta':
            from . import vozes as VOICES
            provider = query.get('provider', ['elevenlabs'])[0]
            _send(handler, 200, {'provider': provider, 'vozes': VOICES.account_voices(provider, refresh=query.get('atualizar', [''])[0] == '1')})
        elif method == 'POST' and path == '/api/esteira/original-fala':
            body = _body(handler)
            _send(handler, 200, E.reveal_original_speech(str(body.get('id', '')), str(body.get('trecho', ''))))
        elif method == 'POST' and path == '/api/esteira/acao':
            body = _body(handler)
            action = str(body.get('acao', ''))
            if action in STARTS or (action == 'retomar' and not str(body.get('id', '')).startswith('projeto:')
                                    and not E.project_dir(E.load().get(str(body.get('id', ''))) or {})):
                profile = _fresh_profile(handler)
            _send(handler, 200, E.act(str(body.get('id', '')), action, body, profile))
        elif method == 'POST' and path == '/api/esteira/ml-video':
            did = unquote(query.get('id', [''])[0])
            role = unquote(query.get('papel', [''])[0])
            name = unquote(handler.headers.get('X-Filename', 'video.mp4'))
            _send(handler, 200, E._public(E.receive_ml_video(did, role, handler.rfile, handler.headers.get('Content-Length', 0), name)))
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
