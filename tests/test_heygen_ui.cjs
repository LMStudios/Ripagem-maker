// Avatar HeyGen na interface: scripts carregados nas duas telas, rotas que existem no servidor, consentimento e
// créditos sempre enviados, casca sem chamadas de geração e nenhuma ferramenta de inverter imagem.
const fs = require('fs'), path = require('path'), assert = require('assert');
const root = path.resolve(__dirname, '..'), read = p => fs.readFileSync(path.join(root, p), 'utf8');
const scripts = html => [...html.matchAll(/<script src="\/static\/([^"?]+)/g)].map(m => m[1]);

// Painel: heygen.js antes de ajustes-abas.js, que continua sendo o último.
const panel = scripts(read('plataforma/static/index.html'));
assert.ok(panel.includes('heygen.js'), 'heygen.js ausente no painel');
assert.strictEqual(panel[panel.length - 1], 'ajustes-abas.js', 'ajustes-abas.js precisa continuar por último no painel');
assert.ok(panel.indexOf('heygen.js') > panel.indexOf('tarefas-ui.js') && panel.indexOf('heygen.js') > panel.indexOf('app.js'), 'heygen.js precisa de RMJob e do roteador');
assert.ok(panel.indexOf('heygen.js') > panel.indexOf('ajustes.js'), 'heygen.js depois de ajustes.js');

// Troca de potes: painel do avatar junto do b-roll, antes do layout de estúdio (que organiza as abas).
const fatiador = scripts(read('index.html'));
for (const name of ['heygen.js', 'avatar-heygen.js']) {
  assert.ok(fatiador.includes(name), name + ' ausente na troca de potes');
  assert.ok(fatiador.indexOf(name) > fatiador.indexOf('broll.js'), name + ' depois de broll.js');
  assert.ok(fatiador.indexOf(name) < fatiador.indexOf('studio-layout.js'), name + ' antes de studio-layout.js');
}
assert.ok(fatiador.indexOf('heygen.js') < fatiador.indexOf('avatar-heygen.js'), 'o cartão da conta vem antes do painel');

// Casca: atalho para a ferramenta, sem POST e sem rotas de trocas.
const shell = read('plataforma/static/shell.js');
assert.ok(shell.includes("['Ir para', 'Avatar HeyGen', 'Foto + áudio → vídeo com lip-sync', '/#/ferramenta/heygen', 'tools', 'heygen avatar video lipsync']"));
for (const forbidden of ['/fatiador/trocas/', "method: 'POST'", 'method:"POST"', '/api/ferramentas/heygen']) assert.ok(!shell.includes(forbidden), 'shell não deve alterar dados: ' + forbidden);

// Catálogo de ferramentas.
const tools = read('plataforma/static/ferramentas.js');
assert.match(tools, /\['heygen', 'Avatar HeyGen', '[^']+', 'avatar'\]/);
assert.match(tools, /\n  avatar: '<[^']+'/);
assert.ok(read('plataforma/ferramentas_api.py').includes("'id': 'heygen'"), 'catálogo do servidor sem heygen');

// Ferramenta avulsa: só rotas que o servidor atende, consentimento e créditos explícitos.
const heygen = read('plataforma/static/heygen.js'), backend = read('plataforma/ferramentas_api.py');
assert.ok(heygen.includes("routes['/ferramenta/heygen']"));
const used = new Set([...heygen.matchAll(/BASE \+ '([a-z]+)/g)].map(m => m[1]));
for (const action of ['conta', 'conectar', 'sair', 'diagnostico', 'motores', 'upload', 'estimar', 'gerar', 'retomar', 'estado']) {
  assert.ok(used.has(action), 'heygen.js não usa ' + action);
  assert.ok(backend.includes(`action == '${action}'`), 'rota inexistente no servidor: ' + action);
}
assert.match(heygen, /autoriza_imagem: q\('hg-termo'\)\.checked === true/);
assert.match(heygen, /autoriza_creditos: estimate\.creditos/);
assert.ok(heygen.includes("upload?tipo=' + kind") && heygen.includes('X-Sessao') && heygen.includes('X-Filename'));
assert.ok(heygen.includes('window.RMHeygen = {accountCard'), 'cartão da conta exportado para Ajustes e para o projeto');

// Ajustes → Integrações: cartão próprio da conta HeyGen (não é chave de API).
const settings = read('plataforma/static/ajustes.js');
assert.ok(settings.includes('window.RMHeygen.accountCard('));
assert.ok(!/\['heygen',/.test(settings), 'HeyGen não entra na lista de chaves de API');
assert.match('Conta HeyGen · Avatar', /Integraç|API|chave|Equipe|Conta|login/i, 'o título precisa cair na aba Integrações');

// Etapa do projeto: só ações do avatar que o servidor conhece, créditos autorizados e textos escapados.
const panelJs = read('plataforma/static/avatar-heygen.js'), trocas = read('plataforma/trocas_api.py');
const actions = new Set([...panelJs.matchAll(/post\('(avatar-[a-z]+)'/g)].map(m => m[1]));
assert.deepStrictEqual([...actions].sort(), ['avatar-aprovar', 'avatar-autorizar', 'avatar-descartar', 'avatar-estado', 'avatar-gerar', 'avatar-marcar', 'avatar-quadros', 'avatar-refazer', 'avatar-retomar']);
for (const action of actions) assert.ok(trocas.includes(`action=='${action}'`), 'ação inexistente no servidor: ' + action);
assert.match(panelJs, /autoriza_creditos: total/);
assert.match(panelJs, /const selected = \(\) => \{ const shown = new Set\(visible\(\)\.slice\(0, limit\)/, 'só cobra falas visíveis (filtro + limite)');
assert.match(panelJs, /t\.id === 'av-resolucao'/, 'custo acompanha a resolução');
assert.match(heygen, /resolucao: q\('hg-resolucao'\)\.value \|\| '1080p'\}/, 'estimativa avulsa usa a resolução');
assert.match(panelJs, /assinatura: l\?\.assinatura/);
assert.ok(!/innerHTML[^;]*\$\{l\.texto\}/.test(panelJs), 'texto da fala sem escape');
assert.ok(panelJs.includes('esc(l.texto)') && panelJs.includes('esc(data.termo)'));

// Recurso deliberadamente fora: nada de inverter ou esconder o rosto da pessoa.
for (const [name, src] of [['heygen.js', heygen], ['avatar-heygen.js', panelJs]]) assert.ok(!/invert|inverter|olhos|espelhar/i.test(src), name + ' não pode ter inversão de imagem');
console.log('heygen ui ok');
