"""Perfis reutilizáveis sem chaves, consentimentos ou áudios de outros trabalhos."""
import json
import re
import threading
import uuid
from pathlib import Path
from . import trocas as T
PATH=Path(__file__).resolve().parent/'workspace/perfis.json'
LOCK=threading.RLock()
def read():
    with LOCK:return json.loads(PATH.read_text()) if PATH.exists() else []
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
