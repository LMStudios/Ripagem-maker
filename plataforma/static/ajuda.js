/* Ajuda ao passar o mouse: qualquer elemento com data-ajuda (ou title) mostra um balão legível
   explicando o que ele faz ou o que precisa ser feito. Também aparece no foco do teclado.
   Usado no painel e no estúdio. Não cria botões: só explica os que já existem. */
(() => {
 if (window.rmAjuda) return;
 const style = document.createElement('style');
 style.textContent = '.rm-tip{position:fixed;z-index:10000;max-width:min(340px,calc(100vw - 16px));padding:9px 12px;border-radius:10px;background:#262a35;color:#f2f3f7;border:1px solid #3a3f4d;box-shadow:0 10px 30px rgba(0,0,0,.45);font:500 13px/1.45 Inter,-apple-system,"Segoe UI",Roboto,sans-serif;pointer-events:none;white-space:normal;text-align:left}.rm-tip[hidden]{display:none}';
 document.head.append(style);
 const tip = document.createElement('div');
 tip.className = 'rm-tip';
 tip.id = 'rm-tip';
 tip.setAttribute('role', 'tooltip');
 tip.hidden = true;
 let current = null, timer = null;
 const mount = () => { if (!tip.isConnected) document.body.append(tip); };
 const target = node => node instanceof Element ? node.closest('[data-ajuda],[title]:not(svg *):not(iframe)') : null;

 function place(el) {
  const r = el.getBoundingClientRect(), gap = 8;
  tip.style.left = '0px'; tip.style.top = '0px';
  const w = tip.offsetWidth, h = tip.offsetHeight;
  let top = r.bottom + gap;
  if (top + h > innerHeight - 8 && r.top - gap - h > 8) top = r.top - gap - h;
  const left = Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2));
  tip.style.left = left + 'px';
  tip.style.top = Math.max(8, top) + 'px';
 }
 function show(el) {
  const text = (el.dataset.ajuda || el.getAttribute('title') || '').trim();
  if (!text) return;
  mount();
  if (el.hasAttribute('title')) { el.dataset.rmTitle = el.getAttribute('title'); el.removeAttribute('title'); }
  if (el.hasAttribute('aria-describedby') && !el.dataset.rmDescribed) el.dataset.rmDescribed = el.getAttribute('aria-describedby');
  el.setAttribute('aria-describedby', ((el.dataset.rmDescribed || '') + ' rm-tip').trim());
  tip.textContent = text;
  tip.hidden = false;
  place(el);
  current = el;
 }
 function hide() {
  clearTimeout(timer);
  if (current) {
   if (current.dataset.rmTitle !== undefined) { current.setAttribute('title', current.dataset.rmTitle); delete current.dataset.rmTitle; }
   if (current.dataset.rmDescribed) { current.setAttribute('aria-describedby', current.dataset.rmDescribed); delete current.dataset.rmDescribed; }
   else current.removeAttribute('aria-describedby');
  }
  tip.hidden = true;
  current = null;
 }
 document.addEventListener('mouseover', e => {
  const el = target(e.target);
  if (el === current) return;
  hide();
  if (el) timer = setTimeout(() => show(el), 250);
 });
 document.addEventListener('mouseout', e => {
  const el = target(e.target);
  if (el && el === current && !el.contains(e.relatedTarget)) hide();
  else if (!current) clearTimeout(timer);
 });
 document.addEventListener('focusin', e => { const el = target(e.target); if (el && el === e.target) { hide(); show(el); } });
 document.addEventListener('focusout', () => hide());
 document.addEventListener('keydown', e => { if (e.key === 'Escape' && current) hide(); });
 // Telas que se redesenham (andamento ao vivo) trocam o elemento sob o mouse: o balão acompanha o novo.
 let mouse = null;
 document.addEventListener('mousemove', e => { mouse = [e.clientX, e.clientY]; }, {passive: true});
 setInterval(() => {
  if (!current || current.isConnected) return;
  hide();
  const el = mouse && target(document.elementFromPoint(mouse[0], mouse[1]));
  if (el) show(el);
 }, 400);
 addEventListener('scroll', hide, true);
 addEventListener('hashchange', hide);
 window.rmAjuda = {hide};
})();
