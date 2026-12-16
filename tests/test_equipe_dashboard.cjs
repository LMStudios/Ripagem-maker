// Dashboard do administrador: compute() é pura e render() nunca transforma nome de produto em HTML.
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const assert = require('node:assert/strict'), {test} = require('node:test');

const source = fs.readFileSync(path.join(__dirname, '..', 'plataforma/static/equipe-dashboard.js'), 'utf8');
const DAY = 86400000;
const NOW = Date.UTC(2026, 11, 7, 15, 0, 0);
// Objetos criados no contexto do vm têm outro Array.prototype: compare pelo conteúdo.
const same = (actual, expected) => assert.deepEqual(JSON.parse(JSON.stringify(actual)), expected);
const iso = (daysAgo) => new Date(NOW - daysAgo * DAY).toISOString();

function load(extra = {}) {
  const window = {innerWidth: 1280, innerHeight: 800};
  const scope = {window, console, Date, ...extra};
  vm.createContext(scope);
  vm.runInContext(source, scope);
  return window.RipagemDashboard;
}

const profiles = [
  {id: 'ana', nome: 'Ana Souza', codigo: 'AS01'},
  {id: 'bia', nome: 'Bia Lima', codigo: 'BL02'},
];
let seq = 0;
function report(fields) {
  seq += 1;
  return {projeto_id: 'p' + seq, usuario: 'ana', criado_em: iso(1), atualizado_em: iso(1), recursos: {},
    falhas: 0, tentativas: 0, xml_revisao: false, pendencias_visuais: 0, medicao_completa: false, ...fields};
}
function done(daysAgo, fields = {}) {
  return report({iniciado_em: iso(daysAgo), atualizado_em: iso(daysAgo), etapa: 'entregue', entregue_em: iso(daysAgo),
    tempo_ripagem_ms: 3600000, retrabalho_ms: 0, medicao_completa: true, ...fields});
}
function open(daysAgo, fields = {}) {
  return report({iniciado_em: iso(daysAgo), atualizado_em: iso(daysAgo), etapa: 'takes', ...fields});
}

test('período de 7 dias e comparação com os 7 dias anteriores', () => {
  const D = load();
  const rows = [done(1), done(2), open(3), done(8), done(10), done(20)];
  const out = D.compute(rows, profiles, {periodo: 7}, NOW);
  const k = Object.fromEntries(out.kpis.map((item) => [item.chave, item]));
  assert.equal(k.projetos.valor, 3);
  assert.equal(k.projetos.anterior, 2);
  assert.equal(k.projetos.delta, 1);
  assert.equal(k.entregues.valor, 2);
  assert.equal(k.andamento.valor, 1);
  assert.equal(out.periodo.comparacao, 'Comparado com os 7 dias anteriores');
  assert.equal(out.relatorios.length, 3);
  assert.equal(out.periodoVazio, false);
  // Sem iniciado_em, vale criado_em.
  const legacy = report({criado_em: iso(40), atualizado_em: iso(1), tempo_ripagem_ms: 1000});
  assert.equal(D.compute([legacy], profiles, {periodo: 30}, NOW).periodoVazio, true);
  assert.equal(D.compute([legacy], profiles, {periodo: 90}, NOW).kpis[1].valor, 1);
});

test('período personalizado compara com o mesmo número de dias antes dele', () => {
  const D = load();
  const out = D.compute([done(1)], profiles, {periodo: 'personalizado', de: '2026-11-01', ate: '2026-11-10'}, NOW);
  assert.equal(out.periodo.dias, 10);
  assert.match(out.periodo.comparacao, /os 10 dias anteriores \(22\/10 a 31\/10\)/);
  assert.equal(out.periodoVazio, true);
});

test('KPIs de tempo médio, retrabalho e pendências', () => {
  const D = load();
  const rows = [
    done(1, {tempo_ripagem_ms: 3600000, retrabalho_ms: 360000}),
    done(2, {tempo_ripagem_ms: 7200000, retrabalho_ms: 0, xml_revisao: true}),
    done(3, {tempo_ripagem_ms: 1800000, medicao_completa: false, pendencias_visuais: 2}),
  ];
  const k = Object.fromEntries(D.compute(rows, profiles, {periodo: 7}, NOW).kpis.map((item) => [item.chave, item]));
  assert.equal(k.tempo.valor, 5400000); // só medição completa
  assert.ok(Math.abs(k.retrabalho.valor - 360000 / 12600000) < 1e-12);
  assert.equal(k.pendencias.valor, 2);
  assert.equal(k.tempo.delta, null); // período anterior sem medição
});

