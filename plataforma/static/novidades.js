(() => {
  let showing = false;
  async function showUpdate() {
    if (showing) return;
    showing = true;
    try {
      const response = await fetch('/api/versao', {cache: 'no-store'});
      if (!response.ok) return;
      const data = await response.json();
      if (data.reinicio_necessario || !data.novidades?.length) return;
      const key = 'rm.novidades.vista.' + data.versao;
      try { if (localStorage.getItem(key)) return; } catch {}
      const dialog = document.createElement('dialog');
      dialog.className = 'graphite-dialog rm-release-dialog';
      dialog.setAttribute('aria-labelledby', 'rm-release-title');
      dialog.innerHTML = '<h2 id="rm-release-title">O que mudou</h2><p data-version></p><div data-changes></div><button class="btn pri" type="button">Entendi</button>';
      dialog.querySelector('[data-version]').textContent = 'Ripagem Maker ' + data.versao;
      const changes = dialog.querySelector('[data-changes]');
      for (const release of data.novidades) {
        const header = document.createElement('h3');
        header.textContent = release.versao;
        const list = document.createElement('ul');
        for (const change of release.mudancas) {
          const item = document.createElement('li');
          item.textContent = change;
          list.append(item);
        }
        changes.append(header, list);
      }
      dialog.addEventListener('close', () => {
        try { localStorage.setItem(key, '1'); } catch {}
        dialog.remove();
      });
      dialog.querySelector('button').onclick = () => dialog.close();
      document.body.append(dialog);
      dialog.showModal();
    } catch {
      // A abertura do app continua disponível se a consulta de versão falhar.
    }
  }
  if (document.readyState==='loading')document.addEventListener('DOMContentLoaded',showUpdate,{once:true});
  else showUpdate();
})();
