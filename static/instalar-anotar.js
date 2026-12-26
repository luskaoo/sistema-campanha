// Orientação de instalação e localização após autenticação, sem forçar permissões.
(() => {
  "use strict";
  const dlg = document.getElementById("instalar");
  if (!dlg) return;
  const $=id=>document.getElementById(id);
  const texto=$("inst-txt"),principal=$("inst-ok"),titulo=$("inst-t"),anterior=$("inst-fechar"),
    app=$("inst-app"),loc=$("inst-localizacao"),locTexto=$("inst-loc-txt"),gps=$("inst-gps");
  const ua=navigator.userAgent||"";
  const ios=/iphone|ipad|ipod/i.test(ua)||(navigator.platform==="MacIntel"&&navigator.maxTouchPoints>1);
  const android=/android/i.test(ua);
  const incorporado=/FBAN|FBAV|Instagram|WhatsApp|Telegram|Snapchat|\bwv\b/i.test(ua);
  const movel=ios||android||navigator.userAgentData?.mobile===true;
  let evento=null,logado=false,mostrado=false,instaladoNestaEntrada=false,instalacaoVista=false;
  let timer=null,geoAtivo=false,geoEstado="desconhecido",geoPedido=false,geoEpoch=0,permissao=null;
  const standalone=matchMedia("(display-mode: standalone)");
  const instalado=()=>instaladoNestaEntrada||standalone.matches||navigator.standalone===true||
    matchMedia("(display-mode: fullscreen)").matches||matchMedia("(display-mode: minimal-ui)").matches;
  const precisaApp=()=>movel&&!instalado()&&!instalacaoVista;
  // The browser owns permission. Remember only that this device received the
  // onboarding, never a coordinate or an assertion that permission persists.
  const GEO_ORIENTADA="anotar-localizacao-orientada-v1";
  let geoOrientada=false;
  try{geoOrientada=localStorage.getItem(GEO_ORIENTADA)==="1";}catch{}
  function lembrarGeo(){geoOrientada=true;try{localStorage.setItem(GEO_ORIENTADA,"1");}catch{}}
  const precisaGeo=()=>movel&&geoAtivo&&!geoOrientada&&geoEstado!=="granted";
  const fechar=()=>{if(dlg.open)fecharAnimado(dlg);};
  const dispensar=()=>{if(dlg.open&&!loc.hidden)lembrarGeo();fechar();};
  const x=botaoFecharModal(dlg,dispensar);x.id="inst-fechar";anterior.remove();
  dlg.querySelector(".conf-corpo").prepend(topoModalX(titulo,x));
  const navegador=()=>ios?"Safari":"Chrome ou outro navegador externo";
  function pintar(){
    app.hidden=!precisaApp();loc.hidden=!precisaGeo();
    titulo.textContent=precisaApp()&&precisaGeo()?"Prepare o Anotar":precisaApp()?"Adicione à tela inicial":"Permitir localização";
    if(incorporado){
      texto.textContent="Estás no navegador de outro aplicativo. Abre o link no "+navegador()+" pelo menu do aplicativo e adiciona o Anotar à tela inicial.";
      principal.textContent="Entendi";
    }else if(ios){
      texto.textContent="No Safari, toca no menu da página ou em Compartilhar, depois em “Adicionar à Tela de Início”. Confirma em Adicionar.";
      principal.textContent="Entendi";
    }else if(evento){
      texto.textContent="Tenha o Anotar no celular, a um toque de distância.";
      principal.textContent="Adicionar à tela inicial";
    }else{
      texto.textContent="Abra o menu do navegador e escolha “Instalar app” ou “Adicionar à tela inicial”.";
      principal.textContent="Entendi";
    }
    if(!navigator.geolocation||!window.isSecureContext){
      locTexto.textContent="Este navegador não oferece acesso à localização. Abre no "+navegador()+" e permite a localização para usar o pin. Ainda podes digitar a rua.";
      gps.hidden=true;
    }else{
      gps.hidden=false;gps.disabled=geoPedido;
      gps.textContent=geoPedido?"Verificando…":geoEstado==="denied"||geoEstado==="erro"?"Tentar novamente":"Permitir localização";
      locTexto.textContent=geoEstado==="denied"?"A localização está bloqueada. Nas permissões do site ou nos ajustes do navegador, permite a localização e tenta novamente. Podes também digitar a rua."
        :geoEstado==="erro"?"Não foi possível obter a localização. Confere se o GPS está ativado e tenta novamente."
        :"Permite a localização para identificar a rua ao tocar no pin. Este teste de permissão não envia nem guarda tua localização.";
    }
    if(!precisaApp()&&!precisaGeo())fechar();
  }
  function bloqueado(){
    const foco=document.activeElement;
    return [...document.querySelectorAll("dialog[open]")].some(d=>d!==dlg)||
      (foco?.matches?.("input, textarea, [contenteditable=true]")&&foco.getClientRects().length>0);
  }

  // Safari pode não compartilhar o armazenamento local com o app adicionado à
  // tela inicial. Nunca induzimos essa troca se houver trabalho por recuperar.
  function trabalhoLocalPendente() {
    const parse = chave => {
      try { return JSON.parse(localStorage.getItem(chave) || "null"); }
      catch { return null; }
    };
    const itens = valor => Array.isArray(valor) && valor.length > 0;
    const fluxoPreenchido = f => !!f && [f.ruaFixa, f.ruaDigitada, f.numero]
      .some(v => typeof v === "string" && v.trim());
    try {
      if (itens(parse("fila"))) return true;
      for (let i = 0; i < localStorage.length; i++) {
        const chave = localStorage.key(i);
        if (!chave) continue;
        if (chave.startsWith("anotar-nc:") && chave.endsWith(":fila")) {
          if (itens(parse(chave))) return true;
        } else if (/^anotar-registro-v2:[^:]+:[^:]+$/.test(chave)) {
          if (itens(parse(chave))) return true;
        } else if (/^anotar-registro-v2:[^:]+:[^:]+:fluxo$/.test(chave)) {
          // Com rascunho vazio, o fluxo atual deve ter referência vazia.
          const f = parse(chave);
          const atual = parse(chave.slice(0, -":fluxo".length));
          const ref = Array.isArray(atual) && atual.length ? atual.at(-1)?.chave || "" : "";
          if (f && f.ref === ref && fluxoPreenchido(f)) return true;
        } else if (/^anotar-registro-v2:[^:]+:[^:]+:descartado$/.test(chave)) {
          const a = parse(chave);
          if (a?.contexto === chave.slice(0, -":descartado".length) &&
              Number.isFinite(a.expira) && a.expira > Date.now() &&
              (itens(a.itens) || fluxoPreenchido(a.fluxo))) return true;
        }
      }
      return false;
    } catch {
      // Se não conseguimos verificar o armazenamento, não arriscamos trocar de contexto.
      return true;
    }
  }

  function tentar(){
    clearTimeout(timer);timer=null;
    if(!movel||!logado||mostrado||(!precisaApp()&&!precisaGeo())||!navigator.onLine||document.visibilityState!=="visible")return;
    if(bloqueado()){agendar(900);return;}
    if(trabalhoLocalPendente()){mostrado=true;return;}
    pintar();
    if(!dlg.open&&(precisaApp()||precisaGeo())){dlg.showModal();mostrado=true;}
  }
  function agendar(delay=600){
    clearTimeout(timer);timer=null;
    if(movel&&logado&&!mostrado&&(precisaApp()||precisaGeo())&&document.visibilityState==="visible")timer=setTimeout(tentar,delay);
  }
  function checarPermissao(){
    const epoch=++geoEpoch;
    if(!geoAtivo||!navigator.permissions?.query)return;
    let consulta;try{consulta=navigator.permissions.query({name:"geolocation"});}catch{return;}
    Promise.resolve(consulta).then(p=>{
      if(!logado||geoEpoch!==epoch)return;
      if(permissao&&permissao!==p)permissao.onchange=null;
      permissao=p;geoEstado=p.state;
      if(geoEstado==="granted")lembrarGeo();
      p.onchange=()=>{if(logado&&geoEpoch===epoch){geoEstado=p.state;if(geoEstado==="granted")lembrarGeo();if(dlg.open)pintar();else agendar();}};
      if(dlg.open)pintar();else agendar();
    }).catch(()=>{});
  }
  window.anotarInstalacao={
    localizacaoConcedida(){lembrarGeo();geoEstado="granted";if(dlg.open)pintar();},
    atualizar(autenticado,localizar=false){
      const nova=!!autenticado,querGeo=localizar===true;
      if(!nova){logado=false;mostrado=false;instalacaoVista=false;geoAtivo=false;geoEpoch++;geoEstado="desconhecido";geoPedido=false;
        if(permissao)permissao.onchange=null;permissao=null;clearTimeout(timer);timer=null;fechar();return;}
      const primeira=!logado,alterou=querGeo!==geoAtivo;
      logado=true;geoAtivo=querGeo;
      if(primeira||alterou){geoEstado="desconhecido";checarPermissao();}
      if(primeira||!mostrado)agendar();
    }
  };
  if(movel&&!ios&&!incorporado)window.addEventListener("beforeinstallprompt",e=>{
    e.preventDefault();if(instalado())return;evento=e;if(dlg.open)pintar();else agendar();
  });
  window.addEventListener("appinstalled",()=>{instaladoNestaEntrada=true;evento=null;if(dlg.open)pintar();else agendar();});
  standalone.addEventListener?.("change",()=>{if(dlg.open)pintar();else agendar();});
  window.addEventListener("storage",()=>{if(dlg.open&&trabalhoLocalPendente())fechar();});
  window.addEventListener("online",()=>agendar());
  document.addEventListener("visibilitychange",()=>agendar());
  document.addEventListener("close",()=>agendar(),true);
  document.addEventListener("focusout",()=>agendar(),true);
  window.addEventListener("pageshow",e=>{if(e.persisted){if(!geoPedido)checarPermissao();agendar();}});
  dlg.addEventListener("cancel",e=>{e.preventDefault();dispensar();});
  dlg.addEventListener("click",e=>{if(e.target===dlg)dispensar();});
  principal.addEventListener("click",()=>{
    if(trabalhoLocalPendente()){fechar();return;}
    if(!ios&&!incorporado&&evento){
      const e=evento;evento=null;
      // The only call to prompt() happens within a user gesture.
      try{Promise.resolve(e.prompt()).catch(()=>{});}catch{}
    }
    instalacaoVista=true;pintar();
  });
  gps.addEventListener("click",()=>{
    if(!logado||!geoAtivo||geoPedido||!navigator.geolocation||!window.isSecureContext)return;
    const epoch=geoEpoch;geoPedido=true;pintar();
    const terminar=estado=>{if(!logado||epoch!==geoEpoch)return;geoPedido=false;geoEstado=estado;if(estado==="granted")lembrarGeo();if(dlg.open)pintar();};
    // Deliberate gesture only: the coordinates are discarded, with no API call or persistence.
    try{navigator.geolocation.getCurrentPosition(()=>terminar("granted"),e=>terminar(e.code===1?"denied":"erro"),{enableHighAccuracy:false,timeout:10000,maximumAge:0});}
    catch{terminar("erro");}
  });
})();