test('ranking de produtos: top 6 + Outros, troca Antigo → Novo e produto sem nome', () => {
  const D = load();
  const rows = [];
  const names = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H'];
  names.forEach((name, i) => { for (let n = 0; n < 9 - i; n++) rows.push(done(2, {produto_novo: name, produto_original: 'Velho' + name})); });
  rows.push(done(2, {}), done(2, {produto_original: 'SoOriginal'}));
  rows.push(done(10, {produto_novo: 'A', produto_original: 'VelhoA'}));
  const out = D.compute(rows, profiles, {periodo: 7}, NOW);
  assert.equal(out.produtos.length, 7);
  same(out.produtos.slice(0, 6).map((p) => p.nome), ['A', 'B', 'C', 'D', 'E', 'F']);
  assert.equal(out.produtos[0].troca, 'VelhoA → A');
  assert.equal(out.produtos[0].tendencia, 9 - 1);
  const others = out.produtos[6];
  assert.equal(others.outros, true);
  assert.equal(others.nome, 'Outros (4 produtos)');
  assert.equal(others.projetos, 3 + 2 + 1 + 1); // G, H, sem nome, SoOriginal
  assert.ok(out.opcoes.produtos.some((p) => p.valor === 'Sem produto informado'));
  assert.equal(D.produto({produto_novo: '  ', produto_original: ' Velho '}), 'Velho');
  assert.equal(D.produto({}), 'Sem produto informado');
  // Filtro por produto.
  const onlyB = D.compute(rows, profiles, {periodo: 7, produto: 'B'}, NOW);
  assert.equal(onlyB.kpis[0].valor, 8);
  same(onlyB.produtos.map((p) => p.nome), ['B']);
});

test('semanas: 12 colunas, entregues × em andamento', () => {
  const D = load();
  const out = D.compute([done(0), open(0), done(30), done(200)], profiles, {periodo: 7}, NOW);
  assert.equal(out.semanas.length, 12);
  assert.equal(out.semanas[11].atual, true);
  assert.equal(out.semanas[11].entregues, 1);
  assert.equal(out.semanas[11].andamento, 1);
  assert.equal(out.semanas.reduce((n, w) => n + w.entregues + w.andamento, 0), 3);
});

test('melhores implementações mostram poucos dados com menos de 3 projetos de um lado', () => {
  const D = load();
  const rows = [];
  for (let i = 0; i < 3; i++) rows.push(done(1, {recursos: {automatico: 1, clonagem: 1}, tempo_ripagem_ms: 3000000}));
  for (let i = 0; i < 3; i++) rows.push(done(2, {recursos: {clonagem: 1}, tempo_ripagem_ms: 6000000, retrabalho_ms: 600000}));
  const out = D.compute(rows, profiles, {periodo: 7}, NOW);
  const auto = out.implementacoes.find((f) => f.chave === 'automatico');
  assert.equal(auto.usados, 3);
  assert.equal(auto.total, 6);
  assert.equal(auto.poucosDados, false);
  assert.equal(auto.diferencaTempoMs, -3000000);
  assert.ok(auto.diferencaRetrabalho < 0);
  assert.match(auto.leitura, /Mais rápido/);
  const clone = out.implementacoes.find((f) => f.chave === 'clonagem');
  assert.equal(clone.poucosDados, true); // 6 com, 0 sem
  assert.equal(clone.tempoComMs, null);
  assert.match(clone.leitura, /Poucos dados/);
  assert.equal(out.implementacoes.some((f) => /lote/i.test(f.nome)), false);
});

test('ripagens mais limpas: só entregues medidas, sem retrabalho e pendências, por tempo', () => {
  const D = load();
  const rows = [
    done(1, {tempo_ripagem_ms: 5000000, produto_novo: 'Lento'}),
    done(1, {tempo_ripagem_ms: 2000000, produto_novo: 'Rapido', usuario: 'bia', recursos: {automatico: 1, gemini_uso: 1}}),
    done(1, {tempo_ripagem_ms: 1000000, retrabalho_ms: 1}),
    done(1, {tempo_ripagem_ms: 1000000, pendencias_visuais: 1}),
    done(1, {tempo_ripagem_ms: 1000000, medicao_completa: false}),
    open(1),
  ];
  const out = D.compute(rows, profiles, {periodo: 7}, NOW);
  assert.equal(out.limpas.length, 2);
  assert.match(out.limpas[0].rotulo, /^Rapido · \d{2}\/\d{2}\/2026$/);
  assert.equal(out.limpas[0].editor, 'Bia Lima');
  assert.equal(out.limpas[0].recursos, 'Automático + Gemini uso');
});

