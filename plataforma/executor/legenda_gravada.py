"""Legenda gravada na imagem, no estilo da VSL original.

Quando a VSL já traz legenda gravada, o bloco que mostra o produto antigo é substituído por um bloco
novo com o mesmo estilo: mesma caixa (cor, margens, cantos), mesma cor e tamanho de letra, mesma
fonte (a mais parecida entre as instaladas), mesma posição e quebra de linha, e exatamente os mesmos
quadros de entrada e saída. O bloco vira uma camada de vídeo (V3) da lista única de cortes, então
prévia, MP4 final e XML usam a mesma peça.

Leitura com o RapidOCR que o motor já usa. Sem ele, a etapa fica pendente e a auditoria avisa.
"""
import atexit
import math
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np

from .. import mencoes as MN
from ..ml_core import FFMPEG

VERSAO = 'legenda-gravada-4'
AMOSTRAS_POR_S = 4
JANELA_S = 4.0

FONTES = [
    ('Arial Bold', ['/System/Library/Fonts/Supplemental/Arial Bold.ttf', 'C:/Windows/Fonts/arialbd.ttf'], 0),
    ('Helvetica Bold', ['/System/Library/Fonts/Helvetica.ttc'], 1),
    ('Arial', ['/System/Library/Fonts/Supplemental/Arial.ttf', 'C:/Windows/Fonts/arial.ttf'], 0),
    ('Verdana Bold', ['/System/Library/Fonts/Supplemental/Verdana Bold.ttf', 'C:/Windows/Fonts/verdanab.ttf'], 0),
    ('Arial Black', ['/System/Library/Fonts/Supplemental/Arial Black.ttf', 'C:/Windows/Fonts/ariblk.ttf'], 0),
    ('Trebuchet Bold', ['/System/Library/Fonts/Supplemental/Trebuchet MS Bold.ttf', 'C:/Windows/Fonts/trebucbd.ttf'], 0),
    ('Montserrat Bold', [str(Path.home() / 'Library/Fonts/Montserrat-Bold.ttf'), 'C:/Windows/Fonts/Montserrat-Bold.ttf'], 0),
]


