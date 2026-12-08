/* Otimização simples: VSL + task do squad → "Otimizar". Depois da transcrição os preços dos kits
   já chegam adaptados; a etapa Falas mostra só o antes e depois de cada fala e "Aprovar tudo".
   O editor completo continua disponível em "Ajustar no editor completo". */
(() => {
  const $ = id => document.getElementById(id);
  const U = window.SwapUX, OPT = window.RipagemOptimization;
  const upload = $('drop')?.closest('section');
  if (!U || !OPT || !upload) return;
  const query = new URLSearchParams(location.search);
  const TASK = 'ripagem.otimizacao.tarefa', DONE = 'ripagem.otimizacao.revisada.';
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const session = {
    get: k => { try { return sessionStorage.getItem(k) || ''; } catch { return ''; } },
    set: (k, v) => { try { v ? sessionStorage.setItem(k, v) : sessionStorage.removeItem(k); } catch {} },
  };
  const local = {
    get: k => { try { return localStorage.getItem(k) || ''; } catch { return ''; } },
    set: (k, v) => { try { v ? localStorage.setItem(k, v) : localStorage.removeItem(k); } catch {} },
  };
  const make = (tag, cls, html = '') => { const n = document.createElement(tag); if (cls) n.className = cls; n.innerHTML = html; return n; };
  const money = (value, symbol) => symbol + (symbol === 'R$' ? String(value).replace('.', ',') : value);
  const clock = ms => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`;

  /* ---------------- 1. Entrada: VSL + task ---------------- */
  const box = make('section', 'optimize-task', `
    <label for="optimize-task">Task da otimização</label>
    <textarea id="optimize-task" rows="5" spellcheck="false" placeholder="Cole a task do squad. Exemplo:
GLYCORESET 06 - OTIMIZAÇÃO DE FORMATO
Valores: 1/3/6 → [79-59-35]"></textarea>
    <div id="optimize-task-kits" class="optimize-kits" role="status" aria-live="polite"></div>
    <div class="optimize-link" id="optimize-link" hidden><button type="button" class="ghost" id="optimize-link-go">Baixar a VSL do link da task</button><span class="meta" id="optimize-link-status" role="status"></span></div>
    <p class="meta">Só os preços dos kits mudam. Bônus e outros valores ficam como estão. Kit que a VSL não menciona entra logo depois do kit anterior.</p>`);
  const launch = upload.querySelector('.guide-launch') || $('go')?.parentElement;
  (launch || upload).before(box);
  const input = $('optimize-task'), kitsView = $('optimize-task-kits');
  input.value = session.get(TASK);
  OPT.task = () => (document.body.classList.contains('optimize-entry') ? input.value.trim() : '');
  let parsed = null, checking = 0;

  function renderKits(data, error) {
    if (error) { kitsView.innerHTML = `<p class="err">${esc(error)}</p>`; return; }
    if (!data) { kitsView.innerHTML = ''; return; }
    const symbol = data.moeda_informada || '$';
    kitsView.innerHTML = (data.produto ? `<p class="meta">Produto: <b>${esc(data.produto)}</b></p>` : '') +
      `<ul>${data.kits.map(k => `<li><b>${k.quantidade} ${k.quantidade === 1 ? 'pote' : 'potes'}</b><span>${esc(money(k.unitario, symbol))} /pote</span><span>total ${esc(money(k.total, symbol))}</span></li>`).join('')}</ul>`;
  }
  async function check() {
    const text = input.value.trim(), id = ++checking;
    session.set(TASK, text);
    if (!text) { parsed = null; renderKits(null); return null; }
    try {
      const r = await fetch('/otimizacao/tarefa', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({texto: text})});
      const d = await r.json();
      if (id !== checking) return parsed;
      if (!r.ok) throw Error(d.erro || 'Não consegui ler a task.');
      parsed = d; renderKits(d); linkUI();
      if (!simple()) return d;  // fora da otimização a task não preenche produto nem nome
      if (d.produto && !$('prod').value.trim()) $('prod').value = d.produto;
      const name = $('projeto-nome');
      if (name && d.produto && (!name.value.trim() || name.dataset.fromTask === '1')) {
        name.value = text.split('\n')[0].trim().slice(0, 80); name.dataset.fromTask = '1';
        name.dispatchEvent(new Event('input', {bubbles: true}));
      }
      return d;
    } catch (e) { if (id === checking) { parsed = null; renderKits(null, e.message); } return null; }
  }
  // VSL pelo link da task (Drive compartilhado ou link direto): baixa no app, sem escolher arquivo.
  let downloading = false;
  function linkUI() {
    const url = parsed?.vsl_url || '';
    const local = typeof file !== 'undefined' && file && !file.linkedSource;
    $('optimize-link').hidden = !url || !!local;
    $('optimize-link-go').disabled = downloading;
    $('optimize-link-go').title = url;
  }
  $('optimize-link-go').onclick = async () => {
    const url = parsed?.vsl_url;
    if (!url || downloading) return;
    downloading = true; linkUI();
    const say = t => { $('optimize-link-status').textContent = t; };
    try {
      say('Baixando a VSL do link…');
      let r = await fetch('/upload/link', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({url})});
      let job = await r.json();
      if (!r.ok) throw Error(job.erro || 'Não foi possível baixar a VSL.');
      while (['na_fila', 'executando'].includes(job.status)) {
        await new Promise(done => setTimeout(done, 1500));
        r = await fetch('/api/ml/job/' + job.id); job = await r.json();
        const pct = Math.round((job.pct || 0) * 100);
        say((job.step || 'Baixando a VSL…') + (pct ? ' · ' + pct + '%' : ''));
      }
      if (job.status !== 'concluido' || !job.result?.fonte) throw Error(job.error || 'O download não terminou.');
      const source = new File([new Uint8Array(1)], job.result.nome, {type: 'video/mp4'});
      Object.defineProperty(source, 'size', {value: job.result.bytes});
      source.linkedSource = job.result.fonte;
      if (pick(source)) say('VSL baixada: ' + job.result.nome + '. Clique em Otimizar.');
    } catch (e) { say(e.message); }
    finally { downloading = false; linkUI(); }
  };
  document.addEventListener('ripagem:source-selected', linkUI);
  let timer;
  input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(check, 350); });

  const go = $('go');
  const original = {go: go?.textContent || ''};
  function simple() { return document.body.classList.contains('optimize-entry'); }
  function setEntry(on) {
    if (OPT.pending() !== on) $('optimize-toggle')?.click();
    if (on && input.value.trim()) check();
    document.body.classList.toggle('optimize-entry', on);
    box.hidden = !on;
    if (go) go.textContent = on ? 'Otimizar →' : original.go;
    const title = $('wizard-title-1'), help = title?.nextElementSibling;
    if (on && title) title.textContent = 'Otimização';
    if (on && help) help.textContent = 'Envie a VSL finalizada e cole a task. O app transcreve, encontra a oferta e já adapta os preços dos kits.';
  }
  // Bloqueia o início sem task válida (captura no ancestral, antes do clique de #go e do botão da barra).
  upload.addEventListener('click', async e => {
    if (!simple() || e.target.closest('#go') !== go) return;
    if (parsed && input.value.trim() === session.get(TASK)) return;
    e.preventDefault(); e.stopImmediatePropagation();
    const d = await check();
    if (d) go.click(); else { input.focus(); if (!input.value.trim()) renderKits(null, 'Cole a task com os kits e os preços para otimizar.'); }
  }, true);

  const actions = document.querySelector('.guide-landing .guide-entry-actions');
  if (actions) {
    const entry = make('button', 'ghost', '<b>Otimização</b><span>Troque só os valores dos kits a partir da task.</span>');
    entry.type = 'button'; entry.dataset.entryOptimize = '';
    actions.append(entry);
    let entering = false;
    entry.onclick = () => { entering = true; actions.querySelector('[data-entry="new"]').click(); entering = false; setEntry(true); };
    // "Nova ripagem" volta para a troca normal; a otimização só vale quando escolhida.
    // O modo otimização não sobrevive na aba: qualquer outra entrada volta para a troca normal.
    actions.querySelector('[data-entry="new"]').addEventListener('click', () => { if (!entering && (simple() || OPT.pending())) setEntry(false); });
    actions.querySelector('[data-entry="resume"]')?.addEventListener('click', () => { if (simple() || OPT.pending()) setEntry(false); });
  }
  box.hidden = true;
  if (query.get('inicio') === 'otimizacao') {
    const task = query.get('tarefa');
    if (task) { input.value = task; session.set(TASK, task); }
    const entry = document.querySelector('[data-entry-optimize]');
    if (entry) entry.click(); else setEntry(true);
  } else if (OPT.pending()) {
    setEntry(false);  // sobra de uma otimização anterior nesta aba
  }

  /* ---------------- 2. Revisão: antes → depois ---------------- */
  const panel = make('section', 'card optimize-review', '');
  panel.id = 'optimize-review'; panel.hidden = true;
  const slot3 = $('wizard-slot-3');
  slot3?.prepend(panel);
  let state = null, offers = null, loading = '', editing = '';

  // Diferença por palavras (LCS): marca o que saiu no antes e o que entrou no depois.
  function diff(a, b) {
    // Pontuação separada das palavras: "retail, but" → "retail. … But" marca só o que mudou.
    const tokens = text => text.split(/(\s+|[.,;:!?—–]+(?=\s|$))/).filter(Boolean);
    const x = tokens(a), y = tokens(b);
    if (x.length * y.length > 250000) return [esc(a), esc(b)];
    const t = Array.from({length: x.length + 1}, () => new Uint16Array(y.length + 1));
    for (let i = x.length - 1; i >= 0; i--) for (let j = y.length - 1; j >= 0; j--) t[i][j] = x[i] === y[j] ? t[i + 1][j + 1] + 1 : Math.max(t[i + 1][j], t[i][j + 1]);
    let i = 0, j = 0; const before = [], after = [];
    while (i < x.length || j < y.length) {
      if (i < x.length && j < y.length && x[i] === y[j]) { before.push(esc(x[i])); after.push(esc(y[j])); i++; j++; }
      else if (j < y.length && (i >= x.length || t[i][j + 1] >= t[i + 1][j])) { after.push(/^\s+$/.test(y[j]) ? y[j] : `<ins>${esc(y[j])}</ins>`); j++; }
      else { before.push(/^\s+$/.test(x[i]) ? x[i] : `<del>${esc(x[i])}</del>`); i++; }
    }
    return [before.join('').replace(/<\/del>(\s*)<del>/g, '$1'), after.join('').replace(/<\/ins>(\s*)<ins>/g, '$1')];
  }
  const rowOf = b => (U.plan?.itens || []).find(r => r.inicio_ms === b.start && r.fim_ms === b.end);
  // A revisão vale para esta adaptação: adaptar de novo (base diferente) volta a mostrar o antes e depois.
  // Sem adaptação (falhou ou projeto antigo), "Ajustar no editor completo" vale até existir uma adaptação.
  const reviewed = () => {
    const saved = folder ? local.get(DONE + folder) : '';
    return !!saved && (offers?.base ? saved === offers.base : saved === 'manual');
  };
  const setReviewed = on => folder && local.set(DONE + folder, on ? offers?.base || 'manual' : '');

  function kitLine(o, symbol) {
    const unit = money(o.unitario, symbol), total = money(o.total, symbol);
    if (!o.identificada) return `<li class="new"><b>${o.quantidade} ${o.quantidade === 1 ? 'pote' : 'potes'}</b><span>${esc(unit)} /pote · total ${esc(total)}</span><em>${o.inserido_apos ? 'Entra depois do kit de ' + o.inserido_apos : 'Kit novo'}</em></li>`;
    if (o.incerto || !o.unitario_original) return `<li class="new"><b>${o.quantidade} ${o.quantidade === 1 ? 'pote' : 'potes'}</b><span>${esc(unit)} /pote · total ${esc(total)}</span><em>Confira: preço antigo não identificado</em></li>`;
    const old = o.unitario_original;
    const same = old && Number(old) === Number(o.unitario);
    return `<li${same ? '' : ' class="changed"'}><b>${o.quantidade} ${o.quantidade === 1 ? 'pote' : 'potes'}</b><span>${same ? esc(unit) + ' /pote' : `<del>${esc(money(old, symbol))}</del> → ${esc(unit)} /pote`} · total ${esc(total)}</span><em>${same ? 'Mantido' : 'Preço trocado'}</em></li>`;
  }

  function render() {
    const active = !!U.plan?.somente_valores && !!state?.ativo;
    const blocks = offers?.blocos || [];
    const show = active;
    // Sem adaptação (falhou ou projeto antigo) e com falas já aprovadas, o editor continua à vista.
    const fresh = !(U.plan?.itens || []).some(r => r.aprovado);
    panel.hidden = !show;
    document.body.classList.toggle('optimize-review', !!show && !reviewed() && (blocks.length > 0 || fresh));
    if (!show) return;
    if (reviewed()) {
      panel.innerHTML = `<div class="optimize-review-done"><span>Otimização · textos aprovados</span><button type="button" class="ghost" data-opt="reopen">Rever antes e depois</button></div>`;
      return;
    }
    const symbol = offers?.config?.moeda || '$';
    const pending = !blocks.length;
    const notes = offers?.revisar || [];
    panel.innerHTML = `
      <p class="guide-kicker">OTIMIZAÇÃO</p>
      <h3>${pending ? 'Cole a task para adaptar os kits' : 'Confira o antes e depois'}</h3>
      ${state?.erro_tarefa && pending ? `<p class="err">${esc(state.erro_tarefa)}</p>` : ''}
      ${pending ? `
        <label for="optimize-retry">Task da otimização</label>
        <textarea id="optimize-retry" rows="4" spellcheck="false" placeholder="Valores: 1/3/6 → [79-59-35]">${esc(state?.tarefa || session.get(TASK))}</textarea>
        <div class="optimize-actions"><button type="button" class="sl-primary" data-opt="adapt">Adaptar os kits</button><button type="button" class="ghost" data-opt="manual">Ajustar no editor completo</button><span class="meta" data-opt-status role="status"></span></div>` : `
        <p class="meta">${blocks.length} ${blocks.length === 1 ? 'fala muda' : 'falas mudam'}. Nenhuma voz foi gerada ainda.</p>
        ${offers?.ofertas?.length ? `<ul class="optimize-kits-review">${offers.ofertas.map(o => kitLine(o, symbol)).join('')}</ul>` : ''}
        <ol class="optimize-changes">${blocks.map(b => {
          const row = rowOf(b), now = row?.novo ?? b.novo, [before, after] = diff(b.text, now);
          const id = row?.id || '';
          return `<li data-row="${esc(id)}"><span class="optimize-time">${clock(b.start)}${b.kits_inseridos?.length ? ' · kit inserido' : b.repetida ? ' · repetição do preço' : ''}</span>
            <div class="optimize-before"><b>Antes</b><p>${before}</p></div>
            <div class="optimize-after"><b>Depois</b>${editing === id && id ? `<textarea data-opt-text rows="4">${esc(now)}</textarea><div class="optimize-actions"><button type="button" data-opt="save" data-id="${esc(id)}">Salvar texto</button><button type="button" class="ghost" data-opt="cancel">Cancelar</button></div>` : `<p>${after}</p>${id ? `<button type="button" class="ghost optimize-edit" data-opt="edit" data-id="${esc(id)}">Editar</button>` : ''}`}</div></li>`;
        }).join('')}</ol>
        ${notes.length ? `<details class="optimize-notes" open><summary>${notes.length} ${notes.length === 1 ? 'valor para conferir' : 'valores para conferir'} (não alterados)</summary><ul>${notes.map(n => `<li><span class="optimize-time">${clock(n.start)}</span> ${esc(n.motivo)}<br><span class="meta">“${esc(n.text)}”</span></li>`).join('')}</ul></details>` : ''}
        <div class="optimize-actions"><button type="button" class="sl-primary" data-opt="approve">Aprovar tudo e gerar as vozes →</button><button type="button" class="ghost" data-opt="manual">Ajustar no editor completo</button><span class="meta" data-opt-status role="status"></span></div>`}`;
  }
  const status = text => { const n = panel.querySelector('[data-opt-status]'); if (n) n.textContent = text; };

  async function refresh() {
    if (!folder || !U.plan?.somente_valores) { state = offers = null; render(); return; }
    const work = folder;
    if (loading === work) return;
    loading = work;
    try {
      const [s, o] = await Promise.all([U.call('otimizacao'), U.call('ofertas-estado')]);
      if (folder !== work) return;
      state = s; offers = o; render();
    } catch (e) { status(e.message); } finally { if (loading === work) loading = ''; }
  }

  async function saveEdit() {
    const row = U.plan.itens.find(r => r.id === editing), text = panel.querySelector('[data-opt-text]')?.value.trim();
    if (!row || !text) throw Error('O texto editado não pode ficar vazio. Escreva o texto ou clique em Cancelar.');
    const plan = await U.call('salvar', {itens: [{id: row.id, novo: text, speaker: row.speaker, aprovado: !!row.aprovado}]});
    U.acceptPlan(plan); editing = '';
  }

  panel.addEventListener('click', async e => {
    const button = e.target.closest('[data-opt]');
    if (!button || U.busy) return;
    const action = button.dataset.opt;
    try {
      if (action === 'edit') { editing = button.dataset.id; render(); panel.querySelector('[data-opt-text]')?.focus(); }
      else if (action === 'cancel') { editing = ''; render(); }
      else if (action === 'save') { button.disabled = true; await saveEdit(); render(); } else if (action === 'adapt') {
        const text = panel.querySelector('#optimize-retry').value.trim();
        if (!text) throw Error('Cole a task com os kits e os preços.');
        button.disabled = true; status('Localizando a oferta e adaptando os preços dos kits…');
        session.set(TASK, text);
        const d = await U.call('ofertas-adaptar', {demanda: text});
        U.acceptPlan(d.plano); offers = d; state = {...state, tarefa: text, erro_tarefa: undefined, adaptado: true}; render();
      } else if (action === 'approve') {
        button.disabled = true; status('Salvando os textos…');
        if (editing) await saveEdit();  // texto aberto em "Editar" entra antes de aprovar
        if (await U.flushDraft?.() === false) throw Error('Não foi possível salvar. Resolva o aviso de salvamento antes de continuar.');
        setReviewed(true); render();
        $('speech-texts')?.click();
        $('swap-all')?.click();
      } else if (action === 'manual') { setReviewed(true); render(); $('speech-texts')?.click(); }
      else if (action === 'reopen') { setReviewed(false); editing = ''; render(); }
    } catch (error) { status(error.message); button.disabled = false; }
  });

  document.addEventListener('optimization:state', refresh);
  document.addEventListener('swap:render', () => { if (folder && (!state || !offers)) refresh(); else render(); });
  document.addEventListener('ripagem:project-opened', () => { state = offers = null; editing = ''; });
})();
