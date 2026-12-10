"""Compara duas pastas de capturas pixel a pixel. Uso: python3 tests/visual/comparar.py <antes> <depois>

"0 px diferentes" indica só variação de antialiasing (abaixo do limite de 24 por canal)."""
import sys
from pathlib import Path
from PIL import Image, ImageChops
a, b = map(Path, sys.argv[1:3])
for f in sorted(a.glob('*.png')):
    g = b / f.name
    if not g.exists(): print('FALTA', f.name); continue
    x, y = Image.open(f).convert('RGB'), Image.open(g).convert('RGB')
    if x.size != y.size: print(f'{f.name}: tamanho {x.size} -> {y.size}'); continue
    d = ImageChops.difference(x, y); box = d.getbbox()
    pixels = d.get_flattened_data() if hasattr(d, "get_flattened_data") else d.getdata()
    n = sum(1 for p in pixels if max(p) > 24) if box else 0
    print(f'{f.name}: ' + ('igual' if not box else f'{n} px diferentes em {box}'))
