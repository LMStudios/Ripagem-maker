"""Lista única de cortes: a mesma lista gera a prévia, os marcadores e o XML.

Cada corte tem faixa (V1, V2, A1, A2), mídia de origem, entrada/saída na mídia (segundos) e
início/fim na sequência final (segundos). Nesta versão a sequência não expande: a voz nova é
encaixada na duração do trecho original, e o que não couber vira pendência de duração. Por isso
`inicio`/`fim` da sequência coincidem com o tempo da origem, mas o contrato já separa os dois.
"""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import xmeml as X
from .estado import digest

MARGEM_POTE_S = 0.35


def ativas(estado):
    """Pendências que entram na montagem: não mantidas no original e com voz pronta."""
    return sorted((p for p in estado['pendencias']
                   if p.get('decisao') != 'mantido_original' and (p.get('voz') or {}).get('arquivo')),
                  key=lambda p: p['tempo']['inicio'])


def montar(estado):
    fonte = estado['fonte']
    duracao = fonte['duracao']
    cortes = [{'id': 'v1-0', 'faixa': 'V1', 'midia': fonte['arquivo'], 'tipo': 'original',
               'entrada': 0.0, 'saida': duracao, 'inicio': 0.0, 'fim': duracao}]
    cursor, n = 0.0, 0
    for p in ativas(estado):
        a, b = p['tempo']['inicio'], p['tempo']['fim']
        if a < cursor:
            continue  # trechos sobrepostos: o primeiro vence, o segundo fica com o original
        if a > cursor:
            cortes.append({'id': f'a1-{n}', 'faixa': 'A1', 'midia': fonte['arquivo'], 'tipo': 'original',
                           'entrada': round(cursor, 3), 'saida': round(a, 3), 'inicio': round(cursor, 3), 'fim': round(a, 3)})
            n += 1
        voz = p['voz']
        dur = min(voz['duracao_s'], b - a + 0.12)
        cortes.append({'id': f'a2-{p["id"]}', 'faixa': 'A2', 'midia': voz['arquivo'], 'tipo': 'voz',
                       'pendencia': p['id'], 'entrada': 0.0, 'saida': round(dur, 3),
                       'inicio': round(a, 3), 'fim': round(a + dur, 3)})
        legenda = p.get('legenda_gravada') or {}
        if legenda.get('status') == 'pronta' and legenda.get('clipe'):
            # Bloco de legenda no estilo original, nos mesmos quadros do bloco antigo.
            cortes.append({'id': f'v3-{p["id"]}', 'faixa': 'V3', 'midia': legenda['clipe'], 'tipo': 'legenda',
                           'imagem': legenda['imagem'], 'imagem_sha': legenda.get('imagem_sha'),
                           'quadro_inteiro': True, 'pendencia': p['id'],
                           'entrada': 0.0, 'saida': round(legenda['fim'] - legenda['inicio'], 6),
                           'inicio': round(legenda['inicio'], 6), 'fim': round(legenda['fim'], 6)})
        pote = (p.get('pote') or {}).get('clipe')
        if pote:
            va, vb = max(0.0, a - MARGEM_POTE_S), min(duracao, b + MARGEM_POTE_S)
            cortes.append({'id': f'v2-{p["id"]}', 'faixa': 'V2', 'midia': pote, 'tipo': 'pote',
                           'imagem': p['pote']['imagem'], 'pendencia': p['id'],
                           'entrada': 0.0, 'saida': round(vb - va, 3), 'inicio': round(va, 3), 'fim': round(vb, 3)})
        cursor = b
    if cursor < duracao:
        cortes.append({'id': f'a1-{n}', 'faixa': 'A1', 'midia': fonte['arquivo'], 'tipo': 'original',
                       'entrada': round(cursor, 3), 'saida': round(duracao, 3), 'inicio': round(cursor, 3), 'fim': round(duracao, 3)})
    return cortes


def contagem(cortes):
    c = {}
    for k in cortes:
        c[k['faixa']] = c.get(k['faixa'], 0) + 1
    return c


# ------------------------------------------------------------------ XML

