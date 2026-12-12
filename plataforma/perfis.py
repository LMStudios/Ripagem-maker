"""Perfis de produto reutilizáveis sem chaves, consentimentos ou áudios de outros trabalhos.

Um perfil guarda o que se repete entre VSLs do mesmo produto: nomes e grafias, produto novo,
preços e kits, a regra meses↔potes, a pasta dos takes e as vozes já existentes por speaker.
"""
import json
import re
import threading
import unicodedata
import uuid
from pathlib import Path
from . import trocas as T
PATH=Path(__file__).resolve().parent/'workspace/perfis.json'
LOCK=threading.RLock()


def read():
    with LOCK:
        if not PATH.exists():return []
        rows=json.loads(PATH.read_text(encoding='utf-8'))
        return rows if isinstance(rows,list) else []


def _months(value):
    clean={}
    for k,v in (value or {}).items():
        if str(v).strip() in ('','0'):continue
        if not re.fullmatch(r'\d{1,2}',str(k)) or not re.fullmatch(r'\d{1,2}',str(v).strip()) or not int(k) or not int(v):
            raise ValueError('Use números de 1 a 99 na regra de meses e potes.')
        clean[str(int(k))]=int(v)
    return clean


def save(body):
    with LOCK:
        name=str(body.get('nome','')).strip()
        if not name or len(name)>100:raise ValueError('Dê um nome ao perfil (até 100 caracteres).')
        data=body.get('dados',{});clean={}
        for key in ('produto','novo','aliases','pasta','provider','model'):
            value=str(data.get(key,'')).strip()
            if len(value)>2000:raise ValueError('Campo do perfil muito longo.')
            clean[key]=value
        clean['vozes']={str(k):str(v) for k,v in data.get('vozes',{}).items() if re.fullmatch(r'[A-Za-z0-9_-]{1,256}',str(v))}
        for key in ('precos','kits'):
            clean[key]={str(k):str(v) for k,v in data.get(key,{}).items() if len(str(k))<100 and re.fullmatch(r'\d+(?:[.,]\d+)?',str(v))}
        if data.get('ficha'):clean['ficha']=sheet(data['ficha'])
        clean['meses']=_months(data.get('meses'))
        rows=read();rid=body.get('id')
        if rid and not any(r['id']==rid for r in rows):raise ValueError('Perfil não encontrado.')
        row={'id':rid or uuid.uuid4().hex,'nome':name,'dados':clean}
        rows=[r for r in rows if r['id']!=row['id']]+[row]
        T.write(PATH,rows);return row

SHEET_FIELDS=('destino','via_uso','uso_novo','descricao_nova','embalagem','sabor')

def sheet(data):
    """Ficha do produto novo: só dados confirmados de forma e uso, validados como na troca de forma."""
    from . import formas as F
    data=data if isinstance(data,dict) else {}
    target=str(data.get('destino','')).strip()
    if target not in F.FORMS:raise ValueError('Escolha a forma do produto novo na ficha.')
    # A forma de origem varia por VSL; uma origem provisória diferente só serve para validar os campos.
    probe=next(f for f in F.FORMS if f!=target)
    clean=F.normalize({'ativo':True,'origem':probe,'destino':target,**{k:data.get(k,'') for k in SHEET_FIELDS if k!='destino'}})
    return {k:clean[k] for k in SHEET_FIELDS if clean.get(k)}

def save_sheet(body):
    """Grava a ficha num perfil existente ou cria um perfil só com ela."""
    with LOCK:
        ficha=sheet(body.get('ficha'));rows=read();rid=body.get('id')
        if rid:
            row=next((r for r in rows if r['id']==rid),None)
            if not row:raise ValueError('Perfil não encontrado.')
            row['dados']['ficha']=ficha
        else:
            name=str(body.get('nome','')).strip()
            if not name or len(name)>100:raise ValueError('Dê um nome ao perfil (até 100 caracteres).')
            row={'id':uuid.uuid4().hex,'nome':name,'dados':{'ficha':ficha}};rows.append(row)
        T.write(PATH,rows);return row

def delete(rid):
    with LOCK:
        rows=read()
        if not any(r['id']==rid for r in rows):raise ValueError('Perfil não encontrado.')
        T.write(PATH,[r for r in rows if r['id']!=rid])
        return {'excluido':rid}


def _norm(text):
    text=unicodedata.normalize('NFKD',str(text)).casefold()
    return re.sub(r'[^a-z0-9]+','',''.join(c for c in text if not unicodedata.combining(c)))


def suggest(product,aliases=''):
    """Perfis do mesmo produto antigo: nome ou alguma grafia coincide com o produto identificado."""
    wanted={_norm(v) for v in [product,*re.split(r'[,;\n]',str(aliases or ''))] if _norm(v)}
    if not wanted:return []
    found=[]
    for row in read():
        data=row.get('dados') or {}
        names={_norm(v) for v in [data.get('produto',''),*re.split(r'[,;\n]',data.get('aliases',''))] if _norm(v)}
        if names&wanted:found.append(row)
    return found
