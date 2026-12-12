/* Checagem final do roteiro: forma do produto e valores coerentes antes do XML. */
(() => {
  const U = window.SwapUX, $ = id => document.getElementById(id);
  const controls = $('swap-controls');
  if (!U || !controls) return;
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const time = ms => Math.floor(ms / 60000) + ':' + String(Math.floor(ms / 1000) % 60).padStart(2, '0');
  const panel = document.createElement('section');
  panel.id = 'coherence-map';
  panel.className = 'card';
  panel.innerHTML = `<h3>Checagem final do roteiro</h3>
    <p class="meta">O XML só sai quando esta lista estiver vazia.</p>
    <div class="help-row"><button type="button" class="ghost" id="coherence-refresh">Conferir agora</button><p id="coherence-status" class="meta" role="status"></p></div>
    <div id="coherence-list"></div>
    <details class="help-more"><summary>Como funciona</summary><p class="meta">Confere o vídeo inteiro (falas aprovadas + trechos originais): a forma do produto nunca pode ser criticada, a forma antiga não pode aparecer como o produto e os valores precisam bater com a oferta nova.</p><p id="coherence-learning" class="meta"></p></details>`;
  controls.before(panel);
  let timer = null, busy = false, last = '';

  async function load() {
    if (busy || !U.plan) return;
    busy = true;
    $('coherence-refresh').disabled = true;
    try {
      const report = await U.call('coerencia-estado');
      render(report);
      const learning = await U.call('aprendizado-estado').catch(() => null);
      const form = learning?.forma;
      $('coherence-learning').textContent = form && form.taxa_correcao !== null
        ? `Aprendizado: o editor corrigiu ${Math.round(form.taxa_correcao * 100)}% das sugestões de forma (${form.aceitas + form.corrigidas} decisões registradas neste computador).`
        : '';
      const cls = learning?.classificador;
      if (cls) $('coherence-learning').textContent += ` Classificador local: ${cls.ativo ? 'ativo' : `aguardando correções (${cls.exemplos_editor} de ${cls.minimo_editor})`} · prova fixa: regras acertam ${Math.round((cls.prova.regras_prova || 0) * 100)}% de ${cls.prova.frases_prova} frases.`;
    } catch (error) {
      $('coherence-status').textContent = /desconhecida/.test(error.message) ? 'Atualize o Ripagem Maker para usar a checagem final.' : error.message;
    } finally {
      busy = false;
      $('coherence-refresh').disabled = false;
    }
  }

  function render(report) {
    if (report.indisponivel) {
      $('coherence-status').textContent = 'A checagem final começa quando a transcrição estiver pronta.';
      $('coherence-list').innerHTML = '';
      return;
    }
    const pending = report.pendencias || [], done = (report.itens || []).filter(i => i.ignorado);
    const scope = [report.forma_produto ? 'forma do produto' : '', report.checa_valores ? 'valores da oferta' : ''].filter(Boolean).join(' e ');
    $('coherence-status').textContent = !scope
      ? 'Sem forma do produto nem oferta nova definidas: nada a conferir ainda.'
      : pending.length ? `${pending.length} trecho(s) incoerente(s) — conferindo ${scope}.` : `Tudo coerente — conferindo ${scope}.`;
    $('coherence-list').innerHTML = [...pending, ...done].map(i => `<div class="ux-toast" data-coherence="${esc(i.id)}">
        <b>${time(i.inicio_ms)} · ${i.fonte === 'fala' ? 'fala aprovada' : 'trecho original'}${i.ignorado ? ' · conferido' : ''}</b>
        <p>${esc(i.texto)}</p><p class="meta">${esc(i.motivo)}</p>
        <button type="button" class="ghost" data-ignore="${i.ignorado ? 'false' : 'true'}">${i.ignorado ? 'Voltar a conferir' : 'Marcar como conferido'}</button>
      </div>`).join('');
  }

  panel.addEventListener('click', async event => {
    const button = event.target.closest('[data-ignore]');
    if (!button || busy) return;
    const id = button.closest('[data-coherence]').dataset.coherence, ignore = button.dataset.ignore === 'true';
    const reason = ignore ? prompt('Por que este trecho está correto? (opcional)') : '';
    if (ignore && reason === null) return;
    busy = true;
    try { render(await U.call('coerencia-ignorar', {id, ignorar:ignore, motivo:reason || ''})); }
    catch (error) { $('coherence-status').textContent = error.message; }
    finally { busy = false; }
  });
  $('coherence-refresh').onclick = load;
  document.addEventListener('swap:render', () => {
    // Recalcula só quando as falas mudam, sem disparar a cada redesenho.
    const key = JSON.stringify((U.plan?.itens || []).map(r => [r.id, r.novo, r.aprovado]));
    if (key === last) return;
    last = key;
    clearTimeout(timer);
    timer = setTimeout(load, 1500);
  });
})();
