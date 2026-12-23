/* Barra lateral viva: quantas VSLs esperam você (selo no menu) e o que o app está fazendo agora (rodapé). */
(() => {
 const NEEDS_YOU = new Set(['pendencia', 'revisao', 'erro']);
 const RUNNING = new Set(['transcrevendo', 'baixando', 'preparando', 'processando']);
 const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
 let timer = 0, last = '', heard = 0, heardBusy = 0;
 function draw(items) {
  const live = items.filter(i => !i.arquivada && !i.anterior_de);
  const waiting = live.filter(i => NEEDS_YOU.has(i.status)), errors = waiting.filter(i => i.status === 'erro').length;
  let badge = document.getElementById('nav-badge-demandas');
  const link = document.querySelector('.nav a[data-r="/"]');
  if (!badge && link) { badge = document.createElement('span'); badge.className = 'nav-badge'; badge.id = 'nav-badge-demandas'; badge.hidden = true; link.appendChild(badge); }
  if (badge) {
   badge.hidden = !waiting.length;
   badge.textContent = waiting.length > 9 ? '9+' : String(waiting.length);
   badge.classList.toggle('err', errors > 0);
   badge.setAttribute('aria-label', waiting.length === 1 ? '1 VSL espera você' : `${waiting.length} VSLs esperam você`);
  }
  const running = live.filter(i => RUNNING.has(i.status));
  const box = document.getElementById('side-work');
  if (box) {
   const html = running.length ? `<p class="side-work-h"><span class="side-work-dot" aria-hidden="true"></span>${running.length === 1 ? 'Trabalhando em 1 VSL' : `Trabalhando em ${running.length} VSLs`}</p>`
    + running.slice(0, 3).map(i => `<a class="side-work-item" href="#/vsl?id=${encodeURIComponent(i.id)}"><span>${esc(i.titulo || i.demanda || 'VSL')}</span><small>${esc(i.mensagem || '')}</small><span class="side-work-bar"><i style="width:${Math.max(4, Math.min(100, i.progresso || 0))}%"></i></span></a>`).join('') : '';
   if (html !== last) { box.innerHTML = html; last = html; }
   box.hidden = !running.length;
  }
  return running.length;
 }
 async function tick() {
  clearTimeout(timer);
  let busy = 0;
  // A tela inicial já consulta a mesma lista: enquanto ela estiver aberta, a barra só aproveita a resposta.
  if (Date.now() - heard < (heardBusy ? 6000 : 17000)) busy = heardBusy;
  else if (!document.hidden) {
   try { const r = await fetch('/api/esteira'); if (r.ok) busy = draw((await r.json()).itens || []); } catch { /* mantém o último estado se o servidor piscar */ }
  }
  timer = setTimeout(tick, busy ? 4000 : 15000);
 }
 window.addEventListener('rm-esteira', e => { heard = Date.now(); heardBusy = draw(e.detail || []); });
 document.addEventListener('visibilitychange', () => { if (!document.hidden) tick(); });
 if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', tick); else tick();
})();
