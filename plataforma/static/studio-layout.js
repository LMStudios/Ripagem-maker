/* Layout de estúdio da troca de potes (3.12).
   Reorganiza os elementos que os outros scripts já criaram: etapas à esquerda, cabeçalho de uma
   linha, barra de ação fixa com uma ação principal, gaveta de ferramentas por etapa e Takes em abas.
   Não altera regras de transcrição, vozes, takes ou XML: só muda onde cada controle aparece. */
(() => {
  const $ = id => document.getElementById(id), qa = (s, r = document) => [...r.querySelectorAll(s)];
  const guided = $('guided-fatiador'), nav = document.querySelector('.wizard-nav');
  if (!guided || !nav || document.body.classList.contains('sl-on')) return;
  document.body.classList.add('sl-on');
  const make = (tag, cls, html = '') => { const n = document.createElement(tag); if (cls) n.className = cls; n.innerHTML = html; return n; };

  /* ---------- cabeçalho de uma linha ---------- */
  const head = make('header', 'sl-head', '<a class="sl-brand" href="/" title="Painel"><img class="sl-brand-logo" src="/static/assets/app-icon.png" alt="" width="28" height="28">Ripagem Maker</a><span class="sl-project" id="sl-project">Troca de potes</span><span id="sl-head-slot" style="display:flex;align-items:center;gap:10px"></span><button type="button" class="ghost" id="sl-folder" hidden>Pasta do projeto</button><button type="button" class="ghost" id="sl-tools" hidden>Ferramentas da etapa</button><button type="button" class="ghost" id="sl-theme" title="Alternar tema claro e escuro">Tema</button><a class="sl-link" href="/#/ajustes">Ajustes</a>');
  document.body.prepend(head);
  $('sl-theme').onclick=()=>window.toggleRipagemTheme();
  // Aberto a partir de VSL / Demandas: o cabeçalho volta para a mesma VSL.
  const fromVsl = new URLSearchParams(window.location.search).get('vsl');
  if (fromVsl) {
    const brand = head.querySelector('.sl-brand');
    // voltou=1: a tela da VSL continua o processamento sozinha, sem botão de "retomar".
    brand.href = '/#/vsl?id=' + encodeURIComponent(fromVsl) + '&voltou=1';
    brand.title = 'Voltar para a VSL. O app continua sozinho a partir daqui.';
    brand.lastChild.textContent = '← Voltar para a VSL';
  } else head.querySelector('.sl-brand').title = 'VSL / Demandas';
  const slot = $('sl-head-slot');
  for (const node of [$('ov-next'), guided.querySelector('.graphite-help'), document.querySelector('.equipe-conta')]) if (node) slot.append(node);

  /* ---------- etapas à esquerda ---------- */
  // Mesma navegação do Painel: a Troca de potes é um item do app, com as etapas aninhadas.
  const rail = make('aside', 'sl-rail');
  rail.setAttribute('aria-label', 'Navegação');
  const link = (href, text) => `<a href="${href}">${text}</a>`;
  const appnav = make('nav', 'sl-appnav', link('/#/', 'Painel') + link('/#/projetos', 'Projetos') + '<div class="sl-nav-h">Criar</div><a href="/fatiador" class="on" aria-current="page" id="sl-swap-link">Troca de potes</a><div class="sl-steps" id="sl-steps"></div>' + link('/#/demanda', 'Microlead’s') + link('/#/ferramentas', 'Ferramentas avulsas') + '<div class="sl-nav-h">Utilitários</div>' + link('/#/nomes', 'Nomenclatura VTurb') + '<div class="sl-nav-h">Sistema</div>' + link('/#/ajustes', 'Ajustes') + link('/#/studio', 'Experiência Studio'));
  appnav.setAttribute('aria-label', 'Principal');
  rail.append(appnav);
  appnav.querySelector('#sl-steps').append(nav, make('p', 'sl-rail-note', '✓ etapa pronta · apagada: libera quando a anterior termina.'));
  document.body.append(rail);
  head.querySelector('a.sl-link[href="/#/ajustes"]')?.remove();

  /* ---------- barra de ação ---------- */
  const bar = make('footer', 'sl-bar', '<span class="sl-status" id="sl-status" role="status"></span><div id="sl-actions" class="row"></div>');
  document.body.append(bar);
  const actions = $('sl-actions');

  /* ---------- gaveta da etapa ---------- */
  const shade = make('div', 'sl-shade'), drawer = make('aside', 'sl-drawer', '<header><b id="sl-drawer-title">Ferramentas da etapa</b><button type="button" class="ghost" id="sl-drawer-close">Fechar</button></header><div class="sl-drawer-body" id="sl-drawer-body"></div>');
  drawer.setAttribute('aria-label', 'Ferramentas da etapa');
  document.body.append(shade, drawer);
  const panes = {};
  const pane = key => panes[key] || (panes[key] = Object.assign(make('div', 'sl-pane'), {hidden: true}), $('sl-drawer-body').append(panes[key]), panes[key]);
  const close = () => { drawer.classList.remove('on'); shade.classList.remove('on'); };
  const open = (key, title) => { Object.entries(panes).forEach(([k, p]) => p.hidden = k !== key); $('sl-drawer-title').textContent = title; drawer.classList.add('on'); shade.classList.add('on'); $('sl-drawer-close').focus(); };
  shade.onclick = close; $('sl-drawer-close').onclick = close;
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && drawer.classList.contains('on')) close(); });

  const bySummary = (root, text) => qa('details, section', root).find(n => (n.querySelector(':scope > summary, :scope > h2, :scope > h3')?.textContent || '').trim().startsWith(text));
  const panelOf = n => qa('.wizard-panel').find(p => p.contains(n) || p === n);
  // Ferramentas secundárias de cada etapa (data-flow-step) saem da página e vão para a gaveta.
  const tools = {
    3: () => [document.querySelector('section.practical-form'), document.querySelector('section.studio-summary'), document.querySelector('section.practical-pitch'), document.querySelector('details.studio-extras'), $('treat-panel')],
    4: () => [document.querySelector('section.studio-quick'), $('practical-take-config')],
    6: () => [bySummary(guided, 'Exportações avulsas'), bySummary(guided, 'Identificação e nome do XML')],
    7: () => [$('subtitle-video-panel')],
  };
  const counts = {};
  for (const [step, find] of Object.entries(tools)) {
    const nodes = find().filter(Boolean);
    counts[step] = nodes.length;
    nodes.forEach(n => { if (n.tagName === 'DETAILS') n.open = true; pane('step' + step).append(n); });
  }
  const location = $('project-location');
  if (location) { pane('pasta').append(location); location.hidden = false; }
  $('sl-folder').onclick = () => open('pasta', 'Pasta do projeto');
  $('sl-tools').onclick = () => open('step' + current(), 'Ferramentas da etapa');

  /* ---------- Takes em abas ---------- */
  const takesPanel = $('flow-title-4')?.closest('.wizard-panel'), host = $('flow-takes-content');
  let tab = 'preparo';
  const placeholder = make('p', 'meta', 'Prepare os takes para conferir a cobertura real em V2.');
  if (takesPanel && host) {
    takesPanel.dataset.slTabbed = '';
    const tabs = make('div', 'sl-tabs', '<button type="button" class="ghost" data-sl-go="preparo">Preparar takes</button><button type="button" class="ghost" data-sl-go="aparicoes">Revisar produto na imagem<span class="sl-count" id="sl-count-aparicoes"></span></button><button type="button" class="ghost" data-sl-go="cobertura">Cobertura<span class="sl-count" id="sl-count-cobertura"></span></button><button type="button" class="ghost" data-sl-go="broll">B-roll<span class="sl-count" id="sl-count-broll"></span></button>');
    tabs.setAttribute('role', 'tablist');
    takesPanel.querySelector(':scope > p.meta')?.after(tabs);
    const mark = (n, k) => n && (n.dataset.slTab = k);
    qa(':scope > .flow-automation, :scope > .flow-choice', takesPanel).forEach(n => mark(n, 'preparo'));
    [...host.children].forEach(n => mark(n, n.id === 'old-product-panel' ? 'aparicoes' : n.id === 'ov-gaps' ? 'cobertura' : n.id === 'broll-panel' ? 'broll' : 'preparo'));
    mark(placeholder, 'cobertura'); host.append(placeholder);
    const usage = make('section','card','<h3>Conferir cenas do modo de uso</h3><p class="meta">A fala indica que pode haver adesivo ou pele na imagem. Confira o vídeo antes de decidir a cobertura.</p><div id="sl-usage-scenes"></div>');
    usage.id='sl-usage-visual';usage.hidden=true;mark(usage,'aparicoes');host.append(usage);
    const product = $('old-product-panel'); if (product) product.open = true;
    const review = make('div', 'card', '<h3>Conferência visual</h3><p class="meta" id="sl-visual-status" role="status"></p><button type="button" id="sl-visual-review">Revisar produto na imagem</button>');
    tabs.after(review);mark(review,'preparo');
    $('sl-visual-review').onclick=()=>{
      tab='aparicoes';syncTabs();
      const panel=$('old-product-panel');
      panel?.scrollIntoView({block:'start'});
      $('op-correct-product')?.focus({preventScroll:true});
    };
    tabs.addEventListener('click', e => { const b = e.target.closest('[data-sl-go]'); if (b) { tab = b.dataset.slGo; syncTabs(); } });
  }
  function syncTabs() {
    if (!takesPanel) return;
    qa('[data-sl-tab]', takesPanel).forEach(n => n.classList.toggle('sl-tab-on', n.dataset.slTab === tab));
    qa('[data-sl-go]', takesPanel).forEach(b => b.setAttribute('aria-selected', String(b.dataset.slGo === tab)));
    const product = $('old-product-panel'); if (product && tab === 'aparicoes') product.open = true;
    const gaps = $('ov-gaps'); placeholder.hidden = !!gaps && !gaps.hidden;
    const state = window.OldProductUX?.state, pending = (state?.intervalos || []).filter(i => i.status === 'sugerido' && !i.coberto_pela_fala).length;
    const reviewStatus = $('sl-visual-status');
    if (reviewStatus) {
      $('sl-visual-review').closest('.card').hidden = state?.tem_video===false || !!window.SwapUX?.plan?.somente_valores;
      $('sl-visual-review').textContent = window.OldProductUX?.busy ? 'Acompanhar busca na imagem' : 'Revisar produto na imagem';
      reviewStatus.textContent = state?.nome_confirmado===false ? 'Confirme o produto antigo em Falas para iniciar a busca.' : pending ? pending+' aparição(ões) para conferir antes de finalizar os takes.' :
        window.OldProductUX?.busy ? 'Busca visual em andamento. Você pode continuar preparando os takes.' :
        state?.analise && !state.desatualizado ? 'Busca concluída. Confira os resultados e a cobertura.' :
        'Encontre aparições do produto antigo que precisam de cobertura em V2.';
    }
    const usageScenes=$('sl-usage-scenes');
    if(usageScenes){
      const blocks=new Map();
      for(const row of window.SwapUX?.plan?.itens||[]){
        const block=row.forma_bloco;
        if(block?.imagem)blocks.set(block.inicio_ms+':'+block.fim_ms,{...row,inicio_ms:block.inicio_ms,fim_ms:block.fim_ms});
      }
      const rows=[...blocks.values()];
      $('sl-usage-visual').hidden=!rows.length||state?.tem_video===false;
      const signature=JSON.stringify(rows.map(row=>[row.id,row.inicio_ms,row.fim_ms]));
      if(usageScenes.dataset.signature!==signature){
        usageScenes.dataset.signature=signature;
        usageScenes.replaceChildren(...rows.map(row=>{
          const time=Math.floor(row.inicio_ms/60000)+':'+String(Math.floor(row.inicio_ms/1000)%60).padStart(2,'0');
          const button=make('button','ghost');button.type='button';button.textContent=time+' · Abrir fala';
          button.onclick=()=>{
            nav.querySelector('[data-flow-step="3"]')?.click();
            document.dispatchEvent(new CustomEvent('mentions:focus-speech',{detail:{id_fala:row.id},cancelable:true}));
          };
          const entry=make('details','sl-usage-scene');
          const title=make('summary','');title.textContent=time+' · Conferir no vídeo';
          entry.append(title,button);
          entry.addEventListener('toggle',()=>{
            if(!entry.open){entry.querySelector('video')?.pause();return;}
            const visual=window.OldProductUX;
            if(entry.querySelector('video')||!visual?.state?.extensao)return;
            const video=make('video','');video.controls=true;video.preload='metadata';video.style.maxWidth='100%';
            video.src=visual.file('_fonte'+visual.state.extensao)+'#t='+row.inicio_ms/1000+','+row.fim_ms/1000;
            entry.append(video);
          });
          return entry;
        }));
      }
    }
    const summary = window.VisualReview?.summary, open = summary?.cobertura?.frestas || 0;
    const a = $('sl-count-aparicoes'), c = $('sl-count-cobertura');
    if (a) { a.textContent = pending ? pending + ' para revisar' : ''; a.hidden = !pending; a.className = 'sl-count warn'; }
    if (c) { c.textContent = open ? open + ' fresta' + (open > 1 ? 's' : '') : ''; c.hidden = !open; c.className = 'sl-count warn'; }
    const br = $('sl-count-broll'), chosen = window.BrollUX?.state?.escolhidos || 0;
    if (br) { br.textContent = chosen ? chosen + ' em V3' : ''; br.hidden = !chosen; br.className = 'sl-count'; }
    if (tab === 'broll' && window.BrollUX && !window.BrollUX.state) window.BrollUX.refresh();
  }

  /* ---------- etapa atual e ação principal ---------- */
  const current = () => Number(nav.querySelector('[aria-current="step"]')?.dataset.flowStep || 1);
  const visible = n => !!n && !n.hidden && !n.closest('[hidden]') && getComputedStyle(n).display !== 'none';
  // Ação principal de cada etapa quando ela não é o "Continuar" da própria etapa.
  // Subetapa de Falas marcada em fatiador-ux.js (3.1 textos, 3.2 gerar, 3.3 ouvir).
  const speechStage = id => $(id)?.getAttribute('aria-current') === 'step';
  const stage33 = () => speechStage('speech-listen');
  // Próxima etapa pela barra de etapas, quando o fluxo libera e a etapa não tem botão próprio.
  const stepButton = n => { const b = nav.querySelector(`[data-flow-step="${n}"]`); return b && !b.disabled ? Object.assign(b, {slLabel: 'Continuar para ' + b.textContent.trim()}) : null; };
  // Nome do produto antigo ainda não confirmado: a única ação de Falas é "Confirmar e buscar" do cartão.
  const nameConfirm = () => { const b = document.querySelector('[data-w-panel="3"] [data-name-card] [data-name-confirm]'); return b && !b.closest('[hidden]') ? b : null; };
  const primaryOf = {1: () => $('go'), 3: () => { const name = nameConfirm(); if (name) return name; const next = document.querySelector('[data-w-panel="3"] [data-w-next]'); return next && !next.hidden ? null : speechStage('speech-texts') ? $('swap-all') : speechStage('speech-generate') ? $('voice-next') : stage33() && !$('swap-approve-all-audio')?.disabled ? $('swap-approve-all-audio') : stepButton(4); }, 4: () => { const v = window.VisualUX?.state; if(v?.sem_takes)return stepButton(6); return v?.prepared && !v.issues?.length && !v.cobertura_desatualizada ? stepButton(6) : $('flow-auto-takes'); }, 5: () => $('flow-approve-preview'), 6: () => $('final-xml-files')?.querySelector('a[data-studio-xml]') || $('final-xml'), 7: () => $('final-caption-save')};
  const proxy = make('button', 'sl-primary'); proxy.type = 'button'; proxy.hidden = true;
  let target = null, movedRow = null, rowHome = null;
  proxy.onclick = () => {
    const previous = target;
    sync();
    if (target === previous && target && !target.disabled && !proxy.hidden) target.click();
  };
  function placeRow(panel) {
    if (movedRow && rowHome && !panel?.contains(rowHome)) { rowHome.after(movedRow); movedRow = rowHome = null; }
    if (!panel || movedRow) return;
    const row = qa(':scope > .row', panel).pop();
    if (!row) return;
    rowHome = make('span'); rowHome.hidden = true; row.before(rowHome);
    movedRow = row; actions.append(row);
  }
  function statusText(step) {
    const pick = (...ids) => ids.map(id => $(id)).find(n => n && visible(n) && n.textContent.trim())?.textContent.trim() || '';
    if (step === 3) return pick('flow-speech-message', 'flow-change-warning') || (document.querySelector('section.studio-summary p:last-of-type')?.textContent.trim() || '');
    if (step === 4) return pick('flow-takes-state', 'flow-take-count');
    if (step === 6) return pick('final-error', 'final-xml-error') || 'Confira os itens e salve o XML para o Premiere.';
    return '';
  }
  let shownStep = 0;
  // Ajuda ao passar o mouse (ajuda.js): o que cada etapa e cada botão fixo da tela fazem.
  const stepHelp = {1: 'O vídeo original da VSL usado neste trabalho.', 2: 'A transcrição com quem fala e o tempo de cada frase.',
    3: 'As frases com o produto antigo, o texto novo de cada uma e os áudios gerados. Confira e aprove aqui.',
    4: 'Os vídeos que cobrem os trechos trocados e as aparições do produto antigo.', 5: 'A prévia da montagem para conferir antes de exportar.',
    6: 'O XML para o Premiere e o relatório da entrega.', 7: 'A legenda SRT da versão nova. Opcional.'};
  $('sl-folder').dataset.ajuda = 'Mostra onde os arquivos deste trabalho estão no computador.';
  $('sl-tools').dataset.ajuda = 'Opções extras desta etapa. Use só se precisar ajustar algo que o app não fez sozinho.';
  const settingsLink = appnav.querySelector('a[href="/#/ajustes"]');
  if (settingsLink) settingsLink.dataset.ajuda = 'Abre os Ajustes do app.';
  function helpTexts() {
    qa('[data-flow-step]', nav).forEach(b => { const t = stepHelp[b.dataset.flowStep]; if (t) b.dataset.ajuda = b.disabled ? t + ' Libera quando a etapa anterior terminar.' : t; });
  }
  function sync() {
    helpTexts();
    const step = current(), panel = qa('.wizard-panel').find(p => !p.hidden);
    // Etapa nova abre no topo; antes herdava a rolagem da etapa anterior.
    if (step !== shownStep) { if (shownStep) window.scrollTo(0, 0); shownStep = step; }
    // Números das etapas na ordem visível; o título não repete "Etapa N de 7".
    qa('[data-flow-step]', nav).filter(b => !b.dataset.desativada).forEach((b, i) => {
      b.dataset.slN = String(i + 1);
      const text = b.textContent.replace(/^\s*\d+\.\s*/, '');
      if (text !== b.textContent) b.textContent = text;
    });
    qa('.wizard-panel > h2').forEach(h => { const t = h.textContent.replace(/^Etapa \d+ de \d+ · /, ''); if (t !== h.textContent) h.textContent = t; });
    placeRow(panel);
    const nextTarget = primaryOf[step]?.() || null;
    if (target && target !== nextTarget) delete target.dataset.slProxied;
    target = nextTarget;
    // Botão escondido pelo próprio fluxo (atributo hidden) não vira ação principal.
    const fromNav = !!target && nav.contains(target);
    if (target && !fromNav && (target.hidden || target.closest('[hidden]') || (!target.dataset.slProxied && !visible(target)) || (target.parentElement && !visible(target.parentElement)))) { delete target.dataset.slProxied; target = null; }
    if (target) {
      if (!fromNav) { target.dataset.slProxied = '1'; }
      proxy.textContent = fromNav ? target.slLabel : target.textContent.trim(); proxy.disabled = target.disabled; proxy.hidden = false; proxy.dataset.ajuda = 'O próximo passo desta etapa: ' + proxy.textContent + '.';
      if (proxy.parentElement !== actions) actions.append(proxy);
    } else proxy.hidden = true;
    // Uma ação principal: o "Continuar" da etapa só é principal quando não há outra.
    qa('button', movedRow || document.createElement('div')).forEach(b => b.classList.toggle('sl-primary', !target && !b.classList.contains('ghost') && !b.hasAttribute('data-w-back') && !/^Voltar/.test(b.textContent.trim()) && visible(b)));
    $('sl-status').textContent = statusText(step);
    const plan = window.SwapUX?.plan;
    const optimize = plan?.somente_valores || guided.dataset.entry === 'optimize';
    $('sl-project').textContent = optimize ? (plan?.produto ? plan.produto + ' · Otimização' : 'Otimização de preços')
      : plan ? plan.produto + ' → ' + plan.produto_novo : 'Troca de potes';
    let work = ''; try { work = folder; } catch (e) { work = ''; }
    $('sl-folder').hidden = !work;
    $('sl-tools').hidden = !counts[step];
    $('sl-tools').textContent = 'Ferramentas da etapa' + (counts[step] ? ` (${counts[step]})` : '');
    syncTabs();
    // Caminhos longos ocupam uma linha; o caminho completo fica no texto de ajuda.
    qa('.wizard-panel p, .wizard-panel code, .wizard-panel span').forEach(n => {
      if (n.dataset.slPath || n.children.length) return;
      const text = n.textContent.trim();
      if (/^(\/(Users|private|Volumes|home)\/|[A-Z]:\\)/.test(text)) { n.dataset.slPath = '1'; n.classList.add('sl-path'); n.title = text; }
    });
    fitWorkspace(step);
  }
  // Falas: a área de trabalho ocupa o espaço até a barra inferior; a lista rola por dentro.
  function fitWorkspace(step) {
    const ws = document.querySelector('.ux-workspace');
    if (!ws || step !== 3 || !visible(ws)) return;
    // Posição na página (independe da rolagem atual): a lista termina logo acima da barra.
    const top = ws.getBoundingClientRect().top + scrollY;
    const value = Math.max(300, Math.floor(innerHeight - bar.offsetHeight - 16 - top)) + 'px';
    if (ws.style.height !== value) ws.style.height = value;
  }
  addEventListener('resize', () => fitWorkspace(current()));
  new MutationObserver(sync).observe(nav, {attributes: true, subtree: true, attributeFilter: ['aria-current', 'disabled', 'data-state']});
  setInterval(sync, 700);
  sync();
  window.StudioLayout = {sync, open, close, tab: t => { tab = t; syncTabs(); }};
})();
