/* Prévia e Legendas desativadas no fluxo guiado: Takes segue direto para a Entrega (XML).
   IDs internos do fluxo: 5 = Prévia, 7 = Legendas, 6 = Entrega. Para reativar, esvazie DESATIVADAS. */
(() => {
 const DESATIVADAS = {5: 'Prévia', 7: 'Legendas'};
 const $ = id => document.getElementById(id), nav = document.querySelector('.wizard-nav');
 if (!nav || !Object.keys(DESATIVADAS).length) return;
 const button = n => nav.querySelector(`[data-flow-step="${n}"]`), delivery = button(6);
 if (!delivery) return;
 window.RipagemEtapasDesativadas = Object.keys(DESATIVADAS).map(Number);

 // Numeração contínua das etapas visíveis.
 const visible = [...nav.querySelectorAll('[data-flow-step]')].filter(b => !DESATIVADAS[b.dataset.flowStep]);
 for (const n of Object.keys(DESATIVADAS)) { const b = button(n); if (b) { b.hidden = true; b.disabled = true; b.dataset.desativada = 'true'; b.style.setProperty('display', 'none', 'important'); } }
 visible.forEach((b, i) => {
  const name = b.textContent.replace(/^\s*\d+\.\s*/, '');
  b.textContent = `${i + 1}. ${name}`; b.setAttribute('aria-label', `Etapa ${i + 1} · ${name}`);
 });
 const total = visible.length;
 const retitle = () => {
  for (const h of document.querySelectorAll('#guided-fatiador h2, .flow-panel h2')) {
   h.textContent = h.textContent.replace(/^Etapa (\d+) de \d+/, (all, n) => {
    const index = visible.findIndex(b => Number(b.dataset.flowStep) === Number(n));
    return /Entrega/i.test(h.textContent) ? `Etapa ${total} de ${total}` : `Etapa ${index >= 0 ? index + 1 : n} de ${total}`;
   });
  }
 };
 retitle();

 // Cliques do usuário na Prévia ou nas Legendas levam à Entrega. Chamadas internas para as Legendas
 // (ex.: pendência da ripagem automática) continuam funcionando.
 nav.addEventListener('click', e => {
  const b = e.target.closest('[data-flow-step]');
  if (!b || !DESATIVADAS[b.dataset.flowStep]) return;
  if (b.dataset.flowStep === '7' && !e.isTrusted) { b.disabled = false; setTimeout(() => { b.disabled = true; }); return; }
  e.preventDefault(); e.stopImmediatePropagation(); delivery.click();
 }, true);

 // Takes → Entrega, sem passar pela prévia.
 const toPreview = $('flow-to-preview');
 if (toPreview) { toPreview.textContent = 'Ir para a entrega →'; toPreview.onclick = () => delivery.click(); }
 const reviewDelivery = $('flow-review-delivery');
 if (reviewDelivery) reviewDelivery.hidden = true;

 // A trilha ficava na etapa de Legendas: passa para a Entrega, antes do XML.
 const music = $('editorial-music'), slot = $('wizard-slot-4');
 if (music && slot) slot.prepend(music);
 const previous = wizardStep;
 wizardStep = n => previous(n === 5 ? 4 : n);

 // Atalhos opcionais para a prévia.
 try { localStorage.setItem('ripagem.flow.preview', '0'); } catch (e) {}
 document.querySelectorAll('.guide-preview-setting').forEach(a => { a.hidden = true; });
 [...document.querySelectorAll('#wizard-slot-4 button')].filter(b => /prévia/i.test(b.textContent) && b.id !== 'final-xml').forEach(b => b.style.setProperty('display', 'none', 'important'));

 // Entrega completa com legenda fica fora do fluxo enquanto as Legendas estão desativadas.
 const withCaption = document.querySelector('.final-delivery')?.closest('details');
 if (withCaption) withCaption.hidden = true;
 const skipCaption = [...document.querySelectorAll('#wizard-slot-5 > button')].find(b => /Pular legenda/.test(b.textContent));
 if (skipCaption) skipCaption.hidden = true;
})();
