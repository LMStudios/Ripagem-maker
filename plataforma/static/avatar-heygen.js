/* Etapa Takes → Avatar HeyGen: falas em que o speaker aparece em cena viram um take com lip-sync gerado pelo HeyGen
   (quadro do speaker + áudio final da fala). Cada take é conferido e aprovado pelo editor; só os aprovados entram
   no XML (faixa de vídeo do topo) e nas prévias. Nada é aprovado automaticamente. */
(() => {
  const R = window.RMJob;
  if (!R || !document.getElementById('flow-takes-content')) return;
  const esc = R.esc;
  const work = () => { try { return folder || ''; } catch (e) { return ''; } };
  const post = (action, body = {}) => R.call('/fatiador/trocas/' + action, {folder: work(), ...body});
  const fileUrl = rel => '/files/' + [work(), ...String(rel).split(/[\\/]/)].map(encodeURIComponent).join('/');
  const clock = ms => { const s = Math.floor((ms || 0) / 1000); return String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0'); };
  const num = n => Number(n).toLocaleString('pt-BR', {maximumFractionDigits: 1});
  const when = iso => { try { return new Date(iso).toLocaleString('pt-BR', {dateStyle: 'short', timeStyle: 'short'}); } catch (e) { return ''; } };
  const BUSY = ['preparando', 'gerando'];
  const STATUS = {
    preparando: ['Preparando', 'av-run'], gerando: ['Gerando no HeyGen', 'av-run'], interrompido: ['Interrompido', 'av-warn'],
    erro: ['Erro', 'av-bad'], descartado: ['Descartado', 'av-mute'],
  };

  const style = document.createElement('style');
  style.id = 'avatar-heygen-styles';
  style.textContent = `
  #avatar-heygen-panel{container-type:inline-size;min-width:0}
  #avatar-heygen-panel .av-box{border:1px solid var(--line,#2a2f3a);border-radius:10px;padding:10px 12px;margin:8px 0}
  #avatar-heygen-panel .av-term{display:flex;flex-direction:row;gap:8px;align-items:flex-start;font-size:13px;color:inherit;line-height:1.45;margin:6px 0}
  #avatar-heygen-panel .av-term input{margin-top:3px;flex:none}
  #avatar-heygen-panel .av-opts{display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end;margin:8px 0}
  #avatar-heygen-panel .av-opts label{min-width:150px}
  #avatar-heygen-panel .av-opts label.av-inline{flex-direction:row;align-items:center;gap:6px;min-width:0}
  #avatar-heygen-panel .av-list{max-height:min(70vh,820px);overflow:auto;border:1px solid var(--line,#2a2f3a);border-radius:10px}
  #avatar-heygen-panel .av-row{padding:10px 12px;border-bottom:1px solid var(--line,#2a2f3a);display:flex;flex-direction:column;gap:6px}
  #avatar-heygen-panel .av-row.av-off{opacity:.72}
  #avatar-heygen-panel .av-head{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
  #avatar-heygen-panel .av-head label{flex-direction:row;align-items:center;gap:4px;font-size:13px;color:inherit}
  #avatar-heygen-panel .av-time{font-variant-numeric:tabular-nums;opacity:.75;font-size:12px}
  #avatar-heygen-panel .av-text{margin:0;font-size:14px;overflow-wrap:anywhere}
  #avatar-heygen-panel .av-chip{padding:1px 8px;border-radius:8px;font-weight:600;font-size:11px;background:rgba(127,127,127,.18)}
  #avatar-heygen-panel .av-ok{background:rgba(88,196,138,.18);color:var(--ok,#58c48a)}
  #avatar-heygen-panel .av-warn{background:rgba(245,202,122,.2);color:var(--warn,#b7791f)}
  #avatar-heygen-panel .av-bad{background:rgba(240,110,110,.18);color:var(--err,#f07070)}
  #avatar-heygen-panel .av-run{background:rgba(127,127,255,.16);color:var(--acc,#5b3df5)}
  #avatar-heygen-panel .av-mute{opacity:.7}
  #avatar-heygen-panel .av-hints{margin:0;padding-left:18px;font-size:12px;color:var(--warn,#b7791f)}
  #avatar-heygen-panel .av-ctl{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
  #avatar-heygen-panel .av-ctl label{flex-direction:row;align-items:center;gap:4px;font-size:13px;color:inherit}
  #avatar-heygen-panel .av-still{height:54px;border-radius:6px;background:#000}
  #avatar-heygen-panel .av-frames{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,150px),1fr));gap:8px}
  #avatar-heygen-panel .av-frames button{padding:0;border:2px solid transparent;border-radius:8px;background:none;overflow:hidden;display:flex;flex-direction:column;color:inherit;font-weight:400;font-size:11px}
  #avatar-heygen-panel .av-frames button[aria-pressed=true]{border-color:var(--ok,#58c48a)}
  #avatar-heygen-panel .av-frames img{width:100%;aspect-ratio:16/9;object-fit:contain;background:#000;display:block}
  #avatar-heygen-panel .av-take{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:10px}
  #avatar-heygen-panel .av-take figure{margin:0;display:flex;flex-direction:column;gap:4px;font-size:12px}
  #avatar-heygen-panel .av-take video{width:100%;max-height:300px;background:#000;border-radius:8px}
  #avatar-heygen-panel .av-take audio{display:none}
  #avatar-heygen-panel .av-gen{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-top:10px}
  #avatar-heygen-panel .btn.sm,#avatar-heygen-panel button.sm{padding:5px 10px;font-size:12px}`;
  if (!document.getElementById('avatar-heygen-styles')) document.head.append(style);

  const host = document.getElementById('flow-takes-content');
  const card = document.createElement('section');
  card.className = 'card';
  card.id = 'avatar-heygen-panel';
  card.innerHTML = `<h3 style="margin:0">Avatar HeyGen · speaker em cena <span class="meta" id="av-summary"></span></h3>
   <p class="meta">Para falas em que o speaker aparece falando: o app envia um quadro do speaker e o áudio final da fala para a sua conta HeyGen e recebe um take com a boca sincronizada. Confira cada take ao lado do trecho original; só os aprovados entram no XML (faixa de vídeo do topo, sem áudio) e nas prévias.</p>
   <div class="av-box"><b>Conta HeyGen</b><div id="av-account"></div></div>
   <div class="av-box" id="av-speakers" hidden></div>
   <div class="av-opts">
    <label>Motor<select id="av-motor"></select></label>
    <label>Resolução<select id="av-resolucao"></select></label>
    <label class="av-inline" id="av-menos-box"><input type="checkbox" id="av-menos"> Menos movimento</label>
    <label>Mostrar<select id="av-filter"><option value="mencao">Falas com menção ao produto</option><option value="todas">Todas as falas aprovadas</option><option value="cena">Speaker em cena</option><option value="takes">Com take gerado</option></select></label>
   </div>
   <p class="err" id="av-error" role="alert"></p>
   <div class="av-list" id="av-list" role="list"></div>
   <div class="row" style="margin-top:6px"><button type="button" class="ghost" id="av-more" hidden>Mostrar mais falas</button></div>
   <div class="av-gen"><button type="button" id="av-go" disabled>Gerar takes</button><span class="meta" id="av-cost" aria-live="polite"></span></div>
   <p class="meta" id="av-why"></p>
   <div id="av-progress" hidden></div>`;
  host.append(card);
  const $ = id => card.querySelector('#' + CSS.escape(id));

  let data = null, scope = '', picked = new Set(), touched = false, filter = null, limit = 40, frames = {}, watching = null, balance = null, stale = true, loading = false;
  const motor = () => (data?.motores || []).find(m => m.id === $('av-motor').value) || data?.motores?.[0];
  const authorized = speaker => !!data?.speakers.find(s => s.speaker === speaker)?.autorizado;
  const running = () => !!(watching || data?.tarefa);
  // Por que uma fala não pode entrar na geração agora ('' = pode).
  function blocker(l) {
    if (!l.candidata) return l.motivo || 'Aprove o áudio atual desta fala antes do avatar.';
    if (l.dicas.some(d => d.tipo === 'speaker_pendente')) return 'Confirme o speaker desta fala.';
    if (!l.em_cena) return 'Marque “Speaker em cena” para gerar.';
    if (BUSY.includes(l.status)) return 'Geração em andamento.';
    if (l.retomavel) return 'Já existe um vídeo criado no HeyGen: use Retomar ou Refazer.';
    if (l.atual) return 'Já tem um take atual: use Refazer para gerar outro.';
    if (!authorized(l.speaker)) return `Autorize o uso da imagem do Speaker ${l.speaker} acima.`;
    return '';
  }
  const eligible = () => (data?.linhas || []).filter(l => !blocker(l));
  // Só cobra o que está na tela (filtro + limite): nada escondido entra na geração.
  const selected = () => { const shown = new Set(visible().slice(0, limit).map(l => l.id)); return eligible().filter(l => picked.has(l.id) && shown.has(l.id)); };
  const costKey = m => { const r = $('av-resolucao')?.value; return r === '4k' ? `${m.id}@${r}` : m.id; };
  const cost = rows => { const m = motor(); if (!m) return 0; const k = costKey(m); return rows.reduce((sum, l) => sum + (l.creditos?.[k] ?? l.creditos?.[m.id] ?? 0), 0); };

  /* ---------- conta ---------- */
  let account = null;
  function mountAccount() {
    if (account || !window.RMHeygen) { if (!window.RMHeygen) $('av-account').innerHTML = '<p class="meta">Conecte sua conta HeyGen em <a href="/#/ferramenta/heygen" target="_blank" rel="noopener">Ferramentas → Avatar HeyGen</a>.</p>'; return; }
    account = window.RMHeygen.accountCard($('av-account'), {compact: true, onChange: d => {
      balance = d?.conectado && d.creditos != null ? d.creditos : null;
      if (data && d && !!d.conectado !== !!data.conta?.conectado) { data.conta = {...data.conta, conectado: !!d.conectado}; }
      controls();
    }});
  }

  /* ---------- desenho ---------- */
  function speakers() {
    const box = $('av-speakers');
    const list = (data?.speakers || []).filter(s => s.falas > 0);
    box.hidden = !list.length;
    box.innerHTML = list.length ? `<b>Autorização de uso da imagem</b><p class="meta">Marque para cada speaker antes de gerar. A confirmação fica registrada no projeto com data e editor.</p>${list.map(s => `
      <label class="av-term"><input type="checkbox" data-av-auth="${esc(s.speaker)}" ${s.autorizado ? 'checked' : ''}>
       <span><b>Speaker ${esc(s.speaker)}</b> · ${esc(data.termo)}${s.autorizado && s.confirmado_em ? `<br><span class="meta">Confirmado em ${esc(when(s.confirmado_em))}${s.editor ? ' por ' + esc(s.editor) : ''}.</span>` : ''}</span></label>`).join('')}` : '';
  }
  function options() {
    const sel = $('av-motor'), prev = sel.value;
    sel.innerHTML = (data.motores || []).map(m => `<option value="${esc(m.id)}">${esc(m.nome)}</option>`).join('');
    sel.value = (data.motores || []).some(m => m.id === prev) ? prev : data.motor_padrao;
    if (!sel.value && data.motores?.length) sel.value = data.motores[0].id;
    resolutions();
  }
  function resolutions() {
    const m = motor(), res = $('av-resolucao'), prev = res.value || '1080p';
    if (!m) return;
    res.innerHTML = m.resolucoes.map(r => `<option value="${esc(r)}">${esc(r)}</option>`).join('');
    res.value = m.resolucoes.includes(prev) ? prev : m.resolucoes.includes('1080p') ? '1080p' : m.resolucoes[0];
    $('av-menos-box').hidden = !m.menos_movimento;
    if (!m.menos_movimento) $('av-menos').checked = false;
  }
  function visible() {
    const f = $('av-filter').value;
    return (data?.linhas || []).filter(l => f === 'todas' || (f === 'mencao' && l.mencao_produto) || (f === 'cena' && l.em_cena) || (f === 'takes' && (l.status || l.take_url)));
  }
  function chipOf(l) {
    if (l.status === 'pronto') {
      if (l.aprovado) return ['Aprovado · no XML', 'av-ok'];
      if (l.desatualizado) return ['Desatualizado', 'av-warn'];
      return ['Pronto para conferir', 'av-warn'];
    }
    return STATUS[l.status] || null;
  }
  function takeBlock(l) {
    if (!l.take_url) return '';
    const fit = window.SwapUX?.plan?.itens?.find(r => r.id === l.id)?.audio?.fit;
    const sync = l.sincronia_ms == null ? 'Sincronia não medida automaticamente: confira assistindo.'
      : `Sincronia medida: ${l.sincronia_ms > 0 ? '+' : ''}${l.sincronia_ms} ms${Math.abs(l.sincronia_ms) > 1000 / (data.fps || 30) ? ' (corrigida no encaixe)' : ''}.`;
    return `<div class="av-take">
      <figure><video controls preload="metadata" playsinline data-av-sync src="${esc(l.take_url)}"></video>${fit ? `<audio preload="auto" src="${esc(fileUrl(fit))}"></audio>` : ''}
       <figcaption>Take do avatar${fit ? ' · com o áudio novo da fala' : ' · sem áudio (o take entra só como imagem)'}</figcaption></figure>
      <figure><video controls preload="metadata" playsinline src="${esc(l.original_url)}"></video><figcaption>Trecho original (para comparar)</figcaption></figure>
     </div><p class="meta">${esc(sync)}${l.creditos_usados != null ? ` · ${num(l.creditos_usados)} crédito(s) usados` : ''}${l.historico ? ` · ${l.historico} versão(ões) anterior(es)` : ''}</p>`;
  }
  function actions(l) {
    const busy = running();
    const b = [];
    if (l.retomavel) b.push(`<button type="button" class="sm" data-av-act="retomar" data-id="${esc(l.id)}" ${busy ? 'disabled' : ''}>Retomar</button>`);
    if (l.status === 'pronto' && l.atual && !l.aprovado && l.assinatura) b.push(`<button type="button" class="sm" data-av-act="aprovar" data-id="${esc(l.id)}">Aprovar take</button>`);
    if (l.status && !BUSY.includes(l.status)) b.push(`<button type="button" class="ghost sm" data-av-act="refazer" data-id="${esc(l.id)}" ${busy ? 'disabled' : ''}>Refazer</button>`);
    if (l.status && !['descartado', ...BUSY].includes(l.status)) b.push(`<button type="button" class="ghost sm" data-av-act="descartar" data-id="${esc(l.id)}" ${busy ? 'disabled' : ''}>Descartar</button>`);
    return b.length ? `<div class="av-ctl">${b.join('')}</div>` : '';
  }
  function frameBlock(l) {
    const f = frames[l.id];
    if (!f) return '';
    if (f.loading) return '<p class="meta"><span class="rm-spin"></span> Lendo quadros do vídeo original…</p>';
    if (f.erro) return `<p class="err">${esc(f.erro)}</p>`;
    return `<p class="meta">Escolha a imagem que vai para o HeyGen: rosto de frente, boca fechada, sem o produto antigo.</p><div class="av-frames">${f.quadros.map(q => `
      <button type="button" data-av-frame="${esc(l.id)}" data-ms="${q.ms}" aria-pressed="${q.ms === l.quadro_ms}"><img src="${esc(q.url)}" alt="" loading="lazy"><span>${clock(q.ms)}.${String(q.ms % 1000).padStart(3, '0')}${q.inicio ? ' · início da fala' : ''}</span></button>`).join('')}</div>`;
  }
  function row(l) {
    const chip = chipOf(l), why = blocker(l), busy = running();
    const hints = l.dicas.map(d => `<li>${esc(d.texto)}</li>`).join('');
    return `<div class="av-row${l.candidata ? '' : ' av-off'}" role="listitem" data-row="${esc(l.id)}">
      <div class="av-head">
       <label title="${esc(why || 'Incluir na próxima geração')}"><input type="checkbox" data-av-pick="${esc(l.id)}" ${!why && picked.has(l.id) ? 'checked' : ''} ${why || busy ? 'disabled' : ''}> Fala ${l.numero}</label>
       <span class="av-time">${clock(l.inicio_ms)}–${clock(l.fim_ms)} · ${num(l.duracao_s || (l.fim_ms - l.inicio_ms) / 1000)} s · Speaker ${esc(l.speaker)}</span>
       ${l.mencao_produto ? '<span class="av-chip">menção ao produto</span>' : ''}
       ${chip ? `<span class="av-chip ${chip[1]}">${esc(chip[0])}</span>` : ''}
       ${l.candidata && l.creditos && motor() && !l.atual ? `<span class="av-time">≈ ${l.creditos[motor().id] ?? '—'} créditos</span>` : ''}
      </div>
      <p class="av-text">${esc(l.texto)}</p>
      ${hints ? `<ul class="av-hints">${hints}</ul>` : ''}
      ${l.candidata ? `<div class="av-ctl">
        <label><input type="checkbox" data-av-cena="${esc(l.id)}" ${l.em_cena ? 'checked' : ''} ${busy && BUSY.includes(l.status) ? 'disabled' : ''}> Speaker em cena</label>
        ${l.quadro_url ? `<img class="av-still" src="${esc(l.quadro_url)}" alt="Quadro escolhido" loading="lazy">` : ''}
        ${data.video ? `<button type="button" class="ghost sm" data-av-frames="${esc(l.id)}" aria-expanded="${!!frames[l.id]}">${frames[l.id] ? 'Fechar quadros' : 'Escolher quadro'}</button>` : ''}
        ${l.em_cena ? `<span class="meta">Quadro em ${clock(l.quadro_ms)}.${String(l.quadro_ms % 1000).padStart(3, '0')}</span>` : ''}
       </div>` : `<p class="meta">${esc(l.motivo || '')}</p>`}
      ${frameBlock(l)}
      ${l.desatualizado ? '<p class="err">Este take ficou desatualizado (o áudio, o texto ou o vídeo mudou): gere de novo ou descarte.</p>' : ''}
      ${l.status === 'interrompido' ? `<p class="meta" style="color:var(--warn,#b7791f)">A geração foi interrompida.${l.retomavel ? ' O vídeo já foi criado no HeyGen: use Retomar para baixar sem gastar créditos de novo.' : ' Gere de novo ou descarte.'}</p>` : ''}
      ${l.erro && l.status !== 'pronto' ? `<p class="err">${esc(l.erro)}</p>` : ''}
      ${l.status === 'pronto' && l.atual && !l.aprovado ? '<p class="meta">Assista ao take com o áudio novo e compare com o original. Aprove só se a boca acompanhar a fala.</p>' : ''}
      ${l.status !== 'descartado' ? takeBlock(l) : ''}
      ${actions(l)}
     </div>`;
  }
  function controls() {
    const btn = $('av-go'), cost$ = $('av-cost'), why = $('av-why');
    if (!data) { btn.disabled = true; cost$.textContent = ''; why.textContent = ''; return; }
    const rows = selected(), total = cost(rows), connected = !!data.conta?.conectado;
    const missing = [];
    if (!data.video) missing.push('este trabalho tem só áudio: o avatar precisa do vídeo original');
    if (!connected) missing.push('conecte a conta HeyGen');
    if (!rows.length) missing.push('marque as falas com o speaker em cena e selecione quais gerar');
    if (running()) missing.length = 0;
    btn.disabled = running() || missing.length > 0;
    btn.textContent = rows.length ? `Gerar ${rows.length} take${rows.length > 1 ? 's' : ''} (≈ ${total} créditos)` : 'Gerar takes';
    cost$.innerHTML = rows.length ? `≈ <b>${total}</b> crédito(s) da sua conta HeyGen${balance != null ? ` · saldo <b>${num(balance)}</b>` : ''}${balance != null && balance < total ? ' · <span style="color:var(--warn,#b7791f)">o saldo pode não ser suficiente</span>' : ''}` : '';
    why.textContent = running() ? 'Geração em andamento. Os takes ficam salvos no projeto; você pode continuar editando outras etapas.' : missing.length ? 'Para gerar: ' + missing.join('; ') + '.' : 'Cada take tem cobrança mínima no HeyGen; a estimativa soma fala por fala. Os takes gerados não entram no XML até você aprovar.';
  }
  function summary() {
    const lines = data?.linhas || [];
    const approved = lines.filter(l => l.aprovado).length, review = lines.filter(l => l.status === 'pronto' && l.atual && !l.aprovado).length;
    const attention = lines.filter(l => l.desatualizado || l.status === 'interrompido').length;
    $('av-summary').textContent = data ? [approved ? approved + ' aprovado(s) no XML' : '', review ? review + ' para conferir' : '', attention ? attention + ' com pendência' : ''].filter(Boolean).map(t => '· ' + t).join(' ') : '';
    const badge = document.getElementById('sl-count-avatar');
    if (badge) { const n = review + attention; badge.textContent = n ? n + ' para conferir' : approved ? approved + ' no XML' : ''; badge.hidden = !n && !approved; badge.className = 'sl-count' + (n ? ' warn' : ''); }
  }
  function render() {
    const list = $('av-list');
    if (!data) { list.innerHTML = '<p class="meta" style="padding:10px">Abra um projeto com falas e áudios aprovados.</p>'; summary(); controls(); return; }
    const rows = visible();
    list.innerHTML = rows.slice(0, limit).map(row).join('') || `<p class="meta" style="padding:10px">${data.linhas.length ? 'Nenhuma fala com esse filtro.' : 'Aprove falas e áudios na etapa Falas para usar o avatar.'}</p>`;
    $('av-more').hidden = rows.length <= limit;
    summary(); controls();
    syncPlayers();
  }
  // O take não tem áudio: toca junto o áudio novo da fala, no mesmo tempo do vídeo.
  function syncPlayers() {
    card.querySelectorAll('video[data-av-sync]').forEach(v => {
      const a = v.parentElement.querySelector('audio');
      if (!a || v.dataset.avBound) return;
      v.dataset.avBound = '1';
      const align = () => { if (Math.abs(a.currentTime - v.currentTime) > .08) a.currentTime = v.currentTime; };
      v.addEventListener('play', () => { align(); a.play().catch(() => {}); });
      v.addEventListener('pause', () => a.pause());
      v.addEventListener('seeked', align);
      v.addEventListener('ratechange', () => { a.playbackRate = v.playbackRate; });
      v.addEventListener('volumechange', () => { a.muted = v.muted; a.volume = v.volume; });
      v.addEventListener('ended', () => a.pause());
    });
  }

  /* ---------- dados ---------- */
  const shown = () => card.isConnected && !card.closest('[hidden]') && getComputedStyle(card).display !== 'none';
  async function refresh(force) {
    const current = work();
    if (current !== scope) { scope = current; data = null; picked = new Set(); touched = false; filter = null; frames = {}; limit = 40; stale = true; balance = null; render(); }
    if (!force && !shown()) { stale = true; return; }
    mountAccount();
    if (!current || loading) return;
    loading = true;
    try {
      const next = await post('avatar-estado');
      if (work() !== current) return;
      apply(next);
      stale = false;
      $('av-error').textContent = '';
    } catch (e) {
      if (work() !== current) return;
      data = null; render();
      $('av-error').textContent = /transcricao_bruta|plano|No such file|não encontrado/i.test(e.message) ? '' : e.message;
    } finally { loading = false; }
  }
  function apply(next) {
    const first = !data;
    data = next;
    if (first) {
      options();
      if (!filter) { filter = data.linhas.some(l => l.mencao_produto) ? 'mencao' : 'todas'; $('av-filter').value = filter; }
    }
    // Sem escolha do editor, a seleção segue a sugestão do servidor; depois, só remove o que deixou de ser possível.
    const ok = new Set(eligible().map(l => l.id));
    picked = touched ? new Set([...picked].filter(id => ok.has(id))) : new Set((data.selecao?.linhas || []).filter(id => ok.has(id)));
    speakers();
    render();
    if (data.tarefa && watching !== data.tarefa.id) watch(data.tarefa);
  }
  function watch(job) {
    watching = job.id;
    controls();
    R.watch(job, $('av-progress'), {
      onDone: r => { watching = null; refresh(true); account?.refresh(true); const errs = r?.erros || []; return `<p class="meta">${(r?.gerados || []).length} take(s) pronto(s): assista e aprove cada um abaixo.${errs.length ? ` ${errs.length} com erro — veja na fala.` : ''}</p>`; },
      onError: () => { watching = null; refresh(true); },
    });
  }

  /* ---------- ações ---------- */
  async function act(fn) {
    $('av-error').textContent = '';
    try { const next = await fn(); if (next && next.linhas) apply(next); return next; }
    catch (e) { $('av-error').textContent = e.message; return null; }
  }
  card.addEventListener('change', async e => {
    const t = e.target;
    if (t.dataset.avPick) { touched = true; t.checked ? picked.add(t.dataset.avPick) : picked.delete(t.dataset.avPick); controls(); return; }
    if (t.dataset.avAuth !== undefined) {
      const on = t.checked; t.disabled = true;
      const r = await act(() => post('avatar-autorizar', {speaker: t.dataset.avAuth, autorizado: on}));
      if (!r) { t.checked = !on; t.disabled = false; }
      return;
    }
    if (t.dataset.avCena) {
      const on = t.checked; t.disabled = true;
      const r = await act(() => post('avatar-marcar', {id: t.dataset.avCena, em_cena: on}));
      if (!r) { t.checked = !on; t.disabled = false; }
      return;
    }
    if (t.id === 'av-motor') { resolutions(); render(); return; }
    if (t.id === 'av-resolucao') { controls(); return; }
    if (t.id === 'av-filter') { filter = t.value; limit = 40; render(); }
  });
  card.addEventListener('click', async e => {
    const t = e.target.closest('button');
    if (!t || t.disabled) return;
    if (t.dataset.avFrames) {
      const id = t.dataset.avFrames;
      if (frames[id]) { delete frames[id]; render(); return; }
      frames[id] = {loading: true}; render();
      try { const r = await post('avatar-quadros', {id}); if (frames[id]) frames[id] = r; }
      catch (error) { if (frames[id]) frames[id] = {erro: error.message}; }
      render();
      return;
    }
    if (t.dataset.avFrame) {
      const id = t.dataset.avFrame;
      t.disabled = true;
      await act(() => post('avatar-marcar', {id, em_cena: true, quadro_ms: Number(t.dataset.ms)}));
      if (frames[id] && !frames[id].loading) frames[id].quadro_ms = Number(t.dataset.ms);
      render();
      return;
    }
    const kind = t.dataset.avAct, id = t.dataset.id;
    if (kind) {
      const l = data?.linhas.find(x => x.id === id);
      if ((kind === 'refazer' || kind === 'descartar') && l?.retomavel && !confirm('O vídeo já criado no HeyGen (créditos já usados) será deixado de lado. Gerar de novo gasta créditos outra vez. Continuar?')) return;
      t.disabled = true;
      if (kind === 'aprovar') await act(() => post('avatar-aprovar', {id, assinatura: l?.assinatura || ''}));
      else if (kind === 'refazer') await act(() => post('avatar-refazer', {id}));
      else if (kind === 'descartar') await act(() => post('avatar-descartar', {id}));
      else if (kind === 'retomar') { const job = await act(() => post('avatar-retomar', {id})); if (job?.id) { watch(job); refresh(true); } }
      if (t.isConnected) t.disabled = false;
      return;
    }
    if (t.id === 'av-more') { limit += 40; render(); return; }
    if (t.id === 'av-go') {
      const rows = selected(), m = motor();
      if (!rows.length || !m) return;
      const total = cost(rows);
      t.disabled = true;
      const job = await act(() => post('avatar-gerar', {ids: rows.map(l => l.id), motor: m.id, resolucao: $('av-resolucao').value,
        menos_movimento: !!m.menos_movimento && $('av-menos').checked, autoriza_creditos: total}));
      if (job?.id) { touched = false; watch(job); refresh(true); }
      else { if (/custo mudou/i.test($('av-error').textContent)) refresh(true); controls(); }
    }
  });

  /* ---------- integração com a página ---------- */
  function tab() {
    const tabs = document.querySelector('[data-sl-tabbed] .sl-tabs');
    if (!tabs || tabs.querySelector('[data-sl-go="avatar"]')) return;
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'ghost'; b.dataset.slGo = 'avatar';
    b.innerHTML = 'Avatar HeyGen<span class="sl-count" id="sl-count-avatar" hidden></span>';
    tabs.append(b);
    card.dataset.slTab = 'avatar';
    const on = tabs.querySelector('[aria-selected="true"]')?.dataset.slGo === 'avatar';
    card.classList.toggle('sl-tab-on', on);
    b.addEventListener('click', () => setTimeout(() => refresh(), 0));
    summary();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', tab); else setTimeout(tab, 0);
  document.querySelectorAll('[data-flow-step="4"]').forEach(b => b.addEventListener('click', () => setTimeout(() => refresh(), 300)));
  const previous = window.loadSwapPlan;
  if (previous) window.loadSwapPlan = async (...args) => { await previous(...args); refresh(); };
  window.AvatarHeygenUX = {refresh: () => refresh(true), get state() { return data; }};
  render();
})();
