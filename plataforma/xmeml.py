"""Gerador único dos XMLs FCP7 (xmeml) importados no Premiere.

Todas as exportações (Troca de potes, ML + body, validação de produto e cortes do Fatiador)
montam sequência, trilhas, clipes, mídias, vínculos e marcadores por estas funções, para que
qualquer ajuste de compatibilidade com o Premiere valha para todas de uma vez.
"""
import re
import xml.etree.ElementTree as ET
from pathlib import Path


def premiere_file_uri(path_uri):
    # Premiere for Windows can read an empty host as a network path when relinking a drive letter.
    return 'file://localhost' + path_uri[len('file://'):] if re.match(r'^file:///[A-Za-z]:/', path_uri) else path_uri


def path_url(path):
    """pathurl de uma mídia local, aceito pelo Premiere no macOS e no Windows."""
    return premiere_file_uri(Path(path).resolve().as_uri())


def value(parent, key, text):
    node = ET.SubElement(parent, key)
    node.text = str(text)
    return node


def rate(parent, fps):
    """<rate> com timebase inteiro; NTSC quando o fps não é inteiro (23,976, 29,97…)."""
    n = round(fps)
    node = ET.SubElement(parent, 'rate')
    value(node, 'timebase', n)
    value(node, 'ntsc', 'TRUE' if abs(fps - n) > .01 else 'FALSE')
    return node


def sequence(root, seq_id, fps, name=None, duration=None):
    """Sequência com nome, duração e rate; a mídia e os marcadores vêm depois."""
    seq = ET.SubElement(root, 'sequence', id=seq_id)
    if name is not None:
        value(seq, 'name', name)
    if duration is not None:
        value(seq, 'duration', duration)
    rate(seq, fps)
    return seq


def video_format(media, fps, width, height):
    """Bloco <video> da sequência com o formato do quadro; devolve o elemento <video>."""
    video = ET.SubElement(media, 'video')
    sc = ET.SubElement(ET.SubElement(video, 'format'), 'samplecharacteristics')
    rate(sc, fps)
    for key, text in (('width', width), ('height', height), ('pixelaspectratio', 'square'), ('fielddominance', 'none')):
        value(sc, key, text)
    return video


def media_file(parent, file_id, path, *, fps, duration, video=None, audio=None):
    """<file> completo de uma mídia.

    video: {'fps', 'width', 'height'} quando a mídia tem imagem a declarar.
    audio: {'channels', 'sample_rate'} quando a mídia tem som a declarar.
    """
    f = ET.SubElement(parent, 'file', id=file_id)
    value(f, 'name', Path(path).name)
    value(f, 'pathurl', path_url(path))
    rate(f, fps)
    value(f, 'duration', duration)
    media = ET.SubElement(f, 'media')
    if video:
        sc = ET.SubElement(ET.SubElement(media, 'video'), 'samplecharacteristics')
        rate(sc, video['fps'])
        value(sc, 'width', video['width'])
        value(sc, 'height', video['height'])
        value(sc, 'pixelaspectratio', 'square')
    if audio:
        am = ET.SubElement(media, 'audio')
        channels = audio.get('channels') or 2
        value(am, 'channelcount', channels)
        if channels in (1, 2):
            layout = 'mono' if channels == 1 else 'stereo'
            value(am, 'channeldescription', layout)
            value(am, 'layout', layout)
        sc = ET.SubElement(am, 'samplecharacteristics')
        value(sc, 'depth', 16)
        value(sc, 'samplerate', audio.get('sample_rate') or 48000)
    return f


def file_ref(parent, file_id):
    """Referência a um <file> já declarado na sequência (mesmo id, sem repetir os dados)."""
    return ET.SubElement(parent, 'file', id=file_id)


def clipitem(track, clip_id, *, name, start, end, ins, outs, duration, fps, enabled=True):
    """Clipe de trilha; o chamador acrescenta <file>, sourcetrack, vínculos e filtros nesta ordem."""
    clip = ET.SubElement(track, 'clipitem', id=clip_id)
    for key, text in (('name', name), ('enabled', 'TRUE' if enabled else 'FALSE'), ('duration', duration),
                      ('start', start), ('end', end), ('in', ins), ('out', outs)):
        value(clip, key, text)
    rate(clip, fps)
    return clip


