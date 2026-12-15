// Painel de produtividade: agregação dos relatórios filtrados (equipe-painel.js).
const assert = require('node:assert/strict');
const {test} = require('node:test');
const P = require('../plataforma/static/equipe-painel.js');

const MIN = 60000;
const reports = [
  {usuario: 'a', atualizado_em: '2026-11-02T12:00:00', tempo_ripagem_ms: 40 * MIN, espera_ms: 10 * MIN, retrabalho_ms: 2 * MIN, falhas: 1, medicao_completa: true, etapas_ms: {transcricao: 5 * MIN, voz: 3 * MIN}},
  {usuario: 'a', atualizado_em: '2026-11-04T12:00:00', tempo_ripagem_ms: 60 * MIN, espera_ms: 20 * MIN, retrabalho_ms: null, falhas: 0, medicao_completa: false, etapas_ms: {transcricao: 7 * MIN}},
  {usuario: 'b', atualizado_em: '2026-11-18T12:00:00', tempo_ripagem_ms: 90 * MIN, espera_ms: null, retrabalho_ms: 0, falhas: 0, medicao_completa: true, pendencias_visuais: 2, etapas_ms: {}},
];

test('mediana ignora valores ausentes', () => {
  assert.equal(P.median([3, null, 1, 2]), 2);
  assert.equal(P.median([4, 1, 3, 2]), 2.5);
  assert.equal(P.median([null]), null);
});

test('semana começa na segunda-feira e semanas vazias entram com zero', () => {
  assert.equal(P.weekStart('2026-11-08T23:00:00'), '2026-11-02');
  assert.equal(P.weekStart('2026-11-09T00:30:00'), '2026-11-09');
  const data = P.summarize(reports, new Map([['a', 'Ana'], ['b', 'Bruno']]));
  assert.deepEqual(data.semanas.map((w) => [w.semana, w.ripagens]), [['2026-11-02', 2], ['2026-11-09', 0], ['2026-11-16', 1]]);
  assert.equal(data.semanas[0].tempo_mediano_ms, 50 * MIN);
});

test('números do painel e ranking por editor', () => {
  const data = P.summarize(reports, new Map([['a', 'Ana'], ['b', 'Bruno']]));
  assert.equal(data.ripagens, 3);
  assert.equal(data.tempo_mediano_ms, 60 * MIN);
  assert.equal(data.parciais, 1);
  assert.equal(data.espera_share, 30 / 100);
  assert.equal(data.retrabalho_ms, 2 * MIN);
  assert.equal(data.com_falha, 1);
  assert.equal(data.pendencias, 1);
  assert.deepEqual(data.editores.map((e) => [e.nome, e.ripagens, e.tempo_mediano_ms]), [['Bruno', 1, 90 * MIN], ['Ana', 2, 50 * MIN]]);
  assert.deepEqual(data.etapas.map((s) => [s.id, s.total_ms, s.ripagens]), [['transcricao', 12 * MIN, 2], ['voz', 3 * MIN, 1]]);
});

test('editor removido aparece como indisponível e formato curto de tempo', () => {
  assert.equal(P.summarize([{usuario: 'x', atualizado_em: '2026-11-02', tempo_ripagem_ms: 1}]).editores[0].nome, 'Editor indisponível');
  assert.equal(P.short(45 * 1000), '45 s');
  assert.equal(P.short(42 * MIN), '42 min');
  assert.equal(P.short(125 * MIN), '2 h 05');
  assert.equal(P.short(null), '—');
});
