(() => {
  const key = 'rm.tema';
  const root = document.documentElement;
  let currentTheme;
  const paint = value => {
    currentTheme = value === 'dark' || value === 'squad' ? value : 'light';
    root.dataset.theme = currentTheme === 'light' ? 'light' : 'dark';
    if (currentTheme === 'squad') root.dataset.tema = 'squad';
    else delete root.dataset.tema;
  };
  try { paint(localStorage.getItem(key)); } catch { paint('light'); }

  window.addEventListener('storage', event => {
    if (event.key !== key) return;
    paint(event.newValue);
    const select = document.getElementById('rm-theme');
    if (select) select.value = currentTheme;
  });

  function setTheme(value) {
    paint(value);
    const select = document.getElementById('rm-theme');
    if (select) select.value = currentTheme;
    try { localStorage.setItem(key, currentTheme); } catch { return false; }
    return true;
  }
  window.toggleRipagemTheme = () => setTheme(root.dataset.theme === 'dark' ? 'light' : 'dark');
  window.mountThemeSetting = container => {
    const card = document.createElement('section');
    card.className = 'card';
    card.innerHTML = '<h2>Aparência</h2><label class="f">Tema do aplicativo <select id="rm-theme"><option value="light">Claro</option><option value="dark">Escuro</option><option value="squad">Squad</option></select></label><p class="small mute" role="status"></p>';
    const select = card.querySelector('select');
    select.value = currentTheme;
    select.addEventListener('change', () => {
      card.querySelector('[role="status"]').textContent = setTheme(select.value)
        ? 'Preferência salva neste computador.'
        : 'Tema aplicado nesta janela. A preferência não pôde ser salva.';
    });
    container.after(card);
  };
})();
