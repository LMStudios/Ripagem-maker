"""Adaptadores finos para serviços externos e motores locais.

Cada adaptador devolve uma proposta (arquivo, metadados, custo) e o status da dependência:
- validada: rodou de verdade neste computador (ex.: Whisper local, FFmpeg);
- simulada: substituto local identificado, sem chamada paga (ex.: voz do sistema no lugar do ElevenLabs);
- pendente: precisa de acesso, decisão ou credencial para ser testado.
Nenhum adaptador grava o estado do projeto: quem grava é o coordenador (pipeline).
"""
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from ..ml_core import FFMPEG, FFPROBE

MOTOR = Path(__file__).resolve().parent.parent
VERSAO_VOZ_LOCAL = 'say-1'
VERSAO_POTE_LOCAL = 'cartao-1'


class AdaptadorIndisponivel(RuntimeError):
    pass


def rodar(cmd, timeout=None):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f'{Path(cmd[0]).name} falhou ({r.returncode}): {r.stderr.strip()[-600:]}')
    return r.stdout


def sondar(path):
    """Duração, quadros por segundo, tamanho e áudio de uma mídia, pelo ffprobe."""
    out = rodar([FFPROBE, '-v', 'error', '-show_entries',
                 'format=duration,bit_rate:stream=codec_type,width,height,r_frame_rate,channels,sample_rate,bit_rate,duration',
                 '-of', 'json', str(path)])
    data = json.loads(out)
    video = next((s for s in data.get('streams', []) if s.get('codec_type') == 'video'), None)
    audio = next((s for s in data.get('streams', []) if s.get('codec_type') == 'audio'), None)
    fps = 0.0
    if video and video.get('r_frame_rate'):
        n, d = video['r_frame_rate'].split('/')
        fps = float(n) / float(d or 1)
    return {
        'duracao': float(data['format']['duration']),
        'fps': round(fps, 3),
        'fps_frac': video.get('r_frame_rate') if video else None,
        'largura': video.get('width') if video else None,
        'altura': video.get('height') if video else None,
        'video': bool(video),
        'audio': bool(audio),
        'canais': int(audio.get('channels') or 2) if audio else 0,
        'taxa_audio': int(audio.get('sample_rate') or 48000) if audio else 0,
        'bitrate_video': int(video.get('bit_rate') or 0) if video and str(video.get('bit_rate', '')).isdigit() else None,
        'duracao_video': float(video['duration']) if video and video.get('duration') else None,
        'duracao_audio': float(audio['duration']) if audio and audio.get('duration') else None,
    }


# ------------------------------------------------------------------ transcrição

def transcrever_local(video, destino, idioma='auto', motor='mlx', timeout=3600):
    """Whisper local do próprio motor (asr_worker.py). Sem internet, sem custo. Sem speakers."""
    destino = Path(destino)
    wav = destino.with_suffix('.16k.wav')
    rodar([FFMPEG, '-v', 'error', '-y', '-i', str(video), '-vn', '-ac', '1', '-ar', '16000',
           '-c:a', 'pcm_s16le', str(wav)])
    try:
        rodar([sys.executable, str(MOTOR / 'asr_worker.py'), str(wav), str(destino),
               '--engine', motor, '--lang', idioma], timeout=timeout)
    finally:
        wav.unlink(missing_ok=True)
    data = json.loads(destino.read_text(encoding='utf-8'))
    return {'palavras': data['words'], 'idioma': data.get('language'), 'motor': data.get('engine'),
            'modelo': data.get('model'), 'speakers': False, 'custo_usd': 0.0, 'status': 'validada'}


def transcricao_de_arquivo(arquivo, inicio=0.0, fim=None):
    """Reaproveita uma transcrição existente (formato do asr_worker: words[w,s,e]) e recorta no trecho."""
    data = json.loads(Path(arquivo).read_text(encoding='utf-8'))
    palavras = []
    for w in data.get('words') or []:
        if w['s'] >= inicio and (fim is None or w['e'] <= fim):
            palavras.append({**w, 's': round(w['s'] - inicio, 3), 'e': round(w['e'] - inicio, 3)})
    return {'palavras': palavras, 'idioma': data.get('language'), 'motor': 'arquivo:' + Path(arquivo).name,
            'modelo': data.get('model'), 'speakers': any('speaker' in w for w in palavras), 'custo_usd': 0.0,
            'status': 'validada'}


