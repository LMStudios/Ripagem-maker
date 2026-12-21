"""Auditoria automática do MP4 renderizado, antes de liberar o download como entrega.

Cada verificação gera itens com gravidade (alerta | info), tempo e detalhe. O que não foi possível
verificar entra em `nao_verificado`, para o editor saber onde ainda precisa olhar.
"""
import json
import math
import re
import subprocess
from pathlib import Path

from .. import mencoes as MN
from ..ml_core import FFMPEG
from . import adaptadores as AD
from . import srt as SRT

VERSAO_AUDITORIA = 'auditoria-4'
TOLERANCIA_PSNR_DB = 26.0


def _ffmpeg_log(args):
    r = subprocess.run([FFMPEG, '-hide_banner', '-nostats', *args, '-f', 'null', '-'], capture_output=True, text=True)
    return r.stderr


def _pretos(arquivo, inicio=None, duracao=None):
    args = (['-ss', f'{inicio:.3f}', '-t', f'{duracao:.3f}'] if inicio is not None else []) + ['-i', str(arquivo)]
    log = _ffmpeg_log(args + ['-an', '-vf', 'blackdetect=d=0.4:pix_th=0.10'])
    return [(float(a), float(b)) for a, b in re.findall(r'black_start:([\d.]+) black_end:([\d.]+)', log)]


def _silencios(arquivo):
    log = _ffmpeg_log(['-i', str(arquivo), '-vn', '-af', 'silencedetect=noise=-45dB:d=0.8'])
    inicios = [float(x) for x in re.findall(r'silence_start: ([\d.]+)', log)]
    fins = [float(x) for x in re.findall(r'silence_end: ([\d.]+)', log)]
    return list(zip(inicios, fins + [None] * (len(inicios) - len(fins))))


def _pico(arquivo):
    log = _ffmpeg_log(['-i', str(arquivo), '-vn', '-af', 'volumedetect'])
    m = re.search(r'max_volume: (-?[\d.]+) dB', log)
    return float(m.group(1)) if m else None


def _psnr(a, b, t):
    # Exatamente um quadro de cada lado: sem o trim, o psnr segue comparando os quadros seguintes.
    log = _ffmpeg_log(['-ss', f'{t:.4f}', '-i', str(a), '-ss', f'{t:.4f}', '-i', str(b), '-an', '-sn',
                       '-lavfi', '[0:v]trim=end_frame=1[x];[1:v]trim=end_frame=1[y];[x][y]psnr'])
    m = re.search(r'average:([\d.]+|inf)', log)
    if not m:
        return None
    return 99.0 if m.group(1) == 'inf' else float(m.group(1))