def master_clipitem(track, master_id, kind, media_file):
    """Clipe mestre do painel Projeto, com a taxa e duração nativas do arquivo."""
    from copy import deepcopy
    item = ET.SubElement(track, 'clipitem', id=master_id + '-' + kind)
    value(item, 'masterclipid', master_id)
    for tag in ('name', 'duration', 'rate'):
        item.append(deepcopy(media_file.find(tag)))
    duration = media_file.findtext('duration')
    for tag, field in (('start', 0), ('end', duration), ('in', 0), ('out', duration)):
        value(item, tag, field)
    item.append(deepcopy(media_file))
    source_track(item, kind)
    return item


# O Premiere grava e lê o nome em inglês em qualquer idioma. "Rose" (Rosa) é o vermelho da paleta padrão.
REVIEW_LABEL = 'Rose'


def paint(sequence, intervals, color=REVIEW_LABEL):
    """Corta vídeo e áudio originais nos limites dos trechos a revisar e colore só essas partes."""
    from copy import deepcopy
    points = sorted({p for pair in intervals for p in pair})
    for track in (sequence.find('media/video/track'), sequence.find('media/audio/track')):
        for clip in list(track.findall('clipitem')) if track is not None and points else []:
            start, end, ins, outs = (int(clip.findtext(k)) for k in ('start', 'end', 'in', 'out'))
            if not any(a < end and b > start for a, b in intervals):
                continue
            bounds = [start, *[p for p in points if start < p < end], end]
            index = list(track).index(clip)
            track.remove(clip)
            scale = (outs - ins) / (end - start)
            for n, (a, b) in enumerate(zip(bounds, bounds[1:])):
                part = deepcopy(clip)
                if len(bounds) > 2:
                    part.set('id', clip.get('id') + '-parte-' + str(n))
                for key, number in (('start', a), ('end', b), ('in', ins + round((a - start) * scale)), ('out', ins + round((b - start) * scale))):
                    part.find(key).text = str(number)
                if any(x <= a and b <= y for x, y in intervals):
                    value(ET.SubElement(part, 'labels'), 'label2', color)
                track.insert(index + n, part)


def source_track(clip, kind, index=1):
    st = ET.SubElement(clip, 'sourcetrack')
    value(st, 'mediatype', kind)
    value(st, 'trackindex', index)
    return st


def link(clip, ref, kind, clip_index, track_index=1):
    """Vincula clipes de vídeo e áudio do mesmo trecho, para selecionar e mover juntos."""
    node = ET.SubElement(clip, 'link')
    value(node, 'linkclipref', ref)
    value(node, 'mediatype', kind)
    value(node, 'trackindex', track_index)
    value(node, 'clipindex', clip_index)
    return node


def marker(seq, name, start, end, comment=None):
    node = ET.SubElement(seq, 'marker')
    value(node, 'name', name)
    if comment is not None:
        value(node, 'comment', comment)
    value(node, 'in', start)
    value(node, 'out', end)
    return node


def _effect(clip, fields):
    effect = ET.SubElement(ET.SubElement(clip, 'filter'), 'effect')
    for key, text in fields:
        value(effect, key, text)
    return effect


def audio_level(clip, gain):
    """Volume do clipe (ganho linear; 1 = sem alteração)."""
    effect = _effect(clip, (('name', 'Audio Levels'), ('effectid', 'audiolevels'), ('effectcategory', 'audio'),
                            ('effecttype', 'audio'), ('mediatype', 'audio')))
    param = ET.SubElement(effect, 'parameter')
    for key, text in (('parameterid', 'level'), ('name', 'Level'), ('valuemin', 0), ('valuemax', 4), ('value', gain)):
        value(param, key, text)
    return effect


def motion_scale(clip, scale):
    """Escala (em %) para um take de outro tamanho preencher o quadro da sequência."""
    effect = _effect(clip, (('name', 'Basic Motion'), ('effectid', 'basic'), ('effectcategory', 'motion'),
                            ('effecttype', 'motion'), ('mediatype', 'video')))
    param = ET.SubElement(effect, 'parameter')
    for key, text in (('parameterid', 'scale'), ('name', 'Scale'), ('valuemin', 0), ('valuemax', 10000), ('value', scale)):
        value(param, key, text)
    return effect
