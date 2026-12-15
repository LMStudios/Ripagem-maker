/* Pente fino das telas: abre cada rota do painel e cada etapa do fluxo e coleta o que deu errado.
   Uso: node qa/telas.cjs http://127.0.0.1:PORTA   (a última linha da saída é um JSON com os achados) */
const {chromium} = require('playwright');
const base = (process.argv[2] || 'http://127.0.0.1:8765').replace(/\/$/, '');
const demo = process.argv[3] || '';
const found = [];
const add = (nivel, tela, mensagem) => { if (!found.some(f => f.tela === tela && f.mensagem === mensagem)) found.push({nivel, tela, mensagem}); };

(async () => {
 const browser = await chromium.launch();
 const page = await browser.newPage({viewport: {width: 1280, height: 900}});
 let current = '';
 page.on('pageerror', e => add('ERRO', current, 'erro de JavaScript: ' + e.message));
 page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource/.test(m.text())) add('AVISO', current, 'console: ' + m.text().slice(0, 300)); });
 page.on('response', r => {
  if (!r.url().startsWith(base)) return;
  const path = r.url().slice(base.length);
  if (r.status() >= 500) add('ERRO', current, `HTTP ${r.status()} em ${path}`);
  else if (r.status() === 404) add('ERRO', current, `HTTP 404 em ${path}`);
 });
 page.on('dialog', d => d.dismiss());
 const settle = async () => {
  await page.waitForLoadState('networkidle', {timeout: 8000}).catch(() => {});
  await page.evaluate(() => document.querySelectorAll('dialog.setup-dialog[open]').forEach(d => d.close())).catch(() => {});
 };
 const visit = async (label, url) => {
  current = label;
  try { await page.goto(base + url, {waitUntil: 'domcontentloaded', timeout: 20000}); await settle(); }
  catch (e) { add('ERRO', label, 'não abriu: ' + e.message.split('\n')[0]); }
 };

 // Painel: todas as rotas registradas no app.
 await visit('painel', '/');
 const routes = await page.evaluate(() => typeof routes === 'object' ? Object.keys(routes) : []).catch(() => []);
 if (!routes.length) add('ERRO', 'painel', 'nenhuma rota registrada (window.routes vazio)');
 for (const r of routes) {
  current = '#' + r;
  await page.evaluate(h => { location.hash = h; }, r);
  await settle();
  await page.waitForTimeout(400);
  const empty = await page.evaluate(() => !(document.querySelector('#view')?.innerText || '').trim()).catch(() => true);
  if (empty) add('AVISO', current, 'a tela ficou vazia');
 }
 // Catálogo: abre o diálogo de cada ferramenta.
 current = '#/ferramentas';
 await page.evaluate(() => { location.hash = '/ferramentas'; }); await settle();
 for (const id of await page.$$eval('[data-tool]', l => l.map(b => b.dataset.tool)).catch(() => [])) {
  current = 'ferramenta ' + id;
  try {
   await page.click(`[data-tool="${id}"]`, {timeout: 5000});
   const ok = await page.evaluate(() => document.querySelector('.rm-catalog-dialog')?.open);
   if (!ok) add('ERRO', current, 'o diálogo da ferramenta não abriu');
   await page.evaluate(() => document.querySelector('.rm-catalog-dialog')?.close());
  } catch (e) { add('ERRO', current, 'não deu para abrir: ' + e.message.split('\n')[0]); }
 }

 // Fluxo de troca de potes: sem projeto e, se houver, com o projeto mais recente em cada etapa.
 await visit('fluxo (novo)', '/fatiador?inicio=novo');
 await visit('fluxo (continuar)', '/fatiador?inicio=continuar');
 let projects = [];
 try { projects = (await (await page.request.get(base + '/api/projetos')).json()).projetos || []; } catch (e) { add('AVISO', 'projetos', 'não listou projetos: ' + e.message); }
 const project = projects.find(p => p.pasta === demo) || projects.find(p => p.pasta);
 if (project) {
  for (let step = 1; step <= 7; step++) {
   await visit(`fluxo etapa ${step}`, '/fatiador?' + new URLSearchParams({trabalho: project.pasta, etapa: step}));
   const shown = step < 3 || await page.waitForFunction(() => !!window.SwapUX?.plan, null, {timeout: 15000}).then(() => true, () => false);
   await page.waitForTimeout(800);
   // O roteiro de exemplo tem "Try Oldbrand <today> & save.": se virar uma tag <today>, algum texto entrou no HTML sem esc().
   if (await page.evaluate(() => document.querySelectorAll('today').length).catch(() => 0)) add('ERRO', current, 'texto do roteiro com <...> virou HTML (falta esc())');
   if (step >= 3 && !shown) add('AVISO', current, 'o projeto não carregou o plano de trocas nesta etapa');
  }
 } else add('INFO', 'fluxo', 'sem projeto salvo: as etapas com projeto não foram abertas');
 await browser.close();
 console.log(JSON.stringify(found));
})().catch(e => { console.log(JSON.stringify([{nivel: 'ERRO', tela: 'qa/telas.cjs', mensagem: e.message}])); });
