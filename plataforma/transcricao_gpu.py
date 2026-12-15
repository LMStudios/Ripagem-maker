"""Transcrição local na placa de vídeo NVIDIA, só depois de verificada.

O faster-whisper roda na CPU por padrão. Com uma placa NVIDIA, ele pode usar CUDA, desde que as
bibliotecas cuBLAS 12 e cuDNN 9 estejam no computador. O instalador do app não as leva (são ~1 GB),
então elas são baixadas só por quem ativar a opção em Ajustes: os pacotes oficiais da NVIDIA no PyPI,
com versão e SHA-256 fixos aqui. Depois do download, o app carrega o modelo na placa e transcreve um
trecho de teste. A opção só liga se isso der certo. Em qualquer falha durante uma transcrição, o
processo continua na CPU (ver asr_worker.run_fw).

No Mac com Apple Silicon a transcrição já usa a GPU (MLX). Placas Intel e AMD não são aceitas pelo
faster-whisper: nelas a transcrição continua no processador, com prioridade baixa.
"""
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from . import armazenamento as S, ml_core as M

KEY = 'transcricao_gpu'
DIR = M.WS / 'componentes' / 'cuda12'
JOB_KIND = 'placa_video'
NEEDED = ('cublas64_12.dll', 'cublasLt64_12.dll', 'cudnn64_9.dll', 'cudnn_ops64_9.dll', 'cudnn_cnn64_9.dll')
PACKAGES = (
    {'nome': 'cuBLAS 12', 'arquivo': 'nvidia_cublas_cu12-12.4.5.8-py3-none-win_amd64.whl', 'tamanho': 396895858,
     'sha256': '5a796786da89203a0657eda402bcdcec6180254a8ac22d72213abc42069522dc', 'pasta': 'nvidia/cublas/bin/',
     'url': 'https://files.pythonhosted.org/packages/e2/2a/4f27ca96232e8b5269074a72e03b4e0d43aa68c9b965058b1684d07c6ff8/'
            'nvidia_cublas_cu12-12.4.5.8-py3-none-win_amd64.whl'},
    {'nome': 'cuDNN 9', 'arquivo': 'nvidia_cudnn_cu12-9.5.1.17-py3-none-win_amd64.whl', 'tamanho': 565440743,
     'sha256': 'd7af0f8a4f3b4b9dbb3122f2ef553b45694ed9c384d5a75bab197b8eefb79ab8', 'pasta': 'nvidia/cudnn/bin/',
     'url': 'https://files.pythonhosted.org/packages/b6/b2/3f60d15f037fa5419d9d7f788b100ef33ea913ae5315c87ca6d6fa606c35/'
            'nvidia_cudnn_cu12-9.5.1.17-py3-none-win_amd64.whl'},
)
SKIP = ('nvblas',)  # não usada pelo faster-whisper
_CARD = {}


def kind():
    """'mlx' no Mac com Apple Silicon (já usa a GPU), 'cuda' no Windows e no Linux, None no Mac Intel."""
    if sys.platform == 'darwin':
        return 'mlx' if platform.machine() == 'arm64' else None
    return 'cuda'


def _smi():
    found = shutil.which('nvidia-smi')
    if found:
        return found
    if sys.platform == 'win32':
        for folder in (os.environ.get('SystemRoot', r'C:\Windows') + r'\System32',
                       os.environ.get('ProgramFiles', r'C:\Program Files') + r'\NVIDIA Corporation\NVSMI'):
            path = Path(folder) / 'nvidia-smi.exe'
            if path.exists():
                return str(path)
    return None


