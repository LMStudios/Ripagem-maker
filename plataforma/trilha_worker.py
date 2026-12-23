#!/usr/bin/env python3
"""Separação de música num processo próprio (chamado por `trilha_continua.Apart`).

O modelo usa de 0,6 a 2 GB. Dentro do app essa memória ficava presa até ele fechar; aqui ela volta para o computador
quando a preparação termina, e uma falha da placa de vídeo não derruba o app.

Conversa pela entrada e pela saída, sem arquivo temporário: recebe a quantidade de amostras (int64) e o áudio
estéreo (float32); devolve no mesmo formato. Quantidade zero encerra.
"""
import os
import struct
import sys
from pathlib import Path


def read_exact(stream, size):
    parts = []
    while size:
        data = stream.read(size)
        if not data:
            raise EOFError
        parts.append(data)
        size -= len(data)
    return b''.join(parts)


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    source, target = sys.stdin.buffer, os.fdopen(os.dup(sys.stdout.fileno()), 'wb')
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())  # avisos das bibliotecas não podem entrar no meio do áudio
    import numpy as np
    from plataforma import trilha_continua as TC
    while True:
        try:
            count = struct.unpack('<q', read_exact(source, 8))[0]
            if count <= 0:
                return
            mix = np.frombuffer(read_exact(source, count * 8), dtype='<f4').reshape(2, count)
        except EOFError:
            return
        music = np.ascontiguousarray(TC.separate(mix), dtype='<f4')
        target.write(struct.pack('<q', music.shape[1]))
        target.write(music.tobytes())
        target.flush()


if __name__ == '__main__':
    main()
    sys.stderr.flush()
    os._exit(0)  # sem a finalização das bibliotecas nativas, como em ocr_worker.py
