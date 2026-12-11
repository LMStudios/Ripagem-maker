/* VSL / Demandas — tela inicial e esteira de produção.
   O servidor decide o próximo passo (plataforma/esteira.py). Esta tela só responde:
   "o que eu preciso fazer agora?" Cada etapa mostra no máximo três ações:
   a principal, uma secundária quando necessária e "Mais ferramentas". */
(() => {
 if (typeof routes === 'undefined') return;
 const RUNNING = new Set(['transcrevendo', 'baixando', 'preparando', 'processando']);
 const LABEL = {pendencia: ['Precisa de você', 'warn'], revisao: ['Para revisar', 'warn'], erro: ['Com erro', 'err'],
  transcrevendo: ['Transcrevendo', 'run'], baixando: ['Baixando a VSL', 'run'], preparando: ['Preparando', 'run'],
  processando: ['Processando', 'run'], nova: ['Nova', ''], concluida: ['Concluída', 'ok']};
 const GROUPS = [
  ['agir', 'Precisa de você', s => ['pendencia', 'revisao', 'erro'].includes(s)],
  ['andamento', 'Em processamento', s => RUNNING.has(s)],
  ['novas', 'Novas demandas', s => s === 'nova'],
  ['concluidas', 'Concluídas', s => s === 'concluida'],
 ];
 const NEXT = {
  transcrevendo: 'Nada por enquanto. A VSL está sendo transcrita.',
  baixando: 'Nada por enquanto. O vídeo da VSL está sendo baixado.',
  preparando: 'Nada por enquanto. O vídeo está sendo preparado.',
  processando: 'Nada por enquanto. O app está preparando textos, falas e takes.',
  concluida: 'Nada. A entrega está pronta.',
 };
 const state = {filter: '', timer: null, picking: false};
 const st = s => LABEL[s] || [s, ''];
 const chipOf = s => `<span class="chip ${st(s)[1]}">${esc(st(s)[0])}</span>`;
 const files = (folder, rel) => '/files/' + encodeURIComponent(folder) + '/' + String(rel).replaceAll('\\', '/').split('/').map(encodeURIComponent).join('/');
 const studio = (item, step) => '/fatiador?' + new URLSearchParams({trabalho: item.pasta, ...(step ? {etapa: step} : {}), vsl: item.id});
 const stop = () => { clearTimeout(state.timer); state.timer = null; };
 const routeIs = r => (location.hash.replace(/^#/, '').split('?')[0] || '/') === r;
 const act = (id, acao, extra) => post('/api/esteira/acao', {id, acao, ...(extra || {})});

 /* ---------------------------------------------------------------- lista */
 function card(item) {
  const meta = [item.produto_novo && `<span><b>${esc(item.produto_novo)}</b></span>`, item.demanda && `<span>${esc(item.demanda)}</span>`,
   item.squad && `<span>${esc(item.squad)}</span>`, item.prazo && `<span>Prazo ${esc(item.prazo)}</span>`].filter(Boolean).join('');
  const pending = ['pendencia', 'revisao', 'erro'].includes(item.status) && item.mensagem;
  return `<a class="rm-vsl-card" data-status="${esc(item.status)}" href="#/vsl?id=${encodeURIComponent(item.id)}">
   <div class="rm-vsl-card-top"><strong>${esc(item.titulo || item.demanda || 'VSL sem título')}</strong>${chipOf(item.status)}</div>
   ${meta ? `<div class="rm-vsl-meta">${meta}</div>` : ''}
   ${pending ? `<p class="rm-vsl-pending">${esc(item.mensagem)}</p>` : RUNNING.has(item.status) ? `<p class="rm-vsl-step">${esc(item.mensagem || '')}</p>` : ''}
   <div class="rm-vsl-progress"><div class="bar"><i style="width:${item.progresso || 0}%"></i></div><span>${item.progresso || 0}%</span></div>
  </a>`;
 }

 function drawBoard(data) {
  const view = $('#view'), list = $('#rm-vsl-groups', view);
  if (!list) return;
  const q = norm(state.filter);
  const items = data.itens.filter(i => !i.arquivada && (!q || norm([i.titulo, i.produto_novo, i.demanda, i.squad, i.produto_antigo].join(' ')).includes(q)));
  const archived = data.itens.filter(i => i.arquivada);
  const html = GROUPS.map(([key, title, test]) => {
   const rows = items.filter(i => test(i.status));
   if (!rows.length) return '';
   const body = `<div class="rm-vsl-grid">${rows.map(card).join('')}</div>`;
   return key === 'concluidas'
    ? `<details class="rm-vsl-group" data-group="${key}"><summary><h2>${title}</h2><span class="rm-vsl-count">${rows.length}</span></summary>${body}</details>`
    : `<section class="rm-vsl-group" data-group="${key}"><h2>${title} <span class="rm-vsl-count">${rows.length}</span></h2>${body}</section>`;
  }).join('') + (archived.length && !q ? `<details class="rm-vsl-group" data-group="arquivadas"><summary><h2>Histórico arquivado</h2><span class="rm-vsl-count">${archived.length}</span></summary><div class="rm-vsl-grid">${archived.map(card).join('')}</div></details>` : '');
  const open = new Set([...list.querySelectorAll('details[open]')].map(d => d.dataset.group));
  list.innerHTML = html || (data.itens.length ? `<div class="empty">Nenhuma demanda encontrada para “${esc(state.filter)}”.</div>` : emptyHTML(data));
  open.forEach(g => { const d = list.querySelector(`details[data-group="${g}"]`); if (d) d.open = true; });
  const warn = $('#rm-vsl-warning', view);
  if (warn) { warn.hidden = !data.aviso; warn.textContent = data.aviso || ''; }
 }

 // Avisa quando uma VSL termina ou passa a precisar do editor enquanto a lista está aberta.
 // A primeira leitura só registra o estado: nada é avisado ao abrir a tela.
 const seen = new Map();
 function notifyChanges(data) {
  for (const i of data.itens || []) {
   const before = seen.get(i.id), name = i.titulo || i.demanda || 'VSL';
   seen.set(i.id, i.status);
   if (!before || before === i.status || i.arquivada) continue;
   if (i.status === 'concluida') toast(name + ': entrega pronta.');
   else if (['pendencia', 'revisao'].includes(i.status) && RUNNING.has(before)) toast(name + ': precisa de você.');
   else if (i.status === 'erro' && before !== 'erro') toast(name + ': ' + (i.mensagem || 'parou com erro.'), true);
  }
 }

 const norm = s => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
 const emptyHTML = data => `<div class="empty rm-vsl-empty"><b>Nenhuma demanda ainda.</b><p>Use <b>Nova demanda</b> para colar a task do squad${data.fontes?.pasta_demandas ? '' : ', ou indique a pasta de demandas do squad em <a href="#/ajustes">Ajustes → Automação</a> para recebê-las sozinho'}.</p></div>`;

 routes['/'] = async () => {
  stop();
  const view = $('#view');
  view.innerHTML = `<div class="rm-vsl">
   <header class="page-h rm-vsl-head"><div><h1>VSL / Demandas</h1><p>O que precisa de você aparece primeiro.</p></div>
    <button class="btn pri" type="button" id="rm-vsl-new">Nova demanda</button></header>
   <section class="card rm-vsl-paste" id="rm-vsl-paste" hidden>
    <label class="f" for="rm-vsl-text">Cole a task do squad de ripagem</label>
    <textarea id="rm-vsl-text" rows="7" placeholder="VSL, produto novo, link ou arquivo do vídeo, oferta, prazo…"></textarea>
    <p class="small mute">O app lê os dados da task e começa sozinho. Nada é inventado: o que faltar será pedido.</p>
    <div class="row"><button class="btn pri" type="button" id="rm-vsl-add">Adicionar e começar</button><span class="small" id="rm-vsl-paste-status" role="status"></span></div>
   </section>
   <input class="rm-vsl-search" id="rm-vsl-search" type="search" placeholder="Buscar VSL, produto, demanda ou squad" aria-label="Buscar demandas" value="${esc(state.filter)}">
   <p class="banner warn" id="rm-vsl-warning" role="status" hidden></p>
   <div id="rm-vsl-groups" aria-live="polite"><div class="empty">Carregando demandas…</div></div>
  </div>`;
  $('#rm-vsl-new').onclick = () => { const box = $('#rm-vsl-paste'); box.hidden = !box.hidden; if (!box.hidden) $('#rm-vsl-text').focus(); };
  $('#rm-vsl-search').oninput = e => { state.filter = e.target.value; if (state.data) drawBoard(state.data); };
  $('#rm-vsl-add').onclick = async e => {
   const text = $('#rm-vsl-text').value.trim(); const status = $('#rm-vsl-paste-status');
   if (!text) { status.textContent = 'Cole o texto da task.'; return; }
   e.target.disabled = true; status.textContent = 'Lendo a demanda…';
   try { const item = await post('/api/esteira/demandas', {texto: text}); location.hash = '#/vsl?id=' + encodeURIComponent(item.id); }
   catch (error) { status.textContent = error.message; }
   finally { e.target.disabled = false; }
  };
  const refresh = async () => {
   if (!routeIs('/')) return stop();
   try { state.data = await api('/api/esteira'); notifyChanges(state.data); drawBoard(state.data); }
   catch (error) { const g = $('#rm-vsl-groups'); if (g && !state.data) g.innerHTML = `<div class="banner err" role="alert">${esc(error.message)}</div>`; }
   if (!routeIs('/')) return;
   const busy = (state.data?.itens || []).some(i => RUNNING.has(i.status));
   state.timer = setTimeout(refresh, document.hidden ? 15000 : busy ? 3000 : 15000);
  };
  await refresh();
 };
 routes['/projetos'] = () => { location.replace('#/'); };

 /* ---------------------------------------------------------------- VSL */
 function stagesHTML(item) {
  const firstOpen = (item.etapas || []).findIndex(s => !s.feito);
  return `<ol class="rm-vsl-stages">${(item.etapas || []).map((s, i) => {
   const cls = s.feito ? 'ok' : i === firstOpen ? (RUNNING.has(item.status) ? 'run' : ['pendencia', 'revisao', 'erro'].includes(item.status) ? 'warn' : '') : '';
   return `<li class="${cls}"><span class="rm-vsl-dot" aria-hidden="true"></span><span>${esc(s.rotulo)}</span>${s.detalhe ? `<small>${esc(s.detalhe)}</small>` : ''}<span class="sr">${s.feito ? 'concluída' : cls === 'run' ? 'em andamento' : cls === 'warn' ? 'aguardando você' : 'a fazer'}</span></li>`;
  }).join('')}</ol>`;
 }

 const bridge = () => window.ripagemDesktop || window.pywebview?.api;
 async function chooseFolder() {
  const b = bridge();
  if (b?.choose_folder) { const d = await b.choose_folder(); if (!d.ok) throw Error(d.erro); return d.cancelado ? '' : d.pasta; }
  if (window.webkit?.messageHandlers?.chooseStorage) {
   return new Promise(resolve => {
    const on = e => { window.removeEventListener('dr-folder-selected', on); resolve(e.detail || ''); };
    window.addEventListener('dr-folder-selected', on); window.webkit.messageHandlers.chooseStorage.postMessage({purpose: 'visual'});
   });
  }
  return null;
 }

 // Área contextual: aparece só quando a próxima ação precisa de um dado.
 function contextHTML(item) {
  const a = item.acao || {};
  if (a.tipo === 'dados') return `<div class="rm-vsl-context">${(a.campos || []).map(c => `<label class="f">${esc(c.rotulo)}<input data-field="${esc(c.campo)}" value="${esc(item[c.campo] || '')}" maxlength="400" autocomplete="off"></label>`).join('')}</div>`;
  if (a.tipo === 'takes') return `<div class="rm-vsl-context"><label class="f">Pasta dos takes de ${esc(item.produto_novo || 'produto novo')}<input id="rm-vsl-takes" placeholder="Caminho completo da pasta"></label></div>`;
  if (a.tipo === 'video') return `<div class="rm-vsl-context"><div class="rm-vsl-drop" id="rm-vsl-drop">Arraste o vídeo da VSL aqui<input type="file" id="rm-vsl-file" accept="video/*" hidden></div><div class="rm-vsl-upload" id="rm-vsl-upload" hidden><div class="bar"><i></i></div><span></span></div></div>`;
  return '';
 }

 function deliveryLinks(item) {
  const e = item.entrega || {};
  return [['pacote', 'Entrega completa (XML + SRT)'], ['xml', 'XML para o Premiere'], ['legenda', 'Legenda SRT'], ['json', 'Relatório'], ['video', 'Vídeo legendado']]
   .filter(([k]) => typeof e[k] === 'string' && e[k]).map(([k, l]) => `<a href="${files(item.pasta, e[k])}?dl=1" download>${l}</a>`).join('');
 }

 // Ação principal e secundária a partir do estado do servidor (no máximo duas + "Mais ferramentas").
 function actionsFor(item) {
  const a = item.acao, list = [];
  if (a) {
   if (a.tipo === 'estudio') list.push({label: a.rotulo, href: studio(item, a.etapa)});
   else if (a.tipo === 'baixar') {
    const e = item.entrega || {}, rel = e.pacote || e.xml;
    list.push(rel ? {label: a.rotulo, href: files(item.pasta, rel) + '?dl=1', download: true} : {label: 'Abrir entrega', href: studio(item, 6)});
   } else if (a.tipo === 'ajustes') list.push({label: a.rotulo, href: '#/ajustes'});
   else list.push({label: a.rotulo, run: a.tipo});
  }
  const s = item.secundaria;
  if (s) list.push({label: s.rotulo, run: s.tipo, ghost: true});
  else if (a?.tipo === 'takes' && bridge()?.choose_folder || a?.tipo === 'takes' && window.webkit?.messageHandlers?.chooseStorage) list.push({label: 'Escolher pasta…', run: 'escolher-pasta', ghost: true});
  else if (item.status === 'concluida' && item.pasta && a?.tipo === 'baixar') list.push({label: 'Abrir no estúdio', href: studio(item, 6), ghost: true});
  return list.slice(0, 2);
 }

 function moreTools(item) {
  const tools = [];
  if (item.pasta) {
   tools.push(['Estúdio completo de revisão', 'Textos, falas, takes, legendas e entrega, etapa por etapa.', {href: studio(item)}]);
   tools.push(['Abrir pasta do projeto', 'Mostra os arquivos deste trabalho no computador.', {run: 'abrir-pasta'}]);
  }
  if (item.automatico && item.status === 'processando') tools.push(['Pausar a automação', 'Os materiais salvos são reaproveitados ao retomar.', {run: 'pausar'}]);
  if (item.automatico && ['revisao', 'erro'].includes(item.status)) tools.push(['Retomar a automação', 'Continua da etapa em que parou.', {run: 'retomar'}]);
  if (item.tipo === 'demanda' && !item.pasta) tools.push(['Usar outro vídeo', 'Envie ou indique o arquivo da VSL original.', {run: 'video'}]);
  if (item.tipo === 'demanda') tools.push(['Dados da demanda', 'Confira ou corrija o que foi lido da task.', {run: 'dados-demanda'}]);
  if (deliveryLinks(item)) tools.push(['Arquivos da entrega', 'XML, legenda e relatório separados.', {run: 'arquivos'}]);
  tools.push([item.arquivada ? 'Voltar para a lista' : 'Arquivar', item.arquivada ? 'Mostra de novo em VSL / Demandas.' : 'Tira da lista principal. Continua no histórico.', {run: 'arquivar'}]);
  tools.push(['Ferramentas avulsas', 'Transcrição, áudio, takes, legendas e XML fora da esteira.', {href: '#/ferramentas'}]);
  return tools;
 }

 routes['/vsl'] = async () => {
  stop();
  const id = new URLSearchParams(location.hash.split('?')[1] || '').get('id') || '';
  const view = $('#view');
  view.innerHTML = `<div class="rm-vsl rm-vsl-detail"><a class="rm-vsl-back" href="#/">← VSL / Demandas</a><div id="rm-vsl-body"><div class="empty">Abrindo a VSL…</div></div></div>`;
  let item = null, extra = '', more = false, started = false;

  const draw = () => {
   const body = $('#rm-vsl-body'); if (!body || !item) return;
   const [label] = st(item.status);
   const running = RUNNING.has(item.status);
   const actions = actionsFor(item);
   const keepContext = body.querySelector('.rm-vsl-context');
   const values = keepContext ? Object.fromEntries([...keepContext.querySelectorAll('input[data-field],#rm-vsl-takes')].map(n => [n.dataset.field || n.id, n.value])) : {};
   body.innerHTML = `
    <header class="rm-vsl-title"><div><h1>${esc(item.titulo || item.demanda || 'VSL')}</h1>
     <p class="rm-vsl-meta">${[item.produto_novo && `Produto novo <b>${esc(item.produto_novo)}</b>`, item.demanda && esc(item.demanda), item.squad && esc(item.squad), item.prazo && 'Prazo ' + esc(item.prazo)].filter(Boolean).map(x => `<span>${x}</span>`).join('')}</p></div>${chipOf(item.status)}</header>
    <section class="card rm-vsl-now" data-status="${esc(item.status)}">
     <p class="rm-vsl-ask">O que fazer agora</p>
     <h2>${esc(running ? NEXT[item.status] : item.status === 'concluida' ? NEXT.concluida : (item.mensagem || label))}</h2>
     ${running && item.mensagem ? `<p class="rm-vsl-step" role="status">${esc(item.mensagem)}</p>` : ''}
     <div class="rm-vsl-progress big"><div class="bar ${running && !item.progresso ? 'ind' : ''}"><i style="width:${item.progresso || 0}%"></i></div><span>${item.progresso || 0}%</span></div>
     ${contextHTML(item)}
     <p class="rm-vsl-error" id="rm-vsl-error" role="alert"></p>
     <div class="rm-vsl-actions">${actions.map((x, i) => x.href ? `<a class="btn ${x.ghost ? '' : 'pri'}" href="${esc(x.href)}"${x.download ? ' download' : ''}>${esc(x.label)}</a>` : `<button type="button" class="btn ${x.ghost ? '' : 'pri'}" data-run="${esc(x.run)}">${esc(x.label)}</button>`).join('')}
      <button type="button" class="btn ghost" id="rm-vsl-more" aria-expanded="${more}">Mais ferramentas</button></div>
     <div class="rm-vsl-more" id="rm-vsl-more-panel" ${more ? '' : 'hidden'}>${moreTools(item).map(([t, d, o]) => o.href ? `<a href="${esc(o.href)}"><b>${esc(t)}</b><small>${esc(d)}</small></a>` : `<button type="button" data-run="${esc(o.run)}"><b>${esc(t)}</b><small>${esc(d)}</small></button>`).join('')}</div>
     <div id="rm-vsl-extra">${extra}</div>
    </section>
    <section class="card rm-vsl-pipeline"><h2>Andamento</h2>${stagesHTML(item)}</section>`;
   for (const [k, v] of Object.entries(values)) { const n = k === 'rm-vsl-takes' ? $('#rm-vsl-takes') : body.querySelector(`[data-field="${k}"]`); if (n && v) n.value = v; }
   bindVideo();
  };

  const error = msg => { const n = $('#rm-vsl-error'); if (n) n.textContent = msg || ''; };
  const load = async () => {
   if (!routeIs('/vsl')) return stop();
   try { item = await api('/api/esteira/item?id=' + encodeURIComponent(id)); }
   catch (e) { const body = $('#rm-vsl-body'); if (body && !item) body.innerHTML = `<div class="banner err" role="alert">${esc(e.message)}</div>`; return; }
   // Um clique na demanda já inicia: a tela não pede "começar" para algo que pode começar sozinho.
   if (!started && item.tipo === 'demanda' && item.status === 'nova') { started = true; return run('abrir'); }
   draw(); schedule();
  };
  const schedule = () => {
   stop(); if (!routeIs('/vsl') || !item) return;
   const wait = RUNNING.has(item.status) ? 2000 : item.status === 'revisao' ? 6000 : 0;
   if (wait) state.timer = setTimeout(load, document.hidden ? Math.max(wait, 10000) : wait);
  };

  async function run(kind, button) {
   error('');
   if (button) button.disabled = true;
   try {
    if (kind === 'video') { $('#rm-vsl-file') ? $('#rm-vsl-file').click() : (item = {...item, acao: {tipo: 'video', rotulo: 'Selecionar vídeo da VSL'}, secundaria: null}, draw(), $('#rm-vsl-file')?.click()); return; }
    if (kind === 'abrir-pasta') { await post('/api/projetos/abrir-pasta', {pasta: item.pasta}); toast('Pasta aberta no ' + (navigator.platform.startsWith('Win') ? 'Explorador.' : 'Finder.')); return; }
    if (kind === 'arquivos') { extra = extra ? '' : `<div class="rm-vsl-files">${deliveryLinks(item)}</div>`; draw(); return; }
    if (kind === 'dados-demanda') { extra = extra ? '' : demandForm(item); draw(); bindDemandForm(); return; }
    if (kind === 'escolher-pasta') { const folder = await chooseFolder(); if (folder) { const n = $('#rm-vsl-takes'); if (n) n.value = folder; } return; }
    let body = {};
    if (kind === 'dados') {
     const values = Object.fromEntries([...document.querySelectorAll('.rm-vsl-context [data-field]')].map(n => [n.dataset.field, n.value.trim()]));
     if (Object.values(values).some(v => !v)) throw Error('Preencha o campo para continuar.');
     body = {valores: values};
    }
    if (kind === 'takes') {
     let folder = $('#rm-vsl-takes')?.value.trim();
     if (!folder) { const chosen = await chooseFolder(); if (chosen === null) throw Error('Cole o caminho completo da pasta dos takes.'); folder = chosen; }
     if (!folder) return;
     body = {pasta: folder};
    }
    if (kind === 'arquivar') body = {valor: !item.arquivada};
    item = await act(item.id, kind, body);
    if (kind === 'arquivar') { toast(item.arquivada ? 'Arquivada. Fica no histórico de VSL / Demandas.' : 'De volta à lista.'); }
    draw(); schedule();
   } catch (e) {
    if (!item?.etapas) { const body = $('#rm-vsl-body'); if (body) body.innerHTML = `<div class="banner err" role="alert">${esc(e.message)}</div>`; }
    else error(e.message);
   } finally { if (button) button.disabled = false; }
  }

  function demandForm(it) {
   const f = [['produto_novo', 'Produto novo'], ['produto_antigo', 'Produto antigo (vazio: o app identifica)'], ['vsl_url', 'Link da VSL'], ['video_local', 'Arquivo do vídeo'], ['oferta', 'Oferta'], ['modo_uso', 'Modo de uso'], ['prazo', 'Prazo'], ['squad', 'Squad']];
   return `<form class="rm-vsl-form" id="rm-vsl-form">${f.map(([k, l]) => `<label class="f">${l}<input name="${k}" value="${esc(it[k] || '')}" maxlength="400"></label>`).join('')}
    ${it.instrucoes ? `<p class="small"><b>Instruções da task:</b> ${esc(it.instrucoes)}</p>` : ''}<button class="btn" type="submit">Salvar dados</button><span class="small" role="status" id="rm-vsl-form-status"></span></form>`;
  }
  function bindDemandForm() {
   const form = $('#rm-vsl-form'); if (!form) return;
   form.onsubmit = async e => {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(form));
    try { await act(item.id, 'dados', {valores: values}).then(r => { item = r; }); extra = ''; draw(); schedule(); toast('Dados da demanda salvos.'); }
    catch (err) { $('#rm-vsl-form-status').textContent = err.message; }
   };
  }

  function bindVideo() {
   const input = $('#rm-vsl-file'), drop = $('#rm-vsl-drop');
   if (!input || !drop) return;
   drop.onclick = () => input.click();
   drop.ondragover = e => { e.preventDefault(); drop.classList.add('over'); };
   drop.ondragleave = () => drop.classList.remove('over');
   drop.ondrop = e => { e.preventDefault(); drop.classList.remove('over'); const f = e.dataTransfer.files[0]; if (f) send(f); };
   input.onchange = () => input.files[0] && send(input.files[0]);
  }
  function send(file) {
   if (!/video|quicktime|mp4|mov|m4v|webm|mkv/i.test(file.type + file.name)) return error('Envie o vídeo da VSL.');
   const box = $('#rm-vsl-upload'), bar = box?.querySelector('i'), label = box?.querySelector('span');
   if (box) box.hidden = false;
   const x = new XMLHttpRequest(); x.open('POST', '/api/esteira/video?id=' + encodeURIComponent(item.id));
   x.setRequestHeader('X-Filename', encodeURIComponent(file.name));
   x.upload.onprogress = e => { if (e.lengthComputable && bar) { const p = Math.round(e.loaded / e.total * 100); bar.style.width = p + '%'; label.textContent = 'Enviando ' + p + '%'; } };
   x.onload = () => { let d = {}; try { d = JSON.parse(x.responseText); } catch (e) { } if (x.status === 200) { item = d; draw(); schedule(); } else { if (box) box.hidden = true; error(d.erro || 'Não foi possível enviar o vídeo.'); } };
   x.onerror = () => { if (box) box.hidden = true; error('O app local não respondeu.'); };
   x.send(file);
  }

  // O ouvinte fica no contêiner desta visita (recriado a cada abertura), não no #view compartilhado.
  const container = view.querySelector('.rm-vsl-detail');
  container.addEventListener('click', e => {
   const b = e.target.closest('[data-run]');
   if (b) { e.preventDefault(); run(b.dataset.run, b); return; }
   if (e.target.closest('#rm-vsl-more')) { more = !more; draw(); }
  });
  await load();
 };

 /* ---------------------------------------------------------------- Ajustes → Automação */
 const previousSettings = routes['/ajustes'];
 routes['/ajustes'] = async (...args) => {
  const result = await previousSettings(...args);
  const view = $('#view');
  if (!routeIs('/ajustes')) return result;
  let prefs;
  try { prefs = await api('/api/esteira/ajustes'); } catch (e) { return result; }
  const voices = Object.entries(prefs.vozes || {}).map(([k, v]) => k + '=' + v).join('\n');
  const section = document.createElement('section');
  section.className = 'card rm-auto-settings';
  section.innerHTML = `<h2>Automação e demandas</h2>
   <p class="small mute">Defina uma vez. Cada demanda usa estes padrões sem perguntar de novo.</p>
   <div class="rm-auto-grid">
    <label class="f">Pasta de demandas do squad<input name="pasta_demandas" value="${esc(prefs.pasta_demandas)}" placeholder="Pasta compartilhada com as tasks (.txt, .md ou .json)"></label>
    <label class="f">Endereço das demandas (opcional)<input name="feed_url" value="${esc(prefs.feed_url)}" placeholder="https://… (lista em JSON)"></label>
    <label class="f">Pasta das VSLs originais<input name="pasta_vsls" value="${esc(prefs.pasta_vsls)}" placeholder="O app procura o vídeo pelo código ou título da demanda"></label>
    <label class="f">Pasta raiz dos takes<input name="pasta_takes" value="${esc(prefs.pasta_takes)}" placeholder="Uma subpasta com o nome de cada produto"></label>
    <label class="f">Idioma da transcrição<select name="idioma">${[['auto', 'Detectar'], ['en', 'Inglês'], ['pt', 'Português'], ['es', 'Espanhol'], ['fr', 'Francês'], ['de', 'Alemão'], ['it', 'Italiano']].map(([v, l]) => `<option value="${v}" ${prefs.idioma === v ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
    <label class="f">Vozes padrão por speaker<textarea name="vozes" rows="2" placeholder="A=id_da_voz&#10;B=outro_id">${esc(voices)}</textarea></label>
    <label class="f">Limite mensal de transcrição (min, 0 = sem limite)<input name="limite_minutos_mes" type="number" min="0" step="1" value="${prefs.limite_minutos_mes}"></label>
    <label class="f">Limite por vídeo (min, 0 = sem limite)<input name="limite_minutos_video" type="number" min="0" step="1" value="${prefs.limite_minutos_video}"></label>
   </div>
   <label class="rm-auto-check"><input type="checkbox" name="iniciar_automaticamente" ${prefs.iniciar_automaticamente ? 'checked' : ''}> Começar a processar assim que a demanda for aberta</label>
   <label class="rm-auto-check"><input type="checkbox" name="autoriza_consumo" ${prefs.autoriza_consumo ? 'checked' : ''}> Autorizo a transcrição (AssemblyAI) e a geração de vozes em todas as demandas, dentro dos limites acima</label>
   <label class="rm-auto-check"><input type="checkbox" name="renderizar_video" ${prefs.renderizar_video ? 'checked' : ''}> Renderizar também o vídeo com legendas</label>
   <p class="small mute">Uso neste mês: ${Math.round(prefs.consumo_mes || 0)} min de transcrição pela esteira. O serviço de voz e as chaves ficam em Integrações.</p>
   <div class="row"><button class="btn pri" type="button" id="rm-auto-save">Salvar automação</button><span class="small" role="status" id="rm-auto-status"></span></div>`;
  const links = document.createElement('section');
  links.className = 'card rm-auto-links';
  links.innerHTML = `<h2>Experiência e equipe</h2><p class="small mute">Estimativa de tempo, guia de uso e, para administradores, a gestão da equipe.</p><div class="row"><a class="btn" href="#/studio">Experiência Studio</a><a class="btn" href="#/equipe" id="rm-auto-team" hidden>Equipe</a></div>`;
  const head = view.querySelector(':scope > .page-h');
  (head || view.firstElementChild)?.after(section);
  view.append(links);
  fetch('/api/equipe/sessao').then(r => r.ok ? r.json() : {}).then(d => { if (d?.perfil?.funcao === 'administrador') $('#rm-auto-team').hidden = false; }).catch(() => {});
  $('#rm-auto-save', section).onclick = async e => {
   const data = {};
   section.querySelectorAll('[name]').forEach(n => { data[n.name] = n.type === 'checkbox' ? n.checked : n.type === 'number' ? Number(n.value || 0) : n.value.trim(); });
   e.target.disabled = true;
   try { await post('/api/esteira/ajustes', data); $('#rm-auto-status').textContent = 'Automação salva.'; }
   catch (err) { $('#rm-auto-status').textContent = err.message; }
   finally { e.target.disabled = false; }
  };
  return result;
 };
})();
