"""Google (Interactions API): leitura de quadros, imagem e vídeo das cenas parecidas. Serviço pago.

Usa uma chave própria (`gemini_midia`), separada da chave do modo de uso: aquela pode continuar na faixa
gratuita, esta exige um projeto com faturamento. Aqui não há repetição automática de pedido pago: cada
chamada que gera imagem ou vídeo sai uma vez, e só depois de o editor autorizar o valor (plataforma/cenas.py).

Documentação lida em 23/12/2026: ai.google.dev/gemini-api/docs (interactions, image-generation, omni, pricing).
"""
import base64
import json
import math
import time
from pathlib import Path
from urllib.parse import urlparse

import requests

HOST = 'generativelanguage.googleapis.com'
BASE = 'https://' + HOST + '/v1beta/'
REVISION = '2026-05-20'
PROVIDER = 'gemini_midia'

READ_MODEL = 'gemini-3.5-flash-lite'
IMAGE_MODEL, IMAGE_LABEL = 'gemini-nano-banana-3', 'Nano Banana 3'
VIDEO_MODEL, VIDEO_LABEL = 'gemini-omni-1.2-flash', 'Gemini Omni Flash'

# Preço da tabela do Google (US$), arredondado para cima na tela: a imagem 1K sai a 0,0336 mais as fotos de
# referência; o vídeo 720p gasta 5.792 tokens por segundo a US$ 12 por milhão (0,0695 por segundo).
IMAGE_CENTS = 4
VIDEO_USD_SECOND = .0695
MIN_SECONDS, MAX_SECONDS = 3, 15

POLL_S = 8
POLL_LIMIT_S = 25 * 60
POLL_FAILURES = 8
RUNNING = {'in_progress', 'queued', 'requires_action'}
MAX_DOWNLOAD = 400 * 1024 * 1024


class Incerto(ValueError):
    """O pedido pago saiu daqui, mas a resposta não voltou: pode ter sido cobrado e não é repetido sozinho."""


class Falhou(ValueError):
    """O Google recusou ou encerrou a geração. `definitivo` indica que consultar de novo não muda o resultado."""

    def __init__(self, text, definitivo=True):
        super().__init__(text)
        self.definitivo = definitivo


def video_cents(seconds):
    return math.ceil(seconds * VIDEO_USD_SECOND * 100 + .5)


def key():
    from . import credenciais as C
    try:
        return C.key(PROVIDER)
    except RuntimeError as error:
        if 'Configure a chave' in str(error):
            raise ValueError('Cole a chave do Google para imagens e vídeos em Ajustes → Integrações e APIs. '
                             'Ela precisa de um projeto com faturamento ativo.') from None
        raise ValueError(str(error)) from None


def _headers(secret):
    return {'x-goog-api-key': secret, 'Api-Revision': REVISION}


def _detail(response):
    try:
        data = response.json()
    except ValueError:
        return ''
    if isinstance(data, list):
        data = data[0] if data else {}
    error = data.get('error') if isinstance(data, dict) else None
    return str((error or {}).get('message') or '') if isinstance(error, dict) else ''


def _refusal(response, what):
    """Texto claro para a recusa; o detalhe em inglês do Google vai no fim, curto."""
    code, detail = response.status_code, _detail(response)
    low = detail.lower()
    if code in (401, 403):
        text = 'O Google recusou a chave de imagens e vídeos. Confira a chave e o faturamento do projeto em Ajustes → Integrações e APIs.'
    elif code == 429:
        text = ('Esta chave não tem acesso pago: ' + what + ' não tem faixa gratuita. Ative o faturamento do projeto no Google AI Studio.'
                if 'free' in low or 'billing' in low or 'limit: 0' in low else
                'O limite do Google para esta chave foi atingido agora. Aguarde alguns minutos e tente de novo.')
    elif code == 404:
        text = 'O modelo de ' + what + ' não está disponível para esta chave do Google.'
    elif code == 400 and any(w in low for w in ('safety', 'policy', 'prohibited', 'blocked', 'recognizable', 'person')):
        text = 'O Google não aceitou gerar esta cena pelas regras de uso dele. Ajuste o texto ou use o modo "pessoa parecida".'
    elif code >= 500:
        text = 'O Google está fora do ar ou sobrecarregado agora. Tente de novo em alguns minutos.'
    else:
        text = f'O Google recusou o pedido de {what} (HTTP {code}).'
    return text + (' Resposta do Google: ' + detail[:300] if detail and code not in (401, 403) else '')


def picture(file):
    """Parte de imagem do pedido, a partir de um arquivo local."""
    data = Path(file).read_bytes()
    mime = 'image/png' if data[:8] == b'\x89PNG\r\n\x1a\n' else 'image/webp' if data[8:12] == b'WEBP' else 'image/jpeg'
    return {'type': 'image', 'mime_type': mime, 'data': base64.b64encode(data).decode('ascii')}


