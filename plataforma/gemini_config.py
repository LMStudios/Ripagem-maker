"""Modelo único, explícito e com faixa gratuita; nunca faz fallback pago."""
MODEL='gemini-3.5-flash-lite'
MODEL_LABEL='Gemini 3.5 Flash-Lite'
BASE_URL='https://generativelanguage.googleapis.com/v1beta/models/'
def unavailable():
 return 'O modelo '+MODEL+' não está disponível para esta chave/projeto do Google (HTTP 404). Confira o projeto em Ajustes → Integrações e APIs. Nenhum texto foi alterado.'


TRANSIENT = {500, 502, 503, 504}
WAITS = (2, 6)  # segundos antes da 2ª e da 3ª tentativa


def post(url, key, payload, timeout, sleep=None):
    """POST ao Gemini com até 3 tentativas quando o serviço está sobrecarregado (503) ou a conexão cai.

    Cota (429), chave (400/401/403) e modelo (404) voltam na hora: repetir não resolve e gastaria cota.
    Medido em 12/2026: as falhas de "Adaptar modo de uso com Gemini" eram todas HTTP 503 passageiros."""
    import time
    import requests
    sleep = sleep or time.sleep
    for attempt in range(len(WAITS) + 1):
        last = attempt == len(WAITS)
        try:
            r = requests.post(url, headers={'x-goog-api-key': key}, json=payload, timeout=timeout)
        except requests.RequestException:
            if last:
                raise
            sleep(WAITS[attempt])
            continue
        if r.status_code not in TRANSIENT or last:
            return r
        try:
            wait = min(20.0, max(float(r.headers.get('Retry-After', 0)), WAITS[attempt]))
        except (TypeError, ValueError):
            wait = WAITS[attempt]
        sleep(wait)