test('alertas: parados, falhas recentes, retrabalho de produto e versão antiga', () => {
  const D = load();
  const rows = [
    open(5, {produto_novo: 'Parado'}),
    open(1, {produto_novo: 'Recente'}),
    done(1, {usuario: 'bia', falhas: 2, versao_app: '3.15.0'}),
    done(2, {usuario: 'bia', falhas: 1, versao_app: '3.15.0'}),
    done(1, {versao_app: '3.15.1'}),
  ];
  for (const name of ['X', 'Y', 'Z']) for (let i = 0; i < 3; i++) rows.push(done(3, {produto_novo: name, retrabalho_ms: 100000}));
  for (let i = 0; i < 3; i++) rows.push(done(3, {produto_novo: 'Caro', retrabalho_ms: 1800000}));
  const out = D.compute(rows, profiles, {periodo: 30}, NOW);
  const byType = Object.fromEntries(out.alertas.map((a) => [a.tipo, a]));
  assert.equal(byType.parados.quantidade, 1);
  assert.match(byType.parados.detalhe, /Parado/);
  assert.match(byType.falhas.titulo, /^Bia Lima: 3 falhas/);
  assert.match(byType.falhas.detalhe, /3\.15\.0/);
  assert.equal(byType.retrabalho.produto, 'Caro');
  assert.equal(out.alertas.filter((a) => a.tipo === 'retrabalho').length, 1);
  assert.match(byType.versao.titulo, /1 editor em versão anterior à 3\.15\.1/);
  assert.match(byType.versao.detalhe, /Bia Lima \(3\.15\.0\)/);
  assert.equal(out.kpis.find((k) => k.chave === 'andamento').parados, 1);
});

test('editores, etapas, feedback e versões', () => {
  const D = load();
  const rows = [
    done(1, {etapas_ms: {transcricao: 600000, busca_visual: 1800000}, feedback_etapa: 'busca_visual', versao_app: '3.15.1', falhas: 1}),
    done(2, {etapas_ms: {transcricao: 600000, busca_visual: 600000}, feedback_etapa: 'busca_visual', versao_app: '3.15.1'}),
    done(2, {usuario: 'desconhecido', feedback_etapa: 'voz', versao_app: '3.9.0', falhas: 3}),
  ];
  const out = D.compute(rows, profiles, {periodo: 7}, NOW);
  same(out.editores.map((e) => [e.nome, e.projetos]), [['Ana Souza', 2], ['Editor indisponível', 1]]);
  assert.equal(out.tempo.etapas.find((s) => s.chave === 'busca_visual').minutos, 20);
  assert.equal(out.tempo.gargalo.nome, 'Busca visual');
  same(out.feedback.map((f) => [f.nome, f.quantidade]), [['Busca visual', 2], ['Falas e voz', 1]]);
  same(out.versoes.map((v) => v.versao), ['3.15.1', '3.9.0']);
  assert.equal(out.versoes[1].falhasPorProjeto, 3);
});

test('sem dados e entrega pelo tempo legado', () => {
  const D = load();
  const out = D.compute([], [], {}, NOW);
  assert.equal(out.vazio, true);
  assert.equal(out.periodoVazio, true);
  assert.equal(D.entregue({tempo_ripagem_ms: 0}), true);
  assert.equal(D.entregue({etapa: 'entrega'}), false);
  assert.equal(D.entregue({entregue_em: iso(1)}), true);
  assert.equal(D.formatarDuracao(6120000), '1h 42min');
  assert.equal(D.formatarDuracao(3480000), '58 min');
});

