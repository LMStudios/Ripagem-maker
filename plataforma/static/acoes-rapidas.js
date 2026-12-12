/* Ações da Troca de potes na paleta Ctrl/⌘ K. Cada ação só clica no mesmo botão que a tela oferece,
   então valem as mesmas regras, confirmações e bloqueios da etapa. */
(() => {
 const C = window.RMCommand, $ = id => document.getElementById(id);
 if (!C?.register || !document.querySelector('.wizard-nav')) return;
 const nav = document.querySelector('.wizard-nav');
 const step = n => nav.querySelector(`[data-flow-step="${n}"]`);
 const open = n => { const b = step(n); if (b && !b.disabled) b.click(); return b && !b.disabled; };
 const later = fn => setTimeout(fn, 250);
 const usable = id => { const b = $(id); return !!b && !b.disabled; };
 const work = () => { try { return folder || ''; } catch (e) { return ''; } };
 C.register(() => {
  const list = [], plan = window.SwapUX?.plan;
  const add = (title, detail, keys, run) => list.push(['Ações desta troca', title, detail, '', 'spark', keys, run]);
  if (work() && plan) {
   const est = window.VoiceStage?.estimate?.();
   if (est && !window.SwapUX.busy) {
    const selected = plan.itens.filter(r => r.aprovado), missing = selected.filter(r => !r.audio?.fit).length;
    if (missing) add('Gerar falas que faltam', est.label, 'gerar falas vozes audio pendentes', () => { open(3); later(() => { $('speech-generate')?.click(); later(() => window.VoiceStage.send()); }); });
   }
   if (plan.itens.some(r => r.aprovado && r.audio?.fit && !r.audio.aprovado)) add('Aprovar todos os áudios', 'Etapa 3.3 · ouvir e aprovar', 'aprovar audios todos', () => { open(3); later(() => { $('speech-listen')?.click(); later(() => usable('swap-approve-all-audio') && $('swap-approve-all-audio').click()); }); });
   if (step(4) && !step(4).disabled) add('Preparar takes', 'Etapa 4 · distribuir os takes dos potes', 'takes preparar potes v2', () => { open(4); later(() => usable('flow-auto-takes') && $('flow-auto-takes').click()); });
   if (step(5) && !step(5).disabled) add('Ver prévia da montagem', 'Etapa 5 · opcional', 'previa video montagem assistir', () => open(5));
   if (step(6) && !step(6).disabled) add('Gerar XML para o Premiere', 'Etapa 6 · entrega', 'xml premiere entrega exportar gerar', () => { open(6); later(() => usable('final-xml') && $('final-xml').click()); });
   if (step(7) && !step(7).disabled) add('Fazer a legenda', 'Etapa 7 · opcional · SRT', 'legenda srt', () => open(7));
   if ($('sl-folder') && !$('sl-folder').hidden) add('Abrir pasta do projeto', work(), 'pasta finder explorer abrir', () => $('sl-folder').click());
   if (window.RMDemo?.active) add('Recomeçar a demonstração', 'Cria uma demonstração nova, do zero', 'demonstracao demo recomecar', () => $('demo-restart')?.click());
  }
  nav.querySelectorAll('[data-flow-step]').forEach(b => {
   if (b.hidden || b.disabled || b.getAttribute('aria-current') === 'step') return;
   list.push(['Etapas', 'Ir para ' + b.textContent.trim(), '', '', 'dot', 'etapa ir ' + b.textContent, () => b.click()]);
  });
  if (!work()) list.push(['Ações desta troca', 'Abrir projeto de demonstração', 'VSL de exemplo já transcrita · sem créditos', '', 'spark', 'demonstracao demo exemplo tutorial', () => window.RMDemo?.open()]);
  return list;
 });
})();
