/* Etapa 3.2: um botão só gera as falas que faltam, com quantidade, caracteres e custo estimado.
   Clicar no botão é a autorização de envio; serviço e modelo vêm de Ajustes. */
(() => {
 const U=window.SwapUX,$=id=>document.getElementById(id);if(!U)return;
 const voices=$('swap-voices');
 const brief=document.createElement('section');brief.className='voice-brief';brief.innerHTML='<h3 id="voice-main-title">Preparar falas</h3><p id="voice-main-info" class="meta"></p><p id="voice-service" class="meta"></p><button type="button" id="voice-next">Continuar</button><p id="voice-cost-note" class="meta"></p><p id="voice-last-result" class="meta" role="status"></p>';
 const settings=document.createElement('details');settings.id='voice-settings';settings.innerHTML='<summary id="voice-settings-title">Vozes dos speakers</summary>';
 voices.before(brief,settings);settings.append(voices);$('ux-voice-gate').hidden=true;
 const advanced=document.createElement('details');advanced.id='voice-advanced';advanced.innerHTML='<summary>Ajustes de duração e regeneração</summary>';advanced.append($('swap-duration-panel'));
 advanced.append($('swap-regenerate').closest('label'),$('swap-autofit').closest('label'));voices.append(advanced);
 const help=document.createElement('details');help.className='voice-help';help.innerHTML='<summary>Como funciona a geração</summary>';
 [...voices.children].filter(n=>n.tagName==='P'&&!n.id).forEach(n=>help.append(n));voices.append(help);
 // Serviço e modelo ficam em Ajustes; aqui só aparecem para trocar neste projeto.
 const serviceRow=$('swap-provider').closest('.row'),other=document.createElement('details');other.id='voice-other-service';
 other.innerHTML='<summary>Usar outro serviço só neste projeto</summary><p class="meta">O padrão de todos os projetos fica em <a href="/#/ajustes">Ajustes → Integrações e APIs</a>.</p>';
 serviceRow.before(other);other.append(serviceRow);
 // O botão principal autoriza o envio; a caixa e o botão antigo ficam fora da tela.
 $('swap-send').closest('label').hidden=true;$('swap-generate').hidden=true;
 brief.after($('swap-inline-progress'));
 let work='',missingBefore=null,prices={},demo=false;
 fetch('/api/ajustes').then(r=>r.json()).then(d=>{prices=d.voz_padrao?.custo_1k||{};state();}).catch(()=>{});
 const names={elevenlabs:'ElevenLabs',minimax:'MiniMax'};
 const money=v=>v.toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2});
 function toSend(selected){
  const regenerate=$('swap-regenerate').checked;
  return selected.filter(r=>U.canGenerate(r)&&(regenerate||!r.audio?.fit));
 }
 function estimate(rows){
  const chars=rows.reduce((n,r)=>n+(r.novo||'').length,0),provider=$('swap-provider').value,price=prices[provider];
  const parts=[rows.length+(rows.length===1?' fala':' falas'),chars.toLocaleString('pt-BR')+' caracteres'];
  if(demo)parts.push('sem créditos');else if(typeof price==='number')parts.push('≈ US$ '+money(chars/1000*price));
  return {chars,price,label:parts.join(' · ')};
 }
 function needsConsent(){
  if(demo||$('swap-consent').checked)return false;
  const voices=new Map([...document.querySelectorAll('[data-swap-voice]')].map(i=>[i.dataset.swapVoice,i.value.trim()]));
  return toSend(U.plan?.itens.filter(row=>row.aprovado)||[]).some(row=>!voices.get(row.speaker));
 }
 async function send(){
  if(needsConsent()){
   settings.open=true;const label=$('swap-consent').closest('label');label.classList.add('voice-attention');label.scrollIntoView({block:'center',behavior:'smooth'});
   $('voice-last-result').textContent='Para clonar as vozes, confirme abaixo que você tem autorização dos speakers. Ou informe uma voz existente para cada speaker.';return;
  }
  $('swap-send').checked=true;$('voice-last-result').textContent='';$('swap-generate').click();
 }
 function state(){
  const p=U.plan;if(!p)return;demo=!!window.RMDemo?.active;
  const selected=p.itens.filter(r=>r.aprovado),missing=selected.filter(r=>!r.audio?.fit),listen=selected.filter(r=>r.audio?.fit&&!r.audio.aprovado),regenerate=$('swap-regenerate').checked;
  if(work!==folder){work=folder;settings.open=false;missingBefore=missing.length;$('voice-last-result').textContent='';}
  if(missingBefore>0&&!missing.length&&!U.busy)settings.open=false;missingBefore=missing.length;
  const rows=toSend(selected),e=estimate(rows),provider=$('swap-provider').value;
  $('voice-main-title').textContent=U.busy?'Trabalho em andamento':!selected.length?'Selecione os textos':missing.length?missing.length+(missing.length===1?' fala para gerar':' falas para gerar'):'Os áudios estão prontos';
  $('voice-main-info').textContent=U.busy?'Você pode alternar entre textos, geração e aprovação. Aguarde para editar.':!selected.length?'Escolha os textos em 3.1 antes de gerar as vozes.':missing.length?'As falas já prontas são mantidas. Só as que faltam são enviadas.':listen.length?listen.length+' áudios aguardam sua aprovação. Você não precisa gerar tudo novamente.':'Todos os '+selected.length+' áudios selecionados estão aprovados. Continue para os takes.';
  $('voice-service').textContent=demo?'Demonstração · vozes geradas neste computador, sem serviço externo.':'Voz: '+(names[provider]||provider)+' · '+($('swap-model').selectedOptions[0]?.textContent||'');
  const sending=selected.length&&(missing.length||regenerate)&&rows.length;
  const b=$('voice-next');b.hidden=U.busy;b.disabled=!!sending&&$('swap-generate').disabled;
  b.textContent=!selected.length?'Conferir textos':sending?(regenerate?'Regenerar ':'Gerar ')+e.label:listen.length?'Ouvir e aprovar '+listen.length+' áudios':'Continuar para os takes';
  $('voice-cost-note').textContent=!sending||demo?'':typeof e.price==='number'?'Estimativa pelo preço informado em Ajustes. Ao clicar, as frases vão para '+(names[provider]||provider)+' e consomem créditos.':'Ao clicar, as frases vão para '+(names[provider]||provider)+' e consomem créditos. Informe o preço por 1.000 caracteres em Ajustes para ver o custo estimado.';
  b.onclick=()=>{if(!selected.length)$('speech-texts').click();else if(sending)send();else if(listen.length)$('speech-listen').click();else document.querySelector('[data-flow-step="4"]').click();};
  $('voice-settings-title').textContent=missing.length?'Vozes dos speakers':'Opções de voz · gerar novamente';
 }
 document.addEventListener('swap:state',state);document.addEventListener('swap:render',state);
 // Só a geração de falas mostra "concluído"; amostras e duração têm mensagens próprias.
 document.addEventListener('swap:finished',e=>{
  const {status,kind,failedCount}=e.detail;
  if(status!=='concluido'||(kind&&kind!=='vozes'))return;
  $('voice-last-result').textContent=failedCount
   ? (failedCount===1?'1 fala segue sem áudio.':failedCount+' falas seguem sem áudio.')+' Confira o resultado da geração.'
   : 'Concluído. Seus áudios foram salvos.';
  state();
 });
 $('swap-duration-mode').addEventListener('change',()=>{advanced.open=true;});
 $('swap-regenerate').addEventListener('change',state);$('swap-provider').addEventListener('change',state);$('swap-model').addEventListener('change',state);
 document.addEventListener('swap:step',state);document.addEventListener('ripagem:demo',state);state();
 window.VoiceStage={estimate:()=>{const p=U.plan;return p?estimate(toSend(p.itens.filter(r=>r.aprovado))):null;},send};
})();
