/* Importação local por frase: não muda a etapa e não chama serviços de voz. */
(()=>{
 const U=window.SwapUX,workspace=document.querySelector('.ux-workspace');if(!U||!workspace)return;
 const note=document.createElement('p');note.className='phrase-import-help meta';note.textContent='Já tem a gravação? Arraste um áudio sobre a frase na lista ou no texto aberto. Um arquivo por vez, até 50 MB.';
 const status=document.createElement('p');status.className='phrase-import-status';status.setAttribute('role','status');status.setAttribute('aria-live','polite');status.hidden=true;
 workspace.before(note,status);
 let target=null, feedback=null;
 const clear=()=>{target?.classList.remove('phrase-audio-over');target=null;};
 const rowFor=e=>e.target?.closest?.('[data-ux-row],[data-swap-row]');
 const isFile=e=>Array.from(e.dataTransfer?.types||[]).includes('Files');
 const message=text=>{status.textContent=text;status.hidden=false;};
 function showFeedback(){
  workspace.querySelectorAll('[data-import-feedback]').forEach(slot=>slot.remove());
  if(!feedback)return;
  for(const row of workspace.querySelectorAll('[data-ux-row],[data-swap-row]')){
   if((row.dataset.uxRow||row.dataset.swapRow)!==feedback.id)continue;
   const slot=document.createElement('span');
   slot.dataset.importFeedback='';
   slot.className='meta';
   slot.style.display='block';
   slot.setAttribute('role','status');
   slot.textContent=feedback.text;
   if(row.dataset.swapRow)row.prepend(slot);else row.append(slot);
  }
 }
 function report(id,text){
  feedback={id,text};message(text);showFeedback();
 }
 document.addEventListener('dragover',e=>{
  const row=rowFor(e);if(!row||!isFile(e))return;
  e.preventDefault();e.stopPropagation();e.dataTransfer.dropEffect=U.busy?'none':'copy';
  if(target!==row){clear();target=row;row.classList.add('phrase-audio-over');}
 },true);
 document.addEventListener('dragleave',e=>{if(target&&!target.contains(e.relatedTarget))clear();},true);
 document.addEventListener('dragend',clear,true);
 document.addEventListener('drop',e=>{
  const row=rowFor(e);if(!row)return;
  const files=Array.from(e.dataTransfer?.files||[]);if(!files.length&&!isFile(e))return;
  e.preventDefault();e.stopImmediatePropagation();clear();
  if(U.busy){report(row.dataset.uxRow||row.dataset.swapRow,'Aguarde a tarefa atual terminar para importar outro áudio.');return;}
  if(files.length!==1){report(row.dataset.uxRow||row.dataset.swapRow,'Arraste apenas um arquivo de áudio para cada frase.');return;}
  U.importAudio(row.dataset.uxRow||row.dataset.swapRow,files[0]);
 },true);
 document.addEventListener('swap:import-status',e=>{if(e.detail.folder===folder)report(e.detail.rowId,e.detail.message);});
 document.addEventListener('swap:finished',e=>{
  const {origin,rowId,status,error}=e.detail;
  if(origin!=='audio-import'&&origin!=='audio-duration')return;
  const row=U.plan?.itens.find(r=>r.id===rowId);
  if(origin==='audio-duration'){
   report(rowId,status==='concluido'&&row?.audio?.fit
    ?'Áudio preparado na velocidade original. Ouça e aprove nesta frase.'
    :error||'O preparo do áudio foi interrompido. Tente novamente.');
  }else{
   report(rowId,status==='concluido'
    ?row?.audio?.fit?'Áudio importado. Ouça e aprove nesta frase.'
     :row?.audio?.status==='regenerar_longo'?'Áudio importado. Clique em “Abrir espaço e preparar áudio” na fala.':'Áudio importado. Confira a duração nesta frase.'
    :error||'A importação não foi concluída. Tente novamente.');
  }
 });
 let work=folder;document.addEventListener('swap:render',()=>{clear();if(work!==folder){work=folder;feedback=null;status.hidden=true;}showFeedback();});
})();