/* DOM mínimo: suficiente para render(); innerHTML é proibido (lança erro). */
function fakeDom() {
  class Node {
    constructor() { this.childNodes = []; this.parentNode = null; }
    append(...items) {
      for (const item of items) {
        const child = typeof item === 'string' ? new Text(item) : item;
        child.parentNode = this;
        this.childNodes.push(child);
      }
    }
    prepend(...items) { const old = this.childNodes; this.childNodes = []; this.append(...items); this.childNodes.push(...old); }
    replaceChildren(...items) { this.childNodes = []; this.append(...items); }
    get textContent() { return this.childNodes.map((c) => c.textContent).join(''); }
    set textContent(value) { this.childNodes = []; if (value !== '') this.append(new Text(String(value))); }
  }
  class Text extends Node { constructor(value) { super(); this.value = value; } get textContent() { return this.value; } }
  class Element extends Node {
    constructor(tag) {
      super(); this.tagName = tag.toUpperCase(); this.attributes = {}; this.style = {}; this.dataset = {}; this.className = '';
      this.listeners = {}; this.hidden = false;
    }
    setAttribute(key, value) { this.attributes[key] = String(value); }
    getAttribute(key) { return this.attributes[key] ?? null; }
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
    get firstChild() { return this.childNodes[0] || null; }
    get lastChild() { return this.childNodes[this.childNodes.length - 1] || null; }
    set innerHTML(value) { throw new Error('innerHTML não deve ser usado: ' + value); }
    get children() { return this.childNodes.filter((c) => c instanceof Element); }
    all() { return this.children.flatMap((c) => [c, ...c.all()]); }
    querySelector(selector) {
      if (selector === ':scope > .eqd-tip') return this.children.find((c) => c.className === 'eqd-tip') || null;
      const cls = /^\.([\w-]+)/.exec(selector);
      return this.all().find((c) => cls && c.className.split(' ').includes(cls[1])) || null;
    }
    focus() {}
    getBoundingClientRect() { return {left: 0, bottom: 0}; }
  }
  class SVGElement extends Element {}
  class Option extends Element { constructor(label, value) { super('option'); this.textContent = label; this.value = value; } }
  const document = {
    createElement: (tag) => new Element(tag),
    createElementNS: (ns, tag) => new SVGElement(tag),
    createTextNode: (value) => new Text(value),
  };
  return {document, Node, SVGElement, Option, Element};
}

test('render escreve nome de produto como texto, nunca como tag', () => {
  const dom = fakeDom();
  const D = load(dom);
  const evil = '<img src=x onerror=alert(1)>';
  const rows = [done(1, {produto_novo: evil, produto_original: '<b>velho</b>'}), open(5, {produto_novo: evil})];
  for (let i = 0; i < 3; i++) rows.push(done(2, {produto_novo: evil, retrabalho_ms: 0}));
  const container = dom.document.createElement('div');
  D.render(container, {reports: rows, profiles: [{id: 'ana', nome: '<script>x</script>', codigo: 'A1'}]});
  assert.equal(container.all().some((node) => node.tagName === 'IMG' || node.tagName === 'SCRIPT'), false);
  const textOut = container.textContent;
  assert.ok(textOut.includes(evil), 'o nome aparece literalmente como texto');
  assert.ok(textOut.includes('<b>velho</b> → ' + evil));
  assert.ok(textOut.includes('<script>x</script>'));
  // Nenhum <b> foi criado a partir do nome: todo <b> contém só texto que não é o produto.
  assert.equal(container.all().filter((n) => n.tagName === 'B').some((n) => n.textContent === 'velho'), false);
});

test('render mostra estado vazio claro', () => {
  const dom = fakeDom();
  const D = load(dom);
  const container = dom.document.createElement('div');
  D.render(container, {reports: [], profiles: []});
  assert.match(container.textContent, /Nenhuma ripagem sincronizada ainda/);
  D.render(container, {reports: [done(200)], profiles: []});
  assert.match(container.textContent, /Nenhum projeto no período selecionado/);
});

test('projeto antigo (iniciado há mais de 30 dias) não vira alerta de parado', () => {
  const D = load();
  const rows = [open(45, {produto_novo: 'Legado'}), open(5, {produto_novo: 'Parado'})];
  const out = D.compute(rows, profiles, {periodo: 90}, NOW);
  const stalled = out.alertas.find((a) => a.tipo === 'parados');
  assert.equal(stalled.quantidade, 1);
  assert.doesNotMatch(stalled.detalhe, /Legado/);
});

test('render mostra o erro de carregamento em vez de ficar carregando', () => {
  const dom = fakeDom();
  const D = load(dom);
  const container = dom.document.createElement('div');
  D.render(container, {reports: [], profiles: [], erro: 'sem rede'});
  assert.match(container.textContent, /Não foi possível carregar os relatórios: sem rede/);
  assert.doesNotMatch(container.textContent, /Carregando/i);
});

test('ciclo com a revisão: alterações por VSL, sem parada e motivos', () => {
  const D = load();
  const rows = [done(1, {qualidade: {paradas: 0, decisoes: 0, retornos: 0, alteracoes: 0}}),
    done(2, {qualidade: {paradas: 1, decisoes: 2, retornos: 1, alteracoes: 3, audio: 1, imagem: 1}}),
    done(3), open(1, {qualidade: {paradas: 1}})];
  const q = D.compute(rows, profiles, {periodo: 7}, NOW).qualidade;
  assert.equal(q.projetos, 2);
  assert.equal(q.alteracoesPorVsl, 1.5);
  assert.equal(q.decisoesPorVsl, 1);
  assert.equal(q.semParada, 0.5);
  same(q.motivos.map((m) => m.chave), ['audio', 'imagem']);
});