# ------------------------------------------------------------------ voz

def voz_local_disponivel():
    return platform.system() == 'Darwin' and bool(shutil.which('say'))


def gerar_voz_local(texto, destino, idioma='en', voz=None):
    """Voz do sistema (macOS `say`) no lugar do ElevenLabs: serve para a prova, nunca para entrega."""
    if not voz_local_disponivel():
        raise AdaptadorIndisponivel('Voz local indisponível neste sistema (macOS `say`).')
    voz = voz or ('Luciana' if str(idioma).startswith('pt') else 'Samantha')
    destino = Path(destino)
    aiff = destino.with_suffix('.aiff')
    rodar(['say', '-v', voz, '-o', str(aiff), texto])
    try:
        rodar([FFMPEG, '-v', 'error', '-y', '-i', str(aiff), '-ac', '1', '-ar', '48000', str(destino)])
    finally:
        aiff.unlink(missing_ok=True)
    return {'arquivo': str(destino), 'provedor': 'macos-say', 'voz': voz, 'versao': VERSAO_VOZ_LOCAL,
            'custo_usd': 0.0, 'status': 'simulada'}


def ajustar_duracao(origem, destino, alvo_s, limites=(0.7, 1.45)):
    """Encaixa a voz na duração do trecho: acelera/desacelera dentro dos limites e corta silêncio das bordas.
    Devolve a duração final; se não couber, o coordenador marca a pendência de duração."""
    bruto = sondar(origem)['duracao']
    fator = max(limites[0], min(limites[1], bruto / max(alvo_s, 0.05)))
    filtro = ('silenceremove=start_periods=1:start_threshold=-45dB,areverse,'
              'silenceremove=start_periods=1:start_threshold=-45dB,areverse,'
              f'atempo={fator:.4f}')
    rodar([FFMPEG, '-v', 'error', '-y', '-i', str(origem), '-af', filtro, '-ac', '1', '-ar', '48000', str(destino)])
    final = sondar(destino)['duracao']
    return {'bruto_s': round(bruto, 3), 'fator': round(fator, 4), 'final_s': round(final, 3),
            'cabe': final <= alvo_s + 0.12}


def elevenlabs_status():
    """O motor já integra o ElevenLabs (vozes.py). Aqui só dizemos se há chave; a prova não chama o serviço."""
    try:
        from .. import credenciais
        configurada = bool(credenciais.status('elevenlabs').get('configurada'))
    except Exception as erro:  # noqa: BLE001
        return {'status': 'pendente', 'detalhe': f'Não foi possível ler as credenciais: {type(erro).__name__}'}
    if not configurada:
        return {'status': 'pendente', 'detalhe': 'Sem chave do ElevenLabs neste computador.'}
    return {'status': 'pendente', 'detalhe': 'Chave presente; chamada real não feita no modo de simulação '
                                             '(vozes autorizadas e custo por caractere a confirmar).'}


# ------------------------------------------------------------------ pote / visual

