// Cartão único "Confirme o produto antigo" (nome-produto.js): o mesmo na tela da VSL e no fluxo manual.
const {test} = require('node:test'), assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');
const code = fs.readFileSync('plataforma/static/nome-produto.js', 'utf8');
function load() { const c = {window: {}}; vm.createContext(c); vm.runInContext(code, c); return c.window.RMNomeProduto; }

test('detected name: one primary button, title, checked spellings and unchecked alternatives', () => {
 const N = load();
 const html = N.html({origem: 'detectado', nome: 'Arigami', opcoes: [{texto: 'Origami', marcada: true}, {texto: 'Eregummy', marcada: false, mencoes: 2}],
  exemplos: [{inicio_ms: 83000, texto: 'Order Arigami today.', partes: [['Order ', false], ['Arigami', true], [' today.', false]]}]});
 assert.match(html, /<h3>Confirme o produto antigo<\/h3>/);
 assert.match(html, /O app ouviu este nome na VSL\. Confira antes de buscar as frases\./);
 assert.match(html, /value="Arigami"/);
 assert.match(html, /value="Origami" checked/);
 assert.doesNotMatch(html, /value="Eregummy" checked/);
 assert.match(html, /01:23<\/span> Order <mark>Arigami<\/mark> today\./);
 assert.equal((html.match(/<button/g) || []).length, 1);
 assert.match(html, /Confirmar e buscar/);
 assert.equal((N.html({nome: 'X'}, {button: false}).match(/<button/g) || []).length, 0, 'na tela da VSL o botão fica na barra de ações');
});

test('task name not heard explains what the transcript wrote', () => {
 const N = load();
 assert.equal(N.explain({origem: 'demanda', fonte: 'task', nome: 'Eregummy', ouvido: {nome: 'Arigami', mencoes: 10}}),
  'A task diz <b>Eregummy</b>, mas a transcrição escreveu <b>Arigami</b> 10 vezes.');
 assert.match(N.explain({origem: 'demanda', fonte: 'voce', nome: 'X<y'}), /Você informou <b>X&lt;y<\/b>/);
});

test('read returns the name and the checked or typed spellings', () => {
 const N = load();
 const input = {value: '  Ere   gummy ', focus() {}};
 // Botão do nome sugerido (Arigami) e botão de grupo (Origami, Erigami); o próprio nome digitado não vai como grafia.
 const chips = [{value: 'Arigami'}, {value: 'Origami, Erigami'}, {value: 'Ere gummy'}];
 const card = {matches: () => true, querySelector: s => s === '[data-name-input]' ? input : s === '[data-name-extra]' ? {value: 'Eri gummy, '} : null,
  querySelectorAll: () => chips};
 assert.deepEqual(JSON.parse(JSON.stringify(N.read(card))), {nome: 'Ere gummy', grafias: ['Arigami', 'Origami', 'Erigami', 'Eri gummy']});
 input.value = 'x';
 assert.throws(() => N.read(card), /2 a 80 caracteres/);
});

test('suggested name is a hidden checked chip and an alternative chip carries its group', () => {
 const N = load();
 const html = N.html({origem: 'detectado', nome: 'Arigami', opcoes: [{texto: 'Arigami', marcada: true, mencoes: 10, nome: true},
  {texto: 'Brainzen', marcada: false, mencoes: 3, grupo: ['Brain zen']}]});
 // O botão do nome fica escondido enquanto o campo mostra esse nome; aparece marcado quando o editor corrige o nome.
 assert.match(html, /<label class="rm-name-chip"[^>]*hidden><input type="checkbox" data-name-chip value="Arigami" checked>/);
 assert.match(html, /value="Brainzen, Brain zen" >/);
 assert.match(html, /Marcado: o app também busca e troca Brainzen e Brain zen\./);
 // Só o nome: a linha "A transcrição também escreveu" começa escondida.
 assert.match(N.html({nome: 'Arigami', opcoes: [{texto: 'Arigami', marcada: true, nome: true}]}), /<div data-name-chips-box hidden>/);
});

test('Today line never says the app heard a name the transcript did not write', () => {
 const src = fs.readFileSync('plataforma/static/esteira.js', 'utf8').replace(/\r\n/g, '\n'); // checkout do Windows usa CRLF
 const start = src.indexOf('function nameTodo');
 const nameTodo = vm.runInNewContext('(' + src.slice(start, src.indexOf('\n}\n', start) + 2) + ')');
 assert.equal(nameTodo({origem: 'demanda', fonte: 'task', nome: 'Eregummy', ouvido: null}), 'A transcrição não escreveu Eregummy. Confirme o produto antigo.');
 assert.equal(nameTodo({origem: 'demanda', fonte: 'task', nome: 'Eregummy', ouvido: {nome: 'Arigami'}}), 'A task diz Eregummy, mas a transcrição escreveu Arigami. Confirme o produto antigo.');
 assert.equal(nameTodo({origem: 'detectado', nome: 'Arigami'}), 'Confirme o produto antigo. O app ouviu Arigami.');
 assert.equal(nameTodo({origem: 'detectado', nome: ''}), 'Confirme o nome do produto antigo para o app buscar as frases.');
});
