// Regressão visual: fotografa as telas principais em dois tamanhos e, se houver um projeto
// sintético (projeto_sintetico.py), as etapas da troca de potes com ele aberto.
// Uso: RIPAGEM_URL=http://127.0.0.1:8790 node tests/visual/capturar.cjs <pasta-saida>
// Compare duas execuções com: python3 tests/visual/comparar.py <antes> <depois>
const { chromium } = require('playwright');
const out = process.argv[2];
const base = process.env.RIPAGEM_URL || 'http://127.0.0.1:8790';
const pages = [
  ['painel', '/#/'], ['projetos', '/#/projetos'], ['demanda', '/#/demanda'], ['ferramentas', '/#/ferramentas'],
  ['nomes', '/#/nomes'], ['validacao', '/#/validacao'], ['ajustes', '/#/ajustes'], ['studio', '/#/studio'],
  ['fatiador', '/fatiador'], ['fatiador-novo', '/fatiador?inicio=novo'],
];
(async () => {
  const browser = await chromium.launch();
  const errors = [];
  for (const [w, h] of [[1400, 900], [760, 900]]) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1, reducedMotion: 'reduce' });
    const page = await ctx.newPage();
    page.on('pageerror', e => errors.push(`${page.url()} ${e.message}`));
    page.on('console', m => { if (m.type() === 'error') errors.push(`${page.url()} console: ${m.text()}`); });
    for (const [name, path] of pages) {
      await page.goto(base + path, { waitUntil: 'networkidle' });
      await page.waitForTimeout(700);
      await page.addStyleTag({ content: '*{caret-color:transparent!important;animation:none!important;transition:none!important}' });
      await page.screenshot({ path: `${out}/${name}-${w}.png`, fullPage: true });
    }
    await ctx.close();
  }
  await project(browser, errors);
  await browser.close();
  console.log(errors.length ? errors.join('\n') : 'sem erros no console');
})();

// Reabre o projeto sintético mais recente e fotografa cada etapa do fluxo guiado.
async function project(browser, errors) {
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 900 }, deviceScaleFactor: 1, reducedMotion: 'reduce' });
  const page = await ctx.newPage();
  page.on('pageerror', e => errors.push('projeto ' + e.message));
  await page.goto(base + '/fatiador?inicio=continuar', { waitUntil: 'networkidle' });
  const options = await page.$$eval('#saved-work option', o => o.map(x => x.value).filter(v => v.includes('Glucovita')));
  if (!options.length) { console.log('sem projeto sintético: rode tests/visual/projeto_sintetico.py'); await ctx.close(); return; }
  await page.selectOption('#saved-work', options.pop()); await page.click('#reopen'); await page.waitForTimeout(2500);
  for (let i = 1; i <= 7; i++) {
    const steps = await page.$$('nav.wizard-nav button');
    if (steps[i - 1]) { await steps[i - 1].click({ force: true }).catch(() => {}); await page.waitForTimeout(1500); }
    await page.addStyleTag({ content: '*{caret-color:transparent!important;animation:none!important;transition:none!important}' });
    await page.screenshot({ path: `${out}/projeto-etapa${i}.png`, fullPage: true });
  }
  await ctx.close();
}
