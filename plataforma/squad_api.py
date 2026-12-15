"""Rotas locais da integração com o Squad Ripagens (/api/squad/...)."""
import json
import re
from urllib.parse import parse_qs

from . import squad as SQ
from .api import _send, _send_file

TASK = r'/api/squad/task/([0-9a-fA-F-]{36})'


def _body(handler):
    size = int(handler.headers.get('Content-Length', '0') or 0)
    if not 0 <= size <= 32_768:
        raise SQ.SquadError('Solicitação inválida.')
    if not size:
        return {}
    data = json.loads(handler.rfile.read(size))
    if not isinstance(data, dict):
        raise SQ.SquadError('Solicitação inválida.')
    return data


def handle(handler, method, path):
    if not path.startswith('/api/squad/'):
        return False
    path, _, query = path.partition('?')
    try:
        if method == 'GET' and path == '/api/squad/status':
            result = SQ.SESSION.status()
        elif method == 'POST' and path == '/api/squad/entrar':
            data = _body(handler)
            result = {'conectado': True, 'perfil': SQ.SESSION.login(data.get('email'), data.get('senha'))}
        elif method == 'POST' and path == '/api/squad/sair':
            SQ.SESSION.logout()
            result = {'conectado': False}
        elif method == 'GET' and path == '/api/squad/demandas':
            scope = (parse_qs(query).get('escopo') or ['minhas'])[0]
            result = SQ.demands(scope) if scope == 'todas' else SQ.demands()
        elif method == 'POST' and path == '/api/squad/iniciar':
            from . import squad_fluxo as SF
            if SQ.STORAGE.MAINTENANCE:
                raise SQ.SquadError('Aguarde a limpeza terminar antes de preparar a task.', 409)
            data = _body(handler)
            options = data.get('opcoes') if isinstance(data.get('opcoes'), dict) else {}
            result = SF.start(data.get('id'), options, getattr(handler, 'editor_profile', None))
        elif method == 'POST' and (m := re.fullmatch(TASK + r'/acao', path)):
            data = _body(handler)
            result = SQ.perform(m[1], data.get('acao'), data.get('dados') or {}, data.get('status'))
        elif method == 'POST' and (m := re.fullmatch(TASK + r'/baixar', path)):
            result = SQ.download(m[1])
        elif method == 'GET' and (m := re.fullmatch(TASK + r'/material', path)):
            meta = SQ.material_file(m[1])
            result = {k: v for k, v in meta.items() if k != 'caminho'}
        elif method == 'GET' and (m := re.fullmatch(TASK + r'/previsao', path)):
            result = SQ.prevision_hint(m[1])
        elif method == 'GET' and (m := re.fullmatch(TASK + r'/projeto', path)):
            result = SQ.project_info(m[1])
        elif method == 'GET' and path == '/api/squad/pendentes':
            result = SQ.pending()
        elif method == 'GET' and path == '/api/squad/projeto-local':
            result = SQ.local_config((parse_qs(query).get('pasta') or [''])[0])
        elif method == 'GET' and (m := re.fullmatch(TASK + r'/material/arquivo', path)):
            _send_file(handler, SQ.material_file(m[1])['caminho'])
            return True
        else:
            _send(handler, 404, {'erro': 'rota inválida'})
            return True
        _send(handler, 200, result)
    except SQ.SquadError as error:
        _send(handler, error.status_code, {'erro': str(error), 'estado': error.state})
    except (ValueError, OSError) as error:
        _send(handler, 400, {'erro': str(error)})
    return True
