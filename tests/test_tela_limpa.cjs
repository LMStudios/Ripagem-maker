// Tela limpa: poucas opções visíveis e nenhuma função perdida.
const fs = require('fs'), path = require('path'), assert = require('assert'), vm = require('vm');
const root = path.resolve(__dirname, '..'), read = p => fs.readFileSync(path.join(root, p), 'utf8');

// Ferramentas avulsas saem da barra nas telas principais, mas continuam acessíveis em Ajustes.
function nav(hash, stored) {
  const link = {style: {display: ''}, textContent: 'Ferramentas avulsas', setAttribute() {}, dataset: {r: '/ferramentas'}};
  const listeners = {};
  const navEl = {querySelector: s => s.includes('/ferramentas') ? link : null, querySelectorAll: () => [link]};
  const side = {querySelector: s => s === '.nav' ? navEl : {after() {}}, firstChild: {after() {}}};
  const doc = {documentElement: {classList: {contains: () => false, add() {}, toggle() {}}},
    querySelector: s => s === '.side' ? side : null, createElement: () => ({append() {}, setAttribute() {}, classList: {}})};
  const win = {addEventListener: (n, f) => { listeners[n] = f; }};
  const store = {getItem: k => k === 'rm.ferramentas' ? stored : null, setItem() {}};
  vm.runInNewContext(read('plataforma/static/shell.js'), {document: doc, window: win, localStorage: store, location: {hash}});
  return link.style.display;
}
assert.strictEqual(nav('#/', null), 'none');
assert.strictEqual(nav('#/vsl?id=x', null), 'none');
assert.strictEqual(nav('#/ajustes', null), 'none');
assert.strictEqual(nav('#/ferramentas', null), '', 'aparece quando a pessoa está nas ferramentas');
assert.strictEqual(nav('#/nomes', null), '');
assert.strictEqual(nav('#/', '1'), '', 'aparece se a pessoa escolheu mostrar');

const esteira = read('plataforma/static/esteira.js');
const more = esteira.slice(esteira.indexOf('function moreTools'), esteira.indexOf("routes['/vsl']"));
assert.ok(!more.includes('Ferramentas avulsas'), 'Mais ferramentas da VSL não repete as ferramentas avulsas');
assert.ok(/href="#\/ferramentas"/.test(esteira) && esteira.includes('rm-tools-side'), 'Ajustes leva às ferramentas avulsas');
// Idioma e limites ficam recolhidos no cartão de automação.
assert.ok(/<details class="rm-auto-block rm-auto-more"><summary>Idioma e limites/.test(esteira));

// Ajustes em três abas; Essencial abre primeiro e tem o que se configura uma vez.
const abas = read('plataforma/static/ajustes-abas.js');
const groups = [...abas.matchAll(/\['(\w+)', '[^']+', (\/[^\n]+\/i)\]/g)].map(m => [m[1], eval(m[2])]);
assert.deepStrictEqual(groups.map(g => g[0]), ['essencial', 'avancado', 'versao']);
const tab = t => (groups.find(([, re]) => re.test(t)) || ['avancado'])[0];
for (const t of ['Automação e demandas', 'Integrações e APIs', 'Transcrição · AssemblyAI', 'Pasta principal dos arquivos'])
  assert.strictEqual(tab(t), 'essencial', t);
for (const t of ['Margem dos takes', 'Transcrição local com a placa de vídeo', 'Limpeza segura de materiais', 'Experiência e equipe', 'Aparência'])
  assert.strictEqual(tab(t), 'avancado', t);
assert.ok(abas.includes("return 'essencial'"), 'aba antiga lembrada cai em Essencial');
console.log('tela limpa ok');

// Modo de uso na tela da VSL: o sinal aparece no trecho e há campo para justificar.
assert.ok(esteira.includes('data-review-reason') && esteira.includes('justificativas:'), 'modo de uso sem campo de justificativa');
assert.ok(/function showUsageIssue/.test(esteira) && /Trecho \(\\d\+\) de/.test(esteira), 'erro do servidor não abre o trecho certo');
console.log('modo de uso justificável ok');
