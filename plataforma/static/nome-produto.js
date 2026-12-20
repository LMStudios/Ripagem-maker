/* Cartão único "Confirme o produto antigo": o mesmo na tela da VSL (esteira) e no fluxo manual.
   O servidor manda a sugestão salva (nome, grafias da transcrição, exemplos). O editor confere,
   marca as grafias que também são o produto e clica em um botão só: "Confirmar e buscar". */
(() => {
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const clock = ms => { const s = Math.max(0, Math.floor((Number(ms) || 0) / 1000)); return String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0'); };
  const times = n => n + ' ' + (n === 1 ? 'vez' : 'vezes');
  // Mesma ideia de mencoes.compact: sem maiúsculas, acentos, espaços e pontuação.
  const compact = value => String(value ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]/g, '');
  // Um botão de grupo busca todas as grafias que o detector juntou (ex.: Arigami, Origami e Erigami).
  const values = c => [c.texto, ...(c.grupo || [])];
  const list = names => names.length > 1 ? names.slice(0, -1).join(', ') + ' e ' + names[names.length - 1] : names[0] || '';

  function explain(s) {
    const heard = s.ouvido;
    if (s.origem === 'demanda') {
      const who = s.fonte === 'task' ? 'A task diz' : 'Você informou';
      if (heard?.nome) return `${who} <b>${esc(s.nome)}</b>, mas a transcrição escreveu <b>${esc(heard.nome)}</b> ${times(heard.mencoes || 0)}.`;
      return `${who} <b>${esc(s.nome)}</b>, mas a transcrição não escreveu esse nome. Confira antes de buscar as frases.`;
    }
    if (s.origem === 'atual') return s.nome ? `O app procura <b>${esc(s.nome)}</b> nas falas: a transcrição escreveu esse nome ${times(s.mencoes || 0)}. Se o nome estiver errado, corrija e confirme para buscar as frases de novo.`
      : 'Confira o nome e as grafias antes de buscar as frases de novo.';
    if (!s.nome) return 'O app não achou o nome do produto na VSL. Escreva o nome para buscar as frases.';
    return 'O app ouviu este nome na VSL. Confira antes de buscar as frases.';
  }

  function example(e) {
    const parts = Array.isArray(e.partes) && e.partes.length ? e.partes : [[e.texto || '', false]];
    return `<li><span class="rm-name-time">${clock(e.inicio_ms)}</span> ${parts.map(([text, hit]) => hit ? `<mark>${esc(text)}</mark>` : esc(text)).join('')}</li>`;
  }

  // button=false: a tela da VSL já mostra o botão principal na barra de ações (mesmo rótulo).
  function chip(c, name) {
    const names = values(c);
    // O nome sugerido também é um botão: fica escondido enquanto o campo mostra esse mesmo nome e aparece
    // (marcado) quando o editor corrige o nome, para a busca continuar achando o que a transcrição escreveu.
    const same = compact(c.texto) === compact(name);
    const tip = names.length > 1 ? `Marcado: o app também busca e troca ${list(names)}.` : 'Marcado: o app também busca e troca esta grafia.';
    return `<label class="rm-name-chip" data-ajuda="${esc(tip)}"${same ? ' hidden' : ''}><input type="checkbox" data-name-chip value="${esc(names.join(', '))}" ${c.marcada ? 'checked' : ''}><span>${esc(c.texto)}${names.length > 1 ? ` <small>+${names.length - 1}</small>` : ''}${c.mencoes ? ` <small>${c.mencoes}×</small>` : ''}</span></label>`;
  }

  function html(s, {button = true} = {}) {
    s = s || {};
    const chips = s.opcoes || [];
    const visible = chips.filter(c => compact(c.texto) !== compact(s.nome));
    const examples = [...(s.ouvido?.exemplos || []), ...(s.exemplos || [])].slice(0, 3);
    return `<section class="rm-name-card" data-name-card>
      <h3>Confirme o produto antigo</h3>
      <p class="rm-name-why">${explain(s)}</p>
      <label class="f">Nome do produto<input data-name-input data-field="nome" maxlength="80" autocomplete="off" spellcheck="false" value="${esc(s.nome || '')}"></label>
      ${chips.length ? `<div data-name-chips-box${visible.length ? '' : ' hidden'}><p class="rm-name-label">A transcrição também escreveu:</p>
      <div class="rm-name-chips" role="group" aria-label="Grafias que também são o produto">${chips.map(c => chip(c, s.nome)).join('')}</div></div>` : ''}
      <details class="rm-name-more"><summary>Outra grafia</summary><label class="f">Escreva como a transcrição escreveu (ex.: Eri gummy). Separe por vírgula.<input data-name-extra data-field="grafia_extra" maxlength="300" autocomplete="off" spellcheck="false"></label></details>
      ${examples.length ? `<ul class="rm-name-examples">${examples.map(example).join('')}</ul>` : ''}
      ${button ? '<button type="button" class="btn pri" data-name-confirm>Confirmar e buscar</button><p class="meta" role="status" data-name-status></p>' : ''}
    </section>`;
  }

  function read(root) {
    const card = root?.matches?.('[data-name-card]') ? root : root?.querySelector('[data-name-card]');
    if (!card) throw Error('Atualize a tela e confirme o nome do produto.');
    const input = card.querySelector('[data-name-input]');
    const nome = input.value.trim().replace(/\s+/g, ' ');
    if (nome.length < 2 || nome.length > 80) { input.focus(); throw Error('Escreva o nome do produto antigo (2 a 80 caracteres).'); }
    const grafias = [...card.querySelectorAll('[data-name-chip]:checked')].flatMap(node => node.value.split(/\s*,\s*/))
      .filter(value => value && compact(value) !== compact(nome));
    for (const extra of (card.querySelector('[data-name-extra]')?.value || '').split(/[,;\n]+/)) if (extra.trim()) grafias.push(extra.trim());
    return {nome, grafias};
  }

  // A tela pode se redesenhar sozinha: as marcações do editor não podem sumir.
  function snapshot(root) {
    const card = root?.querySelector?.('[data-name-card]');
    return card ? Object.fromEntries([...card.querySelectorAll('[data-name-chip]')].map(node => [node.value, node.checked])) : null;
  }
  function restore(root, marks) {
    for (const node of marks ? root?.querySelectorAll?.('[data-name-chip]') || [] : []) if (node.value in marks) node.checked = marks[node.value];
    sync(root);
  }

  // Esconde o botão da grafia que está no campo "Nome do produto" (é o próprio nome) e mostra os outros.
  function sync(root) {
    const card = root?.matches?.('[data-name-card]') ? root : root?.querySelector?.('[data-name-card]');
    const input = card?.querySelector('[data-name-input]');
    if (!input) return;
    const typed = compact(input.value);
    let shown = 0;
    for (const node of card.querySelectorAll('[data-name-chip]')) {
      const hide = compact(node.value.split(',')[0]) === typed;
      node.closest('label').hidden = hide;
      shown += hide ? 0 : 1;
    }
    const box = card.querySelector('[data-name-chips-box]');
    if (box) box.hidden = !shown;
  }
  globalThis.document?.addEventListener?.('input', event => {
    if (event.target?.matches?.('[data-name-input]')) sync(event.target.closest('[data-name-card]'));
  });

  window.RMNomeProduto = {html, read, explain, snapshot, restore, sync};
})();
