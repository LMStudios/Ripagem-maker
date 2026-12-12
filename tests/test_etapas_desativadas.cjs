const fs = require('node:fs');
const assert = require('node:assert/strict');
const {test} = require('node:test');

test('prévia e legenda opcionais ficam visíveis sem impedir a entrega do XML', () => {
 const html = fs.readFileSync('index.html', 'utf8');
 assert.ok(!html.includes('/static/etapas-desativadas.js'));
 const guided = fs.readFileSync('plataforma/static/fluxo-guiado.js', 'utf8');
 assert.match(guided, /5:'Prévia · opcional', 6:'Entrega', 7:'Legenda · opcional'/);
 const delivery = fs.readFileSync('plataforma/static/finalizacao.js', 'utf8');
 assert.match(delivery, /nav\.insertBefore\(delivery,captions\)/);
 assert.match(delivery, /U\.call\('entrega-rapida',\{autoriza_sem_previa:true/);
 assert.match(delivery, /Confirmar legenda e gerar XML \+ SRT/);
});
