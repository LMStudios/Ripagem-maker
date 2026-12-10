/* Painel de produtividade da equipe: números e gráficos dos relatórios de ripagem já filtrados.
   Só lê o que a tabela recebe (tempos e contagens); nada sai do computador por aqui. */
(() => {
  const STAGES = {transcricao: 'Transcrição', voz: 'Voz', busca_visual: 'Busca visual', takes: 'Takes', exportacao: 'Exportação'};

  function median(values) {
    const list = values.filter(Number.isFinite).sort((a, b) => a - b);
    if (!list.length) return null;
    const middle = Math.floor(list.length / 2);
    return list.length % 2 ? list[middle] : (list[middle - 1] + list[middle]) / 2;
  }

  // Segunda-feira da semana da data, no fuso local, como AAAA-MM-DD.
  function weekStart(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return null;
    date.setHours(0, 0, 0, 0);
    date.setDate(date.getDate() - (date.getDay() + 6) % 7);
    const pad = (n) => String(n).padStart(2, '0');
    return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate());
  }

  function summarize(reports, names = new Map()) {
    const times = reports.map((r) => r.tempo_ripagem_ms);
    const weeks = new Map();
    for (const report of reports) {
      const key = weekStart(report.atualizado_em || report.criado_em);
      if (!key) continue;
      if (!weeks.has(key)) weeks.set(key, []);
      weeks.get(key).push(report);
    }
    // Semanas sem ripagem entram com zero, para o eixo do tempo não pular buracos.
    const keys = [...weeks.keys()].sort();
    const timeline = [];
    if (keys.length) {
      const cursor = new Date(keys[0] + 'T00:00:00');
      const last = new Date(keys[keys.length - 1] + 'T00:00:00');
      while (cursor <= last && timeline.length < 104) {
        const key = weekStart(cursor);
        const items = weeks.get(key) || [];
        timeline.push({semana: key, ripagens: items.length, tempo_mediano_ms: median(items.map((r) => r.tempo_ripagem_ms))});
        cursor.setDate(cursor.getDate() + 7);
      }
    }
    const editors = new Map();
    for (const report of reports) {
      const id = report.usuario || '';
      if (!editors.has(id)) editors.set(id, []);
      editors.get(id).push(report);
    }
    const byEditor = [...editors.entries()].map(([id, items]) => ({
      id, nome: names.get(id) || 'Editor indisponível', ripagens: items.length,
      tempo_mediano_ms: median(items.map((r) => r.tempo_ripagem_ms)),
      espera_mediana_ms: median(items.map((r) => r.espera_ms)),
      retrabalho_ms: items.reduce((sum, r) => sum + (Number.isFinite(r.retrabalho_ms) ? r.retrabalho_ms : 0), 0),
      falhas: items.reduce((sum, r) => sum + (Number.isFinite(r.falhas) ? r.falhas : 0), 0),
    })).sort((a, b) => (b.tempo_mediano_ms ?? -1) - (a.tempo_mediano_ms ?? -1) || a.nome.localeCompare(b.nome));
    const stageTotals = Object.keys(STAGES).map((key) => ({
      id: key, nome: STAGES[key],
      total_ms: reports.reduce((sum, r) => sum + (Number.isFinite(r.etapas_ms?.[key]) ? r.etapas_ms[key] : 0), 0),
      ripagens: reports.filter((r) => Number.isFinite(r.etapas_ms?.[key]) && r.etapas_ms[key] > 0).length,
    })).filter((stage) => stage.total_ms > 0).sort((a, b) => b.total_ms - a.total_ms);
    const withWait = reports.filter((r) => Number.isFinite(r.espera_ms) && Number.isFinite(r.tempo_ripagem_ms) && r.tempo_ripagem_ms > 0);
    return {
      ripagens: reports.length,
      tempo_mediano_ms: median(times),
      parciais: reports.filter((r) => r.medicao_completa === false).length,
      espera_share: withWait.length ? withWait.reduce((s, r) => s + Math.min(r.espera_ms, r.tempo_ripagem_ms), 0) / withWait.reduce((s, r) => s + r.tempo_ripagem_ms, 0) : null,
      retrabalho_ms: reports.reduce((sum, r) => sum + (Number.isFinite(r.retrabalho_ms) ? r.retrabalho_ms : 0), 0),
      com_falha: reports.filter((r) => r.falhas > 0).length,
      pendencias: reports.filter((r) => r.pendencias_visuais > 0).length,
      semanas: timeline, editores: byEditor, etapas: stageTotals,
    };
  }

  function short(ms) {
    if (!Number.isFinite(ms)) return '—';
    if (ms < 59500) return Math.max(0, Math.round(ms / 1000)) + ' s';
    const minutes = Math.round(ms / 60000);
    if (minutes < 60) return minutes + ' min';
    const hours = Math.floor(minutes / 60);
    return hours + ' h' + (minutes % 60 ? ' ' + String(minutes % 60).padStart(2, '0') : '');
  }
  const percent = (value) => Number.isFinite(value) ? Math.round(value * 100) + '%' : '—';
  const weekLabel = (key) => key.slice(8, 10) + '/' + key.slice(5, 7);

  function node(tag, className, text) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  }

  // Dica flutuante única do painel, posicionada junto à marca em foco.
  function tooltip(root) {
    const tip = node('div', 'pp-tip');
    tip.setAttribute('role', 'tooltip');
    tip.hidden = true;
    root.append(tip);
    return {
      show(target, lines) {
        tip.replaceChildren(...lines.map((line, i) => node(i ? 'span' : 'strong', '', line)));
        tip.hidden = false;
        const box = root.getBoundingClientRect(), mark = target.getBoundingClientRect();
        const left = Math.min(Math.max(0, mark.left - box.left + mark.width / 2 - tip.offsetWidth / 2), box.width - tip.offsetWidth);
        tip.style.left = left + 'px';
        tip.style.top = Math.max(0, mark.top - box.top - tip.offsetHeight - 8) + 'px';
      },
      hide() { tip.hidden = true; },
    };
  }

  function hoverable(element, tip, lines) {
    element.tabIndex = 0;
    element.setAttribute('aria-label', lines.join(', '));
    const show = () => tip.show(element, lines);
    element.addEventListener('mouseenter', show);
    element.addEventListener('focus', show);
    element.addEventListener('mouseleave', tip.hide);
    element.addEventListener('blur', tip.hide);
  }

  function tile(label, value, note) {
    const box = node('div', 'pp-tile');
    box.append(node('span', 'pp-tile-label', label), node('strong', 'pp-tile-value', value));
    if (note) box.append(node('span', 'pp-tile-note', note));
    return box;
  }

  function niceMax(value) {
    if (value <= 4) return Math.max(1, Math.ceil(value));
    const step = 10 ** Math.floor(Math.log10(value));
    for (const m of [1, 2, 2.5, 5, 10]) if (m * step >= value) return m * step;
    return 10 * step;
  }

  function columns(weeks, tip) {
    const figure = node('figure', 'pp-chart');
    figure.append(node('figcaption', 'pp-title', 'Ripagens por semana'));
    const top = niceMax(Math.max(...weeks.map((w) => w.ripagens), 1));
    const plot = node('div', 'pp-columns');
    plot.style.setProperty('--n', weeks.length);
    const axis = node('div', 'pp-yaxis');
    for (const tick of [top, top / 2, 0]) axis.append(node('span', '', Number.isInteger(tick) ? String(tick) : tick.toFixed(1)));
    const bars = node('div', 'pp-col-area');
    const labelEvery = Math.ceil(weeks.length / 8);
    weeks.forEach((week, index) => {
      const slot = node('div', 'pp-col-slot');
      const bar = node('div', 'pp-col');
      bar.style.height = (week.ripagens / top * 100) + '%';
      if (!week.ripagens) bar.classList.add('pp-zero');
      hoverable(slot, tip, ['Semana de ' + weekLabel(week.semana), week.ripagens + ' ripagem(ns)',
        'Tempo mediano ' + short(week.tempo_mediano_ms)]);
      slot.append(bar, node('span', 'pp-col-label', index % labelEvery === 0 ? weekLabel(week.semana) : ''));
      bars.append(slot);
    });
    plot.append(axis, bars);
    figure.append(plot);
    return figure;
  }

  function horizontal(title, rows, value, label, details, tip, note) {
    const figure = node('figure', 'pp-chart');
    figure.append(node('figcaption', 'pp-title', title));
    if (note) figure.append(node('p', 'pp-note', note));
    const top = Math.max(...rows.map(value).filter(Number.isFinite), 1);
    const list = node('div', 'pp-bars');
    for (const row of rows) {
      const line = node('div', 'pp-bar-row');
      const track = node('div', 'pp-bar-track');
      const bar = node('div', 'pp-bar');
      const amount = value(row);
      // O valor fica logo após a barra: a maior ocupa a faixa menos o espaço do rótulo.
      bar.style.width = 'calc((100% - 72px) * ' + (Number.isFinite(amount) ? amount / top : 0).toFixed(4) + ')';
      track.append(bar, node('span', 'pp-bar-value', label(row)));
      line.append(node('span', 'pp-bar-name', row.nome), track);
      hoverable(line, tip, [row.nome, ...details(row)]);
      list.append(line);
    }
    figure.append(list);
    return figure;
  }

  function render(container, reports, names) {
    const data = summarize(reports, names);
    container.replaceChildren();
    if (!data.ripagens) {
      container.append(node('p', 'equipe-detalhe', 'Sem ripagens no filtro escolhido para montar o painel.'));
      return data;
    }
    const tip = tooltip(container);
    const tiles = node('div', 'pp-tiles');
    tiles.append(
      tile('Ripagens', String(data.ripagens), data.parciais ? data.parciais + ' com medição parcial' : ''),
      tile('Tempo mediano por ripagem', short(data.tempo_mediano_ms)),
      tile('Tempo esperando tarefas automáticas', percent(data.espera_share), 'do tempo medido no app'),
      tile('Retrabalho somado', short(data.retrabalho_ms), data.com_falha + ' ripagem(ns) com falha'),
    );
    const grid = node('div', 'pp-grid');
    if (data.semanas.length > 1) grid.append(columns(data.semanas, tip));
    grid.append(horizontal('Tempo mediano por ripagem, por editor', data.editores, (r) => r.tempo_mediano_ms,
      (r) => short(r.tempo_mediano_ms), (r) => [r.ripagens + ' ripagem(ns)', 'Espera mediana ' + short(r.espera_mediana_ms),
        'Retrabalho ' + short(r.retrabalho_ms), r.falhas + ' falha(s)'], tip));
    if (data.etapas.length) {
      grid.append(horizontal('Tempo de processamento por etapa', data.etapas, (r) => r.total_ms, (r) => short(r.total_ms),
        (r) => ['Total ' + short(r.total_ms), 'Em ' + r.ripagens + ' ripagem(ns)', 'Média ' + short(r.total_ms / Math.max(1, r.ripagens))],
        tip, 'Soma das tarefas automáticas; tarefas em paralelo contam cada uma.'));
    }
    container.append(tiles, grid);
    return data;
  }

  const api = {summarize, render, median, weekStart, short};
  if (typeof module !== 'undefined') module.exports = api;
  if (typeof window !== 'undefined') window.RipagemPainel = api;
})();
