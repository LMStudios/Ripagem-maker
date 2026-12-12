// Comparador antes/depois: a posição da escuta é mantida ao alternar entre A e B.
const assert = require('node:assert/strict');
const {test} = require('node:test');
const {mapTime} = require('../plataforma/static/comparador.js');

const data = {antes_s: 2, trecho_original_s: 1.5, trecho_novo_s: 2.5, depois_s: 2};

test('antes do trecho trocado a posição é a mesma', () => {
  assert.equal(mapTime(1.2, data, 'A', 'B'), 1.2);
  assert.equal(mapTime(2, data, 'B', 'A'), 2);
});

test('dentro do trecho a posição é proporcional', () => {
  assert.equal(mapTime(2.75, data, 'A', 'B'), 3.25);
  assert.equal(mapTime(3.25, data, 'B', 'A'), 2.75);
});

test('depois do trecho a posição desloca pela diferença de duração', () => {
  assert.equal(mapTime(4, data, 'A', 'B'), 5);
  assert.equal(mapTime(5.5, data, 'B', 'A'), 4.5);
  assert.equal(mapTime(mapTime(4.2, data, 'A', 'B'), data, 'B', 'A'), 4.2);
});
