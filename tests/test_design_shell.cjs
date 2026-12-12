// Ripagem Maker 4: sistema visual e casca de navegação carregados nas duas telas, sem lógica de servidor.
const fs = require('fs'), path = require('path'), assert = require('assert');
const root = path.resolve(__dirname, '..'), read = p => fs.readFileSync(path.join(root, p), 'utf8');

const panel = read('plataforma/static/index.html'), fatiador = read('index.html');
for (const [name, html] of [['painel', panel], ['troca de potes', fatiador]]) {
  const css = [...html.matchAll(/<link rel="stylesheet" href="\/static\/([^"?]+)/g)].map(m => m[1]);
  assert.strictEqual(css[css.length - 1], 'design.css', `design.css precisa ser a última folha de estilo no ${name}`);
  assert.ok(html.includes('/static/shell.js'), `shell.js ausente no ${name}`);
}
// Os testes de layout exigem estes scripts por último.
const last = html => [...html.matchAll(/<script src="\/static\/([^"?]+)/g)].map(m => m[1]).pop();
assert.strictEqual(last(panel), 'ajustes-abas.js');
assert.strictEqual(last(fatiador), 'studio-layout.js');

// A navegação principal tem EXATAMENTE três seções, todas com ícone.
const nav = panel.slice(panel.indexOf('<nav class="nav"'), panel.indexOf('</nav>'));
const anchors = [...nav.matchAll(/<a href="([^"]+)"(?: data-ajuda="([^"]*)")? data-r="([^"]+)">([^<]+)<\/a>/g)];
const links = anchors.map(m => [m[3], m[4]]);
// Cada seção explica, ao passar o mouse, o que tem dentro.
for (const m of anchors) assert.ok((m[2] || '').length > 20, 'seção sem texto de ajuda: ' + m[4]);
assert.deepStrictEqual(links, [['/', 'VSL / Demandas'], ['/ajustes', 'Ajustes'], ['/ferramentas', 'Ferramentas avulsas']]);
assert.ok(!/nav-h/.test(nav), 'sem grupos extras na navegação');
const css = read('plataforma/static/design.css');
for (const [r] of links) assert.ok(css.includes(`.nav a[data-r="${r}"]{--i:`), 'sem ícone: ' + r);

// Nenhum módulo injeta itens na barra lateral.
for (const file of fs.readdirSync(path.join(root, 'plataforma/static')).filter(f => f.endsWith('.js'))) {
  const code = read('plataforma/static/' + file);
  if (file === 'speakers-conferir.js') continue; // Os botões de filtro das falas usam uma barra própria.
  assert.ok(!/querySelector\('\.nav'\)\.append|nav\.append\(|nav\.insertAdjacentHTML/.test(code), 'link injetado na navegação por ' + file);
}

// A casca só navega: não chama rotas de geração, takes ou XML, nem abre modos paralelos de navegação.
const shell = read('plataforma/static/shell.js');
for (const forbidden of ['/fatiador/trocas/', "method: 'POST'", 'method:"POST"', 'fetch(', 'rm-cmd']) assert.ok(!shell.includes(forbidden), 'shell não deve conter: ' + forbidden);

// A esteira fica antes da casca e redefine a tela inicial.
const scripts = [...panel.matchAll(/<script src="\/static\/([^"?]+)/g)].map(m => m[1]);
assert.ok(scripts.indexOf('esteira.js') > scripts.indexOf('ferramentas.js'), 'esteira.js precisa carregar depois de ferramentas.js');
assert.ok(scripts.indexOf('esteira.js') < scripts.indexOf('ajustes-abas.js'));
// Ajuda ao passar o mouse nas duas telas.
assert.ok(scripts.includes('ajuda.js'), 'ajuda.js ausente no painel');
assert.ok(fatiador.includes('/static/ajuda.js'), 'ajuda.js ausente na troca de potes');
console.log('design shell ok');
