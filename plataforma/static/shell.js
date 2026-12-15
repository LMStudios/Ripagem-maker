/* Ripagem Maker 4 — casca de navegação: barra lateral recolhível com as seções principais.
   A navegação tem um único modo (VSL / Demandas, Ajustes; Ferramentas avulsas só quando usadas): sem paleta de comandos
   nem menus paralelos. Só navegação: não chama rotas de geração, takes ou XML. */
(() => {
 const doc = document, root = doc.documentElement;
 const store = {get: k => { try { return localStorage.getItem(k); } catch (e) { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { } }};
 const ICON_SIDE = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/></svg>';

 const side = doc.querySelector('.side');
 if (!side) return;
 const tools = doc.createElement('div'); tools.className = 'rm-side-tools';
 const collapse = doc.createElement('button'); collapse.type = 'button'; collapse.className = 'rm-collapse'; collapse.innerHTML = ICON_SIDE;
 const sync = () => { const on = root.classList.contains('rm-compact'); collapse.setAttribute('aria-pressed', String(on)); collapse.title = on ? 'Expandir barra lateral' : 'Recolher barra lateral'; collapse.setAttribute('aria-label', collapse.title); };
 collapse.onclick = () => { root.classList.toggle('rm-compact'); store.set('rm.compact', root.classList.contains('rm-compact') ? '1' : '0'); sync(); };
 if (store.get('rm.compact') === '1') root.classList.add('rm-compact');
 sync();
 tools.append(collapse);
 (side.querySelector('.brand') || side.firstChild).after(tools);
 // Dicas para o modo recolhido.
 const nav = side.querySelector('.nav');
 const label = () => nav && nav.querySelectorAll('a').forEach(a => { const t = a.textContent.trim(); if (t && a.title !== t) { a.title = t; a.setAttribute('aria-label', t); } });
 label();
 // Ferramentas avulsas ficam fora da barra por padrão: aparecem quando a pessoa está nelas
 // ou se escolheu mostrá-las em Ajustes → Avançado.
 const toolsLink = nav && nav.querySelector('a[data-r="/ferramentas"]');
 const MAIN = ['/', '/vsl', '/projetos', '/ajustes', '/regras', '/studio', '/equipe'];
 const syncTools = () => {
  if (!toolsLink) return;
  const r = location.hash.replace(/^#/, '').split('?')[0] || '/';
  toolsLink.style.display = MAIN.includes(r) && store.get('rm.ferramentas') !== '1' ? 'none' : '';
 };
 window.addEventListener('hashchange', syncTools);
 window.addEventListener('rm-ferramentas', syncTools);
 syncTools();
})();
