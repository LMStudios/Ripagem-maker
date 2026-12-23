routes['/ajustes']=async()=>{
  const data=await api('/api/ajustes');
  $('#view').innerHTML=`<div class="page-h"><div><h1>Ajustes</h1><p>Gerencie chaves, pastas, atualizações e espaço em disco.</p></div></div><section class="card"><h2>Transcrição e cortes</h2><p class="small mute">Defina pausas, expressões e durações usadas nos cortes de microleads.</p><a class="btn" href="#/regras">Configurar regras de corte →</a></section><div class="card"><h2>Pasta principal dos arquivos</h2><p class="small mute">A ferramenta cria as subpastas Fatiador, Montagens e Biblioteca. Os trabalhos antigos continuam disponíveis no local anterior; não serão movidos.</p><label class="f">Pasta principal<input id="storage-path" type="text" value="${esc(data.pasta_principal)}" placeholder="Ex.: /Users/seu-usuario/Documents/Ripagem Maker"></label><div class="row" style="margin-top:12px"><button class="btn" id="storage-choose">Escolher pasta…</button><button class="btn pri" id="storage-save">Salvar pasta principal</button><button class="btn" id="storage-default">Usar pastas padrão</button></div><p class="small mute">No Ripagem Maker.app, “Escolher pasta” abre o seletor do Mac. No navegador, cole o caminho completo no campo.</p><p id="storage-message" role="status"></p><div id="storage-folders"></div></div>`;
  window.mountThemeSetting(document.querySelector('#view .page-h'));
  function show(d){$('#storage-folders').innerHTML='<h3>Destino dos novos arquivos</h3>'+Object.entries(d.pastas).map(([k,v])=>`<p><b>${{fatiador:'Troca de potes',montagens:'Vídeos e XMLs de ML',videos:'Vídeos de origem'}[k]}</b><br><span class="mono small">${esc(v)}</span></p>`).join('');}
  show(data);
  const choose={postMessage:()=>window.webkit?.messageHandlers?.chooseStorage?.postMessage({})};
  $('#storage-choose').onclick=()=>{if(window.webkit?.messageHandlers?.chooseStorage)choose.postMessage({});else{$('#storage-message').textContent='Cole o caminho completo da pasta no campo acima e clique em Salvar pasta principal.';$('#storage-path').focus();}};
  window.onStorageFolderSelected=e=>{if($('#storage-path'))$('#storage-path').value=e.detail;};
  window.removeEventListener('dr-folder-selected',window.previousStorageListener);window.previousStorageListener=window.onStorageFolderSelected;window.addEventListener('dr-folder-selected',window.previousStorageListener);
  async function save(value){const b=$('#storage-save');b.disabled=true;try{const d=await post('/api/ajustes',{pasta_principal:value});$('#storage-path').value=d.pasta_principal;show(d);$('#storage-message').textContent='Pasta salva. Os próximos trabalhos usarão este destino; não precisa reiniciar.';}catch(e){$('#storage-message').textContent=e.message;}finally{b.disabled=false;}}
  $('#storage-save').onclick=()=>save($('#storage-path').value);$('#storage-default').onclick=()=>save('');
};