class Indisponivel(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _motor():
    try:
        from rapidocr import RapidOCR
    except ImportError as erro:
        raise Indisponivel('RapidOCR não está instalado neste computador.') from erro
    motor = RapidOCR(params={'Global.log_level': 'error'})
    # Solta a sessão do onnxruntime antes do encerramento do Python (evita abort no macOS ao sair).
    atexit.register(_motor.cache_clear)
    return motor


def disponivel():
    try:
        _motor()
        return True
    except Indisponivel:
        return False


def quadro(video, t, largura, altura):
    raw = subprocess.run([FFMPEG, '-v', 'error', '-ss', f'{max(0.0, t):.4f}', '-i', str(video), '-frames:v', '1',
                          '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout
    if len(raw) < largura * altura * 3:
        return None
    return np.frombuffer(raw[:largura * altura * 3], np.uint8).reshape(altura, largura, 3)


def quadro_n(video, q, fps, largura, altura):
    """Quadro exibido no tempo q/fps (a busca exata do ffmpeg entrega o primeiro quadro com pts >= t)."""
    return quadro(video, (q - 0.5) / fps, largura, altura)


def indice(t, fps):
    """Índice (pts × fps) do quadro que `quadro(video, t)` devolve."""
    return math.ceil(t * fps - 1e-6)


def ler(img):
    """Linhas de texto: (texto, confiança, x0, y0, x1, y1)."""
    r = _motor()(img[:, :, ::-1].copy())
    linhas = []
    for caixa, texto, nota in zip(r.boxes if r.boxes is not None else [], r.txts or [], r.scores or []):
        b = np.asarray(caixa)
        linhas.append((str(texto), float(nota), float(b[:, 0].min()), float(b[:, 1].min()), float(b[:, 0].max()), float(b[:, 1].max())))
    return linhas


def blocos(linhas):
    """Agrupa linhas vizinhas e centralizadas no mesmo bloco de legenda."""
    ordenadas = sorted(linhas, key=lambda l: l[3])
    grupos = []
    for l in ordenadas:
        alt = l[5] - l[3]
        cx = (l[2] + l[4]) / 2
        g = grupos[-1] if grupos else None
        if g and l[3] - g[-1][5] < alt * 0.6 and abs(cx - (g[-1][2] + g[-1][4]) / 2) < alt * 2.5:
            g.append(l)
        else:
            grupos.append([l])
    return grupos


def _texto(bloco):
    return ' '.join(l[0] for l in bloco)


def contem(texto, nome, proteger=None):
    """`nome` aparece no texto? Ocorrências do nome protegido (o produto novo) não contam."""
    if proteger:
        palavras = texto.split()
        tirar = {i for a, n, _ in MN.spans(palavras, [proteger], approximate=False) for i in range(a, a + n)}
        texto = ' '.join(w for i, w in enumerate(palavras) if i not in tirar)
    if MN.compact(nome) and MN.compact(nome) in MN.compact(texto):
        return True
    return bool(MN.spans(texto.split(), [nome]))


def bloco_com(img, nome, proteger=None):
    for b in blocos(ler(img)):
        if contem(_texto(b), nome, proteger):
            return b
    return None


# ------------------------------------------------------------------ tempo exato

def amostras(video, inicio, fim, por_s, largura, altura):
    """Quadros a cada 1/por_s segundo entre início e fim, numa só chamada ao ffmpeg: [(t, img)]."""
    raw = subprocess.run([FFMPEG, '-v', 'error', '-ss', f'{max(0.0, inicio):.4f}', '-i', str(video),
                          '-t', f'{max(0.0, fim - inicio):.4f}', '-vf', f'fps={por_s}', '-an', '-sn',
                          '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout
    tam = largura * altura * 3
    return [(inicio + k / por_s, np.frombuffer(raw[k * tam:(k + 1) * tam], np.uint8).reshape(altura, largura, 3))
            for k in range(len(raw) // tam)]


def _borda(tem, sem, com):
    """Busca binária: quadro com legenda mais próximo de `sem` (um quadro sem legenda)."""
    while abs(com - sem) > 1:
        meio = (sem + com) // 2
        if tem(meio):
            com = meio
        else:
            sem = meio
    return com


def intervalo(video, info, inicio, fim, nome, proteger=None):
    """Primeiro e último quadro (inclusive) em que a legenda com `nome` aparece perto da fala."""
    fps, w, h = info['fps'], info['largura'], info['altura']
    total = int(round(info['duracao'] * fps))
    a, b = max(0.0, inicio - JANELA_S), min(info['duracao'], fim + JANELA_S)
    vistos = [(t, bloco_com(img, nome, proteger) is not None) for t, img in amostras(video, a, b, AMOSTRAS_POR_S, w, h)]
    if not any(ok for _, ok in vistos):
        return None
    # Sequências de amostras com a legenda; fica a mais próxima da fala.
    seqs, atual = [], None
    for i, (_, ok) in enumerate(vistos):
        if ok and atual is None:
            atual = [i, i]
        elif ok:
            atual[1] = i
        elif atual is not None:
            seqs.append(atual)
            atual = None
    if atual is not None:
        seqs.append(atual)
    meio_fala = (inicio + fim) / 2
    i0, i1 = min(seqs, key=lambda s: 0 if vistos[s[0]][0] <= meio_fala <= vistos[s[1]][0] else
                 min(abs(vistos[s[0]][0] - meio_fala), abs(vistos[s[1]][0] - meio_fala)))

    cache = {}

    def tem(q):
        if q < 0 or q >= total:
            return False
        if q not in cache:
            img = quadro_n(video, q, fps, w, h)
            cache[q] = img is not None and bloco_com(img, nome, proteger) is not None
        return cache[q]

    def ancora(t):
        q = round(t * fps)
        return next((q + d for d in (0, 1, -1, 2, -2) if tem(q + d)), None)

    q_com_ini, q_com_fim = ancora(vistos[i0][0]), ancora(vistos[i1][0])
    if q_com_ini is None or q_com_fim is None:
        return None
    passo = max(1, int(round(fps / AMOSTRAS_POR_S)))
    q_sem_ini = q_com_ini - passo
    while tem(q_sem_ini):  # a amostra é aproximada: recua até achar um quadro sem a legenda
        q_sem_ini -= passo
    q_sem_fim = q_com_fim + passo
    while tem(q_sem_fim):
        q_sem_fim += passo
    return _borda(tem, q_sem_ini, q_com_ini), _borda(tem, q_sem_fim, q_com_fim)


# ------------------------------------------------------------------ estilo

def _lum(px):
    return px[..., 0] * 0.299 + px[..., 1] * 0.587 + px[..., 2] * 0.114


def medir_estilo(img, bloco):
    h, w, _ = img.shape
    linhas = [{'texto': l[0], 'x0': int(l[2]), 'y0': int(l[3]), 'x1': int(math_ceil(l[4])), 'y1': int(math_ceil(l[5]))} for l in bloco]
    ux0, uy0 = min(l['x0'] for l in linhas), min(l['y0'] for l in linhas)
    ux1, uy1 = max(l['x1'] for l in linhas), max(l['y1'] for l in linhas)
    regiao = img[uy0:uy1, ux0:ux1].reshape(-1, 3).astype(float)
    lum = _lum(regiao)
    escuro, claro = lum <= np.percentile(lum, 40), lum >= np.percentile(lum, 85)
    fundo_dentro = np.median(regiao[escuro], axis=0)
    texto_cor = np.median(regiao[claro], axis=0)
    fundo_claro = _lum(fundo_dentro) > _lum(texto_cor)
    if fundo_claro:  # texto escuro sobre caixa clara
        fundo_dentro, texto_cor = np.median(regiao[claro], axis=0), np.median(regiao[escuro], axis=0)

    def parecido(px):
        return np.abs(px.astype(float) - fundo_dentro).max(axis=-1).mean() < 28

    # Caixa: cresce a partir das linhas enquanto a borda tiver a cor do fundo.
    x0, y0, x1, y1 = ux0, uy0, ux1, uy1
    for _ in range(80):
        mudou = False
        if x0 > 0 and parecido(img[y0:y1, x0 - 1]):
            x0 -= 1; mudou = True  # noqa: E702
        if x1 < w - 1 and parecido(img[y0:y1, x1]):
            x1 += 1; mudou = True  # noqa: E702
        if y0 > 0 and parecido(img[y0 - 1, x0:x1]):
            y0 -= 1; mudou = True  # noqa: E702
        if y1 < h - 1 and parecido(img[y1, x0:x1]):
            y1 += 1; mudou = True  # noqa: E702
        if not mudou:
            break
    tem_caixa = (x1 - x0) - (ux1 - ux0) >= 4  # o fundo continua além das letras: há caixa
    # Cantos arredondados: quantos pixels da linha de cima, a partir da quina, não são do fundo.
    raio = 0
    for dx in range(0, max(1, (y1 - y0) // 2)):
        if parecido(img[y0:y0 + 1, x0 + dx:x0 + dx + 1].reshape(1, 3)):
            raio = dx
            break
    # Tinta do texto: extensão real das letras em cada linha.
    tintas = []
    for l in linhas:
        crop = img[l['y0']:l['y1'], l['x0']:l['x1']].astype(float)
        mascara = np.abs(crop - texto_cor).max(axis=-1) < 80
        ys, xs = np.nonzero(mascara)
        if len(xs):
            tintas.append({'x0': l['x0'] + int(xs.min()), 'x1': l['x0'] + int(xs.max()) + 1,
                           'y0': l['y0'] + int(ys.min()), 'y1': l['y0'] + int(ys.max()) + 1,
                           'mascara': mascara[ys.min():ys.max() + 1, xs.min():xs.max() + 1]})
        else:
            tintas.append(None)
    fonte, tamanho, traco = escolher_fonte(linhas, tintas)
    centros = [((l['x0'] + l['x1']) / 2, (l['y0'] + l['y1']) / 2) for l in linhas]
    return {
        'linhas': [l['texto'] for l in linhas],
        'caixa': [int(x0), int(y0), int(x1), int(y1)] if tem_caixa else None,
        'raio': int(raio),
        'cor_caixa': [int(c) for c in fundo_dentro],
        'cor_texto': [int(c) for c in texto_cor],
        'fonte': fonte, 'tamanho': tamanho, 'traco': traco,
        'centro_x': float(np.mean([c[0] for c in centros])),
        'centros_y': [float(c[1]) for c in centros],
        'passo_linha': float(np.mean(np.diff([c[1] for c in centros]))) if len(centros) > 1 else None,
        'margem_x': int(min(t['x0'] for t in tintas if t) - x0) if tem_caixa and any(tintas) else 0,
        'margem_y': int(min(t['y0'] for t in tintas if t) - y0) if tem_caixa and any(tintas) else 0,
        'largura_max': int(max(t['x1'] - t['x0'] for t in tintas if t)) if any(tintas) else int(ux1 - ux0),
        'quadro': [w, h],
    }


def math_ceil(v):
    return int(-(-v // 1))


def _caminho_fonte(caminhos):
    return next((c for c in caminhos if os.path.exists(c)), None)


PASTAS_FONTES = ['/System/Library/Fonts', '/System/Library/Fonts/Supplemental', '/Library/Fonts',
                 str(Path.home() / 'Library/Fonts'), 'C:/Windows/Fonts',
                 str(Path(os.environ.get('LOCALAPPDATA', '')) / 'Microsoft/Windows/Fonts')]


@lru_cache(maxsize=1)
def fontes_instaladas():
    """(caminho, índice, nome) de todas as fontes instaladas; as conhecidas primeiro."""
    vistos, lista = set(), []
    for nome, caminhos, indice in FONTES:
        c = _caminho_fonte(caminhos)
        if c:
            lista.append((c, indice, nome))
            vistos.add((c, indice))
    for pasta in PASTAS_FONTES:
        if not pasta or not os.path.isdir(pasta):
            continue
        for arq in sorted(os.listdir(pasta)):
            if not arq.lower().endswith(('.ttf', '.otf', '.ttc')):
                continue
            c = os.path.join(pasta, arq)
            for indice in range(6 if arq.lower().endswith('.ttc') else 1):
                if (c, indice) in vistos:
                    continue
                try:
                    from PIL import ImageFont
                    f = ImageFont.truetype(c, 20, index=indice)
                    familia, estilo = f.getname()
                except Exception:  # noqa: BLE001 - índice inexistente ou fonte sem latim
                    break
                vistos.add((c, indice))
                lista.append((c, indice, f'{familia} {estilo}'))
    return lista


def _render_tinta(texto, fonte, tamanho, traco=0):
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.truetype(fonte[0], tamanho, index=fonte[1])
    x0, y0, x1, y1 = f.getbbox(texto, stroke_width=traco)
    img = Image.new('L', (x1 - x0 + 4, y1 - y0 + 4), 0)
    ImageDraw.Draw(img).text((2 - x0, 2 - y0), texto, font=f, fill=255, stroke_width=traco, stroke_fill=255)
    arr = np.asarray(img) > 110
    ys, xs = np.nonzero(arr)
    return arr[ys.min():ys.max() + 1, xs.min():xs.max() + 1] if len(xs) else arr


def _erro(r, m):
    if r.size == 0 or not r.any():
        return 9.0
    erro = abs(r.shape[1] - m.shape[1]) / m.shape[1] + abs(r.shape[0] - m.shape[0]) / m.shape[0]
    hh, ww = min(r.shape[0], m.shape[0]), min(r.shape[1], m.shape[1])
    inter = np.logical_and(r[:hh, :ww], m[:hh, :ww]).sum()
    uniao = np.logical_or(r[:hh, :ww], m[:hh, :ww]).sum()
    densidade = abs(r.mean() - m.mean()) / max(m.mean(), 1e-3)  # peso do traço
    return erro + (1 - inter / max(1, uniao)) + densidade


def escolher_fonte(linhas, tintas):
    """Fonte instalada, tamanho e espessura de traço que melhor reproduzem largura, altura, desenho e peso das letras."""
    alvo = [(l['texto'], t) for l, t in zip(linhas, tintas) if t is not None]
    if not alvo:
        return None, 24, 0
    texto, tinta = max(alvo, key=lambda a: a[1]['x1'] - a[1]['x0'])
    m = tinta['mascara']
    triagem = []
    for caminho, indice, nome in fontes_instaladas():
        try:
            base = _render_tinta(texto, (caminho, indice), 100)
            if base.size == 0 or not base.any():
                continue
            tam = max(6, round(100 * m.shape[1] / max(1, base.shape[1])))
            triagem.append((_erro(_render_tinta(texto, (caminho, indice), tam), m), caminho, indice, nome, tam))
        except Exception:  # noqa: BLE001 - fonte sem os glifos do texto
            continue
    triagem.sort()
    melhor = (1e9, None, 24, 0)
    for _, caminho, indice, nome, tam0 in triagem[:20]:
        for tam in range(max(6, tam0 - 2), tam0 + 3):
            for traco in (0, 1):
                erro = sum(_erro(_render_tinta(t_texto, (caminho, indice), tam, traco), t['mascara']) for t_texto, t in alvo)
                if erro < melhor[0]:
                    melhor = (erro, [caminho, indice, nome], tam, traco)
    return melhor[1], melhor[2], melhor[3]


# ------------------------------------------------------------------ texto novo e desenho

def trocar_texto(linhas, antigo, novo):
    """Troca o nome nas linhas, mantendo a quebra original; devolve as linhas novas."""
    tokens = [(i, w) for i, linha in enumerate(linhas) for w in linha.split()]
    achados = MN.spans([w for _, w in tokens], [antigo])
    if not achados:
        texto = ' '.join(linhas)
        return [re.sub(re.escape(antigo), novo, texto, flags=re.I)]
    saida = [list() for _ in linhas]
    pular = {}
    for a, n, _ in achados:
        pular[a] = n
    i = 0
    while i < len(tokens):
        if i in pular:
            n = pular[i]
            final = re.search(r'[,.;:!?…]+$', tokens[i + n - 1][1])
            novos = novo.split()
            if final and not re.search(r'[,.;:!?…]$', novos[-1]):
                novos[-1] += final.group(0)
            saida[tokens[i][0]].extend(novos)
            i += n
        else:
            saida[tokens[i][0]].append(tokens[i][1])
            i += 1
    return [' '.join(l) for l in saida if l]


def _equilibrar(palavras, n, medir):
    """Quebra em n linhas com a linha mais larga o menor possível (como o editor faz à mão)."""
    from itertools import combinations
    if n <= 1 or len(palavras) <= n:
        return [' '.join(palavras)] if n <= 1 else [w for w in palavras]
    melhor = None
    for cortes in combinations(range(1, len(palavras)), n - 1):
        lim = (0,) + cortes + (len(palavras),)
        linhas = [' '.join(palavras[a:b]) for a, b in zip(lim, lim[1:])]
        maior = max(medir(l) for l in linhas)
        if melhor is None or maior < melhor[0]:
            melhor = (maior, linhas)
    return melhor[1]


def reflow(estilo, linhas_novas, f):
    """Mantém o número de linhas do bloco original sempre que couber na tela; senão, acrescenta linhas."""
    w = estilo['quadro'][0]
    limite = max(estilo['largura_max'] * 1.12, max(f.getlength(l) for l in estilo['linhas']))
    if all(f.getlength(l) <= limite for l in linhas_novas):
        return linhas_novas
    palavras = ' '.join(linhas_novas).split()
    # Largura máxima de texto que ainda deixa a caixa dentro da área segura (6% de cada lado).
    teto = w * 0.88 - 2 * estilo.get('margem_x', 0)
    n = len(estilo['linhas'])
    while n < len(palavras):
        linhas = _equilibrar(palavras, n, f.getlength)
        if max(f.getlength(l) for l in linhas) <= (teto if n == len(estilo['linhas']) else limite):
            return linhas
        n += 1
    return palavras


def desenhar(estilo, linhas_novas, destino):
    """PNG do quadro inteiro, transparente, só com o bloco novo no lugar do antigo."""
    from PIL import Image, ImageDraw, ImageFont
    w, h = estilo['quadro']
    fonte = estilo['fonte']
    f = ImageFont.truetype(fonte[0], estilo['tamanho'], index=fonte[1])
    linhas_novas = reflow(estilo, linhas_novas, f)
    passo = estilo['passo_linha'] or (estilo['tamanho'] * 1.15)
    meio_orig = float(np.mean(estilo['centros_y']))
    centros = [meio_orig + (i - (len(linhas_novas) - 1) / 2) * passo for i in range(len(linhas_novas))]
    img = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = estilo['centro_x']
    larguras = [f.getlength(l) for l in linhas_novas]
    if estilo['caixa']:
        bx0, by0, bx1, by1 = estilo['caixa']
        # Caixa nova com as mesmas margens; nunca menor que a original, para cobrir o bloco antigo inteiro.
        nx0 = min(bx0, cx - max(larguras) / 2 - estilo['margem_x'])
        nx1 = max(bx1, cx + max(larguras) / 2 + estilo['margem_x'])
        extra = max(0, len(linhas_novas) - len(estilo['centros_y'])) * passo / 2
        ny0, ny1 = by0 - extra, by1 + extra
        d.rounded_rectangle([nx0 - 1, ny0 - 1, nx1 + 1, ny1 + 1], radius=estilo['raio'] + 1, fill=tuple(estilo['cor_caixa']) + (255,))
    for linha, cy in zip(linhas_novas, centros):
        d.text((cx, cy), linha, font=f, fill=tuple(estilo['cor_texto']) + (255,), anchor='mm',
               stroke_width=estilo.get('traco', 0), stroke_fill=tuple(estilo['cor_texto']) + (255,))
    img.save(destino)
    return {'arquivo': str(destino), 'linhas': linhas_novas}


def preparar(video, info, pendencia, antigo, substituto, pasta, proteger=None):
    """Acha a legenda gravada do trecho, mede o estilo e desenha a substituta. None se não houver legenda."""
    faixa = intervalo(video, info, pendencia['tempo']['inicio'], pendencia['tempo']['fim'], antigo, proteger)
    if faixa is None:
        return {'status': 'sem_legenda'}
    q0, q1 = faixa
    fps = info['fps']
    img = quadro(video, ((q0 + q1) / 2) / fps, info['largura'], info['altura'])
    bloco = bloco_com(img, antigo, proteger)
    estilo = medir_estilo(img, bloco)
    if not estilo['fonte']:
        return {'status': 'sem_fonte', 'quadros': [q0, q1]}
    novas = trocar_texto(estilo['linhas'], antigo, substituto)
    destino = Path(pasta) / f'{pendencia["id"]}-legenda.png'
    desenho = desenhar(estilo, novas, destino)
    return {'status': 'pronta', 'quadros': [q0, q1], 'inicio': q0 / fps, 'fim': (q1 + 1) / fps,
            'texto_original': estilo['linhas'], 'texto_novo': desenho['linhas'], 'imagem': desenho['arquivo'],
            'estilo': {k: v for k, v in estilo.items() if k not in ('linhas',)}, 'versao': VERSAO}
