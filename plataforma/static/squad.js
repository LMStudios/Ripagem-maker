/* Demandas do Squad Ripagens: lista do editor, material da VSL e botões de etapa.
   As regras dos botões seguem o site do Squad; o servidor local confere tudo de novo antes de gravar. */
(() => {
  if (typeof routes === 'undefined') return;
  const TZ = 'America/Sao_Paulo';
  const ACTIONS = {
    iniciar: 'Iniciar edição', enviar_revisao: 'Enviar p/ revisão', concluir_alteracoes: 'Concluí as alterações',
    subir_vturb: 'Subir no VTURB', corrigir_previsao: 'Corrigir previsão'
  };
  const downloads = {};  // task id -> job id em andamento
  const failed = {};  // task id -> erro do último download
  const preparing = (() => { try { return JSON.parse(sessionStorage.getItem('rm.squad.preparing') || '{}') || {}; } catch (e) { return {}; } })();
  const savePreparing = () => sessionStorage.setItem('rm.squad.preparing', JSON.stringify(preparing));
  let data = null, filter = 'hoje', scope = 'minhas', timer = null, polling = false;

  const usd = n => '$' + (Number.isInteger(Number(n)) ? Number(n) : Number(n).toFixed(2));
  const day = d => d ? d.split('-').reverse().slice(0, 2).join('/') : '';
  const when = iso => { if (!iso) return '—'; const d = new Date(iso); if (isNaN(d)) return '—'; return d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit', timeZone: TZ }) + ' às ' + d.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit', timeZone: TZ }); };
  const mb = n => n ? (n / 1048576).toFixed(n > 1073741824 ? 0 : 1) + ' MB' : '';
  const link = (href, text) => /^https?:\/\//i.test(href || '') ? `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(text)}</a>` : '';

  function priceTable(pt, title) {
    if (!pt || !(pt.quantities || []).length) return '';
    const rows = pt.quantities.map((q, i) => { const u = Number(pt.unit_prices?.[i] || 0); return `<tr><td>${q} ${Number(q) === 1 ? 'pote' : 'potes'}</td><td class="mono">${usd(u)}</td><td class="mono">${usd(Math.round(q * u * 100) / 100)}</td></tr>`; }).join('');
    return `<div class="sq-price"><div class="row"><b>${esc(title || 'Tabela de preço')}</b><span class="sp"></span><span class="chip warn">${esc(pt.name || '')}</span></div><table class="t"><tr><th>Qtd de potes</th><th>Valor do pote</th><th>Valor total</th></tr>${rows}</table></div>`;
  }

  /* ------------------------------------------------------------------ login */
  function loginHTML(message) {
    return `<section class="sq-connect"><div class="sq-connect-card">
      <header class="sq-connect-brand"><img src="/static/assets/app-icon.png" alt="" width="40" height="40"><span class="sq-connect-plus" aria-hidden="true">+</span><span class="sq-connect-mark" aria-hidden="true">S</span>
        <span class="sq-connect-names"><b>Squad Ripagens</b><small>integração do Ripagem Maker</small></span></header>
      <h1>Conecte sua conta do Squad</h1>
      <p class="sq-connect-lead">Suas demandas chegam direto no app, e cada uma já vira um projeto configurado.</p>
      <ul class="sq-connect-perks">
        <li><span><b>Demandas do dia</b> logo na primeira tela</span></li>
        <li><span><b>VSL baixada num clique</b>, do CDN ou do Drive</span></li>
        <li><span><b>Projeto pré-configurado</b> com produto e tabela de preço da task</span></li>
        <li><span><b>Etapas avançadas</b> sem abrir o site do Squad</span></li></ul>
      <form id="sq-login" class="sq-connect-form">
        <label>E-mail do Squad<input type="email" name="email" autocomplete="username" maxlength="254" required></label>
        <label>Senha<input type="password" name="senha" autocomplete="current-password" maxlength="200" required></label>
        <p class="sq-connect-msg" role="alert" ${message ? '' : 'hidden'}>${esc(message || '')}</p>
        <button class="sq-connect-btn" type="submit">Entrar no Squad</button>
      </form>
      <p class="sq-connect-foot">Use o mesmo e-mail e senha do site do Squad. A sessão fica salva no cofre deste computador e nada muda no Squad.</p>
    </div></section>`;
  }
  function bindLogin(after) {
    const form = $('#sq-login'); if (!form) return;
    form.email.focus();
    form.onsubmit = async e => {
      e.preventDefault();
      const btn = form.querySelector('button'), msg = form.querySelector('[role=alert]');
      btn.disabled = true; btn.textContent = 'Entrando…'; msg.hidden = true;
      try { await post('/api/squad/entrar', { email: form.email.value, senha: form.senha.value }); after(); }
      catch (error) { msg.textContent = error.message; msg.hidden = false; btn.disabled = false; btn.textContent = 'Entrar no Squad'; form.senha.select(); }
    };
  }

  /* ------------------------------------------------------------------ cartões */
  const fatiador = query => '/fatiador?' + new URLSearchParams(query);
  // Ripagem e otimização começam pela tela da VSL (mesmo caminho da tela inicial); a previsão vem depois da transcrição.
  const STARTS_IN_VSL = ['ripagem', 'otimizacao'];
  const entryFor = type => type === 'otimizacao' ? 'otimizacao' : 'novo';
  function materialHTML(t) {
    const m = t.material || {}, job = downloads[t.id], project = m.projeto;
    const external = `<a class="btn sm ghost" href="${fatiador({ squad: t.id, vsl: 'externa', inicio: entryFor(t.task_type) })}">Usar VSL baixada por fora</a>`;
    if (job) return `<div class="sq-mat" data-job="${job}"><div class="small mute" data-step>Preparando download…</div><div class="bar ind"><i></i></div><button class="btn sm ghost" data-cancel="${job}">Cancelar</button></div>`;
    if (t.status === 'a_iniciar') return `<div class="sq-mat sq-mat-quiet"><p class="small mute">${STARTS_IN_VSL.includes(t.task_type)
      ? 'Ao iniciar a edição, o app abre a tela da VSL, baixa e transcreve. A previsão para o Squad é pedida quando a transcrição termina, já com as menções contadas.'
      : `Ao iniciar a edição, o projeto nasce com os dados desta task${m.link ? ' e o app pergunta se pode baixar a VSL' : ''}.`}</p></div>`;
    if (project) {
      // Link da VSL corrigido no Squad depois do download: o projeto foi feito com a versão anterior.
      const stale = project.pronto && m.baixado && m.desatualizado
        ? `<p class="small warn-text">O link da VSL mudou no Squad depois do download: este projeto usa a versão anterior. Baixe a nova e comece outra ripagem se precisar.</p>
          <button class="btn sm ghost" data-download="${t.id}">Baixar versão nova</button>` : '';
      const startAgain = project.pronto && m.baixado && !m.desatualizado
        ? `<a class="btn sm ghost" href="${fatiador({ squad: t.id, inicio: entryFor(t.task_type) })}">Outra ripagem desta task</a>` : '';
      return `<div class="sq-mat"><div class="row"><span class="chip ok">${project.pronto ? 'Projeto criado' : 'Projeto em preparação'}</span>
        <span class="small mute">${project.pronto ? 'Com o nome e a configuração desta task.' : 'A transcrição está em andamento.'}</span><span class="sp"></span>
        ${project.pronto ? `<a class="btn sm pri" href="${fatiador({ trabalho: project.pasta })}">Abrir projeto →</a>` : ''}</div>${stale}${startAgain}</div>`;
    }
    const error = failed[t.id] ? `<p class="small warn-text">${esc(failed[t.id])}</p>` : '';
    if (m.baixado) {
      return `<div class="sq-mat"><div class="small"><span class="chip ok">VSL baixada</span> ${esc(m.arquivo)} <span class="mute">${mb(m.tamanho)}</span></div>
        ${m.desatualizado ? '<p class="small warn-text">O link da VSL mudou no Squad depois do download. Baixe de novo para usar a versão atual.</p>' : ''}${error}
        <div class="row"><a class="btn sm pri" href="${fatiador({ squad: t.id, inicio: entryFor(t.task_type) })}">Começar ripagem →</a>
        <button class="btn sm ghost" data-download="${t.id}">${m.desatualizado ? 'Baixar versão nova' : 'Baixar de novo'}</button></div></div>`;
    }
    if (!m.link) return `<div class="sq-mat"><p class="small warn-text">${esc(m.aviso || 'A task não tem link da VSL.')}</p><div class="row">${external}</div></div>`;
    return `<div class="sq-mat">${error}<div class="row"><button class="btn sm pri" data-download="${t.id}">Baixar VSL</button>${external}<span class="small mute sq-link" title="${esc(m.link)}">${esc(m.origem || m.link)}</span></div></div>`;
  }

  function localResult(t) {
    const run = preparing[t.id];
    if (!run) return '';
    if (run.error) return `<p class="small warn-text" role="alert">${esc(run.error)}</p>`;
    if (run.pasta) return `<p><a class="btn sm pri" href="${fatiador({ trabalho: run.pasta })}">Abrir projeto →</a></p>`;
    if (run.outputs) return run.outputs.map(v => `<div><p class="small">${esc(v.nomenclatura)}</p>
      ${v.arquivo ? `<a class="btn sm ghost" href="/media/out/${encodeURIComponent(v.arquivo)}?dl=1">Baixar vídeo</a>` : ''}
      ${v.xml ? `<a class="btn sm ghost" href="/media/out/${encodeURIComponent(v.xml)}?dl=1">Salvar XML</a>` : ''}
      ${v.aviso_pitch ? `<p class="small warn-text">${esc(v.aviso_pitch)}</p>` : ''}</div>`).join('');
    return `<p class="small" role="status">${esc(run.step || 'Preparando a task…')}</p>
      <progress max="100" value="${Number(run.percent) || 0}"></progress>
      ${run.transcricao ? '' : '<button class="btn sm ghost" data-stop-local>Cancelar</button>'}`;
  }

  function preparationHTML(t) {
    const type = t.task_type;
    if (!t.pode_preparar || !['ml', 'otimizacao', 'ripagem'].includes(type)) return '';
    const ml = type === 'ml';
    const cuts = t.ml_cut || {};
    const clip = (part, title) => `<p class="small"><b>${title}</b> ${link(part?.link, 'Abrir VSL') || 'Sem link'} · ${esc(part?.from || 'Começo')} → ${esc(part?.to || 'Fim')}</p>`;
    const canStart = ml ? cuts.start?.link && cuts.end?.link
      : t.material?.link && !t.material?.projeto && (type !== 'ripagem' || t.funnel || t.name?.includes(' - '));
    const run = preparing[t.id];
    const busy = run && !run.error && !run.outputs && !run.pasta;
    const label = ml ? 'Montar ML' : type === 'otimizacao' ? 'Preparar otimização' : 'Preparar ripagem';
    return `<div class="sq-mat">
      ${ml ? clip(cuts.start, 'VSL do início') + clip(cuts.end, 'VSL do fim') : ''}
      ${canStart ? `<div class="row">
        ${ml ? `<label>Entrega<select data-ml-delivery><option value="video">Vídeo</option><option value="ambos">Vídeo + XML</option><option value="xml">XML</option></select></label>
        <label><input type="checkbox" data-ml-validate ${t.pitch_curto ? '' : 'checked'}> Conferir vídeo e detectar pitch</label>` : ''}
        <button class="btn sm pri" data-start-local ${busy ? 'disabled' : ''}>${label}</button>
      </div>` : ''}
      <div data-local-result>${localResult(t)}</div>
    </div>`;
  }

  function cardHTML(t) {
    const p = t.prevision || {}, corr = (t.prevision_corrections || {}).edicao;
    const late = t.atrasada ? '<span class="chip err">Atrasada</span>' : t.hoje ? '<span class="chip warn">Hoje</span>' : '';
    const alter = (t.status === 'revisado' || t.status === 'em_ajustes') && t.comments_count > 0;
    const info = [
      t.deadline && `<span>Prazo <b>${day(t.deadline)}</b></span>`,
      p.expectedDelivery && t.status === 'em_edicao' && `<span>Entrega p/ revisão <b>${when(p.expectedDelivery)}</b>${corr ? ' <span class="chip">corrigida</span>' : ''}</span>`,
      t.copy && `<span>Copy <b>${esc(t.copy)}</b></span>`,
      (t.editores || []).filter(Boolean).length > 1 && `<span>Editores <b>${esc(t.editores.filter(Boolean).join(', '))}</b></span>`,
    ].filter(Boolean).join('');
    const links = [link(t.vsl_link, 'VSL'), link(t.task_link, 'Task'), link(t.frame_link, 'Frame.io'), link(t.drive_link, 'Drive')].filter(Boolean).join(' · ');
    return `<article class="card sq-card" data-task="${t.id}">
      <div class="row sq-top"><h3>${esc(t.name)}</h3><span class="sp"></span>${late}${t.tipo_nome ? `<span class="chip lead">${esc(t.tipo_nome)}</span>` : ''}<span class="chip sq-st" data-st="${esc(t.status)}">${esc(t.status_nome)}</span></div>
      ${info ? `<div class="sq-info small">${info}</div>` : ''}
      ${t.creation_obs ? `<p class="sq-obs small"><b>Obs do gestor:</b> ${esc(t.creation_obs)}</p>` : ''}
      ${t.status === 'em_ajustes' && t.review_note ? `<p class="sq-obs small"><b>Nota da revisão:</b> ${esc(t.review_note)}</p>` : ''}
      ${alter && !t.alterations_completed ? `<p class="banner warn small">${t.comments_count} ${t.comments_count === 1 ? 'alteração solicitada' : 'alterações solicitadas'}. Veja os comentários no Frame.io, ajuste a VSL e suba a versão corrigida antes de prosseguir.</p>` : ''}
      ${t.price_table ? `<p class="small mute">Tabela de preço: <b>${esc(t.price_table.name || '')}</b></p>` : ''}
      ${t.nome_final ? `<p class="small"><b>Nome da entrega</b> ${esc(t.nome_final)}</p>` : ''}
      ${t.nome_faltando?.length ? `<p class="small mute">A confirmar no Squad · ${t.nome_faltando.map(esc).join(', ')}</p>` : ''}
      ${preparationHTML(t)}
      ${t.task_type !== 'ml' ? materialHTML(t) : ''}
      <div class="row sq-actions">${(t.acoes || []).map(a => `<button class="btn sm ${a === 'corrigir_previsao' ? 'ghost' : ''}" data-action="${a}">${ACTIONS[a]}</button>`).join('')}<span class="sp"></span>${links ? `<span class="small">${links}</span>` : ''}</div>
    </article>`;
  }

  const visible = () => (data?.tasks || []).filter(t => filter === 'todas' || t.hoje || t.atrasada || t.status !== 'a_iniciar' || !t.deadline);

  function listHTML(compact) {
    const list = compact ? visible().slice(0, 4) : visible();
    if (!list.length) return `<div class="empty">${filter === 'hoje' && data.tasks.length ? 'Nada para hoje. Veja todas as suas demandas.' : 'Nenhuma demanda sua no Squad agora.'}</div>`;
    return list.map(cardHTML).join('');
  }

  /* ------------------------------------------------------------------ carregamento */
  async function load(requestedScope = 'minhas') {
    data = await api('/api/squad/demandas?escopo=' + encodeURIComponent(requestedScope));
    for (const t of data.tasks) if (t.material?.baixando && !downloads[t.id]) downloads[t.id] = t.material.baixando;
    return data;
  }

  async function startDownload(id, refresh) {
    const job = await post(`/api/squad/task/${id}/baixar`);
    downloads[id] = job.id; delete failed[id];
    refresh(); pendingBox();
  }

  function bindCards(container, refresh) {
    container.onclick = async e => {
      const b = e.target.closest('button'); if (!b) return;
      const card = b.closest('[data-task]'), task = card && data.tasks.find(t => t.id === card.dataset.task);
      if (b.hasAttribute('data-start-local') && task) {
        const entrega = card.querySelector('[data-ml-delivery]')?.value;
        const validar = entrega !== 'xml' && !!card.querySelector('[data-ml-validate]')?.checked;
        if (!entrega && !confirm('Baixar a VSL e enviar o áudio ao serviço de transcrição configurado?')) return;
        b.disabled = true;
        try {
          const result = await post('/api/squad/iniciar', {id: task.id, opcoes: entrega ? {entrega, validar} : {}});
          preparing[task.id] = {job: result.job.id};
          savePreparing();
          refresh();
        } catch (error) { toast(error.message, true); b.disabled = false; }
      } else if (b.hasAttribute('data-stop-local') && task) {
        const run = preparing[task.id];
        if (run?.job && !run.transcricao) await post('/api/ml/job/' + encodeURIComponent(run.job) + '/cancelar').catch(e => toast(e.message, true));
      } else if (b.dataset.download) {
        b.disabled = true;
        try { await startDownload(b.dataset.download, refresh); }
        catch (error) { toast(error.message, true); b.disabled = false; }
      } else if (b.dataset.cancel) {
        await post(`/api/ml/job/${b.dataset.cancel}/cancelar`).catch(() => { });
      } else if (b.dataset.action === 'iniciar' && task && STARTS_IN_VSL.includes(task.task_type)) {
        b.disabled = true;
        try { const r = await post('/api/esteira/squad', {id: task.id}); location.hash = '#/vsl?id=' + encodeURIComponent(r.id); }
        catch (error) { toast(error.message, true); b.disabled = false; }
      } else if (b.dataset.action && task) {
        openAction(task, b.dataset.action, refresh);
      }
    };
  }

  async function watchLocalTasks(refresh) {
    for (const task of data.tasks) {
      const run = preparing[task.id];
      if (!run || run.error || run.pasta || run.outputs) continue;
      try {
        if (run.transcricao) {
          const status = await api('/status/' + encodeURIComponent(run.transcricao));
          run.step = status.step;
          run.percent = status.pct;
          if (status.status === 'done') run.pasta = status.folder;
          if (status.status === 'error') run.error = status.step || 'A transcrição falhou.';
        } else {
          const job = await api('/api/ml/job/' + encodeURIComponent(run.job));
          run.step = job.step;
          run.percent = (job.pct || 0) * 100;
          if (job.status === 'concluido') {
            run.pasta = job.result?.pasta;
            run.transcricao = job.result?.transcricao;
            if (!run.pasta && !run.transcricao) run.outputs = job.result?.versoes || [];
          }
          if (job.status === 'erro' || job.status === 'cancelado') run.error = job.error || 'Tarefa cancelada.';
        }
      } catch (error) {
        if (/não encontrad|rota inválida/i.test(error.message)) run.error = 'A preparação foi interrompida. Você pode tentar novamente.';
      }
      const result = document.querySelector(`[data-task="${CSS.escape(task.id)}"] [data-local-result]`);
      if (result) result.innerHTML = localResult(task);
      if (run.error || run.pasta || run.outputs) { savePreparing(); refresh(); }
    }
  }

  function watchDownloads(refresh) {
    clearInterval(timer);
    if (!Object.keys(downloads).length && !Object.keys(preparing).length) return;
    timer = setInterval(async () => {
      if (!document.querySelector('.sq-card')) { clearInterval(timer); return; }
      if (polling || !data) return;
      polling = true;
      try { await watchLocalTasks(refresh); } finally { polling = false; }
      for (const [task, id] of Object.entries(downloads)) {
        let job; try { job = await api('/api/ml/job/' + id); } catch (e) { continue; }
        const box = document.querySelector(`[data-job="${id}"]`);
        if (box) { box.querySelector('[data-step]').textContent = job.step || ''; const bar = box.querySelector('.bar'); bar.classList.toggle('ind', !job.pct); bar.querySelector('i').style.width = Math.round((job.pct || 0) * 100) + '%'; }
        if (!['na_fila', 'executando'].includes(job.status)) {
          delete downloads[task];
          if (job.status === 'erro') { failed[task] = job.error || 'Não foi possível baixar a VSL.'; toast(failed[task] + ' Você pode usar uma VSL baixada por fora.', true); }
          if (job.status === 'concluido') toast('VSL baixada. O projeto está pronto para ripar.');
          refresh(true);
        }
      }
    }, 1500);
  }

  /* ------------------------------------------------------------------ telas */
  async function page() {
    clearInterval(timer);
    const view = $('#view');
    view.innerHTML = `<div class="page-h"><div><h1>Demandas do Squad</h1><p>Suas tasks do Squad Ripagens: baixe a VSL, comece a ripagem e avance as etapas sem sair do app.</p></div><span id="sq-account"></span></div><div id="sq-body"><div class="empty">Carregando…</div></div>`;
    const status = await api('/api/squad/status').catch(e => ({ conectado: false, mensagem: e.message }));
    if (!status.conectado) {
      if (status.estado === 'indisponivel') { $('#sq-body').innerHTML = `<div class="banner err">${esc(status.mensagem)}</div>`; return; }
      view.innerHTML = loginHTML(status.estado === 'desconectado' ? '' : status.mensagem);
      bindLogin(page); return;
    }
    const refresh = async (reload) => {
      if (reload) { try { await load(scope); } catch (error) { if (error.message) toast(error.message, true); } }
      const body = $('#sq-body'); if (!body || !data) return;
      body.innerHTML = `${data.aviso ? `<div class="banner warn">${esc(data.aviso)}</div>` : ''}
        <div class="row sq-filter"><div class="seg" role="group" aria-label="Filtro">
          <button class="btn sm ${filter === 'hoje' ? 'pri' : 'ghost'}" data-filter="hoje">Hoje e em andamento</button>
          <button class="btn sm ${filter === 'todas' ? 'pri' : 'ghost'}" data-filter="todas">Todas (${data.tasks.length})</button></div>
          <span class="sp"></span><label>Escopo <select id="sq-scope"><option value="minhas" ${scope === 'minhas' ? 'selected' : ''}>Minhas demandas</option><option value="todas" ${scope === 'todas' ? 'selected' : ''}>Todas em andamento</option></select></label><button class="btn sm ghost" id="sq-reload">Atualizar</button></div>
        <div id="sq-list" class="sq-list">${listHTML(false)}</div>`;
      body.querySelectorAll('[data-filter]').forEach(b => b.onclick = () => { filter = b.dataset.filter; refresh(); });
      $('#sq-scope').onchange = e => { scope = e.target.value; filter = 'todas'; refresh(true); };
      $('#sq-reload').onclick = () => refresh(true);
      bindCards($('#sq-list'), refresh);
      watchDownloads(refresh);
    };
    $('#sq-account').innerHTML = `<span class="chip">Squad · ${esc(status.perfil?.nome || '')}</span> <button class="btn sm ghost" id="sq-logout">Sair do Squad</button>`;
    $('#sq-logout').onclick = async () => { await post('/api/squad/sair').catch(() => { }); data = null; page(); };
    try { await load(scope); } catch (error) { $('#sq-body').innerHTML = `<div class="banner err">${esc(error.message)}</div>`; return; }
    refresh();
    // Mudanças feitas no site (gestor, copy) aparecem sem precisar recarregar.
    const auto = setInterval(() => { if (!$('#sq-list')) { clearInterval(auto); return; } if (!document.hidden && !document.querySelector('dialog[open]')) refresh(true); }, 60000);
  }
  routes['/squad'] = page;

  // Tela da VSL (esteira.js): previsão da task depois da transcrição.
  window.RMSquad = {
    async task(id) {
      const found = (data?.tasks || []).find(t => t.id === id);
      if (found) return found;
      return (await load()).tasks.find(t => t.id === id) || null;
    },
    async previsao(id, defaults, onDone) {
      const task = await this.task(id);
      if (!task) throw Error('Task não encontrada no Squad. Confira se ela ainda está com você.');
      if (task.status !== 'a_iniciar') { onDone?.({status: task.status}); return; }
      openAction(task, 'iniciar', () => {}, {defaults, noDownload: true, onDone});
    }
  };

  // Painel: as demandas do dia aparecem primeiro.
  const home = routes['/'];
  routes['/'] = async (...args) => {
    await home(...args);
    pendingBox();
    const anchor = $('#view .page-h'); if (!anchor) return;
    const box = document.createElement('section'); box.className = 'card sq-home'; box.id = 'sq-home';
    box.innerHTML = '<div class="row"><h2>Demandas de hoje · Squad</h2><span class="sp"></span><a class="btn sm ghost" href="#/squad">Ver todas</a></div><div class="small mute">Carregando…</div>';
    anchor.after(box);
    const status = await api('/api/squad/status').catch(() => ({ conectado: false, estado: 'indisponivel' }));
    if (!document.body.contains(box)) return;
    if (!status.conectado) {
      box.innerHTML = status.estado === 'indisponivel'
        ? '<div class="row"><h2>Demandas do Squad</h2></div><p class="small mute">Squad fora do ar ou sem internet agora.</p>'
        : '<div class="row"><h2>Demandas do Squad</h2><span class="sp"></span><a class="btn sm pri" href="#/squad">Conectar ao Squad</a></div><p class="small mute">Entre com sua conta do Squad para ver as demandas do dia e baixar a VSL aqui mesmo.</p>';
      return;
    }
    const refresh = async reload => {
      if (reload) { try { await load(); } catch (e) { return; } }
      const list = box.querySelector('.sq-list'); if (!list) return;
      list.innerHTML = listHTML(true); watchDownloads(refresh);
    };
    try { await load(); } catch (error) { box.querySelector('.small').textContent = error.message; return; }
    filter = 'hoje';
    box.innerHTML = `<div class="row"><h2>Demandas de hoje · Squad</h2><span class="sp"></span><a class="btn sm ghost" href="#/squad">Ver todas (${data.tasks.length})</a></div><div class="sq-list">${listHTML(true)}</div>`;
    bindCards(box.querySelector('.sq-list'), refresh);
    watchDownloads(refresh);
  };

  /* ------------------------------------------------------------------ Projetos recentes */
  let pendingTimer = null, pendingGen = 0;
  function pendingRow(i) {
    const loading = i.estado === 'baixando', pct = Math.round((i.pct || 0) * 100);
    return `<div class="sq-pend"><div class="sq-pend-main"><div><b>${esc(i.nome)}</b> <span class="chip sq-chip">Squad</span>${i.tipo_nome ? ` <span class="chip lead">${esc(i.tipo_nome)}</span>` : ''}</div>
      <div class="small mute">${loading ? esc(i.step || 'Baixando material…') : `VSL baixada · ${esc(i.arquivo || '')}`}</div>
      ${loading ? `<div class="bar ${pct ? '' : 'ind'}"><i style="width:${pct}%"></i></div>` : ''}</div>
      ${loading ? '<span class="chip run">Baixando material…</span>' : `<a class="btn sm pri" href="${fatiador({ squad: i.task_id, inicio: entryFor(i.tipo) })}">Começar ripagem →</a>`}</div>`;
  }
  async function pendingBox() {
    // Só a consulta mais recente atualiza o painel e agenda a próxima.
    clearTimeout(pendingTimer);
    const gen = ++pendingGen;
    const heading = [...document.querySelectorAll('#view h2')].find(h => /projetos recentes/i.test(h.textContent));
    if (!heading) return;
    let d; try { d = await api('/api/squad/pendentes'); } catch (e) { return; }
    if (gen !== pendingGen || !document.body.contains(heading)) return;
    let box = document.getElementById('sq-pending');
    // "Nenhum projeto ainda" some enquanto houver demanda baixando ou pronta.
    const empty = heading.closest('section')?.querySelector('.empty');
    if (empty) empty.hidden = !!d.itens.length;
    if (!d.itens.length) { box?.remove(); return; }
    if (!box) {
      box = document.createElement('div'); box.id = 'sq-pending'; box.className = 'sq-pending';
      const head = heading.closest('.row') || heading;
      head.after(box);
    }
    box.innerHTML = d.itens.map(pendingRow).join('');
    clearTimeout(pendingTimer);
    if (d.itens.some(i => i.estado === 'baixando')) pendingTimer = setTimeout(pendingBox, 1500);
  }

  /* ------------------------------------------------------------------ botões de etapa */
  const yesNo = (name, label) => `<fieldset class="sq-yn"><legend>${label} <span class="req">*</span></legend>
    <label><input type="radio" name="${name}" value="sim"> Sim</label><label><input type="radio" name="${name}" value="nao"> Não</label></fieldset>`;
  const choice = (name, label, opts) => `<fieldset class="sq-yn"><legend>${label} <span class="req">*</span></legend>${opts.map(([v, t]) => `<label><input type="radio" name="${name}" value="${v}"> ${t}</label>`).join('')}</fieldset>`;
  const radio = (form, name) => form.querySelector(`[name="${name}"]:checked`)?.value ?? null;

  function pitchRow(p = {}) {
    return `<div class="row sq-pitch"><input type="text" name="plabel" placeholder="Rótulo (ex: Pitch 6 potes)" value="${esc(p.label || '')}"><input type="text" name="ptime" class="mono" placeholder="HH:MM:SS:FF" inputmode="numeric" value="${esc(p.time || '')}"><button type="button" class="btn sm ghost" data-rm aria-label="Remover pitch">✕</button></div>`;
  }

  const FORMS = {
    iniciar: t => ({
      title: 'Previsão da task', submit: 'Continuar',
      html: `${priceTable(t.price_table, 'Atenção aos valores dos potes')}
        ${yesNo('potChange', 'Troca de potes?')}${yesNo('needsMaterial', 'Precisa gerar material?')}
        <label class="f" data-note hidden>Qual material precisa gerar?<textarea name="materialNote" rows="2" placeholder="Ex: novas vinhetas, cards, animações..."></textarea></label>
        ${yesNo('usageChange', 'Troca de modo de uso?')}
        ${choice('complexity', 'Classificação da task', [['simples', 'Simples'], ['complexa', 'Complexa']])}
        <div class="row"><label class="f">Quantidade de menções *<input type="number" name="mentionsCount" min="0" step="1" placeholder="0"><small class="sq-count" data-count role="status"></small></label>
        <label class="f">Entrega para revisão * <small class="mute">(horário de Brasília)</small><input type="datetime-local" name="expectedDelivery"></label></div>
        <label class="f">Obs<textarea name="obs" rows="2" placeholder="Ex: faltou material do cliente, vou precisar de mais tempo na parte X..."></textarea></label>`,
      bind: (form, defaults = {}) => {
        form.querySelectorAll('[name=needsMaterial]').forEach(r => r.onchange = () => { form.querySelector('[data-note]').hidden = radio(form, 'needsMaterial') !== 'sim'; });
        // Já respondido antes de começar a VSL: vem marcado, o editor confere.
        if (['sim', 'nao'].includes(defaults.usageChange)) form.querySelector(`[name=usageChange][value=${defaults.usageChange}]`).checked = true;
        countMentions(t, form);
      },
      read: form => {
        if (!radio(form, 'potChange') || !radio(form, 'needsMaterial') || !radio(form, 'usageChange')) throw Error('Responda: Troca de potes, Precisa gerar material, Troca de modo de uso');
        if (form.mentionsCount.value.trim() === '') throw Error('Informe a quantidade de menções (pode ser 0)');
        if (!radio(form, 'complexity')) throw Error('Classifique a task: Simples ou Complexa');
        if (!form.expectedDelivery.value) throw Error('Informe a data e o horário de entrega para revisão');
        return { potChange: radio(form, 'potChange'), needsMaterial: radio(form, 'needsMaterial'), materialNote: form.materialNote.value, usageChange: radio(form, 'usageChange'), complexity: radio(form, 'complexity'), mentionsCount: form.mentionsCount.value, expectedDelivery: form.expectedDelivery.value, obs: form.obs.value };
      },
      confirm: d => `<p>Verifique se preencheu tudo certinho. Essa previsão fica visível para os gestores e copys.</p><div class="sq-confirm"><small>Previsão de entrega para revisão</small><b>${esc(d.expectedDelivery.replace('T', ' ').split(' ').map((x, i) => i ? x : x.split('-').reverse().join('/')).join(' às '))} BRT</b><small>Classificação: ${d.complexity === 'simples' ? 'Simples' : 'Complexa'}</small></div>${d.obs.trim() ? `<p class="small"><b>Sua obs:</b> ${esc(d.obs)}</p>` : ''}`,
      done: 'Iniciar edição'
    }),
    corrigir_previsao: t => ({
      title: 'Corrigir previsão', submit: 'Corrigir previsão',
      html: `<p class="small mute">Previsão atual: <b>${when(t.prevision?.expectedDelivery)}</b>. A correção só pode ser feita uma vez, com justificativa, e o grupo é avisado.</p>
        <label class="f">Nova entrega para revisão * <small class="mute">(horário de Brasília)</small><input type="datetime-local" name="newDelivery"></label>
        <label class="f">Motivo da correção * <small class="mute">(mínimo 10 caracteres)</small><textarea name="reason" rows="3"></textarea></label>`,
      read: form => {
        if (!form.newDelivery.value) throw Error('Informe a nova data e horário de entrega.');
        if (form.reason.value.trim().length < 10) throw Error('Explique o motivo da correção (mínimo 10 caracteres).');
        return { newDelivery: form.newDelivery.value, reason: form.reason.value };
      }
    }),
    enviar_revisao: t => ({
      title: 'Enviar para revisão', submit: 'Continuar',
      html: `<label class="f">Link do Frame.io *<input type="url" name="frame_link" placeholder="https://frame.io/r/..." value="${esc(t.frame_link || '')}"></label>
        <label class="f">Revisão começa em *<input type="text" name="review_start_time" class="mono" placeholder="00:28:36:22" value="${esc(t.review_start_time || '')}"><small class="mute">Timecode de onde o copy deve começar a revisar (HH:MM:SS:FF)</small></label>
        <label class="f">Nome do produto antigo *<input type="text" name="old_product_name" placeholder="Ex: Slim Belly Detox V1" value="${esc(t.old_product_name || '')}"></label>
        ${choice('transcription', 'Ativou a Transcrição no Frame?', [['sim', 'Sim'], ['nao', 'Não']])}
        ${t.price_table ? `${priceTable(t.price_table, 'Valores dos potes')}<label class="sq-check"><input type="checkbox" name="precos"> Conferi: a VSL está com os valores da tabela ${esc(t.price_table.name || '')} *</label>` : ''}
        <label class="f">Obs<textarea name="send_review_obs" rows="2">${esc(t.send_review_obs || '')}</textarea></label>`,
      bind: form => { if (t.transcription_enabled !== null && t.transcription_enabled !== undefined) form.querySelector(`[name=transcription][value=${t.transcription_enabled ? 'sim' : 'nao'}]`).checked = true; },
      read: form => {
        if (!form.frame_link.value.trim()) throw Error('Cole o link do Frame.io');
        if (!form.review_start_time.value.trim()) throw Error('Informe onde a revisão começa (ex: 00:28:36:22)');
        if (!form.old_product_name.value.trim()) throw Error('Informe o nome do produto antigo');
        if (!radio(form, 'transcription')) throw Error('Informe se ativou a Transcrição no Frame');
        if (t.price_table && !form.precos.checked) throw Error('Confirme que conferiu os valores dos potes na VSL');
        return { frame_link: form.frame_link.value, review_start_time: form.review_start_time.value, old_product_name: form.old_product_name.value, transcription_enabled: radio(form, 'transcription') === 'sim', precos_conferidos: !!form.precos?.checked, send_review_obs: form.send_review_obs.value };
      },
      confirm: d => `<p>A task vai para o pool de revisão e os copys são avisados.</p><div class="sq-confirm"><small>Frame.io</small><b class="sq-break">${esc(d.frame_link)}</b><small>Revisão começa em ${esc(d.review_start_time)} · Produto antigo: ${esc(d.old_product_name)} · Transcrição ${d.transcription_enabled ? 'ativada' : 'não ativada'}</small></div>`,
      done: 'Enviar para revisão'
    }),
    concluir_alteracoes: t => ({
      title: 'Concluí as alterações', submit: 'Confirmar',
      html: `<p>Confirma que aplicou ${t.comments_count === 1 ? 'a alteração solicitada' : `as ${t.comments_count} alterações solicitadas`} no Frame.io e subiu a versão corrigida?</p>${t.status === 'em_ajustes' ? '<p class="small mute">A task volta para Revisado e libera o Subir no VTURB.</p>' : ''}`,
      read: () => ({})
    }),
    subir_vturb: t => ({
      title: 'Subir no VTURB', submit: 'Confirmar e subir',
      html: `<p class="small mute">Pitch da VSL (HH:MM:SS:FF). Com mais de um pitch, dê um rótulo a cada um.</p>
        <div data-pitches>${(t.pitches?.length ? t.pitches : [{ label: '', time: t.pitch_time || '' }]).map(pitchRow).join('')}</div>
        <button type="button" class="btn sm ghost" data-add>+ Adicionar pitch</button>
        <label class="f">Link do Drive com o Dev Code *<input type="url" name="drive_link" placeholder="https://drive.google.com/..." value="${esc(t.drive_link || '')}"></label>
        <fieldset class="sq-yn sq-col"><legend>Checklist *</legend>
          <label class="sq-check"><input type="checkbox" name="vturb_configured"> Configurei o VTURB</label>
          <label class="sq-check"><input type="checkbox" name="devcode_sent"> Enviei o Dev Code para a equipe de TI</label></fieldset>`,
      bind: form => {
        const box = form.querySelector('[data-pitches]');
        form.querySelector('[data-add]').onclick = () => box.insertAdjacentHTML('beforeend', pitchRow());
        box.addEventListener('click', e => { if (e.target.closest('[data-rm]') && box.children.length > 1) e.target.closest('.sq-pitch').remove(); });
        box.addEventListener('input', e => { if (e.target.name !== 'ptime') return; const d = e.target.value.replace(/\D/g, '').slice(0, 8); e.target.value = (d.match(/.{1,2}/g) || []).join(':'); });
      },
      read: form => {
        const pitches = [...form.querySelectorAll('.sq-pitch')].map(r => ({ label: r.querySelector('[name=plabel]').value.trim(), time: r.querySelector('[name=ptime]').value.trim() }));
        const many = pitches.length > 1;
        if (!pitches.every(p => /^\d{2}:\d{2}:\d{2}:\d{2}$/.test(p.time) && (!many || p.label))) throw Error(many ? 'Preencha rótulo e tempo (HH:MM:SS:FF) de todos os pitches' : 'Tempo do pitch inválido — use HH:MM:SS:FF');
        if (!/^https?:\/\/.+/i.test(form.drive_link.value.trim())) throw Error('Informe um link válido do Drive (http/https)');
        if (!form.vturb_configured.checked || !form.devcode_sent.checked) throw Error('Marque os dois itens do checklist antes de subir no VTURB.');
        return { pitches, drive_link: form.drive_link.value, vturb_configured: true, devcode_sent: true };
      }
    })
  };

  function askDownload(task, refresh) {
    const m = task.material || {};
    if (!m.link || m.baixado || downloads[task.id]) {
      if (!m.link) toast('Projeto configurado com a task. Ela não tem link da VSL: use uma VSL baixada por fora.');
      return;
    }
    const dlg = document.createElement('dialog'); dlg.className = 'sq-dialog';
    dlg.innerHTML = `<form method="dialog"><div><h2>Baixar a VSL desta demanda agora?</h2><p class="small mute">${esc(task.name)}</p></div>
      <div class="sq-confirm"><small>Origem</small><b class="sq-break">${esc(m.origem || 'Link da VSL')}</b><small class="sq-break">${esc(m.link)}</small></div>
      <p class="small">Enquanto baixa, o projeto aparece em Projetos recentes. Ele já abre com o nome da demanda, os produtos e a tabela de preço da task.</p>
      <p class="err small" role="alert" hidden></p>
      <div class="row sq-buttons"><span class="sp"></span><button type="button" class="btn ghost" data-no>Agora não</button><button type="submit" class="btn pri">Baixar VSL</button></div></form>`;
    document.body.append(dlg);
    const close = () => { dlg.close(); dlg.remove(); };
    const later = () => { close(); toast('Configuração da task guardada. Baixe a VSL ou use uma baixada por fora quando quiser.'); };
    dlg.querySelector('[data-no]').onclick = later;
    dlg.addEventListener('cancel', e => { e.preventDefault(); later(); });
    dlg.querySelector('form').onsubmit = async e => {
      e.preventDefault();
      const button = dlg.querySelector('[type=submit]'), msg = dlg.querySelector('[role=alert]');
      button.disabled = true;
      try { await startDownload(task.id, refresh); close(); toast('Baixando a VSL. Acompanhe em Projetos recentes.'); }
      catch (error) { msg.textContent = error.message; msg.hidden = false; button.disabled = false; }
    };
    dlg.showModal();
  }

  // Quantidade de menções: o app conta na transcrição que ele mesmo faz (a mesma contagem da tela da VSL).
  // Sem transcrição, oferece transcrever agora; o editor continua podendo digitar o número.
  async function countMentions(t, form, started = 0) {
    const box = form.querySelector('[data-count]'), field = form.mentionsCount;
    if (!box) return;
    if (!started) field.addEventListener('input', () => { field.dataset.typed = '1'; });
    const fill = n => { if (!field.dataset.typed && field.value.trim() === '') { field.value = n; field.dispatchEvent(new Event('change')); } };
    while (document.body.contains(form)) {
      let d;
      try { d = await api(`/api/squad/task/${t.id}/previsao`); } catch (e) { box.textContent = ''; return; }
      if (d.pronto && d.mencoes != null) {
        fill(d.mencoes);
        box.textContent = `Contado pelo app na transcrição desta VSL${d.produto_antigo ? ' (' + d.produto_antigo + ')' : ''}: ${d.mencoes} ${d.mencoes === 1 ? 'menção' : 'menções'}.${d.parcial ? ' A transcrição cobre só parte da VSL.' : ''} Confira antes de enviar.`;
        return;
      }
      if (d.pronto) { box.textContent = (d.motivo || '') + ' Informe a quantidade.'; return; }
      if (preparing[t.id]?.error) { box.textContent = 'A transcrição não terminou: ' + preparing[t.id].error + ' Informe a quantidade.'; return; }
      if (d.preparando || Date.now() - started < 15000) {
        box.textContent = 'Transcrevendo a VSL. A quantidade aparece aqui sozinha quando terminar.';
        await new Promise(r => setTimeout(r, 4000));
        continue;
      }
      const canPrepare = t.pode_preparar && t.material?.link && !t.material?.projeto && ['ripagem', 'otimizacao'].includes(t.task_type);
      if (!canPrepare) { box.textContent = ''; return; }
      box.innerHTML = 'Sem transcrição ainda. <button type="button" class="btn sm ghost" data-count-start title="Baixa a VSL e envia o áudio ao serviço de transcrição configurado, como em Preparar ripagem. O projeto já fica pronto para a edição.">Transcrever e contar pelo app</button>';
      box.querySelector('[data-count-start]').onclick = async e => {
        e.target.disabled = true;
        try {
          const result = await post('/api/squad/iniciar', {id: t.id, opcoes: {}});
          preparing[t.id] = {job: result.job.id}; savePreparing();
          countMentions(t, form, Date.now());
        } catch (error) { box.textContent = error.message; }
      };
      return;
    }
  }

  function openAction(task, action, refresh, opts = {}) {
    const spec = FORMS[action](task);
    const dlg = document.createElement('dialog'); dlg.className = 'sq-dialog';
    dlg.innerHTML = `<form method="dialog" novalidate><div class="row"><div><h2>${esc(spec.title)}</h2><p class="small mute">${esc(task.name)}</p></div><span class="sp"></span><button type="button" class="btn sm ghost" data-close aria-label="Fechar">✕</button></div>
      <div class="sq-step">${spec.html}</div><div class="sq-step" hidden></div>
      <p class="err small" role="alert" hidden></p>
      <div class="row sq-buttons"><span class="sp"></span><button type="button" class="btn ghost" data-back hidden>← Voltar e conferir</button><button type="submit" class="btn pri">${esc(spec.submit)}</button></div></form>`;
    document.body.append(dlg);
    const form = dlg.querySelector('form'), [step1, step2] = dlg.querySelectorAll('.sq-step'), msg = dlg.querySelector('[role=alert]'), submit = form.querySelector('[type=submit]'), back = form.querySelector('[data-back]');
    let payload = null;
    const close = () => { dlg.close(); dlg.remove(); };
    dlg.querySelector('[data-close]').onclick = close;
    dlg.addEventListener('cancel', e => { e.preventDefault(); close(); });
    spec.bind?.(form, opts.defaults || {});
    const fail = text => { msg.textContent = text; msg.hidden = false; };
    back.onclick = () => { payload = null; step2.hidden = true; step1.hidden = false; back.hidden = true; submit.textContent = spec.submit; msg.hidden = true; };
    form.onsubmit = async e => {
      e.preventDefault(); msg.hidden = true;
      if (!payload) {
        try { payload = spec.read(form); } catch (error) { return fail(error.message); }
        if (spec.confirm) { step2.innerHTML = spec.confirm(payload); step1.hidden = true; step2.hidden = false; back.hidden = false; submit.textContent = spec.done; return; }
      }
      submit.disabled = true;
      try {
        const r = await post(`/api/squad/task/${task.id}/acao`, { acao: action, status: task.status, dados: payload });
        close(); toast(`${ACTIONS[action]}: feito. Task agora em ${r.status_nome || r.status}.`);
        if (action === 'iniciar' && !opts.noDownload) askDownload(task, refresh);
        opts.onDone?.(r);
        refresh(true);
      } catch (error) {
        submit.disabled = false; fail(error.message);
        if (/mudou/.test(error.message)) refresh(true);
        if (!spec.confirm) payload = null;
      }
    };
    dlg.showModal();
  }
})();
