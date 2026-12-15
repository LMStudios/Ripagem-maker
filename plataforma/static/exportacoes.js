/* Pasta vigiada do Premiere: o vídeo ou o SRT exportado ali é conferido sem enviar arquivo pela tela. */
(() => {
  const R = window.RMJob, $ = id => document.getElementById(id), slot = $('wizard-slot-4');
  if (!R || !slot) return;
  const esc = R.esc;
  const work = () => { try { return folder || ''; } catch (e) { return ''; } };
  const fileUrl = relative => '/files/' + [work(), ...relative.split('/')].map(encodeURIComponent).join('/');
  const POLL_MS = 5000;

  const card = document.createElement('section');
  card.className = 'card';
  card.id = 'watch-exports';
  card.innerHTML = `<h3>Pasta vigiada do Premiere</h3>
   <p class="meta">No Premiere, exporte o vídeo final ou as legendas (.srt) para esta pasta. Quando o arquivo termina de gravar, o app confere o vídeo (produto e valores antigos no áudio e na imagem) e corrige o nome do produto no SRT, preservando os tempos.</p>
   <div id="watch-path"></div>
   <label class="rm-check"><input type="checkbox" id="watch-auto"> Conferir automaticamente o que for exportado aqui</label>
   <ul class="watch-files" id="watch-files" aria-live="polite"></ul>
   <p class="err" id="watch-error" role="alert"></p>`;
  const anchor = $('final-check') || $('final-xml')?.closest('section');
  anchor ? anchor.before(card) : slot.prepend(card);

  const label = {gravando: 'Gravando… aguardando o arquivo terminar', pronto: 'Pronto para conferir', conferindo: 'Conferindo o vídeo…', concluido: 'Concluído', erro: 'Não foi possível concluir'};
  let shownPath = '', timer = null, busy = false, scope = '';

  function row(f) {
    const kind = f.tipo === 'srt' ? 'Legenda' : 'Vídeo';
    let detail = '', actions = '';
    if (f.estado === 'concluido' && f.tipo === 'video') {
      const r = f.resultado || {};
      detail = r.aprovado ? '<span class="rm-ok">✓ Nenhuma menção ao produto antigo encontrada</span>' : `<b>${Number(r.pontos) || 0} ponto(s) para conferir</b>`;
      if (r.relatorio) actions = `<a class="btn sm" href="${fileUrl(r.relatorio)}" target="_blank" rel="noopener">Abrir relatório</a>`;
    } else if (f.estado === 'concluido') {
      const r = f.resultado || {};
      detail = `${Number(r.alterados) || 0} bloco(s) corrigido(s)` + (r.resquicios?.length ? ` · revisar: ${r.resquicios.map(esc).join(', ')}` : ' · nenhum nome antigo restante');
      if (r.arquivo) actions = `<a class="btn sm" download href="${fileUrl(r.arquivo)}?dl=1">Baixar SRT corrigido</a>` + (r.relatorio ? `<a class="btn sm ghost" download href="${fileUrl(r.relatorio)}?dl=1">Relatório</a>` : '');
    } else if (f.estado === 'erro') {
      detail = esc(f.erro || '');
      actions = `<button type="button" class="ghost btn sm" data-watch-run="${esc(f.nome)}">Tentar de novo</button>`;
    } else if (f.estado === 'pronto') {
      actions = `<button type="button" class="btn sm" data-watch-run="${esc(f.nome)}">${f.tipo === 'srt' ? 'Corrigir agora' : 'Conferir agora'}</button>`;
    }
    return `<li data-state="${esc(f.estado)}"><div><b>${esc(f.nome)}</b><span class="meta"> · ${kind} · ${esc(label[f.estado] || f.estado)}</span></div>${detail ? `<div class="meta">${detail}</div>` : ''}${actions ? `<div class="links">${actions}</div>` : ''}</li>`;
  }

  function render(d) {
    if (d.pasta !== shownPath) { shownPath = d.pasta; $('watch-path').innerHTML = R.pathActions(d.pasta, 'Abrir pasta'); }
    $('watch-auto').checked = !!d.automatico;
    $('watch-files').innerHTML = d.arquivos.length ? d.arquivos.map(row).join('') : '<li class="meta">Nenhum arquivo exportado nesta pasta ainda.</li>';
  }

  async function refresh() {
    const current = work();
    if (!current || busy) return;
    if (scope !== current) { scope = current; shownPath = ''; $('watch-files').innerHTML = ''; }
    busy = true;
    try { const d = await R.call('/fatiador/trocas/exportacoes-estado', {folder: current}); if (current === work()) { render(d); $('watch-error').textContent = ''; } }
    catch (e) { $('watch-error').textContent = e.message; }
    finally { busy = false; }
  }

  // Consulta só com um projeto aberto e a janela visível; o arquivo exportado com o app fechado é visto na reabertura.
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(async () => { if (document.visibilityState === 'visible') await refresh(); schedule(); }, POLL_MS);
  }

  $('watch-auto').onchange = async e => {
    try { render(await R.call('/fatiador/trocas/exportacoes-ajustes', {folder: work(), automatico: e.target.checked})); }
    catch (error) { $('watch-error').textContent = error.message; e.target.checked = !e.target.checked; }
  };
  card.addEventListener('click', async e => {
    const button = e.target.closest('[data-watch-run]');
    if (!button) return;
    button.disabled = true;
    try { render(await R.call('/fatiador/trocas/exportacoes-processar', {folder: work(), arquivo: button.dataset.watchRun})); }
    catch (error) { $('watch-error').textContent = error.message; }
    finally { button.disabled = false; }
  });
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') refresh(); });
  RM.on('plano:carregado', () => { refresh(); });
  schedule();
})();
