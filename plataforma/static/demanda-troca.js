/* Cole a demanda do copywriter: forma, modo de uso, vantagens e oferta já vêm preenchidos. */
(() => {
  const U = window.SwapUX, $ = id => document.getElementById(id);
  const panel = document.querySelector('.product-form');
  if (!U || !panel) return;
  const box = document.createElement('details');
  box.id = 'demand-swap';
  box.innerHTML = `<summary>Preencher pela demanda</summary>
    <p class="meta">Cole a solicitação como chegou. Linhas reconhecidas: Forma (ex.: gotas → cápsulas), Modo de uso, Descrição, Vantagens (uma por linha com “-”), Forma criticada, Via de uso, Kits (2/3/6 para 1/3/6 (…)), Preço cheio e Dias por frasco. O que faltar vem da ficha salva do produto novo.</p>
    <label>Demanda<textarea id="demand-swap-text" rows="6" maxlength="20000"></textarea></label>
    <button type="button" class="ghost" id="demand-swap-read">Preencher campos</button>
    <p id="demand-swap-status" class="meta" role="status"></p>`;
  panel.querySelector('h3').after(box);
  const set = (id, value) => {
    const field = $(id);
    if (!field || value === undefined || value === null) return;
    field.value = Array.isArray(value) ? value.join('\n') : value;
    field.dispatchEvent(new Event('input', {bubbles:true}));
  };
  $('demand-swap-read').onclick = async () => {
    const status = $('demand-swap-status');
    status.textContent = 'Lendo a demanda…';
    try {
      const d = await U.call('demanda-interpretar', {texto:$('demand-swap-text').value, produto_novo:U.plan?.produto_novo || ''});
      const form = d.forma, filled = [];
      if (form?.ativo) {
        const enabled = $('form-enabled');
        if (!enabled.checked) { enabled.checked = true; enabled.dispatchEvent(new Event('change', {bubbles:true})); }
        set('form-from', form.origem); set('form-to', form.destino);
        if (form.via_uso) set('form-route', form.via_uso);
        set('form-usage-new', form.uso_novo || ''); set('form-description', form.descricao_nova || '');
        set('form-advantages', form.vantagens || []); set('form-rival', form.rival || '');
        filled.push('forma e modo de uso');
      }
      if (d.ofertas && $('offer-demand')) {
        set('offer-demand', d.ofertas.demanda); set('offer-days', d.ofertas.dias_por_frasco || ''); set('offer-full', d.ofertas.preco_cheio || '');
        filled.push('kits e preços');
      }
      const from = d.usou_ficha?.length ? ` Da ficha do produto: ${d.usou_ficha.length} campo(s).` : '';
      status.textContent = (filled.length ? 'Preenchido: ' + filled.join(' e ') + '. Confira e aplique.' : 'Nenhuma troca reconhecida na demanda.') + from + (d.avisos?.length ? ' Atenção: ' + d.avisos.join(' ') : '');
    } catch (error) {
      status.textContent = error.message;
    }
  };
})();
