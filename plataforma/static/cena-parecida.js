/* Cena parecida: recria a tomada do produto antigo com o produto novo. Três passos: quadro, imagem, vídeo.
   Imagem e vídeo são pagos: o valor está no botão e vai junto do pedido. Nada é aprovado sozinho. */
(() => {
  const D = window.OldProductUX, R = window.RMJob;
  if (!D || !R) return;
  const esc = R.esc;
  const call = (action, body = {}) => R.call('/fatiador/trocas/' + action, {folder: D.scope || window.folder, id: current, ...body});
  const usd = cents => 'US$ ' + (cents / 100).toFixed(2).replace('.', ',');
  const seconds = value => Number(value).toLocaleString('pt-BR', {maximumFractionDigits: 1});

  const style = document.createElement('style');
  style.textContent = `
  #cena{width:min(960px,96vw);max-width:96vw;max-height:92vh;padding:0;overflow:auto}
  #cena .ce-body{padding:20px;display:flex;flex-direction:column;gap:18px}
  #cena .ce-top{display:flex;gap:12px;align-items:flex-start;justify-content:space-between}
  #cena .ce-top button{flex:none;white-space:nowrap}
  #cena h3,#cena h4,#cena p{margin:0}
  #cena-notices,#cena-steps{display:flex;flex-direction:column;gap:18px}
  #cena-notices:empty,#cena-error:empty,#cena-spent:empty,#cena-progress[hidden]{display:none}
  #cena .ce-step{display:flex;flex-direction:column;gap:10px;border-top:1px solid var(--line);padding-top:16px}
  #cena .ce-row{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
  #cena .ce-pick{display:flex;flex-wrap:wrap;gap:8px}
  #cena .ce-pick button{padding:0;border:2px solid var(--line);border-radius:10px;background:none;overflow:hidden;min-height:0;line-height:0}
  #cena .ce-pick button[aria-pressed=true]{border-color:var(--acc)}
  #cena .ce-pick img,#cena .ce-pick video{height:104px;width:auto;max-width:190px;object-fit:contain;display:block;background:#0002;pointer-events:none}
  #cena .ce-images{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-start}
  #cena .ce-images figure{margin:0;display:flex;flex-direction:column;gap:6px}
  #cena .ce-images img{height:min(44vh,340px);max-width:min(420px,84vw);width:auto;object-fit:contain;border-radius:8px}
  #cena .ce-images button span{display:block;line-height:1.4;padding:8px 10px;color:var(--ink);font-weight:600}
  #cena .ce-pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:12px}
  #cena .ce-pair figure{margin:0;display:flex;flex-direction:column;gap:6px}
  #cena .ce-pair img,#cena .ce-pair video{width:100%;max-height:46vh;object-fit:contain;background:#000;border-radius:10px}
  #cena .ce-check{display:flex;flex-direction:row;gap:8px;align-items:flex-start;line-height:1.45;color:inherit}
  #cena .ce-check input{margin:3px 0 0;flex:0 0 16px;width:16px;min-width:0;height:16px;min-height:0;padding:0}
  #cena .ce-check>span{flex:1 1 auto;min-width:0}
  #cena textarea{width:100%;min-height:64px;resize:vertical}
  #cena details textarea{min-height:150px}
  #cena fieldset{border:0;padding:0;margin:0;display:flex;flex-direction:column;gap:6px}
  #cena legend{padding:0;margin-bottom:4px}`;
  document.head.append(style);

  const dialog = document.createElement('dialog');
  dialog.id = 'cena';
  dialog.setAttribute('aria-labelledby', 'cena-title');
  dialog.innerHTML = `<div class="ce-body"><div class="ce-top"><div><h3 id="cena-title">Cena parecida com o produto novo</h3><p class="meta" id="cena-when"></p></div><button class="ghost" id="cena-close">Fechar</button></div>
   <div id="cena-notices"></div><p class="err" id="cena-error" role="alert"></p><div id="cena-progress" hidden></div><div id="cena-steps"></div><p class="meta" id="cena-spent"></p></div>`;
  document.body.append(dialog);
  const $ = id => document.getElementById(id);

  let current = null, state = null, quadros = null, watching = null, chosenFrame = null, sendOk = false, length = null;
  const fail = error => { $('cena-error').textContent = error?.message || String(error || ''); if (error) $('cena-error').scrollIntoView({block: 'nearest'}); };
  const busy = () => !!watching;
  const clock = ms => D.clock(ms);

  const picks = (name, items, selected, media) => `<div class="ce-pick" role="group" aria-label="${esc(name)}">${items.map(item =>
    `<button type="button" data-pick="${esc(name)}" data-value="${esc(item.valor)}" aria-pressed="${String(item.valor) === String(selected)}" aria-label="${esc(item.rotulo)}" title="${esc(item.rotulo)}">${media(item)}</button>`).join('')}</div>`;

  function stepFrame() {
    const frame = chosenFrame ?? state.quadro_ms ?? quadros?.[2]?.ms;
    const frames = quadros ? picks('Quadro', quadros.map(q => ({valor: q.ms, rotulo: 'Quadro em ' + clock(q.ms), url: q.url})), frame, i => `<img src="${esc(i.url)}" alt="">`) : '<p class="meta">Abrindo os quadros…</p>';
    const products = state.produtos.length ? picks('Produto', state.produtos.map(p => ({valor: p.id, rotulo: p.nome, url: p.url, tipo: p.tipo})), state.produto,
      i => i.tipo === 'imagem' ? `<img src="${esc(i.url)}" loading="lazy" alt="">` : `<video src="${esc(i.url)}" preload="metadata" muted playsinline></video>`) : '<p class="meta">Nenhuma foto do produto na pasta de takes deste projeto.</p>';
    return `<section class="ce-step"><h4>1. Quadro e produto</h4>
     <p class="meta">Escolha o quadro em que a mão e o produto aparecem melhor.</p>${frames}
     <p class="meta">Foto do produto novo. Prefira uma com o rótulo de frente e nítido.</p>${products}
     <label class="ce-check"><input type="checkbox" id="cena-send" ${sendOk ? 'checked' : ''}><span>Autorizo enviar os quadros deste trecho e a foto do produto ao Google. A leitura do quadro custa menos de US$ 0,01.</span></label>
     <div class="ce-row"><button id="cena-read" ${state.lido ? 'class="ghost"' : ''}>${state.lido ? 'Ler o quadro de novo' : 'Ler o quadro'}</button></div></section>`;
  }

  function stepImage() {
    if (!state.lido) return '';
    const same = state.modo === 'mesma', cost = state.centavos.imagem;
    const modes = state.tem_pessoa ? [['parecida', 'Pessoa parecida', 'Uma pessoa nova, criada pela IA, com o mesmo jeito de segurar. O quadro original não entra neste pedido, só a descrição dele.'],
      ['mesma', 'Mesma pessoa', 'O mesmo quadro, só com o produto trocado. Exige a autorização da pessoa.']]
      : [['parecida', 'Cena nova', 'Uma cena nova no mesmo estilo.'], ['mesma', 'Mesmo quadro', 'O mesmo quadro, só com o produto trocado.']];
    const images = state.imagens.length ? `<p class="meta">Compare com o original e com a foto do produto: rótulo, tampa, cor e dedos. Clique na imagem que vai virar vídeo.</p><div class="ce-images">${state.quadro_url ? `<figure><img src="${esc(state.quadro_url)}" alt="Quadro original"><figcaption class="meta">Original</figcaption></figure>` : ''}${picks('Imagem',
      [...state.imagens].reverse().map((i, n) => ({valor: i.id, rotulo: 'Usar a imagem ' + (state.imagens.length - n), url: i.url})), state.imagem, i => `<img src="${esc(i.url)}" alt=""><span>${i.valor === state.imagem ? '✓ Escolhida para o vídeo' : 'Usar esta imagem'}</span>`)}</div>` : '';
    return `<section class="ce-step"><h4>2. Imagem</h4>${state.resumo ? `<p>${esc(state.resumo)}</p>` : ''}
     <fieldset><legend class="meta">Quem aparece</legend>${modes.map(([id, name, text]) => `<label class="ce-check"><input type="radio" name="cena-mode" value="${id}" ${state.modo === id ? 'checked' : ''} ${id === 'mesma' && state.menor_de_idade ? 'disabled' : ''}><span><b>${name}</b><br><span class="meta">${text}</span></span></label>`).join('')}</fieldset>
     ${state.menor_de_idade ? '<p class="meta">Alguém neste quadro parece menor de idade: a cena sai com um adulto novo.</p>' : ''}
     ${same && state.tem_pessoa ? `<label class="ce-check"><input type="checkbox" id="cena-term" ${state.autorizado ? 'checked' : ''}><span>${esc(state.termo)}</span></label>` : ''}
     <label class="f">O que mudar (opcional)<textarea id="cena-note-image" data-save="ajuste_imagem" maxlength="600" placeholder="Ex.: mulher mais velha, blusa azul, pote mais perto da câmera">${esc(state.ajuste_imagem)}</textarea></label>
     <details><summary>Texto completo do pedido (em inglês)</summary><textarea data-save="prompt_imagem" maxlength="6000" aria-label="Texto do pedido da imagem">${esc(state.prompt_imagem)}</textarea></details>
     <div class="ce-row"><button id="cena-image" ${state.imagens.length ? 'class="ghost"' : ''}>${state.imagens.length ? 'Gerar outra imagem' : 'Gerar imagem'} · ${usd(cost)}</button><span class="meta">${!state.produto ? 'Falta escolher a foto do produto novo, no passo 1.' : same && state.tem_pessoa && !state.autorizado ? 'Falta marcar a autorização da pessoa.' : ''}</span></div>
     ${state.imagem_erro ? `<p class="err">${esc(state.imagem_erro)}</p>` : ''}${images}</section>`;
  }

  function stepVideo() {
    if (!state.lido || !state.imagem) return '';
    const video = state.video, seconds_ = length ?? video?.segundos ?? state.segundos;
    const options = Object.keys(state.centavos.video).map(Number).map(s => `<option value="${s}" ${s === seconds_ ? 'selected' : ''}>${s} s · ${usd(state.centavos.video[s])}</option>`).join('');
    const ready = video?.url && video.status === 'pronto';
    const from = (state.inicio_ms / 1000).toFixed(2), to = (state.fim_ms / 1000).toFixed(2);
    return `<section class="ce-step"><h4>3. Vídeo</h4>
     <div class="ce-row"><label class="f">Duração<select id="cena-length">${options}</select></label><p class="meta">O trecho dura ${seconds(state.janela_s)} s. O sugerido já conta 2 s de sobra.</p></div>
     <label class="f">Movimento (opcional)<textarea data-save="ajuste_video" maxlength="600" placeholder="Ex.: ela aproxima o pote da câmera e sorri">${esc(state.ajuste_video)}</textarea></label>
     <details><summary>Texto completo do pedido (em inglês)</summary><textarea data-save="prompt_video" maxlength="6000" aria-label="Texto do pedido do vídeo">${esc(state.prompt_video)}</textarea></details>
     <div class="ce-row"><button id="cena-video" ${ready ? 'class="ghost"' : ''}>${ready ? 'Gerar outro vídeo' : 'Gerar vídeo'} · ${usd(state.centavos.video[seconds_])}</button>${video?.retomavel ? '<button id="cena-fetch">Buscar o vídeo já pedido · sem custo</button>' : ''}</div>
     ${video?.erro ? `<p class="err">${esc(video.erro)}</p>` : ''}
     ${ready ? `<div class="ce-pair"><figure><b>Original</b><video controls preload="metadata" playsinline src="${esc(D.file('_fonte' + (D.state?.extensao || '.mp4')))}#t=${from},${to}"></video></figure><figure><b>Cena nova</b><video controls preload="metadata" playsinline src="${esc(video.url)}"></video></figure></div>
      ${video.desatualizado ? '<p class="err">O vídeo de origem mudou depois desta cena. Gere de novo ou descarte.</p>' : video.aprovado ? '<p class="rm-ok">✓ Aprovada. Entra acima dos takes, só neste trecho.</p>' : '<p class="meta">Assista até o fim: o rótulo não pode mudar e a mão não pode deformar.</p>'}
      <div class="ce-row">${video.aprovado || video.desatualizado ? '' : '<button id="cena-approve">Aprovar e usar neste trecho</button>'}<button class="ghost" id="cena-keep" ${video.guardado ? 'disabled' : ''}>${video.guardado ? 'Guardada na pasta de takes' : 'Guardar na pasta de takes'}</button><button class="ghost" id="cena-discard">Descartar vídeo</button></div>` : ''}</section>`;
  }

  function render() {
    if (!state) return;
    const open = [...dialog.querySelectorAll('details')].map(d => d.open);
    $('cena-when').textContent = `Aparição de ${clock(state.inicio_ms)} a ${clock(state.fim_ms)}`;
    $('cena-notices').innerHTML = (state.chave ? '' : '<p class="ux-toast"><b>Falta a chave do Google para imagens e vídeos.</b> É paga e fica separada da chave do modo de uso. <a href="/#/ajustes">Abrir Ajustes</a></p>') +
      state.avisos.map(a => `<p class="meta">${esc(a)}</p>`).join('');
    $('cena-steps').innerHTML = stepFrame() + stepImage() + stepVideo();
    [...dialog.querySelectorAll('details')].forEach((d, i) => { d.open = !!open[i]; });
    const g = state.gasto;
    $('cena-spent').textContent = g.imagens || g.videos || g.incerto_centavos ? `Cenas desta VSL até agora: ${usd(g.centavos)} estimados em ${g.imagens} imagem(ns) e ${g.videos} vídeo(s).` + (g.incerto_centavos ? ` Mais ${usd(g.incerto_centavos)} em pedidos ainda sem resposta do Google, que podem ser cobrados.` : '') : '';
    lock();
  }

  function lock() {
    dialog.querySelectorAll('#cena-steps button,#cena-steps input,#cena-steps textarea,#cena-steps select').forEach(e => { if (busy()) e.disabled = true; });
    if (busy()) return;
    const set = (id, off) => { if ($(id)) $(id).disabled = off; };
    set('cena-read', !state.chave || !sendOk || !quadros);
    set('cena-image', !state.chave || !sendOk || !state.produto || state.modo === 'mesma' && state.tem_pessoa && !state.autorizado);
    set('cena-video', !state.chave || !sendOk);
  }

  async function refreshCards() {
    try { D.state = await D.post('estado'); D.render(); window.VisualReview?.refresh?.(); } catch (e) { /* a lista atualiza na próxima ação */ }
  }

  function follow(job) {
    const id = current;
    watching = R.watch(job, $('cena-progress'), {
      onDone: result => { finish(id, result); return ''; },
      onError: () => { finish(id, null); }
    });
    lock();
  }
  async function finish(id, result) {
    if (id !== current || !dialog.open) return;
    watching = null;
    try {
      const fresh = result?.id === id ? result : await call('cena-estado');
      if (id !== current || !dialog.open) return;
      state = fresh;
    } catch (e) { fail(e); }
    // A tarefa acabou de terminar: o estado que ela devolve ainda a cita como em andamento.
    render(); refreshCards();
    if (result) $('cena-progress').hidden = true;
  }

  /* Textos e escolhas são salvos antes de qualquer geração; o que está na tela é o que vai no pedido. */
  async function act(fn) {
    if (busy()) return;
    fail('');
    try { await fn(); } catch (e) { fail(e); }
  }
  async function saveTexts() {
    const body = {};
    dialog.querySelectorAll('[data-save]').forEach(t => { if (t.value.trim() !== String(state[t.dataset.save] || '').trim()) body[t.dataset.save] = t.value; });
    if (!Object.keys(body).length) return;
    const id = current, saved = await call('cena-salvar', body);
    if (id === current && state) state = saved;
  }
  const save = body => act(async () => { await saveTexts(); state = await call('cena-salvar', body); render(); });

  dialog.addEventListener('click', e => {
    const pick = e.target.closest('[data-pick]');
    if (pick) {
      const value = pick.dataset.value;
      if (pick.dataset.pick === 'Quadro') act(async () => { chosenFrame = Number(value); await saveTexts(); render(); });
      else if (pick.dataset.pick === 'Produto') save({produto: value});
      else act(async () => { await saveTexts(); state = await call('cena-escolher', {imagem: value}); render(); });
      return;
    }
    const id = e.target.id;
    if (id === 'cena-close') dialog.close();
    else if (id === 'cena-read') act(async () => { await saveTexts(); follow(await call('cena-ler', {autoriza_envio: sendOk, quadro_ms: chosenFrame ?? state.quadro_ms ?? quadros[2].ms})); });
    else if (id === 'cena-image') act(async () => { const cents = state.centavos.imagem; await saveTexts(); follow(await call('cena-imagem', {autoriza_centavos: cents})); });
    else if (id === 'cena-video') act(async () => {
      const s = Number($('cena-length').value), cents = state.centavos.video[s];
      if (state.video?.aprovado && !confirm('A cena aprovada sai da montagem até você aprovar a nova. O vídeo atual continua na pasta do projeto. Gerar outro por ' + usd(cents) + '?')) return;
      await saveTexts(); length = s; follow(await call('cena-video', {segundos: s, autoriza_centavos: cents}));
    });
    else if (id === 'cena-fetch') act(async () => { follow(await call('cena-buscar')); });
    else if (id === 'cena-approve') act(async () => { await saveTexts(); state = await call('cena-aprovar', {assinatura: state.video.assinatura}); render(); refreshCards(); });
    else if (id === 'cena-keep') act(async () => { await saveTexts(); state = await call('cena-guardar'); render(); });
    else if (id === 'cena-discard') act(async () => {
      if (!confirm('O vídeo sai da montagem deste trecho e os takes voltam a aparecer. O arquivo continua na pasta do projeto. Descartar?')) return;
      await saveTexts();
      state = await call('cena-descartar'); render(); refreshCards();
    });
  });
  dialog.addEventListener('change', e => {
    const t = e.target;
    if (t.id === 'cena-send') { sendOk = t.checked; lock(); }
    else if (t.name === 'cena-mode') save({modo: t.value});
    else if (t.id === 'cena-term') save({autoriza_pessoa: t.checked});
    else if (t.id === 'cena-length') act(async () => { length = Number(t.value); await saveTexts(); render(); });
  });
  /* Fechar não cancela: a geração continua e o resultado fica guardado na aparição. */
  function clean() {
    if (state && !busy()) saveTexts().catch(() => {});
    watching?.stop(); watching = null; state = null;
    dialog.querySelectorAll('video').forEach(v => { v.pause(); v.removeAttribute('src'); v.load(); });
    $('cena-steps').innerHTML = ''; $('cena-progress').hidden = true;
  }
  // O navegador avisa o fechamento só no quadro seguinte: se a janela já reabriu, o aviso é da anterior.
  dialog.addEventListener('close', () => {
    if (dialog.open) return;
    clean();
    const card = document.querySelector(`#op-list [data-op="${CSS.escape(current || '')}"] [data-op-scene]`);
    if (card) { const group = card.closest('details'); if (group) group.open = true; card.focus({preventScroll: true}); }
  });

  async function open(id) {
    clean();
    current = id; quadros = null; chosenFrame = null; sendOk = false; length = null;
    fail(''); $('cena-steps').innerHTML = '<p class="meta">Abrindo…</p>'; $('cena-notices').innerHTML = ''; $('cena-spent').textContent = ''; $('cena-when').textContent = '';
    if (!dialog.open) dialog.showModal();
    dialog.scrollTop = 0;
    try {
      const loaded = await call('cena-estado');
      if (id !== current || !dialog.open) return;
      state = loaded; sendOk = state.lido; render();
      if (state.tarefa) follow(state.tarefa);
      const found = (await call('cena-quadros')).quadros;
      if (id !== current || !dialog.open) return;
      await saveTexts().catch(() => {});
      if (id !== current || !dialog.open) return;
      quadros = found; render();
    } catch (e) { if (id === current && dialog.open) { if (!state) $('cena-steps').innerHTML = ''; fail(e); } }
  }
  document.addEventListener('visual:cena-parecida', e => open(e.detail.id));
  window.SceneUX = {open};
})();
