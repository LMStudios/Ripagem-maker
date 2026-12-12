/* Etapas 6=Entrega e 7=Legenda (opcional). Um botão gera o XML; a legenda, quando usada, vem depois e gera o pacote XML + SRT. */
(() => {
 const U=window.SwapUX,R=window.RMJob,$=id=>document.getElementById(id);
 if(!U||!R)return;
 const nav=document.querySelector('.wizard-nav'),captions=nav.querySelector('[data-flow-step="7"]'),delivery=nav.querySelector('[data-flow-step="6"]');
 if(delivery.compareDocumentPosition(captions)&Node.DOCUMENT_POSITION_PRECEDING)nav.insertBefore(delivery,captions);
 $('wizard-title-4').textContent='Etapa 6 de 7 · Entrega para o Premiere';$('wizard-title-5').textContent='Etapa 7 de 7 · Legenda · opcional';
 const go=n=>nav.querySelector(`[data-flow-step="${n}"]`).click();
 const back=document.querySelector('[data-w-panel="5"] [data-w-back]');if(back)back.onclick=()=>go(6);
 const deliveryBack=document.querySelector('[data-w-panel="4"] [data-w-back]');if(deliveryBack)deliveryBack.onclick=()=>go(5);
 const oldNext=document.querySelector('[data-w-panel="4"] [data-w-next]');if(oldNext)oldNext.hidden=true;
 // Prévia: só aprova e leva à entrega. A geração do XML fica em um lugar só (#final-xml).
 const approvePreview=document.createElement('button');approvePreview.type='button';approvePreview.id='flow-approve-preview';approvePreview.textContent='Aprovar prévia e ir para a entrega →';
 $('flow-finish').after(approvePreview);$('flow-finish').hidden=true;$('flow-preview-approved').closest('label').classList.add('final-hidden-check');
 const previewReady=()=>!$('flow-preview-approved').disabled&&!$('flow-preview-approved').closest('label').hidden;
 approvePreview.onclick=()=>{if(!previewReady())return;$('flow-preview-approved').checked=true;$('flow-preview-approved').dispatchEvent(new Event('change'));go(6);};
 setInterval(()=>{approvePreview.disabled=!previewReady();},600);
 $('flow-quick').textContent='Gerar XML para o Premiere →';
 const quick=$('flow-quick').closest('section');quick.hidden=true;quick.classList.add('final-replaced');
 if($('practical-generate-xml'))$('practical-generate-xml').classList.add('final-replaced');

 const old=$('flow-delivery-result').closest('section');old.hidden=true;
 const direct=document.createElement('section');direct.className='card';
 direct.innerHTML='<h2>XML para o Premiere</h2><p>Gera a montagem com as falas aprovadas e os takes preparados. A legenda é opcional e pode ser feita depois, na etapa seguinte.</p><ul id="final-xml-checklist" class="final-checklist"></ul><button id="final-xml">Gerar XML para o Premiere</button><div id="final-xml-progress" hidden></div><p id="final-xml-error" class="err" role="alert"></p>';
 $('wizard-slot-4').prepend(direct);
 direct.after($('flow-review-result'));
 const music=$('editorial-music');if(music){direct.after(music);music.style.scrollMarginTop='90px';}
 $('final-xml').onclick=async()=>{
  if(U.busy||busy)return;
  // Prévia aprovada e atual: usa a montagem conferida. Sem prévia: gera direto; clicar aqui é a autorização.
  if(!$('flow-finish').disabled){$('flow-finish').click();return;}
  sessionStorage.setItem('ripagem.final-route.'+folder,JSON.stringify({sem_previa:true}));
  const button=$('final-xml');button.disabled=true;busy=true;$('final-xml-error').textContent='';
  document.dispatchEvent(new CustomEvent('delivery:quick-error',{detail:{error:''}}));
  const work=folder;
  try{
   if(await U.flushDraft()===false||U.hasDraft())throw Error('Aguarde o salvamento das falas.');
   await U.save();await window.VisualUX.save();
   const job=await U.call('entrega-rapida',{autoriza_sem_previa:true,preparar_apenas:false});
   R.watch(job,$('final-xml-progress'),{
    onDone:result=>{busy=false;if(folder===work){document.dispatchEvent(new CustomEvent('delivery:quick-error',{detail:{error:''}}));document.dispatchEvent(new CustomEvent('ripagem:xml-ready',{detail:result}));window.loadSwapPlan(false);refresh();}button.disabled=false;return '<p>XML gerado. Use os botões abaixo para salvar ou abrir a pasta.</p>';},
    onError:j=>{
     busy=false;button.disabled=false;
     if(folder===work&&['revisar_mencao','revisar_uso'].includes(j.acao_erro?.tipo)){
      direct.append($('flow-quick-feedback'));
      document.dispatchEvent(new CustomEvent('delivery:quick-error',{detail:{...j,error:''}}));
     }
    }
   });
  }catch(e){busy=false;button.disabled=false;$('final-xml-error').textContent=e.message;}
 };
 document.addEventListener('ripagem:xml-ready',e=>{
  const result=e.detail;if(!result?.xml_existe)return;
  const links=document.createElement('div');links.className='links';
  for(const [key,label] of [['xml','Salvar XML'],['json','Salvar relatório']]){
   if(!result[key])continue;const a=document.createElement('a');a.textContent=label;a.href=url(result[key])+'?dl=1';a.setAttribute('download','');if(key==='xml')a.dataset.studioXml=result.xml;links.append(a);
  }
  const open=document.createElement('button');open.className='ghost';open.textContent='Abrir pasta do XML';
  open.onclick=async()=>{try{await U.call('abrir-entrega',{arquivo:result.xml});}catch(e){$('final-xml-error').textContent=e.message;}};
  const target=document.createElement('p');target.className='meta';target.textContent=result.xml_absoluto||result.xml;
  let output=$('final-xml-files');if(!output){output=document.createElement('div');output.id='final-xml-files';direct.append(output);}
  output.replaceChildren(links,open,target);
 });
 const make=(tag,cls,html)=>{const n=document.createElement(tag);n.className=cls;n.innerHTML=html;return n;};
 const check=make('section','card','<h3>Conferir a legenda antes de entregar</h3><p>Gere o SRT da montagem acima ou envie o SRT final no corretor. A entrega só fica pronta com a legenda atual, conferida e sem resíduos dos nomes antigos informados.</p><label class="op-auto-choice final-hidden-check"><input type="checkbox" id="final-caption-check"> Conferi o texto e os tempos da legenda desta montagem</label><button id="final-caption-save">Confirmar legenda e gerar XML + SRT →</button><p id="final-caption-status" role="status" class="meta"></p>');$('wizard-slot-5').append(check);
 const final=make('section','card final-delivery','<h3>Pacote com legenda</h3><p class="meta">XML e SRT juntos. Alterações na montagem ou na legenda exigem gerar o pacote de novo.</p><div id="final-checklist" role="status"></div><button type="button" id="final-choose-music" hidden>Escolher trilha →</button><label class="op-auto-choice final-hidden-check" id="final-skip-choice"><input type="checkbox" id="final-skip"> Autorizo preparar a entrega sem assistir à prévia</label><div class="links"><button id="final-build" hidden>Preparar entrega completa para o Premiere</button><button class="ghost" id="final-caption-back" hidden>Conferir legendas</button></div><div id="final-progress" hidden></div><div id="final-files"></div><p id="final-error" role="alert" class="err"></p>');check.after(final);
 if($('graphite-completion'))$('flow-review-result').after($('graphite-completion'));
 const file=p=>'/files/'+[folder,...p.replaceAll('\\','/').split('/')].map(encodeURIComponent).join('/');
 let last=null,busy=false,loading=false,queued=null,scope='',interval=null,captionStamp='',filesStamp='',watcher=null;
 function route(){try{return JSON.parse(sessionStorage.getItem('ripagem.final-route.'+folder)||'null');}catch{return null;}}
 function links(result){
  if(!result?.completa||!result.xml_existe||!result.legenda)return;
  const stamp=JSON.stringify(result);if(filesStamp===stamp)return;filesStamp=stamp;
  $('final-files').innerHTML=`<p><b>Materiais confirmados no projeto</b></p><div class="links">${result.pacote?`<a class="btn pri" download data-studio-xml="${R.esc(result.xml)}" href="${file(result.pacote)}?dl=1">Baixar entrega · XML + SRT</a>`:''}<a class="btn ${result.pacote?'':'pri'}" download data-studio-xml="${R.esc(result.xml)}" href="${file(result.xml)}?dl=1">Salvar XML</a><a class="btn" download href="${file(result.legenda_entrega||result.legenda)}?dl=1">Salvar legenda final SRT</a><a class="btn" download href="${file(result.json)}?dl=1">Salvar relatório</a>${result.video?`<a class="btn" download href="${file(result.video)}?dl=1">Salvar vídeo legendado</a>`:""}<button class="ghost" id="final-open">Abrir pasta da entrega</button></div><p class="meta">${R.esc(result.xml_absoluto||result.xml)}</p><p class="meta">Premiere → Arquivo → Importar → selecione o XML e o SRT final. As mídias continuam nas pastas do projeto.</p>`;
  $('final-open').onclick=async()=>{try{await U.call('abrir-entrega',{arquivo:result.xml});}catch(e){$('final-error').textContent=e.message;}};
 }
 async function refresh(){
  if(!folder||loading)return;loading=true;const work=folder;
  try{
   const d=await U.call('finalizacao-estado');if(folder!==work)return;last=d;
   $('final-xml').disabled=busy||U.busy;

   if(scope!==folder){scope=folder;captionStamp='';filesStamp='';busy=false;watcher?.stop();$('final-progress').hidden=true;$('final-skip').checked=false;$('final-caption-check').checked=false;$('final-files').innerHTML='';$('final-error').textContent='';}
   const needsMusic=d.trilha_pendente??(U.plan&&(!U.plan.trilha?.modo||U.plan.trilha.modo==='nao_definida'));
   $('final-choose-music').hidden=!needsMusic;
   if(needsMusic&&music&&delivery.getAttribute('aria-current')==='step')music.open=true;
   xmlChecklist(d,needsMusic);
   if(d.xml_atual&&d.entrega?.xml_existe)document.dispatchEvent(new CustomEvent('ripagem:xml-ready',{detail:d.entrega}));
   else $('final-xml-files')?.replaceChildren();
   $('final-caption-check').disabled=!d.legenda||busy||needsMusic;
   if(captionStamp!==(d.legenda?.assinatura||'')){captionStamp=d.legenda?.assinatura||'';$('final-caption-check').checked=d.legenda_conferida;}else if(d.legenda_conferida)$('final-caption-check').checked=true;
   $('final-caption-save').disabled=!d.legenda||busy||needsMusic;
   $('final-caption-status').textContent=needsMusic?'Escolha e salve a trilha na etapa Entrega.':!d.legenda?'Prepare uma legenda atual para liberar a confirmação.':d.legenda_conferida?'Legenda conferida para esta montagem.':`${d.legenda.avisos} aviso(s) na geração. Confira o SRT antes de confirmar.`;
   captions.dataset.state=d.legenda_conferida?'ready':'pending';
   captions.title='Abrir legendas opcionais';delivery.title='Abrir entrega';delivery.dataset.state=d.entrega?.atual||(d.xml_atual&&d.entrega?.xml_existe)?'ready':'pending';
   $('final-checklist').innerHTML=d.pronto?'<p class="rm-ok">✓ Falas, takes, busca visual e legenda conferidos.</p>':'<ul>'+d.pendencias.map(p=>`<li>${R.esc(p)}</li>`).join('')+'</ul>';
   $('final-build').disabled=!d.pronto||busy;
   const r=route();$('final-skip-choice').hidden=!!r&&!r.sem_previa;
   if(d.entrega?.completa&&d.entrega.atual&&d.pronto)links(d.entrega);else {filesStamp='';$('final-files').innerHTML='';}
  }catch(e){$('final-error').textContent=e.message;$('final-build').disabled=true;}
  finally{loading=false;}
 }
 $('final-caption-check').onchange=async()=>{const checked=$('final-caption-check').checked;$('final-caption-save').disabled=!checked;if(!checked&&last?.legenda_conferida){try{await U.call('finalizacao-confirmar',{conferida:false});await refresh();}catch(e){$('final-caption-status').textContent=e.message;}}};
 $('final-caption-save').onclick=async e=>{
  // Clicar é a conferência: confirma a legenda e já prepara o pacote XML + SRT nesta etapa.
  e.target.disabled=true;try{$('final-caption-check').checked=true;await U.call('finalizacao-confirmar',{conferida:true});await refresh();
   if(last?.pronto){const r=route();if(!r||r.sem_previa)$('final-skip').checked=true;await build();}
   else $('final-caption-status').textContent='Antes do pacote: '+(last?.pendencias||[]).join(' · ');
   }catch(error){$('final-caption-status').textContent=error.message;}finally{e.target.disabled=false;}
 };
 $('final-caption-back').onclick=()=>go(7);
 $('final-choose-music').onclick=()=>document.dispatchEvent(new Event('ripagem:escolher-trilha'));
 const build=async()=>{
  if(busy)return;busy=true;$('final-build').disabled=true;$('final-error').textContent='';
  try{
   if(await U.flushDraft()===false||U.hasDraft())throw Error('Aguarde o salvamento das falas.');
   const r=route();const skip=!r||r.sem_previa;
   if(skip&&!$('final-skip').checked)throw Error('Autorize explicitamente seguir sem prévia ou confira a prévia na etapa 5.');
   const work=folder;const job=await U.call('finalizacao-entregar',{sem_previa:skip,autoriza_sem_previa:skip&&$('final-skip').checked,assinatura:r?.assinatura});
   watcher=R.watch(job,$('final-progress'),{onDone:result=>{busy=false;if(work===folder)links(result);refresh();document.dispatchEvent(new CustomEvent('swap:render'));return '<p>Entrega completa preparada com a legenda conferida.</p>';},onError:()=>{busy=false;refresh();}});
  }catch(e){busy=false;$('final-error').textContent=e.message;await refresh();}
 };
 $('final-build').onclick=build;
 function xmlChecklist(d,needsMusic){
  const plan=U.plan,v=window.VisualUX?.state,selected=plan?.itens.filter(r=>r.aprovado)||[],approved=selected.filter(r=>r.audio?.aprovado).length;
  const takes=v?.sem_takes?'sem takes nesta entrega':v?.prepared?(v.prepared.segments?.length||0)+' takes preparados':'ainda não preparados';
  const previewOk=!$('flow-finish').disabled;
  const item=(ok,label,text,step)=>`<li data-ok="${ok?1:0}"><span aria-hidden="true">${ok?'✓':'•'}</span> <b>${label}</b> · ${R.esc(text)}${step&&!ok?` <a href="#" data-final-go="${step}">${step===5?'Ver prévia':'Abrir'}</a>`:''}</li>`;
  $('final-xml-checklist').innerHTML=
   item(selected.length&&approved===selected.length,'Falas',selected.length?approved+' de '+selected.length+' áudios aprovados':'nenhuma fala selecionada',3)+
   item(!!(v?.sem_takes||v?.prepared),'Takes',takes,4)+
   item(previewOk,'Prévia · opcional',previewOk?'aprovada':'não assistida',5)+
   item(!needsMusic,'Trilha',needsMusic?'escolha abaixo':'definida',0)+
   item(!!d.legenda_conferida,'Legenda · opcional',d.legenda_conferida?'conferida':'pode ser feita depois do XML',0);
  $('final-xml-checklist').querySelectorAll('[data-final-go]').forEach(a=>a.onclick=e=>{e.preventDefault();go(Number(a.dataset.finalGo));});
  $('final-xml').textContent=d.xml_atual&&d.entrega?.xml_existe?'Gerar XML de novo':'Gerar XML para o Premiere';
 }
 function schedule(){clearTimeout(queued);queued=setTimeout(refresh,350);}
 new MutationObserver(schedule).observe(nav,{subtree:true,attributes:true,attributeFilter:['aria-current']});
 for(const id of ['sub-result','srt-correction-result'])if($(id))new MutationObserver(schedule).observe($(id),{childList:true,subtree:true});
 for(const event of ['swap:render','swap:finished','visual:state','ripagem:trilha-salva'])document.addEventListener(event,schedule);
 interval=setInterval(()=>{if(delivery.getAttribute('aria-current')==='step'||captions.getAttribute('aria-current')==='step')refresh();},5000);
 window.addEventListener('pageshow',e=>{if(e.persisted){interval=setInterval(refresh,5000);refresh();}});
 window.addEventListener('pagehide',()=>{clearInterval(interval);clearTimeout(queued);});
})();
