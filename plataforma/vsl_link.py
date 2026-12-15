"""VSL por link para o Fatiador: baixa para a pasta de envios e entrega um token ao /upload.

O arquivo não entra na biblioteca de vídeos. O /upload troca o token pelo arquivo baixado
e segue exatamente o mesmo caminho de um arquivo enviado pelo navegador.
"""
import re
import shutil
import uuid
from pathlib import Path
from urllib.parse import unquote, urlparse

from . import demandas as D, ml_core as M

TOKEN = re.compile(r'[0-9a-f]{32}')


def folder(uploads):
    return Path(uploads) / 'links'


def _name(url):
    stem = unquote(Path(urlparse(url).path).name)
    return stem if re.search(r'\.(?:mp4|mov|m4v|mkv|webm)$', stem, re.I) and len(stem) <= 120 else 'VSL do link.mp4'


def download(job, url, uploads):
    D.check_url(url)
    root = folder(uploads)
    root.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(root).free
    if free < 1024 ** 3:
        raise ValueError('Espaço insuficiente para baixar a VSL. Libere pelo menos 1 GB e tente de novo.')
    token = uuid.uuid4().hex
    dest = root / f'{token}.mp4'
    try:
        D.fetch_to(job, url, dest, 'a VSL')
        info = M.probe(dest)
        if not info.get('tem_audio'):
            raise ValueError('O link baixado não tem áudio. Confira se é a VSL finalizada.')
        return {'fonte': token, 'nome': _name(url), 'bytes': dest.stat().st_size}
    except Exception:
        dest.unlink(missing_ok=True)
        raise


def claim(uploads, token, dst):
    """Move o arquivo baixado para o destino do envio. Token inválido ou usado não abre nenhum arquivo."""
    token = str(token or '')
    if not TOKEN.fullmatch(token):
        raise ValueError('Baixe a VSL do link novamente.')
    source = folder(uploads) / f'{token}.mp4'
    if not source.is_file():
        raise ValueError('O arquivo baixado não está mais disponível. Baixe a VSL do link novamente.')
    source.replace(dst)
    return Path(dst)
