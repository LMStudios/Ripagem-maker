/* Conferência final do modo de uso: todas as frases do roteiro com sinal da forma antiga, inclusive as que ficam com o áudio original. */
(() => {
 const U = window.SwapUX, $ = id => document.getElementById(id);
 if (!U || !$('swap-controls')) return;
 const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
 const time = ms => { const s = Math.floor(ms / 1000); return String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0'); };

 const box = document.createElement('section');
 box.id = 'usage-final'; box.className = 'card usage-final'; box.hidden = true;
 box.innerHTML = `<h3>Conferência final do modo de uso</h3>
  <p class="meta">Todas as frases do roteiro com sinal da forma antiga, inclusive as que ficariam com o áudio original. A entrega do XML só libera quando cada uma estiver substituída por uma fala aprovada ou descartada com motivo.</p>
  <p id="usage-final-summary" role="status"></p>
  <div class="links"><button type="button" class="ghost" id="usage-final-refresh">Atualizar conferência</button><button type="button" class="ghost" id="usage-final-report">Gerar relatório do modo de uso</button><span id="usage-final-report-link"></span></div>
  <details id="usage-final-ai"><summary>Varredura extra com Gemini · usa cota</summary>
   <p class="meta">O Gemini lê o roteiro inteiro e aponta frases que as regras não pegam, como "It works while you sleep". Ele só aponta; nada é alterado sem você.</p>
   <label><input type="checkbox" id="usage-final-consent"> Autorizo enviar a transcrição deste trabalho ao Gemini.</label>
   <button type="button" id="usage-final-gemini" disabled>Varrer roteiro com Gemini</button><div id="usage-final-progress" hidden></div><p id="usage-final-gemini-status" class="meta"></p>
  </details>
  <ol id="usage-final-list" class="usage-final-list"></ol>
  <details id="usage-final-done-wrap" hidden><summary id="usage-final-done-title"></summary><ol id="usage-final-done" class="usage-final-list"></ol></details>
  <p id="usage-final-error" class="err" role="alert"></p>`;
 $('swap-controls').append(box);

 let report = null, loading = false, queued = null;
 const pendingStatus = new Set(['sem_fala', 'fora_da_selecao', 'pendente', 'texto_antigo']);

 function item(row) {
  const li = document.createElement('li');
  li.className = 'usage-final-item'; li.dataset.status = row.status;
  li.innerHTML = `<p><b>${time(row.inicio_ms)}</b> · ${esc(row.speaker || '')} · <span class="meta">${esc(row.situacao)}</span></p>
   <blockquote>${esc(row.texto)}</blockquote>
   <p class="meta">${row.motivos.map(esc).join(' · ')}</p>${row.motivo_descarte ? `<p class="meta">Motivo do descarte: ${esc(row.motivo_descarte)}</p>` : ''}<div class="links"></div>`;
  const actions = li.querySelector('.links');
  const add = (label, fn, ghost = true) => { const b = document.createElement('button'); b.type = 'button'; b.textContent = label; if (ghost) b.className = 'ghost'; b.onclick = () => act(b, fn); actions.append(b); };
  if (row.status === 'sem_fala') add('Incluir como fala para adaptar', async () => {
   const result = await U.call('uso-incluir', {id: row.id}); U.acceptPlan(result.plano); show(result.conferencia); focusRow(result.id_fala, 'pendente');
  }, false);
  if (row.id_fala && row.status !== 'descartada') add('Abrir a fala', async () => focusRow(row.id_fala, row.status));
  if (row.status === 'descartada') add('Desfazer descarte', async () => show(await U.call('uso-restaurar', {id: row.id})));
  else add('Descartar com motivo…', async () => {
   const reason = window.prompt('Por que este trecho pode ficar como está? (fica registrado no relatório)\n\n' + row.texto);
   if (!reason) return;
   show(await U.call('uso-descartar', {id: row.id, motivo: reason}));
  });
  return li;
 }
 function focusRow(id, status) {
  const event = new CustomEvent('mentions:focus-speech', {detail: {id_fala: id, status}, cancelable: true});
  document.dispatchEvent(event);
 }
 async function act(button, fn) {
  if (U.busy) return;
  button.disabled = true; $('usage-final-error').textContent = '';
  try { if (await U.flushDraft() === false || U.hasDraft()) throw Error('Aguarde o salvamento das falas.'); await fn(); }
  catch (e) { $('usage-final-error').textContent = e.message; }
  finally { button.disabled = false; }
 }
 function show(data) {
  report = data;
  box.hidden = !data || data.ignorado || data.indisponivel;
  if (box.hidden) return;
  const open = data.itens.filter(r => pendingStatus.has(r.status)), done = data.itens.filter(r => !pendingStatus.has(r.status));
  $('usage-final-summary').textContent = data.itens.length
   ? `${data.itens.length} trecho(s) com sinal de uso da forma antiga · ${open.length ? open.length + ' sem decisão' : 'todos resolvidos'}.`
   : 'Nenhum trecho com sinal de uso da forma antiga na transcrição.';
  $('usage-final-summary').className = open.length ? 'err' : 'rm-ok';
  $('usage-final-list').replaceChildren(...open.map(item));
  $('usage-final-done-wrap').hidden = !done.length;
  $('usage-final-done-title').textContent = `Resolvidos (${done.length})`;
  $('usage-final-done').replaceChildren(...done.map(item));
  const g = data.gemini || {};
  $('usage-final-gemini-status').textContent = g.desatualizado ? 'A varredura anterior ficou desatualizada (a transcrição ou a forma mudou).'
   : g.concluido ? `Varredura concluída · ${g.frases_analisadas || 0} frases lidas por ${g.modelo}.`
   : g.frases_analisadas ? `Varredura parcial · ${g.frases_analisadas} frases lidas. Rode de novo para continuar de onde parou.` : '';
 }
 async function refresh() {
  if (!U.plan || loading) return;
  if (!U.plan.forma?.ativo) { box.hidden = true; return; }
  loading = true;
  try { show(await U.call('uso-estado')); $('usage-final-error').textContent = ''; }
  catch (e) { $('usage-final-error').textContent = e.message; }
  finally { loading = false; }
 }
 function schedule() { clearTimeout(queued); queued = setTimeout(refresh, 500); }
 $('usage-final-refresh').onclick = () => act($('usage-final-refresh'), refresh);
 $('usage-final-report').onclick = () => act($('usage-final-report'), async () => {
  const result = await U.call('uso-relatorio');
  const href = '/files/' + [folder, ...result.arquivo.split('/')].map(encodeURIComponent).join('/');
  $('usage-final-report-link').innerHTML = `<a class="btn" target="_blank" rel="noopener" href="${href}">Abrir relatório</a> <a class="btn ghost" download href="${href}?dl=1">Baixar</a> <span class="meta">${result.pronto ? 'Sem pendências de modo de uso.' : 'Ainda há pendências.'}</span>`;
 });
 $('usage-final-consent').onchange = () => { $('usage-final-gemini').disabled = !$('usage-final-consent').checked; };
 $('usage-final-gemini').onclick = () => act($('usage-final-gemini'), async () => {
  const job = await U.call('uso-gemini', {autoriza_envio: $('usage-final-consent').checked});
  window.RMJob.watch(job, $('usage-final-progress'), {
   onDone: result => { show(result); return '<p>Varredura concluída. Confira os trechos apontados abaixo.</p>'; },
   onError: () => refresh(),
  });
 });
 document.addEventListener('swap:render', schedule);
 document.addEventListener('form:config-saved', schedule);
 window.RipagemConferenciaUso = {refresh, get report() { return report; }};
})();
