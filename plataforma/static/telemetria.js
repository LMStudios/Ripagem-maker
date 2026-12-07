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

  // Chamadas ao servidor lentas (> 4 s) ou com erro.
  const nativeFetch = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const started = performance.now();
    const raw = typeof input === 'string' ? input : (input && input.url) || '';
    const first = raw.replace(/^https?:\/\/[^/]+/, '').split(/[/?]/);
    const apiGroups = new Set(['telemetria','ml','equipe','atualizacoes','versao','ajustes','integracoes']);
    const route = first[1] === 'api' && apiGroups.has(first[2]) ? '/api/' + first[2] : '/outra';
    const skip = route.startsWith('/api/telemetria');
    try {
      const response = await nativeFetch(input, init);
      const ms = Math.round(performance.now() - started);
      if (!skip && (response.status >= 500 || ms > 4000)) push('aviso', {tipo_aviso: response.status >= 500 ? 'erro_servidor' : 'resposta_lenta', rota: route, status: response.status, ms});
      return response;
    } catch (error) {
      if (!skip && error?.name !== 'AbortError') push('aviso', {tipo_aviso: 'sem_resposta', rota: route, ms: Math.round(performance.now() - started)});
      throw error;
    }
  };

  const errorTypes = new Set(['TypeError','ReferenceError','SyntaxError','RangeError','URIError','Error']);
  const errorType = error => errorTypes.has(error?.name) ? error.name : 'Erro da interface';
  window.addEventListener('error', e => push('erro_js', {mensagem: errorType(e.error), linha: e.lineno || null}));
  window.addEventListener('unhandledrejection', e => push('erro_js', {mensagem: errorType(e.reason), tipo_erro: 'promessa'}));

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
