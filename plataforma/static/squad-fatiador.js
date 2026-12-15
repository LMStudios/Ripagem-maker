/* Troca de potes aberta por uma demanda do Squad.
   ?squad=<task>: o projeto nasce com o que foi combinado na task (nome da demanda, produtos, tipo e
   tabela de preço) e usa a VSL baixada no app. Com &vsl=externa o editor escolhe uma VSL baixada por fora.
   ?trabalho=<pasta>: projeto já ligado a uma task; a tabela de preço continua preenchendo preços e kits. */
(() => {
  const params = new URLSearchParams(location.search);
  const task = params.get('squad'), work = params.get('trabalho');
  const isTask = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(task || '');
  if (!isTask && !work) return;
  const external = params.get('vsl') === 'externa';
  const byId = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const day = d => d ? String(d).split('-').reverse().slice(0, 2).join('/') : '';
  const pots = n => `${n} ${Number(n) === 1 ? 'pote' : 'potes'}`;
  let config = null, note = null, filledFor = null;
  // A configuração vale só para o projeto desta task. Se o editor abrir ou começar outro na mesma
  // página, o aviso some e nada mais é preenchido nem ligado à task.
  let active = true, owner = isTask ? null : work, linkSent = false, applyingMode = false, observer = null, timer = null;
  const openFolder = () => (typeof folder !== 'undefined' ? folder : '');
  const mine = () => active && (!owner || openFolder() === owner);
  function teardown() {
    active = false;
    observer?.disconnect(); clearInterval(timer);
    note?.remove(); note = null;
    delete window.RMSquadTask;
  }
  document.addEventListener('ripagem:transcription-job', () => { if (window.RMSquadTask) linkSent = true; });
  document.addEventListener('ripagem:transcription-ended', () => { linkSent = false; });
  document.addEventListener('ripagem:project-opened', () => {
    if (!active) return;
    if (isTask && !owner && linkSent) { owner = openFolder(); delete window.RMSquadTask; return; }  // projeto criado pela task
    if (!owner || openFolder() !== owner) teardown();  // abriu outro projeto
  });
  document.addEventListener('ripagem:new-project-draft', () => {
    if (!active || applyingMode) return;
    if (typeof file !== 'undefined' && file?.squadTask === task) {
      file = null;
      if (byId('fname')) byId('fname').textContent = 'Escolha o arquivo desta nova ripagem.';
      byId('drop')?.classList.remove('has-source');
      if (typeof updateWizard === 'function') updateWizard();
    }
    teardown();
  });

  /* ------------------------------------------------------------------ aviso da demanda */
  // Fica no topo da área de trabalho, visível em todas as etapas.
  function place(element) {
    const guided = byId('guided-fatiador'), panel = document.querySelector('.wizard-panel'), drop = byId('drop');
    if (guided) guided.prepend(element);
    else if (panel) panel.before(element);
    else if (drop) (drop.closest('section') || drop).before(element);
    else document.querySelector('main')?.prepend(element);
  }

  function banner(status) {
    const c = config;
    const facts = [
      c.produto_novo && `<span>Produto novo <b>${esc(c.produto_novo)}</b></span>`,
      c.produto_antigo && `<span>Produto antigo <b>${esc(c.produto_antigo)}</b></span>`,
      c.prazo && `<span>Prazo <b>${esc(day(c.prazo))}</b></span>`,
      c.tabela && `<span>Tabela de preço <b>${esc(c.tabela.nome || '')}</b> · ${c.tabela.kits.map(k => `${esc(pots(k.quantidade))} $${esc(k.unitario)} ($${esc(k.total)})`).join(' · ')}</span>`,
    ].filter(Boolean).join('');
    if (!note) {
      note = document.createElement('section');
      note.className = 'squad-fatiador';
      place(note);
    }
    note.innerHTML = `<div class="sqf-head"><span class="sqf-mark" aria-hidden="true">S</span><div><small>Demanda do Squad${c.tipo_nome ? ' · ' + esc(c.tipo_nome) : ''}</small><b>${esc(c.nome)}</b></div>
      ${c.task_link ? `<span class="sp"></span><a class="small" href="${esc(c.task_link)}" target="_blank" rel="noopener">Ver task</a>` : ''}</div>
      ${facts ? `<div class="sqf-facts">${facts}</div>` : ''}
      ${c.obs ? `<p class="sqf-obs"><b>Obs do gestor:</b> ${esc(c.obs)}</p>` : ''}
      <p class="sqf-status" role="status">${status}</p>`;
  }

  /* ------------------------------------------------------------------ produtos e tipo */
  function fillProducts() {
    const c = config;
    const mode = c.tipo === 'otimizacao' ? 'optimize' : 'new';
    const guided = byId('guided-fatiador');
    if (c.tipo && guided && guided.dataset.entry !== mode && ['new', 'optimize'].includes(guided.dataset.entry)) {
      applyingMode = true;
      try { document.querySelector(`[data-entry="${mode}"]`)?.click(); }
      finally { applyingMode = false; }
    }
    const set = (id, value) => {
      const field = byId(id);
      if (!field || !value || field.value.trim()) return;
      field.value = value;
      field.dispatchEvent(new Event('input', { bubbles: true }));
      field.dispatchEvent(new Event('change', { bubbles: true }));
    };
    // Na otimização o produto não muda: o nome serve só para identificar o projeto.
    if (c.tipo !== 'otimizacao') set('prod', c.produto_antigo);
    set('novo', c.produto_novo);
  }

  /* ------------------------------------------------------------------ preços e kits (troca de potes) */
  function openPricesPanel() {
    if (!mine()) return;
    const panel = byId('pcard')?.closest('details');
    if (panel && !panel.dataset.squadOpened) { panel.dataset.squadOpened = '1'; panel.open = true; }
  }

  function prefillPrices() {
    if (!mine()) return;
    const table = config?.tabela, box = byId('pdet');
    // PD é o resultado de "Detectar preços e kits" da página.
    const detected = typeof PD !== 'undefined' ? PD : null;
    if (!table || !box || !detected || detected.precos_preparados || filledFor === detected || box.querySelector('.sq-prefill')) return;
    if (!box.querySelector('[data-qv],[data-pv]') && (detected.valores?.length || detected.quantidades?.length)) return;
    filledFor = detected;
    const kits = [...table.kits].sort((a, b) => a.quantidade - b.quantidade);
    const quantities = (detected.quantidades || []).filter(q => q.tipo !== 'meses');
    const olds = [...new Set(quantities.map(q => q.qtd))].sort((a, b) => a - b);
    const notes = [];
    let filled = 0;
    let complete = true;
    const matchedKits = new Set();
    const fill = (selector, value) => {
      const field = box.querySelector(selector);
      if (!field || field.value.trim() && field.value.trim() !== String(value)) { complete = false; return; }
      if (field.value.trim()) return;
      field.value = value; field.classList.add('sq-filled'); filled++;
    };
    if (olds.length && olds.length === kits.length) {
      // Kits da VSL em ordem crescente viram os kits da tabela na mesma ordem.
      quantities.forEach(q => { const kit = kits[olds.indexOf(q.qtd)]; if (kit.quantidade !== q.qtd) fill(`[data-qv="${CSS.escape(q.chave)}"]`, String(kit.quantidade)); });
      const targets = {};
      (detected.kits || []).forEach(k => {
        const i = olds.indexOf(k.qtd); if (i < 0) return;
        matchedKits.add(k.qtd);
        (targets[k.preco] ||= new Set()).add(k.por_unidade ? kits[i].unitario : kits[i].total);
      });
      Object.entries(targets).forEach(([old, values]) => {
        if (values.size !== 1) { notes.push(`$${old} aparece em mais de um kit; preencha esse valor à mão.`); return; }
        const value = [...values][0];
        if (Number(value) !== Number(old)) fill(`[data-pv="${CSS.escape(old)}"]`, value);
      });
    } else if (olds.length) {
      notes.push(`A VSL tem ${olds.length} ${olds.length === 1 ? 'kit' : 'kits'} e a tabela da task tem ${kits.length}. Preencha os valores novos à mão.`);
    }
    const summary = kits.map(k => `<span class="chip">${esc(pots(k.quantidade))} · $${esc(k.unitario)} cada · $${esc(k.total)}</span>`).join(' ');
    box.insertAdjacentHTML('afterbegin', `<div class="sq-prefill"><b>Tabela da task do Squad: ${esc(table.nome || '')}</b>
      <div class="sq-prefill-kits">${summary}</div>
      <p class="small">${filled ? `Preenchi ${filled} ${filled === 1 ? 'campo' : 'campos'} com a tabela, ligando os kits da VSL aos da task em ordem crescente. Confira antes de gerar as frases.` : 'Use a tabela acima para preencher os valores novos.'}</p>
      ${notes.map(n => `<p class="small warn-text">${esc(n)}</p>`).join('')}</div>`);
    let clean = true;
    if (typeof warnDup === 'function') try { clean = warnDup() && !byId('pwarn')?.textContent.trim(); } catch (e) { clean = false; }
    // Kits e preços coerentes com a tabela da task: as frases novas já são geradas, sem passar pela etapa.
    const untouched = typeof PR === 'undefined' || !PR.length;
    if (filled && complete && matchedKits.size === kits.length && clean && !notes.length && untouched && typeof applyPrices === 'function' && !byId('pres')?.textContent.trim()) {
      const note = box.querySelector('.sq-prefill .small');
      if (note) note.textContent = `Os kits e preços da VSL batem com a tabela da task. Preparando as novas frases para conferência.`;
      Promise.resolve(applyPrices()).finally(() => {
        if (mine() && note?.isConnected) note.textContent = detected.precos_preparados
          ? 'Frases preparadas com a tabela da demanda. Confira quais devem mudar.'
          : 'Confira os valores sugeridos antes de gerar as frases.';
      });
    }
  }

  /* ------------------------------------------------------------------ otimização: solicitação de preços e kits */
  function prefillOffer() {
    const field = byId('offer-demand');
    if (!mine() || !field || !config?.oferta || field.dataset.squadTouched || field.value.trim()) return;
    field.value = config.oferta;
    if (!field.dataset.squad) {
      field.dataset.squad = '1';
      field.addEventListener('input', () => { field.dataset.squadTouched = '1'; });
      field.addEventListener('focus', () => { if (field.value === config.oferta) field.setSelectionRange(0, 0); });
      const hint = document.createElement('p');
      hint.className = 'meta squad-offer-hint';
      hint.textContent = `Kits novos da tabela ${config.tabela?.nome || ''} da task do Squad. Digite os kits originais da VSL antes de “para” (ex.: 1/3/6 para …).`;
      field.closest('label')?.after(hint);
    }
  }

  function watchPage() {
    observer = new MutationObserver(() => { if (config?.tabela) { openPricesPanel(); prefillPrices(); } prefillOffer(); });
    observer.observe(document.body, { childList: true, subtree: true });
    if (config?.oferta) timer = setInterval(prefillOffer, 1000);  // a página restaura o campo depois de criá-lo
    if (config?.tabela) { openPricesPanel(); prefillPrices(); }
  }

  /* ------------------------------------------------------------------ início */
  async function json(url) {
    const response = await fetch(url);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw Error(data.erro || 'Não encontrei os dados desta demanda do Squad.');
    return data;
  }

  async function fromTask() {
    note = document.createElement('section'); note.className = 'squad-fatiador';
    note.innerHTML = '<p class="sqf-status" role="status">Carregando a demanda do Squad…</p>';
    place(note);
    let info;
    try { info = await json(`/api/squad/task/${task}/projeto`); }
    catch (error) { if (note) note.innerHTML = `<p class="sqf-status">${esc(error.message)} <a href="/#/squad">Voltar às demandas do Squad</a></p>`; return; }
    if (!active) return;
    config = info.config;
    window.RMSquadTask = task;
    fillProducts();
    watchPage();
    const project = info.projeto;
    const open = project?.pronto ? `<a href="/fatiador?${new URLSearchParams({ trabalho: project.pasta })}">abrir o projeto</a>` : '';
    const existing = open ? ` Esta task já tem um projeto: ${open}. Uma nova transcrição cria outro projeto para a mesma task.` : '';
    const offline = info.aviso ? ` <span class="warn-text">${esc(info.aviso)} Usei os dados guardados da task.</span>` : '';
    if (external || !info.material) {
      banner(`${info.material || external ? '' : 'A VSL desta task não foi baixada no app. '}Escolha a VSL que você baixou por fora: arraste o arquivo ou use Escolher arquivo. O projeto nasce com a configuração desta task.${existing}${offline}`);
      return;
    }
    const m = info.material;
    if (open) {
      // Já existe projeto: não escolhe a VSL sozinho, para não criar um segundo projeto sem querer.
      banner(`Esta task já tem um projeto: ${open}. <button type="button" class="btn sm ghost" data-squad-again>Fazer outra ripagem desta task</button>${offline}`);
      note.querySelector('[data-squad-again]').onclick = () => {
        if (typeof pick === 'function' && pick({ name: m.arquivo, size: m.tamanho, squadTask: task }))
          banner(`VSL da task selecionada: ${esc(m.arquivo)}. A nova transcrição cria outro projeto para esta task.`);
      };
      return;
    }
    if (typeof pick !== 'function' || !pick({ name: m.arquivo, size: m.tamanho, squadTask: task })) {
      banner(`Aguarde a tarefa atual terminar e abra a demanda de novo.${existing}`);
      return;
    }
    banner(`VSL da task selecionada: ${esc(m.arquivo)} (${Math.max(.1, m.tamanho / 1048576).toFixed(1)} MB). Confira os dados e comece a transcrição.${existing}${offline}`);
  }

  async function fromProject() {
    let info;
    try { info = await json('/api/squad/projeto-local?' + new URLSearchParams({ pasta: work })); } catch (error) { return; }
    if (!active || !info.config) return;
    config = info.config;
    banner('Projeto desta demanda do Squad.');
    watchPage();
  }

  const start = () => (isTask ? fromTask() : fromProject());
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
