/* Painel com dois caminhos (fluxo completo e ferramentas avulsas), projetos recentes e ferramentas locais. */
(() => {
 const R = window.RMJob;
 const size = b => b >= 1024 ** 3 ? (b / 1024 ** 3).toFixed(2) + ' GB' : b >= 1024 ** 2 ? (b / 1024 ** 2).toFixed(1) + ' MB' : Math.round((b || 0) / 1024) + ' KB';
 const date = s => { try { return new Date(typeof s === 'number' ? s * 1000 : s).toLocaleDateString('pt-BR'); } catch (e) { return ''; } };
 const deep = (folder, step, tool) => '/fatiador?' + new URLSearchParams({...(folder ? {trabalho: folder} : {}), ...(step ? {etapa: step} : {}), ...(tool ? {ferramenta: tool} : {})});

 function projectRows(list, compact) {
  if (!list.length) return '<div class="empty">Nenhum projeto ainda. Comece pelo fluxo completo ou pela transcrição.</div>';
  if (compact) return `<div class="rm-project-list">${list.map(p => `<article class="home-project"><div><b>${esc(p.nome)}</b>${p.squad ? ' <span class="chip sq-chip">Squad</span>' : ''}
    <span class="meta small">${esc(p.etapa || 'Arquivo')}${p.em_uso ? ' · Em processamento' : ''}${p.produto ? ' · '+esc(p.produto) : ''}</span></div>
    <a class="btn sm" href="${deep(p.pasta)}" aria-label="Continuar ${esc(p.nome)}">Continuar <span aria-hidden="true">→</span></a></article>`).join('')}</div>`;
  return `<div class="rm-project-list"><table class="t rm-project-table"><tr><th></th><th>Projeto</th><th>Produto</th><th>Etapa</th><th>Atualizado</th><th></th></tr>${list.map(p => `<tr>
   <td><button class="ghost btn sm" data-fav="${esc(p.pasta)}" data-on="${p.favorito ? 1 : 0}" aria-pressed="${p.favorito}" title="${p.favorito ? 'Favorito (protegido da limpeza)' : 'Marcar como favorito'}">${p.favorito ? '★' : '☆'}</button></td>
   <td><b>${esc(p.nome)}</b>${p.squad ? ' <span class="chip sq-chip">Squad</span>' : ''}${compact ? '' : `<div class="small mute mono">${esc(p.caminho)}</div>`}${p.em_uso ? ' <span class="chip run">em processamento</span>' : ''}</td>
   <td>${esc(p.produto || '—')}</td><td class="small">${esc(p.etapa)}</td><td class="small">${date(p.atualizado)}</td>
   <td style="text-align:right;white-space:nowrap"><a class="btn sm pri" href="${deep(p.pasta)}">Continuar</a> <button class="btn sm" data-rm-open="${esc(p.caminho)}">Abrir pasta</button> <button class="btn sm" data-rm-copy="${esc(p.caminho)}">Copiar caminho</button><span role="status" class="small mute"></span></td></tr>`).join('')}</table></div>`;
 }
 document.addEventListener('click', async e => {
  const b = e.target.closest('[data-fav]'); if (!b) return;
  try { const p = await post('/api/projetos/favorito', {pasta: b.dataset.fav, favorito: b.dataset.on !== '1'}); b.dataset.on = p.favorito ? '1' : '0'; b.textContent = p.favorito ? '★' : '☆'; b.setAttribute('aria-pressed', p.favorito); toast(p.favorito ? 'Favorito: protegido da limpeza.' : 'Removido dos favoritos.'); }
  catch (error) { toast(error.message, true); }
 });

 /* ------------------------------------------------------------------ painel */
 routes['/'] = async () => {
  const [data, jobs] = await Promise.all([api('/api/ferramentas'), api('/api/ml/jobs').catch(() => [])]);
  const active = jobs.filter(j => ['na_fila', 'executando'].includes(j.status));
  const interrupted = jobs.filter(j => j.status === 'erro' && j.step === 'Interrompida').slice(0, 3);
  $('#view').innerHTML = `
   <div class="page-h clean-home-heading"><div><h1>Painel de edição</h1></div></div>
   ${interrupted.length ? `<details class="clean-interrupted"><summary><span role="status">${interrupted.length} tarefa(s) interrompida(s) · arquivos salvos preservados</span><span class="small">Ver detalhes</span></summary>${interrupted.map(j => `<p class="small">${esc(j.title)}: ${esc(j.error)}</p>`).join('')}</details>` : ''}
   <section class="card clean-home-start" aria-labelledby="home-start-title">
    <div><h2 id="home-start-title">Ripagem e otimização</h2><p>Adapte uma VSL ou atualize os preços na segunda metade de um vídeo pronto.</p>
     <div class="clean-home-actions"><a class="btn ghost" href="/fatiador?inicio=continuar">Continuar ripagem</a><a class="btn pri" href="/fatiador?inicio=novo">Iniciar ripagem</a><a class="btn" href="/fatiador?inicio=otimizacao">Iniciar otimização</a></div>
    </div>
   </section>
   <div class="home-overview">
    <section class="card"><div class="row" style="justify-content:space-between;align-items:baseline"><h2>Projetos recentes</h2><a class="small" href="#/projetos">Ver todos →</a></div>${projectRows(data.projetos.slice(0, 6), true)}</section>
    <section id="home-jobs" class="card"><h2>Em andamento</h2><div id="home-jobs-list">${active.length ? '' : '<p class="small mute">Nenhuma tarefa em andamento.</p>'}</div></section>
   </div>
   <a class="clean-tool-shortcut" href="#/ferramentas"><span><b>Ferramentas avulsas</b><small>Transcrição, áudio, takes e legendas.</small></span><span class="clean-shortcut-link">Ver ferramentas <span aria-hidden="true">→</span></span></a>
   <nav class="clean-home-utilities" aria-label="Mais recursos"><a href="#/demanda">Microlead’s</a><a href="#/nomes">Nomenclatura VTurb</a><a href="#/validacao">Validar produto e pitch</a><a href="#/ajustes">Ajustes</a></nav>`;
  const list = $('#home-jobs-list');
  active.slice(0, 4).forEach(j => { const box = document.createElement('div'); list.append(box); R.watch(j.id, box, {onDone: () => ''}); });
 };

 routes['/projetos'] = async () => {
  const d = await api('/api/projetos');
  $('#view').innerHTML = `<div class="page-h"><div><h1>Projetos</h1><p>Cada projeto fica numa pasta com nome, produto e data. Favoritos e projetos em processamento ficam protegidos da limpeza.</p></div></div>
   <section class="card"><h2>Onde os novos projetos são criados</h2>${R.pathActions(d.pasta_novos)}<p class="small mute">Para mudar, vá em <a href="#/ajustes">Ajustes → Pasta dos novos projetos</a>. Para levar um projeto existente com os materiais, use “Mover projeto” dentro dele.</p></section>
   <section class="card">${projectRows(d.projetos, false)}</section>`;
 };

 routes['/ferramenta/broll'] = () => {
  const view = $('#view');
  view.innerHTML = `<div class="page-h"><div><h1>Caçar B-rolls</h1><p>Busque por assunto ou cole um link para baixar um trecho do vídeo.</p></div><a class="btn" href="#/ferramentas">← Ferramentas</a></div><div id="broll-library"></div>`;
  window.mountBrollLibrary($('#broll-library', view));
 };

 /* ------------------------------------------------------------------ ferramentas avulsas */
 const toolGroups = [
  {name: 'Texto e transcrição', tone: 'text', items: [
   ['transcricao', 'Transcrever arquivo', 'Transforme áudio ou vídeo em texto por pessoa.', 'transcribe'],
   ['mencoes', 'Encontrar menções', 'Localize e revise as falas sobre o produto antigo.', 'search'],
   ['adaptacao', 'Adaptar produto e modo de uso', 'Reescreva as falas para o novo produto.', 'swap'],
  ]},
  {name: 'Voz e áudio', tone: 'voice', items: [
   ['falas', 'Gerar falas por voz', 'Crie áudios para as frases aprovadas, por pessoa.', 'voice'],
   ['tratamento', 'Limpar áudio', 'Apare o silêncio das bordas e reduza o ruído.', 'clean'],
   ['separacao', 'Separar voz e trilha', 'Extraia voz e música em arquivos separados.', 'split'],
   ['lote-vozes', 'Gerar áudios em lote', 'Cole uma lista de falas e gere um áudio para cada, com clonagem.', 'batch'],
  ]},
  {name: 'Demandas e nomes', tone: 'demand', links: [
   ['/fatiador?inicio=novo', 'Troca de potes manual', 'Fluxo completo etapa por etapa, sem demanda do squad.', 'jar'],
   ['#/demanda', 'Microlead’s', 'Combine fontes e entregue novas aberturas em vídeo ou XML.', 'layers'],
   ['#/nomes', 'Nomenclatura VTurb', 'Padronize nomes de VSL, versões, microleads e ofertas.', 'tag'],
  ]},
  {name: 'Imagem e entrega', tone: 'image', items: [
   ['takes', 'Preparar takes', 'Escolha os vídeos que cobrem as falas substituídas.', 'takes'],
   ['broll', 'Caçar B-rolls', 'Busque, assista e baixe clipes para seus vídeos.', 'broll'],
   ['heygen', 'Avatar HeyGen', 'Foto e áudio viram um vídeo com lip-sync pela sua conta HeyGen.', 'avatar'],
   ['srt', 'Corrigir legendas SRT', 'Revise as referências ao produto nas legendas.', 'caption'],
   ['premiere', 'Exportar XML para o Premiere', 'Gere a sequência editável para importar.', 'export'],
  ]},
 ];
 const toolIcons = {
  text: '<path d="M5 5h14M5 10h14M5 15h10M5 20h7"/>',
  search: '<circle cx="10.5" cy="10.5" r="5.5"/><path d="m15 15 5 5"/>',
  edit: '<path d="m4 20 4-.8L20 7l-3-3L5 16zm10-13 3 3"/>',
  voice: '<rect x="9" y="3" width="6" height="12" rx="3"/><path d="M6 11v1a6 6 0 0 0 12 0v-1m-6 7v3m-3 0h6"/>',
  audio: '<path d="M3 12h2l2-4 3 9 3-12 3 14 2-7h3"/>',
  split: '<path d="M4 12h5m0 0 6-6h5m-11 6 6 6h5m-3-15 3 3-3 3m0 6 3 3-3 3"/>',
  film: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m10 9 5 3-5 3z"/>',
  caption: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M6 11h7m2 0h3M6 15h3m2 0h7"/>',
  export: '<path d="M12 15V3m-4 4 4-4 4 4M5 13v6a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-6"/>',
  transcribe: '<path d="M4 6h9M4 10h6"/><path d="M4 18h3l2-5 2 9 2-6 1 2h2"/><rect x="15" y="3" width="5" height="8" rx="2.5"/>',
  swap: '<path d="M4 8h13l-3-3m3 3-3 3M20 16H7l3-3m-3 3 3 3"/>',
  clean: '<path d="M3 12h2l1.5-3 2 6 2-9 2 12 1.5-6"/><path d="m16 5 1 2.2L19.2 8 17 9l-1 2.2L15 9l-2.2-1L15 7z"/>',
  batch: '<rect x="3" y="4" width="13" height="4" rx="1.2"/><rect x="3" y="10" width="13" height="4" rx="1.2"/><rect x="3" y="16" width="13" height="4" rx="1.2"/><path d="M19.5 6v12"/>',
  jar: '<path d="M8 3h8v3H8z"/><path d="M7 6h10l1 3v10a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V9z"/><path d="M6 12h12"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
  tag: '<path d="M3 12V4h8l10 10-8 8z"/><circle cx="7.5" cy="8.5" r="1.4"/>',
  takes: '<rect x="3" y="7" width="13" height="11" rx="2"/><path d="m16 11 5-3v9l-5-3"/><path d="M3 4h13"/>',
  broll: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4m10 0h4M3 15h4m10 0h4"/>',
  avatar: '<circle cx="12" cy="9" r="4"/><path d="M5 20a7 7 0 0 1 14 0M10 9.5h.01M14 9.5h.01M10.5 11.5q1.5 1 3 0"/>',
 };
 const toolIcon = name => `<span class="rm-catalog-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${toolIcons[name]}</svg></span>`;
 routes['/ferramentas'] = async () => {
  const d = await api('/api/ferramentas');
  if (location.hash.split('?')[0] !== '#/ferramentas') return;
  const catalog = new Map(d.ferramentas.map(t => [t.id, t]));
  const labels = new Map(toolGroups.flatMap(g => g.items || []).map(([id, name]) => [id, name]));
  const options = d.projetos.map(p => `<option value="${esc(p.pasta)}">${esc(p.nome)}${p.produto ? ' · ' + esc(p.produto) : ''} · ${date(p.atualizado)}</option>`).join('');
  $('#view').innerHTML = `<div class="rm-catalog">
   <header class="rm-catalog-header"><span class="rm-catalog-kicker">FORA DA ESTEIRA</span><h1>Ferramentas avulsas</h1>
    <p>Tarefas independentes, sem precisar de uma demanda. Você escolhe o arquivo ou o projeto no próximo passo.</p>
    <input type="search" class="rm-catalog-search" id="rm-catalog-search" placeholder="Buscar ferramenta" aria-label="Buscar ferramenta"></header>
   <div class="rm-catalog-groups">${toolGroups.map((g, i) => `
    <section class="rm-catalog-group" data-tone="${g.tone}" aria-labelledby="rm-catalog-group-${i}">
     <h2 id="rm-catalog-group-${i}">${esc(g.name)}</h2>
     <ul>${(g.links || []).map(([href, title, summary, icon]) => `<li><a class="rm-catalog-tool" href="${href}">
       ${toolIcon(icon)}<span class="rm-catalog-copy"><strong>${esc(title)}</strong><span>${esc(summary)}</span></span>
       <span class="rm-catalog-arrow" aria-hidden="true">›</span></a></li>`).join('')}${(g.items || []).filter(([id]) => catalog.has(id)).map(([id, title, summary, icon]) => {
      const t = catalog.get(id);
      return `<li><button type="button" class="ghost rm-catalog-tool" data-tool="${id}" aria-haspopup="dialog">
       ${toolIcon(icon)}<span class="rm-catalog-copy"><strong>${esc(title)}</strong><span>${esc(summary)}</span></span>
       ${t.disponivel === false ? '<span class="rm-catalog-unavailable">Indisponível</span>' : ''}
       <span class="rm-catalog-arrow" aria-hidden="true">›</span>
      </button></li>`;
     }).join('')}</ul>
    </section>`).join('')}</div>
   <p class="rm-catalog-foot">Recebeu uma demanda do squad? Ela anda sozinha em <a href="#/">VSL / Demandas</a>.</p>
   <dialog class="rm-catalog-dialog" aria-labelledby="rm-tool-title"></dialog>
  </div>`;
  const search = $('#rm-catalog-search');
  const plain = t => t.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  search.oninput = () => {
   const q = plain(search.value).trim();
   document.querySelectorAll('.rm-catalog-group').forEach(group => {
    let shown = 0;
    group.querySelectorAll('li').forEach(li => { const hit = !q || plain(li.textContent).includes(q); li.hidden = !hit; shown += hit; });
    group.hidden = !shown;
   });
  };
  const dialog = $('.rm-catalog-dialog');
  let trigger;
  dialog.addEventListener('close', () => trigger?.focus());
  $$('button.rm-catalog-tool').forEach(button => button.onclick = () => {
   const t = catalog.get(button.dataset.tool);
   const isTreatment = t.id === 'tratamento';
   const step = isTreatment ? 3 : t.etapa;
   const needsProject = t.reaproveita && step;
   const unavailable = t.disponivel === false;
   const direct = t.id === 'transcricao' ? ['Transcrever um arquivo', deep('', 1, t.id)]
    : t.avulsa ? [isTreatment ? 'Tratar arquivos avulsos' : t.id === 'broll' ? 'Abrir buscador' : t.id === 'heygen' ? 'Abrir Avatar HeyGen' : t.id === 'lote-vozes' ? 'Abrir gerador' : 'Escolher arquivo', '#/ferramenta/' + t.id]
    : null;
   const projectControl = needsProject ? d.projetos.length ? `
    <label class="f" for="rm-tool-project">${isTreatment ? 'Ou use os áudios de um projeto' : 'Escolher projeto'}
     <select id="rm-tool-project"><option value="">Selecione um projeto</option>${options}</select>
    </label><button class="btn ${direct ? 'ghost' : 'pri'}" type="button" data-project-go disabled>Abrir com este projeto</button>`
    : '<p class="rm-catalog-note">Você ainda não tem projetos. <a href="/fatiador?etapa=1&ferramenta=transcricao">Transcreva um arquivo</a> para criar o primeiro.</p>' : '';
   dialog.innerHTML = `
    <form method="dialog"><button class="ghost rm-catalog-close" type="submit" aria-label="Fechar" autofocus>×</button></form>
    <h2 id="rm-tool-title">${esc(labels.get(t.id))}</h2>
    <p>${esc(t.entrega)}</p>
    ${unavailable ? `<p class="rm-catalog-warning">${esc(t.aviso || 'Esta ferramenta não está disponível nesta instalação.')}</p>` : `
     ${direct ? `<a class="btn pri rm-catalog-action" href="${direct[1]}">${direct[0]}</a>` : ''}
     ${projectControl}
     ${t.id === 'srt' && d.projetos.length ? `<p class="rm-catalog-note"><a href="${deep('', 1, 'transcricao')}">Sem projeto? Comece pela transcrição</a></p>` : ''}
    `}
    <details><summary>Requisitos e onde salva</summary><dl>
     <dt>Você precisa de</dt><dd>${esc(t.recebe)}</dd>
     <dt>Salva em</dt><dd>${esc(t.salva)}</dd>
     <dt>Processamento e créditos</dt><dd>${esc(t.custo)}</dd>
    </dl></details>`;
   const select = $('#rm-tool-project', dialog), go = $('[data-project-go]', dialog);
   if (select && go) {
    select.onchange = () => go.disabled = !select.value;
    go.onclick = () => { if (select.value) location.href = deep(select.value, step, t.id); };
   }
   dialog.querySelector('a[href^="#/"]')?.addEventListener('click', () => dialog.close());
   trigger = button;
   dialog.showModal();
  });
 };

 const optionsForm = R.treatForm, readOptions = R.readTreat;
 window.RMTreatmentForm = {html: optionsForm, read: readOptions};
 window.RMToolUpload = (endpoint, file, session, onProgress) => upload(endpoint, file, session, onProgress);

 async function upload(endpoint, file, session, onProgress) {
  return new Promise((resolve, reject) => {
   const x = new XMLHttpRequest(); x.open('POST', endpoint);
   x.setRequestHeader('X-Filename', encodeURIComponent(file.name)); if (session) x.setRequestHeader('X-Sessao', session);
   x.upload.onprogress = e => e.lengthComputable && onProgress(e.loaded / e.total);
   x.onload = () => { let d = {}; try { d = JSON.parse(x.responseText); } catch (e) {} x.status === 200 ? resolve(d) : reject(Error(d.erro || 'Falha no envio (HTTP ' + x.status + ').')); };
   x.onerror = () => reject(Error('O app local não respondeu.'));
   x.send(file);
  });
 }
 const media = (rel, name) => '/ferramentas/arquivo/' + (rel + '/' + name).split('/').map(encodeURIComponent).join('/');

 routes['/ferramenta/tratamento'] = async () => {
  const s = await api('/api/tratamento/padrao');
  $('#view').innerHTML = `<div class="page-h"><div><h1>Tratamento de áudio</h1><p>Recebe áudios avulsos e entrega cópias com o silêncio das bordas aparado e o ruído reduzido. Os originais ficam intactos ao lado.</p></div><a class="btn" href="#/ferramentas">← Ferramentas</a></div>
   <section class="card"><label class="f">Áudios (WAV, MP3, M4A…)<input type="file" id="ta-files" multiple accept="audio/*,video/*"></label>${optionsForm(s)}
   <button class="btn pri" id="ta-go" disabled>Tratar áudios</button><p class="small mute">Salva em Ferramentas/Tratamento de audio/&lt;data&gt; dentro da pasta principal.</p><div id="ta-progress" hidden></div><div id="ta-result"></div></section>`;
  const input = $('#ta-files'), go = $('#ta-go');
  input.onchange = () => go.disabled = !input.files.length;
  go.onclick = async () => {
   go.disabled = true; let session = '', names = [];
   const box = $('#ta-progress'); box.hidden = false;
   try {
    for (const [i, f] of [...input.files].entries()) {
     box.innerHTML = `<div class="rm-progress"><div class="rm-phase">Enviando ${i + 1} de ${input.files.length}: ${esc(f.name)}</div><div class="rm-bar"><i style="width:0"></i></div></div>`;
     const d = await upload('/api/ferramentas/tratamento/enviar', f, session, p => box.querySelector('i').style.width = Math.round(p * 100) + '%');
     session = d.sessao; names.push(d.arquivo);
    }
    const job = await post('/api/ferramentas/tratamento/processar', {sessao: session, arquivos: names, opcoes: readOptions($('#view'))});
    R.watch(job, box, {onDone: r => `${R.pathActions(r.pasta)}${r.arquivos.map(a => `<div class="card" style="margin-top:8px"><b>${esc(a.original)}</b>
       <p class="small">${a.duracao_antes_s.toFixed(2)} s → ${a.duracao_depois_s.toFixed(2)} s · início −${a.removido_inicio_ms} ms · fim −${a.removido_fim_ms} ms${a.ruido_reduzido ? ' · ruído reduzido' : ''}${a.sem_fala_detectada ? ' · <span style="color:var(--warn)">fala não detectada: bordas mantidas</span>' : ''}</p>
       <div class="row" style="gap:12px"><label class="f">Original<audio controls preload="none" src="${media(r.relativo, a.original)}"></audio></label><label class="f">Tratado<audio controls preload="none" src="${media(r.relativo, a.tratado)}"></audio></label></div></div>`).join('')}`, onError: () => go.disabled = false});
   } catch (e) { box.innerHTML = `<p class="rm-err">${esc(e.message)}</p>`; go.disabled = false; }
  };
 };

 routes['/ferramenta/separacao'] = async () => {
  const d = await api('/api/ferramentas'); const t = d.ferramentas.find(x => x.id === 'separacao');
  $('#view').innerHTML = `<div class="page-h"><div><h1>Separação de voz e trilha</h1><p>${esc(t.recebe)} Entrega: ${esc(t.entrega)}</p></div><a class="btn" href="#/ferramentas">← Ferramentas</a></div>
   <section class="card">${t.disponivel ? '' : `<div class="banner warn" style="display:block"><b>Componente não instalado</b><p>${esc(t.aviso)}</p><p class="small">Enquanto isso, se você tiver a trilha em arquivo separado, use “Trilha separada” na etapa Validação e entrega do fluxo completo.</p></div>`}
   <label class="f">Arquivo<input type="file" id="sp-file" accept="audio/*,video/*" ${t.disponivel ? '' : 'disabled'}></label><button class="btn pri" id="sp-go" disabled>Separar</button><div id="sp-progress" hidden></div></section>`;
  const input = $('#sp-file'), go = $('#sp-go'); input.onchange = () => go.disabled = !input.files.length || !t.disponivel;
  go.onclick = async () => {
   go.disabled = true; const box = $('#sp-progress'); box.hidden = false;
   try {
    const f = input.files[0]; box.innerHTML = `<div class="rm-progress"><div class="rm-phase">Enviando ${esc(f.name)}</div><div class="rm-bar"><i></i></div></div>`;
    const up = await upload('/api/ferramentas/separacao/enviar', f, '', p => box.querySelector('i').style.width = Math.round(p * 100) + '%');
    const job = await post('/api/ferramentas/separacao/processar', {sessao: up.sessao, arquivo: up.arquivo});
    R.watch(job, box, {onDone: r => `${R.pathActions(r.pasta)}<div class="row" style="gap:12px"><label class="f">Voz<audio controls src="${media(r.relativo, r.voz)}"></audio></label><label class="f">Trilha<audio controls src="${media(r.relativo, r.trilha)}"></audio></label></div>`, onError: () => go.disabled = false});
   } catch (e) { box.innerHTML = `<p class="rm-err">${esc(e.message)}</p>`; go.disabled = false; }
  };
 };

 // A navegação principal tem só três seções (VSL / Demandas, Ajustes, Ferramentas avulsas): nada é injetado na barra lateral.
})();
