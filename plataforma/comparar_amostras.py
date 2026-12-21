"""Compara somente amostras do projeto. Nenhum envio de áudio."""
from pathlib import Path
import json, subprocess, sys

def assinatura(out,samples):
    import hashlib
    data=[]
    for k,v in sorted(samples.items()):
        f=Path(out)/v['arquivo']
        if f.is_file():
            data.append((k,v['arquivo'],f.stat().st_mtime_ns,f.stat().st_size))
    return hashlib.sha256(repr(data).encode()).hexdigest()

def preparar(out):
    home=Path.home()/'.claude/skills/ripagem'
    py=home/'.venv/bin/python'
    if not py.is_file():return
    try:
        subprocess.run([str(py),'-I',str(Path(__file__).resolve()),str(out)],timeout=75,check=True)
    except (OSError,subprocess.SubprocessError):
        return

def ler(out,samples):
    try:
        data=json.loads((Path(out)/'trocas/semelhanca_voz.json').read_text())
        return data['pares'] if data['assinatura']==assinatura(out,samples) else {}
    except (OSError,ValueError,KeyError,TypeError):return {}

if __name__=='__main__':
    sys.path.insert(0,str(Path.home()/'.claude/skills/ripagem/scripts'))
    from ripagem.voz_auto import audio, vetor
    import numpy as np
    out=Path(sys.argv[1]).resolve()
    samples=json.loads((out/'trocas/plano.json').read_text())['samples']
    sig=assinatura(out,samples)
    vetores={}
    for k,s in samples.items():
        f=(out/s['arquivo']).resolve()
        if not f.is_relative_to(out) or not f.is_file():continue
        try:
            x=audio(f,0,60)
            z=np.array([vetor(x[i:i+50000]) for i in range(0,len(x)-16000,50000)])
            if not len(z):continue
            m=z.mean(axis=0)
            if np.linalg.norm(m)>.58:vetores[k]=m/np.linalg.norm(m)
        except (ValueError,OSError,subprocess.SubprocessError):continue
    pares={k:[l for score,l in sorted([(float(v@w),l) for l,w in vetores.items() if l!=k],reverse=True) if score>=.73] for k,v in vetores.items()}
    dst=out/'trocas/semelhanca_voz.json'
    tmp=dst.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(assinatura=sig,pares=pares)))
    tmp.replace(dst)
