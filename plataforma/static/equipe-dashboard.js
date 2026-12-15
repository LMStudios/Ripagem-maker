/* Dashboard do administrador (aba "Dashboard" em /#/equipe).
   compute() é pura: recebe os relatórios e devolve tudo o que a tela mostra (testável no node).
   render() só desenha com textContent: nomes de produto vêm dos editores e são texto não confiável. */
(() => {
  const DAY = 86400000;
  const PERIODS = [7, 30, 90];
  const FEATURES = [
    ['automatico', 'Modo automático', 'Automático'],
    ['clonagem', 'Clonagem de voz', 'Clonagem'],
    ['gemini_forma', 'Gemini na forma do produto', 'Gemini forma'],
    ['gemini_uso', 'Varredura Gemini do modo de uso', 'Gemini uso'],
    ['troca_forma', 'Troca de forma do produto', 'Troca de forma'],
  ];
  const STEPS = [
    ['transcricao', 'Transcrição'], ['voz', 'Falas e voz'], ['busca_visual', 'Busca visual'],
    ['takes', 'Takes'], ['exportacao', 'Exportação'],
  ];
  const FEEDBACK = {
    transcricao: 'Transcrição', voz: 'Falas e voz', busca_visual: 'Busca visual', takes: 'Takes',
    exportacao: 'Exportação', legenda: 'Legenda', outro: 'Outro',
  };
  const NO_PRODUCT = 'Sem produto informado';
  const MIN_SAMPLE = 3;
  const TOP_PRODUCTS = 6;

  const num = (value) => (typeof value === 'number' && Number.isFinite(value) ? value : null);
  const text = (value) => (typeof value === 'string' && value.trim() ? value.trim() : '');
  const parse = (value) => {
    if (!value) return null;
    const ms = Date.parse(value);
    return Number.isFinite(ms) ? ms : null;
  };
  const sum = (list, pick) => list.reduce((total, item) => total + (pick(item) || 0), 0);
  const avg = (list) => (list.length ? list.reduce((a, b) => a + b, 0) / list.length : null);

  function projectDate(report) {
    return parse(report.iniciado_em) ?? parse(report.criado_em) ?? parse(report.atualizado_em);
  }
  function delivered(report) {
    return report.etapa === 'entregue' || !!parse(report.entregue_em) || num(report.tempo_ripagem_ms) !== null;
  }
  function productKey(report) {
    return text(report.produto_novo) || text(report.produto_original) || NO_PRODUCT;
  }
  function measured(report) {
    return delivered(report) && report.medicao_completa === true && num(report.tempo_ripagem_ms) !== null;
  }
  function hasPending(report) {
    return report.xml_revisao === true || (num(report.pendencias_visuais) || 0) > 0;
  }
  function uses(report, key) {
    return !!report.recursos && typeof report.recursos === 'object' && report.recursos[key] === 1;
  }
  function reworkRatio(list) {
    const timed = list.filter((r) => (num(r.tempo_ripagem_ms) || 0) > 0);
    const total = sum(timed, (r) => num(r.tempo_ripagem_ms));
    return total > 0 ? sum(timed, (r) => num(r.retrabalho_ms)) / total : null;
  }
  function versionParts(value) {
    const match = /^(\d{1,4})\.(\d{1,4})\.(\d{1,4})$/.exec(text(value));
    return match ? match.slice(1).map(Number) : null;
  }
  function compareVersions(a, b) {
    const x = versionParts(a), y = versionParts(b);
    if (!x || !y) return x ? 1 : y ? -1 : 0;
    for (let i = 0; i < 3; i++) if (x[i] !== y[i]) return x[i] - y[i];
    return 0;
  }
  function localDay(value, endOfDay) {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || '');
    if (!match) return null;
    const date = new Date(+match[1], +match[2] - 1, +match[3]);
    if (endOfDay) date.setHours(23, 59, 59, 999);
    return date.getTime();
  }
  function shortDate(ms) {
    const d = new Date(ms);
    return String(d.getDate()).padStart(2, '0') + '/' + String(d.getMonth() + 1).padStart(2, '0');
  }
  function fullDate(ms) {
    return shortDate(ms) + '/' + new Date(ms).getFullYear();
  }

  function range(filters, now) {
    if (filters.periodo === 'personalizado') {
      const start = localDay(filters.de, false), end = localDay(filters.ate, true);
      if (start !== null && end !== null && end >= start) {
        const length = end - start + 1;
        return {inicio: start, fim: end, anteriorInicio: start - length, anteriorFim: start - 1,
          dias: Math.round(length / DAY), personalizado: true};
      }
    }
    const days = PERIODS.includes(Number(filters.periodo)) ? Number(filters.periodo) : 30;
    const start = now - days * DAY;
    return {inicio: start, fim: now, anteriorInicio: start - days * DAY, anteriorFim: start - 1, dias: days, personalizado: false};
  }

  function swapLabel(rows, key) {
    if (key === NO_PRODUCT) return '';
    const counts = new Map();
    for (const row of rows) {
      const original = text(row.produto_original), novo = text(row.produto_novo);
      if (novo && original && original !== novo) counts.set(original, (counts.get(original) || 0) + 1);
    }
    let best = '', most = 0;
    for (const [name, count] of counts) if (count > most || (count === most && name < best)) { best = name; most = count; }
    return best ? best + ' → ' + key : '';
  }

  function productRanking(current, previous) {
    const groups = new Map();
    for (const row of current) {
      const key = productKey(row);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(row);
    }
    const before = new Map();
    for (const row of previous) before.set(productKey(row), (before.get(productKey(row)) || 0) + 1);
    const all = [...groups].map(([key, rows]) => ({
      chave: key, nome: key, troca: swapLabel(rows, key), projetos: rows.length,
      tendencia: rows.length - (before.get(key) || 0), semNome: key === NO_PRODUCT,
    })).sort((a, b) => b.projetos - a.projetos || a.nome.localeCompare(b.nome, 'pt-BR'));
    const top = all.slice(0, TOP_PRODUCTS);
    const rest = all.slice(TOP_PRODUCTS);
    if (rest.length) {
      top.push({chave: '', nome: 'Outros (' + rest.length + (rest.length === 1 ? ' produto)' : ' produtos)'), troca: '',
        projetos: sum(rest, (p) => p.projetos), tendencia: sum(rest, (p) => p.tendencia), outros: true, produtos: rest.length});
    }
    return top;
  }

  function weekStart(ms) {
    const d = new Date(ms);
    d.setHours(0, 0, 0, 0);
    d.setDate(d.getDate() - ((d.getDay() + 6) % 7));
    return d.getTime();
  }

  function weeks(rows, now) {
    const list = [];
    let start = weekStart(now);
    for (let i = 0; i < 12; i++) {
      const next = new Date(start); next.setDate(next.getDate() + 7);
      list.unshift({inicio: start, fim: next.getTime() - 1, entregues: 0, andamento: 0, atual: i === 0});
      const prev = new Date(start); prev.setDate(prev.getDate() - 7);
      start = prev.getTime();
    }
    for (const row of rows) {
      const date = projectDate(row);
      const week = date === null ? null : list.find((w) => date >= w.inicio && date <= w.fim);
      if (week) week[delivered(row) ? 'entregues' : 'andamento']++;
    }
    return list;
  }

  function mostCommon(values) {
    const counts = new Map();
    for (const value of values) counts.set(value, (counts.get(value) || 0) + 1);
    let best = null, most = 0;
    for (const [value, count] of counts) if (count > most) { best = value; most = count; }
    return best;
  }

  function editorTable(rows, names) {
    const groups = new Map();
    for (const row of rows) {
      if (!groups.has(row.usuario)) groups.set(row.usuario, []);
      groups.get(row.usuario).push(row);
    }
    return [...groups].map(([id, list]) => {
      const done = list.filter(measured);
      return {
        id, nome: names.get(id)?.nome || 'Editor indisponível', codigo: names.get(id)?.codigo || '',
        projetos: list.length, entregues: list.filter(delivered).length,
        tempoMedioMs: avg(done.map((r) => r.tempo_ripagem_ms)), retrabalho: reworkRatio(list),
        falhas: sum(list, (r) => num(r.falhas)), produto: mostCommon(list.map(productKey)),
      };
    }).sort((a, b) => b.projetos - a.projetos || a.nome.localeCompare(b.nome, 'pt-BR'));
  }

  function stepTimes(rows) {
    const withSteps = rows.filter((r) => delivered(r) && r.etapas_ms && typeof r.etapas_ms === 'object'
      && STEPS.some(([key]) => num(r.etapas_ms[key]) !== null));
    if (!withSteps.length) return {etapas: [], gargalo: null, projetos: 0};
    const list = STEPS.map(([key, label]) => ({
      chave: key, nome: label, minutos: sum(withSteps, (r) => num(r.etapas_ms[key])) / withSteps.length / 60000,
    }));
    const total = sum(list, (s) => s.minutos);
    const top = list.reduce((a, b) => (b.minutos > a.minutos ? b : a));
    return {etapas: list, projetos: withSteps.length,
      gargalo: total > 0 ? {nome: top.nome, chave: top.chave, parte: top.minutos / total} : null};
  }

  function reading(item) {
    if (item.poucosDados) return 'Poucos dados: são precisos ' + MIN_SAMPLE + ' projetos medidos com e ' + MIN_SAMPLE + ' sem o recurso.';
    const time = item.diferencaTempoMs, rework = item.diferencaRetrabalho;
    const timeFlat = time === null || Math.abs(time) < 60000, reworkFlat = rework === null || Math.abs(rework) < 0.01;
    if (timeFlat && reworkFlat) return 'Sem diferença relevante até agora.';
    if (timeFlat) return rework < 0 ? 'Mesmo tempo, com menos retrabalho.' : 'Mesmo tempo, com mais retrabalho: revise como é usado.';
    if (time < 0) {
      if (reworkFlat || rework < 0) return 'Mais rápido e sem piorar o retrabalho: bom candidato a padrão.';
      return 'Mais rápido, mas com mais retrabalho: revise a qualidade.';
    }
    if (!reworkFlat && rework < 0) return 'Mais lento, mas reduz o retrabalho.';
    return 'Mais lento e com mais retrabalho: investigue antes de usar.';
  }

  function implementations(rows) {
    const base = rows.filter(delivered);
    return FEATURES.map(([key, label, short]) => {
      const com = base.filter((r) => uses(r, key)), sem = base.filter((r) => !uses(r, key));
      const comMedidos = com.filter(measured), semMedidos = sem.filter(measured);
      const poucosDados = comMedidos.length < MIN_SAMPLE || semMedidos.length < MIN_SAMPLE;
      const item = {chave: key, nome: label, curto: short, usados: com.length, total: base.length,
        comMedidos: comMedidos.length, semMedidos: semMedidos.length, poucosDados,
        tempoComMs: null, tempoSemMs: null, diferencaTempoMs: null,
        retrabalhoCom: null, retrabalhoSem: null, diferencaRetrabalho: null};
      if (!poucosDados) {
        item.tempoComMs = avg(comMedidos.map((r) => r.tempo_ripagem_ms));
        item.tempoSemMs = avg(semMedidos.map((r) => r.tempo_ripagem_ms));
        item.diferencaTempoMs = item.tempoComMs - item.tempoSemMs;
        item.retrabalhoCom = reworkRatio(comMedidos);
        item.retrabalhoSem = reworkRatio(semMedidos);
        item.diferencaRetrabalho = item.retrabalhoCom !== null && item.retrabalhoSem !== null
          ? item.retrabalhoCom - item.retrabalhoSem : null;
      }
      item.leitura = reading(item);
      return item;
    });
  }

  function featureNames(report) {
    const list = FEATURES.filter(([key]) => uses(report, key)).map(([, , short]) => short);
    return list.length ? list.join(' + ') : 'Nenhum';
  }

  function cleanest(rows, names) {
    return rows.filter((r) => measured(r) && (num(r.retrabalho_ms) || 0) === 0 && !hasPending(r))
      .sort((a, b) => a.tempo_ripagem_ms - b.tempo_ripagem_ms)
      .slice(0, 5)
      .map((r) => {
        const when = parse(r.entregue_em) ?? projectDate(r);
        return {projeto: r.projeto_id, rotulo: productKey(r) + (when !== null ? ' · ' + fullDate(when) : ''),
          editor: names.get(r.usuario)?.nome || 'Editor indisponível', tempoMs: r.tempo_ripagem_ms, recursos: featureNames(r)};
      });
  }

  function median(values) {
    const list = [...values].sort((a, b) => a - b);
    if (!list.length) return null;
    const mid = Math.floor(list.length / 2);
    return list.length % 2 ? list[mid] : (list[mid - 1] + list[mid]) / 2;
  }

  function listNames(values, limit = 3) {
    const unique = [...new Set(values)];
    return unique.slice(0, limit).join(', ') + (unique.length > limit ? ' e mais ' + (unique.length - limit) : '');
  }

  // Parado: em andamento, começou nos últimos 30 dias e sem atividade há 3+ dias. Projetos antigos que nunca
  // passaram pela entrega medida (ex.: reenviados de uma vez na primeira sincronização) não viram alerta eterno.
  const STALE_WINDOW = 30;
  function isStalled(report, now) {
    if (delivered(report)) return false;
    const started = projectDate(report);
    if (started === null || now - started > STALE_WINDOW * DAY) return false;
    const updated = parse(report.atualizado_em) ?? started;
    return now - updated >= 3 * DAY;
  }

  function alerts(rows, names, now) {
    const list = [];
    const stalled = rows.filter((r) => isStalled(r, now));
    if (stalled.length) {
      list.push({tipo: 'parados', nivel: 'err', quantidade: stalled.length,
        titulo: stalled.length === 1 ? '1 projeto parado há 3 dias ou mais' : stalled.length + ' projetos parados há 3 dias ou mais',
        detalhe: listNames(stalled.map(productKey))});
    }
    const byEditor = new Map();
    for (const row of rows) {
      if (!byEditor.has(row.usuario)) byEditor.set(row.usuario, []);
      byEditor.get(row.usuario).push(row);
    }
    for (const [id, own] of byEditor) {
      const recent = [...own].sort((a, b) => (projectDate(b) ?? 0) - (projectDate(a) ?? 0)).slice(0, 5);
      const failures = sum(recent, (r) => num(r.falhas));
      if (failures >= 3) {
        const versions = [...new Set(recent.filter((r) => (num(r.falhas) || 0) > 0).map((r) => text(r.versao_app)).filter(Boolean))];
        list.push({tipo: 'falhas', nivel: 'err', editor: id, quantidade: failures,
          titulo: (names.get(id)?.nome || 'Editor indisponível') + ': ' + failures + ' falhas nos últimos ' + recent.length + ' projetos',
          detalhe: versions.length ? (versions.length === 1 ? 'Na versão ' : 'Nas versões ') + versions.join(', ') : 'Versão do app não informada'});
      }
    }
    const products = new Map();
    for (const row of rows) {
      if ((num(row.tempo_ripagem_ms) || 0) <= 0) continue;
      const key = productKey(row);
      if (!products.has(key)) products.set(key, []);
      products.get(key).push(row);
    }
    const ratios = [...products].filter(([, own]) => own.length >= MIN_SAMPLE).map(([key, own]) => [key, reworkRatio(own)]);
    const mid = median(ratios.map(([, ratio]) => ratio));
    if (mid !== null) {
      for (const [key, ratio] of ratios) {
        if (ratio > 0 && ratio > 2 * mid) {
          list.push({tipo: 'retrabalho', nivel: 'warn', produto: key, retrabalho: ratio, mediana: mid,
            titulo: 'Retrabalho alto em ' + key,
            detalhe: Math.round(ratio * 100) + '% do tempo em retrabalho (mediana dos produtos: ' + Math.round(mid * 100) + '%)'});
        }
      }
    }
    const latest = rows.map((r) => text(r.versao_app)).filter(versionParts).sort(compareVersions).pop();
    if (latest) {
      const behind = [];
      for (const [id, own] of byEditor) {
        const last = [...own].filter((r) => versionParts(r.versao_app))
          .sort((a, b) => (parse(b.atualizado_em) ?? 0) - (parse(a.atualizado_em) ?? 0))[0];
        if (last && compareVersions(last.versao_app, latest) < 0) behind.push((names.get(id)?.nome || 'Editor indisponível') + ' (' + last.versao_app + ')');
      }
      if (behind.length) {
        list.push({tipo: 'versao', nivel: 'warn', quantidade: behind.length,
          titulo: (behind.length === 1 ? '1 editor' : behind.length + ' editores') + ' em versão anterior à ' + latest,
          detalhe: listNames(behind, 4)});
      }
    }
    return list;
  }

  function feedback(rows) {
    const counts = new Map();
    for (const row of rows) if (FEEDBACK[row.feedback_etapa]) counts.set(row.feedback_etapa, (counts.get(row.feedback_etapa) || 0) + 1);
    return [...counts].map(([key, count]) => ({chave: key, nome: FEEDBACK[key], quantidade: count}))
      .sort((a, b) => b.quantidade - a.quantidade || a.nome.localeCompare(b.nome, 'pt-BR'));
  }

  function versions(rows) {
    const groups = new Map();
    for (const row of rows) {
      const key = versionParts(row.versao_app) ? text(row.versao_app) : '';
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(row);
    }
    return [...groups].map(([key, list]) => ({versao: key || 'Não informada', projetos: list.length,
      falhasPorProjeto: sum(list, (r) => num(r.falhas)) / list.length}))
      .sort((a, b) => compareVersions(b.versao, a.versao));
  }

  function kpis(current, previous, stalledCount) {
    const block = (rows) => {
      const done = rows.filter(delivered);
      return {projetos: rows.length, entregues: done.length, andamento: rows.length - done.length,
        tempoMedioMs: avg(rows.filter(measured).map((r) => r.tempo_ripagem_ms)),
        retrabalho: reworkRatio(rows), pendencias: done.filter(hasPending).length};
    };
    const now = block(current), before = block(previous);
    const delta = (key) => (now[key] === null || before[key] === null ? null : now[key] - before[key]);
    return [
      {chave: 'projetos', nome: 'Projetos no período', valor: now.projetos, anterior: before.projetos, delta: delta('projetos'), melhor: 'neutro'},
      {chave: 'entregues', nome: 'Entregues', valor: now.entregues, anterior: before.entregues, delta: delta('entregues'), melhor: 'alto',
        parte: now.projetos ? now.entregues / now.projetos : null},
      {chave: 'andamento', nome: 'Em andamento', valor: now.andamento, anterior: before.andamento, delta: delta('andamento'), melhor: 'atencao',
        parados: stalledCount},
      {chave: 'tempo', nome: 'Tempo médio por ripagem', valor: now.tempoMedioMs, anterior: before.tempoMedioMs, delta: delta('tempoMedioMs'), melhor: 'baixo'},
      {chave: 'retrabalho', nome: 'Retrabalho', valor: now.retrabalho, anterior: before.retrabalho, delta: delta('retrabalho'), melhor: 'baixo'},
      {chave: 'pendencias', nome: 'XML com pendências', valor: now.pendencias, anterior: before.pendencias, delta: delta('pendencias'), melhor: 'baixo',
        parte: now.entregues ? now.pendencias / now.entregues : null},
    ];
  }

  // Ciclo com a revisão: só entregas que já mandam a coluna qualidade (3.31.2 ou mais nova).
  const REASONS = [['produto_antigo', 'Produto antigo'], ['kit_oferta', 'Kits e preços'], ['audio', 'Áudio e voz'], ['imagem', 'Imagem e takes'],
    ['legenda', 'Legenda'], ['modo_uso', 'Modo de uso'], ['speaker', 'Speaker'], ['outro', 'Outro']];
  function quality(rows) {
    const list = rows.filter((r) => delivered(r) && r.qualidade && typeof r.qualidade === 'object' && Object.keys(r.qualidade).length);
    const n = list.length;
    const sum = (key) => list.reduce((total, r) => total + (Number(r.qualidade[key]) || 0), 0);
    const motivos = REASONS.map(([key, nome]) => ({chave: key, nome, vezes: sum(key)})).filter((m) => m.vezes).sort((a, b) => b.vezes - a.vezes);
    return {projetos: n, alteracoesPorVsl: n ? sum('alteracoes') / n : null, decisoesPorVsl: n ? sum('decisoes') / n : null,
      semParada: n ? list.filter((r) => !r.qualidade.paradas && !r.qualidade.decisoes).length / n : null,
      comRetorno: n ? list.filter((r) => r.qualidade.retornos).length / n : null, motivos};
  }

  function compute(reports, profiles, filters, now) {
    const rows = Array.isArray(reports) ? reports.filter((r) => r && typeof r === 'object') : [];
    const names = new Map((Array.isArray(profiles) ? profiles : []).map((p) => [p.id, p]));
    const chosen = {periodo: 30, de: '', ate: '', editor: '', produto: '', ...(filters || {})};
    const time = Number.isFinite(now) ? now : Date.now();
    const period = range(chosen, time);
    const scoped = rows.filter((r) => (!chosen.editor || r.usuario === chosen.editor) && (!chosen.produto || productKey(r) === chosen.produto));
    const within = (start, end) => scoped.filter((r) => { const d = projectDate(r); return d !== null && d >= start && d <= end; });
    const current = within(period.inicio, period.fim), previous = within(period.anteriorInicio, period.anteriorFim);
    const alertList = alerts(scoped, names, time);
    const stalled = current.filter((r) => isStalled(r, time)).length;
    const editorOptions = [...new Set(rows.map((r) => r.usuario).filter(Boolean))]
      .map((id) => ({valor: id, nome: names.get(id)?.nome || 'Editor indisponível'}))
      .sort((a, b) => a.nome.localeCompare(b.nome, 'pt-BR'));
    const productOptions = [...new Set(rows.map(productKey))].sort((a, b) => a.localeCompare(b, 'pt-BR'))
      .map((key) => ({valor: key, nome: key}));
    const dias = period.dias;
    return {
      vazio: rows.length === 0,
      periodoVazio: current.length === 0,
      filtros: chosen,
      periodo: {...period, comparacao: 'Comparado com ' + (dias === 1 ? 'o dia anterior' : 'os ' + dias + ' dias anteriores')
        + (period.personalizado ? ' (' + shortDate(period.anteriorInicio) + ' a ' + shortDate(period.anteriorFim) + ')' : '')},
      opcoes: {editores: editorOptions, produtos: productOptions},
      relatorios: current,
      kpis: kpis(current, previous, stalled),
      produtos: productRanking(current, previous),
      semanas: weeks(scoped, time),
      editores: editorTable(current, names),
      tempo: stepTimes(current),
      implementacoes: implementations(current),
      qualidade: quality(current),
      limpas: cleanest(current, names),
      alertas: alertList,
      feedback: feedback(current),
      versoes: versions(current),
    };
  }

  /* ---------------------------------------------------------------- formatação */
  function formatDuration(ms) {
    if (ms === null || !Number.isFinite(ms)) return '—';
    const minutes = Math.round(Math.abs(ms) / 60000);
    if (minutes < 60) return minutes + ' min';
    const hours = Math.floor(minutes / 60), rest = minutes % 60;
    return hours + 'h' + (rest ? ' ' + String(rest).padStart(2, '0') + 'min' : '');
  }
  const percent = (value) => (value === null || !Number.isFinite(value) ? '—' : Math.round(value * 100) + '%');
  const points = (value) => Math.round(Math.abs(value) * 100) + ' p.p.';
  const decimal = (value) => value.toLocaleString('pt-BR', {minimumFractionDigits: 1, maximumFractionDigits: 1});

  function kpiView(kpi) {
    let value = '—', delta = '', tone = '', note = '';
    const d = kpi.delta;
    if (kpi.chave === 'tempo') {
      value = formatDuration(kpi.valor);
      if (d !== null) delta = (d < 0 ? '−' : d > 0 ? '+' : '') + formatDuration(d);
      note = kpi.anterior === null ? 'sem medição anterior' : 'vs ' + formatDuration(kpi.anterior);
    } else if (kpi.chave === 'retrabalho') {
      value = percent(kpi.valor);
      if (d !== null) delta = (d < 0 ? '−' : d > 0 ? '+' : '') + points(d);
      note = 'do tempo total';
    } else {
      value = String(kpi.valor);
      if (d !== null) delta = (d < 0 ? '−' : '+') + Math.abs(d);
      if (kpi.chave === 'projetos') note = 'vs ' + kpi.anterior;
      if (kpi.chave === 'entregues') note = kpi.parte === null ? 'nenhum projeto' : percent(kpi.parte) + ' do total';
      if (kpi.chave === 'andamento') note = kpi.parados ? kpi.parados + ' parado(s) há 3+ dias' : 'nenhum parado';
      if (kpi.chave === 'pendencias') note = kpi.parte === null ? 'nenhuma entrega' : percent(kpi.parte) + ' das entregas';
    }
    if (d !== null && Math.abs(d) > 1e-9) {
      if (kpi.melhor === 'alto') tone = d > 0 ? 'good' : 'bad';
      else if (kpi.melhor === 'baixo') tone = d < 0 ? 'good' : 'bad';
      else if (kpi.melhor === 'atencao') tone = d > 0 ? 'warn' : 'good';
      else tone = d > 0 ? 'good' : '';
    }
    if (d === null) delta = 'sem comparação';
    return {value, delta, tone, note};
  }

  /* ---------------------------------------------------------------- desenho */
  const SVG = 'http://www.w3.org/2000/svg';
  function el(tag, className, content) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (content !== undefined && content !== null) node.textContent = String(content);
    return node;
  }
  function svg(tag, attrs) {
    const node = document.createElementNS(SVG, tag);
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, String(value));
    return node;
  }
  function card(title, note, id) {
    const section = el('section', 'card eqd-card');
    section.setAttribute('aria-labelledby', id);
    const head = el('div', 'eqd-card-h');
    const titles = el('div');
    const h = el('h2', '', title);
    h.id = id;
    titles.append(h);
    if (note) titles.append(el('p', 'eqd-note', note));
    head.append(titles);
    section.append(head);
    return section;
  }
  function empty(message) {
    return el('p', 'eqd-empty', message);
  }
  function trend(value) {
    if (value > 0) return el('span', 'eqd-good', '▲ ' + value);
    if (value < 0) return el('span', 'eqd-bad', '▼ ' + -value);
    return el('span', 'eqd-note', '— 0');
  }
  function bar(fraction) {
    const box = el('div', 'eqd-bar');
    const fill = el('i');
    fill.style.width = Math.max(0, Math.min(1, fraction)) * 100 + '%';
    box.append(fill);
    return box;
  }
  function table(headers, rows) {
    const wrap = el('div', 'eqd-table');
    const node = el('table');
    const head = el('tr');
    for (const [label, right] of headers) head.append(el('th', right ? 'r' : '', label));
    const thead = el('thead');
    thead.append(head);
    const tbody = el('tbody');
    for (const cells of rows) {
      const tr = el('tr');
      for (const cell of cells) tr.append(cell);
      tbody.append(tr);
    }
    node.append(thead, tbody);
    wrap.append(node);
    return wrap;
  }
  function td(content, className) {
    const cell = el('td', className || '');
    if (content instanceof Node) cell.append(content);
    else cell.textContent = content === null || content === undefined ? '—' : String(content);
    return cell;
  }

  function tooltip(root) {
    let tip = root.querySelector(':scope > .eqd-tip');
    if (!tip) {
      tip = el('div', 'eqd-tip');
      tip.setAttribute('role', 'tooltip');
      tip.hidden = true;
      root.append(tip);
    }
    return (target, title, detail) => {
      const show = (x, y) => {
        tip.replaceChildren(el('b', '', title), el('span', '', detail));
        tip.hidden = false;
        tip.style.left = Math.max(8, Math.min(x + 14, window.innerWidth - 240)) + 'px';
        tip.style.top = Math.min(y + 14, window.innerHeight - 60) + 'px';
      };
      const hide = () => { tip.hidden = true; };
      target.addEventListener('mousemove', (event) => show(event.clientX, event.clientY));
      target.addEventListener('mouseleave', hide);
      if (!(target instanceof SVGElement)) {
        target.tabIndex = 0;
        target.setAttribute('aria-label', title + ': ' + detail);
        target.addEventListener('focus', () => { const box = target.getBoundingClientRect(); show(box.left, box.bottom - 10); });
        target.addEventListener('blur', hide);
      }
    };
  }

  function renderFilters(data, state, rerender, options) {
    const bar = el('div', 'eqd-filters');
    bar.setAttribute('role', 'group');
    bar.setAttribute('aria-label', 'Filtros do dashboard');
    const seg = el('div', 'eqd-seg');
    seg.setAttribute('role', 'group');
    seg.setAttribute('aria-label', 'Período');
    for (const [value, label] of [[7, '7 dias'], [30, '30 dias'], [90, '90 dias'], ['personalizado', 'Personalizado']]) {
      const button = el('button', String(state.periodo) === String(value) ? 'on' : '', label);
      button.type = 'button';
      button.setAttribute('aria-pressed', String(String(state.periodo) === String(value)));
      button.addEventListener('click', () => {
        state.periodo = value;
        if (value === 'personalizado' && (!state.de || !state.ate)) {
          const end = new Date(), start = new Date(Date.now() - 29 * DAY);
          const iso = (d) => d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
          state.de = state.de || iso(start);
          state.ate = state.ate || iso(end);
        }
        rerender('periodo');
      });
      seg.append(button);
    }
    bar.append(seg);
    if (state.periodo === 'personalizado') {
      for (const [key, label] of [['de', 'De'], ['ate', 'Até']]) {
        const input = el('input');
        input.type = 'date';
        input.value = state[key] || '';
        input.setAttribute('aria-label', label);
        input.dataset.eqdDate = key;
        input.addEventListener('change', () => { state[key] = input.value; rerender(key); });
        const wrap = el('label', 'eqd-date', label + ' ');
        wrap.append(input);
        bar.append(wrap);
      }
    }
    const select = (label, all, list, key) => {
      const node = el('select');
      node.setAttribute('aria-label', label);
      node.append(new Option(all, ''));
      for (const item of list) node.append(new Option(item.nome, item.valor));
      if (state[key] && !list.some((item) => item.valor === state[key])) node.append(new Option(state[key], state[key]));
      node.value = state[key] || '';
      node.addEventListener('change', () => { state[key] = node.value; rerender(key); });
      return node;
    };
    bar.append(select('Editor', 'Todos os editores', data.opcoes.editores, 'editor'),
      select('Produto', 'Todos os produtos', data.opcoes.produtos, 'produto'),
      el('span', 'eqd-note', data.periodo.comparacao));
    if (typeof options.exportar === 'function') {
      bar.append(el('span', 'eqd-spacer'));
      const button = el('button', 'btn', 'Exportar CSV');
      button.type = 'button';
      button.disabled = !data.relatorios.length;
      button.addEventListener('click', () => options.exportar(data.relatorios));
      bar.append(button);
    }
    return bar;
  }

  function renderKpis(data) {
    const grid = el('section', 'eqd-grid eqd-kpis');
    grid.setAttribute('aria-label', 'Visão geral');
    for (const kpi of data.kpis) {
      const view = kpiView(kpi);
      const box = el('div', 'card eqd-kpi');
      box.dataset.kpi = kpi.chave;
      const delta = el('div', 'eqd-delta');
      delta.append(el('b', view.tone ? 'eqd-' + view.tone : '', view.delta), document.createTextNode(view.note ? ' · ' + view.note : ''));
      box.append(el('div', 'eqd-label', kpi.nome), el('div', 'eqd-value', view.value), delta);
      grid.append(box);
    }
    return grid;
  }

  function renderProducts(data, tip) {
    const section = card('Produtos que mais estão vindo', 'Projetos por produto no período · tendência vs período anterior', 'eqd-t-prod');
    if (!data.produtos.length) { section.append(empty('Nenhum projeto no período.')); return section; }
    const rank = el('div', 'eqd-rank');
    const max = Math.max(...data.produtos.map((p) => p.projetos), 1);
    for (const product of data.produtos) {
      const name = el('div', 'eqd-name' + (product.semNome ? ' eqd-muted' : ''), product.nome);
      if (product.troca) name.append(el('small', '', product.troca));
      const barNode = bar(product.projetos / max);
      const count = el('div', 'eqd-num');
      count.append(el('b', '', product.projetos));
      const change = el('div', 'eqd-num');
      change.append(trend(product.tendencia));
      rank.append(name, barNode, count, change);
      tip(barNode, product.nome, product.projetos + (product.projetos === 1 ? ' projeto' : ' projetos') + ' · '
        + (product.tendencia >= 0 ? '+' : '') + product.tendencia + ' vs período anterior');
    }
    section.append(rank);
    return section;
  }

  function renderWeeks(data, tip) {
    const section = card('Projetos por semana', 'Últimas 12 semanas, pela data de início', 'eqd-t-week');
    const legend = el('div', 'eqd-legend');
    for (const [className, label] of [['s1', 'Entregues'], ['s2', 'Em andamento']]) {
      const item = el('span');
      item.append(el('i', 'eqd-' + className), document.createTextNode(label));
      legend.append(item);
    }
    section.firstChild.append(legend);
    const total = data.semanas.reduce((n, w) => n + w.entregues + w.andamento, 0);
    if (!total) { section.append(empty('Nenhum projeto nas últimas 12 semanas.')); return section; }
    const W = 560, H = 250, L = 30, B = 26, T = 10;
    const peak = Math.max(...data.semanas.map((w) => w.entregues + w.andamento), 1);
    const stepTick = Math.max(1, Math.ceil(peak / 3));
    const max = stepTick * 3;
    const y = (v) => H - B - (v / max) * (H - B - T);
    const chart = svg('svg', {viewBox: `0 0 ${W} ${H}`, width: '100%', role: 'img', class: 'eqd-weeks',
      'aria-label': 'Projetos por semana, entregues e em andamento'});
    for (let t = 0; t <= max; t += stepTick) {
      chart.append(svg('line', {x1: L, x2: W, y1: y(t), y2: y(t), class: 'eqd-gridline'}));
      const label = svg('text', {x: L - 8, y: y(t) + 4, 'text-anchor': 'end'});
      label.textContent = String(t);
      chart.append(label);
    }
    const step = (W - L - 6) / data.semanas.length, bw = step - 10;
    data.semanas.forEach((week, i) => {
      const x = L + 6 + i * step, ya = y(week.entregues), yb = y(week.entregues + week.andamento);
      const group = svg('g', {class: 'eqd-col'});
      if (week.entregues) group.append(svg('rect', {class: 'eqd-v eqd-fill-s1', x, y: ya, width: bw, height: H - B - ya}));
      if (week.andamento) {
        const gap = week.entregues ? 2 : 0;
        const top = Math.min(yb, ya - gap - 1);
        group.append(svg('path', {class: 'eqd-v eqd-fill-s2', d: `M${x},${ya - gap} V${top + 4} q0,-4 4,-4 h${bw - 8} q4,0 4,4 V${ya - gap} Z`}));
      }
      group.append(svg('rect', {class: 'eqd-hit', x: x - 4, y: T, width: bw + 8, height: H - B - T}));
      chart.append(group);
      const title = week.atual ? 'Esta semana' : 'Semana de ' + shortDate(week.inicio);
      tip(group, title, week.entregues + ' entregue(s) · ' + week.andamento + ' em andamento');
      if (i % 2 === 1 || week.atual) {
        const label = svg('text', {x: x + bw / 2, y: H - 8, 'text-anchor': 'middle'});
        label.textContent = week.atual ? 'Esta' : shortDate(week.inicio);
        chart.append(label);
      }
    });
    const desc = data.semanas.map((w) => (w.atual ? 'esta semana' : 'semana de ' + shortDate(w.inicio)) + ': '
      + w.entregues + ' entregues, ' + w.andamento + ' em andamento').join('; ');
    const title = svg('title');
    title.textContent = desc;
    chart.prepend(title);
    section.append(chart);
    return section;
  }

  function renderEditors(data) {
    const section = card('Editores', 'Ordenado por projetos no período', 'eqd-t-ed');
    if (!data.editores.length) { section.append(empty('Nenhum projeto no período.')); return section; }
    const max = Math.max(...data.editores.map((e) => e.projetos), 1);
    section.append(table([['Editor'], ['Projetos'], ['Tempo médio', true], ['Retrabalho', true], ['Falhas', true], ['Mais pega']],
      data.editores.map((editor) => {
        const who = el('span', '', editor.nome + ' ');
        if (editor.codigo) who.append(el('span', 'eqd-pill', editor.codigo));
        const count = el('span');
        const mini = el('span', 'eqd-mini');
        mini.style.width = Math.max(4, editor.projetos / max * 56) + 'px';
        count.append(mini, document.createTextNode(String(editor.projetos)));
        return [td(who), td(count), td(formatDuration(editor.tempoMedioMs), 'r'),
          td(percent(editor.retrabalho), 'r' + (editor.retrabalho >= 0.12 ? ' eqd-bad' : '')),
          td(editor.falhas, 'r' + (editor.falhas >= 4 ? ' eqd-bad' : '')), td(editor.produto || '—', 'eqd-wrap')];
      })));
    return section;
  }

  function renderSteps(data, tip) {
    const section = card('Onde o tempo vai', 'Tempo médio por etapa nos projetos entregues, em minutos', 'eqd-t-step');
    if (!data.tempo.etapas.length) { section.append(empty('Nenhuma entrega com tempo por etapa no período.')); return section; }
    const rank = el('div', 'eqd-rank eqd-rank-3');
    const max = Math.max(...data.tempo.etapas.map((s) => s.minutos), 1e-9);
    for (const stage of data.tempo.etapas) {
      const minutes = Math.round(stage.minutos);
      const barNode = bar(stage.minutos / max);
      rank.append(el('div', '', stage.nome), barNode, el('div', 'eqd-num', minutes + ' min'));
      tip(barNode, stage.nome, minutes + ' min em média por projeto');
    }
    section.append(rank);
    if (data.tempo.gargalo) {
      const note = el('p', 'eqd-note eqd-gap', 'Maior gargalo: ');
      note.append(el('b', 'eqd-warn', data.tempo.gargalo.nome),
        document.createTextNode(', ' + percent(data.tempo.gargalo.parte) + ' do tempo de uma ripagem (' + data.tempo.projetos + ' projeto(s)).'));
      section.append(note);
    }
    return section;
  }

  function renderBest(data) {
    const section = card('Melhores implementações', 'Recurso usado × resultado nas entregas do período, comparado com as entregas que não usaram o recurso', 'eqd-t-best');
    const total = data.implementacoes[0]?.total || 0;
    if (!total) { section.append(empty('Nenhuma entrega no período.')); return section; }
    const diff = (value, format) => {
      if (value === null) return td('—', 'r');
      if (Math.abs(value) < 1e-9) return td('= ' + format(0), 'r');
      return td((value < 0 ? '▼ ' : '▲ ') + format(value), 'r ' + (value < 0 ? 'eqd-good' : 'eqd-bad'));
    };
    section.append(table([['Recurso'], ['Usado em', true], ['Tempo com', true], ['Diferença', true], ['Retrabalho com', true], ['Diferença', true], ['Leitura']],
      data.implementacoes.map((item) => {
        const few = () => td('poucos dados', 'r eqd-note');
        return [td(item.nome, 'eqd-strong'), td(item.usados + ' de ' + item.total, 'r'),
          item.poucosDados ? few() : td(formatDuration(item.tempoComMs), 'r'),
          item.poucosDados ? few() : diff(item.diferencaTempoMs, formatDuration),
          item.poucosDados ? few() : td(percent(item.retrabalhoCom), 'r'),
          item.poucosDados ? few() : diff(item.diferencaRetrabalho, points),
          td(item.leitura, 'eqd-reading')];
      })));
    return section;
  }

  function renderQuality(data, tip) {
    const q = data.qualidade;
    const section = card('Ciclo com a revisão', 'Paradas da esteira, decisões do editor e pedidos de alteração do Squad nas entregas do período', 'eqd-t-quality');
    if (!q.projetos) { section.append(empty('Nenhuma entrega com estes dados ainda. Aparecem a partir da versão 3.31.2 do app.')); return section; }
    section.append(table([['Entregas', true], ['Alterações da revisão por VSL', true], ['Decisões por VSL', true], ['Sem nenhuma parada', true], ['Voltaram da revisão', true]],
      [[td(q.projetos, 'r'), td(decimal(q.alteracoesPorVsl), 'r' + (q.alteracoesPorVsl >= 2 ? ' eqd-bad' : '')), td(decimal(q.decisoesPorVsl), 'r'),
        td(percent(q.semParada), 'r'), td(percent(q.comRetorno), 'r')]]));
    if (q.motivos.length) {
      const rank = el('div', 'eqd-rank eqd-rank-3 eqd-rank-small');
      const max = Math.max(...q.motivos.map((m) => m.vezes), 1);
      for (const item of q.motivos) {
        const barNode = bar(item.vezes / max);
        rank.append(el('div', '', item.nome), barNode, el('div', 'eqd-num', item.vezes));
        tip(barNode, item.nome, item.vezes + ' pedido(s) de alteração com este motivo');
      }
      section.append(el('p', 'eqd-note', 'Motivos de retorno mais comuns:'), rank);
    }
    return section;
  }

  function renderClean(data) {
    const section = card('Ripagens mais limpas', 'Entregues, medidas, sem retrabalho e sem pendências: boas referências para a equipe', 'eqd-t-clean');
    if (!data.limpas.length) { section.append(empty('Nenhuma ripagem limpa no período.')); return section; }
    section.append(table([['Projeto'], ['Editor'], ['Tempo', true], ['Recursos']],
      data.limpas.map((item) => [td(item.rotulo, 'eqd-wrap'), td(item.editor), td(formatDuration(item.tempoMs), 'r'), td(el('span', 'eqd-pill', item.recursos))])));
    return section;
  }

  function renderAlerts(data) {
    const section = card('Alertas', 'O que precisa da sua atenção agora (não depende do período)', 'eqd-t-alert');
    if (!data.alertas.length) { section.append(empty('Nenhum alerta. Tudo em ordem.')); return section; }
    const list = el('ul', 'eqd-alerts');
    for (const alert of data.alertas) {
      const item = el('li');
      item.dataset.alerta = alert.tipo;
      const icon = el('span', 'eqd-ico eqd-ico-' + alert.nivel, alert.nivel === 'err' ? '!' : 'i');
      icon.setAttribute('aria-hidden', 'true');
      const body = el('div');
      body.append(el('b', '', alert.titulo), el('div', 'eqd-note', alert.detalhe));
      item.append(icon, body);
      list.append(item);
    }
    section.append(list);
    return section;
  }

  function renderFeedback(data, tip) {
    const section = card('Feedback e versões', 'Etapa mais apontada pelos editores e falhas por versão do app', 'eqd-t-fb');
    const grid = el('div', 'eqd-grid eqd-two eqd-wide-gap');
    if (data.feedback.length) {
      const rank = el('div', 'eqd-rank eqd-rank-3 eqd-rank-small');
      const max = Math.max(...data.feedback.map((f) => f.quantidade), 1);
      for (const item of data.feedback) {
        const barNode = bar(item.quantidade / max);
        rank.append(el('div', '', item.nome), barNode, el('div', 'eqd-num', item.quantidade));
        tip(barNode, item.nome, item.quantidade + ' feedback(s) apontando esta etapa');
      }
      grid.append(rank);
    } else grid.append(empty('Nenhum feedback de etapa no período.'));
    if (data.versoes.length) {
      grid.append(table([['Versão do app'], ['Projetos', true], ['Falhas por projeto', true]],
        data.versoes.map((v) => [td(v.versao), td(v.projetos, 'r'), td(decimal(v.falhasPorProjeto), 'r' + (v.falhasPorProjeto >= 1.5 ? ' eqd-bad' : ''))])));
    } else grid.append(empty('Nenhum projeto no período.'));
    section.append(grid);
    return section;
  }

  function render(container, options = {}) {
    const state = container._eqdFiltros || (container._eqdFiltros = {periodo: 30, de: '', ate: '', editor: '', produto: ''});
    const draw = (focusKey) => {
      const data = compute(options.reports || [], options.profiles || [], state, Date.now());
      const root = el('div', 'eqd');
      const tip = tooltip(root);
      if (options.aviso) {
        const notice = el('p', 'eqd-notice', options.aviso);
        notice.setAttribute('role', 'status');
        root.append(notice);
      }
      if (data.vazio) {
        root.append(empty(options.erro ? 'Não foi possível carregar os relatórios: ' + String(options.erro).replace(/[.!?\s]*$/, '.') + ' Use Atualizar para tentar de novo.' : options.carregando ? 'Carregando relatórios…' : 'Nenhuma ripagem sincronizada ainda. Os projetos aparecem aqui quando os editores abrirem o app com a conta da equipe.'));
        container.replaceChildren(root);
        return;
      }
      root.append(renderFilters(data, state, draw, options));
      if (data.periodoVazio) root.append(el('p', 'eqd-notice', 'Nenhum projeto no período selecionado. Escolha um período maior ou limpe os filtros.'));
      root.append(renderKpis(data));
      const row = (...cards) => { const grid = el('div', 'eqd-grid eqd-two'); grid.append(...cards); return grid; };
      root.append(row(renderProducts(data, tip), renderWeeks(data, tip)), row(renderEditors(data), renderSteps(data, tip)),
        renderBest(data), renderQuality(data, tip), row(renderClean(data), renderAlerts(data)), renderFeedback(data, tip),
        el('p', 'eqd-foot', 'Dados: resumos de ripagem sincronizados pelo Ripagem Maker. A data do projeto é o início (ou o primeiro envio). Projetos ainda não sincronizados não aparecem.'));
      container.replaceChildren(root);
      if (focusKey) {
        const target = focusKey === 'periodo' ? root.querySelector('.eqd-seg .on')
          : focusKey === 'de' || focusKey === 'ate' ? root.querySelector('[data-eqd-date="' + focusKey + '"]')
            : root.querySelector('select[aria-label="' + (focusKey === 'editor' ? 'Editor' : 'Produto') + '"]');
        target?.focus();
      }
    };
    draw();
    return {atualizar: draw};
  }

  const api = {compute, render, formatarDuracao: formatDuration, produto: productKey, entregue: delivered, dataProjeto: projectDate,
    RECURSOS: FEATURES.map(([key, label]) => ({chave: key, nome: label}))};
  if (typeof window !== 'undefined') window.RipagemDashboard = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})();
