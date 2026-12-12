/* Forma e uso do produto: sugestões locais, sempre editáveis em Falas. */
(() => {
 const U=window.SwapUX,$=id=>document.getElementById(id);if(!U)return;
 const options=[['spray','Spray · borrifador'],['patch','Patch · adesivo'],['dropper','Dropper · conta-gotas / gotas'],['capsule','Capsule · cápsula'],['powder','Powder · pó'],['gummy','Gummy · goma'],['liquid','Liquid · líquido']];
 const list=selected=>'<option value="">Selecione a forma</option>'+options.map(([id,label])=>`<option value="${id}" ${id===selected?'selected':''}>${label}</option>`).join('');
 const panel=document.createElement('section');panel.className='card product-form';panel.innerHTML=`<h3>Trocar a forma e o modo de uso</h3><p class="meta">Além do nome, encontre referências à apresentação antiga, inclusive nas frases sem nome do produto.</p><label><input type="checkbox" id="form-enabled"> Adaptar a forma do produto neste trabalho</label><div id="form-fields" hidden><div class="row"><label>Forma original<select id="form-from">${list('patch')}</select></label><label>Nova forma<select id="form-to">${list('dropper')}</select></label></div><section class="ux-toast"><h4>Modo de uso confirmado do produto novo</h4><label>Via de uso do produto novo<select id="form-route"><option value="oral">Uso oral · sem definir dose ou frequência</option><option value="ingerir">Ingestão · engolir / beber</option><option value="sublingual">Sublingual · sob a língua</option><option value="cutanea">Cutânea · aplicar na pele (patch / spray)</option></select></label><p class="meta">A via orienta a reescrita de frases sobre aplicação pela pele. Oral não implica a mesma absorção, dose ou eficácia. Confirme a opção conforme o produto novo.</p><p class="meta">Use a instrução real do produto novo. Não calculamos doses nem quantidades equivalentes.</p><p class="meta">Escreva no idioma da VSL. O app substituirá as frases completas de aplicação, retirando a dose, frequência e rota antigas. Referências simples à forma são substituídas automaticamente. Instruções de uso e mecanismos sem orientação confirmada ficam pendentes para edição.</p><label>Como o produto novo deve ser usado<input id="form-usage-new" maxlength="1000" placeholder="Cole a orientação real do produto novo"></label><label>Descrição confirmada da nova forma / mecanismo<textarea id="form-description" maxlength="2000" rows="3" placeholder="Texto para substituir explicações incompatíveis, como absorção pela pele. No idioma da VSL."></textarea></label><div class="row"><label>Conteúdo da embalagem · opcional<input id="form-package" maxlength="300" placeholder="Ex.: 60 gummies, 30-day supply"></label><label>Sabor e textura · opcional<input id="form-flavor" maxlength="300" placeholder="Ex.: strawberry flavor, chewable"></label></div><p class="meta">Embalagem e sabor só são usados quando informados; sem eles, frases sobre quantidade por frasco ou sabor ficam pendentes para você reescrever.</p><label>Vantagens confirmadas da forma nova · uma frase por linha<textarea id="form-advantages" maxlength="10000" rows="3" placeholder="Ex.: The capsules are easy to swallow. No idioma da VSL."></textarea></label><p class="meta">Elogios à forma antiga viram estas vantagens, alternadas para não repetir a mesma frase.</p><label>Forma criticada no lugar da nova<select id="form-rival"><option value="">Automática · forma antiga primeiro</option>${list('').replace('<option value="">Selecione a forma</option>','')}</select></label><p class="meta">Quando a VSL fala mal da forma nova, a crítica passa para esta forma. Se o argumento também valer para a forma nova (estômago, açúcar, pele…), a frase fica pendente para reescrever.</p><details id="form-sheet"><summary>Ficha do produto novo · reutilizar em outras VSLs</summary><div class="row"><label>Perfil<select id="form-sheet-profile"><option value="">Escolha um perfil</option></select></label><button type="button" class="ghost" id="form-sheet-load">Carregar ficha</button></div><div class="row"><label>Ou novo perfil<input id="form-sheet-name" maxlength="100" placeholder="Ex.: Newbrand · gomas"></label><button type="button" class="ghost" id="form-sheet-save">Salvar ficha no perfil</button></div><p class="meta">A ficha guarda a forma nova, a via, a instrução, a descrição, a embalagem e o sabor. A forma original muda em cada VSL e continua sendo escolhida aqui.</p><p id="form-sheet-status" class="meta" role="status"></p></details><details><summary>Substituição exata de uma instrução · opcional</summary><label>Trecho exato da orientação antiga<input id="form-usage-old" maxlength="1000" placeholder="Ex.: apply one patch daily"></label></details></section><p class="meta">As frases adaptadas aparecem abaixo para conferir e editar. Doses, frequência e alegações de absorção precisam ser conferidas. Áudios de textos alterados precisam ser gerados novamente.</p></div><button type="button" class="ghost" id="form-apply">Adaptar frases completas</button><p id="form-status" class="meta" role="status"></p>`;
 $('swap-controls').before(panel);
 const batch=document.createElement('section');batch.id='form-batch';batch.className='ux-toast';batch.hidden=true;batch.innerHTML='<b>Adaptações de modo de uso</b><p class="meta" id="form-batch-count"></p><button type="button" class="ghost" id="form-approve-all">Aprovar todos os modos de uso</button><p class="meta">Confirma as adaptações prontas em todos os filtros. Falas que ainda têm a instrução original ficam pendentes. A aprovação dos áudios continua na etapa de ouvir e aprovar.</p><p id="form-batch-status" class="meta" role="status"></p>';
 $('swap-controls').append(batch);

 let dirty=false,scope='',working=false;$('form-apply').disabled=true;
 function fields(){return {ativo:$('form-enabled').checked,origem:$('form-from').value,destino:$('form-to').value,via_uso:$('form-route').value,uso_original:$('form-usage-old').value,uso_novo:$('form-usage-new').value,descricao_nova:$('form-description').value,embalagem:$('form-package').value,sabor:$('form-flavor').value,vantagens:$('form-advantages').value.split('\n').map(v=>v.trim()).filter(Boolean),rival:$('form-rival').value};}
 window.RipagemFormaCampos=fields;
 function routeOptions(){const skin=$('form-to').value==='patch',spray=$('form-to').value==='spray';for(const option of $('form-route').options)option.disabled=skin?option.value!=='cutanea':!spray&&option.value==='cutanea';if((skin&&$('form-route').value!=='cutanea')||(!skin&&!spray&&$('form-route').value==='cutanea'))$('form-route').value=skin?'cutanea':'oral';}
 function changed(event){if(event?.target?.closest('#gemini-forms')||event?.target?.closest('#form-sheet'))return;if(event?.target?.id==='form-to')$('form-route').value=$('form-to').value==='patch'?'cutanea':'oral';routeOptions();dirty=true;refreshBatch();$('form-fields').hidden=!$('form-enabled').checked;$('form-status').textContent='Configuração alterada. Aplique e identifique as frases, ou use Salvar configuração e gerar sugestões com Gemini.';}
 panel.addEventListener('input',changed);panel.addEventListener('change',changed);
 function refresh(){refreshBatch();if(!U.plan)return;if(scope!==folder){scope=folder;dirty=false;$('form-batch-status').textContent='';}if(dirty||working)return;$('form-apply').disabled=false;const c=U.plan.forma||{};$('form-enabled').checked=!!c.ativo;$('form-fields').hidden=!c.ativo;$('form-from').value=c.origem||'patch';$('form-to').value=c.destino||'dropper';$('form-route').value=c.via_uso||(c.destino==='patch'?'cutanea':'oral');routeOptions();$('form-usage-old').value=c.uso_original||'';$('form-usage-new').value=c.uso_novo||'';$('form-description').value=c.descricao_nova||'';$('form-advantages').value=(c.vantagens||[]).join('\n');$('form-rival').value=c.rival||'';$('form-package').value=c.embalagem||'';$('form-flavor').value=c.sabor||'';const count=U.plan.itens.filter(r=>r.forma_detectada).length;$('form-status').textContent=c.ativo?count+' frase(s) com referência ao modo de uso ou à embalagem da oferta. '+U.plan.itens.filter(r=>r.forma_pendente&&!r.forma_confirmada).length+' precisam de reescrita ou confirmação. '+U.plan.itens.filter(r=>r.forma_detectada&&!r.aprovado).length+' ainda não selecionada(s): confira e aprove as que devem entrar na montagem.':'Opcional. A troca do nome continua funcionando normalmente.';}
 $('form-apply').onclick=async()=>{if(working||U.busy)return;working=true;let success=false;$('form-apply').disabled=true;try{$('form-status').textContent='Salvando as alterações de texto…';const saved=await U.flushDraft();if(saved===false||U.hasDraft())throw Error('Não foi possível concluir o salvamento. '+document.getElementById('ux-saved').textContent+'. Você pode continuar editando e tentar novamente.');const config=fields();const controller=new AbortController(),limit=setTimeout(()=>controller.abort(),12000);let response;try{response=await fetch('/api/recursos',{cache:'no-store',signal:controller.signal});}finally{clearTimeout(limit);}const features=response.ok?await response.json():{};if(!features.forma_produto)throw Error('O servidor ainda está na versão anterior. Feche o Ripagem Maker e abra novamente para ativar a troca de forma. Seus arquivos salvos serão mantidos.');await U.save();$('form-status').textContent='Identificando menções e preparando sugestões…';const updated=await U.call('forma',{forma:config});dirty=false;U.acceptPlan(updated);$('speech-texts').click();success=true;}catch(e){$('form-status').textContent=/Ação de troca desconhecida/.test(e.message)?'O servidor precisa ser atualizado. Feche o Ripagem Maker e abra novamente.':e.message;}finally{working=false;$('form-apply').disabled=false;if(success)refresh();}};
 const residues=r=>r.forma_residuos||[];
 const ready=r=>(!r.forma_pendente||r.forma_ia_aplicada||r.novo.trim()!==(r.base_novo??r.original).trim())&&!residues(r).length;
 function refreshBatch(){
  const rows=U.plan?.itens.filter(r=>r.forma_detectada||r.forma_pendente)||[],pending=rows.filter(r=>!r.forma_confirmada),eligible=pending.filter(ready);batch.hidden=!rows.length;
  $('form-batch-count').textContent=rows.filter(r=>r.forma_confirmada).length+' de '+rows.length+' adaptações aprovadas.'+(pending.length>eligible.length?' '+(pending.length-eligible.length)+' ainda precisam de adaptação'+(pending.some(r=>residues(r).length)?' (algumas ainda têm sinais da instrução antiga e ficam fora da aprovação em lote)':'')+'.':'');
  $('form-approve-all').disabled=working||U.busy||dirty||!eligible.length;
  $('form-approve-all').textContent=working?'Salvando aprovação…':eligible.length?'Aprovar adaptações prontas ('+eligible.length+')':pending.length?'Adapte os textos pendentes':'Todos os modos de uso aprovados';
  if(pending.length&&!working&&!dirty&&$('form-batch-status').textContent.includes('aprovadas e salvas'))$('form-batch-status').textContent=pending.length+' adaptação(ões) foram editadas e precisam ser aprovadas novamente.';
  if(dirty)$('form-batch-status').textContent='Aplique a configuração de modo de uso antes de aprovar as adaptações.';else if($('form-batch-status').textContent.startsWith('Aplique a configuração'))$('form-batch-status').textContent='';
 }
 $('form-approve-all').onclick=async()=>{
  if(working||U.busy||dirty)return;working=true;$('form-apply').disabled=true;refreshBatch();$('form-batch-status').textContent='Salvando textos e aprovação das adaptações…';
  try{
   if(await U.flushDraft()===false||U.hasDraft())throw Error('Não foi possível salvar os textos. Tente novamente.');
   await U.save();const rows=U.plan.itens.filter(r=>(r.forma_detectada||r.forma_pendente)&&!r.forma_confirmada&&ready(r));
   if(!rows.length){$('form-batch-status').textContent='Nenhuma adaptação nova está pronta para aprovar.';return;}
   const result=await U.call('salvar',{itens:rows.map(r=>({id:r.id,forma_confirmada:true,forma_texto_esperado:r.novo}))});
   if(U.hasDraft()){if(await U.flushDraft()===false)throw Error('A aprovação foi salva, mas há edições novas para salvar.');await window.loadSwapPlan(false);}else U.acceptPlan(result);
   const remaining=U.plan.itens.filter(r=>(r.forma_detectada||r.forma_pendente)&&!r.forma_confirmada).length;
   $('form-batch-status').textContent=remaining?rows.length+' adaptação(ões) aprovadas. '+remaining+' ainda precisam de revisão.':rows.length+' adaptação(ões) aprovadas e salvas neste trabalho.';
  }catch(e){$('form-batch-status').textContent=e.message;}finally{working=false;$('form-apply').disabled=false;refreshBatch();}
 };
 document.addEventListener('form:config-saved',()=>{dirty=false;refresh();});document.addEventListener('swap:state',refreshBatch);
 function showBlock(card,row){
  const block=row.forma_bloco;
  if(!block||card.querySelector('[data-form-block]'))return;
  const box=document.createElement('details');
  box.className='ux-toast';box.dataset.formBlock='';
  const heading=document.createElement('summary'),text=document.createElement('p'),reason=document.createElement('p');
  const stamp=ms=>Math.floor(ms/60000)+':'+String(Math.floor(ms/1000)%60).padStart(2,'0');
  heading.textContent='Contexto do modo de uso · '+stamp(block.inicio_ms)+'–'+stamp(block.fim_ms);
  text.textContent=block.texto;reason.textContent=block.aviso;
  box.append(heading,reason,text);
  card.querySelector('[data-swap-text]')?.closest('label')?.before(box);
 }
 async function toggleSuggestion(row,discard,button,message){
  if(U.busy)return;
  button.disabled=true;
  try{
   if(await U.flushDraft()===false)throw Error('Não foi possível salvar o texto.');
   await U.save();
   const item={id:row.id,forma_descartada:discard};
   if(discard){
    const reason=window.prompt('Por que a forma original pode ser mantida nesta fala? Escreva de 10 a 500 caracteres.');
    if(!reason?.trim()){button.disabled=false;return;}
    item.forma_justificativa=reason.trim();
   }
   U.acceptPlan(await U.call('salvar',{itens:[item]}));
  }catch(e){message.textContent=e.message;button.disabled=false;}
 }
 function pendingRows(){
  if(!U.plan)return;
  document.querySelectorAll('[data-swap-row]').forEach(card=>{const row=U.plan.itens.find(r=>r.id===card.dataset.swapRow);if(row)showBlock(card,row);if(!row||!(row.forma_detectada||row.forma_pendente)||row.forma_descartada||card.querySelector('[data-form-confirmation]'))return;const box=document.createElement('div');box.className='ux-toast';box.dataset.formConfirmation='';const message=document.createElement('p');message.textContent=row.forma_ia_aplicada?'A frase nova já foi adaptada pelo Gemini. Confira o texto abaixo e confirme a adaptação para liberar a geração de voz.':row.forma_confirmada?'Adaptação confirmada por você.':'Esta frase exige adaptação completa. Edite o texto ou informe a orientação do produto acima antes de gerar voz.';if(row.forma_bloco&&!row.forma_ia_aplicada)message.textContent=row.forma_bloco.aviso;if(row.forma_pendente||residues(row).length)box.append(message);
   if(residues(row).length){const evidence=document.createElement('p');evidence.className='meta';evidence.textContent=residues(row).join(' ');box.append(evidence);}else box.setAttribute('aria-live','polite');if(row.forma_pendente&&!row.forma_confirmada&&!row.forma_ia_aplicada){const gemini=document.createElement('button');gemini.type='button';gemini.className='ghost';gemini.textContent='Adaptar esta fala';gemini.onclick=()=>document.dispatchEvent(new CustomEvent('form:review-alerts',{detail:{id:row.id}}));box.append(gemini);
     const all=document.createElement('button');all.type='button';all.className='ghost';all.textContent='Adaptar todas as pendentes';all.onclick=()=>document.dispatchEvent(new CustomEvent('form:review-alerts',{detail:{id:null}}));box.append(all);
     const output=document.createElement('div');output.dataset.formSuggestion=row.id;output.setAttribute('aria-live','polite');box.append(output);}if((row.forma_pendente||residues(row).length)&&!row.forma_confirmada){const button=document.createElement('button');button.className='ghost';button.textContent='Revisei a frase e confirmo a adaptação';button.onclick=async()=>{if(U.busy)return;button.disabled=true;try{if(await U.flushDraft()===false)throw Error('Não foi possível salvar o texto.');await U.save();
      const current=U.plan.itens.find(r=>r.id===row.id)||row;
      const item={id:row.id,forma_confirmada:true};
      if(residues(current).length){
       const reason=window.prompt('Explique por que o texto pode seguir com estes sinais da forma antiga:\n'+residues(current).join(' '));
       if(!reason?.trim()){button.disabled=false;return;}
       item.forma_justificativa=reason.trim();
      }
      U.acceptPlan(await U.call('salvar',{itens:[item]}));}catch(e){message.textContent=e.message;button.disabled=false;}};box.append(button);}
   const next=document.createElement('button');next.type='button';next.className='ghost';next.textContent='Ir à próxima pendência';
   next.onclick=()=>{
     const rows=U.plan.itens;
     const index=rows.findIndex(item=>item.id===row.id);
     const target=[...rows.slice(index+1),...rows.slice(0,index)].find(item=>item.forma_pendente&&!item.forma_confirmada);
     if(target)document.dispatchEvent(new CustomEvent('mentions:focus-speech',{detail:{id_fala:target.id},cancelable:true}));
     else message.textContent='Esta é a última pendência de modo de uso.';
   };
   if(row.forma_pendente&&!row.forma_confirmada)box.append(next);
   const discard=document.createElement('button');
   discard.type='button';discard.className='ghost';
   discard.textContent='Descartar sugestão · manter a forma original';
   discard.onclick=()=>toggleSuggestion(row,true,discard,message);
   box.append(discard);card.querySelector('[data-swap-text]').closest('label').before(box);});
  document.querySelectorAll('[data-swap-row]').forEach(card=>{
   const row=U.plan.itens.find(r=>r.id===card.dataset.swapRow);
   if(!row?.forma_descartada||card.querySelector('[data-form-undo]'))return;
   const undo=document.createElement('button');undo.type='button';undo.className='ghost';undo.dataset.formUndo='';
   undo.textContent='Reconsiderar sugestão de modo de uso';
   undo.onclick=()=>toggleSuggestion(row,false,undo,undo);
   card.querySelector('[data-swap-text]')?.closest('label')?.before(undo);
  });
 }
 // Ficha do produto novo, guardada no perfil do produto.
 let sheets=[];
 async function sheetList(){try{sheets=await U.call('perfis');const select=$('form-sheet-profile'),old=select.value;select.innerHTML='<option value="">Escolha um perfil</option>'+sheets.map(p=>`<option value="${p.id.replace(/[^\w-]/g,'')}">${p.nome.replace(/[&<>"']/g,'')}${p.dados?.ficha?' · com ficha':''}</option>`).join('');select.value=old;}catch(e){$('form-sheet-status').textContent=e.message;}}
 $('form-sheet').addEventListener('toggle',()=>{if($('form-sheet').open)sheetList();});
 function loadSheet(f){$('form-enabled').checked=true;$('form-fields').hidden=false;$('form-to').value=f.destino;routeOptions();if(f.via_uso)$('form-route').value=f.via_uso;routeOptions();$('form-usage-new').value=f.uso_novo||'';$('form-description').value=f.descricao_nova||'';$('form-package').value=f.embalagem||'';$('form-flavor').value=f.sabor||'';changed();}
 window.RipagemCarregarFicha=loadSheet;
 $('form-sheet-load').onclick=()=>{const p=sheets.find(v=>v.id===$('form-sheet-profile').value),f=p?.dados?.ficha;if(!f){$('form-sheet-status').textContent='Escolha um perfil que tenha ficha salva.';return;}
  loadSheet(f);$('form-sheet-status').textContent='Ficha carregada. Confira a forma original desta VSL e clique em Adaptar frases completas.';};
 $('form-sheet-save').onclick=async()=>{const button=$('form-sheet-save');button.disabled=true;try{const c=fields();const ficha={destino:c.destino,via_uso:c.via_uso,uso_novo:c.uso_novo,descricao_nova:c.descricao_nova,embalagem:c.embalagem,sabor:c.sabor};const id=$('form-sheet-profile').value,nome=$('form-sheet-name').value.trim();if(!id&&!nome)throw Error('Escolha um perfil ou dê um nome para um novo.');const row=await U.call('perfil-ficha',id?{id,ficha}:{nome,ficha});await sheetList();$('form-sheet-profile').value=row.id;$('form-sheet-name').value='';$('form-sheet-status').textContent='Ficha salva no perfil '+row.nome+'.';}catch(e){$('form-sheet-status').textContent=e.message;}finally{button.disabled=false;}};
 document.addEventListener('swap:render',()=>{refresh();pendingRows();});refresh();
})();