def exportar_xml(estado, destino, com_pendencias=False):
    """XML FCP7 pelo gerador único do motor (xmeml.py): V1 original, V2 pote, A1 original recortado, A2 vozes.
    Marcadores para cada trecho alterado e para cada pendência aceita na entrega."""
    from .adaptadores import sondar
    fonte = estado['fonte']
    fps = fonte['fps']
    q = lambda s: round(s * fps)  # noqa: E731
    total = q(fonte['duracao'])
    root = ET.Element('xmeml', version='4')
    seq = X.sequence(root, 'ripagem-' + estado['id'], fps,
                     f'Ripagem {estado["pedido"]["produto_novo"]} · {estado["id"]} {estado["revisao"]}', total)
    media = ET.SubElement(seq, 'media')
    cache = {}

    def meta(path):
        if path not in cache:
            cache[path] = sondar(path)
        return cache[path]

    declarados = set()

    def clip(track, c, kind, cid):
        m = meta(c['midia'])
        clip_el = X.clipitem(track, cid, name=Path(c['midia']).name, start=q(c['inicio']), end=q(c['fim']),
                             ins=q(c['entrada']), outs=q(c['entrada']) + q(c['fim']) - q(c['inicio']),
                             duration=round(m['duracao'] * fps), fps=fps)
        fid = 'file-' + Path(c['midia']).stem + '-' + digest(str(Path(c['midia']).resolve()))[:8]
        if fid in declarados:
            X.file_ref(clip_el, fid)
        else:
            declarados.add(fid)
            X.media_file(clip_el, fid, c['midia'], fps=fps, duration=round(m['duracao'] * fps),
                         video={'fps': m['fps'] or fps, 'width': m['largura'], 'height': m['altura']} if m['video'] else None,
                         audio={'channels': m['canais'], 'sample_rate': m['taxa_audio']} if m['audio'] else None)
        X.source_track(clip_el, kind)
        return clip_el

    cortes = estado['cortes']
    video = X.video_format(media, fps, fonte['largura'], fonte['altura'])
    for faixa in sorted({c['faixa'] for c in cortes if c['faixa'].startswith('V')}, key=lambda f: int(f[1:])):
        track = ET.SubElement(video, 'track')
        for c in (c for c in cortes if c['faixa'] == faixa):
            clip(track, c, 'video', 'clip-' + c['id'])
    audio = ET.SubElement(media, 'audio')
    for faixa in ('A1', 'A2'):
        track = ET.SubElement(audio, 'track')
        for c in (c for c in cortes if c['faixa'] == faixa):
            clip(track, c, 'audio', 'clip-' + c['id'])
    for p in estado['pendencias']:
        a, b = q(p['tempo']['inicio']), q(p['tempo']['fim'])
        if not p.get('decisao'):
            if not com_pendencias:
                continue
            X.marker(seq, 'PENDENTE: ' + p['trecho'], a, b, f'Aceita na entrega com pendência. {p.get("motivo_revisao") or ""}'.strip())
        elif p['decisao'] == 'mantido_original':
            X.marker(seq, 'Mantido original: ' + p['trecho'], a, b, p.get('motivo') or '')
        else:
            sint = ' (voz simulada)' if (p.get('voz') or {}).get('status') == 'simulada' else ''
            X.marker(seq, f'Troca: {p["trecho"]} → {p["substituto"]}{sint}', a, b, p.get('decisao'))
    ET.indent(root)
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n' + ET.tostring(root, encoding='unicode')
    Path(destino).write_text(xml, encoding='utf-8')
    return conferir_xml(destino, cortes)


def conferir_xml(caminho, cortes):
    """Confere a quantidade efetiva de clipes por faixa no XML contra a lista de cortes."""
    root = ET.parse(caminho).getroot()
    seq = root.find('sequence')
    achado = {}
    for kind, prefixo in (('video', 'V'), ('audio', 'A')):
        for i, track in enumerate(seq.find('media').find(kind).findall('track'), 1):
            n = len(track.findall('clipitem'))
            if n:
                achado[f'{prefixo}{i}'] = n
    esperado = contagem(cortes)
    marcadores = len(seq.findall('marker'))
    if achado != esperado:
        raise RuntimeError(f'XML divergente da lista de cortes: XML {achado}, lista {esperado}.')
    caminhos = {}
    for f in seq.iter('file'):
        if f.findtext('pathurl'):
            caminhos[f.get('id')] = f.findtext('pathurl')
    por_id = {c['id']: c for c in cortes}
    for item in seq.iter('clipitem'):
        corte = por_id.get(item.get('id', '').removeprefix('clip-'))
        url = caminhos.get(item.find('file').get('id')) if item.find('file') is not None else None
        if corte and url != X.path_url(corte['midia']):
            raise RuntimeError(f'Clipe {item.get("id")} aponta para {url}, esperado {corte["midia"]}.')
    return {'clipes': achado, 'marcadores': marcadores}


def mapa_midias(estado):
    return json.dumps([{'corte': c['id'], 'faixa': c['faixa'], 'tipo': c['tipo'], 'arquivo': c['midia'],
                        'pendencia': c.get('pendencia')} for c in estado['cortes']], ensure_ascii=False, indent=1)
