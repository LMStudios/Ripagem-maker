/* Troca de potes aberta por "Começar ripagem" numa demanda do Squad (?squad=<task>):
   seleciona a VSL já baixada no app. O servidor usa o arquivo local; nada é reenviado pelo navegador. */
(() => {
  const task = new URLSearchParams(location.search).get('squad');
  if (!task || !/^[0-9a-f-]{36}$/i.test(task) || typeof pick !== 'function') return;
  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const drop = document.getElementById('drop');
  const note = document.createElement('p');
  note.className = 'squad-fatiador'; note.setAttribute('role', 'status');
  note.textContent = 'Carregando a VSL da demanda do Squad…';
  drop?.before(note);
  fetch(`/api/squad/task/${task}/material`).then(async r => {
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw Error(d.erro || 'Não encontrei o material desta demanda.');
    if (!pick({ name: d.arquivo, size: d.tamanho, squadTask: task })) throw Error('Aguarde a tarefa atual terminar e abra a demanda de novo.');
    note.innerHTML = `<b>Demanda do Squad:</b> ${esc(d.task || '')}<br>Arquivo baixado: ${esc(d.arquivo)} (${Math.max(.1, d.tamanho / 1048576).toFixed(1)} MB). Confira os dados e clique em Começar ripagem.`;
  }).catch(error => {
    note.innerHTML = `${esc(error.message)} <a href="/#/squad">Voltar às demandas do Squad</a>`;
  });
})();
