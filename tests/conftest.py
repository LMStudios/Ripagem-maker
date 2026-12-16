import pytest


@pytest.fixture(autouse=True)
def _separador_sem_download(monkeypatch):
    """Os testes nunca baixam o modelo de separação de música (67 MB): sem ele, a montagem segue como antes."""
    from plataforma import trilha_continua as TC

    def offline(job=None):
        raise OSError('download do separador desativado nos testes')
    monkeypatch.setattr(TC, 'ensure_model', offline)