def text(value):
    return {'type': 'text', 'text': value}


def _create(secret, payload, timeout, what):
    try:
        response = requests.post(BASE + 'interactions', headers=_headers(secret), json=payload, timeout=(15, timeout))
    except requests.ConnectTimeout:
        raise Falhou('Não foi possível conectar ao Google. Confira a internet e tente de novo. Nada foi cobrado.') from None
    except requests.ConnectionError as error:
        # Sem conexão nenhuma (nome não resolvido, conexão recusada) o pedido não saiu daqui.
        if any(name in repr(error) for name in ('NameResolution', 'NewConnection', 'getaddrinfo')):
            raise Falhou('Não foi possível conectar ao Google. Confira a internet e tente de novo. Nada foi cobrado.') from None
        raise Incerto('A conexão caiu depois do envio e o Google não confirmou ' + what + '. Pode ter sido cobrado: confira o consumo no Google AI Studio antes de pedir de novo.') from None
    except requests.RequestException:
        raise Incerto('O Google não respondeu a tempo sobre ' + what + '. Pode ter sido cobrado: confira o consumo no Google AI Studio antes de pedir de novo.') from None
    return response


def _json(response, what):
    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise Incerto('O Google devolveu uma resposta ilegível sobre ' + what + '. Confira o consumo no Google AI Studio antes de pedir de novo.')
    return data


def outputs(data, kind):
    """Partes do tipo pedido nas respostas do modelo (REST não traz os atalhos output_image/output_video)."""
    found = []
    for step in data.get('steps') or []:
        if isinstance(step, dict) and step.get('type') == 'model_output':
            found += [c for c in step.get('content') or [] if isinstance(c, dict) and c.get('type') == kind]
    return found


def _failure(data, what):
    errors = [str(e.get('message') or e.get('code') or '') for e in data.get('errors') or [] if isinstance(e, dict)]
    if isinstance(data.get('error'), dict):
        errors.append(str(data['error'].get('message') or ''))
    said = ' '.join(p.get('text', '') for p in outputs(data, 'text')).strip()
    detail = ' '.join(e for e in errors if e) or said
    return ('O Google não entregou ' + what + '. Costuma ser a regra de uso dele (pessoa reconhecível, menor de idade ou texto sensível) '
            'ou uma falha passageira.' + (' Resposta do Google: ' + detail[:300] if detail else ''))


# ---------- leitura do quadro ----------

def read(secret, pictures, prompt, schema):
    """Descrição dos quadros em JSON. Leitura barata (menos de um centavo); nada fica guardado no Google."""
    payload = {'model': READ_MODEL, 'store': False, 'input': [*[picture(p) for p in pictures], text(prompt)],
               'response_format': {'type': 'text', 'mime_type': 'application/json', 'schema': schema}}
    response = _create(secret, payload, 90, 'a leitura do quadro')
    if not response.ok:
        raise Falhou(_refusal(response, 'leitura de imagem'))
    data = _json(response, 'a leitura do quadro')
    try:
        result = json.loads(''.join(p.get('text', '') for p in outputs(data, 'text')))
    except ValueError:
        result = None
    if not isinstance(result, dict):
        raise Falhou(_failure(data, 'a descrição do quadro'))
    return result


# ---------- imagem ----------

def image(secret, prompt, pictures, aspect, target):
    """Uma imagem 1K. Uma chamada, sem repetição automática."""
    payload = {'model': IMAGE_MODEL, 'store': False, 'input': [*[picture(p) for p in pictures], text(prompt)],
               'response_format': {'type': 'image', 'mime_type': 'image/jpeg', 'aspect_ratio': aspect, 'image_size': '1K'}}
    response = _create(secret, payload, 240, 'a imagem')
    if not response.ok:
        raise Falhou(_refusal(response, 'imagem'))
    data = _json(response, 'a imagem')
    content = next((c for c in reversed(outputs(data, 'image')) if c.get('data')), None)
    if not content:
        raise Falhou(_failure(data, 'a imagem'))
    _save(target, _decode(content['data'], 'a imagem'))
    return Path(target)


def _decode(value, what):
    try:
        data = base64.b64decode(value, validate=False)
    except (ValueError, TypeError):
        data = b''
    if len(data) < 100:
        raise Falhou('O Google devolveu ' + what + ' vazia ou ilegível.')
    return data


def _save(target, data):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + '.parcial')
    try:
        temporary.write_bytes(data)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


# ---------- vídeo ----------

