/* VSL / Demandas — tela inicial e esteira de produção.
   O servidor decide o próximo passo (plataforma/esteira.py). Esta tela só responde:
   "o que eu preciso fazer agora?" Cada etapa mostra no máximo três ações:
   a principal, uma secundária quando necessária e "Mais ferramentas". */
(() => {
 if (typeof routes === 'undefined') return;
 const RUNNING = new Set(['transcrevendo', 'baixando', 'preparando', 'processando']);
 const LABEL = {pendencia: ['Precisa de você', 'warn'], revisao: ['Para revisar', 'warn'], erro: ['Com erro', 'err'],
  transcrevendo: ['Transcrevendo', 'run'], baixando: ['Baixando a VSL', 'run'], preparando: ['Preparando', 'run'],
  processando: ['Processando', 'run'], nova: ['Nova', ''], concluida: ['Concluída', 'ok']};
 const GROUPS = [
  ['agir', 'Precisa de você', s => ['pendencia', 'revisao', 'erro'].includes(s)],
  ['andamento', 'Em processamento', s => RUNNING.has(s)],
  ['novas', 'Novas demandas', s => s === 'nova'],
  ['concluidas', 'Concluídas', s => s === 'concluida'],
 ];
 const NEXT = {
  transcrevendo: 'Nada por enquanto. A VSL está sendo transcrita.',
  baixando: 'Nada por enquanto. O vídeo da VSL está sendo baixado.',
  preparando: 'Nada por enquanto. O vídeo está sendo preparado.',
  processando: 'Nada por enquanto. O app está preparando textos, falas e takes.',
  concluida: 'Nada. A entrega está pronta.',
 };
 // Textos de ajuda: aparecem ao passar o mouse (ajuda.js) e explicam o que cada coisa faz ou o que falta fazer.
 const HELP = {
  status: {
   pendencia: 'Esta VSL parou esperando uma informação ou decisão sua. Abra para ver exatamente o que falta.',
   revisao: 'O app já preparou o material e precisa que você confira um ponto antes de continuar sozinho.',
   erro: 'Algo deu errado nesta VSL. Abra para ver o motivo e tentar de novo.',
   transcrevendo: 'O app está transcrevendo o áudio da VSL. Você não precisa fazer nada agora.',
   baixando: 'O app está baixando a VSL pelo link da task. Você não precisa fazer nada agora.',
   preparando: 'O app está preparando o vídeo da VSL. Você não precisa fazer nada agora.',
   processando: 'O app está adaptando os textos, gerando as falas e montando os takes sozinho.',
   nova: 'Demanda recebida. Abra para começar; o app faz o resto sozinho.',
   concluida: 'Entrega pronta: XML para o Premiere, legenda SRT e relatório.',
  },
  stage: {
   video: 'O vídeo original da VSL, encontrado no computador ou baixado do link da task.',
   transcricao: 'O áudio da VSL vira texto, com quem fala e o tempo de cada frase.',
   produto_antigo: 'O produto que sai da VSL. Se a task não disser, o app identifica na transcrição.',
   produto_novo: 'O produto que entra no lugar, lido da task.',
   speakers: 'Quem fala em cada trecho, para gerar a fala com a voz certa.',
   mencoes: 'Os trechos em que o produto antigo é citado e precisam ser trocados.',
   textos: 'As frases reescritas com o produto novo.',
   falas: 'Os áudios novos, gerados e encaixados no tempo da fala original.',
   takes: 'Os vídeos que cobrem os trechos em que o produto aparece ou é citado.',
   entrega: 'O XML para o Premiere, a legenda SRT e o relatório da entrega.',
  },
  action: {
   abrir: 'Começa esta VSL. O app lê a task, baixa o vídeo e segue sozinho.',
   autorizar: 'Libera o uso de créditos de transcrição e de voz nesta VSL. Depois disso o app segue sozinho até a próxima conferência.',
   dados: 'Salva o dado que faltava e continua o processamento sozinho.',
   takes: 'Usa a pasta informada para montar os takes e continua sozinho.',
   retomar: 'Continua do ponto em que parou, reaproveitando tudo o que já foi feito.',
   reiniciar: 'Tenta de novo a etapa que falhou.',
   video: 'Escolha no computador o arquivo do vídeo original desta VSL.',
   estudio: 'Abre o estúdio direto no ponto que precisa da sua conferência. Quando você voltar, o app continua sozinho.',
   baixar: 'Baixa o pacote da entrega com o XML para o Premiere e a legenda.',
   'relatorio-final': 'Abre o relatório da conferência do vídeo final, com o tempo e o quadro de cada ponto.',
   'abrir-exportacoes': 'Abre a pasta onde você exporta o vídeo final. Cada vídeo salvo ali é conferido sozinho.',
   mencoes: 'Grava o que você marcou em cada trecho e continua sozinho.',
   vozes: 'Usa estas vozes, gera as falas e continua sozinho.',
   precos: 'Mantém as falas com o preço certo, gera de novo as outras e continua sozinho.',
   audios: 'Aprova os áudios marcados como certos, gera de novo os que saíram errados ou eram de outro speaker e continua sozinho.',
   speakers: 'Grava quem fala em cada trecho, gera as falas com a voz certa e continua sozinho.',
   identificar: 'Busca as frases com este nome e as grafias marcadas e continua sozinho.',
   pausar: 'Interrompe a preparação ou a automação. Uma transcrição em curso é salva antes da pausa.',
   'escolher-pasta': 'Abre a janela do computador para escolher a pasta.',
   ajustes: 'Abre Ajustes para mudar os limites de minutos de transcrição.',
  },
 };
 const help = (group, key) => esc(HELP[group]?.[key] || '');
 const state = {older: new Set(), filter: '', timer: null, picking: false, stagesOpen: false};
 const st = s => LABEL[s] || [s, ''];
 const chipOf = s => `<span class="chip ${st(s)[1]}">${esc(st(s)[0])}</span>`;
 const files = (folder, rel) => '/files/' + encodeURIComponent(folder) + '/' + String(rel).replaceAll('\\', '/').split('/').map(encodeURIComponent).join('/');
 const studio = (item, step, fixProduct) => '/fatiador?' + new URLSearchParams({trabalho: item.pasta, ...(step ? {etapa: step} : {}), ...(fixProduct ? {corrigir_produto: '1'} : {}), vsl: item.id});
 const stop = () => { clearTimeout(state.timer); state.timer = null; };
 const routeIs = r => (location.hash.replace(/^#/, '').split('?')[0] || '/') === r;
 const act = (id, acao, extra) => post('/api/esteira/acao', {id, acao, ...(extra || {})});

 /* ---------------------------------------------------------------- lista */
 function card(item) {
  const meta = [item.produto_novo && `<span><b>${esc(item.produto_novo)}</b></span>`, item.demanda && `<span>${esc(item.demanda)}</span>`,
   item.squad && `<span>${esc(item.squad)}</span>`, item.prazo && `<span>${esc(whenOf(item).texto || 'Prazo ' + item.prazo)}</span>`].filter(Boolean).join('');
  const pending = ['pendencia', 'revisao', 'erro'].includes(item.status) && item.mensagem;
  return `<a class="rm-vsl-card" data-status="${esc(item.status)}" href="#/vsl?id=${encodeURIComponent(item.id)}" data-ajuda="${help('status', item.status)}">
   <div class="rm-vsl-card-top"><strong>${esc(item.titulo || item.demanda || 'VSL sem título')}</strong>${chipOf(item.status)}</div>
   ${meta ? `<div class="rm-vsl-meta">${meta}</div>` : ''}
   ${pending ? `<p class="rm-vsl-pending">${esc(item.mensagem)}</p>` : RUNNING.has(item.status) ? `<p class="rm-vsl-step">${esc(item.mensagem || '')}</p>` : ''}
   <div class="rm-vsl-progress"><div class="bar"><i style="width:${item.progresso || 0}%"></i></div><span>${item.progresso || 0}%</span></div>
   ${item.arquivada ? `<button type="button" class="btn ghost sm rm-unarchive" data-unarchive="${esc(item.id)}" data-ajuda="Devolve esta VSL para a tela inicial.">Restaurar</button>` : ''}
  </a>`;
 }

 // Recomeços da mesma VSL ficam recolhidos embaixo da tentativa atual. Nada é apagado: cada um continua abrindo.
 function attemptDate(value) {
  const [, m, d, h] = String(value || '').match(/^\d{4}-(\d\d)-(\d\d)T(\d\d:\d\d)/) || [];
  return m ? `${d}/${m} às ${h}` : 'sem data';
 }
 function older(item) {
  const rows = item.anteriores || [];
  if (!rows.length) return '';
  return `<details class="rm-older" data-older="${esc(item.id)}"${state.older.has(item.id) ? ' open' : ''}>
   <summary data-ajuda="Vezes que esta VSL foi recomeçada. O trabalho antigo continua guardado.">${rows.length === 1 ? '1 tentativa anterior' : `${rows.length} tentativas anteriores`}</summary>
   <ul>${rows.map(r => `<li><a href="#/vsl?id=${encodeURIComponent(r.id)}">Criada em ${esc(attemptDate(r.criado))}</a>${chipOf(r.status)}<span>${r.progresso || 0}%</span></li>`).join('')}</ul>
   <button type="button" class="btn ghost sm" data-archive-older="${esc(item.id)}" data-ajuda="Leva só as tentativas anteriores para o Histórico arquivado. A atual continua aqui, e cada uma volta com Restaurar.">Arquivar ${rows.length === 1 ? 'a anterior' : 'as anteriores'}</button>
  </details>`;
 }

 /* ---------------------------------------------------------------- hoje
    O topo da tela responde só "o que eu faço hoje?": uma linha por VSL, uma frase do que fazer e um botão. */
 const WEEK = ['Dom', 'Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb'];
 function whenOf(item) {
  const d = item.prazo_dias;
  if (d === null || d === undefined || !item.prazo_data) return {texto: '', classe: ''};
  if (d < 0) return {texto: d === -1 ? 'Atrasada · era ontem' : `Atrasada · ${-d} dias`, classe: 'late'};
  if (d === 0) return {texto: 'Entrega hoje', classe: 'today'};
  if (d === 1) return {texto: 'Entrega amanhã', classe: 'soon'};
  const [y, m, dd] = item.prazo_data.split('-').map(Number);
  return {texto: `Entrega ${WEEK[new Date(y, m - 1, dd).getDay()]} ${String(dd).padStart(2, '0')}/${String(m).padStart(2, '0')}`, classe: ''};
 }
 const NEEDS_YOU = new Set(['pendencia', 'revisao', 'erro']);
 const isToday = i => !i.arquivada && (NEEDS_YOU.has(i.status) || RUNNING.has(i.status)
  || (i.status === 'nova' && ((i.prazo_dias ?? 99) <= 0 || (i.prazo_dias == null && i.recebida_hoje)))
  || (i.status === 'concluida' && i.prazo_dias === 0));
 // Ordem do dia: o que espera você, depois o que começa com um clique, depois o que o app está fazendo; entregue por último.
 const ORDER = {erro: 0, pendencia: 0, revisao: 0, nova: 1, transcrevendo: 2, baixando: 2, preparando: 2, processando: 2, concluida: 3};
 const byDay = (a, b) => (ORDER[a.status] ?? 4) - (ORDER[b.status] ?? 4) || (a.prazo_dias ?? 99) - (b.prazo_dias ?? 99);
 // Linha da lista Hoje para o nome do produto antigo: diz o que a transcrição escreveu, nunca um nome que ela não escreveu.
function nameTodo(r) {
  if (r.origem === 'demanda') {
    const who = r.fonte === 'task' ? 'A task diz' : 'Você informou';
    // Texto puro: a lista Hoje escapa ao montar a linha (esc(todo.texto)).
    return r.ouvido?.nome ? who + ' ' + r.nome + ', mas a transcrição escreveu ' + r.ouvido.nome + '. Confirme o produto antigo.'
      : 'A transcrição não escreveu ' + r.nome + '. Confirme o produto antigo.';
  }
  if (r.origem === 'detectado' && r.nome) return 'Confirme o produto antigo. O app ouviu ' + r.nome + '.';
  return 'Confirme o nome do produto antigo para o app buscar as frases.';
}

function todoOf(item) {
  if (item.status === 'nova') return {texto: 'Clique em Começar. O app baixa a VSL e faz o resto sozinho.', botao: 'Começar', ajuda: HELP.action.abrir};
  if (item.aguardando_nome) return {texto: nameTodo(item.revisao || {}), botao: 'Confirmar nome', ajuda: 'Antes de buscar as frases, o app confere o nome do produto antigo com você. Assim ele nunca troca trechos errados.'};
  if (item.preparada) return {texto: item.mensagem || 'Preparada. Confira e gere as vozes para continuar.', botao: 'Gerar vozes', ajuda: 'O app já transcreveu e preparou as falas sozinho. As vozes gastam créditos: abra, confira e gere.'};
  if (item.status === 'erro') return {texto: 'Parou com erro: ' + (item.mensagem || 'abra para ver o motivo.'), botao: 'Ver o problema', ajuda: HELP.status.erro};
  if (NEEDS_YOU.has(item.status)) return {texto: item.mensagem || 'O app precisa de uma decisão sua para continuar.', botao: 'Resolver', ajuda: HELP.status[item.status]};
  if (item.status === 'concluida') return {texto: 'Pronta. Abra para baixar o XML e a legenda.', botao: 'Ver entrega', ajuda: HELP.status.concluida, leve: true};
  return {texto: `Nada para você agora. O app está trabalhando (${item.progresso || 0}%).`, botao: '', ajuda: HELP.status[item.status]};
 }
 // Trilha de etapas no cartão: mostra onde a VSL está sem precisar abrir. A etapa atual traz o nome e, se rodando, o %.
 function taskTrack(item) {
  const rows = item.etapas || [];
  if (!rows.length) return RUNNING.has(item.status) ? `<div class="bar rm-task-bar"><i style="width:${item.progresso || 0}%"></i></div>` : '';
  const at = rows.findIndex(st => !st.feito), done = at < 0 ? rows.length : at;
  const mode = RUNNING.has(item.status) ? 'run' : NEEDS_YOU.has(item.status) ? (item.status === 'erro' ? 'err' : 'warn') : '';
  const NEXT = {'Vídeo da VSL localizado': 'localizar o vídeo', 'Transcrição concluída': 'transcrever', 'Produto antigo identificado': 'identificar o produto antigo', 'Produto novo configurado': 'configurar o produto novo', 'Speakers identificados': 'identificar speakers', 'Menções encontradas': 'encontrar menções', 'Textos adaptados': 'adaptar textos', 'Falas preparadas': 'preparar falas', 'Takes montados': 'montar takes', 'XML e legenda prontos': 'gerar XML e legenda'};
  const name = t => NEXT[t] || t;
  const label = at < 0 ? 'Todas as etapas prontas' : `${mode === 'run' ? 'Agora' : 'Próxima'}: ${esc(name(rows[at].rotulo))}${mode === 'run' && item.progresso ? ` · ${item.progresso}%` : ''}`;
  return `<div class="rm-track" role="img" aria-label="${done} de ${rows.length} etapas prontas. Agora: ${label}">
   <span class="rm-track-steps">${rows.map((st, i) => `<i class="${st.feito ? 'ok' : i === at ? 'now ' + mode : ''}" title="${esc(st.rotulo)}"></i>`).join('')}</span>
   <span class="rm-track-label"><b>${done}/${rows.length}</b> ${label}</span>
  </div>`;
 }
 function taskRow(item) {
  const when = whenOf(item), todo = todoOf(item);
  const sub = [item.produto_novo, item.demanda].filter(Boolean).map(esc).join(' · ');
  return `<a class="rm-task" data-status="${esc(item.status)}" href="#/vsl?id=${encodeURIComponent(item.id)}" data-ajuda="${esc(todo.ajuda || '')}">
   <div class="rm-task-main">
    <div class="rm-task-top">${when.texto ? `<span class="rm-task-when ${when.classe}">${esc(when.texto)}</span>` : ''}<strong>${esc(item.titulo || item.demanda || 'VSL sem título')}</strong>${item.tentativa > 1 ? `<span class="rm-attempt">${item.tentativa}ª tentativa</span>` : ''}</div>
    ${sub ? `<span class="rm-task-sub">${sub}</span>` : ''}
    <p class="rm-task-todo">${esc(todo.texto)}</p>
    ${taskTrack(item)}
   </div>
   ${todo.botao ? `<span class="btn ${todo.leve ? '' : 'pri'} rm-task-go">${esc(todo.botao)}</span>` : ''}
   <button type="button" class="btn ghost sm rm-task-archive" data-archive="${esc(item.id)}" aria-label="Arquivar ${esc(item.titulo || 'VSL')}" data-ajuda="Tira esta VSL da tela inicial e pausa o que o app estiver fazendo nela. Ela fica em Todas as demandas → Histórico arquivado, de onde volta com Restaurar.">Arquivar</button>
  </a>`;
 }
 const plural = (n, one, many) => n + ' ' + (n === 1 ? one : many);
 function drawToday(data) {
  const box = $('#rm-today');
  if (!box) return;
  const all = data.itens.filter(i => !i.arquivada && !i.anterior_de);
  const rows = all.filter(isToday).sort(byDay);
  const yours = rows.filter(i => NEEDS_YOU.has(i.status) || i.status === 'nova').length;
  const working = rows.filter(i => RUNNING.has(i.status)).length;
  const head = $('#rm-today-title'), sub = $('#rm-today-sub');
  if (!all.length) {
   const archived = data.itens.length;
   head.textContent = archived ? 'Nada para fazer hoje' : 'Nenhuma demanda ainda';
   sub.textContent = archived ? 'As arquivadas ficam em Todas as demandas → Histórico arquivado.' : '';
   box.innerHTML = archived ? '' : emptyHTML(data);
   return;
  }
  if (rows.length) {
   head.textContent = yours ? (yours === 1 ? '1 VSL precisa de você' : `${yours} VSLs precisam de você`) : 'Tudo andando sozinho';
   const done = rows.filter(i => i.status === 'concluida').length;
   sub.textContent = [yours && 'Comece pela primeira da lista', working && plural(working, 'VSL o app está fazendo sozinho', 'VSLs o app está fazendo sozinho'),
    done && plural(done, 'pronta para entregar', 'prontas para entregar')].filter(Boolean).join(' · ');
   box.innerHTML = rows.map(i => taskRow(i) + older(i)).join('');
   return;
  }
  // Nada para hoje: sugere a próxima entrega, para adiantar.
  const next = all.filter(i => i.status === 'nova' && i.prazo_dias != null && i.prazo_dias > 0).sort((a, b) => a.prazo_dias - b.prazo_dias)[0];
  head.textContent = 'Nada para fazer hoje';
  sub.textContent = next ? 'Quer adiantar? Esta é a próxima entrega.' : 'Quando chegar uma demanda, ela aparece aqui.';
  box.innerHTML = next ? taskRow(next) + older(next) : '';
 }

 function drawBoard(data) {
  const view = $('#view'), list = $('#rm-vsl-groups', view);
  if (!list) return;
  const q = norm(state.filter);
  const items = data.itens.filter(i => !i.arquivada && (q || !i.anterior_de) && (!q || norm([i.titulo, i.produto_novo, i.demanda, i.squad, i.produto_antigo].join(' ')).includes(q)));
  const archived = data.itens.filter(i => i.arquivada && (!q || norm([i.titulo, i.produto_novo, i.demanda, i.squad, i.produto_antigo].join(' ')).includes(q)));
  const dismissed = (state.dismissed || []).filter(t => !q || norm(t.titulo).includes(q));
  const dismissedHTML = dismissed.map(t => `<div class="rm-vsl-card" data-status="nova"><div class="rm-vsl-card-top"><strong>${esc(t.titulo)}</strong><span class="chip">Squad · não vou fazer</span></div>
   <button type="button" class="btn ghost sm rm-unarchive" data-undismiss="${esc(t.id)}" data-ajuda="Devolve esta task para Recebidas do Squad.">Restaurar</button></div>`).join('');
  const html = GROUPS.map(([key, title, test]) => {
   const rows = items.filter(i => test(i.status));
   if (!rows.length) return '';
   const body = `<div class="rm-vsl-grid">${rows.map(i => older(i) ? `<div class="rm-vsl-item">${card(i)}${older(i)}</div>` : card(i)).join('')}</div>`;
   return key === 'concluidas'
    ? `<details class="rm-vsl-group" data-group="${key}"><summary><h2>${title}</h2><span class="rm-vsl-count">${rows.length}</span></summary>${body}</details>`
    : `<section class="rm-vsl-group" data-group="${key}"><h2>${title} <span class="rm-vsl-count">${rows.length}</span></h2>${body}</section>`;
  }).join('') + (archived.length + dismissed.length ? `<details class="rm-vsl-group" data-group="arquivadas"${q ? ' open' : ''}><summary><h2>Histórico arquivado</h2><span class="rm-vsl-count">${archived.length + dismissed.length}</span></summary><div class="rm-vsl-grid">${archived.map(card).join('')}${dismissedHTML}</div></details>` : '');
  const open = new Set([...list.querySelectorAll('details[open]')].map(d => d.dataset.group));
  list.innerHTML = html || (data.itens.length ? `<div class="empty">Nenhuma demanda encontrada para “${esc(state.filter)}”.</div>` : '');
  const count = $('#rm-all-count', view);
  if (count) count.textContent = data.itens.filter(i => !i.arquivada && !i.anterior_de).length;
  const all = $('#rm-all', view);
  if (all) all.hidden = !(data.itens.length || (state.dismissed || []).length);
  open.forEach(g => { const d = list.querySelector(`details[data-group="${g}"]`); if (d) d.open = true; });
  const warn = $('#rm-vsl-warning', view);
  if (warn) { warn.hidden = !data.aviso; warn.textContent = data.aviso || ''; }
 }

 // Avisa quando uma VSL termina ou passa a precisar do editor enquanto a lista está aberta.
 // A primeira leitura só registra o estado: nada é avisado ao abrir a tela.
 const seen = new Map();
 function notifyChanges(data) {
  for (const i of data.itens || []) {
   const before = seen.get(i.id), name = i.titulo || i.demanda || 'VSL';
   seen.set(i.id, i.status);
   if (!before || before === i.status || i.arquivada) continue;
   if (i.status === 'concluida') toast(name + ': entrega pronta.');
   else if (['pendencia', 'revisao'].includes(i.status) && RUNNING.has(before)) toast(name + ': precisa de você.');
   else if (i.status === 'erro' && before !== 'erro') toast(name + ': ' + (i.mensagem || 'parou com erro.'), true);
  }
 }

 const norm = s => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
 const emptyHTML = data => `<div class="empty rm-vsl-empty"><b>Nenhuma demanda ainda.</b><p>Use <b>Nova demanda</b> para colar a task do squad${data.fontes?.pasta_demandas ? '' : ', ou indique a pasta de demandas do squad em <a href="#/ajustes">Ajustes → Automação</a> para recebê-las sozinho'}.</p><a href="/fatiador?demonstracao=1">Abrir VSL de demonstração</a></div>`;

 routes['/'] = async () => {
  stop();
  const view = $('#view');
  const date = new Date().toLocaleDateString('pt-BR', {weekday: 'long', day: 'numeric', month: 'long'});
  const today = date.charAt(0).toUpperCase() + date.slice(1);
  view.innerHTML = `<div class="rm-vsl">
   <header class="rm-today-head">
    <div><p class="rm-today-date">Hoje · ${esc(today)}</p><h1 id="rm-today-title">Carregando…</h1><p class="rm-today-sub" id="rm-today-sub"></p></div>
    <div class="row"><button class="btn pri" type="button" id="rm-vsl-manual">Novo projeto</button><a class="btn ghost" href="#/squad">Demandas do Squad</a><button class="btn ghost" type="button" id="rm-vsl-new" data-ajuda="Cole aqui a task do squad. As tasks da pasta do squad (Ajustes) entram e começam sozinhas, sem precisar deste botão.">+ Colar demanda</button></div>
   </header>
   <form class="card rm-vsl-paste" id="rm-vsl-manual-form" hidden>
    <label class="f">Nome do projeto<input name="titulo" required maxlength="400"></label>
    <label class="f">Produto novo<input name="produto_novo" required maxlength="400"></label>
    <label class="f">Link do vídeo (opcional)<input name="vsl_url" type="url" maxlength="2000"></label>
    <p class="small mute">Se você deixar o link vazio, poderá escolher um vídeo do computador.</p>
    <div class="row"><button class="btn pri" type="submit">Criar projeto</button><span class="small" data-manual-status role="status"></span></div>
   </form>
   <section class="card rm-vsl-paste" id="rm-vsl-paste" hidden>
    <label class="f" for="rm-vsl-text">Cole a task do squad de ripagem</label>
    <textarea id="rm-vsl-text" rows="7" placeholder="VSL, produto novo, link ou arquivo do vídeo, oferta, prazo…"></textarea>
    <p class="small mute">O app lê os dados da task e começa sozinho. Nada é inventado: o que faltar será pedido.</p>
    <div class="row"><button class="btn pri" type="button" id="rm-vsl-add" data-ajuda="O app lê a VSL, o produto novo e o link da task, baixa o vídeo e começa. Só pergunta o que faltar.">Adicionar e começar</button><span class="small" id="rm-vsl-paste-status" role="status"></span></div>
   </section>
   <p class="banner warn" id="rm-vsl-warning" role="status" hidden></p>
   <section id="rm-squad-inbox" class="rm-squad-inbox" hidden></section>
   <div class="rm-today" id="rm-today" aria-live="polite"></div>
   <details class="rm-all" id="rm-all" hidden${state.filter ? ' open' : ''}>
    <summary>Todas as demandas <span class="rm-vsl-count" id="rm-all-count"></span></summary>
    <input class="rm-vsl-search" id="rm-vsl-search" type="search" placeholder="Buscar VSL, produto, demanda ou squad" aria-label="Buscar demandas" value="${esc(state.filter)}">
    <div id="rm-vsl-groups"></div>
   </details>
  </div>`;
  const manual = $('#rm-vsl-manual-form');
  $('#rm-vsl-manual').onclick = () => {
   manual.hidden = !manual.hidden;
   if (!manual.hidden) { $('#rm-vsl-paste').hidden = true; manual.elements.titulo.focus(); }
  };
  manual.onsubmit = async event => {
   event.preventDefault();
   const button = event.submitter;
   const status = manual.querySelector('[data-manual-status]');
   button.disabled = true;
   status.textContent = 'Criando projeto…';
   try {
    const item = await post('/api/esteira/projetos', Object.fromEntries(new FormData(manual)));
    location.hash = '#/vsl?id=' + encodeURIComponent(item.id);
   } catch (error) { status.textContent = error.message; }
   finally { button.disabled = false; }
  };
  $('#rm-vsl-new').onclick = () => { const box = $('#rm-vsl-paste'); box.hidden = !box.hidden; if (!box.hidden) { manual.hidden = true; $('#rm-vsl-text').focus(); } };
  $('#rm-vsl-search').oninput = e => { state.filter = e.target.value; if (state.data) drawBoard(state.data); };
  // Arquivar e restaurar direto da tela inicial. Os botões ficam dentro do link da VSL: o clique não abre a VSL.
  const redraw = () => { if (state.data) { drawToday(state.data); drawBoard(state.data); } };
  const setArchived = async (button, id, value) => {
   state.changes = (state.changes || 0) + 1;  // uma leitura que já estava a caminho não desfaz o clique
   button.disabled = true;
   try {
    await act(id, 'arquivar', {valor: value});
    const item = state.data?.itens.find(i => i.id === id);
    if (item) item.arquivada = value;
    toast(value ? 'Arquivada. Está em Todas as demandas → Histórico arquivado.' : 'Restaurada na tela inicial.');
    redraw();
   } catch (error) { toast(error.message, true); button.disabled = false; }
  };
  // O quadro é redesenhado a cada consulta: lembra quais listas de tentativas estão abertas.
  view.querySelector('.rm-vsl').addEventListener('toggle', e => {
   const id = e.target.dataset?.older;
   if (id && e.target.isConnected) state.older[e.target.open ? 'add' : 'delete'](id);
  }, true);
  view.querySelector('.rm-vsl').addEventListener('click', async e => {
   const b = e.target.closest('[data-archive-older]');
   if (!b) return;
   const rows = state.data?.itens.find(i => i.id === b.dataset.archiveOlder)?.anteriores || [];
   b.disabled = true;
   state.changes = (state.changes || 0) + 1;
   let done = 0;
   try {
    for (const row of rows) { await act(row.id, 'arquivar', {valor: true}); done++; }
    toast(done === 1 ? '1 tentativa anterior arquivada.' : `${done} tentativas anteriores arquivadas.`);
   } catch (error) { toast(error.message, true); }
   if (routeIs('/')) { stop(); await refresh(); }
  });
  $('#rm-today').addEventListener('click', e => {
   const b = e.target.closest('[data-archive]');
   if (!b) return;
   e.preventDefault(); e.stopPropagation();
   setArchived(b, b.dataset.archive, true);
  });
  $('#rm-vsl-groups').addEventListener('click', async e => {
   const b = e.target.closest('[data-unarchive], [data-undismiss]');
   if (!b) return;
   e.preventDefault(); e.stopPropagation();
   if (b.dataset.unarchive) return setArchived(b, b.dataset.unarchive, false);
   b.disabled = true;
   state.changes = (state.changes || 0) + 1;
   try {
    state.dismissed = (await post('/api/esteira/squad/dispensar', {id: b.dataset.undismiss, valor: false})).dispensadas;
    toast('A task voltou para Recebidas do Squad.');
    redraw(); loadInbox();
   } catch (error) { toast(error.message, true); b.disabled = false; }
  });
  api('/api/esteira/squad/dispensadas').then(d => { state.dismissed = d.dispensadas || []; if (state.data) drawBoard(state.data); }).catch(() => {});
  $('#rm-vsl-add').onclick = async e => {
   const text = $('#rm-vsl-text').value.trim(); const status = $('#rm-vsl-paste-status');
   if (!text) { status.textContent = 'Cole o texto da task.'; return; }
   e.target.disabled = true; status.textContent = 'Lendo a demanda…';
   try { const item = await post('/api/esteira/demandas', {texto: text}); location.hash = '#/vsl?id=' + encodeURIComponent(item.id); }
   catch (error) { status.textContent = error.message; }
   finally { e.target.disabled = false; }
  };
  const refresh = async () => {
   if (!routeIs('/')) return stop();
   try {
    const changes = state.changes || 0, data = await api('/api/esteira');
    window.dispatchEvent(new CustomEvent('rm-esteira', {detail: data.itens || []}));
    if (changes === (state.changes || 0)) { state.data = data; notifyChanges(state.data); drawToday(state.data); drawBoard(state.data); }
    // Task do Squad que já começou (sozinha ou em outra aba) sai de "Recebidas do Squad".
    const started = new Set((state.data?.itens || []).map(i => i.id));
    document.querySelectorAll('#rm-squad-inbox [data-start-squad]').forEach(b => { if (started.has('squad-' + b.dataset.startSquad)) b.closest('li').remove(); });
    const inbox = $('#rm-squad-inbox');
    if (inbox && !inbox.hidden && inbox.querySelector('ul') && !inbox.querySelector('li')) inbox.hidden = true;
   }
   catch (error) { const g = $('#rm-today'); if (g && !state.data) { $('#rm-today-title').textContent = 'Não foi possível carregar as demandas'; g.innerHTML = `<div class="banner err" role="alert">${esc(error.message)}</div>`; } }
   if (!routeIs('/')) return;
   const busy = (state.data?.itens || []).some(i => RUNNING.has(i.status));
   state.timer = setTimeout(refresh, document.hidden ? 15000 : busy ? 3000 : 15000);
  };
  loadInbox();
  await refresh();
 };

 async function loadInbox() {
  const inbox = $('#rm-squad-inbox');
  if (!inbox) return;
  try {
   const data = await api('/api/esteira/squad');
   if (!inbox.isConnected) return;
   if (data.conexao === 'desconectado') {
    inbox.innerHTML = '<h2>Demandas do Squad</h2><p><a href="#/squad">Conectar ao Squad</a> para ver as tarefas atribuídas a você.</p>';
    inbox.hidden = false;
    return;
   }
   if (!data.demandas?.length) return;
   inbox.innerHTML = `<h2>Recebidas do Squad</h2><ul>${data.demandas.map(task => `<li class="rm-task" data-status="nova">
    <div class="rm-task-main"><div class="rm-task-top"><span class="rm-task-when today">Nova do Squad</span><strong>${esc(task.titulo || 'VSL')}</strong></div><span class="rm-task-sub">${esc(task.tipo || '')}${task.prazo ? ' · ' + esc(task.prazo) : ''}</span></div>
    <button class="btn pri rm-task-go" type="button" data-start-squad="${esc(task.id)}">Iniciar edição</button>
    <button class="btn ghost sm rm-task-archive" type="button" data-dismiss-squad="${esc(task.id)}" data-titulo="${esc(task.titulo || '')}" data-ajuda="Tira esta task da tela inicial só neste computador. No Squad nada muda. Ela fica em Todas as demandas → Histórico arquivado.">Não vou fazer</button>
   </li>`).join('')}</ul><p role="alert" data-squad-error></p>`;
   inbox.hidden = false;
   inbox.onclick = async event => {
    const dismiss = event.target.closest('[data-dismiss-squad]');
    if (dismiss) {
     dismiss.disabled = true;
     try {
      state.changes = (state.changes || 0) + 1;
     state.dismissed = (await post('/api/esteira/squad/dispensar', {id: dismiss.dataset.dismissSquad, valor: true, titulo: dismiss.dataset.titulo})).dispensadas;
      dismiss.closest('li').remove();
      if (!inbox.querySelector('li')) inbox.hidden = true;
      toast('Tirada da tela inicial. Está em Todas as demandas → Histórico arquivado.');
      if (state.data) drawBoard(state.data);
     } catch (error) { toast(error.message, true); dismiss.disabled = false; }
     return;
    }
    const button = event.target.closest('[data-start-squad]');
    if (!button) return;
    button.disabled = true;
    const status = inbox.querySelector('[data-squad-error]');
    status.textContent = '';
    try {
     const project = await post('/api/esteira/squad', {id: button.dataset.startSquad});
     location.hash = '#/vsl?id=' + encodeURIComponent(project.id);
    } catch (error) {
     status.textContent = error.message;
     button.disabled = false;
    }
   };
  } catch (error) {
   if (inbox.isConnected) {
    inbox.textContent = 'Não foi possível carregar o Squad. ' + error.message;
    inbox.hidden = false;
   }
  }
 }
 routes['/projetos'] = () => { location.replace('#/'); };

 /* ---------------------------------------------------------------- VSL */
 function stagesHTML(item) {
  const firstOpen = (item.etapas || []).findIndex(s => !s.feito);
  return `<ol class="rm-vsl-stages">${(item.etapas || []).map((s, i) => {
   const cls = s.feito ? 'ok' : i === firstOpen ? (RUNNING.has(item.status) ? 'run' : ['pendencia', 'revisao', 'erro'].includes(item.status) ? 'warn' : '') : '';
   return `<li class="${cls}" data-ajuda="${help('stage', s.chave)}"><span class="rm-vsl-dot" aria-hidden="true"></span><span>${esc(s.rotulo)}</span>${s.detalhe ? `<small>${esc(s.detalhe)}</small>` : ''}<span class="sr">${s.feito ? 'concluída' : cls === 'run' ? 'em andamento' : cls === 'warn' ? 'aguardando você' : 'a fazer'}</span></li>`;
  }).join('')}</ol>`;
 }

 // Andamento recolhido numa linha: a tela da VSL mostra só o que fazer. As etapas abrem com um clique.
 function stagesBox(item) {
  const rows = item.etapas || [];
  if (!rows.length) return '';
  const done = rows.filter(s => s.feito).length;
  const line = done === rows.length ? 'todas as etapas prontas' : `${done} de ${rows.length} etapas prontas`;
  return `<details class="card rm-vsl-pipeline" id="rm-vsl-stages-box"${state.stagesOpen ? ' open' : ''}><summary><h2>Andamento</h2><span>${esc(line)}</span></summary>${stagesHTML(item)}</details>`;
 }

 // Aba Produto: confere ou corrige o produto antigo a qualquer momento, não só quando o app pergunta.
 function productBox(item, card) {
  if (item.produto_atual === undefined || item.aguardando_nome) return '';
  const line = item.produto_atual ? `Produto antigo: ${esc(item.produto_atual)}` : 'Confira o nome do produto antigo';
  const body = !state.productOpen ? '' : card?.erro ? `<p class="warn-text">${esc(card.erro)}</p>`
   : card ? window.RMNomeProduto.html(card) : '<p class="meta">Lendo a transcrição…</p>';
  return `<details class="card rm-vsl-pipeline rm-vsl-product" id="rm-vsl-product-box"${state.productOpen ? ' open' : ''} data-ajuda="O nome do produto antigo que o app procura nas falas. Corrija o nome ou marque outras grafias e clique em Confirmar e buscar: as frases são buscadas de novo e o trabalho continua."><summary><h2>Produto</h2><span>${line}</span></summary>${body}</details>`;
 }

 const bridge = () => window.ripagemDesktop || window.pywebview?.api;
 async function chooseFolder() {
  const b = bridge();
  if (b?.choose_folder) { const d = await b.choose_folder(); if (!d.ok) throw Error(d.erro); return d.cancelado ? '' : d.pasta; }
  if (window.webkit?.messageHandlers?.chooseStorage) {
   return new Promise(resolve => {
    const on = e => { window.removeEventListener('dr-folder-selected', on); resolve(e.detail || ''); };
    window.addEventListener('dr-folder-selected', on); window.webkit.messageHandlers.chooseStorage.postMessage({purpose: 'visual'});
   });
  }
  return null;
 }

 // Área contextual: aparece só quando a próxima ação precisa de um dado.
 const clock = ms => { const t = Math.max(0, Math.round((ms || 0) / 1000)); return String(Math.floor(t / 60)).padStart(2, '0') + ':' + String(t % 60).padStart(2, '0'); };
 const marked = (text, words) => {
  let html = esc(text);
  for (const w of words || []) if (w) html = html.replace(new RegExp('(' + esc(w).replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ')', 'gi'), '<mark>$1</mark>');
  return html;
 };
 const clipOf = (item, r, x) => x.audio ? files(item.pasta, x.audio) : r.fonte ? files(item.pasta, r.fonte) + '#t=' + (x.inicio_ms / 1000).toFixed(2) + ',' + (x.fim_ms / 1000).toFixed(2) : '';
 const radio = (name, value, label, tip) => `<label data-ajuda="${esc(tip)}"><input type="radio" name="${esc(name)}" value="${esc(value)}"> ${label}</label>`;
 // Player dos trechos: botão, onda e tempo. Um toca por vez; "#t=início,fim" toca só o trecho do vídeo original.
 const ICON_PLAY = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2.5v11l9-5.5z"/></svg>';
 const ICON_PAUSE = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 3h3v10H4zM9 3h3v10H9z"/></svg>';
 const secs = s => { const t = Math.max(0, Math.round(s || 0)); return Math.floor(t / 60) + ':' + String(t % 60).padStart(2, '0'); };
 // Barras de repouso com forma de fala (determinística), para o trecho não parecer uma linha reta antes de ler o áudio.
 const restingBars = n => Array.from({length: n}, (_, i) => `<i style="height:${Math.round(26 + 34 * Math.abs(Math.sin(i * 1.7) * Math.cos(i * 0.45)))}%"></i>`).join('');
 function player(src, label, ms, mini) {
  if (!src) return '';
  return `<div class="rm-play${mini ? ' mini' : ''}" data-src="${esc(src)}"><button type="button" class="rm-play-btn" aria-label="Ouvir ${esc(label)}" data-ajuda="Toca ${esc(label)}. Clique de novo para pausar.">${ICON_PLAY}</button><span class="rm-wave" role="slider" tabindex="0" aria-label="Posição em ${esc(label)}" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" data-ajuda="Clique ou arraste na onda para ir a outro ponto. Setas ← → andam 2 segundos.">${restingBars(mini ? 24 : 48)}</span><small>${ms > 0 ? secs(ms / 1000) : ''}</small></div>`;
 }
 // A onda é a do próprio áudio quando ele é um arquivo de áudio pequeno; trecho do vídeo original fica com barras neutras.
 const PEAKS = new Map();
 function drawPeaks(el) {
  const src = el.dataset.src, bars = [...el.querySelectorAll('.rm-wave i')];
  const apply = list => list && list.length === bars.length && bars.forEach((b, i) => { b.style.height = Math.round(18 + 82 * list[i]) + '%'; });
  if (PEAKS.has(src)) { const v = PEAKS.get(src); if (v instanceof Promise) v.then(apply); else apply(v); return; }
  if (src.includes('#') || !window.OfflineAudioContext) return;
  const job = fetch(src).then(r => r.ok ? r.arrayBuffer() : null).then(buf => {
   if (!buf || buf.byteLength > 25 * 1024 * 1024) return null;
   return new OfflineAudioContext(1, 1, 44100).decodeAudioData(buf);
  }).then(audio => {
   if (!audio) return null;
   const data = audio.getChannelData(0), size = Math.max(1, Math.floor(data.length / bars.length)), out = [];
   for (let i = 0; i < bars.length; i++) { let peak = 0; for (let j = i * size, end = Math.min(data.length, j + size); j < end; j += 16) peak = Math.max(peak, Math.abs(data[j])); out.push(peak); }
   const top = Math.max(...out) || 1, list = out.map(v => v / top);
   PEAKS.set(src, list);
   const small = el.querySelector('small'); if (small && !small.textContent) small.textContent = secs(audio.duration);
   return list;
  }).catch(() => { PEAKS.set(src, null); return null; });
  PEAKS.set(src, job); job.then(apply);
 }
 let playing = null;
 function stopPlayer() {
  if (!playing) return;
  const {el, audio, raf} = playing; playing = null;
  cancelAnimationFrame(raf); audio.pause(); audio.removeAttribute('src'); audio.load();
  el.classList.remove('on'); el.querySelector('.rm-play-btn').innerHTML = ICON_PLAY;
  el.querySelectorAll('.rm-wave i').forEach(b => b.classList.remove('p'));
 }
 function togglePlayer(el) {
  if (playing?.el === el) { if (playing.audio.paused) { playing.audio.play().catch(() => {}); } else { playing.audio.pause(); } return; }
  stopPlayer();
  const src = el.dataset.src, fragment = /#t=([\d.]+)(?:,([\d.]+))?/.exec(src);
  const start = fragment ? +fragment[1] : 0, endAt = fragment && fragment[2] ? +fragment[2] : null;
  const audio = new Audio(src), bars = [...el.querySelectorAll('.rm-wave i')], btn = el.querySelector('.rm-play-btn'), small = el.querySelector('small');
  playing = {el, audio, raf: 0, start, endAt};
  el.classList.add('on');
  const tick = () => {
   if (!playing || playing.audio !== audio) return;
   if (!document.body.contains(el)) return stopPlayer();
   const end = endAt ?? (isFinite(audio.duration) ? audio.duration : 0), length = Math.max(.01, end - start);
   const done = Math.min(1, Math.max(0, (audio.currentTime - start) / length));
   bars.forEach((b, i) => b.classList.toggle('p', i / bars.length < done));
   const wave = el.querySelector('.rm-wave'); if (wave) wave.setAttribute('aria-valuenow', String(Math.round(done * 100)));
   if (small && end) small.textContent = secs(audio.currentTime - start) + ' / ' + secs(length);
   if (endAt !== null && audio.currentTime >= endAt) { audio.pause(); audio.currentTime = start; }
   playing.raf = requestAnimationFrame(tick);
  };
  audio.addEventListener('play', () => { btn.innerHTML = ICON_PAUSE; });
  audio.addEventListener('pause', () => { btn.innerHTML = ICON_PLAY; });
  audio.addEventListener('ended', () => { btn.innerHTML = ICON_PLAY; });
  audio.addEventListener('error', () => { if (playing?.audio === audio) { stopPlayer(); toast('Não consegui tocar este áudio. Abra o estúdio para ouvir o trecho.', true); } });
  audio.play().catch(() => {});
  playing.raf = requestAnimationFrame(tick);
 }

 // Ir a um ponto da onda: clique, arraste ou setas. Se o trecho não estiver tocando, começa a tocar de lá.
 function seekPlayer(el, fraction) {
  fraction = Math.min(1, Math.max(0, fraction));
  if (playing?.el !== el) togglePlayer(el);
  const p = playing; if (!p || p.el !== el) return;
  const go = () => {
   const end = p.endAt ?? (isFinite(p.audio.duration) ? p.audio.duration : 0);
   if (end > p.start) p.audio.currentTime = p.start + fraction * (end - p.start);
  };
  if (p.audio.readyState > 0) go(); else p.audio.addEventListener('loadedmetadata', go, {once: true});
 }
 const waveFraction = (wave, x) => { const b = wave.getBoundingClientRect(); return b.width ? (x - b.left) / b.width : 0; };
 function markHover(wave, fraction) {
  const bars = wave.querySelectorAll('i'), n = bars.length;
  bars.forEach((b, i) => b.classList.toggle('h', fraction !== null && i / n < fraction));
 }
 if (!window.__rmWaveWired) {
  window.__rmWaveWired = true;
  let drag = null;
  document.addEventListener('pointerdown', e => {
   const wave = e.target.closest?.('.rm-wave'); if (!wave || e.button !== 0) return;
   e.preventDefault(); drag = wave; wave.setPointerCapture?.(e.pointerId);
   seekPlayer(wave.closest('.rm-play'), waveFraction(wave, e.clientX));
  });
  document.addEventListener('pointermove', e => {
   if (drag) { seekPlayer(drag.closest('.rm-play'), waveFraction(drag, e.clientX)); return; }
   const wave = e.target.closest?.('.rm-wave');
   document.querySelectorAll('.rm-wave.hovering').forEach(w => { if (w !== wave) { w.classList.remove('hovering'); markHover(w, null); } });
   if (wave) { wave.classList.add('hovering'); markHover(wave, waveFraction(wave, e.clientX)); }
  });
  document.addEventListener('pointerup', () => { drag = null; });
  document.addEventListener('keydown', e => {
   const wave = e.target.closest?.('.rm-wave'); if (!wave) return;
   const el = wave.closest('.rm-play');
   if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); togglePlayer(el); return; }
   if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
   e.preventDefault(); e.stopPropagation();
   if (playing?.el !== el) { togglePlayer(el); return; }
   const p = playing, end = p.endAt ?? (isFinite(p.audio.duration) ? p.audio.duration : 0);
   if (end > p.start) p.audio.currentTime = Math.min(end, Math.max(p.start, p.audio.currentTime + (e.key === 'ArrowRight' ? 2 : -2)));
  }, true);
 }

 // Revisão humana trecho a trecho: um trecho por vez, com Anterior / Próximo. Escolher uma opção já leva ao próximo.
 function steps(kind, intro, cards) {
  return `<div class="rm-vsl-review rm-steps" data-review="${kind}">
   <p class="small mute">${intro}</p>
   <div class="rm-step-bar"><span class="rm-step-count" aria-live="polite"></span><span class="rm-step-dots" aria-hidden="true">${cards.map(() => '<i></i>').join('')}</span></div>
   ${cards.join('')}
   ${cards.length > 1 ? `<p class="rm-step-keys">Atalhos: <kbd>←</kbd> <kbd>→</kbd> trocam de trecho. Escolher uma opção já leva ao próximo.</p>` : ''}
   ${cards.length > 1 ? `<div class="rm-step-nav"><button type="button" class="btn ghost" data-step="-1" data-ajuda="Volta para o trecho anterior. O que você já escolheu fica guardado.">← Anterior</button><button type="button" class="btn ghost" data-step="1" data-ajuda="Vai para o próximo trecho. Use também as setas ← e → do teclado.">Próximo →</button></div>` : ''}
  </div>`;
 }
 // Modo de uso: uma pergunta só (como se usa o produto novo) e a confirmação de uma vez dos trechos sem aviso.
 function usageIntro(r) {
  if (r.tipo === 'oferta') return r.conferidas ? `<p class="small">O app já conferiu ${r.conferidas === 1 ? '1 fala' : r.conferidas + ' falas'} com a tabela da task. ${r.itens.length === 1 ? 'Falta só esta.' : 'Faltam só estas.'}</p>` : '';
  if (r.tipo !== 'modo-uso') return '';
  const clean = r.itens.filter(x => !x.residuos?.length).length;
  return `${r.perguntar_uso ? `<details class="rm-usage-ask"><summary>Cadastrar instrução de uso do produto</summary><label class="f"><b>Qual é o modo de uso do produto novo${r.forma_nova ? ' (' + esc(r.forma_nova) + ')' : ''}?</b> Responda uma vez e o app readapta todas as frases com a dose certa.
    <input data-usage-new maxlength="500" placeholder="Ex.: Chew two gummies a day."></label>
    <button type="button" class="btn" data-run="salvar-instrucao-uso">Salvar instrução e readaptar</button><p class="small mute">A instrução fica na ficha para as próximas VSLs deste produto.</p></details>` : ''}
   ${clean > 1 ? `<label class="rm-usage-clean"><input type="checkbox" data-confirm-clean> Confirmar de uma vez os ${clean} trechos sem aviso</label>` : ''}`;
 }
 function reviewHTML(item, newSpeakers = []) {
  const r = item.revisao;
  if (!r || !item.pasta) return '';
  if (r.tipo === 'sobreposicao') return `<div class="rm-vsl-review" data-review="sobreposicao">
   <p>Compare os textos e escolha qual áudio deve substituir o trecho. A outra fala sai da seleção.</p>
   ${r.itens.map(x => `<div class="rm-rev">
    <p class="rm-rev-time">${clock(x.inicio_ms)} – ${clock(x.fim_ms)}</p>
    <p>${esc(x.novo)}</p>
    ${player(clipOf(item, r, {...x, audio: x.original_audio}), 'o áudio original', x.fim_ms - x.inicio_ms)}
    <div class="rm-rev-choice">${radio('sobreposicao', x.id, 'Manter esta fala' + (r.sugestao === x.id ? ' · cobre o trecho inteiro' : ''), '')}</div>
   </div>`).join('')}</div>`;
  if (r.tipo === 'pendencia-entrega') return steps(r.tipo, 'Responda todos os trechos e salve uma vez só.',
   r.itens.map(x => `<div class="rm-rev" data-id="${esc(x.id)}"><p class="rm-rev-time">${clock(x.inicio_ms)}</p><p>${esc(x.motivo)}</p>
    <p>${esc(x.original)}</p>${player(clipOf(item, r, x), 'o áudio original', x.fim_ms - x.inicio_ms)}
    ${x.pode_corrigir ? `<label class="f">Texto corrigido<textarea data-review-text rows="4" maxlength="8000">${esc(x.novo)}</textarea></label>
    <label class="f">Speaker<select data-audit-speaker><option value="">Escolher speaker</option>
    ${r.speakers.map(sp => `<option value="${esc(sp)}"${sp === x.speaker ? ' selected' : ''}>Speaker ${esc(sp)}</option>`).join('')}</select></label>` : ''}
    <label class="f">Motivo, se for manter como está<textarea data-review-reason rows="2" maxlength="500" placeholder="Explique por que este trecho pode ficar."></textarea></label>
    <div class="rm-rev-choice">
     ${x.pode_corrigir ? radio('o-' + x.id, 'aplicar', 'Usar texto corrigido', '') : ''}
     ${radio('o-' + x.id, 'manter', 'Manter trecho como está', 'Pede o motivo.')}
    </div></div>`));
  if (r.tipo === 'alerta-roteiro') return steps(r.tipo, 'Responda todos os trechos e salve uma vez só.',
   r.itens.map(x => `<div class="rm-rev" data-id="${esc(x.id)}"><p class="rm-rev-time">${clock(x.inicio_ms)}</p><p>${esc(x.motivo)}</p>
    <p>${esc(x.texto)}</p>${player(clipOf(item, r, x), 'o áudio original', x.fim_ms - x.inicio_ms)}
    <label class="f">Texto corrigido<textarea data-review-text rows="4" maxlength="8000">${esc(x.texto)}</textarea></label>
    <div class="rm-rev-choice">
     ${radio('o-' + x.id, 'manter', 'Manter trecho como está', '')}
     ${radio('o-' + x.id, 'aplicar', 'Usar texto corrigido', 'Edite o texto acima antes de escolher.')}
    </div></div>`));
  // Mesmo cartão da tela manual (nome-produto.js). O produto novo vem da demanda: não é pedido de novo.
  if (r.tipo === 'identificar') return `<div class="rm-vsl-context rm-vsl-name">${window.RMNomeProduto.html(r, {button: false})}</div>`;
  if (r.tipo === 'kits') return `<div class="rm-vsl-context"><p>${esc(r.aviso)}</p>
   <p>Confira a quantidade original de cada kit. Depois você confere as frases com os novos valores.</p>
   ${r.kits.map((k,i) => `<label class="f">Original → ${esc(k.quantidade)} ${k.quantidade === 1 ? 'pote' : 'potes'} · ${esc(r.moeda + k.unitario)} por pote · total ${esc(r.moeda + k.total)}
    <input data-field="kit-${esc(k.quantidade)}" type="number" min="1" max="99" value="${esc(r.originais?.[i] || '')}" placeholder="Quantidade na VSL original"></label>`).join('')}</div>`;
  const samples = (r.speakers || []).filter(x => x.amostra).map(x => `<span class="rm-rev-sample">Speaker ${esc(x.speaker)} ${player(files(item.pasta, x.amostra), 'a amostra do speaker ' + x.speaker, 0, true)}</span>`).join('');
  if (['modo-uso', 'oferta'].includes(r.tipo)) return usageIntro(r) + steps(r.tipo, '',
   r.itens.map(x => `<div class="rm-rev" data-id="${esc(x.id)}">
    <p class="rm-rev-time">${clock(x.inicio_ms)}</p><p>${esc(x.original)}</p>
    ${player(clipOf(item, r, x), 'o áudio original', x.fim_ms - x.inicio_ms)}
    ${x.sugestao_aprendida ? '<p class="small mute">Sugestão de uma adaptação já confirmada para este produto.</p>' : ''}
    ${(x.motivos || []).map(why => `<p class="small warn-text">${esc(why)}</p>`).join('')}
    <label class="f">Texto para gravar<textarea data-review-text rows="3">${esc(x.novo)}</textarea></label>
    ${r.tipo === 'oferta' ? `<div class="rm-rev-choice">
     ${radio('o-' + x.id, 'aplicar', 'Usar texto adaptado', '')}
     ${radio('o-' + x.id, 'manter', 'Manter original', 'Preserva o áudio original deste trecho.')}
    </div>` : `${x.residuos?.length ? '' : '<p class="small mute" data-review-clean>Sem aviso da checagem.</p>'}<div class="rm-rev-why" data-review-why ${x.residuos?.length ? '' : 'hidden'}>
     <p class="small warn-text" data-review-issue>${x.residuos?.length ? 'O app achou: ' + esc(x.residuos.join(' ')) : ''}</p>
     <label class="f">Se o aviso estiver incorreto, justifique a adaptação (10 a 500 caracteres)<textarea data-review-reason rows="2" maxlength="500" placeholder="Ex.: uma goma por dia é a instrução do produto novo."></textarea></label>
    </div>
    <label><input type="checkbox" data-review-confirm> Incluir na confirmação em lote</label>`}
   </div>`));
  if (r.tipo === 'falha-voz') return steps(r.tipo, '',
   r.itens.map(x => `<div class="rm-rev" data-id="${esc(x.id)}">
    <p class="rm-rev-time">${clock(x.inicio_ms)}</p><p>${esc(x.novo)}</p>
    <details class="rm-rev-original"><summary>Ouvir original</summary>
     <p>${esc(x.original)}</p>
     ${player(clipOf(item, r, x), 'o áudio original', x.fim_ms - x.inicio_ms)}
    </details>
    <button type="button" class="btn ghost" data-run="mostrar-original">Mostrar na pasta</button>
    <p class="small warn-text">${esc(x.erro)}</p>
    ${r.tentativas_com_falha ? `<p class="small mute">${r.tentativas_com_falha} tentativa(s) com falha neste trecho.</p>` : ''}
    ${r.falas_mesmo_erro > 1 ? `<p class="small mute">${r.falas_mesmo_erro} falas pendentes receberam HTTP ${esc(r.http)}.</p>` : ''}
    <label class="f">Importar áudio<input type="file" accept="audio/*,.wav,.mp3,.m4a" data-import-speech></label>
    <details><summary>Pular trecho</summary>
     <p>O XML manterá o áudio original neste ponto e incluirá um marcador para corrigir no Premiere.</p>
     <label><input type="checkbox" data-accept-original> Aceito entregar com o áudio original neste trecho</label>
     <button type="button" class="btn ghost" data-run="pular-fala" disabled>Confirmar e continuar</button>
    </details>
    ${r.total_falhas >= 3 ? `<details><summary>Pular ${r.total_falhas} falhas restantes</summary>
     <p>Os ${r.total_falhas} trechos manterão o áudio original e ficarão marcados no Premiere.</p>
     <label><input type="checkbox" data-accept-original> Aceito entregar com essas pendências</label>
     <button type="button" class="btn ghost" data-run="pular-falhas" disabled>Confirmar e avançar</button>
    </details>` : ''}
   </div>`));
  if (r.tipo === 'mencoes') return steps('mencoes', `Ouça cada trecho e diga se a palavra marcada é o produto ${r.produto_antigo ? '<b>' + esc(r.produto_antigo) + '</b>' : 'antigo'}.`,
   r.itens.map(x => `<div class="rm-rev" data-id="${esc(x.id)}" data-ajuda="O app achou uma palavra parecida com o produto antigo neste trecho. Ouça e escolha uma das opções.">
     <div class="rm-rev-top"><span class="rm-rev-time">${clock(x.inicio_ms)}</span></div>
     <p>${marked(x.original, x.mencoes)}</p>
     <p class="rm-rev-new"><span>Se trocar, fica:</span> ${esc(x.novo)}</p>
     ${player(clipOf(item, r, x), 'o trecho de ' + clock(x.inicio_ms), x.fim_ms - x.inicio_ms)}
     <div class="rm-rev-choice" role="radiogroup" aria-label="Trecho de ${clock(x.inicio_ms)}">
      ${radio('m-' + x.id, '1', 'É o produto · trocar', 'A palavra marcada é o produto antigo. O trecho será trocado pelo texto novo.')}
      ${radio('m-' + x.id, '0', 'Não é · manter', 'A palavra marcada não é o produto. O trecho fica como está.')}
     </div></div>`));
  const nextSpeaker = r.novos_disponiveis?.[newSpeakers.length];
  if (r.tipo === 'speakers') return steps('speakers', 'Ouça cada trecho e escolha quem está falando. A fala nova é gerada com a voz dessa pessoa.',
   r.itens.map(x => `<div class="rm-rev" data-id="${esc(x.id)}" data-ajuda="O app não teve certeza de quem fala neste trecho. Ouça e escolha a pessoa.">
     <div class="rm-rev-top"><span class="rm-rev-time">${clock(x.inicio_ms)}</span>${x.sugestao ? `<span class="rm-rev-hint">Sugestão · Speaker ${esc(x.sugestao)}</span>` : '<span class="rm-rev-hint warn" data-ajuda="O app não reconheceu a voz deste trecho. Ouça e compare com as amostras abaixo.">Sem palpite</span>'}</div>
     <p>${esc(x.original)}</p>
     ${x.aviso ? `<p class="small mute">${esc(x.aviso)}</p>` : ''}
     ${player(clipOf(item, r, x), 'o trecho de ' + clock(x.inicio_ms), x.fim_ms - x.inicio_ms)}
     <div class="rm-rev-choice" role="radiogroup" aria-label="Quem fala em ${clock(x.inicio_ms)}">
      ${[...r.speakers.map(sp => sp.speaker), ...newSpeakers].map(sp => radio('s-' + x.id, sp, 'Speaker ' + esc(sp), 'Quem fala neste trecho é o speaker ' + sp + '.')).join('')}
      ${nextSpeaker ? `<button type="button" class="btn ghost" data-run="novo-speaker" data-ajuda="Cria o Speaker ${esc(nextSpeaker)} ao confirmar a revisão.">Nenhum destes · criar Speaker ${esc(nextSpeaker)}</button>` : ''}
     </div>
     ${samples ? `<div class="rm-rev-compare"><span class="rm-rev-compare-t">Compare com a voz de cada speaker</span><div class="rm-rev-samples">${samples}</div></div>` : '<p class="small mute">Ainda não há amostra separada de cada speaker nesta VSL.</p>'}</div>`));
  if (r.tipo === 'precos') return steps('precos', 'O app não ouviu o preço esperado nestas falas. Ouça e diga se está certo.',
   r.itens.map(x => `<div class="rm-rev" data-id="${esc(x.id)}" data-hash="${esc(x.hash)}">
     <div class="rm-rev-top"><span class="rm-rev-time">${clock(x.inicio_ms)}</span></div>
     <p>${esc(x.novo)}</p>
     ${x.ouvido ? `<p class="small mute">O app ouviu: “${esc(x.ouvido)}”</p>` : ''}
     ${player(files(item.pasta, x.audio), 'a fala de preço de ' + clock(x.inicio_ms))}
     <div class="rm-rev-choice" role="radiogroup" aria-label="Fala de ${clock(x.inicio_ms)}">
      ${radio('p-' + x.id, 'ok', 'O preço está certo', 'O áudio fala o preço certo. A fala entra na montagem como está.')}
      ${radio('p-' + x.id, 'gerar', 'Gerar de novo', 'O preço saiu errado ou cortado. O app gera esta fala de novo e confere outra vez.')}
     </div></div>`));
  if (r.tipo === 'audios') return steps('audios', 'A conferência achou algo estranho nestas falas novas. Ouça e escolha uma opção.',
   r.itens.map(x => `<div class="rm-rev" data-id="${esc(x.id)}" data-hash="${esc(x.hash)}">
     <div class="rm-rev-top"><span class="rm-rev-time">${clock(x.inicio_ms)}</span><span class="rm-rev-hint">Voz atual: speaker ${esc(x.speaker)}</span></div>
     <p>${esc(x.novo)}</p>
     ${x.alertas.length ? `<ul class="rm-rev-alerts">${x.alertas.map(a => `<li>${esc(a)}</li>`).join('')}</ul>` : ''}
     ${player(files(item.pasta, x.audio), 'a fala nova de ' + clock(x.inicio_ms))}
     <div class="rm-rev-choice" role="radiogroup" aria-label="Fala de ${clock(x.inicio_ms)}">
      ${radio('a-' + x.id, 'ok', 'Está certo', 'A fala nova está certa. Ela é aprovada e entra na montagem.')}
      ${radio('a-' + x.id, 'gerar', 'Gerar de novo', 'A fala saiu errada. O app gera de novo com a mesma voz e continua.')}
      ${(r.speakers || []).filter(sp => sp.speaker !== x.speaker).map(sp => radio('a-' + x.id, 'sp:' + sp.speaker, 'É o speaker ' + esc(sp.speaker), 'A voz deveria ser do speaker ' + sp.speaker + '. O app gera esta fala de novo com a voz certa.')).join('')}
     </div>
     ${samples ? `<div class="rm-rev-samples" data-ajuda="Amostras de cada pessoa da VSL, para comparar com a fala nova.">${samples}</div>` : ''}</div>`));
  if (r.tipo === 'vozes') {
   setTimeout(() => loadAccountVoices(r.provider || 'elevenlabs'), 0);
   return `<div class="rm-vsl-review" data-review="vozes" data-provider="${esc(r.provider || 'elevenlabs')}">
    <p class="small mute">Ouça a amostra e escolha quem grava as falas novas. Clonar usa a voz do próprio speaker. Não precisa copiar ID.</p>
    ${[...r.speakers].sort((a,b)=>Number(!!a.referencia)-Number(!!b.referencia)).map(x => `<div class="rm-rev" data-speaker="${esc(x.speaker)}">
     <div class="rm-rev-top"><b>Speaker ${esc(x.speaker)}</b>${x.voz_recusada ? `<span class="small mute">Voz recusada: <code>${esc(x.voz_recusada)}</code></span>` : ''}</div>
     ${x.amostra ? player(files(item.pasta, x.amostra), 'a amostra do speaker ' + x.speaker) : ''}
     ${x.aviso ? `<p class="small warn-text">${esc(x.aviso)}</p>` : ''}
     ${x.comparar ? `<p>Comparar com speaker ${esc(x.referencia)}</p>${player(files(item.pasta,x.comparar),'referência '+x.referencia)}` : ''}
     ${x.pendentes ? `<details><summary>Continuar com o áudio original</summary>
      <p>${x.pendentes} fala(s) deste speaker manterão o áudio original e ficarão marcadas no XML para revisão.</p>
      <label><input type="checkbox" data-accept-original> Aceito manter o áudio original nessas falas</label>
      <button type="button" class="btn ghost" data-run="pular-voz-recusada" disabled>Confirmar e continuar</button>
     </details>` : ''}
     <label class="f">Voz<select data-voice="${esc(x.speaker)}" data-ref="${esc(x.referencia || '')}" data-atual="${esc(x.atual || '')}"${x.verificar ? ' data-verificar' : ''}>
      ${x.pendentes ? '<option value="__original">Manter áudio original e marcar no XML</option>' : ''}
      ${!x.clonavel && !x.atual ? '<option value="" selected disabled>Escolha uma voz</option>' : ''}
      ${x.clonavel ? `<option value="CLONAR"${x.atual ? '' : ' selected'}>Clonar a voz do speaker ${esc(x.speaker)}${x.loop15 ? ' · repetir até 15 s' : x.duvida ? ' · amostra curta' : ' (recomendado)'}</option>` : ''}
      ${x.atual ? `<option value="${esc(x.atual)}" selected>${x.verificar ? esc(x.verificar) + ' · já verifiquei no ElevenLabs' : x.referencia ? 'Sugestão · Speaker '+esc(x.referencia) : 'Voz já usada neste speaker'}</option>` : ''}
      ${(x.iguais || []).length ? `<optgroup label="Mesma pessoa de outro speaker">${x.iguais.map(sp => `<option value="MESMA_${esc(sp)}">Mesma voz do speaker ${esc(sp)}${sp === x.referencia ? ' · a mais parecida' : ''}</option>`).join('')}</optgroup>` : ''}
      <optgroup label="Vozes da sua conta" data-voice-list><option disabled>Carregando as vozes da conta…</option></optgroup>
      <option value="__colar">Colar um ID…</option>
     </select></label>
     <input data-voice-paste="${esc(x.speaker)}" autocomplete="off" maxlength="200" placeholder="Cole o Voice ID" hidden aria-label="ID da voz do speaker ${esc(x.speaker)}">
     <label class="rm-auto-check" data-ajuda="Guarda esta voz em Ajustes. Nas próximas VSLs o speaker ${esc(x.speaker)} usa esta voz sem perguntar. Vozes clonadas valem só para esta VSL."><input type="checkbox" data-voice-default="${esc(x.speaker)}"${!x.atual && x.clonavel ? ' disabled' : ''}> Usar nas próximas VSLs</label>
    </div>`).join('')}</div>`;
  }
  return '';
 }

 // Vozes da conta: uma busca por serviço; cada redesenho do painel preenche a lista de novo, sem esperar.
 const accountVoices = {};
 let voicePicks = {};
 async function loadAccountVoices(provider) {
  if (!accountVoices[provider]) {
   accountVoices[provider] = {loading: true};
   try {
    const res = await fetch('/api/esteira/vozes-conta?provider=' + encodeURIComponent(provider));
    const data = await res.json();
    accountVoices[provider] = res.ok ? {voices: data.vozes || []} : {erro: data.erro || 'Não foi possível listar as vozes da conta.'};
   } catch { accountVoices[provider] = {erro: 'Não foi possível listar as vozes da conta.'}; }
   if (accountVoices[provider].erro) setTimeout(() => { if (accountVoices[provider]?.erro) delete accountVoices[provider]; }, 30000);
  }
  fillVoices();
 }
 function fillVoices() {
  for (const group of document.querySelectorAll('[data-review="vozes"] [data-voice-list]')) {
   const select = group.closest('select'), atual = select.dataset.atual;
   const got = accountVoices[group.closest('[data-review="vozes"]').dataset.provider];
   if (!got || got.loading) continue;
   const voices = got.voices || [];
   const known = voices.find(v => v.id === atual);
   if (known) { const saved = select.querySelector(`option[value="${CSS.escape(atual)}"]:not([data-conta])`); if (saved) saved.textContent = known.nome + ('verificar' in select.dataset ? ' · já verifiquei no ElevenLabs' : select.dataset.ref ? ' · sugestão '+select.dataset.ref : ' (já usada neste speaker)'); }
   group.innerHTML = got.erro ? `<option disabled>${esc(got.erro)}</option>` : voices.length
    ? voices.filter(v => v.id !== atual).map(v => `<option value="${esc(v.id)}" data-conta>${esc(v.nome)}${v.tipo === 'clonada' ? ' · sua' : ''}</option>`).join('')
    : '<option disabled>Nenhuma voz na conta</option>';
   syncVoice(select);
  }
 }
 function syncVoice(select) {
  const pick = voicePicks['v-' + select.dataset.voice];
  if (pick && select.querySelector(`option[value="${CSS.escape(pick)}"]`)) select.value = pick;
  const root = select.closest('[data-review="vozes"]');
  const paste = root.querySelector(`[data-voice-paste="${CSS.escape(select.dataset.voice)}"]`);
  if (paste) { paste.hidden = select.value !== '__colar'; if (voicePicks['vp-' + select.dataset.voice]) paste.value = voicePicks['vp-' + select.dataset.voice]; }
  const keep = root.querySelector(`[data-voice-default="${CSS.escape(select.dataset.voice)}"]`);
  if (keep) { keep.disabled = ['CLONAR','__original'].includes(select.value) || select.value.startsWith('MESMA_'); if (keep.disabled) keep.checked = false; }
 }

 // Task do Squad: a previsão sai depois da transcrição, com a quantidade de menções contada pelo app.
 function squadPrevisionHTML(item) {
  if (!item.squad_previsao) return '';
  return `<section class="card rm-vsl-squad" data-squad-previsao data-ajuda="A task continua 'A iniciar' no Squad até a previsão ser enviada. O app já contou as menções na transcrição.">
   <div><b>Envie a previsão ao Squad</b><p class="small mute">A transcrição terminou e as menções já estão contadas. Confira, informe a entrega para revisão e envie. A task passa para Em edição no Squad.</p></div>
   <button class="btn pri" type="button" data-squad-previsao-open>Enviar previsão</button>
  </section>`;
 }

 // Forma do produto novo: respondida uma vez por produto. O app ouve a VSL e decide sozinho se o modo de uso muda.
 function usageQuestionHTML(c) {
  return `<fieldset class="rm-vsl-usage" data-usage-question>
   <legend>${esc(c.rotulo)}</legend>
   <p class="small mute">O app compara com a forma da VSL e adapta as frases de uso sozinho. A resposta fica na ficha: as próximas VSLs deste produto não perguntam.</p>
   <div data-usage-detail>
    <label class="f">Forma do produto novo<select data-usage="forma_destino"><option value="">Escolha</option>${(c.formas || []).map(f => `<option value="${esc(f.valor)}">${esc(f.rotulo)}</option>`).join('')}</select></label>
    <label class="f" data-ajuda="Copie do rótulo ou da ficha do produto. Se não souber, deixe vazio: o app tira a dose antiga e usa uma frase neutra, sem inventar.">Como se usa (opcional)<textarea data-usage="uso_novo" rows="2" maxlength="1000" placeholder="Ex.: Take 10 drops under your tongue every morning."></textarea></label>
   </div>
   <label class="rm-usage-clean"><input type="checkbox" name="rm-usage" value="nao"> Trocar só o nome nesta VSL, sem mexer no modo de uso</label>
  </fieldset>`;
 }

 function readUsageQuestion(container) {
  const box = container.querySelector('[data-usage-question]');
  if (!box) return {};
  if (box.querySelector('[name="rm-usage"]').checked) return {troca_uso: 'nao'};
  const value = key => box.querySelector(`[data-usage="${key}"]`).value.trim();
  if (!value('forma_destino')) { box.querySelector('[data-usage="forma_destino"]').focus(); throw Error('Escolha a forma do produto novo.'); }
  return {troca_uso: 'auto', forma_destino: value('forma_destino'), uso_novo: value('uso_novo')};
 }

 function contextHTML(item, newSpeakers) {
  const a = item.acao || {};
  if (item.revisao) return reviewHTML(item, newSpeakers);
  if (a.tipo === 'dados') return `<div class="rm-vsl-context">${(a.campos || []).map(c => c.tipo === 'modo_uso' ? usageQuestionHTML(c) : `<label class="f" data-ajuda="A task não trouxe este dado e o app não inventa. Digite exatamente como deve aparecer na VSL.">${esc(c.rotulo)}<input data-field="${esc(c.campo)}" value="${esc(item[c.campo] || c.sugestao || '')}" maxlength="400" autocomplete="off"></label>${c.sugestao && !item[c.campo] ? '<p class="small mute">Sugestão tirada da task. Confira e clique em Continuar.</p>' : ''}`).join('')}</div>`;
  if (a.tipo === 'montar-ml') return mlVideos(item) + `<div class="rm-vsl-context rm-ml-cuts">${[['start', 'Trecho de abertura'], ['end', 'Trecho da VSL base']].map(([side, label]) =>
    `<fieldset><legend>${label}</legend>${[['from', 'Início'], ['to', 'Fim']].map(([key, text]) => `<label class="f">${text}<input data-cut-side="${side}" data-cut-time="${key}" value="${esc(item.ml_cortes?.[side]?.[key] || '')}" placeholder="mm:ss"></label>`).join('')}</fieldset>`).join('')}</div>`;
  if (a.tipo === 'takes') return `<div class="rm-vsl-context"><label class="f" data-ajuda="A pasta com os vídeos do produto novo usados para cobrir os trechos trocados. Em Ajustes, a pasta raiz dos takes faz o app achar sozinho nas próximas VSLs.">Pasta dos takes de ${esc(item.produto_novo || 'produto novo')}<input id="rm-vsl-takes" placeholder="Cole ou arraste o caminho da pasta" autocomplete="off"></label></div>`;
  if (a.tipo === 'video') return `<div class="rm-vsl-context"><div class="rm-vsl-drop" id="rm-vsl-drop" data-ajuda="Arraste aqui o arquivo do vídeo original da VSL ou clique para escolher no computador.">Arraste o vídeo da VSL aqui<input type="file" id="rm-vsl-file" accept="video/*" hidden></div><div class="rm-vsl-upload" id="rm-vsl-upload" hidden><div class="bar"><i></i></div><span></span></div></div>`;
  return '';
 }

 // Vídeos da ML: aparecem quando o link não baixou (ou já há arquivo escolhido). Link para baixar + arquivo do computador.
 function mlVideos(item) {
  const rows = item.ml_videos || [];
  if (!rows.length || !(item.status === 'pendencia' || rows.some(v => v.arquivo))) return '';
  return `<div class="rm-vsl-context rm-ml-videos">${rows.map(v => `<div class="rm-ml-video">
   <div class="rm-ml-video-head"><b>${esc(v.rotulo)}</b>${v.link ? `<a href="${esc(v.link)}" target="_blank" rel="noopener">Abrir link para baixar</a>` : ''}</div>
   <div class="rm-vsl-drop rm-ml-drop${v.arquivo ? ' done' : ''}" data-ml-role="${esc(v.papel)}">${v.arquivo ? `✓ ${esc(v.arquivo)} <span class="small">· trocar</span>` : 'Arraste o vídeo aqui ou clique para escolher'}<input type="file" accept="video/*" hidden></div>
   <div class="rm-vsl-upload" hidden><div class="bar"><i></i></div><span></span></div></div>`).join('')}</div>`;
 }

 function deliveryLinks(item) {
  const e = item.entrega || {};
  return [['pacote', 'Entrega completa (XML + SRT)'], ['xml', 'XML para o Premiere'], ['legenda', 'Legenda SRT'], ['json', 'Relatório'], ['video', 'Vídeo legendado']]
   .filter(([k]) => typeof e[k] === 'string' && e[k]).map(([k, l]) => `<a href="${files(item.pasta, e[k])}?dl=1" download>${l}</a>`).join('');
 }

 // Ação principal e secundária a partir do estado do servidor (no máximo duas + "Mais ferramentas").
 function actionsFor(item) {
  const a = item.acao, list = [];
  if (a) {
   if (a.tipo === 'salvar-ml') {
    const output = item.ml_entrega?.[0] || {};
    for (const [key, label] of [['arquivo', 'Salvar vídeo'], ['xml', 'Salvar XML']]) {
     if (output[key]) list.push({label, href: '/media/out/' + encodeURIComponent(output[key]) + '?dl=1', download: true, ghost: !!list.length});
    }
   } else if (a.tipo === 'estudio') list.push({label: a.rotulo || 'Abrir estúdio completo', href: studio(item, a.etapa, a.corrigir_produto), kind: 'estudio'});
   else if (a.tipo === 'baixar-revisao') {
    list.push({label: a.rotulo, href: files(item.pasta, item.entrega.xml) + '?dl=1', download: true});
   } else if (a.tipo === 'baixar') {
    const e = item.entrega || {}, rel = e.xml || e.pacote;
    list.push(rel ? {label: e.xml ? 'Salvar XML' : a.rotulo, href: files(item.pasta, rel) + '?dl=1', download: true, xml: e.xml, kind: 'baixar'} : {label: 'Abrir entrega', href: studio(item, 6), kind: 'estudio'});
   } else if (a.tipo === 'ajustes') list.push({label: a.rotulo, href: '#/ajustes', kind: 'ajustes'});
   else if (a.tipo === 'relatorio-final') list.push(a.arquivo ? {label: a.rotulo, href: files(item.pasta, a.arquivo), kind: 'relatorio-final'} : {label: 'Abrir entrega', href: studio(item, 6), kind: 'estudio'});
   else list.push({label: a.rotulo, run: a.tipo});
  }
  if (item.revisao?.tipo === 'alerta-roteiro')
   list.push({label: 'Manter os restantes', run: 'manter-alertas', ghost: true, help: 'Marca "Manter" só nos trechos sem resposta. Confira antes de salvar.'});
  if (item.revisao?.tipo === 'speakers' && item.revisao.itens.some(x => x.sugestao))
   list.push({label: 'Usar sugestões restantes', run: 'sugerir-speakers', ghost: true, help: 'Preenche só os trechos sem resposta. Confira antes de confirmar.'});
  const s = item.secundaria;
  if (s) list.push(s.tipo === 'estudio'
   ? {label: s.rotulo, href: studio(item, s.etapa, s.corrigir_produto), ghost: true}
   : {label: s.rotulo, run: s.tipo, ghost: true});
  return list.slice(0, 2);
 }

 function estimateHTML(item) {
  const estimate = item.estimativa || {};
  const duration = estimate.duracao_minutos ?? item.duracao_minutos;
  const facts = [item.funil ? [item.funil, 'Funil'] : null,
    item.produto_antigo && item.produto_novo ? [item.produto_antigo + ' → ' + item.produto_novo, 'Produtos'] : null,
    item.modo_uso ? [item.modo_uso, 'Modo de uso'] : null,
    item.precos_conferidos ? [item.precos_conferidos, 'Preços'] : null,
    item.speakers_conferidos ? [item.speakers_conferidos, 'Speakers'] : null,
    item.vozes_conferidas ? [item.vozes_conferidas, 'Vozes'] : null,
    duration ? [duration + ' min', 'Duração da VSL'] : null,
    estimate.falas != null ? [estimate.falas, 'Falas para adaptar'] : null,
    duration && estimate.falas == null && item.status === 'transcrevendo' ? [Math.max(1, Math.ceil(duration * .2)) + '–' + Math.max(2, Math.ceil(duration * .5)) + ' min', 'Transcrição estimada'] : null,
    estimate.mencoes != null && item.tipo_trabalho !== 'otimizacao' ? [estimate.mencoes, 'Trechos com menção'] : null,
    estimate.processamento_min ? [estimate.processamento_min.join('–') + ' min', 'Geração estimada'] : null,
    estimate.revisao_min ? [estimate.revisao_min.join('–') + ' min', 'Revisão estimada'] : null].filter(Boolean);
  return facts.length ? `<dl class="rm-vsl-facts">${facts.map(([value, name]) => `<div><dt>${name}</dt><dd>${esc(value)}</dd></div>`).join('')}</dl>` : '';
 }

 function moreTools(item) {
  const tools = [];
  if (item.pasta) {
   tools.push(['Regerar VSL', 'Duplique o trabalho ou recomece com o vídeo já baixado.', {run: 'regerar-opcoes'}]);
   tools.push(['Estúdio completo de revisão', 'Textos, falas, takes, legendas e entrega, etapa por etapa.', {href: studio(item)}]);
   if (item.automatico && item.status === 'revisao' && item.fase === 'textos' && item.tipo_trabalho !== 'otimizacao')
    tools.push(['Corrigir identificação no estúdio', 'Abrir o editor completo na busca do produto.', {href: studio(item, 3, true)}]);
   tools.push(['Abrir pasta do projeto', 'Mostra os arquivos deste trabalho no computador.', {run: 'abrir-pasta'}]);
  }
  if (item.automatico && ['revisao', 'erro'].includes(item.status) && !item.aguardando_nome) tools.push(['Retomar a automação', 'Continua da etapa em que parou.', {run: 'retomar'}]);
  if (item.tipo === 'demanda' && !item.pasta) tools.push(['Usar outro vídeo', 'Envie ou indique o arquivo da VSL original.', {run: 'video'}]);
  if (item.tipo === 'demanda') tools.push(['Dados da demanda', 'Confira ou corrija o que foi lido da task.', {run: 'dados-demanda'}]);
  if (deliveryLinks(item)) tools.push(['Arquivos da entrega', 'XML, legenda e relatório separados.', {run: 'arquivos'}]);
  tools.push(['Relatar problema', 'Copia um resumo sem chaves nem caminhos (versão, etapa, mensagem e erros) para colar na conversa com o suporte.', {run: 'relatar'}]);
  tools.push([item.arquivada ? 'Voltar para a lista' : 'Arquivar', item.arquivada ? 'Mostra de novo em VSL / Demandas.' : 'Tira da lista principal. Continua no histórico.', {run: 'arquivar'}]);
  return tools;
 }

 routes['/vsl'] = async () => {
  stop();
  const id = new URLSearchParams(location.hash.split('?')[1] || '').get('id') || '';
  const view = $('#view');
  view.innerHTML = `<div class="rm-vsl rm-vsl-detail"><a class="rm-vsl-back" href="#/">← VSL / Demandas</a><div id="rm-vsl-body"><div class="empty">Abrindo a VSL…</div></div></div>`;
  const params = new URLSearchParams(location.hash.split('?')[1] || '');
  let item = null, extra = '', more = false, started = false, lastJSON = '', productCard = null;
  let backFromStudio = params.get('voltou') === '1';
  const picks = {};
  voicePicks = picks;
  let stepAt = 0;
  const newSpeakers = [];

  const draw = () => {
   const body = $('#rm-vsl-body'); if (!body || !item) return;
   const [label] = st(item.status);
   const running = RUNNING.has(item.status);
   const actions = actionsFor(item);
   stopPlayer();
   const keepContext = body.querySelector('.rm-vsl-context');
   const values = keepContext ? Object.fromEntries([...keepContext.querySelectorAll('input[data-field],#rm-vsl-takes')].map(n => [n.dataset.field || n.id, n.value])) : {};
   const nameMarks = window.RMNomeProduto?.snapshot(keepContext);
   const productOld = $('#rm-vsl-product-box');
   const productMarks = window.RMNomeProduto?.snapshot(productOld);
   const productTyped = productOld ? [...productOld.querySelectorAll('input[data-field]')].map(n => [n.dataset.field, n.value]) : [];
   const usage = keepContext?.querySelector('[data-usage-question]') ? {answer: keepContext.querySelector('[name="rm-usage"]:checked')?.value,
    fields: Object.fromEntries([...keepContext.querySelectorAll('[data-usage]')].map(n => [n.dataset.usage, n.value]))} : null;
   body.innerHTML = `
    <header class="rm-vsl-title"><div><h1>${esc(item.titulo || item.demanda || 'VSL')}</h1>
     <p class="rm-vsl-meta">${[item.produto_novo && `Produto novo <b>${esc(item.produto_novo)}</b>`, item.demanda && esc(item.demanda), item.squad && esc(item.squad), item.prazo && 'Prazo ' + esc(item.prazo)].filter(Boolean).map(x => `<span>${x}</span>`).join('')}</p></div>${chipOf(item.status)}</header>
    ${squadPrevisionHTML(item)}
    <section class="card rm-vsl-now" data-status="${esc(item.status)}" data-ajuda="Aqui aparece só o que você precisa fazer nesta VSL. Todo o resto o app faz sozinho.">
     <p class="rm-vsl-ask">${running ? 'O que está acontecendo' : 'O que fazer agora'}</p>
     <h2>${esc(running ? NEXT[item.status] : item.status === 'concluida' ? NEXT.concluida : (item.mensagem || label))}</h2>
     ${running && item.mensagem ? `<p class="rm-vsl-step" role="status">${esc(item.mensagem)}</p>` : ''}
     <div class="rm-vsl-progress big"><div class="bar ${running && !item.progresso ? 'ind' : ''}"><i style="width:${item.progresso || 0}%"></i></div><span>${item.progresso || 0}%</span></div>
     ${item.aviso ? `<p class="rm-vsl-aviso">${esc(item.aviso)}</p>` : ''}
     ${item.retorno_revisao ? `<p class="rm-vsl-aviso" data-ajuda="O que a revisão do Squad pediu nesta VSL. Os comentários completos ficam no Frame.io."><b>A revisão pediu ajustes${item.retorno_revisao.rotulos?.length ? ' · ' + esc(item.retorno_revisao.rotulos.join(', ')) : ''}.</b>${item.retorno_revisao.nota ? ' ' + esc(item.retorno_revisao.nota) : ''}</p>` : ''}
     ${item.entrega?.audios_pulados ? `<p class="warn-text">XML com ${item.entrega.audios_pulados} pendência(s) de áudio marcada(s) no Premiere.</p>` : ''}
     ${estimateHTML(item)}
     ${item.ml_entrega?.[0]?.aviso_pitch || item.ml_entrega?.[0]?.erro_validacao ? `<p class="small warn-text">${esc(item.ml_entrega[0].aviso_pitch || item.ml_entrega[0].erro_validacao)}</p>` : ''}
     ${item.marcacoes?.length ? `<details class="rm-vsl-warnings"><summary>${item.marcacoes.length} trecho(s) marcado(s) para ajuste no Premiere</summary><ul>${item.marcacoes.map(mark => `<li>${clock(mark.inicio_ms)} · ${esc(mark.motivo)}</li>`).join('')}</ul></details>` : ''}
     ${contextHTML(item, newSpeakers)}
     <div class="rm-vsl-actions">${actions.map(x => { const tip = esc(x.help || HELP.action[x.run || x.kind] || ''); return x.href ? `<a class="btn ${x.ghost ? '' : 'pri'}" href="${esc(x.href)}"${x.download ? ' download' : ''}${x.xml ? ` data-studio-xml="${esc(x.xml)}" data-finalizar-no-clique` : ''} data-ajuda="${tip}">${esc(x.label)}</a>` : `<button type="button" class="btn ${x.ghost ? '' : 'pri'}" data-run="${esc(x.run)}" data-ajuda="${tip}">${esc(x.label)}</button>`; }).join('')}
      <button type="button" class="btn ghost" id="rm-vsl-more" aria-expanded="${more}" data-ajuda="Ferramentas extras desta VSL: estúdio completo, pasta do projeto, dados da demanda e arquivos. ">Mais ferramentas</button><span class="rm-vsl-error" id="rm-vsl-error" role="alert"></span></div>
     <div class="rm-vsl-more" id="rm-vsl-more-panel" ${more ? '' : 'hidden'}>${moreTools(item).map(([t, d, o]) => o.href ? `<a href="${esc(o.href)}"><b>${esc(t)}</b><small>${esc(d)}</small></a>` : `<button type="button" data-run="${esc(o.run)}"><b>${esc(t)}</b><small>${esc(d)}</small></button>`).join('')}</div>
     <div id="rm-vsl-extra">${extra}</div>
    </section>
    ${productBox(item, productCard)}
    ${stagesBox(item)}`;
   const box = $('#rm-vsl-stages-box'); if (box) box.ontoggle = () => { state.stagesOpen = box.open; };
   bindProduct(productTyped, productMarks);
   for (const [k, v] of Object.entries(values)) { const n = k === 'rm-vsl-takes' ? $('#rm-vsl-takes') : body.querySelector(`[data-field="${k}"]`); if (n) n.value = v; }
   window.RMNomeProduto?.restore(body, nameMarks);
   const usageBox = body.querySelector('[data-usage-question]');
   if (usageBox) {
    // A tela se redesenha sozinha a cada poucos segundos: a resposta em andamento não pode sumir.
    const sync = () => { usageBox.querySelector('[data-usage-detail]').hidden = usageBox.querySelector('[name="rm-usage"]').checked; };
    if (usage?.answer) usageBox.querySelector(`[name="rm-usage"][value="${usage.answer}"]`).checked = true;
    for (const [k, v] of Object.entries(usage?.fields || {})) { const n = usageBox.querySelector(`[data-usage="${k}"]`); if (n) n.value = v; }
    usageBox.addEventListener('change', sync); sync();
   }
   restorePicks(body);
   fillVoices();
   for (const select of body.querySelectorAll('[data-review="vozes"] select[data-voice]')) syncVoice(select);
   goStep(stepAt);
   bindVideo();
   bindSquadPrevision();
  };

  function bindProduct(typed, marks) {
   const box = $('#rm-vsl-product-box');
   if (!box) return;
   for (const [field, value] of typed) { const n = box.querySelector(`input[data-field="${field}"]`); if (n) n.value = value; }
   window.RMNomeProduto?.restore(box, marks);
   box.ontoggle = () => {
    if (box.open === state.productOpen) return;
    state.productOpen = box.open;
    if (!box.open) return;
    draw();
    api('/api/esteira/produto?id=' + encodeURIComponent(item.id))
     .then(card => { productCard = card; }, e => { productCard = {erro: e.message}; })
     .then(() => { if (state.productOpen) draw(); });
   };
   const button = box.querySelector('[data-name-confirm]');
   if (!button) return;
   button.onclick = async () => {
    const status = box.querySelector('[data-name-status]');
    button.disabled = true;
    try {
     const body = window.RMNomeProduto.read(box);
     if (status) status.textContent = 'Buscando as frases…';
     const r = await post('/api/esteira/produto', {id: item.id, ...body});
     toast(r.otimizacao ? 'É o produto novo: só os preços e kits mudam.' : `Frases buscadas de novo com ${r.produto}: ${r.frases} trecho(s). O app continua sozinho.`);
     productCard = null; state.productOpen = false; lastJSON = '';
     await load();
    } catch (e) { if (status) status.textContent = e.message; button.disabled = false; }
   };
  }

  const checkedTasks = new Set();
  function bindSquadPrevision() {
   const info = item.squad_previsao;
   if (!info || !window.RMSquad) return;
   const done = () => act(item.id, 'previsao-enviada').then(r => { item = r; lastJSON = JSON.stringify(r); draw(); }).catch(() => {});
   // Previsão já enviada por outro caminho (site ou página do Squad): o card some sem pedir de novo.
   if (!checkedTasks.has(info.task_id)) {
    checkedTasks.add(info.task_id);
    window.RMSquad.task(info.task_id).then(t => { if (t && t.status !== 'a_iniciar') done(); }).catch(() => {});
   }
   const button = $('#rm-vsl-body [data-squad-previsao-open]');
   if (button) button.onclick = () => window.RMSquad.previsao(info.task_id, {usageChange: info.troca_uso}, done).catch(e => error(e.message));
  };

  const error = msg => { const n = $('#rm-vsl-error'); if (n) n.textContent = msg || ''; };
  const load = async () => {
   if (!routeIs('/vsl')) return stop();
   try { item = await api('/api/esteira/item?id=' + encodeURIComponent(id)); }
   catch (e) { const body = $('#rm-vsl-body'); if (body && !item) body.innerHTML = `<div class="banner err" role="alert">${esc(e.message)}</div>`; return; }
   // Um clique na demanda já inicia: a tela não pede "começar" para algo que pode começar sozinho.
   if (!started && item.tipo === 'demanda' && item.tipo_trabalho !== 'ml' && item.status === 'nova') { started = true; return run('abrir'); }
   // Voltou do estúdio: o app continua sozinho. Se ainda faltar algo, a mesma pendência volta a aparecer aqui.
   if (backFromStudio) {
    backFromStudio = false;
    history.replaceState(null, '', '#/vsl?id=' + encodeURIComponent(id));
    if (item.automatico && item.status === 'revisao' && item.acao?.tipo === 'retomar' && !item.retomavel && item.acao.rotulo !== 'Continuar') return run('retomar');
   }
   // Sem mudança, não redesenha: não interrompe o áudio que o editor está ouvindo nem o que está digitando.
   const now = JSON.stringify(item);
   if (now !== lastJSON) { lastJSON = now; draw(); }
   schedule();
  };
  const schedule = () => {
   stop(); if (!routeIs('/vsl') || !item) return;
   const wait = RUNNING.has(item.status) ? 2000 : item.status === 'revisao' ? 6000 : 0;
   if (wait) state.timer = setTimeout(load, document.hidden ? Math.max(wait, 10000) : wait);
  };

  async function run(kind, button) {
   error('');
   if (button) button.disabled = true;
   try {
    if (kind === 'video') { $('#rm-vsl-file') ? $('#rm-vsl-file').click() : (item = {...item, acao: {tipo: 'video', rotulo: 'Selecionar vídeo da VSL'}, secundaria: null}, draw(), $('#rm-vsl-file')?.click()); return; }
    if (kind === 'mostrar-original') {
     await post('/api/esteira/original-fala', {id: item.id, trecho: item.revisao.itens[0].id});
     toast('Áudio original selecionado na pasta.');
     return;
    }
    if (kind === 'abrir-pasta') { await post('/api/projetos/abrir-pasta', {pasta: item.pasta}); toast('Pasta aberta no ' + (navigator.platform.startsWith('Win') ? 'Explorador.' : 'Finder.')); return; }
    if (kind === 'relatar') {
     const report = await api('/api/esteira/relato?id=' + encodeURIComponent(item.id));
     let copied = false;
     try { await navigator.clipboard.writeText(report.texto); copied = true; } catch (e) {}
     extra = `<div class="rm-vsl-report"><p class="small">${copied ? 'Copiado. Cole na conversa com o suporte, junto com o que você tentou fazer.' : 'Selecione e copie o texto abaixo para a conversa com o suporte.'} Não leva chaves, e-mails nem caminhos de arquivos.</p><textarea readonly rows="12" aria-label="Relato do problema">${esc(report.texto)}</textarea></div>`;
     draw();
     const area = $('.rm-vsl-report textarea'); if (area && !copied) { area.focus(); area.select(); }
     if (copied) toast('Relato copiado.');
     return;
    }
    if (kind === 'abrir-exportacoes') { await post('/api/projetos/abrir-pasta', {pasta: item.pasta, subpasta: 'exportacoes'}); toast('Exporte o vídeo final nesta pasta. O app confere sozinho.'); return; }
    if (kind === 'arquivos') { extra = extra ? '' : `<div class="rm-vsl-files">${deliveryLinks(item)}</div>`; draw(); return; }
    if (kind === 'dados-demanda') { extra = extra ? '' : demandForm(item); draw(); bindDemandForm(); return; }
    if (kind === 'escolher-pasta') { const folder = await chooseFolder(); if (folder) { const n = $('#rm-vsl-takes'); if (n) n.value = folder; } return; }
    if (kind === 'regerar-opcoes') {
     extra = '<section class="rm-vsl-context"><h3>Regerar VSL</h3><p>As duas opções criam um trabalho separado e preservam a VSL original.</p>' +
      '<button type="button" class="btn" data-run="duplicar-vsl">Duplicar com as edições</button>' +
      '<button type="button" class="btn" data-run="recomecar-vsl">Recomeçar do zero</button></section>';
     draw();
     $('#rm-vsl-extra button')?.focus();
     return;
    }
    if (kind === 'duplicar-vsl' || kind === 'recomecar-vsl') {
     const created = await act(item.id, 'regerar-vsl', {modo: kind === 'duplicar-vsl' ? 'duplicar' : 'recomecar'});
     location.hash = '#/vsl?id=' + encodeURIComponent(created.id);
     return;
    }
    let body = {}, summary = '';
    if (kind === 'xml-revisao') {
     if (!window.confirm('Gerar o XML com as falas prontas? Os trechos sem substituição mantêm o áudio original e ficam marcados para correção no Premiere.')) return;
     body = {aceita_audio_original: true};
    }
    if (kind === 'novo-speaker') {
     const speaker = item.revisao.novos_disponiveis[newSpeakers.length];
     const card = stepCards()[stepAt];
     if (!speaker || !card) return;
     newSpeakers.push(speaker);
     picks['s-' + card.dataset.id] = speaker;
     draw();
     const selected = stepCards()[stepAt].querySelector('input:checked');
     selected?.focus();
     selected?.dispatchEvent(new Event('change', {bubbles: true}));
     return;
    }
    if (kind === 'sugerir-speakers') {
     for (const x of item.revisao.itens) {
      const key = 's-' + x.id;
      if (x.sugestao && !picks[key]) picks[key] = x.sugestao;
     }
     restorePicks(container);
     const missing = stepCards().findIndex(row => !row.querySelector('input:checked'));
     goStep(missing < 0 ? 0 : missing);
     if (missing < 0) toast('Sugestões preenchidas. Confira e clique em Confirmar speakers.');
     else error('Escolha quem fala nos trechos sem sugestão.');
     return;
    }
    if (kind === 'sobreposicao') {
     const choice = container.querySelector('[name="sobreposicao"]:checked');
     if (!choice) throw Error('Escolha a fala que deve ficar.');
     body = {ids: item.revisao.itens.map(x => x.id), manter: choice.value};
    }
    if (kind === 'pendencia-entrega') {
     const cards = stepCards(), missing = cards.findIndex(c => !c.querySelector('input:checked'));
     if (missing >= 0) { goStep(missing); throw Error('Escolha o que fazer com este trecho.'); }
     const answers = cards.map(c => ({pendencia: c.dataset.id, decisao: c.querySelector('input:checked').value === 'manter' ? 'manter' : 'corrigir',
      motivo: c.querySelector('[data-review-reason]').value.trim(), texto: c.querySelector('[data-review-text]')?.value.trim(),
      speaker: c.querySelector('[data-audit-speaker]')?.value}));
     const invalid = answers.findIndex(a => a.decisao === 'manter' ? a.motivo.length < 10 : !a.texto || !a.speaker);
     if (invalid >= 0) { goStep(invalid); throw Error(answers[invalid].decisao === 'manter' ? 'Escreva o motivo para manter este trecho (10 letras ou mais).' : 'Confira o texto e escolha o speaker deste trecho.'); }
     body = {respostas: answers};
    }
    if (kind === 'manter-alertas') {
     for (const card of stepCards()) {
      if (card.querySelector('input:checked')) continue;
      const keep = card.querySelector('input[value="manter"]');
      keep.checked = true; picks[keep.name] = 'manter';
     }
     goStep(stepCards().length - 1);
     toast('Trechos restantes marcados para manter. Clique em Salvar e continuar.');
     return;
    }
    if (kind === 'alerta-roteiro') {
     const cards = stepCards(), missing = cards.findIndex(c => !c.querySelector('input:checked'));
     if (missing >= 0) { goStep(missing); throw Error('Escolha o que fazer com este trecho.'); }
     body = {alertas: cards.map(c => ({alerta: c.dataset.id, decisao: c.querySelector('input:checked').value === 'manter' ? 'manter' : 'editar',
      texto: c.querySelector('[data-review-text]').value.trim()}))};
    }
    if (kind === 'kits') {
     const fields = [...container.querySelectorAll('.rm-vsl-context [data-field]')];
     const invalid = fields.find(n => !n.value.trim() || !n.validity.valid);
     if (invalid) { invalid.focus(); throw Error('Confira o campo indicado.'); }
     body = {originais: fields.map(n => n.value), kits: item.revisao.kits};
    }
    if (kind === 'identificar') {
     body = {...window.RMNomeProduto.read(container), novo: item.revisao?.novo || item.produto_novo || ''};
     summary = 'nome ' + body.nome + (body.grafias.length ? ' e ' + body.grafias.length + ' grafia(s)' : '');
    }
    if (kind === 'dados') {
     const values = Object.fromEntries([...document.querySelectorAll('.rm-vsl-context [data-field]')].map(n => [n.dataset.field, n.value.trim()]));
     if (Object.values(values).some(v => !v)) throw Error('Preencha o campo para continuar.');
     body = {valores: {...values, ...readUsageQuestion(container)}};
    }
    if (kind === 'takes') {
     let folder = $('#rm-vsl-takes')?.value.trim();
     if (!folder) { const chosen = await chooseFolder(); if (chosen === null) throw Error('Cole o caminho completo da pasta dos takes.'); folder = chosen; }
     if (!folder) return;
     body = {pasta: folder};
    }
    if (kind === 'montar-ml') {
     body = {cortes: {start: {}, end: {}}};
     for (const field of container.querySelectorAll('[data-cut-side]')) body.cortes[field.dataset.cutSide][field.dataset.cutTime] = field.value.trim();
    }
    if (kind === 'oferta') {
     const rows = stepCards();
     const undecided = rows.findIndex(row => !row.querySelector('input:checked') ||
      (row.querySelector('input:checked').value === 'aplicar' && !row.querySelector('textarea').value.trim()));
     if (undecided >= 0) { goStep(undecided); throw Error('Escolha se deseja usar a adaptação ou manter o original.'); }
     const keep = rows.filter(row => row.querySelector('input:checked').value === 'manter');
     body = {manter: keep.map(row => row.dataset.id),
      textos: Object.fromEntries(rows.filter(row => !keep.includes(row)).map(row => [row.dataset.id, row.querySelector('textarea').value.trim()]))};
    }
    if (kind === 'salvar-instrucao-uso') {
     const instruction = container.querySelector('[data-usage-new]')?.value.trim();
     if (!instruction) throw Error('Informe a instrução de uso confirmada do produto.');
     body = {uso_novo: instruction};
     kind = 'modo-uso';
    } else if (kind === 'modo-uso') {
     const rows = stepCards();
     const selected = rows.filter((row, index) => index === stepAt || row.querySelector('[data-review-confirm]')?.checked);
     const text = row => row.querySelector('[data-review-text]')?.value.trim() || '';
     const why = row => row.querySelector('[data-review-reason]')?.value.trim() || '';
     const invalid = selected.find(row => !text(row) || (why(row) && why(row).length < 10));
     if (invalid) { goStep(rows.indexOf(invalid)); throw Error('Confira o texto e, se precisar justificar, use pelo menos 10 caracteres.'); }
     body = {confirma_procedimento_editado: true, textos: Object.fromEntries(selected.map(row => [row.dataset.id, text(row)])),
      justificativas: Object.fromEntries(selected.filter(why).map(row => [row.dataset.id, why(row)]))};
    }
    if (kind === 'pular-fala' || kind === 'pular-falhas') {
     const accepted = button?.closest('details')?.querySelector('[data-accept-original]')?.checked === true;
     if (!accepted) throw Error('Confirme que aceita manter o áudio original.');
     body = {trecho: item.revisao.itens[0].id, aceita_audio_original: true, lote: item.revisao.lote};
    }
    if (kind === 'pular-voz-recusada') {
     if (!button?.closest('details')?.querySelector('[data-accept-original]')?.checked) throw Error('Confirme que aceita manter o áudio original.');
     body = {speaker: button.closest('[data-speaker]').dataset.speaker, aceita_audio_original: true};
    }
    if (kind === 'regenerar') body = {trecho: item.revisao?.itens?.[0]?.id};
    if (kind === 'arquivar') body = {valor: !item.arquivada};
    if (['mencoes', 'speakers', 'audios', 'precos'].includes(kind)) {
     // Cada trecho precisa de uma escolha: o primeiro sem resposta aparece na tela.
     const rows = [...document.querySelectorAll(`[data-review="${kind}"] .rm-rev`)];
     const undecided = rows.findIndex(row => !row.querySelector('input:checked'));
     if (undecided >= 0) { goStep(undecided); const card = rows[undecided]; card.classList.remove('rm-flash'); void card.offsetWidth; card.classList.add('rm-flash'); throw Error(`Falta escolher no trecho ${undecided + 1} de ${rows.length}.`); }
     const value = row => row.querySelector('input:checked').value;
     if (kind === 'mencoes') body = {decisoes: Object.fromEntries(rows.map(row => [row.dataset.id, value(row) === '1']))};
     if (kind === 'precos') body = {decisoes: Object.fromEntries(rows.map(row => [row.dataset.id, value(row)])), hashes: Object.fromEntries(rows.map(row => [row.dataset.id, row.dataset.hash]))};
     if (kind === 'speakers') body = {speakers: Object.fromEntries(rows.map(row => [row.dataset.id, value(row)])), novos: newSpeakers};
     const count = v => rows.filter(row => value(row) === v).length;
     summary = kind === 'precos' ? `${count('ok')} confirmada(s), ${rows.length - count('ok')} gerada(s) de novo` : kind === 'mencoes' ? `${count('1')} trocado(s), ${count('0')} mantido(s)` : kind === 'audios' ? `${count('ok')} aprovada(s), ${rows.length - count('ok')} gerada(s) de novo` : '';
     if (kind === 'audios') {
      body = {aprovar: {}, speaker: {}};
      body.gerar = [];
      for (const row of rows) { const v = value(row); if (v === 'ok') body.aprovar[row.dataset.id] = row.dataset.hash; else if (v === 'gerar') body.gerar.push(row.dataset.id); else body.speaker[row.dataset.id] = v.slice(3); }
     }
    }
    if (kind === 'vozes') {
     const vozes = {}, originais = [];
     for (const input of document.querySelectorAll('[data-review="vozes"] [data-voice]')) {
      let v = input.value.trim();
      if (v === '__colar') { const paste = document.querySelector(`[data-voice-paste="${CSS.escape(input.dataset.voice)}"]`); v = paste.value.trim(); if (!v) { paste.focus(); throw Error('Cole o Voice ID do speaker ' + input.dataset.voice + '.'); } }
      if (!v) { input.focus(); throw Error('Escolha a voz de cada speaker.'); }
      if(v==='__original'){ originais.push(input.dataset.voice); continue; }
      vozes[input.dataset.voice] = v;
     }
     const defaults = [...document.querySelectorAll('[data-review="vozes"] [data-voice-default]')];
     if(originais.length && !window.confirm('Manter o áudio original de '+originais.join(', ')+' e marcar esses trechos no XML para revisão?')) return;
     body = {vozes, originais, aceita_audio_original:originais.length>0, padrao: defaults.filter(c => c.checked).map(c => c.dataset.voiceDefault)};
     summary = Object.values(vozes).includes('CLONAR') ? 'as vozes marcadas serão clonadas na geração' : '';
    }
    item = await act(item.id, kind, body);
    lastJSON = JSON.stringify(item);
    if (kind === 'modo-uso' && body.textos) {
     for (const id of Object.keys(body.textos))
      for (const key of ['text-', 'why-', 'confirm-', 'issue-']) delete picks[key + id];
     stepAt = 0;
     toast('Adaptação confirmada.');
    } else if (['pendencia-entrega', 'sobreposicao', 'alerta-roteiro', 'kits', 'identificar', 'mencoes', 'vozes', 'audios', 'speakers', 'modo-uso', 'oferta', 'precos'].includes(kind)) { Object.keys(picks).forEach(k => delete picks[k]); newSpeakers.length = 0; stepAt = 0; toast(summary ? `Revisão salva: ${summary}. O app continuou sozinho.` : 'Revisão salva. O app continuou sozinho.'); }
    if (kind === 'arquivar') { toast(item.arquivada ? 'Arquivada. Fica no histórico de VSL / Demandas.' : 'De volta à lista.'); }
    draw(); schedule();
   } catch (e) {
    if (!item?.etapas) { const body = $('#rm-vsl-body'); if (body) body.innerHTML = `<div class="banner err" role="alert">${esc(e.message)}</div>`; }
    else { error(e.message); if (kind === 'modo-uso') showUsageIssue(e.message); }
   } finally { if (button) button.disabled = false; }
  }

  function demandForm(it) {
   const f = [['produto_novo', 'Produto novo'], ['produto_antigo', 'Produto antigo (vazio: o app identifica)'], ['vsl_url', 'Link da VSL'], ['video_local', 'Arquivo do vídeo'], ['oferta', 'Oferta'], ['modo_uso', 'Modo de uso'], ['prazo', 'Prazo'], ['squad', 'Squad']];
   return `<form class="rm-vsl-form" id="rm-vsl-form">${f.map(([k, l]) => `<label class="f">${l}<input name="${k}" value="${esc(it[k] || '')}" maxlength="400"></label>`).join('')}
    ${it.instrucoes ? `<p class="small"><b>Instruções da task:</b> ${esc(it.instrucoes)}</p>` : ''}<button class="btn" type="submit">Salvar dados</button><span class="small" role="status" id="rm-vsl-form-status"></span></form>`;
  }
  function bindDemandForm() {
   const form = $('#rm-vsl-form'); if (!form) return;
   form.onsubmit = async e => {
    e.preventDefault();
    const values = Object.fromEntries(new FormData(form));
    try { await act(item.id, 'dados', {valores: values}).then(r => { item = r; }); extra = ''; draw(); schedule(); toast('Dados da demanda salvos.'); }
    catch (err) { $('#rm-vsl-form-status').textContent = err.message; }
   };
  }

  function bindVideo() {
   for (const zone of view.querySelectorAll('[data-ml-role]')) {
    const file = zone.querySelector('input');
    zone.onclick = e => { if (e.target !== file) file.click(); };
    zone.ondragover = e => { e.preventDefault(); zone.classList.add('over'); };
    zone.ondragleave = () => zone.classList.remove('over');
    zone.ondrop = e => { e.preventDefault(); zone.classList.remove('over'); const f = e.dataTransfer.files[0]; if (f) send(f, zone); };
    file.onchange = () => file.files[0] && send(file.files[0], zone);
   }
   const input = $('#rm-vsl-file'), drop = $('#rm-vsl-drop');
   if (!input || !drop) return;
   drop.onclick = () => input.click();
   drop.ondragover = e => { e.preventDefault(); drop.classList.add('over'); };
   drop.ondragleave = () => drop.classList.remove('over');
   drop.ondrop = e => { e.preventDefault(); drop.classList.remove('over'); const f = e.dataTransfer.files[0]; if (f) send(f); };
   input.onchange = () => input.files[0] && send(input.files[0]);
  }
  function send(file, zone) {
   if (!/video|quicktime|mp4|mov|m4v|webm|mkv/i.test(file.type + file.name)) return error('Envie o vídeo da VSL.');
   const box = zone ? zone.parentElement.querySelector('.rm-vsl-upload') : $('#rm-vsl-upload'), bar = box?.querySelector('i'), label = box?.querySelector('span');
   if (box) box.hidden = false;
   const x = new XMLHttpRequest();
   x.open('POST', zone ? '/api/esteira/ml-video?id=' + encodeURIComponent(item.id) + '&papel=' + encodeURIComponent(zone.dataset.mlRole)
    : '/api/esteira/video?id=' + encodeURIComponent(item.id));
   x.setRequestHeader('X-Filename', encodeURIComponent(file.name));
   x.upload.onprogress = e => { if (e.lengthComputable && bar) { const p = Math.round(e.loaded / e.total * 100); bar.style.width = p + '%'; label.textContent = 'Enviando ' + p + '%'; } };
   x.onload = () => { let d = {}; try { d = JSON.parse(x.responseText); } catch (e) { } if (x.status === 200) { item = d; draw(); schedule(); } else { if (box) box.hidden = true; error(d.erro || 'Não foi possível enviar o vídeo.'); } };
   x.onerror = () => { if (box) box.hidden = true; error('O app local não respondeu.'); };
   x.send(file);
  }

  // O ouvinte fica no contêiner desta visita (recriado a cada abertura), não no #view compartilhado.
  const container = view.querySelector('.rm-vsl-detail');
  container.addEventListener('change', e => {
   const n = e.target;
   if (n.matches('[data-accept-original]')) {
    n.closest('details').querySelector('button[data-run]').disabled = !n.checked;
    return;
   }
   if (n.matches('[data-import-speech]') && n.files[0]) { importSpeech(n.closest('.rm-rev').dataset.id, n.files[0]); return; }
   if (n.matches('[data-confirm-clean]')) {
    stepCards().filter(card => card.querySelector('[data-review-clean]')).forEach(card => {
     const box = card.querySelector('[data-review-confirm]'); box.checked = n.checked; picks['confirm-' + card.dataset.id] = n.checked;
    });
    markSteps();
    const open = stepCards().findIndex(card => !card.querySelector('[data-review-confirm]')?.checked);
    if (open >= 0) goStep(open);
    return;
   }
   if (n.matches('[data-review-confirm]')) {
    picks['confirm-' + n.closest('.rm-rev').dataset.id] = n.checked;
    markSteps();
    if (n.checked && stepAt + 1 < stepCards().length) goStep(stepAt + 1);
    return;
   }
   if (n.matches('.rm-steps .rm-rev input[type=radio]')) {
    picks[n.name] = n.value;
    markSteps();
    // Escolheu: vai sozinho para o próximo trecho sem resposta (o editor pode voltar com Anterior).
    const cards = stepCards();
    const next = cards.findIndex((c, i) => i > stepAt && !c.querySelector('input:checked'));
    const any = next >= 0 ? next : cards.findIndex(c => !c.querySelector('input:checked'));
    error('');
    if (any >= 0 && any !== stepAt) setTimeout(() => goStep(any), 450);
    else if (any < 0) setTimeout(() => container.querySelector('.rm-vsl-actions .btn.pri')?.focus(), 300);
   }
   else if (n.matches('[data-audio-ok],[data-voice-default]')) picks[(n.dataset.voiceDefault ? 'vd-' + n.dataset.voiceDefault : 'ok-' + n.closest('.rm-rev').dataset.id)] = n.checked;
  });
  container.addEventListener('input', event => {
   const n = event.target;
   if (n.matches('[data-voice]')) {
    picks['v-' + n.dataset.voice] = n.value;
    syncVoice(n);
    if (n.value === '__colar') container.querySelector(`[data-voice-paste="${CSS.escape(n.dataset.voice)}"]`)?.focus();
   }
   if (n.matches('[data-voice-paste]')) picks['vp-' + n.dataset.voicePaste] = n.value;
   if (n.matches('[data-review-reason]')) picks['why-' + n.closest('.rm-rev').dataset.id] = n.value;
   if (n.matches('[data-usage-new]')) picks['usage-new'] = n.value;
   if (n.matches('[data-review-text]')) {
    const row = n.closest('.rm-rev');
    picks['text-' + row.dataset.id] = n.value;
    const confirmation = row.querySelector('[data-review-confirm], input[value="aplicar"]');
    if (confirmation.checked && confirmation.type === 'radio') delete picks[confirmation.name];
    confirmation.checked = false;
    picks['confirm-' + row.dataset.id] = false;
    delete picks['issue-' + row.dataset.id];
    const warning = row.querySelector('[data-review-issue]');
    if (warning) warning.textContent = 'O texto editado será conferido ao confirmar.';
    markSteps();
   }
  });

  container.addEventListener('dragover', event => { if (event.target.id === 'rm-vsl-takes') event.preventDefault(); });
  container.addEventListener('drop', event => {
   if (event.target.id !== 'rm-vsl-takes') return;
   event.preventDefault();
   const file = event.dataTransfer.files[0];
   const path = file ? (bridge()?.path_for_file?.(file) || file.path) : '';
   if (path) { event.target.value = path; run('takes'); }
   else error('Use Escolher takes ou cole o caminho completo.');
  });

  async function importSpeech(id, file) {
   error('');
   const input = container.querySelector('[data-import-speech]');
   if (input) input.disabled = true;
   try {
    const response = await fetch('/fatiador/trocas/audio-upload', {method: 'POST', body: file,
      headers: {'X-Folder': encodeURIComponent(item.pasta), 'X-Row': id, 'X-Filename': encodeURIComponent(file.name)}});
    const job = await response.json();
    if (!response.ok) throw Error(job.erro || 'Falha ao importar o áudio.');
    while (container.isConnected) {
     const status = await api('/api/ml/job/' + encodeURIComponent(job.id));
     if (status.status === 'concluido') {
      if (!status.result?.fit) throw Error('O áudio excede a janela. Ajuste a duração em Mais ferramentas → Estúdio completo.');
      toast('Áudio importado e salvo.');
      await run('retomar');
      return;
     }
     if (['erro', 'cancelado'].includes(status.status)) throw Error(status.error || 'Importação interrompida.');
     await new Promise(resolve => setTimeout(resolve, 700));
    }
   } catch (failure) { error(failure.message); }
   finally { if (input?.isConnected) { input.disabled = false; input.value = ''; } }
  }
  // "Trecho N de M: ..." do servidor: abre o trecho e mostra o campo de justificativa nele.
  function showUsageIssue(message) {
   const found = /^Trecho (\d+) de \d+: ([\s\S]*)$/.exec(message || '');
   const card = found && stepCards()[Number(found[1]) - 1];
   if (!card) return;
   picks['issue-' + card.dataset.id] = found[2];
   revealWhy(card, found[2]);
   goStep(Number(found[1]) - 1);
   card.querySelector('[data-review-reason]')?.focus();
  }
  function revealWhy(card, text) {
   const box = card?.querySelector('[data-review-why]');
   if (!box) return;
   box.hidden = false;
   box.querySelector('[data-review-issue]').textContent = text;
  }
  function restorePicks(root) {
   for (const [k, v] of Object.entries(picks)) {
    if (/^[msaop]-/.test(k)) { const r = root.querySelector(`input[name="${CSS.escape(k)}"][value="${CSS.escape(v)}"]`); if (r) r.checked = true; }
    else if (k.startsWith('text-') || k.startsWith('confirm-')) {
     const row = root.querySelector(`.rm-rev[data-id="${CSS.escape(k.slice(k.indexOf('-') + 1))}"]`);
     const input = row?.querySelector(k.startsWith('text-') ? '[data-review-text]' : '[data-review-confirm]');
     if (input) { if (input.type === 'checkbox') input.checked = v; else input.value = v; }
    }
    else if (k.startsWith('vp-')) { continue; }
    else if (k.startsWith('why-') || k.startsWith('issue-')) {
     const row = root.querySelector(`.rm-rev[data-id="${CSS.escape(k.slice(k.indexOf('-') + 1))}"]`);
     if (k.startsWith('issue-')) revealWhy(row, v);
     else { const n = row?.querySelector('[data-review-reason]'); if (n) n.value = v; }
    }
    else if (k === 'usage-new') { const n = root.querySelector('[data-usage-new]'); if (n) n.value = v; }
    else if (k.startsWith('v-')) { const n = root.querySelector(`[data-voice="${CSS.escape(k.slice(2))}"]`); if (n) n.value = v; }
    else if (k.startsWith('vd-')) { const n = root.querySelector(`[data-voice-default="${CSS.escape(k.slice(3))}"]`); if (n) n.checked = v; }
    else if (k.startsWith('ok-')) { const n = root.querySelector(`.rm-rev[data-id="${CSS.escape(k.slice(3))}"] [data-audio-ok]`); if (n) n.checked = v; }
   }
  }
  // Passo a passo da revisão: um trecho visível por vez.
  const stepCards = () => [...container.querySelectorAll('.rm-steps .rm-rev')];
  function markSteps() {
   const cards = stepCards();
   const dots = container.querySelectorAll('.rm-step-dots i');
   cards.forEach((c, i) => { if (dots[i]) { dots[i].classList.toggle('on', i === stepAt); dots[i].classList.toggle('ok', !!c.querySelector('input:checked')); } });
   const count = container.querySelector('.rm-step-count');
   if (count) count.innerHTML = `Trecho <b>${stepAt + 1}</b> de ${cards.length} · ${cards.filter(c => c.querySelector('input:checked')).length} respondido(s)`;
  }
  function goStep(index) {
   const cards = stepCards();
   if (!cards.length) return;
   const previous = cards[stepAt];
   stepAt = Math.max(0, Math.min(cards.length - 1, index));
   if (previous !== cards[stepAt]) stopPlayer();
   cards.forEach((c, i) => { c.hidden = i !== stepAt; });
   cards[stepAt].querySelectorAll('.rm-play').forEach(drawPeaks);
   const prev = container.querySelector('[data-step="-1"]'), next = container.querySelector('[data-step="1"]');
   if (prev) prev.disabled = stepAt === 0;
   if (next) next.disabled = stepAt === cards.length - 1;
   markSteps();
  }
  container.addEventListener('keydown', e => {
   if (!stepCards().length || e.target.matches('input[type=text],input:not([type]),textarea,select') || e.altKey || e.ctrlKey || e.metaKey) return;
   if (e.key === 'ArrowRight' && !e.target.matches('input[type=radio]')) { e.preventDefault(); goStep(stepAt + 1); }
   if (e.key === 'ArrowLeft' && !e.target.matches('input[type=radio]')) { e.preventDefault(); goStep(stepAt - 1); }
  });
  container.addEventListener('click', e => {
   const step = e.target.closest('[data-step]');
   if (step) { goStep(stepAt + Number(step.dataset.step)); return; }
   const play = e.target.closest('.rm-play-btn');
   if (play) { togglePlayer(play.closest('.rm-play')); return; }
   const b = e.target.closest('[data-run]');
   if (b) { e.preventDefault(); run(b.dataset.run, b); return; }
   if (e.target.closest('#rm-vsl-more')) {
    more = !more;
    $('#rm-vsl-more-panel').hidden = !more;
    $('#rm-vsl-more').setAttribute('aria-expanded', String(more));
   }
  });
  await load();
 };

 /* ---------------------------------------------------------------- Ajustes → Automação */
 const previousSettings = routes['/ajustes'];
 routes['/ajustes'] = async (...args) => {
  const result = await previousSettings(...args);
  const view = $('#view');
  if (!routeIs('/ajustes')) return result;
  let prefs;
  try { prefs = await api('/api/esteira/ajustes'); } catch (e) { return result; }
  const voices = Object.entries(prefs.vozes || {}).map(([k, v]) => k + '=' + v).join('\n');
  const section = document.createElement('section');
  section.className = 'card rm-auto-settings';
  const folder = (name, title, tip, ph) => `<label class="f rm-auto-folder" data-ajuda="${esc(tip)}"><span>${title}</span><span class="rm-auto-pick"><input name="${name}" value="${esc(prefs[name])}" placeholder="${esc(ph)}"><button type="button" class="btn sm" data-pick="${name}">Escolher…</button></span></label>`;
  const toggle = (name, title, tip, desc) => `<label class="rm-auto-toggle" data-ajuda="${esc(tip)}"><input type="checkbox" role="switch" name="${name}" ${prefs[name] ? 'checked' : ''}><span class="rm-auto-switch" aria-hidden="true"></span><span><b>${title}</b><small>${desc}</small></span></label>`;
  const voiceRow = (k = '', v = '') => `<div class="rm-voice-row"><input class="rm-voice-k" value="${esc(k)}" placeholder="A" aria-label="Speaker" maxlength="3"><input class="rm-voice-v" value="${esc(v)}" placeholder="ID da voz" aria-label="ID da voz"><button type="button" class="btn sm ghost" data-voice-del aria-label="Remover speaker">✕</button></div>`;
  const voiceRows = Object.entries(prefs.vozes || {});
  section.innerHTML = `<h2>Automação e demandas</h2>
   <p class="small mute">Defina uma vez. Cada demanda usa estes padrões sem perguntar de novo.</p>
   <fieldset class="rm-auto-block"><legend>Pastas</legend>
    <div class="rm-auto-grid">
     ${folder('pasta_demandas', 'Demandas do squad', 'A pasta onde o squad salva as tasks (.txt, .md ou .json). Toda task nova que aparecer nela começa sozinha.', 'Pasta com as tasks (.txt, .md ou .json)')}
     ${folder('pasta_vsls', 'VSLs originais', 'Se a task não tiver link, o app procura aqui um vídeo com o código ou o título da demanda no nome.', 'Onde ficam os vídeos originais')}
     ${folder('pasta_takes', 'Takes por produto', 'Uma subpasta por produto, com o nome do produto. O app escolhe sozinho a pasta do produto novo de cada VSL.', 'Uma subpasta com o nome de cada produto')}
     <label class="f" data-ajuda="Opcional. Um endereço que devolve a lista de demandas em JSON. Funciona como a pasta do squad."><span>Endereço das demandas <em class="mute">(opcional)</em></span><input name="feed_url" value="${esc(prefs.feed_url)}" placeholder="https://… (lista em JSON)"></label>
    </div>
   </fieldset>
   <details class="rm-auto-block rm-auto-more"><summary>Idioma e limites de transcrição</summary>
    <div class="rm-auto-grid">
     <label class="f" data-ajuda="O idioma falado nas VSLs. Em Detectar, o app descobre sozinho."><span>Idioma</span><select name="idioma">${[['auto', 'Detectar'], ['en', 'Inglês'], ['pt', 'Português'], ['es', 'Espanhol'], ['fr', 'Francês'], ['de', 'Alemão'], ['it', 'Italiano']].map(([v, l]) => `<option value="${v}" ${prefs.idioma === v ? 'selected' : ''}>${l}</option>`).join('')}</select></label>
     <label class="f" data-ajuda="O total de minutos que a esteira pode transcrever por mês. Passou disso, a VSL para e avisa."><span>Limite por mês</span><span class="rm-auto-unit"><input name="limite_minutos_mes" type="number" min="0" step="1" value="${prefs.limite_minutos_mes}"><i>min</i></span><small class="mute">0 = sem limite</small></label>
     <label class="f" data-ajuda="A duração máxima de uma VSL para transcrever sem perguntar."><span>Limite por vídeo</span><span class="rm-auto-unit"><input name="limite_minutos_video" type="number" min="0" step="1" value="${prefs.limite_minutos_video}"><i>min</i></span><small class="mute">0 = sem limite</small></label>
    </div>
    <p class="rm-auto-usage"><b>${Math.round(prefs.consumo_mes || 0)} min</b> transcritos pela esteira neste mês${prefs.limite_minutos_mes ? ` de ${prefs.limite_minutos_mes}` : ''}.</p>
   </details>
   <fieldset class="rm-auto-block"><legend>Vozes padrão</legend>
    <p class="small mute">Uma voz para cada speaker. Com isso o app gera as falas sem perguntar. O serviço de voz e as chaves ficam em Integrações.</p>
    <div class="rm-voice-list">${(voiceRows.length ? voiceRows : [['A', '']]).map(([k, v]) => voiceRow(k, v)).join('')}</div>
    <button type="button" class="btn sm ghost" data-voice-add>+ Adicionar speaker</button>
    <input type="hidden" name="vozes" value="${esc(voices)}">
   </fieldset>
   <fieldset class="rm-auto-block"><legend>Ao receber uma demanda</legend>
    ${toggle('iniciar_automaticamente', 'Começar sozinho', 'Ligado: a demanda que chega já baixa a VSL e começa. Desligado: espera você abrir e pedir.', 'Baixa a VSL e começa assim que a demanda for aberta.')}
    ${toggle('preparar_ao_chegar', 'Preparar sozinho quando a task chega do Squad', 'Ligado: a task nova de ripagem ou otimização atribuída a você já baixa a VSL, transcreve e prepara as falas e a leitura do vídeo, com a tela inicial aberta. As vozes gastam créditos e esperam o seu clique. A transcrição respeita os limites acima. Desligado: espera você clicar em Iniciar edição.', 'Transcreve e prepara as falas sozinho. As vozes esperam você.')}
    ${toggle('autoriza_consumo', 'Transcrever e gerar vozes sem pedir', 'Ligado: o app transcreve e gera as vozes sem pedir autorização em cada VSL, respeitando os limites acima. Desligado: o vídeo já baixa, mas a transcrição espera você autorizar.', 'Usa AssemblyAI e o serviço de voz em todas as demandas, dentro dos limites.')}
    ${toggle('confirmar_precos', 'Confirmar preços que batem com a task', 'Ligado: a fala em que cada preço da VSL virou o preço do mesmo kit na task segue sozinha. Kit que a VSL não cita, desconto e valor sem relação com a task continuam pedindo a sua conferência. Desligado: você confere todas as falas de preço. Vale para as VSLs iniciadas depois.', 'Só pergunta quando algum preço não bater.')}
    ${toggle('escolher_vozes', 'Escolher a voz de cada speaker', 'Ligado: o app clona a voz de cada pessoa a partir da própria VSL e usa a mesma voz nos speakers que são a mesma pessoa. Amostra curta demais ou voz recusada continua pedindo a sua escolha, com o motivo. Deixe ligado só se a equipe tem autorização para clonar as vozes das VSLs. Desligado: você escolhe a voz de cada speaker.', 'Clona as vozes da VSL e só pergunta na dúvida.')}
    ${toggle('renderizar_video', 'Renderizar vídeo com legendas', 'Além do XML, gera um vídeo pronto com as legendas. Demora mais.', 'Além do XML. Demora mais.')}
   </fieldset>
   <div class="row rm-auto-save"><button class="btn pri" type="button" id="rm-auto-save">Salvar automação</button><span class="small" role="status" id="rm-auto-status"></span></div>`;
  const syncVoices = () => { section.querySelector('[name=vozes]').value = [...section.querySelectorAll('.rm-voice-row')].map(r => [r.querySelector('.rm-voice-k').value.trim(), r.querySelector('.rm-voice-v').value.trim()]).filter(([k, v]) => k && v).map(([k, v]) => k + '=' + v).join('\n'); };
  section.addEventListener('input', e => { if (e.target.closest('.rm-voice-row')) syncVoices(); });
  section.addEventListener('click', async e => {
   if (e.target.closest('[data-voice-add]')) { const list = section.querySelector('.rm-voice-list'); const next = String.fromCharCode(65 + list.children.length); list.insertAdjacentHTML('beforeend', voiceRow(next, '')); list.lastElementChild.querySelector('.rm-voice-v').focus(); return; }
   const del = e.target.closest('[data-voice-del]'); if (del) { del.closest('.rm-voice-row').remove(); syncVoices(); return; }
   const pick = e.target.closest('[data-pick]');
   if (pick) { try { const dir = await chooseFolder(); if (dir === null) { $('#rm-auto-status').textContent = 'Cole o caminho da pasta no campo.'; return; } if (dir) section.querySelector(`[name=${pick.dataset.pick}]`).value = dir; } catch (err) { $('#rm-auto-status').textContent = err.message; } }
  });
  const links = document.createElement('section');
  links.className = 'card rm-auto-links';
  links.innerHTML = `<h2>Experiência e equipe</h2><p class="small mute">Estimativa de tempo, guia de uso, ferramentas fora da esteira e, para administradores, a gestão da equipe.</p><div class="row"><a class="btn" href="#/studio">Experiência Studio</a><a class="btn" href="#/ferramentas" data-ajuda="Transcrição, áudio, takes, legendas e XML fora de uma demanda.">Ferramentas avulsas</a><a class="btn" href="#/equipe" id="rm-auto-team" hidden>Equipe</a></div><label class="row small"><input type="checkbox" id="rm-tools-side"> Mostrar Ferramentas avulsas na barra lateral</label>`;
  const head = view.querySelector(':scope > .page-h');
  (head || view.firstElementChild)?.after(section);
  view.append(links);
  api('/api/esteira/qualidade').then(q => {
   if (!q?.vsls || !routeIs('/ajustes')) return;
   const card = document.createElement('section');
   card.className = 'card rm-quality';
   card.innerHTML = `<h2>Qualidade das entregas</h2><p class="small mute">Medido sozinho nas VSLs feitas pela esteira neste computador.</p>
    <dl class="rm-vsl-facts"><div><dt>VSLs</dt><dd>${q.vsls}</dd></div><div><dt>Alterações da revisão por VSL</dt><dd>${q.alteracoes_por_vsl}</dd></div><div><dt>Decisões por VSL</dt><dd>${q.decisoes_por_vsl}</dd></div><div><dt>Entregues sem parada</dt><dd>${q.sem_parada_pct}%</dd></div></dl>
    ${q.motivos?.length ? `<p class="small">Motivos de retorno mais comuns: ${q.motivos.map(m => `${esc(m.rotulo)} (${m.vezes})`).join(', ')}.</p>` : ''}`;
   view.append(card);
  }).catch(() => {});
  const side = links.querySelector('#rm-tools-side');
  try { side.checked = localStorage.getItem('rm.ferramentas') === '1'; } catch (e) { }
  side.onchange = () => { try { localStorage.setItem('rm.ferramentas', side.checked ? '1' : '0'); } catch (e) { } window.dispatchEvent(new Event('rm-ferramentas')); };
  fetch('/api/equipe/sessao').then(r => r.ok ? r.json() : {}).then(d => { if (d?.perfil?.funcao === 'administrador') $('#rm-auto-team').hidden = false; }).catch(() => {});
  $('#rm-auto-save', section).onclick = async e => {
   const data = {};
   syncVoices();
   section.querySelectorAll('[name]').forEach(n => { data[n.name] = n.type === 'checkbox' ? n.checked : n.type === 'number' ? Number(n.value || 0) : n.value.trim(); });
   e.target.disabled = true;
   try { await post('/api/esteira/ajustes', data); $('#rm-auto-status').textContent = 'Automação salva.'; }
   catch (err) { $('#rm-auto-status').textContent = err.message; }
   finally { e.target.disabled = false; }
  };
  return result;
 };
})();
