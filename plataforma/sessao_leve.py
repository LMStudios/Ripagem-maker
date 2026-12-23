"""Modelos do onnxruntime (busca de texto na imagem, separação de música) sem ocupar o computador inteiro.

Duas economias, com o mesmo resultado:
- As threads do onnxruntime ficam girando à toa entre uma conta e outra. Aqui elas dormem (`options`).
- Nos Macs com chip Apple, a placa de vídeo faz a conta pesada quando o tamanho da entrada se repete. O CoreML só é
  rápido com o tamanho fixo: a versão antiga o abria com tamanho livre e perdia para o processador. Medido num quadro
  de 960x1216: processador 266 ms e 466 ms de CPU; placa 35 ms e 14 ms de CPU. Num bloco de música: 1,33 s e 5,7 s de
  CPU com 2 GB de memória; placa 0,28 s, 0,01 s de CPU e 0,4 GB.

- No Windows, a placa (DirectML: NVIDIA, AMD ou Intel) entra do mesmo jeito, com o tamanho fixado ao abrir. Como há
  placas mais lentas que o processador, ela só fica se fizer a conta em até metade do tempo dele.

Cada tamanho novo é conferido com o processador nas primeiras contas, e o resultado fica guardado até o sistema ou o
motor mudarem (no Windows, também por tempo: o driver muda sem aviso). Se a placa falhar, responder diferente ou
fechar o programa, a leitura segue no processador.
"""
import contextlib
import hashlib
import json
import os
import platform
import shutil
import sys
import threading
import time
from pathlib import Path

CPU = 'CPUExecutionProvider'
COREML = 'CoreMLExecutionProvider'
DML = 'DmlExecutionProvider'
CACHE = Path(__file__).resolve().parent / 'workspace' / 'componentes' / 'placa_de_video'
AFTER = 3          # abrir um tamanho na placa custa ~1 s: só vale para tamanhos que se repetem
SIZES = 3          # tamanhos abertos ao mesmo tempo
CHECKS = 2         # contas feitas também no processador, para conferir
KEEP = 8           # modelos compilados guardados em disco (20 MB cada formato de vídeo, 130 MB o da música)
TOLERANCE = .01    # diferença aceita, em relação ao maior valor (medido: 0,0001)
# Só no Windows:
WARM_CHECKS = 3    # a primeira conta da placa inclui a preparação: o tempo vale a partir da segunda
HALF = .5          # tempo máximo da placa em relação ao processador para ela ficar
WHOLE = .25        # até aqui, ler o quadro inteiro na placa sai mais barato que só um recorte no processador
GOOD_DAYS, BAD_DAYS = 30, 7
STALE_S = 600      # teste que não terminou nesse tempo: o processo foi fechado no meio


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


def windows():
    """Windows com o motor que fala com a placa de vídeo. Quem decide se ela fica é a medição, em `Session`."""
    if sys.platform != 'win32' or os.environ.get('RIPAGEM_SEM_PLACA') == '1':
        return False
    import onnxruntime as ort
    return DML in ort.get_available_providers()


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


def _open_dml(path, shape):
    import onnxruntime as ort
    value = options(1)
    value.enable_mem_pattern = False  # exigências do DirectML
    value.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    declared = ort.InferenceSession(path, options(1), providers=[CPU]).get_inputs()[0].shape
    for name, size in zip(declared, shape):
        if isinstance(name, str):
            value.add_free_dimension_override_by_name(name, size)
    # Notebook com duas placas: a de alto desempenho.
    session = ort.InferenceSession(path, value, providers=[(DML, {'performance_preference': 'high_performance', 'device_filter': 'gpu'}), CPU])
    if session.get_providers()[0] != DML:
        raise RuntimeError('O DirectML não aceitou o modelo.')
    return session


def _approval(path, shape, name='conferido', base=''):
    """Arquivo que registra: neste computador, este modelo com este tamanho já respondeu igual ao processador."""
    import onnxruntime as ort
    file = Path(path)
    key = '|'.join(map(str, (file.name, file.stat().st_size, shape, ort.__version__, platform.mac_ver()[0] or platform.version(), *([base] if base else []))))
    return CACHE / (name + '-' + hashlib.sha1(key.encode()).hexdigest()[:16])


def _valid(file, days):
    try:
        return time.time() - file.stat().st_mtime < days * 86400
    except OSError:
        return False


