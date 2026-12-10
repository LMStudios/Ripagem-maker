// Os módulos da tela se comunicam pelos ganchos de rm-core.js, não reescrevendo funções globais.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const {test} = require('node:test');

const files = fs.readdirSync('plataforma/static').filter(f => f.endsWith('.js')).map(f => 'plataforma/static/' + f);

test('nenhum módulo reescreve loadSwapPlan, show ou applyPrices', () => {
 for (const file of files) {
  const code = fs.readFileSync(file, 'utf8');
  for (const name of ['show', 'applyPrices']) assert.doesNotMatch(code, new RegExp(`window\\.${name}\\s*=[^=]`), `${file} reescreve window.${name}`);
  if (!file.endsWith('/trocas.js')) assert.doesNotMatch(code, /window\.loadSwapPlan\s*=[^=]/, `${file} reescreve window.loadSwapPlan`);
 }
});

test('rm-core carrega antes dos módulos da troca de potes', () => {
 const html = fs.readFileSync('index.html', 'utf8');
 const scripts = [...html.matchAll(/<script src="\/static\/([^"?]+)/g)].map(m => m[1]);
 assert.equal(scripts[0], 'rm-core.js');
});

function core() {
 const window = {}; const errors = [];
 vm.runInNewContext(fs.readFileSync('plataforma/static/rm-core.js', 'utf8'), {window, console: {error: (...a) => errors.push(a)}});
 return {RM: window.RM, errors};
}

test('emit avisa na ordem de inscrição e uma falha não interrompe os outros', async () => {
 const {RM, errors} = core(); const calls = [];
 RM.on('x', async v => { await null; calls.push('a' + v); });
 RM.on('x', () => { throw Error('falhou'); });
 const off = RM.on('x', v => calls.push('c' + v));
 await RM.emit('x', 1); off(); await RM.emit('x', 2);
 assert.deepEqual(calls, ['a1', 'c1', 'a2']);
 assert.equal(errors.length, 2);
});

test('pipe transforma, mantém com undefined e cancela com null', async () => {
 const {RM} = core();
 RM.on('p', v => v + 1); RM.on('p', () => undefined);
 assert.equal(await RM.pipe('p', 1), 2);
 RM.on('p', () => null); RM.on('p', () => { throw Error('não deve rodar'); });
 assert.equal(await RM.pipe('p', 1), null);
});
