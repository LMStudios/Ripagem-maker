import pytest


@pytest.fixture(autouse=True)
def _separador_sem_download(monkeypatch):
    """Os testes nunca baixam o modelo de separação de música (67 MB): sem ele, a montagem segue como antes."""
    from plataforma import trilha_continua as TC

    def offline(job=None):
        raise OSError('download do separador desativado nos testes')
    monkeypatch.setattr(TC, 'ensure_model', offline)


@pytest.fixture(autouse=True)
def _gemini_sem_rede(monkeypatch):
    """Nenhum teste consulta o Gemini de verdade, mesmo com chave neste computador."""
    import requests
    from plataforma import gemini_config
    real = requests.post

    def offline(url, *args, **kwargs):
        if str(url).startswith(gemini_config.BASE_URL):
            raise requests.ConnectionError('Gemini desativado nos testes')
        return real(url, *args, **kwargs)
    monkeypatch.setattr(requests, 'post', offline)
    from plataforma import leitura_uso
    monkeypatch.setattr(leitura_uso, 'WAITS', ())  # sem espera de sobrecarga