def card(refresh=False):
    """Placa NVIDIA vista pelo driver: {'nome', 'driver', 'memoria_mb'} ou None."""
    if kind() != 'cuda':
        return None
    if 'valor' in _CARD and not refresh:
        return _CARD['valor']
    value, smi = None, _smi()
    if smi:
        try:
            done = subprocess.run([smi, '--query-gpu=name,driver_version,memory.total', '--format=csv,noheader,nounits'],
                                  capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=10,
                                  creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            first = next((line for line in done.stdout.splitlines() if line.strip()), '') if done.returncode == 0 else ''
            parts = [p.strip() for p in first.split(',')]
            if len(parts) >= 3 and parts[0]:
                memory = int(float(parts[2])) if parts[2].replace('.', '', 1).isdigit() else None
                value = {'nome': parts[0], 'driver': parts[1], 'memoria_mb': memory}
        except (OSError, subprocess.SubprocessError, ValueError):
            value = None
    _CARD['valor'] = value
    return value


def libraries_ready():
    """No Windows, as DLLs ficam na pasta do app. No Linux, vêm do sistema (CUDA instalado à parte)."""
    if sys.platform != 'win32':
        return True
    return all((DIR / name).exists() for name in NEEDED)


def download_mb():
    return round(sum(p['tamanho'] for p in PACKAGES) / 1e6)


def settings():
    return dict(S.read().get(KEY) or {})


def _save(value):
    with S.LOCK:
        cfg = S.read()
        cfg[KEY] = value
        S.CONFIG.parent.mkdir(parents=True, exist_ok=True)
        tmp = S.CONFIG.with_suffix('.tmp')
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
        tmp.replace(S.CONFIG)


def active():
    return kind() == 'cuda' and bool(settings().get('ativo')) and libraries_ready()


def apply_env():
    """Os processos de transcrição herdam estas variáveis (asr_worker lê RIPAGEM_ASR_GPU e RIPAGEM_CUDA_DIR)."""
    os.environ['RIPAGEM_ASR_GPU'] = '1' if active() else '0'
    os.environ['RIPAGEM_CUDA_DIR'] = str(DIR)


def _job():
    return next((j for j in list(M.JOBS.values()) if j.kind == JOB_KIND and j.status in ('na_fila', 'executando')), None)


def status():
    job = _job()
    last = next((j for j in reversed(list(M.JOBS.values())) if j.kind == JOB_KIND), None)
    return {'tipo': kind(), 'placa': card(), 'bibliotecas': libraries_ready(), 'ativo': active(),
            'verificacao': settings().get('verificacao'), 'download_mb': download_mb(),
            'tarefa': job.to_dict() if job else None,
            'erro': last.error if last and last.status == 'erro' else None}


def _restart_service():
    """A próxima transcrição abre o processo com a escolha nova; uma em andamento termina como começou."""
    from . import asr_servico
    apply_env()
    asr_servico.stop_if_idle()


def _download(job, package, folder, done_bytes, total_bytes):
    import requests
    target = folder / package['arquivo']
    digest = hashlib.sha256()
    with requests.get(package['url'], stream=True, timeout=60) as response:
        response.raise_for_status()
        got = 0
        with target.open('wb') as fp:
            for chunk in response.iter_content(1 << 20):
                if job.cancel:
                    raise M.Cancelled()
                fp.write(chunk)
                digest.update(chunk)
                got += len(chunk)
                job.pct = min(.9, (done_bytes + got) / total_bytes * .9)
                job.step = f"Baixando {package['nome']} da NVIDIA · {(done_bytes + got) / 1e6:.0f} de {total_bytes / 1e6:.0f} MB"
    if digest.hexdigest() != package['sha256']:
        target.unlink(missing_ok=True)
        raise ValueError(f"O arquivo do {package['nome']} chegou diferente do publicado pela NVIDIA. Tente de novo.")
    return target


def _extract(wheel, package, folder):
    with zipfile.ZipFile(wheel) as zf:
        for info in zf.infolist():
            name = info.filename
            if not name.startswith(package['pasta']) or not name.lower().endswith('.dll'):
                continue
            base = name.rsplit('/', 1)[-1]
            if base.lower().startswith(SKIP) or '/' in name[len(package['pasta']):]:
                continue
            with zf.open(info) as src, (folder / base).open('wb') as dst:
                shutil.copyfileobj(src, dst, 1 << 20)
        for info in zf.infolist():
            if info.filename.endswith('.dist-info/License.txt'):
                (folder / f"LICENCA-{package['nome'].replace(' ', '-')}.txt").write_bytes(zf.read(info))


def prepare(job):
    """Tarefa de ativação: baixa as bibliotecas quando faltam e testa a transcrição na placa."""
    if not libraries_ready():
        install(job)
    job.pct, job.step = .92, 'Testando a transcrição na placa de vídeo (na primeira vez, baixa também o modelo)'
    return _verify_and_save()


def install(job):
    """Baixa os pacotes, confere o SHA-256 e extrai só as DLLs."""
    if sys.platform != 'win32':
        raise ValueError('O download das bibliotecas da NVIDIA é só para o Windows.')
    staging = DIR.with_name(DIR.name + '.baixando')
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    total = sum(p['tamanho'] for p in PACKAGES)
    done = 0
    try:
        for package in PACKAGES:
            wheel = _download(job, package, staging, done, total)
            job.step = f"Extraindo {package['nome']}"
            _extract(wheel, package, staging)
            wheel.unlink()
            done += package['tamanho']
        missing = [name for name in NEEDED if not (staging / name).exists()]
        if missing:
            raise ValueError('Faltaram arquivos da NVIDIA depois do download: ' + ', '.join(missing))
        _restart_service()  # o serviço pode estar com DLLs antigas abertas
        shutil.rmtree(DIR, ignore_errors=True)
        staging.replace(DIR)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def check():
    """Roda o teste num processo próprio, com as variáveis de quem vai transcrever."""
    env = dict(os.environ, RIPAGEM_ASR_GPU='1', RIPAGEM_CUDA_DIR=str(DIR))
    try:
        done = subprocess.run([M.PY, str(M.BASE / 'asr_worker.py'), '--verificar-gpu'], capture_output=True, text=True,
                              encoding='utf-8', errors='replace', timeout=1800, env=env,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired:
        return {'disponivel': False, 'erro': 'O teste da placa de vídeo demorou demais.'}
    lines = [line for line in done.stdout.splitlines() if line.startswith('{')]
    if not lines:
        return {'disponivel': False, 'erro': M.process_error(done.stderr, done.returncode) if done.returncode else 'O teste não devolveu resultado.'}
    return json.loads(lines[-1])


def _verify_and_save():
    result = check()
    result['verificado_em'] = time.strftime('%Y-%m-%d %H:%M')
    if not result.get('disponivel'):
        result['motivo'] = 'A transcrição na placa de vídeo não funcionou: ' + str(result.get('erro') or 'motivo desconhecido') + '. Ela continua no processador.'
    _save({'ativo': bool(result.get('disponivel')), 'verificacao': result})
    _restart_service()
    return status()


def enable(on):
    """Desliga na hora. Ao ligar, uma tarefa em segundo plano baixa o que falta e testa a placa."""
    if not on:
        _save(settings() | {'ativo': False})
        _restart_service()
        return status()
    if kind() != 'cuda':
        raise ValueError('Neste computador a transcrição local já usa a placa de vídeo do Mac.' if kind() == 'mlx'
                         else 'A transcrição na placa de vídeo precisa de uma placa NVIDIA, no Windows.')
    if not card(refresh=True):
        raise ValueError('Não encontrei uma placa de vídeo NVIDIA neste computador. Placas Intel e AMD não são aceitas '
                         'pelo motor de transcrição local; ela continua no processador, com prioridade baixa.')
    M.submit(JOB_KIND, 'Ativar a placa de vídeo na transcrição', prepare, 'componentes', dedupe_key=JOB_KIND)
    return status()