// Limpeza acessível em Ajustes; andamento continua mesmo ao trocar de página.
const storageSettingsRoute=routes['/ajustes'];
routes['/ajustes']=async()=>{
 await storageSettingsRoute();
 let token=null,pending=null,timer=null;
 const size=n=>{if(!n)return '0 MB';if(n<1024**2)return Math.ceil(n/1024)+' KB';return n>=1024**3?(n/1024**3).toFixed(1)+' GiB':(n/1024**2).toFixed(1)+' MB';};
 const box=document.createElement('section');box.className='card';box.id='cleanup-card';box.innerHTML=`<h2>Limpeza segura de materiais</h2><p>Economize espaço sem perder trabalhos ou quebrar as mídias no Premiere.</p><ul class="small mute"><li>Consolida cópias idênticas no APFS, mantendo cada arquivo e seu caminho.</li><li>Remove somente caches de compilação que o app pode recriar.</li><li>Preserva vídeos originais, transcrições, áudios, XMLs e versões anteriores.</li></ul><p class="small mute">A análise inclui as pastas atuais e anteriores configuradas no aplicativo. Não mexe em outras pastas do Mac. Execute quando não houver trabalhos em andamento.</p><p id="cleanup-free"></p><div class="row"><button class="btn" id="cleanup-analyze">Analisar espaço</button><button class="btn pri" id="cleanup-run" disabled>Executar limpeza segura</button></div><div id="cleanup-progress" hidden style="margin-top:16px"><p id="cleanup-step" role="status"></p><progress id="cleanup-bar" max="1" style="width:100%;accent-color:var(--acc)"></progress><button class="btn" id="cleanup-cancel">Cancelar</button></div><p id="cleanup-error" role="alert" class="err"></p><div id="cleanup-analysis" aria-live="polite"></div><div id="cleanup-result" aria-live="polite"></div>`;
 $('#view').append(box);
 const get=id=>document.getElementById(id);
 function lock(value){get('cleanup-analyze').disabled=value;get('cleanup-run').disabled=value||!token;get('storage-save').disabled=value;get('storage-default').disabled=value;}
 function analyzed(a){token=a&&(a.duplicados||a.caches)?a.token:null;get('cleanup-analysis').innerHTML=a?`<div class="banner" style="display:block"><b>${a.duplicados} cópia(s) para otimizar · ${a.caches} arquivo(s) de cache</b><p>Duplicação detectada: até ${size(a.duplicacao_bytes)} · caches: ${size(a.cache_bytes)}.</p><p class="small mute">${size(a.ja_otimizado_bytes)} de cópias já estão consolidadas. O espaço recuperado é medido ao terminar. No APFS, algumas cópias podem já compartilhar armazenamento.</p>${a.exemplos?.length?`<details><summary>Ver cópias encontradas</summary>${a.exemplos.map(p=>`<p class="mono small">${esc(p)}</p>`).join('')}</details>`:''}${!token?'<p>Não há acúmulo seguro para limpar agora.</p>':''}</div>`:'';lock(!!pending);}
 function result(r){get('cleanup-result').innerHTML=r?`<div class="banner" style="display:block"><b>Última limpeza: ${size(r.liberado_bytes)} recuperados</b><p>${r.consolidados} cópia(s) consolidada(s) · ${r.caches_removidos} cache(s) removido(s).</p><p class="small mute">Originais, transcrições, áudios, XMLs e caminhos das mídias preservados.</p>${(r.avisos||[]).map(w=>`<p class="small">${esc(w)}</p>`).join('')}</div>`:'';}
 async function status(){const s=await api('/api/limpeza');if(!box.isConnected)return;get('cleanup-free').textContent='Espaço livre nos discos utilizados: '+size(s.livre_bytes);result(s.ultima);}
 async function poll(){if(!pending||!get('cleanup-card'))return;try{
  const j=await api('/api/ml/job/'+pending);if(!box.isConnected)return;get('cleanup-step').textContent=j.step;
  if(j.status==='na_fila'||j.progresso?.indeterminado)get('cleanup-bar').removeAttribute('value');else get('cleanup-bar').value=j.pct||0;
  if(['na_fila','executando'].includes(j.status)){timer=setTimeout(poll,1500);return;}
  pending=null;sessionStorage.removeItem('ripagem.cleanup');get('cleanup-cancel').hidden=true;
  if(j.status==='concluido'){if(j.result?.token)analyzed(j.result);else{token=null;get('cleanup-analysis').innerHTML='';result(j.result);}}else{token=null;get('cleanup-error').textContent=j.error||(j.status==='cancelado'?'Operação cancelada. Os arquivos de trabalho foram preservados.':'A operação não terminou. Analise novamente.');}
  lock(false);await status();
 }catch(e){if(box.isConnected){get('cleanup-error').textContent='Não foi possível consultar o progresso. Tentando novamente…';timer=setTimeout(poll,4000);}}}
 async function start(endpoint,body={}){get('cleanup-error').textContent='';lock(true);try{const j=await post(endpoint,body);pending=j.id;sessionStorage.setItem('ripagem.cleanup',j.id);if(!box.isConnected)return;get('cleanup-progress').hidden=false;get('cleanup-cancel').hidden=false;get('cleanup-step').textContent='Aguardando início…';get('cleanup-bar').removeAttribute('value');poll();}catch(e){get('cleanup-error').textContent=e.message;lock(false);}}
 get('cleanup-analyze').onclick=()=>start('/api/limpeza/analisar');get('cleanup-run').onclick=()=>token&&start('/api/limpeza/executar',{token});get('cleanup-cancel').onclick=()=>pending&&post('/api/ml/job/'+pending+'/cancelar');
 await status();pending=sessionStorage.getItem('ripagem.cleanup');if(pending){get('cleanup-progress').hidden=false;lock(true);poll();}
};

const settingsWithCleanup=routes['/ajustes'];
routes['/ajustes']=async()=>{
 await settingsWithCleanup();
 const d=await api('/api/ajustes');
 const card=document.createElement('section');card.className='card';
 card.innerHTML=`<h2>Limpar o início das trocas de fala</h2><p>Remova o resquício do áudio antigo antes de cada fala substituída e feche o intervalo em todas as trilhas.</p><label class="f">Margem à esquerda (ms)<input id="speech-margin" type="number" min="0" max="500" step="10" value="${Number(d.margem_fala_ms??200)}"></label><p class="small mute">0 desativa. Padrão: 200 ms. Fragmentos de até 120 ms entre trocas próximas também são removidos. Ajuste a margem e confira a prévia para não cortar a palavra anterior. Áudio e vídeo avançam juntos; a fala nova começa imediatamente após o corte, sem vazio. Aplica às próximas prévias e XMLs do Fatiador; arquivos já exportados continuam iguais.</p><button class="btn pri" id="speech-margin-save">Salvar margem</button><p id="speech-margin-status" role="status"></p>`;
 document.querySelector('#view .page-h').after(card);
 if(!Object.prototype.hasOwnProperty.call(d,'margem_fala_ms')){card.querySelector('button').disabled=true;card.querySelector('[role=status]').textContent='Para ativar este novo ajuste, feche o app com ⌘Q e abra novamente. A chave de voz desta sessão precisará ser informada outra vez.';}
 card.querySelector('#speech-margin-save').onclick=async()=>{
  const b=card.querySelector('button');const value=Number(card.querySelector('input').value);b.disabled=true;
  try{if(!Number.isInteger(value)||value<0||value>500)throw Error('Informe de 0 a 500 ms.');await post('/api/ajustes',{margem_fala_ms:value});card.querySelector('[role=status]').textContent='Margem salva. Gere uma nova prévia ou um novo XML para aplicar.';}catch(e){card.querySelector('[role=status]').textContent=e.message;}finally{b.disabled=false;}
 };
};

