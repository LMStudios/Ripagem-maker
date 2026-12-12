/* Configuração inicial compartilhada pelo painel e pelo fluxo de troca de potes.
   Sugere uma pasta pronta (Documentos/Ripagem Maker): um clique e o editor começa. Escolher outra ou colar o caminho fica como opção. */
(()=>{
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const ICON={
  folder:'<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  audio:'<path d="M3 12h2l2-4 3 9 3-12 3 14 2-7h3"/>',
  takes:'<rect x="3" y="7" width="13" height="11" rx="2"/><path d="m16 11 5-3v9l-5-3"/>',
  xml:'<path d="m8 8-4 4 4 4m8-8 4 4-4 4M13.5 5l-3 14"/>',
 };
 const icon=n=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON[n]}</svg>`;
 const short=p=>String(p||'').replace(/^\/Users\/[^/]+/,'~').replace(/^[A-Z]:\\Users\\[^\\]+/i,'~');
 async function start(){
  let data;try{const r=await fetch('/api/ajustes');if(!r.ok)return;data=await r.json();}catch{return;}
  if(data.configuracao_inicial&&data.pasta_disponivel)return;
  const lost=!!data.pasta_principal,suggested=data.pasta_principal||data.pasta_sugerida||'';
  const dialog=document.createElement('dialog');dialog.className='setup-dialog setup-v2';dialog.setAttribute('aria-labelledby','setup-title');
  dialog.innerHTML=`<span class="setup-eyebrow">${lost?'Pasta indisponível':'Bem-vindo ao Ripagem Maker'}</span>
   <h2 id="setup-title">${lost?'Não encontramos sua pasta de trabalhos':'Onde vamos salvar seus trabalhos?'}</h2>
   <p class="setup-lead">${lost?'Reconecte o disco e tente de novo, ou escolha outro destino. Nada foi apagado.':'Tudo o que o app gerar fica numa pasta só. Você pode trocar depois em Ajustes.'}</p>
   <div class="setup-folder"><span class="setup-folder-icon">${icon('folder')}</span><span class="setup-folder-text"><b>${esc(suggested.split(/[\\/]/).pop()||'Pasta principal')}</b><code id="setup-path-view" title="${esc(suggested)}">${esc(short(suggested))}</code></span></div>
   <ul class="setup-inside" aria-label="O que vai para esta pasta"><li>${icon('audio')}Áudios novos</li><li>${icon('takes')}Takes</li><li>${icon('xml')}XMLs do Premiere</li></ul>
   <div class="setup-actions"><button id="setup-save" class="pri">${lost?'Tentar de novo':'Usar esta pasta e começar'}</button><button id="setup-choose" class="ghost">Escolher outra pasta…</button></div>
   <details class="setup-manual"><summary>Colar o caminho manualmente</summary><label for="setup-path">Caminho completo da pasta</label><input id="setup-path" value="${esc(suggested)}" placeholder="/Users/você/Documents/Ripagem Maker"></details>
   <p id="setup-status" role="status"></p>`;
  document.body.append(dialog);dialog.addEventListener('cancel',e=>e.preventDefault());dialog.showModal();
  const input=dialog.querySelector('#setup-path'),view=dialog.querySelector('#setup-path-view'),name=dialog.querySelector('.setup-folder-text b'),status=dialog.querySelector('#setup-status'),save=dialog.querySelector('#setup-save');
  const show=p=>{view.textContent=short(p);view.title=p;name.textContent=String(p).split(/[\\/]/).filter(Boolean).pop()||'Pasta principal';save.textContent='Usar esta pasta e começar';};
  const pick=p=>{if(!p)return;input.value=p;show(p);status.textContent='';};
  input.addEventListener('input',()=>show(input.value.trim()));
  const listener=e=>pick(e.detail);window.addEventListener('dr-folder-selected',listener);
  dialog.querySelector('#setup-choose').onclick=async()=>{const bridge=window.ripagemDesktop||window.pywebview?.api;try{if(bridge?.choose_folder){const d=await bridge.choose_folder();if(!d.ok)throw Error(d.erro);if(!d.cancelado)pick(d.pasta);}else if(window.webkit?.messageHandlers?.chooseStorage)window.webkit.messageHandlers.chooseStorage.postMessage({});else{dialog.querySelector('.setup-manual').open=true;status.textContent='Neste navegador, cole o caminho completo da pasta.';input.focus();input.select();}}catch(e){status.textContent='Não foi possível escolher a pasta: '+e.message;}};
  save.onclick=async e=>{const path=input.value.trim();if(!path){status.textContent='Escolha a pasta principal antes de continuar.';return;}e.target.disabled=true;status.textContent='Criando a pasta e conferindo a permissão de gravação…';try{const r=await fetch('/api/ajustes',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pasta_principal:path})}),d=await r.json();if(!r.ok)throw Error(d.erro);window.removeEventListener('dr-folder-selected',listener);dialog.close();dialog.remove();document.dispatchEvent(new CustomEvent('ripagem:storage-configured',{detail:d}));}catch(error){status.textContent=error.message;status.classList.add('err');}finally{e.target.disabled=false;}};
  save.focus();
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start);else start();
})();
