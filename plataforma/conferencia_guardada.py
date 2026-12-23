"""Guarda o resultado das conferências pesadas da VSL enquanto os arquivos do projeto não mudam.

A lista de VSLs é relida a cada poucos segundos. Varrer a transcrição inteira de uma VSL parada leva até meio
segundo, e o resultado só muda quando algum arquivo do projeto muda (plano, transcrição, áudios, decisões).
A marca cobre os arquivos e as pastas do projeto, de `trocas` e de `trocas/visuais`: áudio criado ou apagado
muda a data da própria pasta. O prazo curto cobre o que vem de fora do projeto (grafias da ficha, aprendizado).
"""
import copy
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path

MAX_AGE_S = 300
KEEP = 64
_LOCK = threading.Lock()
_saved = OrderedDict()


def _inside(folder):
    """Quantos itens a pasta tem. Criar e apagar no mesmo passo do relógio (15 ms no Windows) deixa a data igual."""
    with os.scandir(folder) as entries:
        return sum(1 for _ in entries)


def stamp(out):
    """Nome, data e tamanho de tudo que está direto nas pastas do projeto. Só lê listagens, não abre arquivo."""
    out = Path(out)
    rows = []
    for folder in (out, out / 'trocas', out / 'trocas' / 'visuais'):
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name in ('trocas', 'visuais') and entry.is_dir():
                        continue  # o conteúdo delas já entra arquivo por arquivo
                    # No Windows a listagem devolve data atrasada (e nenhum número de arquivo): pergunta a cada arquivo.
                    info = os.stat(entry.path) if os.name == 'nt' else entry.stat()
                    rows.append((folder.name, entry.name, info.st_mtime_ns, info.st_size, info.st_ino,
                                 _inside(entry.path) if entry.is_dir() else 0))
        except OSError:
            continue
    return tuple(sorted(rows))


def get(out, kind, compute):
    """Resultado de `compute()` para este projeto. Quem recebe pode alterar: é sempre uma cópia."""
    key = (str(out), kind)
    mark = stamp(out)  # antes do cálculo: mudança no meio dele faz a próxima leitura recalcular
    now = time.monotonic()
    with _LOCK:
        found = _saved.get(key)
        if found and found[0] == mark and now - found[1] < MAX_AGE_S:
            _saved.move_to_end(key)
            return copy.deepcopy(found[2])
    value = compute()
    with _LOCK:
        _saved[key] = (mark, now, copy.deepcopy(value))
        _saved.move_to_end(key)
        while len(_saved) > KEEP:
            _saved.popitem(last=False)
    return value


def clear():
    with _LOCK:
        _saved.clear()