def cartao_pote(texto, destino, largura, altura, referencia=None):
    """Sobreposição do pote novo. Com --referencia usa a imagem aprovada; sem ela, um cartão local
    identificado como simulado. Sai em ProRes 4444 com transparência para o Premiere e para a prévia."""
    destino = Path(destino)
    png = destino.with_suffix('.png')
    lado = int(min(largura, altura) * 0.42)
    if referencia:
        rodar([FFMPEG, '-v', 'error', '-y', '-i', str(referencia), '-vf',
               f'scale={lado}:{lado}:force_original_aspect_ratio=decrease,format=rgba', str(png)])
        status, provedor = 'validada', 'referencia'
    else:
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            Image = None
        if Image is not None:
            img = Image.new('RGBA', (lado, lado), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle([0, 0, lado - 1, lado - 1], radius=lado // 10, fill=(8, 12, 20, 225),
                                outline=(0, 200, 255, 255), width=max(3, lado // 60))
            try:
                fonte = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial Bold.ttf', max(18, lado // 9))
                pequena = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', max(12, lado // 16))
            except OSError:
                fonte = pequena = ImageFont.load_default()
            d.text((lado // 2, lado // 2), texto, font=fonte, fill=(255, 255, 255, 255), anchor='mm')
            d.text((lado // 2, lado - lado // 8), 'POTE SIMULADO', font=pequena, fill=(0, 200, 255, 255), anchor='mm')
            img.save(png)
        else:
            rodar([FFMPEG, '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=c=0x00C8FF@0.8:s={lado}x{lado}',
                   '-frames:v', '1', str(png)])
        status, provedor = 'simulada', 'cartao-local'
    return {'imagem': str(png), 'provedor': provedor, 'versao': VERSAO_POTE_LOCAL, 'status': status,
            'custo_usd': 0.0, 'lado': lado}


def clipe_pote(imagem, destino, duracao, fps):
    rodar([FFMPEG, '-v', 'error', '-y', '-loop', '1', '-framerate', f'{fps}', '-i', str(imagem),
           '-t', f'{duracao:.3f}', '-c:v', 'prores_ks', '-profile:v', '4444', '-pix_fmt', 'yuva444p10le',
           str(destino)])
    return str(destino)


def flow_status():
    """Google Flow não tem API oficial documentada (consulta de 21/12/2026). Sem decisão sobre a via,
    a integração fica pendente e a alternativa é a fila assistida (referências + prompt copiável)."""
    return {'status': 'pendente',
            'detalhe': 'Sem API oficial do Flow. Opções: fila assistida no navegador do editor, '
                       'Veo pela API Gemini (outro provedor, exige escolha) ou serviço não oficial (termos a validar).'}


# ------------------------------------------------------------------ diagnóstico

def _render_hw():
    from .render import hardware_disponivel
    return hardware_disponivel() or 'nenhum (libx264 por software)'


def diagnostico():
    def versao(cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout.splitlines()[0]
        except Exception as erro:  # noqa: BLE001
            return f'indisponível ({type(erro).__name__})'

    def importa(mod):
        try:
            __import__(mod)
            return True
        except Exception:  # noqa: BLE001
            return False

    from . import estado as EST
    raiz = EST.raiz()
    try:
        raiz.mkdir(parents=True, exist_ok=True)
        teste = raiz / '.escrita'
        teste.write_text('ok')
        teste.unlink()
        gravavel = True
    except OSError:
        gravavel = False
    livre_gb = round(shutil.disk_usage(raiz if raiz.exists() else Path.home()).free / 1e9, 1)
    try:
        from .. import credenciais
        chaves = {p: bool(credenciais.status(p).get('configurada')) for p in ('assemblyai', 'elevenlabs', 'gemini')}
    except Exception:  # noqa: BLE001
        chaves = {}
    whisper = 'mlx' if importa('mlx_whisper') else ('faster-whisper' if importa('faster_whisper') else None)
    return {
        'sistema': f'{platform.system()} {platform.release()} ({platform.machine()})',
        'python': sys.version.split()[0],
        'ffmpeg': versao([FFMPEG, '-version']),
        'ffprobe': versao([FFPROBE, '-version']),
        'whisper_local': whisper,
        'render_hardware': _render_hw(),
        'voz_local': voz_local_disponivel(),
        'pillow': importa('PIL'),
        'pasta_executor': str(raiz),
        'pasta_gravavel': gravavel,
        'espaco_livre_gb': livre_gb,
        'chaves_configuradas': chaves,
        'dependencias': {
            'render_final': 'validada' if shutil.which(FFMPEG) or Path(FFMPEG).exists() else 'pendente',
            'auditoria_ocr_imagem': 'pendente',
            'ffmpeg': 'validada' if shutil.which(FFMPEG) or Path(FFMPEG).exists() else 'pendente',
            'transcricao_local': 'validada' if whisper else 'pendente',
            'speakers (diarização)': 'pendente',
            'elevenlabs': elevenlabs_status()['status'],
            'voz_local (substituta)': 'simulada' if voz_local_disponivel() else 'pendente',
            'google_flow': flow_status()['status'],
            'acesso_remoto': 'pendente',
        },
    }
