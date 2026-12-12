/* Gemini sugere; o usuário escolhe, aplica e confirma antes de gerar voz. */
(()=>{
 const U=window.SwapUX,$=id=>document.getElementById(id);if(!U||!$('form-fields'))return;
 const box=document.createElement('section');box.className='ux-toast';box.id='gemini-forms';box.innerHTML='<h3>Adaptar com IA · Gemini</h3><p>Adapta referências à forma e reescreve instruções completas com contexto. Quando falta a dose nova, sugere uma frase sem a quantidade e frequência antigas. Não converte gotas em cápsulas por equivalência. Para instruções e mecanismos específicos, usa somente os dados confirmados do produto novo. Não altera os textos nem gera vozes até você aplicar e revisar.</p><p class="meta">Gemini 3.5 Flash-Lite · faixa gratuita sujeita às cotas do Google. Use chave de projeto sem faturamento ativo; o app não consegue verificar o plano da sua conta.</p><a href="/#/ajustes">Configurar chave em Ajustes → Integrações e APIs</a><label><input type="checkbox" id="gemini-consent"> Autorizar o envio das frases, contexto e instruções do produto ao Google. Na faixa gratuita, o conteúdo pode ser usado para melhorar seus serviços.</label><button type="button" id="gemini-alerts" hidden>Adaptar alertas de modo de uso com Gemini</button><button type="button" id="gemini-generate">Salvar configuração e gerar sugestões com Gemini</button><div id="gemini-progress" hidden><p id="gemini-step" role="status"></p><progress id="gemini-bar" max="1" style="width:100%"></progress><button type="button" class="ghost" id="gemini-cancel">Cancelar análise</button></div><p id="gemini-status" class="meta" role="status"></p><button type="button" id="gemini-apply-all" hidden>Aceitar todas as sugestões</button><div id="gemini-suggestions"></div><button type="button" id="gemini-apply" hidden>Aplicar sugestões selecionadas e revisar</button>';
 $('form-fields').append(box);$('form-apply').textContent='Aplicar configuração e identificar frases';
 let requesting=false,busy=false,job=null,context='',timer=null,refreshTimer=null,revision=0,alertTarget=null;
 async function call(action,body={},scope=folder){const c=new AbortController(),limit=setTimeout(()=>c.abort(),15000);try{const r=await fetch('/fatiador/trocas/gemini-'+action,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({folder:scope,...body}),signal:c.signal});const d=await r.json();if(!r.ok)throw Error(d.erro||'Não foi possível concluir.');return d;}catch(e){if(e.name==='AbortError')throw Error('O app demorou para responder. Confira se ele está aberto e tente novamente.');throw e;}finally{clearTimeout(limit);}}
 function controls(){const alerts=$("gemini-alerts");alerts.hidden=!U.plan?.itens.some(r=>r.forma_pendente&&!r.forma_confirmada&&!r.forma_ia_aplicada);alerts.disabled=!!job||requesting||U.busy||!$("gemini-consent").checked;busy=!!job||requesting;$('gemini-generate').disabled=busy||U.busy||!U.plan?.forma?.ativo||!$('gemini-consent').checked;$('gemini-apply').disabled=$('gemini-apply-all').disabled=busy||U.busy;}
 function draw(d){const area=$('gemini-suggestions');area.replaceChildren();$('gemini-apply').hidden=$('gemini-apply-all').hidden=true;if(d.desatualizado){$('gemini-status').textContent='Os textos ou a configuração mudaram. Gere novas sugestões antes de aplicar.';return;}
  const ready=(d.itens||[]).filter(r=>!r.pendente).length,pending=(d.itens||[]).length-ready;
  if((d.itens||[]).length&&!job&&!requesting)$('gemini-status').textContent=ready+' sugestão(ões) prontas para aplicar · '+pending+' precisam de informação. Aplique em lote ou selecione as sugestões que deseja aplicar.';
  for(const suggestion of d.itens||[]){const row=U.plan?.itens.find(r=>r.id===suggestion.id);if(!row)continue;const card=document.createElement('article');card.className='card';const title=document.createElement('strong');title.textContent=fmt(row.inicio_ms)+' · Speaker '+row.speaker;card.append(title);
   for(const [label,text] of [['Original',row.original],['Texto atual',row.novo],['Sugestão Gemini',suggestion.pendente?'Informação necessária antes de adaptar.':suggestion.texto],['Motivo',suggestion.motivo]]){const p=document.createElement('p'),b=document.createElement('b');b.textContent=label+': ';p.append(b,document.createTextNode(text));card.append(p);}
   if(!suggestion.pendente&&suggestion.texto){const label=document.createElement('label'),check=document.createElement('input');check.type='checkbox';check.dataset.geminiRow=suggestion.id;label.append(check,document.createTextNode(' Aplicar esta sugestão para revisar em Falas'));card.append(label);$('gemini-apply').hidden=$('gemini-apply-all').hidden=false;}area.append(card);
  }
 }
 function drawInline(data){
   const byId=new Map((data.desatualizado?[]:data.itens||[]).map(item=>[item.id,item]));
   for(const node of document.querySelectorAll('[data-form-suggestion]')){
     node.replaceChildren();
     const item=byId.get(node.dataset.formSuggestion);
     if(!item)continue;
     const proposal=document.createElement('p');
     proposal.textContent=item.pendente?item.motivo:item.texto+' · '+item.motivo;
     node.append(proposal);
     if(!item.pendente&&item.texto){
       const action=document.createElement('button');
       action.type='button';action.className='ghost';action.textContent='Aplicar esta sugestão';
       action.onclick=()=>applySuggestions(false,item.id);node.append(action);
     }
   }
 }
 async function refresh(){if(!U.plan)return;const scope=folder,rev=++revision;try{const d=await call('estado');if(scope!==folder||rev!==revision)return;draw(d);drawInline(d);}catch(e){if(scope===folder)$('gemini-status').textContent=e.message;}controls();}
 function store(){if(job)sessionStorage.setItem('ripagem.gemini',JSON.stringify({folder,id:job}));else sessionStorage.removeItem('ripagem.gemini');}
 async function poll(){const id=job,scope=folder;if(!id)return;try{const c=new AbortController(),limit=setTimeout(()=>c.abort(),12000);let r;try{r=await fetch('/api/ml/job/'+id,{cache:'no-store',signal:c.signal});}finally{clearTimeout(limit);}if(r.status===404){if(job!==id||folder!==scope)return;job=null;store();$('gemini-progress').hidden=true;$('gemini-status').textContent='Esta análise não está mais no servidor, possivelmente após um reinício. As sugestões salvas foram preservadas. Confira-as ou solicite uma nova análise.';await refresh();controls();return;}if(!r.ok)throw Error('Não foi possível consultar a análise.');const d=await r.json();if(job!==id||folder!==scope)return;$('gemini-step').textContent=d.step;
   for(const node of document.querySelectorAll('[data-form-suggestion]')){
     if(!alertTarget||node.dataset.formSuggestion===alertTarget)node.textContent=d.error||d.step||'Adaptando…';
   }$('gemini-bar').value=d.pct||0;if(!d.pct)$('gemini-bar').removeAttribute('value');
   if(['concluido','erro','cancelado'].includes(d.status)){job=null;store();$('gemini-progress').hidden=true;$('gemini-status').textContent=d.error||(d.status==='cancelado'?'Análise cancelada. Sugestões concluídas preservadas.':'Sugestões prontas. Selecione as que deseja aplicar; depois confira e confirme o modo de uso em Falas.');await refresh();
     if(scope===folder&&d.error){
       $('gemini-status').textContent=d.error;
       for(const node of document.querySelectorAll('[data-form-suggestion]')){
         if((!alertTarget||node.dataset.formSuggestion===alertTarget)&&!node.childElementCount)node.textContent=d.error;
       }
     }
     return;}
  }catch(e){if(job===id&&folder===scope)$('gemini-status').textContent='Não foi possível consultar o progresso. Tentando novamente… Você pode cancelar a análise.';}
  if(job===id&&folder===scope)timer=setTimeout(poll,1500);
 }
 $('gemini-consent').onchange=controls;
 async function generate(onlyAlerts=false,rowId=null){if(job||requesting||U.busy||!$('gemini-consent').checked)return;const scope=folder;requesting=true;controls();$('gemini-status').textContent='Salvando as frases antes de solicitar a adaptação…';try{
   if(await U.flushDraft()===false||U.hasDraft())throw Error('Salve as edições antes de solicitar sugestões.');if(scope!==folder)return;await U.save();if(scope!==folder)return;
   const capability=await fetch('/api/recursos',{cache:'no-store'}).then(r=>r.json());if(capability.gemini_formas<2||!capability.via_uso)throw Error('O app aberto ainda executa o servidor antigo. Feche o Ripagem Maker por completo (⌘Q no Mac) e abra novamente. Recarregar só a página não atualiza o servidor. Seus trabalhos e chave serão mantidos.');
   if(scope!==folder)return;const config=window.RipagemFormaCampos?.()||{ativo:$('form-enabled').checked,origem:$('form-from').value,destino:$('form-to').value,via_uso:$('form-route').value,uso_novo:$('form-usage-new').value,descricao_nova:$('form-description').value,uso_original:$('form-usage-old').value};
   if(!onlyAlerts){const updated=await U.call('forma',{forma:config});if(scope!==folder)return;U.acceptPlan(updated);document.dispatchEvent(new Event('form:config-saved'));}
   const d=await call('gerar',{autoriza_envio:$('gemini-consent').checked,somente_alertas:onlyAlerts,id_fala:rowId},scope);if(scope!==folder)return;job=d.id;store();$('gemini-progress').hidden=false;$('gemini-status').textContent='Análise iniciada. Você pode continuar navegando; os textos não serão alterados automaticamente.';poll();
  }catch(e){if(scope===folder)$('gemini-status').textContent=e.message;}finally{requesting=false;controls();}}
 $('gemini-generate').onclick=()=>generate();
 $('gemini-alerts').onclick=()=>generate(true,alertTarget);
 document.addEventListener('form:review-alerts',event=>{
   if(job||requesting)return;
   alertTarget=event.detail?.id||null;
   $('gemini-alerts').textContent=alertTarget?'Adaptar esta fala com Gemini':'Adaptar alertas de modo de uso com Gemini';
   if (!$('gemini-consent').checked) {
     if (box.closest('.sl-drawer')) window.StudioLayout?.open('step3','Adaptação do modo de uso');
     box.scrollIntoView({block:'start'});
   }
   if (!$('gemini-consent').checked) {
     $('gemini-status').textContent='Autorize o envio ao Google e clique em Adaptar alertas de modo de uso com Gemini.';
     $('gemini-consent').focus({preventScroll:true});
   }
   else if(job) $('gemini-step').scrollIntoView({block:'nearest'});
   else if(!requesting&&!U.busy) generate(true,alertTarget);
   else $('gemini-status').textContent='Aguarde o salvamento em andamento e tente novamente.';
 });
 $('gemini-cancel').onclick=async()=>{if(!job)return;try{await fetch('/api/ml/job/'+job+'/cancelar',{method:'POST'});$('gemini-step').textContent='Cancelando após a solicitação em andamento…';}catch(e){$('gemini-status').textContent='Não foi possível cancelar. Tente novamente.';}};
 async function applySuggestions(all=false,rowId=null){
   if(job||requesting||U.busy)return;
   const ids=rowId?[rowId]:[...box.querySelectorAll(all?'[data-gemini-row]':'[data-gemini-row]:checked')].map(c=>c.dataset.geminiRow);
   const scope=folder;
   requesting=true;controls();
   try{
     if(!ids.length)throw Error('Selecione ao menos uma sugestão.');
     if(await U.flushDraft()===false||U.hasDraft())throw Error('Salve as edições primeiro.');
     if(scope!==folder)return;
     await U.save();
     if(scope!==folder)return;
     const plan=await call('aplicar',{ids},scope);
     if(scope!==folder)return;
     U.acceptPlan(plan);
     await refresh();
     if(scope===folder)$('gemini-status').textContent=ids.length+' sugestão(ões) aplicada(s). Confira as frases em Falas antes de gerar os áudios.';
   }catch(e){
     if(scope===folder)$('gemini-status').textContent=e.message;
   }finally{requesting=false;controls();}
 }
 $('gemini-apply').onclick=()=>applySuggestions();
 $('gemini-apply-all').onclick=()=>applySuggestions(true);
 document.addEventListener('swap:render',()=>{if(context!==folder){context=folder;job=null;alertTarget=null;clearTimeout(timer);$('gemini-consent').checked=false;$('gemini-status').textContent='';try{const saved=JSON.parse(sessionStorage.getItem('ripagem.gemini')||'null');if(saved?.folder===folder){job=saved.id;$('gemini-progress').hidden=false;poll();}else $('gemini-progress').hidden=true;}catch(e){}}clearTimeout(refreshTimer);refreshTimer=setTimeout(refresh,250);controls();});document.addEventListener('swap:state',controls);controls();
})();