const settingsBeforeAssembly=routes['/ajustes'];
routes['/ajustes']=async()=>{
 await settingsBeforeAssembly();
 const card=document.createElement('section');card.className='card';
 card.innerHTML=`<h2>Transcrição · AssemblyAI</h2><p id="assembly-state" role="status">Consultando configuração…</p><label class="f">Chave da API<input id="assembly-key" type="password" autocomplete="off" spellcheck="false" placeholder="Cole a chave para configurar ou substituir"></label><p class="small mute">Salva somente neste computador. Cada pessoa configura sua própria chave. A transcrição envia o áudio selecionado ao AssemblyAI e pode consumir créditos.</p><button class="btn pri" id="assembly-save" disabled>Salvar chave</button><p id="assembly-result" role="status"></p>`;
 document.querySelector('#view .page-h').after(card);
 const input=card.querySelector('input'),button=card.querySelector('button'),state=card.querySelector('#assembly-state'),message=card.querySelector('#assembly-result');
 try{const d=await api('/api/assembly-chave');state.textContent=d.configurada?'Chave configurada. Cole outra abaixo se quiser substituir.':'Nenhuma chave configurada.';button.disabled=false;}
 catch(e){state.textContent='Feche o app e abra novamente para ativar este novo ajuste.';return;}
 button.onclick=async()=>{
  button.disabled=true;message.textContent='Salvando…';
  try{await post('/api/assembly-chave',{chave:input.value.trim()});input.value='';state.textContent='Chave configurada.';message.textContent='Chave salva. As próximas transcrições já usarão esta chave; não precisa reiniciar.';}
  catch(e){message.textContent=e.message;}
  finally{button.disabled=false;}
 };
};

document.addEventListener('DOMContentLoaded', async () => {
 try {
  const release = await api('/api/atualizacoes/disponivel');
  if (!release.disponivel || sessionStorage.getItem('rm.update.depois') === release.versao) return;
  const banner = document.createElement('div');
  banner.className = 'card';
  banner.style.cssText = 'position:fixed;inset:auto 16px 16px auto;width:min(360px,calc(100vw - 32px));box-sizing:border-box;z-index:50';
  banner.innerHTML = '<p><strong>Atualização disponível</strong></p><p data-update-notes></p><div class="row"><a class="btn pri" href="#/ajustes?atualizacoes">Ver atualização</a><button type="button" class="btn ghost">Depois</button></div>';
  banner.querySelector('[data-update-notes]').textContent = 'Versão ' + release.versao;
  banner.querySelector('a').onclick = () => banner.remove();
  banner.querySelector('button').onclick = () => {
   sessionStorage.setItem('rm.update.depois', release.versao);
   banner.remove();
  };
  document.body.append(banner);
 } catch (error) { /* A consulta manual mostra erros de conexão. */ }
});

