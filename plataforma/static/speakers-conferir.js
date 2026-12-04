/* Conferir speakers: tabela única com o trecho original ao lado da frase, para aprovar ou trocar o speaker sem rolar a lista. */
(() => {
 const U=window.SwapUX,$=id=>document.getElementById(id),nav=document.querySelector('.ux-speech-stages');if(!U||!nav)return;
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const fmt=ms=>{const s=Math.max(0,Math.round(ms/1000));return Math.floor(s/60)+':'+String(s%60).padStart(2,'0');};
 const button=document.createElement('button');button.className='ghost';button.id='speech-speakers';button.type='button';nav.append(button);
 const panel=document.createElement('section');panel.className='card sp-check';panel.id='speaker-check';panel.hidden=true;nav.after(panel);
 const pending=()=>(U.plan?.itens||[]).filter(r=>r.speaker==='A_CONFIRMAR'||r.speaker_pendente);
 let open=false,busy=false;
 async function save(items,status){
  if(busy||U.busy)return;busy=true;status.textContent='Salvando…';
  try{if(U.flushDraft&&await U.flushDraft()===false)throw Error('Não foi possível salvar os textos.');await U.save();U.acceptPlan(await U.call('salvar',{itens:items}));status.textContent='';}
  catch(e){status.textContent=e.message;}finally{busy=false;render();}
 }
 function render(){
  const rows=pending(),all=U.plan?.itens||[];
  button.innerHTML='<span>3.0</span> Conferir speakers'+(rows.length?' <b class="sp-count">'+rows.length+'</b>':'');
  button.classList.toggle('ghost',!open);button.setAttribute('aria-current',open?'step':'false');
  panel.hidden=!open;if(!open)return;
  const speakers=(U.plan?.speakers||[]).filter(s=>s!=='A_CONFIRMAR');
  const suggested=rows.filter(r=>r.speaker_sugerido&&speakers.includes(r.speaker_sugerido));
  panel.innerHTML=`<div class="sp-head"><div><h3>Conferir speakers</h3><p class="meta">Ouça o trecho original de cada frase e confirme quem fala. ${rows.length?rows.length+' frase(s) a conferir.':'Nenhum speaker pendente.'}</p></div>${suggested.length?`<button type="button" data-sp-all>Aceitar as ${suggested.length} sugestões</button>`:''}</div><p class="meta" data-sp-status role="status"></p>`+
   (rows.length?`<div class="sp-table" role="table">${rows.map(r=>{const n=all.indexOf(r)+1;return `<div class="sp-row" role="row" data-sp-row="${esc(r.id)}"><div class="sp-num">#${n}<span class="meta">${fmt(r.inicio_ms)}–${fmt(r.fim_ms)}</span></div><div class="sp-audio">${r.original_audio?`<span data-audio-placeholder="${url(r.original_audio)}"></span>`:'<span class="meta">Sem trecho original preparado.</span>'}<p class="sp-text"><b>Original:</b> ${esc(r.original)}</p></div><div class="sp-new"><p class="sp-text"><b>Frase nova:</b> ${esc(r.novo)}</p>${r.speaker_aviso?`<p class="meta">${esc(r.speaker_aviso)}</p>`:''}</div><div class="sp-pick"><label>Speaker<select data-sp-speaker>${r.speaker==='A_CONFIRMAR'?'<option value="A_CONFIRMAR" selected>Escolha…</option>':''}${speakers.map(s=>`<option value="${esc(s)}" ${s===r.speaker?'selected':''}>Speaker ${esc(s)}${s===r.speaker_sugerido?' · sugerido':''}</option>`).join('')}</select></label><button type="button" data-sp-ok>Confirmar</button></div></div>`;}).join('')}</div>`:'');
  const status=panel.querySelector('[data-sp-status]');
  panel.querySelector('[data-sp-all]')?.addEventListener('click',()=>save(suggested.map(r=>({id:r.id,speaker:r.speaker_sugerido,confirmar_speaker:true})),status));
  panel.querySelectorAll('[data-sp-row]').forEach(line=>line.querySelector('[data-sp-ok]').onclick=()=>{const speaker=line.querySelector('[data-sp-speaker]').value;if(speaker==='A_CONFIRMAR'){status.textContent='Escolha o speaker da frase.';return;}save([{id:line.dataset.spRow,speaker,confirmar_speaker:true}],status);});
 }
 button.onclick=()=>{open=!open;render();if(open)panel.scrollIntoView({block:'start',behavior:'smooth'});};
 ['speech-texts','speech-generate','speech-listen'].forEach(id=>$(id)?.addEventListener('click',()=>{if(open){open=false;render();}}));
 document.addEventListener('swap:render',()=>{if(!busy)render();});
 render();
})();
