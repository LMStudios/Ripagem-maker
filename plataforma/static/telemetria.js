/* Relatório de uso: cliques, tempo em cada etapa, inatividade, chamadas lentas e erros da interface.
   Não registra textos digitados, conteúdo de falas, chaves ou caminhos. */
(() => {
  if (window.Telemetria) return;
  const queue = [];
  const IDLE_MS = 90000;
  let lastInput = Date.now();
  let stage = null, stageStart = Date.now(), activeMs = 0, idleMs = 0, lastTick = Date.now(), idleFlag = false;

  const now = () => new Date().toISOString();
  const short = (value, n = 60) => String(value || '').replace(/\s+/g, ' ').trim().slice(0, n);
  const currentFolder = () => { try { return typeof folder !== 'undefined' && folder ? String(folder) : ''; } catch (e) { return ''; } };
  const screens = new Set(['inicio','fatiador','projetos','ajustes','equipe','ferramentas','painel','entrar']);
  const screen = () => {
    const page = (location.hash.replace(/^#\/?/, '') || location.pathname.replace(/^\//, '')).split(/[/?]/)[0] || 'inicio';
    return screens.has(page) ? page : 'outra';
  };
  const currentStage = () => {
    const step = document.querySelector('[data-flow-step][aria-current="step"]');
    if (step) return 'passo_' + step.dataset.flowStep;
    return 'tela_' + screen();
  };

  function push(tipo, dados = {}, etapa = null) {
    queue.push({tipo, dados, etapa: etapa || stage || currentStage(), quando: now(), pasta: currentFolder()});
    if (queue.length >= 80) flush();
  }

  function describe(el) {
    const data = el.dataset || {};
    const key = Object.keys(data).find(k => !/^(v|id)$/.test(k));
    return {
      alvo: el.id || (key ? 'data-' + key.replace(/[A-Z]/g, c => '-' + c.toLowerCase()) : '') || el.className?.toString().split(' ')[0] || el.tagName.toLowerCase(),
      tag: el.tagName.toLowerCase(),
      area: short(el.closest('section[id],details[id],[data-w-panel],.card[id],dialog[id],nav[id]')?.id || el.closest('[data-w-panel]')?.dataset.wPanel || '', 40),
      desativado: !!el.disabled,
      tela: screen(),
    };
  }

  document.addEventListener('click', e => {
    const el = e.target.closest && e.target.closest('button,a,summary,[role=button],[role=tab],[data-flow-step],input[type=checkbox],input[type=radio],select,input[type=file]');
    if (!el) return;
    const info = describe(el);
    if (el.type === 'checkbox' || el.type === 'radio') info.marcado = !!el.checked;
    if (el.tagName === 'SUMMARY') info.abriu = !el.parentElement?.open;
    push('clique', info);
  }, true);

  ['pointermove', 'keydown', 'wheel', 'pointerdown', 'touchstart'].forEach(name =>
    document.addEventListener(name, () => {
      if (idleFlag) { idleFlag = false; push('ocioso', {acao: 'voltou', ocioso_s: Math.round((Date.now() - lastInput) / 1000)}); }
      lastInput = Date.now();
    }, {passive: true, capture: true}));

  function closeStage(reason) {
    if (!stage) return;
    push('etapa', {acao: 'saiu', motivo: reason, total_s: Math.round((Date.now() - stageStart) / 1000),
      ativo_s: Math.round(activeMs / 1000), ocioso_s: Math.round(idleMs / 1000)}, stage);
  }

  function tick() {
    const t = Date.now(), dt = t - lastTick; lastTick = t;
    const idle = document.hidden || t - lastInput > IDLE_MS;
    if (idle) idleMs += dt; else activeMs += dt;
    if (idle && !idleFlag && !document.hidden) { idleFlag = true; push('ocioso', {acao: 'parou'}); }
    const next = currentStage();
    if (next !== stage) {
      closeStage('troca');
      const previous = stage;
      stage = next; stageStart = t; activeMs = 0; idleMs = 0;
      push('etapa', {acao: 'entrou', anterior: previous}, stage);
    }
  }

  let leaving = false;
  window.addEventListener('beforeunload', () => { leaving = true; });
  window.addEventListener('pagehide', () => { leaving = true; });
  document.addEventListener('click', e => {
    const a = e.target.closest && e.target.closest('a[href]');
    if (a && !a.target && !e.defaultPrevented && a.origin === location.origin && a.pathname !== location.pathname) leaving = true;
  });
  window.addEventListener('pageshow', () => { leaving = false; });

  // Rota sem identificadores: só os 3 primeiros trechos com nomes de rota; números, ids e nomes de arquivo viram ":id".
  function routeOf(raw) {
    const path = String(raw || '').replace(/^https?:\/\/[^/]+/, '').split(/[?#]/)[0];
    const parts = path.split('/').filter(Boolean).slice(0, 3).map(p => /^[a-z][a-z0-9_-]{0,30}$/i.test(p) && !/\d{3,}/.test(p) ? p.toLowerCase() : ':id');
    return '/' + parts.join('/');
  }

  // Chamadas ao servidor lentas (> 4 s) ou com erro.
  const nativeFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const started = performance.now();
    const raw = typeof input === 'string' ? input : (input && input.url) || '';
    const route = routeOf(raw);
    const method = String(init?.method || input?.method || 'GET').toUpperCase();
    // Verificação da placa de vídeo roda um teste real de propósito; não é lentidão.
    const longByDesign = method === 'POST' && route === '/api/ajustes' && /acelerador_ocr/.test(String(init?.body || ''));
    const skip = route.startsWith('/api/telemetria');
    try {
      const response = await nativeFetch(input, init);
      const ms = Math.round(performance.now() - started);
      if (!skip && (response.status >= 500 || (ms > 4000 && !longByDesign))) push('aviso', {tipo_aviso: response.status >= 500 ? 'erro_servidor' : 'resposta_lenta', rota: route, metodo: method, status: response.status, ms, tela_visivel: !document.hidden});
      return response;
    } catch (error) {
      // Pedidos cortados porque o editor saiu da página (ex.: clicou no logo) não são falha do servidor.
      if (!skip && !leaving && error?.name !== 'AbortError') push('aviso', {tipo_aviso: 'sem_resposta', rota: route, metodo: method, ms: Math.round(performance.now() - started)});
      throw error;
    }
  };

  const errorTypes = new Set(['TypeError','ReferenceError','SyntaxError','RangeError','URIError','Error']);
  const errorType = error => errorTypes.has(error?.name) ? error.name : 'Erro da interface';
  // Arquivo (sem caminho nem ?v=), mensagem do navegador sem trechos entre aspas e os 3 primeiros quadros da pilha.
  const fileOf = url => String(url || '').split(/[?#]/)[0].split('/').pop() || (url ? 'inline' : '');
  const safeText = text => short(String(text || '').replace(/(["'`“«])(?:(?!\1).){2,}?(["'`”»])/g, '<texto>'), 140);
  const stackOf = error => String(error?.stack || '').split('\n').map(l => l.match(/([^/\s()]+\.(?:js|html|cjs))(?:\?[^:\s)]*)?:(\d+):(\d+)/)).filter(Boolean).slice(0, 3).map(m => m[1] + ':' + m[2] + ':' + m[3]);
  const seen = new Map();
  function jsError(dados) {
    const key = [dados.mensagem, dados.arquivo, dados.linha, dados.texto].join('|');
    const n = (seen.get(key) || 0) + 1; seen.set(key, n);
    if (n <= 3) push('erro_js', n === 3 ? Object.assign(dados, {repetido: true}) : dados);
  }
  window.addEventListener('error', e => {
    if (!e.error && e.target && e.target !== window) return; // falha ao carregar imagem/script: não é erro de código
    jsError({mensagem: errorType(e.error), texto: safeText(e.error?.message || e.message), arquivo: fileOf(e.filename),
      linha: e.lineno || null, coluna: e.colno || null, pilha: stackOf(e.error)});
  });
  window.addEventListener('unhandledrejection', e => {
    const stack = stackOf(e.reason);
    jsError({mensagem: errorType(e.reason), tipo_erro: 'promessa', texto: safeText(e.reason?.message || e.reason),
      arquivo: stack[0]?.split(':')[0] || '', pilha: stack});
  });

  function body() {
    const eventos = queue.splice(0, queue.length);
    return eventos.length ? JSON.stringify({eventos}) : null;
  }

  function flush() {
    const data = body();
    if (!data) return;
    nativeFetch('/api/telemetria', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: data, keepalive: true}).catch(() => {});
  }

  window.addEventListener('pagehide', () => {
    closeStage('saiu_do_app');
    const data = body();
    if (data && navigator.sendBeacon) navigator.sendBeacon('/api/telemetria', new Blob([data], {type: 'application/json'}));
  });

  setInterval(tick, 1000);
  setInterval(flush, 15000);
  window.Telemetria = {evento: (tipo, dados) => push(tipo, dados || {})};
})();