const settingsBeforeUpdates=routes['/ajustes'];
routes['/ajustes']=async()=>{
 await settingsBeforeUpdates();
 const box=document.createElement('section');box.className='card';
 box.innerHTML=`<h2>Versão e atualizações</h2><p id="update-version">Consultando versão…</p><div class="row"><button type="button" class="btn" id="update-check">Verificar atualizações</button><button type="button" class="btn pri" id="update-install" hidden>Atualizar agora</button><button type="button" class="btn ghost" id="update-cancel" hidden>Cancelar espera</button></div><p id="update-notes" role="status"></p><details><summary>Instalar um ZIP manualmente</summary><p>Recebeu uma versão nova? Escolha o ZIP de atualização enviado pelo responsável pelo Ripagem Maker. O mesmo pacote serve para Mac e Windows.</p><label class="f">Pacote de atualização<input type="file" accept=".zip" id="update-file"></label><p class="small mute">Use apenas pacotes de quem mantém o aplicativo. Trabalhos, chaves e configurações são preservados; uma cópia do código anterior é guardada. Termine as tarefas antes de atualizar. Depois, feche e abra o app.</p><button class="btn pri" id="update-apply" disabled>Aplicar atualização</button></details><p role="status" id="update-result"></p>`;
 document.querySelector('#view .page-h').after(box);
 const input=box.querySelector('input'),button=box.querySelector('#update-apply'),message=box.querySelector('#update-result');
 try{const d=await api('/api/versao');box.querySelector('#update-version').textContent='Versão instalada: '+d.versao;if(d.reinicio_necessario){message.textContent='Atualização aplicada. Feche e abra o aplicativo.';input.disabled=true;box.querySelector('#update-check').disabled=true;return;}}
 catch(e){box.querySelector('#update-version').textContent='Feche e abra o app para ativar o atualizador.';input.disabled=true;return;}
 const check = box.querySelector('#update-check'), install = box.querySelector('#update-install');
 const cancel = box.querySelector('#update-cancel'), notes = box.querySelector('#update-notes');
 check.disabled = false;
 let release, waiting = false;
 cancel.onclick = () => { waiting = false; };
 check.onclick = async () => {
  check.disabled = true;
  install.hidden = true;
  message.textContent = '';
  notes.textContent = 'Buscando a última versão…';
  try {
   release = await api('/api/atualizacoes/disponivel');
   install.hidden = !release.disponivel;
   notes.textContent = release.disponivel ? 'Versão ' + release.versao + (release.notas ? ' · ' + release.notas : '')
    : release.configurado ? 'Nenhuma atualização disponível.' : 'A busca online precisa do login da equipe. Você também pode instalar um ZIP.';
  } catch (error) { notes.textContent = error.message; }
  finally { check.disabled = false; }
 };
 install.onclick = async () => {
  check.disabled = install.disabled = input.disabled = button.disabled = true;
  waiting = true;
  let applied = false;
  const waitUntil = Date.now() + 120000;
  message.textContent = 'Verificando se o aplicativo pode atualizar…';
  try {
   while (waiting && box.isConnected) {
    const response = await fetch('/api/atualizacoes/instalar', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({versao:release.versao})});
    const result = await response.json();
    if (response.ok) {
     applied = true;
     message.textContent = 'Versão ' + result.versao + ' aplicada. Feche e abra o app para continuar.';
     if (window.ripagemDesktop?.restart_after_update) {
      const restart = await window.ripagemDesktop.restart_after_update();
      if (restart.ok) message.textContent = 'Reabrindo o aplicativo…';
     }
     return;
    }
    if (!result.aguardar) throw Error(result.erro || 'Não foi possível atualizar.');
    const tasks = result.tarefas?.join(', ');
    const waitingFor = tasks ? 'Aguardando: ' + tasks + '.' : 'Aguardando tarefas em andamento.';
    if (Date.now() >= waitUntil) throw Error(waitingFor + ' Termine ou cancele a tarefa no projeto e clique em Atualizar agora.');
    message.textContent = waitingFor + ' A instalação começa assim que o app estiver livre.';
    cancel.hidden = false;
    await new Promise(resolve => setTimeout(resolve, 4000));
   }
   message.textContent = 'Espera cancelada.';
  } catch (error) {
   message.textContent = applied ? 'Atualização aplicada. Feche e abra o aplicativo.' : error.message;
  } finally {
   cancel.hidden = true;
   if (!applied) {
    check.disabled = install.disabled = input.disabled = false;
    button.disabled = !input.files.length;
   }
  }
 };
 if (location.hash.includes('?atualizacoes')) check.click();
 input.onchange=()=>{button.disabled=!input.files.length;message.textContent='';};
 button.onclick=async()=>{
  const file=input.files[0];if(!file)return;
  if(file.size>25*1024*1024){message.textContent='O pacote deve ter até 25 MB.';return;}
  button.disabled=true;input.disabled=true;message.textContent='Verificando e aplicando atualização…';let success=false;
  try{const response=await fetch('/api/atualizar',{method:'POST',headers:{'Content-Type':'application/zip'},body:file});const d=await response.json();if(!response.ok)throw Error(d.erro||'Não foi possível atualizar.');success=true;message.textContent='Versão '+d.versao+' aplicada. Feche e abra o Ripagem Maker para continuar. Não precisa reinstalar.';}
  catch(e){message.textContent=e.message;}
  finally{if(!success){button.disabled=false;input.disabled=false;}}
 };
};

