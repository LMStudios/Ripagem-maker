"""Legenda SRT da montagem: transcrição com as trocas aprovadas aplicadas, no tempo da sequência final.

Vai como arquivo .srt para download e como faixa de legenda (mov_text) dentro do MP4. Legendas que já
estão gravadas na imagem da VSL original não mudam por aqui (ver auditoria: "não verificado").
"""
import re

MAX_CARACTERES = 42
PAUSA_QUEBRA_S = 0.6


def _tempo(s):
    ms = int(round(max(0.0, s) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    seg, ms = divmod(ms, 1000)
    return f'{h:02d}:{m:02d}:{seg:02d},{ms:03d}'


def palavras_finais(palavras, pendencias):
    """Substitui as palavras de cada trecho ativo (não mantido no original) pelo texto falado novo."""
    trocas = {}
    for p in pendencias:
        if p.get('decisao') == 'mantido_original' or not (p.get('voz') or {}).get('arquivo'):
            continue
        a, b = p['evidencia']['palavras']
        trocas[a] = (b, p)
    saida, i = [], 0
    while i < len(palavras):
        if i in trocas:
            b, p = trocas[i]
            texto = (p['voz'].get('texto') or p['substituto']).split()
            ini = p['tempo_final']['inicio']
            fim = ini + float(p['voz'].get('duracao_s') or (p['tempo']['fim'] - p['tempo']['inicio']))
            passo = (fim - ini) / max(1, len(texto))
            final = re.search(r'[,.;:!?…]+$', palavras[b - 1]['w'])
            for k, w in enumerate(texto):
                if final and k == len(texto) - 1 and not re.search(r'[,.;:!?…]$', w):
                    w += final.group(0)
                saida.append({'w': w, 's': ini + k * passo, 'e': ini + (k + 1) * passo})
            i = b
        else:
            saida.append(palavras[i])
            i += 1
    return saida


def blocos(palavras):
    atual, todos = [], []
    for w in palavras:
        texto = ' '.join(x['w'] for x in atual + [w])
        pausa = atual and w['s'] - atual[-1]['e'] > PAUSA_QUEBRA_S
        if atual and (len(texto) > MAX_CARACTERES or pausa):
            todos.append(atual)
            atual = []
        atual.append(w)
        if re.search(r'[.!?…]$', w['w']):
            todos.append(atual)
            atual = []
    if atual:
        todos.append(atual)
    return todos


def gerar(palavras, pendencias, duracao):
    linhas = []
    for n, bloco in enumerate(blocos(palavras_finais(palavras, pendencias)), 1):
        ini = bloco[0]['s']
        fim = min(duracao, max(bloco[-1]['e'], ini + 0.5))
        linhas.append(f'{n}\n{_tempo(ini)} --> {_tempo(fim)}\n{" ".join(w["w"] for w in bloco)}\n')
    return '\n'.join(linhas)


def ler(texto):
    cues = []
    for parte in re.split(r'\n\s*\n', texto.strip()):
        m = re.search(r'(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+)\n(.*)', parte, re.S)
        if m:
            g = [int(x) for x in m.groups()[:8]]
            cues.append({'inicio': g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000,
                         'fim': g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000, 'texto': m.group(9).strip()})
    return cues
