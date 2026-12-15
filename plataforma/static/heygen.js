/* Avatar HeyGen (ferramenta avulsa): foto + áudio → vídeo com lip-sync pela conta HeyGen do próprio editor.
   O cartão da conta (conectar, saldo, diagnóstico, sair) também aparece em Ajustes → Integrações. */
(() => {
 const R = window.RMJob;
 if (!R || window.RMHeygen) return;
 const esc = R.esc, call = R.call;
 const BASE = '/api/ferramentas/heygen/';
 const KEY = 'rm.heygen.sessao';
 const ACTIVE = ['na_fila', 'executando'];
 const num = n => Number(n).toLocaleString('pt-BR', {maximumFractionDigits: 1});
 const media = (rel, name) => '/ferramentas/arquivo/' + (rel + '/' + name).split('/').map(encodeURIComponent).join('/');
 // Só abre páginas de login seguras (ou o próprio computador, nos testes).
 const safeUrl = u => /^https:\/\/[^\s"'<>]+$/i.test(u || '') || /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?\/[^\s"'<>]*$/i.test(u || '') ? u : '';

 const css = document.createElement('style');
 css.id = 'heygen-styles';
 css.textContent = `
 .hg-account .hg-line{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:6px 0}
 .hg-account .hg-dot{width:9px;height:9px;border-radius:50%;background:var(--mute);flex:none}
 .hg-account .hg-dot.on{background:var(--ok)}
 .hg-account .hg-dot.wait{background:var(--warn)}
 .hg-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:16px;margin:8px 0 12px}
 .hg-drop{border:1px dashed var(--line-2,var(--line));border-radius:12px;padding:12px;display:flex;flex-direction:column;gap:8px;min-width:0}
 .hg-drop img{max-width:100%;max-height:260px;object-fit:contain;border-radius:8px;background:#000;align-self:flex-start}
 .hg-drop audio{width:100%}
 #hg-foto-out,#hg-audio-out{display:flex;flex-direction:column;gap:4px;min-width:0;overflow-wrap:anywhere}
 .hg-opts{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end;margin:8px 0}
 .hg-opts label.f{min-width:160px}
 .hg-term{display:flex;gap:10px;align-items:flex-start;border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin:10px 0;font-size:14px;line-height:1.45}
 .hg-term input{margin-top:3px;flex:none}
 .hg-cost{font-size:15px;margin:10px 0 6px}
 .hg-cost b{font-variant-numeric:tabular-nums}
 .hg-result video{width:100%;max-height:480px;background:#000;border-radius:10px;margin:8px 0}
 .hg-account .small{font-size:12px} .hg-account .mute{color:var(--mute)}
 .hg-hidden{display:none!important}`;
 if (!document.getElementById('heygen-styles')) document.head.append(css);

 /* ------------------------------------------------------------------ conta */
 // Cartão da conta HeyGen do editor. onChange recebe o estado sempre que ele muda (conectou, saiu, saldo).
 function accountCard(host, opts = {}) {
  const card = document.createElement(opts.compact ? 'div' : 'section');
  card.className = (opts.compact ? '' : 'card ') + 'hg-account';
  card.innerHTML = (opts.compact ? '' : `<h2>${esc(opts.title || 'Conta HeyGen')}</h2>
   <p class="small mute">Cada editor usa a própria conta HeyGen. Os créditos gastos são os da conta conectada; o acesso fica guardado no cofre do sistema deste computador.</p>`)
   + `<div data-hg-body><p class="small mute">Verificando a conta…</p></div><p role="status" class="small" data-hg-msg></p>`;
  host.append(card);
  const body = card.querySelector('[data-hg-body]'), msg = card.querySelector('[data-hg-msg]');
  let data = null, timer = null, deadline = 0;
  const say = (text, err) => { msg.textContent = text || ''; msg.className = 'small' + (err ? ' rm-err' : ''); };
  function render() {
   const d = data || {conectado: false, login: {}};
   const login = d.login || {}, waiting = login.estado === 'aguardando';
   let html;
   if (d.conectado) {
    const who = [d.nome, d.email].filter(Boolean).map(esc).join(' · ');
    const credits = d.creditos == null ? '' : ` · <b>${num(d.creditos)}</b> créditos`;
    html = `<div class="hg-line"><span class="hg-dot on" aria-hidden="true"></span><b>Conectada</b>${who ? ' · ' + who : ''}${d.plano ? ' · plano ' + esc(d.plano) : ''}${credits}</div>
     ${d.erro ? `<p class="small rm-err">${esc(d.erro)}</p>` : ''}
     <div class="row" style="gap:8px;flex-wrap:wrap"><button type="button" class="btn sm" data-hg-saldo>Atualizar saldo</button><button type="button" class="btn sm ghost" data-hg-diag>Diagnóstico</button><button type="button" class="btn sm ghost" data-hg-sair>Sair da conta</button></div>
     <div data-hg-diag-out></div>`;
   } else if (waiting) {
    const url = safeUrl(login.url);
    html = `<div class="hg-line"><span class="hg-dot wait" aria-hidden="true"></span><span class="rm-spin"></span><b>Aguardando você entrar no HeyGen</b></div>
     <p class="small mute">Entre na sua conta HeyGen na página que abriu no navegador e autorize o Ripagem Maker. Esta tela atualiza sozinha.</p>
     <div class="row" style="gap:8px;flex-wrap:wrap">${url ? `<button type="button" class="btn sm" data-hg-open="${esc(url)}">Abrir a página de login</button>` : ''}<button type="button" class="btn sm ghost" data-hg-sair>Cancelar</button></div>`;
   } else {
    html = `<div class="hg-line"><span class="hg-dot" aria-hidden="true"></span><b>Não conectada</b></div>
     ${login.estado === 'erro' && login.erro ? `<p class="small rm-err">${esc(login.erro)}</p>` : ''}
     ${d.erro ? `<p class="small rm-err">${esc(d.erro)}</p>` : ''}
     <div class="row" style="gap:8px"><button type="button" class="btn sm pri" data-hg-conectar>Conectar conta HeyGen</button></div>`;
   }
   body.innerHTML = html;
  }
  function changed() { render(); if (opts.onChange) try { opts.onChange(data); } catch (e) { /* a tela que usa o cartão trata seus erros */ } }
  async function load(saldo) {
   try { data = await call(BASE + 'conta' + (saldo ? '?saldo=1' : '')); }
   catch (e) { data = {conectado: false, login: {}, erro: e.message}; }
   changed();
   if (data.login?.estado === 'aguardando' && !data.conectado) poll();
   return data;
  }
  function poll() {
   clearTimeout(timer);
   if (!deadline) deadline = Date.now() + 320000;
   timer = setTimeout(async () => {
    if (!card.isConnected) return;
    let d;
    try { d = await call(BASE + 'conta'); } catch (e) { poll(); return; }
    if (d.conectado) { deadline = 0; say('Conta HeyGen conectada.'); await load(true); return; }
    if (d.login?.estado === 'aguardando' && Date.now() < deadline) { if (!data || data.login?.estado !== 'aguardando') { data = d; changed(); } poll(); return; }
    deadline = 0; data = d; changed();
    if (d.login?.estado !== 'erro') say('O login não foi concluído. Clique em Conectar para tentar de novo.', true);
   }, 2000);
  }
  card.addEventListener('click', async e => {
   const b = e.target.closest('button'); if (!b || b.disabled) return;
   if (b.dataset.hgOpen) { const url = safeUrl(b.dataset.hgOpen); if (url) window.open(url, '_blank', 'noopener'); return; }
   b.disabled = true; say('');
   try {
    if (b.hasAttribute('data-hg-conectar')) {
     say('Abrindo o login do HeyGen no navegador…');
     const r = await call(BASE + 'conectar', {});
     data = {...(data || {}), conectado: false, erro: null, login: {estado: r.estado || 'aguardando', url: r.url, erro: null}};
     changed(); say(''); deadline = Date.now() + 320000; poll();
    } else if (b.hasAttribute('data-hg-sair')) {
     clearTimeout(timer); deadline = 0;
     const r = await call(BASE + 'sair', {});
     data = r; changed(); say('Conta desconectada deste computador.');
    } else if (b.hasAttribute('data-hg-saldo')) {
     await load(true);
    } else if (b.hasAttribute('data-hg-diag')) {
     const out = card.querySelector('[data-hg-diag-out]');
     out.innerHTML = '<p class="small mute"><span class="rm-spin"></span> Consultando o HeyGen…</p>';
     const d = await call(BASE + 'diagnostico', {});
     out.innerHTML = d.ok
      ? `<p class="small rm-ok">Tudo certo: as ferramentas de vídeo do HeyGen estão disponíveis nesta conta (${(d.ferramentas || []).length} no total).</p>`
      : `<p class="small rm-err">Faltam ferramentas no HeyGen: ${esc((d.faltando || []).join(', '))}. O HeyGen pode ter mudado a API; avise o suporte do Ripagem Maker.</p>`;
    }
   } catch (error) {
    say(error.message, true);
    if (b.hasAttribute('data-hg-diag')) card.querySelector('[data-hg-diag-out]').innerHTML = '';
   } finally { if (b.isConnected) b.disabled = false; }
  });
  load(true);
  return {card, refresh: load, get state() { return data; }};
 }
 window.RMHeygen = {accountCard, safeUrl};
 // Na troca de potes (sem roteador) só o cartão da conta é usado.
 if (typeof routes === 'undefined') return;

 /* ------------------------------------------------------------------ ferramenta avulsa */
 function upload(kind, file, session, onProgress) {
  return new Promise((resolve, reject) => {
   const x = new XMLHttpRequest();
   x.open('POST', BASE + 'upload?tipo=' + kind);
   x.setRequestHeader('X-Filename', encodeURIComponent(file.name));
   if (session) x.setRequestHeader('X-Sessao', session);
   x.upload.onprogress = e => e.lengthComputable && onProgress(e.loaded / e.total);
   x.onload = () => { let d = {}; try { d = JSON.parse(x.responseText); } catch (e) { } x.status === 200 ? resolve(d) : reject(Error(d.erro || 'Falha no envio (HTTP ' + x.status + ').')); };
   x.onerror = () => reject(Error('O app local não respondeu.'));
   x.send(file);
  });
 }
 const saved = () => { try { return JSON.parse(sessionStorage.getItem(KEY) || 'null') || {}; } catch (e) { return {}; } };
 const save = s => { try { sessionStorage.setItem(KEY, JSON.stringify(s)); } catch (e) { } };

 routes['/ferramenta/heygen'] = async () => {
  const view = document.getElementById('view');
  view.innerHTML = `<div class="page-h"><div><h1>Avatar HeyGen</h1><p>Envie uma foto de rosto e um áudio: o HeyGen gera um vídeo com a boca sincronizada à fala, usando os créditos da sua conta.</p></div><a class="btn" href="#/ferramentas">← Ferramentas</a></div>
   <div id="hg-account-host"></div>
   <section class="card" id="hg-form">
    <h2>Foto e áudio</h2>
    <div class="hg-grid">
     <div class="hg-drop"><label class="f">Foto de rosto (JPG, PNG, WEBP ou HEIC)<input type="file" id="hg-foto" accept=".jpg,.jpeg,.png,.webp,.heic,image/jpeg,image/png,image/webp,image/heic"></label>
      <p class="small mute">De frente, bem iluminada, com o rosto inteiro visível e a boca fechada.</p><div id="hg-foto-out"></div></div>
     <div class="hg-drop"><label class="f">Áudio da fala (MP3, WAV, M4A, AAC) ou vídeo com a fala (MP4, MOV)<input type="file" id="hg-audio" accept=".mp3,.wav,.m4a,.aac,.mp4,.mov,audio/*,video/mp4,video/quicktime"></label>
      <p class="small mute">De um vídeo, o app usa só o áudio. O custo depende da duração.</p><div id="hg-audio-out"></div></div>
    </div>
    <div id="hg-upload" hidden></div>
    <div class="hg-opts">
     <label class="f">Motor<select id="hg-motor"></select></label>
     <label class="f">Proporção<select id="hg-proporcao"><option value="16:9">16:9 · horizontal</option><option value="9:16">9:16 · vertical</option></select></label>
     <label class="f">Resolução<select id="hg-resolucao"></select></label>
     <label class="row" id="hg-menos-box" style="gap:6px;align-items:center"><input type="checkbox" id="hg-menos"> Menos movimento</label>
    </div>
    <label class="hg-term"><input type="checkbox" id="hg-termo"><span id="hg-termo-text"></span></label>
    <p class="hg-cost" id="hg-cost" aria-live="polite"></p>
    <p class="small rm-err" id="hg-error" role="alert"></p>
    <div class="row" style="gap:8px;flex-wrap:wrap"><button type="button" class="btn pri" id="hg-go" disabled>Gerar vídeo</button><button type="button" class="btn ghost" id="hg-new">Começar outro vídeo</button></div>
    <p class="small mute" id="hg-why"></p>
    <div id="hg-resume"></div>
    <div id="hg-progress" hidden></div>
    <div id="hg-result" class="hg-result"></div>
   </section>`;
  const q = id => view.querySelector('#' + id);
  let s = saved(), engines = [], account = null, estimate = null, running = null, aspectTouched = false, seq = 0;
  const box = q('hg-progress');

  const motor = () => engines.find(m => m.id === q('hg-motor').value) || engines[0];
  function syncOptions() {
   const m = motor(); if (!m) return;
   const res = q('hg-resolucao'), current = res.value || '1080p';
   res.innerHTML = m.resolucoes.map(r => `<option value="${esc(r)}">${esc(r)}</option>`).join('');
   res.value = m.resolucoes.includes(current) ? current : (m.resolucoes.includes('1080p') ? '1080p' : m.resolucoes[0]);
   q('hg-menos-box').classList.toggle('hg-hidden', !m.menos_movimento);
   if (!m.menos_movimento) q('hg-menos').checked = false;
  }
  function controls() {
   const missing = [];
   if (!account?.conectado) missing.push('conecte a conta HeyGen');
   if (!s.foto) missing.push('envie a foto');
   if (!s.audio) missing.push('envie o áudio');
   if (!q('hg-termo').checked) missing.push('confirme a autorização de uso da imagem');
   if (s.audio && !estimate) missing.push('aguarde a estimativa de créditos');
   const busy = !!running;
   q('hg-go').disabled = busy || missing.length > 0;
   q('hg-go').textContent = estimate ? `Confirmar e gerar (≈ ${estimate.creditos} créditos)` : 'Gerar vídeo';
   q('hg-why').textContent = busy ? 'Geração em andamento. Você pode sair desta tela: ela continua no app.' : missing.length ? 'Para gerar: ' + missing.join(', ') + '.' : '';
   q('hg-foto').disabled = q('hg-audio').disabled = busy;
  }
  function showCost() {
   const out = q('hg-cost');
   if (!estimate) { out.textContent = ''; return; }
   const balance = account?.conectado && account.creditos != null ? account.creditos : null;
   out.innerHTML = `≈ <b>${estimate.creditos}</b> crédito(s) para ${num(estimate.segundos)} s de áudio${balance != null ? ` · saldo <b>${num(balance)}</b>` : ''}`
    + `<span class="small mute"> · estimativa de ${num(estimate.creditos_por_minuto)} créditos/min; o HeyGen cobra o valor real</span>`
    + (balance != null && balance < estimate.creditos ? '<br><span class="small" style="color:var(--warn)">O saldo pode não ser suficiente para este vídeo.</span>' : '');
  }
  async function estimateNow() {
   estimate = null; showCost(); controls();
   if (!s.sessao || !s.audio || !motor()) return;
   const mine = ++seq;
   q('hg-cost').innerHTML = '<span class="small mute"><span class="rm-spin"></span> Calculando créditos…</span>';
   try {
    const d = await call(BASE + 'estimar', {sessao: s.sessao, motor: motor().id, audio: s.audio, resolucao: q('hg-resolucao').value || '1080p'});
    if (mine !== seq) return;
    estimate = d;
   } catch (e) { if (mine === seq) q('hg-error').textContent = e.message; }
   if (mine === seq) { showCost(); controls(); }
  }
  function showFoto() {
   q('hg-foto-out').innerHTML = s.foto ? `<img alt="Foto enviada" src="${media(s.relativo, s.foto)}"><span class="small mute">${esc(s.foto)}</span>` : '';
   const img = q('hg-foto-out').querySelector('img');
   if (img) {
    img.onload = () => { if (!aspectTouched && img.naturalWidth && img.naturalHeight) q('hg-proporcao').value = img.naturalHeight > img.naturalWidth ? '9:16' : '16:9'; };
    img.onerror = () => { img.replaceWith(Object.assign(document.createElement('p'), {className: 'small mute', textContent: 'Prévia indisponível neste navegador (HEIC). O arquivo foi enviado e será convertido.'})); };
   }
  }
  function showAudio() { q('hg-audio-out').innerHTML = s.audio ? `<audio controls preload="metadata" src="${media(s.relativo, s.audio)}"></audio><span class="small mute">${esc(s.audio)}</span>` : ''; }
  function result(r) {
   if (!r?.arquivo) return '';
   const src = media(r.relativo, r.arquivo);
   return `<video controls preload="metadata" src="${src}"></video>
    <div class="row" style="gap:8px;flex-wrap:wrap"><a class="btn sm pri" href="${src}?dl=1" download>Baixar MP4</a></div>
    ${r.creditos_usados != null ? `<p class="small mute">${num(r.creditos_usados)} crédito(s) usados${r.creditos_depois != null ? ` · saldo ${num(r.creditos_depois)}` : ''}.</p>` : ''}
    ${r.pasta ? R.pathActions(r.pasta) : ''}`;
  }
  function resumeBox(rec) {
   const out = q('hg-resume');
   const stuck = rec && rec.video_id && ['gerando', 'enviando'].includes(rec.status) && !running;
   out.innerHTML = stuck ? `<div class="banner warn" style="display:block"><b>Vídeo já criado no HeyGen e ainda não baixado.</b>
     <p class="small">Os créditos deste vídeo já foram usados. Retome para acompanhar e baixar sem gastar de novo.</p>
     <button type="button" class="btn sm" id="hg-retomar">Retomar</button></div>`
    : rec?.status === 'erro' && rec.erro && !running ? `<p class="small rm-err">Última tentativa: ${esc(rec.erro)}</p>` : '';
   const b = q('hg-retomar');
   if (b) b.onclick = async () => {
    b.disabled = true; q('hg-error').textContent = '';
    try { watch(await call(BASE + 'retomar', {sessao: s.sessao})); }
    catch (e) { q('hg-error').textContent = e.message; b.disabled = false; }
   };
  }
  async function record() {
   if (!s.sessao) return null;
   try { const d = await call(BASE + 'estado', {sessao: s.sessao}); s.relativo = d.relativo; save(s); return d.registro || {}; }
   catch (e) { return null; }
  }
  function watch(job) {
   running = job; controls(); q('hg-result').innerHTML = ''; q('hg-resume').innerHTML = '';
   R.watch(job, box, {
    onDone: r => { running = null; controls(); refreshAfter(); return result(r); },
    onError: () => { running = null; controls(); refreshAfter(); }
   });
  }
  async function refreshAfter() { const rec = await record(); resumeBox(rec); panel?.refresh(true).catch(() => {}); }

  // Envio de arquivo: a primeira foto ou áudio cria a sessão; o segundo usa a mesma pasta.
  async function send(kind, input) {
   const f = input.files[0]; if (!f) return;
   const up = q('hg-upload'); up.hidden = false; q('hg-error').textContent = '';
   up.innerHTML = `<div class="rm-progress"><div class="rm-phase">Enviando ${esc(f.name)}</div><div class="rm-bar"><i></i></div></div>`;
   try {
    const d = await upload(kind, f, s.sessao, p => { const i = up.querySelector('i'); if (i) i.style.width = Math.round(p * 100) + '%'; });
    if (s.sessao && d.sessao !== s.sessao) s = {};
    s = {...s, sessao: d.sessao, relativo: d.relativo, pasta: d.pasta, [kind]: d.arquivo};
    save(s);
    up.hidden = true; up.innerHTML = '';
    if (kind === 'foto') showFoto(); else { showAudio(); estimateNow(); }
   } catch (e) { up.hidden = true; up.innerHTML = ''; q('hg-error').textContent = e.message; }
   finally { input.value = ''; controls(); }
  }
  q('hg-foto').onchange = () => send('foto', q('hg-foto'));
  q('hg-audio').onchange = () => send('audio', q('hg-audio'));
  q('hg-motor').onchange = () => { syncOptions(); estimateNow(); };
  q('hg-resolucao').onchange = estimateNow;
  q('hg-proporcao').onchange = () => { aspectTouched = true; };
  q('hg-termo').onchange = controls;
  q('hg-new').onclick = () => { if (running) return; s = {}; save(s); estimate = null; aspectTouched = false; showFoto(); showAudio(); showCost(); q('hg-result').innerHTML = ''; q('hg-resume').innerHTML = ''; q('hg-error').textContent = ''; q('hg-termo').checked = false; box.hidden = true; controls(); };
  q('hg-go').onclick = async () => {
   const go = q('hg-go'); if (go.disabled || !estimate) return;
   go.disabled = true; q('hg-error').textContent = '';
   const m = motor();
   try {
    const job = await call(BASE + 'gerar', {sessao: s.sessao, foto: s.foto, audio: s.audio, motor: m.id, proporcao: q('hg-proporcao').value,
     resolucao: q('hg-resolucao').value, menos_movimento: !!m.menos_movimento && q('hg-menos').checked,
     autoriza_imagem: q('hg-termo').checked === true, autoriza_creditos: estimate.creditos});
    q('hg-termo').checked = false;  // cada geração pede a confirmação de novo
    watch(job);
   } catch (e) {
    q('hg-error').textContent = e.message;
    if (/custo mudou/i.test(e.message)) await estimateNow();
    const rec = await record(); resumeBox(rec);
    controls();
   }
  };

  // Conta, motores e o que já existe nesta sessão (volta à tela sem perder o vídeo nem a geração).
  const panel = accountCard(q('hg-account-host'), {onChange: d => { account = d; showCost(); controls(); }});
  try {
   const d = await call(BASE + 'motores');
   engines = d.motores || [];
   q('hg-motor').innerHTML = engines.map(m => `<option value="${esc(m.id)}">${esc(m.nome)}</option>`).join('');
   q('hg-motor').value = engines.some(m => m.id === d.padrao) ? d.padrao : engines[0]?.id || '';
   q('hg-termo-text').textContent = d.termo || '';
   syncOptions();
  } catch (e) { q('hg-error').textContent = e.message; }
  if (s.sessao) {
   const rec = await record();
   if (rec === null) { s = {}; save(s); }
   else {
    s.foto = s.foto || rec.foto; s.audio = s.audio || rec.audio; save(s);
    if (rec.motor && engines.some(m => m.id === rec.motor)) { q('hg-motor').value = rec.motor; syncOptions(); }
    if (rec.proporcao) { q('hg-proporcao').value = rec.proporcao; aspectTouched = true; }
    if (rec.resolucao && [...q('hg-resolucao').options].some(o => o.value === rec.resolucao)) q('hg-resolucao').value = rec.resolucao;
    let job = null;
    try { job = (await call('/api/ml/jobs')).find(j => j.kind === 'heygen' && ACTIVE.includes(j.status) && j.params?.pasta === s.relativo) || null; } catch (e) { }
    if (job) watch(job);
    else {
     if (rec.status === 'pronto' && rec.arquivo) q('hg-result').innerHTML = result({relativo: s.relativo, arquivo: rec.arquivo, pasta: s.pasta, creditos_usados: rec.creditos_usados});
     resumeBox(rec);
    }
   }
  }
  showFoto(); showAudio(); controls();
  if (s.audio) estimateNow();
 };
})();