def start_video(secret, prompt, still, aspect, seconds):
    """Pede o vídeo. Devolve (id, resposta): a resposta só vem quando o Google não aceita rodar em segundo plano."""
    payload = {'model': VIDEO_MODEL, 'input': [picture(still), text(prompt)],
               'response_format': {'type': 'video', 'aspect_ratio': aspect, 'resolution': '720p', 'duration': f'{int(seconds)}s'},
               'background': True}
    response = _create(secret, payload, 120, 'o vídeo')
    if response.status_code == 400 and 'background' in _detail(response).lower():
        # Recusa de parâmetro não gera nada nem cobra: o mesmo pedido segue com a conexão aberta.
        response = _create(secret, {k: v for k, v in payload.items() if k != 'background'}, 15 * 60, 'o vídeo')
    if not response.ok:
        raise Falhou(_refusal(response, 'vídeo'))
    data = _json(response, 'o vídeo')
    remote = str(data.get('id') or '')
    if not remote and not outputs(data, 'video'):
        raise Falhou(_failure(data, 'o vídeo'))
    return remote, data


def wait_video(secret, remote, job, data=None, sleep=time.sleep, clock=time.monotonic):
    """Acompanha o vídeo pelo id até ficar pronto. Consultar não gera nem cobra."""
    from . import ml_core as M
    begin, failures = clock(), 0
    while True:
        if data is not None:
            status = str(data.get('status') or '')
            if outputs(data, 'video'):
                return data
            if status and status not in RUNNING:
                raise Falhou(_failure(data, 'o vídeo'))
        if job.cancel:
            raise M.Cancelled()
        elapsed = clock() - begin
        if elapsed > POLL_LIMIT_S:
            raise Falhou('O Google ainda não terminou o vídeo. Use "Buscar o vídeo" mais tarde: não cobra de novo.', definitivo=False)
        job.step = f'O Google está gerando o vídeo · {int(elapsed // 60)}:{int(elapsed % 60):02d}'
        for _ in range(POLL_S * 2):
            if job.cancel:
                raise M.Cancelled()
            sleep(.5)
        try:
            response = requests.get(BASE + 'interactions/' + remote, headers=_headers(secret), timeout=(15, 120))
        except requests.RequestException:
            response = None
        if response is not None and response.ok:
            data, failures = _json(response, 'o vídeo'), 0
            continue
        if response is not None and response.status_code in (400, 401, 403, 404):
            raise Falhou('O Google não encontrou mais este vídeo com a chave atual.' if response.status_code == 404
                         else _refusal(response, 'vídeo'), definitivo=response.status_code == 404)
        data, failures = None, failures + 1
        if failures >= POLL_FAILURES:
            raise Falhou('A conexão com o Google caiu durante a espera. Use "Buscar o vídeo": não cobra de novo.', definitivo=False)


def save_video(secret, data, target, job=None, sleep=time.sleep):
    """Grava o vídeo devolvido (em linha ou por endereço do próprio Google)."""
    content = outputs(data, 'video')[-1]
    if content.get('data'):
        _save(target, _decode(content['data'], 'o vídeo'))
        return Path(target)
    address = str(content.get('uri') or '')
    name = address.split('files/')[-1].split(':')[0].split('?')[0] if 'files/' in address else ''
    host = urlparse(address).hostname if '://' in address else HOST
    if not name or not name.replace('-', '').replace('_', '').isalnum() or host != HOST:
        raise Falhou('O Google devolveu um endereço de vídeo desconhecido.', definitivo=False)
    try:
        for _ in range(60):
            info = requests.get(BASE + 'files/' + name, headers=_headers(secret), timeout=(15, 60))
            state = str((info.json() if info.ok else {}).get('state') or '')
            if state == 'ACTIVE':
                break
            if state == 'FAILED':
                raise Falhou('O Google não conseguiu finalizar o vídeo.')
            if job is not None and job.cancel:
                from . import ml_core as M
                raise M.Cancelled()
            sleep(5)
        with requests.get(BASE + 'files/' + name + ':download', params={'alt': 'media'}, headers=_headers(secret), timeout=(15, 300)) as response:
            if not response.ok:
                raise Falhou(_refusal(response, 'vídeo'), definitivo=False)
            data = response.content
    except requests.RequestException:
        raise Falhou('A conexão caiu ao baixar o vídeo pronto. Use "Buscar o vídeo": não cobra de novo.', definitivo=False) from None
    if not 1000 < len(data) <= MAX_DOWNLOAD:
        raise Falhou('O vídeo baixado veio vazio ou grande demais.', definitivo=False)
    _save(target, data)
    return Path(target)


def forget(secret, remote):
    """Apaga do Google o pedido já baixado (imagem enviada e vídeo). Falhar aqui não atrapalha a cena."""
    if not remote:
        return
    try:
        requests.delete(BASE + 'interactions/' + remote, headers=_headers(secret), timeout=(10, 20))
    except requests.RequestException:
        pass
