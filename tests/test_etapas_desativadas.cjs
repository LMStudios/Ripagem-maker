const fs = require('node:fs');
const assert = require('node:assert/strict');
const {test} = require('node:test');

test('prévia e legendas ficam fora do fluxo guiado', () => {
 const html = fs.readFileSync('index.html', 'utf8');
 const scripts = [...html.matchAll(/<script src="\/static\/([^"?]+)/g)].map(m => m[1]);
 assert.ok(scripts.indexOf('etapas-desativadas.js') > scripts.lastIndexOf('fluxo-guiado.js'), 'precisa carregar depois do fluxo guiado');
 assert.ok(scripts.indexOf('etapas-desativadas.js') > scripts.lastIndexOf('finalizacao.js'), 'precisa carregar depois da finalização');
 const code = fs.readFileSync('plataforma/static/etapas-desativadas.js', 'utf8');
 assert.match(code, /const DESATIVADAS = \{5: 'Prévia', 7: 'Legendas'\}/);
 assert.match(fs.readFileSync('plataforma/static/studio-layout.js', 'utf8'), /filter\(b => !b\.dataset\.desativada\)/, 'a barra lateral numera só as etapas ativas');
 assert.match(fs.readFileSync('plataforma/static/ajustes.js', 'utf8'), /input\.disabled = true/, 'a opção de prévia em Ajustes fica travada');
});