const settingsBeforeIntegrations=routes['/ajustes'];
routes['/ajustes']=async()=>{
 await settingsBeforeIntegrations();
 document.getElementById('assembly-save')?.closest('section')?.remove();
 const card=document.createElement('section');card.className='card';card.innerHTML='<h2>Integrações e APIs</h2><p>Configure uma vez neste computador. As chaves permanecem após fechar e atualizar o app e são guardadas no cofre do sistema.</p>';
 document.querySelector('#view .page-h').after(card);
 let status;try{status=await api('/api/integracoes');}catch(e){card.append(document.createTextNode('Feche e abra o app para ativar Integrações e APIs.'));return;}
 for(const [provider,name] of [['assemblyai','AssemblyAI · transcrição'],['elevenlabs','ElevenLabs · vozes'],['minimax','MiniMax · opcional'],['gemini','Gemini · adaptação do modo de uso'],['gemini_midia','Google · cenas parecidas (pago)']]){
  const row=document.createElement('div');row.className='card';row.innerHTML=`<h3>${name}</h3><p data-api-state></p><label class="f">Chave da API<input type="password" autocomplete="off" spellcheck="false" placeholder="Cole somente para configurar ou substituir"></label><div class="row"><button class="btn pri" data-api-save>Salvar chave</button><button class="btn" data-api-test>Testar conexão</button><button class="btn" data-api-remove>Remover chave</button></div><p role="status" data-api-message></p>`;if(provider==='minimax'){const more=document.createElement('details');more.innerHTML='<summary>Outra integração de voz · MiniMax</summary>';more.append(row);card.append(more);}else card.append(row);
  if(provider==='gemini'){const note=document.createElement('p');note.className='small mute';note.textContent='Gemini 3.5 Flash-Lite: use uma chave de projeto sem faturamento ativo para a faixa gratuita. Há cotas; o app não controla o plano do Google. Textos enviados na faixa gratuita podem ser usados para melhorar os serviços do Google.';row.append(note);const link=document.createElement('a');link.href='https://aistudio.google.com/apikey';link.target='_blank';link.rel='noopener noreferrer';link.textContent='Criar ou consultar minha chave no Google AI Studio';row.append(link);}
  if(provider==='gemini_midia'){const note=document.createElement('p');note.className='small mute';note.textContent='Gera a imagem e o vídeo de "Criar cena parecida", na etapa Takes. Não tem faixa gratuita: use uma chave de um projeto do Google com faturamento ativo, diferente da chave gratuita do modo de uso. Cada imagem custa cerca de US$ 0,04 e cada segundo de vídeo cerca de US$ 0,07, e o app mostra o valor antes de gerar.';row.append(note);const link=document.createElement('a');link.href='https://aistudio.google.com/apikey';link.target='_blank';link.rel='noopener noreferrer';link.textContent='Criar uma chave no Google AI Studio';row.append(link);}
  const input=row.querySelector('input'),message=row.querySelector('[data-api-message]');
  function state(d){row.querySelector('[data-api-state]').textContent=(d.configurada?'Configurada · ':'Não configurada · ')+d.armazenamento+(d.aviso?' · '+d.aviso:'');row.querySelector('[data-api-test]').disabled=!d.configurada||provider==='minimax';row.querySelector('[data-api-test]').hidden=provider==='minimax';row.querySelector('[data-api-remove]').disabled=!d.configurada;}
  state(status[provider]||{configurada:false,armazenamento:'Reabra o app atualizado para ativar este serviço'});
  async function action(acao){
   row.querySelectorAll('button').forEach(b=>b.disabled=true);message.textContent=acao==='testar'?'Testando conexão…':'Salvando…';
   try{const d=await post('/api/integracoes',{servico:provider,acao,...(acao==='salvar'?{chave:input.value.trim()}:{})});input.value='';status=await api('/api/integracoes');state(status[provider]||{configurada:false,armazenamento:'Reabra o app atualizado para ativar este serviço'});message.textContent=acao==='testar'?d.mensagem:acao==='remover'?'Chave removida deste computador.':'Chave salva no cofre do sistema. Já está disponível para as próximas tarefas.'+(d.retomadas?` ${d.retomadas===1?'Uma VSL que tinha parado pela chave continuou sozinha.':d.retomadas+' VSLs que tinham parado pela chave continuaram sozinhas.'}`:'');}
   catch(e){message.textContent=e.message;}
   finally{row.querySelector('[data-api-save]').disabled=false;state(status[provider]||{configurada:false,armazenamento:'Reabra o app atualizado para ativar este serviço'});}
  }
  row.querySelector('[data-api-save]').onclick=()=>action('salvar');row.querySelector('[data-api-test]').onclick=()=>action('testar');row.querySelector('[data-api-remove]').onclick=()=>action('remover');
 }
 // Serviço e modelo padrão: a etapa Falas só mostra um resumo e permite trocar para um projeto específico.
 const voice=document.createElement('div');voice.className='card';voice.id='voice-defaults';
 const MODELS={elevenlabs:[['eleven_multilingual_v2','Multilingual v2'],['eleven_turbo_v2_5','Turbo v2.5'],['eleven_v3','Eleven v3']],minimax:[['speech-2.8-hd','Speech 2.8 HD'],['speech-2.8-turbo','Speech 2.8 Turbo']]};
 voice.innerHTML='<h3>Voz padrão dos novos projetos</h3><p class="small mute">A etapa Falas usa este serviço e este modelo. Em um projeto específico você ainda pode escolher outro.</p><div class="row"><label class="f">Serviço<select data-voice-provider><option value="elevenlabs">ElevenLabs</option><option value="minimax">MiniMax</option></select></label><label class="f">Modelo<select data-voice-model></select></label></div><div class="row"><label class="f">ElevenLabs · US$ por 1.000 caracteres<input type="number" min="0" max="100" step="0.01" inputmode="decimal" data-voice-price="elevenlabs" placeholder="Ex.: 0,30"></label><label class="f">MiniMax · US$ por 1.000 caracteres<input type="number" min="0" max="100" step="0.01" inputmode="decimal" data-voice-price="minimax" placeholder="Opcional"></label></div><p class="small mute">Use o valor do seu plano. Com o preço preenchido, o botão de gerar falas mostra uma estimativa antes do envio. Regenerações e clonagem podem custar mais.</p><button class="btn pri" data-voice-save>Salvar voz padrão</button><p role="status" data-voice-message></p>';
 card.append(voice);
 const vp=voice.querySelector('[data-voice-provider]'),vm=voice.querySelector('[data-voice-model]');
 const fillModels=()=>{vm.innerHTML=MODELS[vp.value].map(([id,n])=>`<option value="${id}">${n}</option>`).join('');};
 try{const d=(await api('/api/ajustes')).voz_padrao||{};vp.value=d.provider||'elevenlabs';fillModels();if(d.model)vm.value=d.model;for(const [k,v] of Object.entries(d.custo_1k||{})){const i=voice.querySelector(`[data-voice-price="${k}"]`);if(i)i.value=v;}}catch(e){fillModels();}
 vp.onchange=fillModels;
 voice.querySelector('[data-voice-save]').onclick=async()=>{const b=voice.querySelector('[data-voice-save]'),m=voice.querySelector('[data-voice-message]');b.disabled=true;try{const custo_1k={};voice.querySelectorAll('[data-voice-price]').forEach(i=>{if(i.value.trim()!=='')custo_1k[i.dataset.voicePrice]=Number(i.value);});await post('/api/ajustes/voz',{provider:vp.value,model:vm.value,custo_1k});m.textContent='Voz padrão salva. Vale para os projetos que ainda não escolheram outro serviço.';}catch(e){m.textContent=e.message;}finally{b.disabled=false;}};
 const note=document.createElement('p');note.className='small mute';note.textContent='Testar conexão consulta o serviço sem gerar áudio ou transcrição. Cada colega usa as próprias chaves. As chaves não acompanham os pacotes de atualização.';card.append(note);
};

