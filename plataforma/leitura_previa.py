"""Leitura da imagem adiantada enquanto a transcrição acontece na nuvem.

A leitura genérica dos quadros (OCR por minuto) não depende do nome do produto nem da primeira
menção: é a mesma que a busca visual faria depois. Começar ao receber o vídeo aproveita o tempo
em que o computador só espera o AssemblyAI. Os minutos lidos vão para a pasta do projeto com a
mesma chave da busca, que os reaproveita e lê só o que faltar. Nada muda nos resultados.

Roda com prioridade baixa, do meio do vídeo para o fim (onde fica a oferta e quase toda troca)
e depois do meio para o começo. Para antes de o vídeo ser movido para o projeto: no Windows um
arquivo aberto por outro processo não pode ser movido.
"""
import shutil
import threading
import time
import types
from pathlib import Path

from . import deteccao_visual as D, ml_core as M, recursos_leitura as RL, trocas as T

ONE = threading.Lock()   # uma leitura adiantada por vez


def visual_busy():
    """Uma busca visual em andamento tem prioridade: é o que o editor está esperando."""
    return any(j.kind == 'deteccao_visual' and j.status in ('na_fila', 'executando') for j in list(M.JOBS.values()))


def order(units, duration):
    """Do meio do vídeo até o fim, depois para trás até o começo.

    A busca começa 2 min antes da 1ª menção; na transcrição da segunda metade essa menção fica
    depois do meio, então a janela quase sempre começa a partir de 2 min antes do meio.
    """
    middle = duration / 2 - D.MARGIN_S
    later = [u for u in units if u + D.UNIT_S > middle]
    earlier = [u for u in units if u + D.UNIT_S <= middle]
    return later + earlier[::-1]


class PreRead:
    def __init__(self, video):
        self.video = Path(video)
        self.staging = self.video.with_name(self.video.name + '.leitura')
        self.job = types.SimpleNamespace(cancel=False, params={'automatico': True}, pct=0.0, step='', progress=None)
        self.key = None
        self.size = None
        self.error = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def _wait_turn(self):
        while visual_busy():
            if self.job.cancel:
                raise M.Cancelled()
            time.sleep(1)

    def _run(self):
        if not ONE.acquire(blocking=False):
            return  # outra leitura adiantada já usa o processador
        try:
            info = T.probe(self.video, False)
            if not info['video']:
                return
            self.key = D.key_for(self.video)
            self.size = self.video.stat().st_size
            directory = self.staging / ('ocr_' + self.key)
            directory.mkdir(parents=True, exist_ok=True)
            pending = [u for u in order(D.units(0.0, info['duration']), info['duration']) if not D.unit_file(directory, u).exists()]
            # Em partes pequenas, cedendo a vez a qualquer busca visual que comece no meio do caminho.
            while pending and not self.job.cancel:
                self._wait_turn()
                count = RL.budget(len(pending), True)[0]
                chunk, pending = pending[:count], pending[count:]
                D.run_workers(self.job, None, chunk, info, directory=directory, label='Leitura adiantada da imagem',
                              phase='Leitura adiantada', video=self.video)
        except M.Cancelled:
            pass
        except Exception as error:  # noqa: BLE001 - a leitura adiantada nunca atrapalha a transcrição
            self.error = str(error)
        finally:
            ONE.release()

    def stop(self, timeout=30):
        """Encerra os processos de leitura; os minutos completos ficam guardados."""
        self.job.cancel = True
        self.thread.join(timeout)
        return not self.thread.is_alive()

    def read_units(self):
        if not self.key:
            return 0
        return len(list((self.staging / ('ocr_' + self.key)).glob('unidade_*.jsonl')))

    def adopt(self, out):
        """Leva os minutos lidos para o cache do projeto.

        É o mesmo arquivo, só movido. A data pode perder precisão ao ir para outro disco (exFAT, FAT32,
        HFS+), então confere o tamanho e usa a chave do arquivo já movido.
        """
        stopped = self.stop()
        moved = 0
        try:
            source = self.staging / ('ocr_' + str(self.key))
            if stopped and self.key and source.is_dir() and T.source(out).stat().st_size == self.size:
                key = D.source_key(out)
                target = D.folder(out) / ('ocr_' + key)
                target.mkdir(parents=True, exist_ok=True)
                for unit in source.glob('unidade_*.jsonl'):
                    if not (target / unit.name).exists():
                        shutil.move(str(unit), str(target / unit.name))
                        moved += 1
            if moved:
                # Arquivo próprio: o estado da busca ainda não existe e nasce depois, com o nome do produto.
                T.write(D.folder(out) / 'leitura_adiantada.json', {'minutos': moved, 'chave': key})
        except (OSError, ValueError):
            moved = 0
        finally:
            self.discard()
        return moved

    def discard(self):
        if self.thread.is_alive():
            self.stop()
        shutil.rmtree(self.staging, ignore_errors=True)


def start(video, prod):
    """Começa a leitura adiantada quando a busca visual vai rodar neste trabalho; senão devolve None."""
    if prod is None or prod.get('otimizacao') or prod.get('auto_visual') is False:
        return None
    try:
        return PreRead(video).start()
    except (OSError, RuntimeError):
        return None
