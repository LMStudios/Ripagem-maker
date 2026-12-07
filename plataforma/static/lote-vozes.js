/* Ferramenta avulsa: gera uma lista de falas em lote (voz existente ou clonada), para ouvir, refazer, selecionar e baixar. */
(() => {
 if (typeof routes === 'undefined' || !window.RMJob) return;
 const R = window.RMJob;
 const KEY = 'ripagem.lote-vozes';
 const media = (rel, name, dl) => '/ferramentas/arquivo/' + (rel + '/' + name).split('/').map(encodeURIComponent).join('/') + (dl ? '?dl=1' : '');
 const css = document.createElement('style');
 css.textContent = `
  .lv-grid{display:grid;grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);gap:16px}
  @media (max-width:900px){.lv-grid{grid-template-columns:1fr}}
  #view textarea.lv-text{width:100%;min-height:280px;font-size:14px;line-height:1.5;resize:vertical}
  .lv-list{list-style:none;margin:8px 0 0;padding:0;display:flex;flex-direction:column;gap:6px}
  .lv-item{display:grid;grid-template-columns:auto 2.5em minmax(0,1fr) auto;gap:10px;align-items:center;border:1px solid var(--line);border-radius:10px;padding:8px 10px}
  .lv-item[data-status=erro]{border-color:var(--err)}
  .lv-item audio{height:34px;max-width:260px}
  .lv-item .lv-n{font-variant-numeric:tabular-nums;color:var(--mute)}
  .lv-item p{margin:0}
  .lv-tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:8px}
  .lv-voice-mode{display:flex;gap:16px;flex-wrap:wrap}`;
 document.head.append(css);

 routes['/ferramenta/lote-vozes'] = async () => {
  const st = await api('/api/ferramentas/lote-vozes/estado');
  let saved = {}; try { saved = JSON.parse(sessionStorage.getItem(KEY) || '{}'); } catch (e) {}
  const view = $('#view');
  view.innerHTML = `<div class="page-h"><div><h1>Gerar áudios em lote</h1><p>Cole uma lista de falas, uma por linha. Cada linha vira um MP3 numerado para você ouvir, refazer, selecionar e baixar.</p></div><a class="btn" href="#/ferramentas">← Ferramentas</a></div>
   <div class="lv-grid">
    <section class="card"><h2>Falas</h2>
     <label class="f" for="lv-text">Uma fala por linha. Para dar nome ao arquivo, comece com [nome], por exemplo: <code>[gancho] Você sabia que…</code></label>
     <textarea id="lv-text" class="lv-text" rows="14" spellcheck="true" placeholder="Primeira fala&#10;Segunda fala&#10;[cta] Clique no botão abaixo"></textarea>
     <p class="small mute" id="lv-count" role="status"></p>
    </section>
    <section class="card"><h2>Voz</h2>
     <div class="row" style="gap:12px;flex-wrap:wrap">
      <label class="f">Serviço<select id="lv-provider"><option value="elevenlabs">ElevenLabs</option><option value="minimax">MiniMax</option></select></label>
      <label class="f">Modelo<select id="lv-model"></select></label>
     </div>
     <p class="small" id="lv-key"></p>
     <fieldset class="rm-form"><legend><b>De onde vem a voz</b></legend>
      <div class="lv-voice-mode"><label class="rm-check"><input type="radio" name="lv-mode" value="id" checked> Usar um ID de voz que já existe</label><label class="rm-check"><input type="radio" name="lv-mode" value="clone"> Clonar automaticamente de uma amostra</label></div>
      <div id="lv-id-box"><label class="f">ID da voz<input id="lv-voice" autocomplete="off" spellcheck="false" placeholder="Ex.: 21m00Tcm4TlvDq8ikWAM"></label></div>
      <div id="lv-clone-box" hidden>
       <label class="f">Amostra da voz (áudio ou vídeo, de preferência só a voz, 30 s a 3 min)<input type="file" id="lv-sample" accept="audio/*,video/*"></label>
       <audio id="lv-sample-preview" controls hidden></audio>
       <p class="rm-note">A amostra é convertida em MP3 e cortada em 3 minutos. MiniMax exige pelo menos 10 s. O clone é criado uma vez e reaproveitado ao refazer falas.</p>
       <label class="rm-check"><input type="checkbox" id="lv-clone-ok"> Tenho autorização da pessoa para clonar esta voz e ouvi a amostra.</label>
       <label class="rm-check"><input type="checkbox" id="lv-clone-del"> Excluir o clone da minha conta ao terminar (refazer depois clona de novo)</label>
      </div>
     </fieldset>
     <label class="rm-check"><input type="checkbox" id="lv-send-ok"> Autorizo enviar as falas ao serviço e consumir créditos.</label>
     <div class="lv-tools"><button class="btn pri" id="lv-go" disabled>Gerar áudios</button><span class="small mute" id="lv-why"></span></div>
     <p class="rm-err" id="lv-err" role="alert"></p>
    </section>
   </div>
   <section class="card" id="lv-out" hidden><h2>Resultado</h2><div id="lv-progress" hidden></div><div id="lv-path"></div>
    <div class="lv-tools"><label class="rm-check"><input type="checkbox" id="lv-all"> Selecionar todos</label><button class="btn ghost sm" id="lv-sel-err">Selecionar os com erro</button>
     <button class="btn sm" id="lv-redo" disabled>Refazer selecionadas</button><button class="btn sm pri" id="lv-zip" disabled>Baixar selecionadas (ZIP)</button><span class="small mute" id="lv-sel" role="status"></span><span id="lv-zip-link"></span></div>
    <ul class="lv-list" id="lv-list"></ul><div id="lv-warn" class="small mute"></div>
   </section>`;

  const text = $('#lv-text'), provider = $('#lv-provider'), model = $('#lv-model'), go = $('#lv-go');
  let session = saved.sessao || '', sample = saved.amostra || '', sampleFile = null, result = null, running = false;
  text.value = saved.texto || '';
  if (saved.provider && st.modelos[saved.provider]) provider.value = saved.provider;
  const selected = () => [...view.querySelectorAll('.lv-pick:checked')].map(b => Number(b.value));
  const lines = () => text.value.split(/\r?\n/).map(l => l.trim()).filter(Boolean);
  const mode = () => view.querySelector('[name=lv-mode]:checked').value;
  const cap = () => model.value === 'eleven_v3' ? st.limites.eleven_v3 : st.limites[provider.value];
  const persist = () => { try { sessionStorage.setItem(KEY, JSON.stringify({texto: text.value, provider: provider.value, model: model.value, voz: $('#lv-voice').value, sessao: session, amostra: sample})); } catch (e) {} };
  function fillModels() {
   const list = st.modelos[provider.value] || [];
   model.innerHTML = list.map(m => `<option>${esc(m)}</option>`).join('');
   if (saved.model && list.includes(saved.model)) model.value = saved.model;
   $('#lv-key').innerHTML = st.chaves[provider.value] ? '<span class="rm-ok">Chave configurada.</span>' : '<span class="rm-err">Chave não configurada.</span> <a href="#/ajustes">Configurar em Ajustes → Integrações</a>';
  }
  function check() {
   const l = lines(), long = l.map((x, i) => x.replace(/^\[[^\]]{1,60}\]\s*/, '').length > cap() ? i + 1 : 0).filter(Boolean);
   $('#lv-count').textContent = l.length ? `${l.length} fala(s) · ${l.join(' ').length} caracteres no total${long.length ? ` · linha(s) ${long.slice(0, 8).join(', ')} acima de ${cap()} caracteres` : ''}` : '';
   $('#lv-count').className = long.length || l.length > st.max_linhas ? 'small rm-err' : 'small mute';
   const why = !l.length ? 'Cole as falas.' : l.length > st.max_linhas ? `Máximo de ${st.max_linhas} falas por vez.` : long.length ? 'Divida as falas longas.'
    : !st.chaves[provider.value] ? 'Configure a chave do serviço.'
    : mode() === 'id' && !/^[A-Za-z0-9_-]{1,256}$/.test($('#lv-voice').value.trim()) ? 'Informe o ID da voz.'
    : mode() === 'clone' && !sampleFile && !sample ? 'Envie a amostra.' : mode() === 'clone' && !$('#lv-clone-ok').checked ? 'Confirme a autorização de clonagem.'
    : !$('#lv-send-ok').checked ? 'Autorize o envio e o consumo de créditos.' : running ? 'Aguarde a geração atual.' : '';
   const has = (result?.itens || []).filter(r => r.arquivo).map(r => r.texto);
   const plain = l.map(x => x.replace(/^\[[^\[\]]{1,60}\]\s*/, '').replace(/\s+/g, ' ').trim());
   const missing = plain.filter(t => !has.includes(t)).length;
   go.textContent = has.length ? (missing ? `Gerar o que falta (${missing})` : 'Tudo gerado') : 'Gerar áudios';
   const why2 = why || (has.length && !missing ? 'Todas as falas já têm áudio. Para gerar de novo, selecione e use “Refazer selecionadas”.' : '');
   $('#lv-why').textContent = why2; go.disabled = !!why2;
   $('#lv-redo').disabled = running || !!why || !selected().length;
   return !why;
  }
  view.querySelectorAll('[name=lv-mode]').forEach(r => r.onchange = () => { $('#lv-id-box').hidden = mode() !== 'id'; $('#lv-clone-box').hidden = mode() !== 'clone'; check(); });
  $('#lv-voice').value = saved.voz || '';
  if (!saved.voz && saved.amostra) { view.querySelector('[name=lv-mode][value=clone]').checked = true; $('#lv-id-box').hidden = true; $('#lv-clone-box').hidden = false; }
  $('#lv-sample').onchange = () => {
   sampleFile = $('#lv-sample').files[0] || null; sample = '';
   const p = $('#lv-sample-preview'); if (p.src) URL.revokeObjectURL(p.src);
   p.hidden = !sampleFile; if (sampleFile) p.src = URL.createObjectURL(sampleFile);
   check();
  };
  provider.onchange = () => { saved.model = ''; fillModels(); check(); persist(); };
  view.addEventListener('input', e => { if (e.target.matches('#lv-text,#lv-voice,#lv-model')) persist(); check(); });
  view.addEventListener('change', check);
  fillModels(); check();

  function renderSel() {
   const s = selected(), files = (result?.itens || []).filter(r => s.includes(r.n) && r.arquivo);
   $('#lv-sel').textContent = s.length ? `${s.length} selecionada(s)` : '';
   $('#lv-zip').disabled = !files.length; check();
  }
  function render(data) {
   result = data; $('#lv-out').hidden = false;
   $('#lv-path').innerHTML = R.pathActions(data.pasta);
   const items = data.itens || [];
   $('#lv-list').replaceChildren(...items.map(r => {
    const li = document.createElement('li'); li.className = 'lv-item'; li.dataset.status = r.status;
    li.innerHTML = `<input type="checkbox" class="lv-pick" value="${r.n}" aria-label="Selecionar fala ${r.n}"><span class="lv-n">${r.n}</span>
     <div><p>${r.nome ? `<b>[${esc(r.nome)}]</b> ` : ''}${esc(r.texto)}</p>${r.erro ? `<p class="small rm-err">${esc(r.erro)}</p>` : r.status === 'nao_gerada' ? '<p class="small mute">Texto alterado: ainda não gerada.</p>' : `<p class="small mute">${esc(r.arquivo)}</p>`}</div>
     <div class="row" style="gap:6px;align-items:center">${r.arquivo ? `<audio controls preload="none" src="${media(data.relativo, r.arquivo)}"></audio><a class="btn ghost sm" download href="${media(data.relativo, r.arquivo, true)}">Baixar</a>` : ''}</div>`;
    return li;
   }));
   $('#lv-warn').innerHTML = (data.avisos || []).map(a => `<p>${esc(a)}</p>`).join('');
   $('#lv-all').checked = false; $('#lv-zip-link').innerHTML = ''; renderSel();
  }
  $('#lv-list').addEventListener('change', renderSel);
  $('#lv-all').onchange = () => { view.querySelectorAll('.lv-pick').forEach(b => b.checked = $('#lv-all').checked); renderSel(); };
  $('#lv-sel-err').onclick = () => { view.querySelectorAll('.lv-pick').forEach(b => b.checked = (result?.itens || []).some(r => r.n === Number(b.value) && r.status !== 'gerada')); renderSel(); };
  $('#lv-zip').onclick = async () => {
   const names = (result?.itens || []).filter(r => selected().includes(r.n) && r.arquivo).map(r => r.arquivo);
   try {
    const z = await post('/api/ferramentas/lote-vozes/zip', {sessao: session, arquivos: names});
    $('#lv-zip-link').innerHTML = `<a class="btn sm" download href="${media(z.relativo, z.arquivo, true)}">Baixar ZIP (${z.quantidade})</a>`;
    $('#lv-zip-link a').click();
   } catch (e) { toast(e.message, true); }
  };

  async function start(only) {
   if (!check() || running) return;
   $('#lv-err').textContent = ''; running = true; check();
   const box = $('#lv-progress'); $('#lv-out').hidden = false; box.hidden = false;
   try {
    if (mode() === 'clone' && sampleFile) {
     box.innerHTML = `<div class="rm-progress"><div class="rm-phase">Enviando a amostra</div><div class="rm-bar"><i style="width:0"></i></div></div>`;
     const up = await window.RMToolUpload('/api/ferramentas/lote-vozes/enviar', sampleFile, session, p => { const i = box.querySelector('i'); if (i) i.style.width = Math.round(p * 100) + '%'; });
     session = up.sessao; sample = up.arquivo; sampleFile = null; persist();
    }
    const body = {sessao: session, texto: text.value, provider: provider.value, model: model.value,
     voz: mode() === 'id' ? $('#lv-voice').value.trim() : '', amostra: mode() === 'clone' ? sample : '',
     autoriza_clonagem: $('#lv-clone-ok').checked, excluir_clone: $('#lv-clone-del').checked, autoriza_envio: $('#lv-send-ok').checked};
    if (only) body.somente = only;
    else if ((result?.itens || []).some(r => r.arquivo)) body.so_faltantes = true;
    const job = await post('/api/ferramentas/lote-vozes/processar', body);
    session = job.sessao; persist();
    R.watch(job, box, {
     onDone: r => { running = false; render(r); return ''; },
     onError: async () => { running = false; await reload(); check(); },
    });
   } catch (e) { $('#lv-err').textContent = e.message; box.hidden = true; running = false; check(); }
  }
  async function reload() {
   if (!session) return;
   try { const r = await api('/api/ferramentas/lote-vozes/resultado?sessao=' + encodeURIComponent(session)); if (r.itens.length) render(r); }
   catch (e) { session = ''; sample = ''; persist(); }
  }
  go.onclick = () => start(null);
  $('#lv-redo').onclick = () => {
   // A lista pode ter mudado depois da geração: localiza cada fala escolhida pelo texto, não pela posição antiga.
   const current = lines().map(l => l.replace(/^\[[^\[\]]{1,60}\]\s*/, '').replace(/\s+/g, ' ').trim());
   const wanted = (result?.itens || []).filter(r => selected().includes(r.n)).map(r => r.texto);
   const valid = [...new Set(wanted.map(t => current.indexOf(t) + 1).filter(n => n > 0))].sort((a, b) => a - b);
   if (!valid.length) { $('#lv-err').textContent = 'As falas selecionadas não estão mais na lista. Gere a lista de novo.'; return; }
   if (valid.length !== wanted.length) toast('Algumas falas selecionadas não estão mais na lista e foram ignoradas.');
   start(valid);
  };
  reload();
 };
})();
