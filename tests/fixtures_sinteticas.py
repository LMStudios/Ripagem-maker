"""Cria vídeos sintéticos para os testes quando tests/fixtures não existe.

As amostras reais (VSLs e takes de clientes) não vão para o Git. Sem elas, os testes que
só precisam de "um vídeo com áudio" ou de "uma pasta de takes" usam vídeos gerados aqui
pelo FFmpeg. Nada é sobrescrito: um arquivo ou uma pasta de takes que já existe na máquina fica como está.
Os JSON com casos reais (por exemplo, rosedil-resquicios-14.json) não são gerados: os
testes que dependem deles são pulados quando o arquivo falta.
"""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent / 'fixtures'
FFMPEG = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'

# Nome no padrão da pasta de takes, cor dominante e duração em segundos.
TAKES = [
    ('1 POTE - V - 1.mp4', 'red', 3),
    ('1 POTE - V - 2.mp4', 'green', 3),
    ('kit_3_yellow.mp4', 'yellow', 3),
    ('3 POTES - V.mp4', 'orange', 3),
    ('6 POTES - V.mp4', 'magenta', 3),
    ('UGC 01 - V.mp4', 'pink', 3),
    ('UGC 02 - V.mp4', 'cyan', 3),
    ('ESTEIRA - V.mp4', 'white', 3),
]


def _render(dest, args):
    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(suffix=dest.suffix, dir=dest.parent, prefix='.gerando-')
    os.close(handle)
    try:
        subprocess.run([FFMPEG, '-y', '-v', 'error', *args, temp], check=True)
        os.chmod(temp, 0o644)
        os.replace(temp, dest)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def auditoria():
    """VSL de 12 s com imagem em movimento e áudio."""
    path = FIXTURES / 'auditoria.mp4'
    _render(path, ['-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=25:d=12', '-f', 'lavfi', '-i', 'sine=frequency=330:duration=12',
                   '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest'])
    return path


def materiais_potes():
    """Pasta de takes: kits 1, 3 e 6, UGC sem quantidade e esteira."""
    folder = FIXTURES / 'MATERIAIS_POTES_TESTE'
    if folder.exists() and not (folder / '.sintetica').exists():
        return folder  # pasta real da máquina: não mistura arquivos gerados
    folder.mkdir(parents=True, exist_ok=True)
    (folder / '.sintetica').write_text('Gerada por tests/fixtures_sinteticas.py\n')
    for name, color, seconds in TAKES:
        _render(folder / name, ['-f', 'lavfi', '-i', f'color={color}:s=90x160:r=25:d={seconds}', '-an', '-c:v', 'libx264', '-pix_fmt', 'yuv420p'])
    return folder


def ensure():
    auditoria()
    materiais_potes()


ensure()