// Conta HeyGen (Avatar HeyGen): cartão próprio, fora da lista de chaves de API — o acesso vem do login no HeyGen.
const settingsBeforeHeygen=routes['/ajustes'];
routes['/ajustes']=async()=>{
 await settingsBeforeHeygen();
 const header=document.querySelector('#view .page-h');
 if(!header||!location.hash.startsWith('#/ajustes')||!window.RMHeygen||document.querySelector('#view > .hg-account'))return;
 const {card}=window.RMHeygen.accountCard(document.createElement('div'),{title:'Conta HeyGen · Avatar'});
 const note=document.createElement('p');note.className='small mute';note.innerHTML='Usada pela ferramenta <a href="#/ferramenta/heygen">Avatar HeyGen</a> e pela etapa de avatar dos projetos.';card.append(note);
 const integrations=[...document.querySelectorAll('#view > section.card')].find(s=>/Integrações e APIs/.test(s.querySelector('h2')?.textContent||''));
 (integrations||header).after(card);
};

const settingsBeforeVisualMargin=routes['/ajustes'];
routes['/ajustes']=async()=>{
 await settingsBeforeVisualMargin();const d=await api('/api/ajustes');
 const card=document.createElement('section');card.className='card';card.innerHTML=`<h2>Margem dos takes</h2><p>Estende os takes antes e depois da fala substituída ou da aparição aprovada do produto antigo.</p><label class="f">Margem de cada lado (ms)<input type="number" min="0" max="3000" step="100" value="${Number(d.margem_visual_ms??1500)}"></label><p class="small mute">Padrão de 1.500 ms em cada lado, dentro dos limites de cobertura do projeto. Janelas próximas se unem sem sobrepor takes. Prepare os takes e gere um novo XML após alterar. O fechamento das margens de fala também ajusta as imagens para manter a sincronização.</p><button class="btn pri">Salvar margem visual</button><p role="status"></p>`;
 document.querySelector('#view .page-h').after(card);
 card.querySelector('button').onclick=async()=>{const b=card.querySelector('button');b.disabled=true;try{const value=Number(card.querySelector('input').value);if(!Number.isInteger(value)||value<0||value>3000)throw Error('Informe de 0 a 3000 ms.');await post('/api/ajustes',{margem_visual_ms:value});card.querySelector('[role=status]').textContent='Margem salva. Prepare os takes novamente e gere o XML.';}catch(e){card.querySelector('[role=status]').textContent=e.message;}finally{b.disabled=false;}};
};

