/* Projeto de demonstração: uma VSL de exemplo já transcrita, criada neste computador.
   As falas novas são geradas localmente pelo mesmo fluxo da geração real, sem créditos. */
(() => {
 const $ = id => document.getElementById(id);
 const make = (tag, cls, html = '') => { const n = document.createElement(tag); if (cls) n.className = cls; n.innerHTML = html; return n; };
 const state = {active: false, folder: '', voice: '', opening: false};
 const current = () => { try { return folder || ''; } catch (e) { return ''; } };
 const request = async (url, body) => {
  const r = await fetch(url, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(d.erro || 'Não foi possível preparar a demonstração.');
  return d;
 };

 /* ---------- abrir ou recriar ---------- */
 const dialog = make('dialog', 'graphite-dialog demo-dialog', '<span class="graphite-tag">Projeto de demonstração</span><h2>Preparando a VSL de exemplo</h2><p id="demo-step" role="status">Criando vídeo, transcrição e takes neste computador…</p><progress id="demo-bar" max="100"></progress><p class="meta">Nada é enviado para a internet e nenhum crédito é usado.</p><div class="links"><button type="button" class="ghost" id="demo-close" hidden>Fechar</button></div>');
 function go(pasta) { location.href = '/fatiador?' + new URLSearchParams({trabalho: pasta, guia: '1'}); }
 async function open(restart = false) {
  if (state.opening) return; state.opening = true;
  if (!dialog.isConnected) document.body.append(dialog);
  $('demo-close').hidden = true; $('demo-step').textContent = 'Criando vídeo, transcrição e takes neste computador…'; $('demo-bar').removeAttribute('value');
  if (!dialog.open) dialog.showModal();
  try {
   const d = await request('/api/demonstracao', {recomecar: !!restart});
   if (d.pasta) return go(d.pasta);
   for (;;) {
    await new Promise(r => setTimeout(r, 1200));
    const j = await request('/status/' + d.job);
    if (j.step) $('demo-step').textContent = j.step;
    if (Number.isFinite(j.pct)) $('demo-bar').value = j.pct;
    if (j.status === 'done' && j.folder) return go(j.folder);
    if (j.status === 'error') throw Error(j.step || 'Não foi possível criar a demonstração.');
   }
  } catch (e) {
   $('demo-step').textContent = e.message; $('demo-close').hidden = false; state.opening = false;
  }
 }
 dialog.addEventListener('click', e => { if (e.target.id === 'demo-close') dialog.close(); });
 dialog.addEventListener('cancel', e => { if (state.opening) e.preventDefault(); });

 /* ---------- botão na tela inicial ---------- */
 const entry = document.querySelector('.guide-entry-actions');
 if (entry) {
  const b = make('button', 'ghost', '<b>Projeto de demonstração</b><span>Pratique com uma VSL de exemplo, sem créditos.</span>');
  b.type = 'button'; b.id = 'demo-entry'; b.onclick = () => open(false);
  entry.append(b);
 }

 /* ---------- aviso dentro do projeto ---------- */
 const banner = make('section', 'card demo-banner', '<div><b>Projeto de demonstração</b><p class="meta" id="demo-banner-text"></p></div><div class="links"><button type="button" class="ghost" id="demo-guide">Mostrar o guia</button><button type="button" class="ghost" id="demo-restart">Recomeçar do zero</button></div>');
 banner.hidden = true;
 const guided = $('guided-fatiador');
 if (guided) guided.prepend(banner);
 banner.querySelector('#demo-restart').onclick = () => { if (confirm('Criar uma demonstração nova, do zero? A atual continua salva em Projetos.')) open(true); };
 banner.querySelector('#demo-guide').onclick = () => window.GraphiteGuide?.start();
 async function check() {
  const work = current();
  if (work === state.folder) return;
  state.folder = work;
  let d = {demonstracao: false};
  if (work) { try { d = await request('/api/demonstracao?pasta=' + encodeURIComponent(work)); } catch (e) { d = {demonstracao: false}; } }
  if (work !== current()) return;
  state.active = !!d.demonstracao; state.voice = d.voz || '';
  banner.hidden = !state.active;
  const bannerText = banner.querySelector('#demo-banner-text');
  if (bannerText) bannerText.textContent = state.active
   ? `${d.produto} → ${d.produto_novo}. As falas novas são geradas neste computador, sem créditos${state.voice === 'sintetico' ? ' (este computador não tem voz do sistema: os áudios são sons sintéticos só para praticar)' : ''}. Os takes já estão na pasta do projeto.`
   : '';
  document.body.classList.toggle('demo-on', state.active);
  document.dispatchEvent(new CustomEvent('ripagem:demo', {detail: {...state}}));
 }
 for (const ev of ['ripagem:project-opened', 'swap:render', 'swap:state']) document.addEventListener(ev, check);
 setInterval(check, 2000);

 window.RMDemo = {open, get active() { return state.active; }};
 if (new URLSearchParams(location.search).get('demonstracao') === '1') open(false);
})();