def _read(file):
    try:
        return json.loads(file.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def situation():
    """O que a última conferência decidiu neste computador: {placa, vezes, motivo}. Vazio se ainda não houve."""
    try:
        files = [f for name, days in (('conferido', GOOD_DAYS if sys.platform == 'win32' else 10000), ('recusado', BAD_DAYS))
                 for f in CACHE.glob(name + '-*') if _valid(f, days)]
        last = max(files, key=lambda f: f.stat().st_mtime)
    except (OSError, ValueError):
        return {}
    data = _read(last)
    if last.name.startswith('recusado'):
        return {'placa': False, 'motivo': data.get('motivo') or ''}
    return {'placa': True, **({'vezes': round(1 / data['relacao'], 1)} if data.get('relacao') else {})}


def died():
    """Um processo de leitura fechou no meio do teste da placa? Anota a recusa: a nova tentativa fica no processador."""
    left = list(CACHE.glob('tentando-*')) if CACHE.is_dir() else []
    for file in left:
        with contextlib.suppress(OSError):
            (CACHE / ('recusado-' + file.name.split('-')[1])).write_text(json.dumps({'motivo': 'a placa de vídeo fechou a leitura durante o teste'}), encoding='utf-8')
            file.unlink()
    return bool(left)


class Session:
    """Troca direta de uma `InferenceSession` de uma entrada: tamanhos repetidos vão para a placa de vídeo."""

    def __init__(self, cpu, path, after=AFTER, opener=None, measured=None):
        self._measured = sys.platform == 'win32' if measured is None else measured  # a placa precisa provar que é mais rápida
        self._cpu, self._path, self._after = cpu, str(path), after
        self._opener = opener or (_open_dml if self._measured else _open_coreml)
        base = cpu.get_providers()[0] if self._measured and hasattr(cpu, 'get_providers') else CPU
        self._base = '' if base == CPU else base
        self._ratios, self._times = {}, {}
        self._input = cpu.get_inputs()[0].name
        self._seen, self._fast, self._checks, self._approved = {}, {}, {}, {}
        self._lock = threading.Lock()
        self.off = ''  # motivo de ter ficado no processador

    def __getattr__(self, name):
        return getattr(self._cpu, name)

    @property
    def whole(self):
        """Vale mandar o quadro inteiro para a placa em vez de ler só um recorte no processador?"""
        return not self.off and (not self._measured or bool(self._ratios) and max(self._ratios.values()) <= WHOLE)

    def _mark(self, name, shape):
        return _approval(self._path, shape, name, self._base)

    def _trying(self, shape):
        return Path(str(self._mark('tentando', shape)) + f'-{os.getpid()}')

    def _known(self, shape):
        """Já conferido antes? No Windows vale por um tempo e guarda a medição; recusa recente desliga a placa."""
        try:
            good = self._mark('conferido', shape)
            if not self._measured:
                return good.exists()
            bad = self._mark('recusado', shape)
            if _valid(bad, BAD_DAYS):
                self.off = _read(bad).get('motivo') or 'recusada antes'
                return False
            ratio = _read(good).get('relacao') if _valid(good, GOOD_DAYS) else None
            if ratio:
                self._ratios[shape] = ratio
                return True
            tries = [f for f in CACHE.glob(self._mark('tentando', shape).name + '-*') if time.time() - f.stat().st_mtime > STALE_S]
            if len(tries) >= 2:
                for file in tries:
                    file.unlink(missing_ok=True)
                self._refuse(shape, 'a placa de vídeo fechou a leitura durante o teste')
        except OSError:
            pass
        return False

    def _refuse(self, shape, why):
        self._give_up(why)
        if self._measured:
            with contextlib.suppress(OSError):
                CACHE.mkdir(parents=True, exist_ok=True)
                self._mark('recusado', shape).write_text(json.dumps({'motivo': self.off}, ensure_ascii=False), encoding='utf-8')
                self._trying(shape).unlink(missing_ok=True)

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
                    self._approved[shape] = self._known(shape)
                    if self.off:
                        return None
                if self._approved[shape] or self._seen[shape] >= self._after:
                    try:
                        if self._measured and not self._approved[shape]:
                            CACHE.mkdir(parents=True, exist_ok=True)
                            self._trying(shape).touch()
                        found = self._fast[shape] = self._opener(self._path, shape)
                        self._checks[shape] = 0 if self._approved[shape] else WARM_CHECKS if self._measured else CHECKS
                    except Exception as error:  # noqa: BLE001 - qualquer falha da placa volta para o processador
                        shutil.rmtree(_folder(self._path, shape), ignore_errors=True)  # modelo compilado pela metade não pode sobrar
                        self._refuse(shape, error)
                        return None
            return found

    def run(self, outputs, feeds, *extra):
        import numpy as np
        shape = tuple(feeds[self._input].shape)
        fast = self._session_for(shape)
        if fast is None:
            return self._cpu.run(outputs, feeds, *extra)
        checking = self._checks.get(shape, 0) > 0
        try:
            started = time.perf_counter()
            result = fast.run(outputs, feeds)
            spent = time.perf_counter() - started
        except Exception as error:  # noqa: BLE001
            self._refuse(shape, error) if checking else self._give_up(error)
            return self._cpu.run(outputs, feeds, *extra)
        if checking:
            self._checks[shape] -= 1
            started = time.perf_counter()
            expected = self._cpu.run(outputs, feeds, *extra)
            self._times.setdefault(shape, []).append((spent, time.perf_counter() - started))
            for a, b in zip(expected, result):
                gap = float(np.abs(a - b).max()) if a.shape == b.shape and a.size else (0.0 if a.shape == b.shape else np.inf)
                if not gap <= TOLERANCE * max(float(np.abs(a).max()) if a.size else 0.0, 1e-6):
                    self._refuse(shape, 'a resposta saiu diferente da do processador')
                    return expected
            if not self._checks[shape]:
                times = self._times.pop(shape)
                ratio = min(t[0] for t in times) / max(min(t[1] for t in times), 1e-9)
                if self._measured and ratio > HALF:
                    self._refuse(shape, f'a placa levou {round(ratio * 100)}% do tempo do processador, sem ganho que compense')
                    return expected
                self._ratios[shape] = max(ratio, 1e-3)
                with contextlib.suppress(OSError):
                    if self._measured:
                        self._mark('conferido', shape).write_text(json.dumps({'relacao': round(self._ratios[shape], 3)}), encoding='utf-8')
                        self._trying(shape).unlink(missing_ok=True)
                    else:
                        self._mark('conferido', shape).touch()
        return result
