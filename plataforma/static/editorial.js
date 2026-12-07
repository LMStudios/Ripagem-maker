/* Ferramentas editoriais locais. Geração paga somente após autorização explícita. */
(() => {
 const U=window.SwapUX,$=id=>document.getElementById(id),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 if(!U)return;
 const details=(id,title,html)=>{const d=document.createElement('details');d.id=id;d.className='card';d.innerHTML='<summary>'+title+'</summary>'+html;return d;};
 const pron=details('editorial-pron','Nome e pronúncia · conferir antes do lote',`<p class="meta">A grafia oficial continua nos textos, legendas e nomes. A pronúncia abaixo é enviada apenas ao serviço de voz. Alterá-la exige gerar novamente somente as falas que contêm o nome.</p><label>Como o nome deve soar<input id="editorial-phonetic" placeholder="Opcional · escrita fonética"></label><label>Outras grafias do produto antigo<input id="editorial-aliases" placeholder="Separe por vírgula"></label><button id="editorial-save">Salvar pronúncia e grafias</button><details><summary>Testar uma frase antes do lote · usa créditos</summary><label>ID de voz existente<input id="editorial-test-voice"></label><label>Frase curta<input id="editorial-test-text" maxlength="250"></label><label><input type="checkbox" id="editorial-consent"> Autorizo o envio e o consumo de créditos desta amostra.</label><button id="editorial-test">Gerar amostra de pronúncia</button><div id="editorial-test-result"></div></details><p id="editorial-pron-status" role="status"></p>`);
 $('swap-voices').prepend(pron);
 const speakers=details('editorial-speakers','Conferir vozes e trocar speaker em lote',
  '<p class="meta">Marque as falas da mesma pessoa, ouça os originais e confirme o speaker.</p><label>Filtrar por speaker<select id="editorial-batch-filter"></select></label><div id="editorial-batch-rows"></div><label>Speaker confirmado<select id="editorial-batch-voice"></select></label><button type="button" id="editorial-batch-assign">Aplicar às falas marcadas</button><p id="editorial-batch-status" role="status"></p>');
 $('swap-voices').prepend(speakers);
 const stamp=ms=>Math.floor(ms/60000)+':'+String(Math.floor(ms/1000)%60).padStart(2,'0');
 function batchRows(){
  const plan=U.plan;if(!plan||!speakers.open)return;
  const filter=$('editorial-batch-filter'),target=$('editorial-batch-voice');
  const values=plan.speakers.filter(name=>name!=='A_CONFIRMAR');
  const choices=values.map(name=>'<option value="'+esc(name)+'">'+esc(name)+'</option>').join('');
  for(const [select,options] of [[filter,'<option value="">Vozes a conferir</option>'+choices],[target,choices]]){
   const active=select.value;select.innerHTML=options;
   if(Array.from(select.options).some(option=>option.value===active))select.value=active;
  }
  const list=$('editorial-batch-rows');
  const checked=new Set([...list.querySelectorAll('input:checked')].map(input=>input.value));
  const rows=plan.itens.filter(row=>filter.value?row.speaker===filter.value:row.speaker_pendente);
  list.replaceChildren(...rows.map(row=>{
   const line=document.createElement('div'),label=document.createElement('label'),input=document.createElement('input'),listen=document.createElement('button');
   label.className='row';input.type='checkbox';input.value=row.id;input.checked=checked.has(row.id);
   label.append(input,stamp(row.inicio_ms)+' · '+row.original);
   listen.type='button';listen.className='ghost';listen.textContent='Abrir fala e ouvir';
   listen.onclick=()=>document.dispatchEvent(new CustomEvent('mentions:focus-speech',{detail:{id_fala:row.id},cancelable:true}));
   line.append(label,listen);return line;
  }));
  if(!rows.length)list.textContent='Nenhuma fala neste filtro.';
 }
 speakers.addEventListener('toggle',batchRows);
 $('editorial-batch-filter').onchange=batchRows;
 $('editorial-batch-assign').onclick=e=>run(e.target,$('editorial-batch-status'),async()=>{
  const ids=[...$('editorial-batch-rows').querySelectorAll('input:checked')].map(input=>input.value);
  if(!ids.length)throw Error('Marque as falas que deseja corrigir.');
  U.acceptPlan(await U.call('speaker-confirmar',{ids,speaker:$('editorial-batch-voice').value}));
  $('editorial-batch-status').textContent=ids.length+' fala(s) com speaker confirmado.';
 });
 const music=details('editorial-music','Trilha da entrega',`<p class="meta">O app mantém o som original fora das trocas. Não separa música já misturada à voz. A trilha importada entra em A4 e também na prévia e na conferência integral.</p><label>Escolha<select id="editorial-music-mode"><option value="nao_definida">Escolher…</option><option value="original">Manter o som original</option><option value="separada">Adicionar uma trilha em A4</option><option value="sem">Sem trilha separada</option></select></label><label>Importar trilha<input type="file" accept="audio/*" id="editorial-music-file"></label><label>Volume em dB<input id="editorial-gain" type="number" min="-60" max="0" value="-18"></label><label><input type="checkbox" id="editorial-loop"> Repetir até o final da VSL</label><button id="editorial-music-save">Salvar escolha da trilha</button><p id="editorial-music-status" role="status"></p>`);
 $('wizard-slot-4').prepend(music);
 document.addEventListener('ripagem:escolher-trilha',async()=>{
  try{
   await wizardStep(5);
   if(music.closest('[hidden]'))return;
   music.open=true;
   $('editorial-music-mode').focus({preventScroll:true});
   music.scrollIntoView({block:'start',behavior:'smooth'});
  }catch(e){$('wizard-error').textContent=e.message;}
 });
 const delivery=document.createElement('section');delivery.className='card';delivery.innerHTML='<h3>Conferência da entrega</h3><button id="editorial-check">Atualizar conferência</button><div id="editorial-check-result" role="status"></div>';$('wizard-slot-4').prepend(delivery);
 async function run(button,status,fn){if(U.busy||button.disabled)return;button.disabled=true;status.textContent='Processando…';try{if(U.flushDraft&&!(await U.flushDraft()))throw Error('Não foi possível salvar os textos. Tente novamente.');await fn();}catch(e){status.textContent=e.message;}finally{button.disabled=false;}}
 async function savePron(){const r=await U.call('editorial',{pronuncia:$('editorial-phonetic').value,aliases:$('editorial-aliases').value});U.acceptPlan(r.plano);$('editorial-pron-status').textContent='Salvo. '+r.falas_afetadas.length+' fala(s) precisam de nova geração; áudios anteriores preservados no histórico.';}
 $('editorial-save').onclick=()=>run($('editorial-save'),$('editorial-pron-status'),savePron);
 $('editorial-test').onclick=()=>run($('editorial-test'),$('editorial-pron-status'),async()=>{if(!$('editorial-consent').checked)throw Error('Autorize o consumo de créditos para testar.');await savePron();U.startJob(await U.call('pronuncia-teste',{provider:$('swap-provider').value,model:$('swap-model').value,voice:$('editorial-test-voice').value,texto:$('editorial-test-text').value,autoriza_envio:true}));});
 $('editorial-music-save').onclick=()=>run($('editorial-music-save'),$('editorial-music-status'),async()=>{await U.call('trilha',{modo:$('editorial-music-mode').value,ganho_db:Number($('editorial-gain').value),repetir:$('editorial-loop').checked});await window.loadSwapPlan(false);$('editorial-music-status').textContent='Trilha salva. Confira a legenda antes de seguir para a entrega.';document.dispatchEvent(new Event('ripagem:trilha-salva'));});
 $('editorial-music-file').onchange=()=>run($('editorial-music-save'),$('editorial-music-status'),async()=>{const file=$('editorial-music-file').files[0];if(!file)return;const r=await fetch('/fatiador/trocas/trilha-upload',{method:'POST',headers:{'X-Folder':encodeURIComponent(folder),'X-Filename':encodeURIComponent(file.name)},body:file});const d=await r.json();if(!r.ok)throw Error(d.erro);await window.loadSwapPlan(false);$('editorial-music-status').textContent='Importada: '+file.name+' · Salve o volume e a repetição desejados.';document.dispatchEvent(new Event('ripagem:trilha-salva'));});
 $('editorial-check').onclick=()=>run($('editorial-check'),$('editorial-check-result'),async()=>{const r=await U.call('preflight');$('editorial-check-result').innerHTML=`<p><b>${esc(r.produto_antigo)} → ${esc(r.produto_novo)}</b> · Pronúncia: ${esc(r.pronuncia||'grafia oficial')}</p><p>${r.selecionadas} falas · ${r.geradas} com áudio · ${r.aprovadas} aprovadas</p>${r.alertas.map(a=>`<p>${esc(a.texto)} <button data-editorial-type="${a.tipo}" data-editorial-step="${a.etapa}" class="ghost">${a.tipo.startsWith('trilha')?'Abrir escolha da trilha':'Resolver pendência'}</button></p>`).join('')}<details><summary>Distribuição dos takes</summary>${r.visuais.materiais.map(a=>`<p>${esc(a.nome)} · ${esc(a.uso)} · ${a.vezes} usos · ${a.segundos}s</p>`).join('')||'<p>Nenhum take distribuído.</p>'}${r.visuais.fallbacks.map(a=>'<p>'+esc(a.motivo)+'</p>').join('')}</details><p>XML: ${esc(r.entrega.xml_existe?r.entrega.xml_absoluto+(r.entrega_atual?' · atualizado':' · montagem mudou: gere novamente'):'Ainda não gerado ou arquivo não encontrado.')}</p><p class="meta">${esc(r.limite)}</p>`;$('editorial-check-result').querySelectorAll('[data-editorial-step]').forEach(b=>b.onclick=()=>{if(b.dataset.editorialType.startsWith('trilha')){document.dispatchEvent(new Event('ripagem:escolher-trilha'));return;}document.querySelector('[data-flow-step="'+b.dataset.editorialStep+'"]').click();if(['revisao','resquicios'].includes(b.dataset.editorialType)){$('swap-review').closest('details')?.setAttribute('open','');$('swap-review').scrollIntoView({block:'center'});}});});
 function render(){const p=U.plan;if(!p)return;batchRows();for(const [id,value] of [['editorial-phonetic',p.editorial?.pronuncia||''],['editorial-aliases',p.editorial?.aliases||''],['editorial-music-mode',p.trilha?.modo||'nao_definida'],['editorial-gain',p.trilha?.ganho_db??-18]])if(document.activeElement!==$(id))$(id).value=value;$('editorial-loop').checked=!!p.trilha?.repetir;
 $('editorial-music-status').textContent=p.trilha?.nome||'';
 const sample=p.voz_teste;if(sample)$('editorial-test-result').innerHTML='<p>Texto enviado: '+esc(sample.texto_enviado)+'</p><span data-audio-placeholder="'+url(sample.arquivo)+'"></span>';
 document.querySelectorAll('[data-swap-row]').forEach(card=>{if(card.querySelector('[data-editorial-row]'))return;const row=p.itens.find(r=>r.id===card.dataset.swapRow);if(!row)return;const d=details('','Trocar voz desta fala e ajustar o áudio',`<label>Speaker confirmado / novo nome<input data-editorial-speaker value="${row.speaker==='A_CONFIRMAR'?'':esc(row.speaker)}" placeholder="Ex.: DEPO_01"></label><label>Frases para atribuir (números separados por vírgula)<input data-editorial-ids placeholder="Vazio = somente esta frase"></label><button data-editorial-assign>Confirmar speaker</button><button data-editorial-original>Preparar áudio original para ouvir</button>${row.audio?.raw?`<button data-editorial-analyze>Analisar possível repetição final · local</button><p class="meta">Ouça o bruto antes de cortar. Fala maior é permitida e abre espaço na timeline. Valores abaixo são relativos ao áudio bruto, em milissegundos. Original preservado; exige nova aprovação.</p><label>Manter a partir de (ms)<input type="number" min="0" data-editorial-start value="${row.audio.recorte_inicio_ms||0}"></label><label>Manter até (ms) · vazio = final<input type="number" min="100" data-editorial-end value="${row.audio.recorte_fim_ms||''}"></label><button data-editorial-trim>Salvar recorte local · sem créditos</button><button data-editorial-restore>Restaurar áudio bruto completo</button>${row.audio.analise?'<p>'+esc(row.audio.analise.texto_reconhecido)+'</p><p>'+esc(row.audio.analise.alertas.length?'Possível repetição final: ouça antes de cortar.':'Nenhuma repetição final sugerida na transcrição.')+'</p>':''}`:''}<p data-editorial-status role="status"></p>`);const voiceSample=p.samples?.[row.speaker_sugerido||row.speaker]?.arquivo;
 if(voiceSample){
  const sampleLabel=document.createElement('label'),audio=document.createElement('span');
  sampleLabel.textContent='Amostra de '+(row.speaker_sugerido||row.speaker);
  audio.dataset.audioPlaceholder=url(voiceSample);
  sampleLabel.append(audio);d.querySelector('[data-editorial-status]').before(sampleLabel);
 }
 d.dataset.editorialRow=row.id;d.open=!!row.speaker_pendente;card.append(d);const find=s=>d.querySelector(s),status=find('[data-editorial-status]');
 find('[data-editorial-assign]').onclick=e=>run(e.target,status,async()=>{const nums=find('[data-editorial-ids]').value.trim();const ids=nums?nums.split(',').map(n=>{if(!/^\d+$/.test(n.trim()))throw Error('Use números de frases separados por vírgula.');const r=U.plan.itens[Number(n)-1];if(!r)throw Error('Número de frase inexistente.');return r.id;}):[row.id];const next=await U.call('speaker-confirmar',{ids,speaker:find('[data-editorial-speaker]').value});U.acceptPlan(next);});
 find('[data-editorial-original]').onclick=e=>run(e.target,status,async()=>U.startJob(await U.call('original',{id:row.id})));
 for(const [sel,action,extra] of [['[data-editorial-analyze]','analisar-audio',()=>({})],['[data-editorial-trim]','recortar-audio',()=>({inicio_ms:Number(find('[data-editorial-start]').value),fim_ms:find('[data-editorial-end]').value===''?null:Number(find('[data-editorial-end]').value)})],['[data-editorial-restore]','recortar-audio',()=>({inicio_ms:0,fim_ms:null})]])if(find(sel))find(sel).onclick=e=>run(e.target,status,async()=>U.startJob(await U.call(action,{id:row.id,...extra()})));
 });}
 let checkTimer;function refreshCheck(){clearTimeout(checkTimer);checkTimer=setTimeout(()=>{if(U.plan&&!U.busy&&delivery.getClientRects().length)$('editorial-check').click();},150);}
 document.addEventListener('swap:render',()=>{render();refreshCheck();});document.addEventListener('swap:finished',event=>{
  render();refreshCheck();
  if(event.detail.kind!=='vozes'||event.detail.status!=='erro'||event.detail.origin==='audio-import')return;
  if(!event.detail.error?.includes('vozes parecidas ou atribuídas'))return;
  const first=U.plan?.itens.find(row=>row.aprovado&&row.speaker_pendente);
  if(first)document.dispatchEvent(new CustomEvent('mentions:focus-speech',{detail:{id_fala:first.id},cancelable:true}));
 });
 document.querySelectorAll('[data-flow-step]').forEach(b=>b.addEventListener('click',refreshCheck));
})();
