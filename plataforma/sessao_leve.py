"""Modelos do onnxruntime (busca de texto na imagem, separação de música) sem ocupar o computador inteiro.

Duas economias, com o mesmo resultado:
- As threads do onnxruntime ficam girando à toa entre uma conta e outra. Aqui elas dormem (`options`).
- Nos Macs com chip Apple, a placa de vídeo faz a conta pesada quando o tamanho da entrada se repete. O CoreML só é
  rápido com o tamanho fixo: a versão antiga o abria com tamanho livre e perdia para o processador. Medido num quadro
  de 960x1216: processador 266 ms e 466 ms de CPU; placa 35 ms e 14 ms de CPU. Num bloco de música: 1,33 s e 5,7 s de
  CPU com 2 GB de memória; placa 0,28 s, 0,01 s de CPU e 0,4 GB.

Cada tamanho novo é conferido com o processador nas primeiras contas, e o resultado fica guardado até o macOS ou o
motor mudarem. Se a placa falhar ou responder diferente, o processo segue no processador.
"""
import contextlib
import hashlib
import os
import platform
import shutil
import sys
import threading
from pathlib import Path

CPU = 'CPUExecutionProvider'
COREML = 'CoreMLExecutionProvider'
CACHE = Path(__file__).resolve().parent / 'workspace' / 'componentes' / 'placa_de_video'
AFTER = 3          # abrir um tamanho na placa custa ~1 s: só vale para tamanhos que se repetem
SIZES = 3          # tamanhos abertos ao mesmo tempo
CHECKS = 2         # contas feitas também no processador, para conferir
KEEP = 8           # modelos compilados guardados em disco (20 MB cada formato de vídeo, 130 MB o da música)
TOLERANCE = .01    # diferença aceita, em relação ao maior valor (medido: 0,0001)


def options(threads=None):
    import onnxruntime as ort
    value = ort.SessionOptions()
    value.log_severity_level = 3
    value.enable_cpu_mem_arena = False  # a arena segura a memória do maior pico até o processo fechar
    if threads:
        value.intra_op_num_threads = int(threads)
    value.add_session_config_entry('session.intra_op.allow_spinning', '0')
    return value


def supported():
    """Placa de vídeo do Mac com chip Apple. RIPAGEM_SEM_PLACA=1 mantém tudo no processador."""
    return sys.platform == 'darwin' and platform.machine() == 'arm64' and os.environ.get('RIPAGEM_SEM_PLACA') != '1'


@contextlib.contextmanager
def _one_at_a_time():
    """Dois processos abrindo o mesmo modelo gravariam o mesmo arquivo do CoreML ao mesmo tempo."""
    import fcntl
    CACHE.mkdir(parents=True, exist_ok=True)
    with open(CACHE / '.trava', 'w') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _folder(path, shape):
    """Uma pasta por modelo e tamanho: o CoreML não pode reaproveitar o que compilou para outro formato de vídeo."""
    return CACHE / (Path(path).stem[:40] + '-' + 'x'.join(map(str, shape)))


def _prune(current):
    others = sorted((d for d in CACHE.iterdir() if d.is_dir() and d != current), key=lambda d: d.stat().st_mtime, reverse=True)
    for old in others[KEEP - 1:]:
        shutil.rmtree(old, ignore_errors=True)


def _open_coreml(path, shape):
    import onnxruntime as ort
    if COREML not in ort.get_available_providers():
        raise RuntimeError('CoreML indisponível neste motor.')
    value = options(1)
    declared = ort.InferenceSession(path, options(1), providers=[CPU]).get_inputs()[0].shape
    for name, size in zip(declared, shape):
        if isinstance(name, str):
            value.add_free_dimension_override_by_name(name, size)
    folder = _folder(path, shape)
    with _one_at_a_time():
        folder.mkdir(exist_ok=True)
        os.utime(folder)
        _prune(folder)
        session = ort.InferenceSession(path, value, providers=[(COREML, {
            'ModelFormat': 'MLProgram', 'MLComputeUnits': 'CPUAndGPU', 'ModelCacheDirectory': str(folder)}), CPU])
    if session.get_providers()[0] != COREML:
        raise RuntimeError('O CoreML não aceitou o modelo.')
    return session


def _approval(path, shape):
    """Arquivo que registra: neste Mac, este modelo com este tamanho já respondeu igual ao processador."""
    import onnxruntime as ort
    file = Path(path)
    key = '|'.join(map(str, (file.name, file.stat().st_size, shape, ort.__version__, platform.mac_ver()[0])))
    return CACHE / ('conferido-' + hashlib.sha1(key.encode()).hexdigest()[:16])


class Session:
    """Troca direta de uma `InferenceSession` de uma entrada: tamanhos repetidos vão para a placa de vídeo."""

    def __init__(self, cpu, path, after=AFTER, opener=_open_coreml):
        self._cpu, self._path, self._after, self._opener = cpu, str(path), after, opener
        self._input = cpu.get_inputs()[0].name
        self._seen, self._fast, self._checks, self._approved = {}, {}, {}, {}
        self._lock = threading.Lock()
        self.off = ''  # motivo de ter ficado no processador

    def __getattr__(self, name):
        return getattr(self._cpu, name)

    def _give_up(self, why):
        self.off = str(why).replace('\n', ' ')[:200] or 'falha'
        self._fast.clear()
        print(f'Placa de vídeo indisponível para este modelo ({self.off}). Usando o processador.', file=sys.stderr, flush=True)

    def _session_for(self, shape):
        with self._lock:
            if self.off:
                return None
            found = self._fast.get(shape)
            if found is None and len(self._fast) < SIZES:
                self._seen[shape] = self._seen.get(shape, 0) + 1
                if shape not in self._approved:
                    try:
                        self._approved[shape] = _approval(self._path, shape).exists()
                    except OSError:
                        self._approved[shape] = False
                if self._approved[shape] or self._seen[shape] >= self._after:
                    try:
                        found = self._fast[shape] = self._opener(self._path, shape)
                        self._checks[shape] = 0 if self._approved[shape] else CHECKS
                    except Exception as error:  # noqa: BLE001 - qualquer falha da placa volta para o processador
                        shutil.rmtree(_folder(self._path, shape), ignore_errors=True)  # modelo compilado pela metade não pode sobrar
                        self._give_up(error)
                        return None
            return found

    def run(self, outputs, feeds, *extra):
        import numpy as np
        shape = tuple(feeds[self._input].shape)
        fast = self._session_for(shape)
        if fast is None:
            return self._cpu.run(outputs, feeds, *extra)
        try:
            result = fast.run(outputs, feeds)
        except Exception as error:  # noqa: BLE001
            self._give_up(error)
            return self._cpu.run(outputs, feeds, *extra)
        if self._checks.get(shape, 0) > 0:
            self._checks[shape] -= 1
            expected = self._cpu.run(outputs, feeds, *extra)
            for a, b in zip(expected, result):
                gap = float(np.abs(a - b).max()) if a.shape == b.shape and a.size else (0.0 if a.shape == b.shape else np.inf)
                if not gap <= TOLERANCE * max(float(np.abs(a).max()) if a.size else 0.0, 1e-6):
                    self._give_up('a resposta saiu diferente da do processador')
                    return expected
            if not self._checks[shape]:
                with contextlib.suppress(OSError):
                    _approval(self._path, shape).touch()
        return result
