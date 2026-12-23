// Cena parecida na interface: script carregado, ações que existem no servidor, preço vindo do servidor,
// envio e geração sempre com autorização, aprovação só pelo editor e chave paga separada nos Ajustes.
const fs = require('fs'), path = require('path'), assert = require('assert');
const root = path.resolve(__dirname, '..'), read = p => fs.readFileSync(path.join(root, p), 'utf8');
const scripts = html => [...html.matchAll(/<script src="\/static\/([^"?]+)/g)].map(m => m[1]);

const list = scripts(read('index.html')), at = list.indexOf('cena-parecida.js');
assert.ok(at > 0, 'cena-parecida.js ausente na troca de potes');
for (const name of ['tarefas-ui.js', 'deteccao-visual.js', 'conferencia-visual.js']) assert.ok(list.indexOf(name) >= 0 && list.indexOf(name) < at, name + ' vem antes de cena-parecida.js');

const ui = read('plataforma/static/cena-parecida.js'), server = read('plataforma/trocas_api.py');
const used = new Set([...ui.matchAll(/call\('(cena-[a-z]+)'/g)].map(m => m[1]));
for (const action of ['cena-estado', 'cena-quadros', 'cena-ler', 'cena-salvar', 'cena-imagem', 'cena-escolher', 'cena-video', 'cena-buscar', 'cena-aprovar', 'cena-descartar', 'cena-guardar'])
  assert.ok(used.has(action), 'a tela não usa ' + action);
for (const action of used) assert.ok(server.includes(`'${action}'`), 'ação inexistente no servidor: ' + action);

// O valor autorizado é sempre o que o servidor informou e o botão mostrou; a tela não tem preço próprio.
for (const m of ui.matchAll(/autoriza_centavos: (\w+)/g)) assert.strictEqual(m[1], 'cents');
assert.strictEqual([...ui.matchAll(/autoriza_centavos/g)].length, 2, 'só imagem e vídeo pedem valor');
assert.match(ui, /cents = state\.centavos\.imagem;/);
assert.match(ui, /cents = state\.centavos\.video\[s\]/);
assert.match(ui, /usd\(cost\)/);
assert.match(ui, /autoriza_envio: sendOk/);
assert.ok(!/sendOk = true/.test(ui), 'a autorização de envio nunca vem marcada por conta própria');

// Aprovar só acontece no clique, com a assinatura do vídeo que está na tela.
assert.strictEqual([...ui.matchAll(/cena-aprovar/g)].length, 1);
assert.match(ui, /id === 'cena-approve'\) act\(async \(\) => \{ await saveTexts\(\); state = await call\('cena-aprovar', \{assinatura: state\.video\.assinatura\}\)/);

// A limpeza de uma janela fechada não pode apagar a que já reabriu, e nenhum redesenho perde texto digitado.
assert.match(ui, /addEventListener\('close', \(\) => \{\s+if \(dialog\.open\) return;/);
assert.match(ui, /chosenFrame = Number\(value\); await saveTexts\(\); render\(\)/);

// Textos que vêm da leitura, do projeto ou do usuário entram escapados.
for (const field of ['state.resumo', 'state.termo', 'state.imagem_erro', 'state.ajuste_imagem', 'state.ajuste_video', 'state.prompt_imagem', 'state.prompt_video', 'video.erro', 'video.url'])
  assert.ok(ui.includes(`\${esc(${field})}`), field + ' precisa passar por esc()');
for (const m of ui.matchAll(/\$\{((?:state|video|item|i)\.(?:resumo|termo|url|rotulo|valor|erro))\}/g)) assert.fail('texto sem escape: ' + m[1]);

// Botão no cartão e na comparação; a cena não pode ser trocada como se fosse take do acervo.
const card = read('plataforma/static/deteccao-visual.js'), side = read('plataforma/static/conferencia-visual.js');
assert.ok(card.includes('data-op-scene') && card.includes('visual:cena-parecida') && ui.includes("'visual:cena-parecida'"));
assert.ok(side.includes('ov-side-scene') && /ov-side-swap'\)\.disabled = !window\.VisualUX \|\| !!t\.cena/.test(side));
for (const status of ['aprovada', 'conferir', 'gerando', 'imagem', 'iniciada']) {
  assert.ok(new RegExp(`SCENE=\\{[^}]*${status}:`).test(card), 'situação sem texto no cartão: ' + status);
  assert.ok(read('plataforma/cenas.py').includes(`'${status}'`), 'situação inexistente no servidor: ' + status);
}

// Chave paga separada da chave gratuita do modo de uso.
const settings = read('plataforma/static/ajustes.js');
assert.ok(settings.includes("'gemini_midia'") && read('plataforma/credenciais.py').includes("'gemini_midia'"));
assert.match(settings, /Não tem faixa gratuita/);
console.log('cena parecida: interface ok');
