/* Conferir speakers: tabela única com o trecho original ao lado da frase, para aprovar ou trocar o speaker sem rolar a lista. */
(() => {
 const U=window.SwapUX,$=id=>document.getElementById(id),nav=document.querySelector('.ux-speech-stages');if(!U||!nav)return;
 const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const fmt=ms=>{const s=Math.max(0,Math.round(ms/1000));return Math.floor(s/60)+':'+String(s%60).padStart(2,'0');};
 const button=document.createElement('button');button.className='ghost';button.id='speech-speakers';button.type='button';nav.append(button);
 const panel=document.createElement('section');panel.className='card sp-check';panel.id='speaker-check';panel.hidden=true;nav.after(panel);
 const pending=()=>(U.plan?.itens||[]).filter(r=>r.speaker==='A_CONFIRMAR'||r.speaker_pendente);
 let open=false,busy=false;
 const sample=s=>{if(!s||s==='A_CONFIRMAR')return '<p class="meta">Escolha um speaker para ouvir a amostra.</p>';const a=U.plan?.samples?.[s];return a?.arquivo?`<b>Speaker ${esc(s)}</b><span data-audio-placeholder="${url(a.arquivo)}"></span>`:`<p class="meta">Speaker ${esc(s)} ainda sem amostra. Prepare as amostras em 3.2 para comparar.</p>`;};
 async function save(items,status){
  if(busy||U.busy)return;busy=true;status.textContent='Salvando…';
  try{if(U.flushDraft&&await U.flushDraft()===false)throw Error('Não foi possível salvar os textos.');await U.save();U.acceptPlan(await U.call('salvar',{itens:items}));status.textContent='';}
  catch(e){status.textContent=e.message;return;}finally{busy=false;}
  render();
 }
 // Ações em lote: as trocas de speaker costumam vir em sequência (um depoimento inteiro, um narrador novo).
 function bulk(status){
  const bar=panel.querySelector('[data-sp-bulk]');if(!bar)return;
  const boxes=[...panel.querySelectorAll('[data-sp-sel]')],all=bar.querySelector('[data-sp-sel-all]'),count=bar.querySelector('[data-sp-sel-count]');
  const keep=bar.querySelector('[data-sp-bulk-keep]'),apply=bar.querySelector('[data-sp-bulk-apply]'),pick=bar.querySelector('[data-sp-bulk-speaker]'),name=bar.querySelector('[data-sp-bulk-new]');
  const chosen=()=>boxes.filter(b=>b.checked).map(b=>b.closest('[data-sp-row]'));
  let last=-1;
  const sync=()=>{const n=chosen().length;all.checked=n===boxes.length;all.indeterminate=n>0&&n<boxes.length;count.textContent=n?n+' selecionada(s)':'Nenhuma selecionada · Shift+clique marca uma sequência';keep.disabled=apply.disabled=!n;boxes.forEach(b=>b.closest('[data-sp-row]').classList.toggle('sp-selected',b.checked));};
  boxes.forEach((b,i)=>b.addEventListener('click',e=>{if(e.shiftKey&&last>=0){const a=Math.min(last,i),z=Math.max(last,i);for(let k=a;k<=z;k++)boxes[k].checked=b.checked;}last=i;sync();}));
  all.onchange=()=>{boxes.forEach(b=>b.checked=all.checked);sync();};
  pick.onchange=()=>{name.hidden=pick.value!=='__novo';if(!name.hidden)name.focus();};
  keep.onclick=()=>{
   const lines=chosen(),missing=lines.filter(l=>['A_CONFIRMAR','__novo'].includes(l.querySelector('[data-sp-speaker]').value));
   if(missing.length){status.textContent=missing.length+' frase(s) selecionada(s) ainda sem speaker escolhido. Escolha na linha ou use Aplicar às selecionadas.';missing[0].scrollIntoView({block:'center'});return;}
   save(lines.map(l=>({id:l.dataset.spRow,speaker:l.querySelector('[data-sp-speaker]').value,confirmar_speaker:true})),status);
  };
  apply.onclick=async()=>{
   const ids=chosen().map(l=>l.dataset.spRow);
   if(pick.value!=='__novo')return save(ids.map(id=>({id,speaker:pick.value,confirmar_speaker:true})),status);
   const value=name.value.trim();if(!/^[\w -]{1,40}$/.test(value)){status.textContent='Dê um nome ao novo speaker (letras, números, espaço, - ou _).';name.focus();return;}
   if(busy||U.busy)return;busy=true;status.textContent='Criando speaker '+value+'…';
   try{if(U.flushDraft&&await U.flushDraft()===false)throw Error('Não foi possível salvar os textos.');await U.save();U.acceptPlan(await U.call('speaker-confirmar',{ids,speaker:value}));status.textContent='';}
   catch(e){status.textContent=e.message;return;}finally{busy=false;}
   render();
  };
  sync();
 }
 function render(){
  const rows=pending(),all=U.plan?.itens||[];
  button.innerHTML='Conferir speakers'+(rows.length?' <b class="sp-count">'+rows.length+'</b>':'');
  button.classList.toggle('ghost',!open);button.setAttribute('aria-current',open?'step':'false');
  panel.hidden=!open;if(!open)return;
  const speakers=(U.plan?.speakers||[]).filter(s=>s!=='A_CONFIRMAR');
  const suggested=rows.filter(r=>r.speaker_sugerido&&speakers.includes(r.speaker_sugerido));
  panel.innerHTML=`<div class="sp-head"><div><h3>Conferir speakers</h3><p class="meta">Ouça o trecho original de cada frase e confirme quem fala. ${rows.length?rows.length+' frase(s) a conferir.':'Nenhum speaker pendente.'}</p></div>${suggested.length?`<button type="button" data-sp-all>Aceitar as ${suggested.length} sugestões</button>`:''}</div><p class="meta" data-sp-status role="status"></p>`+
   (rows.length>1?`<div class="sp-bulk" data-sp-bulk><label class="sp-sel"><input type="checkbox" data-sp-sel-all> Selecionar todas</label><span class="meta" data-sp-sel-count></span><button type="button" class="ghost" data-sp-bulk-keep disabled>Confirmar como estão</button><label class="sp-bulk-pick">Ou trocar para <select data-sp-bulk-speaker>${speakers.map(s=>`<option value="${esc(s)}">Speaker ${esc(s)}</option>`).join('')}<option value="__novo">Novo speaker…</option></select></label><input data-sp-bulk-new placeholder="Nome do novo speaker" maxlength="40" hidden><button type="button" data-sp-bulk-apply disabled>Aplicar às selecionadas</button></div>`:'')+
   (rows.length?`<div class="sp-table" role="table">${rows.map(r=>{const n=all.indexOf(r)+1,current=r.speaker==='A_CONFIRMAR'?(r.speaker_sugerido||'A_CONFIRMAR'):r.speaker;return `<div class="sp-row" role="row" data-sp-row="${esc(r.id)}"><div class="sp-num"><label class="sp-sel"><input type="checkbox" data-sp-sel aria-label="Selecionar a frase ${n}">#${n}</label><span class="meta">${fmt(r.inicio_ms)}–${fmt(r.fim_ms)}</span></div><div class="sp-audio"><span class="sp-label">Trecho original</span>${r.original_audio?`<span data-audio-placeholder="${url(r.original_audio)}"></span>`:`<button type="button" class="ghost" data-sp-prepare>Preparar trecho original</button>`}<p class="sp-text"><b>Original:</b> ${esc(r.original)}</p><p class="sp-text meta"><b>Frase nova:</b> ${esc(r.novo)}</p></div><div class="sp-compare"><span class="sp-label">Compare com a voz de</span><div data-sp-sample>${sample(current)}</div>${r.speaker_aviso?`<p class="meta">${esc(r.speaker_aviso)}</p>`:''}</div><div class="sp-pick"><label>Quem fala neste trecho<select data-sp-speaker>${r.speaker==='A_CONFIRMAR'&&!r.speaker_sugerido?'<option value="A_CONFIRMAR" selected>Escolha…</option>':''}${speakers.map(s=>`<option value="${esc(s)}" ${s===current?'selected':''}>Speaker ${esc(s)}${s===r.speaker_sugerido?' · sugerido':s===r.speaker?' · atual':''}</option>`).join('')}<option value="__novo">Nenhum destes · novo speaker…</option></select></label><input data-sp-new placeholder="Nome do novo speaker, ex.: DEPO_01" maxlength="40" hidden><button type="button" data-sp-ok>Confirmar</button></div></div>`;}).join('')}</div>`:'');
  const status=panel.querySelector('[data-sp-status]');
  bulk(status);
  panel.querySelector('[data-sp-all]')?.addEventListener('click',()=>save(suggested.map(r=>({id:r.id,speaker:r.speaker_sugerido,confirmar_speaker:true})),status));
  panel.querySelectorAll('[data-sp-row]').forEach(line=>{
   const id=line.dataset.spRow,pick=line.querySelector('[data-sp-speaker]'),name=line.querySelector('[data-sp-new]');
   pick.onchange=()=>{name.hidden=pick.value!=='__novo';line.querySelector('[data-sp-sample]').innerHTML=pick.value==='__novo'?'<p class="meta">Um speaker novo ganha a própria amostra, preparada a partir das frases dele em 3.2.</p>':sample(pick.value);if(!name.hidden)name.focus();};
   line.querySelector('[data-sp-prepare]')?.addEventListener('click',async e=>{e.target.disabled=true;e.target.textContent='Preparando…';try{await U.startJob(await U.call('original',{id}));}catch(err){status.textContent=err.message;e.target.disabled=false;e.target.textContent='Preparar trecho original';}});
   line.querySelector('[data-sp-ok]').onclick=async()=>{
    const speaker=pick.value;if(speaker==='A_CONFIRMAR'){status.textContent='Escolha o speaker da frase.';return;}
    if(speaker!=='__novo')return save([{id,speaker,confirmar_speaker:true}],status);
    const value=name.value.trim();if(!/^[\w -]{1,40}$/.test(value)){status.textContent='Dê um nome ao novo speaker (letras, números, espaço, - ou _).';name.focus();return;}
    if(busy||U.busy)return;busy=true;status.textContent='Criando speaker '+value+'…';
    try{if(U.flushDraft&&await U.flushDraft()===false)throw Error('Não foi possível salvar os textos.');await U.save();U.acceptPlan(await U.call('speaker-confirmar',{ids:[id],speaker:value}));status.textContent='';}
    catch(e){status.textContent=e.message;return;}finally{busy=false;}
    render();
   };
  });
 }
 button.onclick=()=>{open=!open;render();if(open)panel.scrollIntoView({block:'start',behavior:'smooth'});};
 ['speech-texts','speech-generate','speech-listen'].forEach(id=>$(id)?.addEventListener('click',()=>{if(open){open=false;render();}}));
 document.addEventListener('swap:render',()=>{if(!busy)render();});
 render();
})();
