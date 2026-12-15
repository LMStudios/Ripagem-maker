/* Comparador antes/depois de cada troca: o mesmo trecho com o áudio original (A) e com a fala nova (B),
   com alguns segundos de contexto, alternando sem perder o ponto da escuta. */
(() => {
  // Posição equivalente na outra versão: igual antes da troca, proporcional dentro dela, deslocada depois.
  function mapTime(t, data, from, to) {
    const span = {A: data.trecho_original_s, B: data.trecho_novo_s};
    if (t <= data.antes_s) return t;
    if (t < data.antes_s + span[from]) return data.antes_s + (t - data.antes_s) / span[from] * span[to];
    return t - span[from] + span[to];
  }
  if (typeof module !== 'undefined') module.exports = {mapTime};
  const U = typeof window !== 'undefined' && window.SwapUX;
  if (!U) return;
  const cache = new Map();
  const clock = (s) => { s = Math.max(0, s || 0); return Math.floor(s / 60) + ':' + (s % 60).toFixed(1).padStart(4, '0'); };

  function player(container, data) {
    const box = container.querySelector('.ab-player');
    // Os dois áudios ficam no documento para os demais players saberem quando a comparação toca.
    const audio = {A: document.createElement('audio'), B: document.createElement('audio')};
    audio.A.src = url(data.original);
    audio.B.src = url(data.troca);
    box.append(audio.A, audio.B);
    const play = box.querySelector('[data-ab-play]'), seek = box.querySelector('input[type=range]'), time = box.querySelector('[data-ab-time]');
    const status = box.querySelector('[data-ab-status]');
    let side = 'B';
    for (const a of Object.values(audio)) { a.preload = 'auto'; a.disableRemotePlayback = true; }
    const length = (s) => s === 'A' ? data.antes_s + data.trecho_original_s + data.depois_s : data.antes_s + data.trecho_novo_s + data.depois_s;
    function band() {
      const total = length(side), span = side === 'A' ? data.trecho_original_s : data.trecho_novo_s;
      seek.style.setProperty('--ab-from', (data.antes_s / total * 100) + '%');
      seek.style.setProperty('--ab-to', ((data.antes_s + span) / total * 100) + '%');
      seek.max = total.toFixed(3);
    }
    function paint() {
      const a = audio[side];
      for (const b of box.querySelectorAll('[data-ab-side]')) {
        const on = b.dataset.abSide === side;
        b.setAttribute('aria-pressed', String(on));
        b.classList.toggle('pri', on);
      }
      play.textContent = a.paused ? 'Ouvir' : 'Pausar';
      seek.value = a.currentTime;
      time.textContent = clock(a.currentTime) + ' / ' + clock(length(side));
    }
    function choose(next) {
      if (next === side) return;
      const from = audio[side], to = audio[next], playing = !from.paused;
      to.currentTime = Math.min(length(next), mapTime(from.currentTime, data, side, next));
      from.pause();
      side = next;
      band();
      if (playing) to.play().catch(() => {});
      paint();
    }
    async function toggle() {
      const a = audio[side];
      if (!a.paused) { a.pause(); return; }
      if (a.ended || a.currentTime >= length(side) - .05) a.currentTime = 0;
      try { await a.play(); status.textContent = ''; } catch (error) { status.textContent = 'Não foi possível tocar a comparação. Tente novamente.'; }
    }
    function stopAll() { for (const a of Object.values(audio)) a.pause(); paint(); }
    for (const a of Object.values(audio)) {
      a.addEventListener('timeupdate', paint);
      a.addEventListener('play', paint);
      a.addEventListener('pause', paint);
      a.addEventListener('ended', paint);
      a.addEventListener('error', () => { status.textContent = 'Não foi possível carregar a comparação.'; });
    }
    box.querySelectorAll('[data-ab-side]').forEach((b) => { b.onclick = () => choose(b.dataset.abSide); });
    play.onclick = toggle;
    seek.oninput = () => { audio[side].currentTime = Number(seek.value) || 0; paint(); };
    // Atalhos com o foco no comparador: A/B escolhem a versão, espaço alterna tocar e pausar.
    box.addEventListener('keydown', (event) => {
      const key = event.key.toLowerCase();
      if (key === 'a' || key === 'b') { choose(key.toUpperCase()); event.preventDefault(); }
      else if (key === ' ' && event.target.tagName !== 'BUTTON') { toggle(); event.preventDefault(); }
    });
    // Outro áudio ou vídeo começou (inclusive outra comparação): esta pausa.
    const section = box.closest('.ab-compare');
    const others = (event) => {
      if (!section.isConnected) { document.removeEventListener('play', others, true); stopAll(); return; }
      if (!box.contains(event.target)) stopAll();
    };
    document.addEventListener('play', others, true);
    band();
    paint();
    return {stop: stopAll, audio};
  }

  function mount() {
    if (!U.plan) return;
    document.querySelectorAll('[data-swap-row]').forEach((card) => {
      const row = U.plan.itens.find((r) => r.id === card.dataset.swapRow);
      const fit = row?.audio?.fit;
      if (!fit || card.querySelector('.ab-compare')) return;
      const section = document.createElement('section');
      section.className = 'ab-compare';
      section.innerHTML = `<button type="button" class="ghost" data-ab-open aria-expanded="false">Comparar antes e depois no contexto</button>
        <div class="ab-player" hidden tabindex="-1">
          <div class="ab-head">
            <div class="ab-sides" role="group" aria-label="Versão">
              <button type="button" class="ghost sm" data-ab-side="A" aria-pressed="false">A · Original</button>
              <button type="button" class="ghost sm" data-ab-side="B" aria-pressed="true">B · Com a troca</button>
            </div>
            <button type="button" class="ghost sm" data-ab-play>Ouvir</button>
            <span class="ab-time" data-ab-time>0:00.0</span>
          </div>
          <input type="range" min="0" step="0.01" value="0" aria-label="Posição na comparação">
          <p class="meta">A faixa destacada é o trecho trocado. Troque entre A e B durante a escuta: a posição é mantida. Atalhos: A, B e espaço.</p>
          <p class="meta" data-ab-status role="status"></p>
        </div>`;
      const anchor = card.querySelector('[data-swap-audio]') || card.querySelector('.audio-regenerate');
      if (anchor) anchor.after(section); else card.append(section);
      const open = section.querySelector('[data-ab-open]'), box = section.querySelector('.ab-player');
      open.onclick = async () => {
        if (!box.hidden) { box.hidden = true; open.setAttribute('aria-expanded', 'false'); section.player?.stop(); return; }
        const key = row.id + '|' + fit + '|' + (U.plan.modo_duracao || 'fixo');
        open.disabled = true;
        open.textContent = 'Preparando comparação…';
        try {
          if (!cache.has(key)) cache.set(key, U.call('comparar-troca', {id: row.id}));
          const data = await cache.get(key);
          if (!section.isConnected) return;
          section.player = player(section, data);
          box.hidden = false;
          open.setAttribute('aria-expanded', 'true');
          box.focus();
        } catch (error) {
          cache.delete(key);
          box.hidden = false;
          box.querySelector('[data-ab-status]').textContent = error.message;
        } finally {
          open.disabled = false;
          open.textContent = 'Comparar antes e depois no contexto';
        }
      };
    });
  }

  document.addEventListener('swap:render', mount);
  mount();
})();
