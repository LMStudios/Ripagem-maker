"""Cria um projeto sintético de troca de potes (Glucovita → Vitalmax) sem chamar a AssemblyAI.

O projeto vai para a pasta principal configurada em Ajustes. Uso: python3 tests/visual/projeto_sintetico.py
"""
import sys, subprocess, shutil, uuid
from pathlib import Path
from unittest.mock import patch
repo = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(repo))
import app

import tempfile
tmp = Path(tempfile.mkdtemp(prefix='ripagem-visual-'))
src = tmp / f'vsl_{uuid.uuid4().hex[:4]}.mp4'
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=1280x720:rate=30:duration=24',
                '-f', 'lavfi', '-i', 'sine=frequency=220:duration=24', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', str(src)], check=True)
lines = [('A', 0, 'Hello my friend, today I will show you something amazing.'),
         ('A', 4000, 'Glucovita is the natural formula that changed my life.'),
         ('B', 8000, 'I tried Glucovita for three months and felt the difference.'),
         ('A', 12000, 'Today you can get six bottles of Glucovita for just 49 dollars each.'),
         ('B', 17000, 'Click the button below and order Glucovita now.'),
         ('A', 21000, 'Thank you for watching.')]
utts, words = [], []
for spk, start, text in lines:
    toks = text.split(); step = 3400 // len(toks)
    ws = [{'text': t, 'start': start + i * step, 'end': start + i * step + step - 40, 'speaker': spk, 'confidence': .95} for i, t in enumerate(toks)]
    words += ws; utts.append({'speaker': spk, 'start': ws[0]['start'], 'end': ws[-1]['end'], 'text': text, 'words': ws, 'confidence': .95})
fake = {'id': 'fake', 'status': 'completed', 'text': ' '.join(t for _, _, t in lines), 'words': words, 'utterances': utts,
        'language_code': 'en', 'audio_duration': 24}
jid = 'demo'; app.JOBS[jid] = {'status': 'running'}
with patch.object(app, 'transcribe', return_value=fake):
    app.run_job(jid, src, src.name, 'en', 2, 120, 300, 0, prod={'product': '', 'aliases': '', 'novo': 'Vitalmax', 'cut': True}, second_half=False)
print(app.JOBS[jid].get('status'), app.JOBS[jid].get('folder'), app.JOBS[jid].get('step'))
