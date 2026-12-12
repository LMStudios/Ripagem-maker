/* Otimização · trocar valores dos kits: mesmo fluxo da troca, partindo da VSL finalizada, com preços e kits em primeiro plano. */
(() => {
  const $=id=>document.getElementById(id);
  const drop=$('drop');if(!drop)return;
  let active=false, mode='0';
  window.RipagemOptimization={pending:()=>mode!=='0', mode:()=>mode, set:value=>{mode=value;}};
  const panel=$('pcard')?.closest('details');
  const panelTitle=panel?.querySelector('summary');
  const originalTitle=panelTitle?.textContent;
  const priceTitle=$('pcard')?.querySelector('h2');
  const priceHelp=$('pcard')?.querySelector('p');
  const originalPriceTitle=priceTitle?.textContent, originalPriceHelp=priceHelp?.textContent;
  const panelLocation=document.createComment('Preços e kits');
  panel?.before(panelLocation);
  const banner=document.createElement('p');banner.className='ux-stat';banner.id='optimize-banner';banner.hidden=true;
  document.querySelector('.wizard-nav')?.after(banner);
  function present(state){
    active=state.ativo;
    const half=active&&Number.isFinite(state.inicio_precos_ms);
    banner.hidden=!active;
    banner.textContent=half?`Otimização de preços · de ${fmt(state.inicio_precos_ms)} até o fim da VSL`
      :active?'Otimização de preços e kits':'';
    const help=document.querySelector('[data-w-panel="3"] > p.meta');
    if(help){
      help.dataset.original??=help.textContent;
      help.textContent=half?'Preencha os novos preços, gere as frases e confira os textos antes de aprovar.'
        :active?'Defina os preços e kits da oferta e confira as falas antes de aprovar.':help.dataset.original;
    }
    document.body.classList.toggle('optimization-only',active);
    document.body.classList.toggle('optimization-half',half);
    if(priceTitle)priceTitle.textContent=half?'Alterar preços':originalPriceTitle;
    if(priceHelp)priceHelp.textContent=half?'Preencha os preços que deseja mudar. Os campos vazios mantêm o valor original.':originalPriceHelp;
    if(panel&&panelTitle){
      panelTitle.textContent=half?'Preços da segunda metade':active?'Preços e kits da otimização':originalTitle;
      if(active){panel.open=true;$('wizard-slot-3')?.prepend(panel);}
      else if(panel.previousSibling!==panelLocation){panelLocation.after(panel);panel.open=false;}
    }
    document.dispatchEvent(new CustomEvent('optimization:state'));
    if(active&&$('pdetect')&&!$('pdet')?.textContent.trim())$('pdetect').click();
  }
  // Antes de mostrar o projeto, confirma o modo de otimização; sem confirmação, o projeto não é mostrado.
  let confirmed=null;
  RM.on('projeto:antes-de-mostrar',async s=>{
    confirmed=null;
    try{
      const response=await fetch('/fatiador/trocas/otimizacao',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({folder:s.folder})});
      const state=await response.json();if(!response.ok)throw Error(state.erro||'Não foi possível confirmar o modo de otimização.');
      confirmed=state;
      return state.ativo?{...s,frases:[],resumo_frases:'Somente preços e kits: informe os valores novos abaixo.'}:s;
    }catch(e){$('wizard-error').textContent=e.message;return null;}
  });
  RM.on('projeto:mostrado',async s=>{
    if(!confirmed)return;
    present(confirmed);
    if(confirmed.ativo&&folder===s.folder&&(!window.SwapUX?.plan||!window.SwapUX.plan.somente_valores))await window.loadSwapPlan?.();
  });
  const style=document.createElement('style');style.textContent='.optimization-only .practical-form,.optimization-only .product-form,.optimization-only #old-product-early,.optimization-only [data-filter="form"]{display:none!important}';document.head.append(style);
  // Com valores novos gerados, a lista única é refeita incluindo as frases de preço e kit.
  RM.on('precos:aplicados',async()=>{
    if(active&&typeof PR!=='undefined'&&window.loadSwapPlan&&!document.querySelector('#pres .err'))await window.loadSwapPlan(true);
  });
})();
