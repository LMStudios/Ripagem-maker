/* Tasks do Squad de Ripagem: lê as tasks (sem alterar nada no squad) e começa cada uma no fluxo certo. */
(() => {
  const KEY = 'rm.squad.inicios';
  const read = () => { try { return JSON.parse(sessionStorage.getItem(KEY) || '{}'); } catch (e) { return {}; } };
  const keep = data => { try { sessionStorage.setItem(KEY, JSON.stringify(data)); } catch (e) { } };
  let scope = ls.get('rm.squad.escopo', 'minhas'), list = null, profile = null;

  const date = v => { if (!v) return ''; const d = new Date(v.length === 10 ? v + 'T12:00:00' : v); return isNaN(d) ? esc(v) : d.toLocaleDateString('pt-BR', { day: '2-digit', month: '2-digit' }); };
  const late = v => v && new Date(v.length === 10 ? v + 'T23:59:59' : v) < new Date();
  const host = url => { try { return new URL(url).hostname.replace(/^www\./, ''); } catch (e) { return 'link'; } };
  const link = url => url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(host(url))}</a>` : '<span class="sq-miss">sem link</span>';
  const span = (from, to, startLabel, endLabel) => `${esc(from || startLabel)} → ${esc(to || endLabel)}`;
  const money = v => String(v).replace('.', ',');
  const WHAT = {
    ml: 'Baixa as duas VSLs e monta a ML com os trechos da task.',
    otimizacao: 'Baixa a VSL e abre a Troca de potes em otimização de preços e kits, com a tabela da task.',
    ripagem: 'Baixa a VSL e abre a Troca de potes do produto antigo para o funil novo.'
  };

  function header(extra = '') {
    return `<div class="page-h"><div><h1>Tasks do squad</h1><p>As tasks do Squad de Ripagem, prontas para começar aqui. O Ripagem Maker só lê o squad: status, links e nomes continuam sendo atualizados por lá.</p></div>${extra}</div>`;
  }

  function keyCard(open) {
    return `<details class="card sq-key" ${open ? 'open' : ''}><summary>Conexão com o squad</summary>
      <p class="small mute">Cole a chave pública (anon ou sb_publishable) do Supabase do squad. Ela só identifica o projeto: sem o seu login, nada é lido. Nunca use a chave de serviço.</p>
      <label class="f">Chave pública do squad<input type="password" id="sq-chave" autocomplete="off" spellcheck="false"></label>
      <button class="btn" id="sq-chave-salvar">Salvar chave</button><p class="small" id="sq-chave-erro" role="alert"></p></details>`;
  }

  function bindKey() {
    const save = $('#sq-chave-salvar'); if (!save) return;
    save.onclick = async () => {
      $('#sq-chave-erro').textContent = '';
      try { await post('/api/squad/configurar', { chave: $('#sq-chave').value.trim() }); toast('Chave do squad salva.'); view(); }
      catch (e) { $('#sq-chave-erro').textContent = e.message; }
    };
  }

  function loginCard(message) {
    return `<div class="card sq-login"><h2>Entrar no squad</h2><p class="small mute">Use o mesmo e-mail e senha do site do squad. A sessão fica guardada no cofre do sistema deste computador.</p>
      <form id="sq-form"><label class="f">E-mail<input type="email" id="sq-email" autocomplete="username" required></label>
      <label class="f">Senha<input type="password" id="sq-senha" autocomplete="current-password" required></label>
      <button class="btn pri" type="submit">Entrar</button></form><p class="small" id="sq-login-erro" role="alert">${esc(message || '')}</p></div>`;
  }

  function trechos(t) {
    const c = t.ml_cut || {}, s = c.start || {}, e = c.end || {};
    return `<div class="sq-ml"><div><b>1 · VSL do início</b> ${link(s.link)}<span>${span(s.de, s.ate, 'começo', 'fim do vídeo')}</span></div>
      <div><b>2 · VSL do fim</b> ${link(e.link)}<span>${span(e.de, e.ate, 'começo', 'fim do vídeo')}</span></div></div>`;
  }

  function prices(t) {
    const p = t.tabela_preco; if (!p || !(p.quantities || []).length) return '';
    return `<p class="small"><b>Tabela${p.name ? ' ' + esc(p.name) : ''}:</b> ${p.quantities.map((q, i) => `${esc(q)} pote${q > 1 ? 's' : ''} · ${esc(money((p.unit_prices || [])[i] ?? '?'))} cada`).join(' &nbsp;|&nbsp; ')}</p>`;
  }

  function options(t) {
    if (t.tipo !== 'ml') return '';
    return `<div class="sq-opts"><label class="f">Entregar<select data-entrega><option value="video">Vídeo pronto</option><option value="ambos">Vídeo + XML do Premiere</option><option value="xml">Somente XML do Premiere</option></select></label>
      <label class="sq-check"><input type="checkbox" data-validar ${t.pitch ? '' : 'checked'}> Conferir o vídeo final e detectar o pitch${t.produto_antigo ? ' (procura “' + esc(t.produto_antigo) + '”)' : ''}</label></div>`;
  }

  function card(t) {
    const missing = (t.nome_faltando || []).filter(k => k !== 'pitch');
    const blocked = !t.tipo || (t.avisos || []).some(a => /link/.test(a));
    return `<article class="card sq-task" data-task="${esc(t.id)}">
      <div class="sq-top"><span class="sq-type sq-${esc(t.tipo || 'none')}">${esc(t.tipo_rotulo)}</span><span class="chip">${esc(t.status_rotulo)}</span>
        ${t.prazo ? `<span class="small ${late(t.prazo) ? 'sq-late' : 'mute'}">Prazo ${date(t.prazo)}</span>` : ''}
        ${t.link_task ? `<a class="small" href="${esc(t.link_task)}" target="_blank" rel="noopener noreferrer">Abrir a task</a>` : ''}</div>
      <h2>${esc(t.nome || 'Task sem nome')}</h2>
      ${t.nome_final ? `<p class="sq-name" title="Nome final no formato do squad">${esc(t.nome_final)}</p>` : ''}
      ${missing.length ? `<p class="small sq-miss">Falta no squad para o nome: ${missing.map(esc).join(', ')}</p>` : ''}
      ${t.tipo === 'ml' ? trechos(t) : t.vsl_link ? `<p class="small"><b>VSL:</b> ${link(t.vsl_link)}</p>` : ''}
      ${t.produto_antigo ? `<p class="small"><b>Produto antigo:</b> ${esc(t.produto_antigo)}${t.funil ? ' → <b>' + esc(t.funil) + '</b>' : ''}</p>` : ''}
      ${prices(t)}
      <p class="small"><b>Pitch:</b> ${t.pitch ? esc(t.pitch) : '<span class="mute">definido no fim (VTURB) · detectado no vídeo quando possível</span>'}</p>
      ${t.obs ? `<p class="small mute sq-obs">${esc(t.obs)}</p>` : ''}
      ${(t.avisos || []).map(a => `<p class="small sq-warn" role="note">${esc(a)}</p>`).join('')}
      ${options(t)}
      <div class="sq-actions"><button class="btn pri" data-start ${blocked ? 'disabled' : ''}>Começar</button><span class="small mute">${esc(WHAT[t.tipo] || '')}</span></div>
      <div class="sq-run" data-run></div></article>`;
  }

  function listHTML() {
    const tasks = list.tasks || [];
    const who = profile ? `${esc(profile.name || '')}${profile.code_number ? ' · ' + (profile.role === 'copy' ? 'C' : profile.role === 'editor' ? 'EV' : '') + esc(profile.code_number) : ''}` : '';
    return `<div class="sq-bar card"><div class="sq-scope" role="group" aria-label="Quais tasks">
        <button class="btn ${scope === 'minhas' ? 'pri' : ''}" data-scope="minhas">Minhas abertas</button>
        <button class="btn ${scope === 'todas' ? 'pri' : ''}" data-scope="todas">Todas em andamento</button></div>
      <span class="small mute">${who}</span><span class="sq-grow"></span><button class="btn" id="sq-atualizar">Atualizar</button><button class="btn" id="sq-sair">Sair do squad</button></div>
      ${tasks.length ? tasks.map(card).join('') : `<div class="card"><p>${scope === 'minhas' ? 'Nenhuma task aberta com você no squad.' : 'Nenhuma task em andamento no squad.'}</p></div>`}`;
  }

  async function view() {
    const root = $('#view'); root.innerHTML = header() + '<div class="card"><p class="mute">Conectando ao squad…</p></div>';
    let st;
    try { st = await api('/api/squad/status'); } catch (e) { root.innerHTML = header() + `<div class="banner err" role="alert">${esc(e.message)}</div>`; return; }
    if (!st.configurado) { root.innerHTML = header() + keyCard(true); bindKey(); return; }
    if (!st.conectado) {
      root.innerHTML = header() + loginCard(st.mensagem) + keyCard(false); bindKey();
      $('#sq-form').onsubmit = async ev => {
        ev.preventDefault(); $('#sq-login-erro').textContent = 'Entrando…';
        try { await post('/api/squad/entrar', { email: $('#sq-email').value, senha: $('#sq-senha').value }); view(); }
        catch (e) { $('#sq-login-erro').textContent = e.message; }
      };
      return;
    }
    profile = st.perfil;
    await load();
  }

  async function load() {
    const root = $('#view');
    try { list = await api('/api/squad/tasks?escopo=' + scope); profile = list.perfil || profile; }
    catch (e) { if (/Entre|expirada/.test(e.message)) return view(); root.innerHTML = header() + `<div class="banner err" role="alert">${esc(e.message)}</div>`; return; }
    root.innerHTML = header() + '<div id="sq-list">' + listHTML() + '</div>';
    $$('[data-scope]').forEach(b => b.onclick = () => { scope = b.dataset.scope; ls.set('rm.squad.escopo', scope); load(); });
    $('#sq-atualizar').onclick = load;
    $('#sq-sair').onclick = async () => { await post('/api/squad/sair'); view(); };
    $$('[data-task]').forEach(box => { const s = box.querySelector('[data-start]'); if (s) s.onclick = () => start(box); });
    clearInterval(pollTimer); pollTimer = setInterval(follow, 1500); follow();
  }

  async function start(box) {
    const id = box.dataset.task, button = box.querySelector('[data-start]');
    const opcoes = {};
    const entrega = box.querySelector('[data-entrega]'), validar = box.querySelector('[data-validar]');
    if (entrega) { opcoes.entrega = entrega.value; opcoes.validar = entrega.value !== 'xml' && validar.checked; }
    button.disabled = true;
    try {
      const r = await post('/api/squad/iniciar', { id, opcoes });
      const all = read(); all[id] = { tipo: r.tipo, job: r.job.id }; keep(all); follow();
    } catch (e) { button.disabled = false; box.querySelector('[data-run]').innerHTML = `<p class="banner err" role="alert">${esc(e.message)}</p>`; }
  }

  function outputs(job) {
    return (job.result?.versoes || []).map(v => `<p><b>${esc(v.nomenclatura)}</b><br>
      ${v.arquivo ? `<a class="btn sm" target="_blank" href="/media/out/${encodeURIComponent(v.arquivo)}">Assistir</a> <a class="btn sm" href="/media/out/${encodeURIComponent(v.arquivo)}?dl=1">Baixar vídeo</a>` : ''}
      ${v.xml ? ` <a class="btn pri sm" href="/media/out/${encodeURIComponent(v.xml)}?dl=1">Salvar XML para Premiere</a>` : ''}
      ${v.aviso_pitch ? `<br><span class="small sq-warn">${esc(v.aviso_pitch)}</span>` : ''}</p>`).join('');
  }

  async function follow() {
    if (!$('#sq-list')) return;
    const all = read();
    for (const [id, state] of Object.entries(all)) {
      const box = document.querySelector(`[data-task="${CSS.escape(id)}"]`), run = box?.querySelector('[data-run]');
      try {
        if (state.pasta) { if (run) run.innerHTML = opened(state); continue; }
        if (state.transcricao) {
          const s = await api('/status/' + encodeURIComponent(state.transcricao));
          if (s.status === 'done' && s.folder) { state.pasta = s.folder; keep(all); if (run) run.innerHTML = opened(state); }
          else if (s.status === 'error') { delete all[id]; keep(all); if (run) run.innerHTML = `<p class="banner err" role="alert">${esc(s.step || 'A transcrição falhou.')}</p>`; box?.querySelector('[data-start]')?.removeAttribute('disabled'); }
          else if (run) run.innerHTML = `<p class="small"><b>Transcrevendo a VSL</b> · ${esc(s.step || '')}</p><progress max="100" value="${Number(s.pct) || 0}"></progress>`;
          continue;
        }
        const job = await api('/api/ml/job/' + encodeURIComponent(state.job));
        if (box) box.querySelector('[data-start]')?.setAttribute('disabled', '');
        if (job.status === 'concluido' && state.tipo !== 'ml' && job.result?.transcricao) { state.transcricao = job.result.transcricao; keep(all); continue; }
        if (run) run.innerHTML = `<div class="sq-job">${chip(job.status)} ${progressHTML(job)}${job.error ? `<p class="banner err" role="alert">${esc(job.error)}</p>` : ''}
          ${['na_fila', 'executando'].includes(job.status) ? `<button class="btn sm" data-cancel="${esc(job.id)}">Cancelar</button>` : ''}${outputs(job)}</div>`;
        run?.querySelector('[data-cancel]')?.addEventListener('click', () => post(`/api/ml/job/${encodeURIComponent(job.id)}/cancelar`).catch(e => toast(e.message, true)));
        if (['erro', 'cancelado'].includes(job.status)) { delete all[id]; keep(all); box?.querySelector('[data-start]')?.removeAttribute('disabled'); }
      } catch (e) {
        if (/404|não encontrad/i.test(e.message)) { delete all[id]; keep(all); }
      }
    }
  }

  function opened(state) {
    const step = state.tipo === 'otimizacao' ? 3 : 2;
    const url = '/fatiador?' + new URLSearchParams({ trabalho: state.pasta, etapa: String(step) });
    return `<p class="small"><b>Projeto pronto na Troca de potes.</b> ${state.tipo === 'otimizacao' ? 'A tabela de preço da task já vem preenchida na adaptação das ofertas.' : 'Produto antigo, funil, copy, editor e pitch vieram da task.'}</p><a class="btn pri" href="${esc(url)}">Abrir na Troca de potes</a>`;
  }

  routes['/squad'] = view;
  window.RipagemSquad = { card, view };
})();
