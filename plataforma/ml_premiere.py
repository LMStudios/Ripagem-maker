"""Sequência editável ML + body em FCP7 XML, referenciando as fontes locais."""
import math
import re
import uuid
from pathlib import Path
import xml.etree.ElementTree as ET
from . import xmeml as X


def export(spec,destination,name,library):
    from . import ml_core as M
    segments=[]
    for key in ('lead','body'):
        part=spec[key];meta=M.read_meta(part['video'])
        if not meta:raise ValueError('Vídeo de origem não encontrado.')
        info=meta['probe'];src=library(part['video'])/meta['arquivo']
        if not src.is_file():raise ValueError('Mídia de origem ausente para o XML.')
        start=float(part.get('inicio',0));end=float(part.get('fim') or info['duracao'])
        if not all(math.isfinite(v) for v in (start,end)) or start<0 or end>info['duracao']+.04 or end-start<.5:raise ValueError('Trecho fora da duração da fonte.')
        segments.append((key,src,info,start,end))
    target=segments[1][2];fps=float(target['fps']);root=ET.Element('xmeml',version='4')
    durations=[round((end-start)*fps) for _,_,_,start,end in segments]
    seq=X.sequence(root,'ml-'+uuid.uuid4().hex[:10],fps,'DR ML + Body · '+name,sum(durations))
    media=ET.SubElement(seq,'media');video=X.video_format(media,fps,target['largura'],target['altura'])
    vt=ET.SubElement(video,'track');audio=ET.SubElement(media,'audio');at=ET.SubElement(audio,'track');offset=0
    for i,((key,src,info,start,end),duration) in enumerate(zip(segments,durations)):
        sourcefps=float(info['fps']);kinds=['video']+(['audio'] if info['tem_audio'] else []);length=round(info['duracao']*sourcefps)
        for kind in kinds:
            c=X.clipitem(vt if kind=='video' else at,f'ml-{kind}-{i}',name=('ML · ' if i==0 else 'BODY · ')+src.name,start=offset,end=offset+duration,
                         ins=round(start*sourcefps),outs=round(end*sourcefps),duration=length,fps=sourcefps)
            X.media_file(c,'source-'+str(i),src,fps=sourcefps,duration=length,video={'fps':sourcefps,'width':info['largura'],'height':info['altura']},
                         audio={'channels':info.get('channels'),'sample_rate':info.get('sample_rate')} if info['tem_audio'] else None)
            X.source_track(c,kind)
            for linked in kinds:X.link(c,f'ml-{linked}-{i}',linked,i+1)
        X.marker(seq,'MICROLEAD' if i==0 else 'BODY',offset,offset+duration)
        offset+=duration
    from .nomes_arquivos import write_xml
    path=write_xml(root,destination,name,'Troca de ML')
    return path.name