def auditar(estado, final, legenda=None, *, pasta=None, transcrever=None):
    """`transcrever(arquivo, destino) -> palavras` permite trocar o Whisper local nos testes."""
    itens, nao_verificado, medidas = [], [], {}
    fonte = estado['fonte']
    original = Path(fonte['arquivo'])
    fps = fonte['fps']
    quadro = 1.0 / fps
    info = AD.sondar(final)
    medidas['formato'] = {k: info[k] for k in ('largura', 'altura', 'fps', 'duracao', 'canais')}

    def item(tipo, gravidade, detalhe, tempo=None):
        itens.append({'tipo': tipo, 'gravidade': gravidade, 'detalhe': detalhe, 'tempo': tempo})

    # 1. Formato: resolução, proporção, FPS e duração iguais à fonte.
    if (info['largura'], info['altura']) != (fonte['largura'], fonte['altura']):
        item('formato', 'alerta', f'Resolução {info["largura"]}x{info["altura"]} diferente da original {fonte["largura"]}x{fonte["altura"]}.')
    if abs(info['fps'] - fps) > 0.01:
        item('formato', 'alerta', f'FPS {info["fps"]} diferente do original {fps}.')
    if abs(info['duracao'] - fonte['duracao']) > quadro + 0.05:
        item('formato', 'alerta', f'Duração {info["duracao"]:.3f}s diferente da sequência {fonte["duracao"]:.3f}s.')
    if not info['audio']:
        item('audio', 'alerta', 'O MP4 final está sem áudio.')

    # 2. Sincronia: áudio e vídeo com a mesma duração (até um quadro).
    if info.get('duracao_video') and info.get('duracao_audio'):
        dif = abs(info['duracao_video'] - info['duracao_audio'])
        medidas['diferenca_audio_video_s'] = round(dif, 4)
        if dif > quadro + 0.03:
            item('sincronia', 'alerta', f'Áudio e vídeo diferem {dif * 1000:.0f} ms.')

    # 3. Quadros pretos novos (que não existem no original no mesmo ponto).
    for a, b in _pretos(final):
        if not _pretos(original, a, max(0.5, b - a)):
            item('quadros_pretos', 'alerta', f'Tela preta de {b - a:.2f}s que não existe no original.', a)

    # 4. Áudio: estouro e silêncios novos nos pontos de corte.
    pico = _pico(final)
    medidas['pico_db'] = pico
    if pico is not None and pico >= -0.1:
        item('audio', 'alerta', f'Pico de {pico} dB: possível distorção.')
    bordas = sorted({round(c[k], 3) for c in estado['cortes'] if c['faixa'] in ('A1', 'A2') for k in ('inicio', 'fim')}
                    - {0.0, round(fonte['duracao'], 3)})
    silencios_orig = _silencios(original)
    for a, b in _silencios(final):
        perto = [x for x in bordas if a - 0.3 <= x <= (b or fonte['duracao']) + 0.3]
        ja_existia = any(oa <= a + 0.3 and (ob or 1e9) >= (b or a) - 0.3 for oa, ob in silencios_orig)
        if perto and not ja_existia:
            item('audio', 'alerta', f'Silêncio novo de {((b or fonte["duracao"]) - a):.2f}s junto a um corte.', a)

    # 5. Imagem nos limites de segmento e de camada: igual ao original onde não há camada nova.
    limites = sorted({round(c[k], 3) for c in estado['cortes'] if c['faixa'] != 'V1' for k in ('inicio', 'fim')})
    segs = estado.get('render', {}).get('final', {}).get('segmentos') or []
    limites += [s['inicio_q'] / fps for s in segs[1:]]
    camadas = [c for c in estado['cortes'] if c['faixa'] not in ('V1', 'A1', 'A2')]
    conferidos = 0
    for t in sorted(set(limites)):
        for dt in (-quadro, quadro / 2):
            tt = t + dt
            # O FFmpeg entrega o primeiro quadro com tempo >= tt: confere a camada nesse quadro.
            q = math.ceil(tt * fps - 1e-6) / fps
            if q <= 0 or q >= fonte['duracao'] - quadro or any(c['inicio'] - quadro < q < c['fim'] + quadro for c in camadas):
                continue
            valor = _psnr(final, original, tt)
            conferidos += 1
            if valor is not None and valor < TOLERANCIA_PSNR_DB:
                item('imagem', 'alerta', f'Quadro diferente do original no corte (PSNR {valor:.1f} dB).', tt)
    medidas['quadros_conferidos_nos_cortes'] = conferidos

    # 6. Fala: o produto antigo não pode continuar audível; o novo precisa aparecer onde houve troca.
    antigo, novo = estado['pedido']['produto_antigo'], estado['pedido']['produto_novo']
    try:
        if transcrever is None:
            destino = Path(pasta or Path(final).parent) / 'auditoria-transcricao.json'
            palavras = AD.transcrever_local(final, destino)['palavras']
        else:
            palavras = transcrever(final)
        from .pipeline import localizar
        mantidos = [p for p in estado['pendencias'] if p.get('decisao') == 'mantido_original']
        for a, n, sc in localizar(palavras, antigo, novo):
            t = palavras[a]['s']
            texto = ' '.join(w['w'] for w in palavras[a:a + n])
            if any(p['tempo_final']['inicio'] - 1 <= t <= p['tempo_final']['fim'] + 1 for p in mantidos):
                item('fala', 'info', f'"{texto}" mantido no original por decisão do editor.', t)
            else:
                item('fala', 'alerta', f'Produto antigo ainda audível: "{texto}" (confiança {sc:.2f}).', t)
        novos = MN.timed_spans(palavras, [novo])
        tempos_novos = [palavras[a]['s'] for a, n, sc in novos]
        for p in estado['pendencias']:
            if p.get('decisao') == 'mantido_original' or not (p.get('voz') or {}).get('arquivo'):
                continue
            if not any(abs(t - p['tempo_final']['inicio']) <= 1.5 for t in tempos_novos):
                item('fala', 'alerta', f'A troca "{p["substituto"]}" não foi reconhecida na fala do vídeo final.',
                     p['tempo_final']['inicio'])
        medidas['fala_palavras'] = len(palavras)
    except Exception as erro:  # noqa: BLE001 - sem transcrição, a fala fica como não verificada
        nao_verificado.append(f'Fala do vídeo final (transcrição falhou: {type(erro).__name__}).')

    # 7. Legenda: sem produto antigo, em ordem e dentro da duração.
    if legenda and Path(legenda).exists():
        cues = SRT.ler(Path(legenda).read_text(encoding='utf-8'))
        chave_antiga = MN.compact(antigo)
        chave_nova = MN.compact(novo)
        for c in cues:
            compacto = MN.compact(c['texto'])
            if chave_antiga in compacto.replace(chave_nova, ''):
                item('legenda', 'alerta', f'Legenda com o produto antigo: "{c["texto"]}".', c['inicio'])
        if any(b['inicio'] < a['inicio'] for a, b in zip(cues, cues[1:])) or any(c['fim'] > fonte['duracao'] + quadro for c in cues):
            item('legenda', 'alerta', 'Legendas fora de ordem ou além do fim do vídeo.')
        medidas['legendas'] = len(cues)
    else:
        nao_verificado.append('Legenda SRT não gerada.')

    # 8. Legenda gravada: sem o produto antigo perto das trocas; bloco novo do primeiro ao último quadro do original.
    from . import legenda_gravada as LG
    if LG.disponivel():
        w, h = info['largura'], info['altura']
        conferidos_lg = 0
        for p in estado['pendencias']:
            mantido = p.get('decisao') == 'mantido_original'
            t, fim_janela = max(0.0, p['tempo_final']['inicio'] - LG.JANELA_S), min(fonte['duracao'], p['tempo_final']['fim'] + LG.JANELA_S)
            while t < fim_janela:
                img = LG.quadro(final, t, w, h)
                bloco = LG.bloco_com(img, antigo, estado['pedido']['produto_novo']) if img is not None else None
                if bloco is not None:
                    texto = ' '.join(l[0] for l in bloco)
                    if mantido:
                        item('texto_na_imagem', 'info', f'Texto com o produto antigo mantido por decisão do editor: "{texto}".', t)
                    else:
                        item('texto_na_imagem', 'alerta', f'Texto gravado na imagem ainda mostra o produto antigo: "{texto}".', t)
                    break
                t += 1 / 3
            lg = p.get('legenda_gravada') or {}
            if lg.get('status') == 'pronta' and not mantido:
                q0, q1 = lg['quadros']
                novo_txt = p['substituto'].rstrip(',.;:!?…')

                est = lg.get('estilo') or {}
                passo = est.get('passo_linha') or 20
                faixa_y = (min(est.get('centros_y') or [0]) - passo, max(est.get('centros_y') or [h]) + passo)

                def mostra(q):
                    # Só o bloco na altura da legenda conta (o pote novo também pode trazer o nome).
                    img = LG.quadro_n(final, q, fps, w, h)
                    return img is not None and any(
                        LG.contem(' '.join(l[0] for l in b), novo_txt)
                        and faixa_y[0] <= (min(l[3] for l in b) + max(l[5] for l in b)) / 2 <= faixa_y[1]
                        for b in LG.blocos(LG.ler(img)))
                if not (mostra(q0) and mostra(q1)) or (q0 > 0 and mostra(q0 - 1)) or mostra(q1 + 1):
                    item('legenda_gravada', 'alerta', f'Bloco novo da legenda fora dos quadros {q0}–{q1} do original.', q0 / fps)
                conferidos_lg += 1
        medidas['legenda_gravada_trechos_conferidos'] = conferidos_lg
        nao_verificado.append('Legenda gravada fora das janelas das trocas (varredura do vídeo inteiro entra no incremento 2).')
    else:
        nao_verificado.append('Legenda gravada (OCR indisponível neste computador).')
    nao_verificado.append('Produto antigo na imagem (rótulos e potes): leitura visual do vídeo final ainda não roda.')
    alertas = [i for i in itens if i['gravidade'] == 'alerta']
    return {'status': 'aprovada' if not alertas else 'alertas', 'alertas': len(alertas), 'itens': itens,
            'nao_verificado': nao_verificado, 'medidas': medidas}


def resumo_json(resultado):
    return json.dumps(resultado, ensure_ascii=False, indent=1)