const settingsBeforeOcrAccelerator=routes['/ajustes'];
routes['/ajustes']=async()=>{
 await settingsBeforeOcrAccelerator();const heading=document.querySelector('#view .page-h');if(location.hash!=='#/ajustes'||!heading)return;
 let d=(await api('/api/ajustes')).acelerador_ocr;if(!d)return;
 const card=document.createElement('section');card.className='card';card.id='ocr-accelerator';
 const name={coreml:'CoreML, no Mac',dml:'DirectML, no Windows'}[d.tipo];
 card.innerHTML=`<h2>Leitura da imagem com a placa de vídeo</h2><p>A busca do produto antigo na imagem roda no processador, dentro do limite escolhido em Uso do computador. ${name?`Neste computador ela também pode usar a placa de vídeo (${name}).`:'O uso da placa de vídeo está disponível só no Mac e no Windows.'}</p><p class="small mute">Ao ativar, o app lê os mesmos quadros de teste com o processador e com a placa de vídeo. A placa só passa a ser usada se ler o mesmo texto, nas mesmas posições, e mais rápido. Em qualquer falha, a leitura continua no processador.</p><p data-ocr-state></p><div class="row"><button class="btn pri" data-ocr-on>Verificar e ativar</button><button class="btn" data-ocr-off>Desativar</button></div><p role="status"></p>`;
 const msg=card.querySelector('[role=status]');
 function show(){
  const v=d.verificacao;let text=d.ativo?'Ativa: a leitura usa a placa de vídeo.':'Desativada: a leitura usa o processador.';
  if(v)text+=` Última verificação (${v.verificado_em||'—'}): processador ${Number(v.cpu_s||0).toFixed(2).replace('.',',')} s por quadro, placa de vídeo ${Number(v.acelerado_s||0).toFixed(2).replace('.',',')} s.`+(v.motivo?' '+v.motivo:'');
  const r=d.leitura||{};
  if(!d.ativo&&r.placa)text=`A busca de texto usa a placa de vídeo sozinha${r.vezes?`, ${String(r.vezes).replace('.',',')} vezes mais rápida que o processador`:''}. O resto da leitura fica no processador.`;
  else if(!d.ativo&&r.motivo)text+=` Também tentei só a busca de texto: ${r.motivo}.`;
  card.querySelector('[data-ocr-state]').textContent=text;card.querySelector('[data-ocr-off]').disabled=!d.ativo&&!r.placa;
 }
 if(d.automatica){card.querySelector('p').textContent='Neste Mac a busca do produto antigo na imagem já usa a placa de vídeo sozinha, com a leitura conferida contra o processador. Nada a ativar.';card.querySelector('.row').hidden=true;}
 else if(!d.tipo)card.querySelector('.row').hidden=true;else show();
 heading.after(card);
 async function set(on){card.querySelectorAll('button').forEach(b=>b.disabled=true);msg.textContent=on?'Verificando a leitura com a placa de vídeo… pode levar até um minuto.':'Desativando…';
  try{d=(await post('/api/ajustes',{acelerador_ocr:on})).acelerador_ocr;msg.textContent=on?(d.ativo?'Placa de vídeo verificada e ativada para as próximas buscas.':'Mantida a leitura no processador.'):'Leitura no processador.';}
  catch(e){msg.textContent=e.message;}finally{card.querySelectorAll('button').forEach(b=>b.disabled=false);show();}}
 card.querySelector('[data-ocr-on]').onclick=()=>set(true);card.querySelector('[data-ocr-off]').onclick=()=>set(false);
};

const settingsBeforeComputerUse=routes['/ajustes'];
routes['/ajustes']=async()=>{
 await settingsBeforeComputerUse();const heading=document.querySelector('#view .page-h');if(location.hash!=='#/ajustes'||!heading)return;
 let mode=(await api('/api/ajustes')).uso_computador;if(!mode)return;
 const card=document.createElement('section');card.className='card';card.id='computer-use';
 card.innerHTML=`<h2>Uso do computador</h2><p>Escolha quanto do computador o app pode ocupar enquanto lê, separa a música e grava os vídeos. A mudança vale a partir da próxima etapa.</p>
  <label class="f">Enquanto o app trabalha<select><option value="leve">Leve: até metade do processador, com os outros programas na frente</option><option value="rapido">Rápido: usa o computador todo, para quando você não estiver usando</option></select></label><span role="status" class="small mute"></span>`;
 const select=card.querySelector('select'),msg=card.querySelector('[role=status]');select.value=mode;
 select.onchange=async()=>{select.disabled=true;msg.textContent='Salvando…';
  try{mode=(await post('/api/ajustes',{uso_computador:select.value})).uso_computador;msg.textContent='Salvo.';}
  catch(e){msg.textContent=e.message;}finally{select.value=mode;select.disabled=false;}};
 heading.after(card);
};

