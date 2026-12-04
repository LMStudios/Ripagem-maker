/* Tema da interface (Ajustes → Aparência). A escolha fica neste computador e vale
   para o Painel e para a Troca de potes; o <head> de cada página aplica antes de desenhar. */
(() => {
  const KEY = 'rm.tema';
  const THEMES = [
    ['ripagem', 'Ripagem', 'padrão', 'Grafite com destaque violeta.'],
    ['squad', 'Squad', '', 'O visual do Squad Ripagens: vidro, brilhos e degradê violeta → ciano.'],
  ];
  const read = () => { try { return localStorage.getItem(KEY) === 'squad' ? 'squad' : 'ripagem'; } catch (e) { return 'ripagem'; } };
  const apply = theme => { if (theme === 'squad') document.documentElement.dataset.tema = 'squad'; else delete document.documentElement.dataset.tema; };
  const save = theme => { try { localStorage.setItem(KEY, theme); } catch (e) { } apply(theme); };
  window.RMTema = { read, save, apply };
  // Outra janela do app trocou o tema.
  window.addEventListener('storage', e => { if (e.key === KEY) apply(read()); });

  if (typeof routes === 'undefined' || !routes['/ajustes']) return;
  const previous = routes['/ajustes'];
  routes['/ajustes'] = async (...args) => {
    const result = await previous(...args);
    const view = document.getElementById('view');
    if (!view || view.querySelector('#tema-card')) return result;
    const current = read();
    const card = document.createElement('section');
    card.className = 'card'; card.id = 'tema-card';
    card.innerHTML = `<h2>Aparência</h2><p class="mute">Escolha o tema da interface. Muda só as cores e o estilo; projetos e ajustes continuam iguais.</p>
      <div class="tema-opcoes" role="radiogroup" aria-label="Tema">${THEMES.map(([id, name, tag, text]) => `
        <label class="tema-opcao"><input type="radio" name="tema" value="${id}" ${id === current ? 'checked' : ''}>
          <span class="tema-amostra" data-t="${id}" aria-hidden="true"><i></i><b></b></span>
          <span class="tema-nome">${name}${tag ? ` <small>${tag}</small>` : ''}</span>
          <span class="small mute">${text}</span></label>`).join('')}</div>`;
    card.addEventListener('change', e => { if (e.target.name === 'tema') save(e.target.value); });
    (view.querySelector(':scope > .page-h') || view.firstElementChild)?.after(card);
    return result;
  };
})();