const settingsBeforeAsrGpu=routes['/ajustes'];
routes['/ajustes']=async()=>{
 await settingsBeforeAsrGpu();const heading=document.querySelector('#view .page-h');if(location.hash!=='#/ajustes'||!heading)return;
 let d=(await api('/api/ajustes')).transcricao_gpu;if(!d)return;
 const card=document.createElement('section');card.className='card';card.id='asr-gpu';
 card.innerHTML=`<h2>Transcrição local com a placa de vídeo</h2><p>A transcrição feita no próprio computador roda no processador, com prioridade baixa para não travar os outros programas. Com uma placa de vídeo NVIDIA, ela pode rodar na placa, bem mais rápido e sem ocupar o processador.</p><p class="small mute" data-gpu-help></p><p data-gpu-state></p><div class="row"><button class="btn pri" data-gpu-on>Ativar placa de vídeo</button><button class="btn" data-gpu-off>Desativar</button></div><p role="status"></p>`;
 const msg=card.querySelector('[role=status]'),on=card.querySelector('[data-gpu-on]'),off=card.querySelector('[data-gpu-off]');
 let timer=null;
 function show(){
  const help=card.querySelector('[data-gpu-help]'),state=card.querySelector('[data-gpu-state]'),row=card.querySelector('.row');
  if(d.tipo==='mlx'){help.textContent='';state.textContent='Neste Mac a transcrição local já usa a placa de vídeo (MLX). Nada a ativar.';row.hidden=true;return;}
  if(d.tipo!=='cuda'){help.textContent='';state.textContent='Neste computador a transcrição local usa o processador.';row.hidden=true;return;}
  if(!d.placa){help.textContent='O motor de transcrição local aceita só placas NVIDIA. Placas Intel e AMD (inclusive o vídeo integrado do processador) não servem: nelas a transcrição continua no processador. Para não usar o processador, a transcrição da VSL pode ir para o AssemblyAI.';state.textContent='Não encontrei uma placa NVIDIA neste computador.';row.hidden=true;return;}
  row.hidden=false;
  const mem=d.placa.memoria_mb?` · ${(d.placa.memoria_mb/1024).toFixed(1).replace('.',',')} GB`:'';
  help.textContent=(d.bibliotecas?'':`Na primeira vez, o app baixa as bibliotecas da NVIDIA (cuBLAS e cuDNN, cerca de ${Math.round(d.download_mb/100)/10} GB) direto do repositório oficial e confere cada arquivo antes de usar. `)+'Depois, testa a transcrição na placa. Ela só passa a ser usada se o teste der certo; se a placa falhar no meio de uma transcrição, o app termina no processador.';
  const v=d.verificacao;let text=`Placa encontrada: ${d.placa.nome}${mem}. `+(d.ativo?'Ativa: a transcrição local usa a placa de vídeo.':'Desativada: a transcrição local usa o processador.');
  if(v)text+=` Último teste (${v.verificado_em||'—'}): `+(v.disponivel?`funcionou em ${Number(v.segundos||0).toFixed(1).replace('.',',')} s.`:(v.motivo||'não funcionou.'));
  state.textContent=text;
  const t=d.tarefa;on.disabled=!!t;off.disabled=!d.ativo||!!t;on.textContent=d.ativo?'Testar de novo':'Ativar placa de vídeo';
  if(t)msg.textContent=`${t.step||'Preparando…'} (${Math.round((t.pct||0)*100)}%)`;
  else if(d.erro&&!d.ativo)msg.textContent=d.erro;
 }
 async function poll(){clearTimeout(timer);if(!card.isConnected)return;
  try{d=(await api('/api/ajustes')).transcricao_gpu||d;}catch(e){}
  const was=!!card.dataset.running;show();
  if(d.tarefa){card.dataset.running='1';timer=setTimeout(poll,2000);}
  else if(was){delete card.dataset.running;msg.textContent=d.ativo?'Pronto: as próximas transcrições locais usam a placa de vídeo.':(d.erro||d.verificacao?.motivo||'A transcrição continua no processador.');}
 }
 async function set(value){on.disabled=off.disabled=true;msg.textContent=value?'Começando…':'Desativando…';
  try{d=(await post('/api/ajustes',{transcricao_gpu:value})).transcricao_gpu;if(!value)msg.textContent='Transcrição local no processador.';}
  catch(e){msg.textContent=e.message;}
  finally{show();if(d.tarefa){card.dataset.running='1';poll();}}}
 on.onclick=()=>set(true);off.onclick=()=>set(false);
 on.title='Baixa o que faltar e testa a transcrição na placa NVIDIA. O processador continua como reserva.';
 show();heading.after(card);if(d.tarefa){card.dataset.running='1';poll();}
};

const settingsBeforeNotifications = routes['/ajustes'];
routes['/ajustes'] = async () => {
  await settingsBeforeNotifications();
  const heading = document.querySelector('#view .page-h');
  if (location.hash !== '#/ajustes' || !heading) return;
  const card = document.createElement('section');
  card.className = 'card';
  card.innerHTML = '<h2>Notificações de tarefas</h2><p>Receba um aviso do sistema quando uma tarefa demorada terminar ou precisar de atenção, mesmo com outra janela aberta.</p><label class="row"><input type="checkbox" id="task-notifications" disabled> Avisar sobre tarefas demoradas</label><p class="small mute">Vale para o modo manual e automático. O sistema pode silenciar avisos no modo Foco ou quando as notificações estão desativadas.</p><button class="btn" id="task-notifications-test" disabled>Enviar aviso de teste</button><p role="status" id="task-notifications-status"></p>';
  heading.after(card);
  const toggle = card.querySelector('input');
  const test = card.querySelector('button');
  const status = card.querySelector('[role=status]');
  try {
    const data = await api('/api/notificacoes');
    toggle.checked = data.ativo;
    toggle.disabled = !data.disponivel;
    test.disabled = !data.disponivel || !data.ativo;
    if (data.sistema === 'macos') {
      const note = card.querySelector('.small');
      note.textContent += ' No macOS, os avisos são enviados pelo Editor de Scripts e aparecem com o título Ripagem Maker.';
    }
    if (!data.disponivel) status.textContent = 'Os avisos do sistema estão disponíveis no Mac e no Windows.';
  } catch (error) { status.textContent = error.message; return; }

  toggle.onchange = async () => {
    const enabled = toggle.checked;
    toggle.disabled = test.disabled = true;
    try {
      const data = await post('/api/notificacoes', {ativo: enabled});
      toggle.checked = data.ativo;
      status.textContent = data.ativo ? 'Avisos ativados neste computador.' : 'Avisos desativados neste computador.';
    } catch (error) {
      toggle.checked = !enabled;
      status.textContent = error.message;
    } finally {
      toggle.disabled = false;
      test.disabled = !toggle.checked;
    }
  };
  test.onclick = async () => {
    test.disabled = true;
    try {
      await post('/api/notificacoes/teste', {});
      status.textContent = 'Aviso solicitado. Confira a central de notificações do sistema.';
    } catch (error) { status.textContent = error.message; }
    finally { test.disabled = !toggle.checked; }
  };
};

// A prévia é uma etapa opcional sempre visível no fluxo; não há mais ajuste para ligá-la.
