(() => {
  "use strict";
  const $m = id => document.getElementById(id);
  const feed = $m("mural-feed"), status = $m("mural-status"), publicar = $m("mural-publicar"), mais = $m("mural-mais");
  const viewer = $m("mural-viewer"), visual = $m("mural-viewer-midia"), share = $m("mural-compartilhar"), download = $m("mural-baixar");
  const painelReacoes=$m("mural-reacoes-detalhes"), filtrosReacoes=$m("mural-reacoes-filtros"), pessoasReacoes=$m("mural-reacoes-pessoas"), avisoReacoes=$m("mural-reacoes-aviso");
  let pedidoReacoes=0,reacoesDe=null;
  const painelVistas=$m("mural-visualizacoes"),pessoasVistas=$m("mural-visualizacoes-pessoas"),avisoVistas=$m("mural-visualizacoes-aviso");
  let pedidoVistas=0;
  const painelExcluir=$m("mural-excluir"), confirmarExcluir=$m("mural-excluir-confirmar"), avisoExcluir=$m("mural-excluir-aviso");
  let exclusao=null, excluindo=false;
  const painelLegenda=$m("mural-legenda-editar"), legendaTexto=$m("mural-legenda-texto"), legendaSalvar=$m("mural-legenda-salvar"), legendaStatus=$m("mural-legenda-status"), legendaNova=$m("mural-legenda-nova");
  let edicaoLegenda=null, salvandoLegenda=false;
  function abrirLegenda(p,botao){
    if(!painelLegenda||!p.pode_editar_legenda||p.oculto||somente||moderacao||salvandoLegenda)return;
    edicaoLegenda={p,botao,vez:geracao,anterior:p.legenda||""};
    legendaTexto.value=edicaoLegenda.anterior;legendaStatus.textContent="";painelLegenda.showModal();legendaTexto.focus();
  }
  painelLegenda?.addEventListener("close",()=>{const e=edicaoLegenda;edicaoLegenda=null;legendaStatus.textContent="";if(e?.botao.isConnected)e.botao.focus({preventScroll:true});});
  $m("mural-legenda-form")?.addEventListener("submit",async e=>{
    e.preventDefault();const ed=edicaoLegenda;if(!ed||salvandoLegenda||!ativo||ed.vez!==geracao)return;
    if(document.activeElement===legendaTexto)legendaTexto.blur();
    salvandoLegenda=true;legendaSalvar.disabled=legendaTexto.disabled=true;
    try{
      const r=await api("PUT",idUrl(ed.p)+"/legenda",{legenda:legendaTexto.value,anterior:ed.anterior});
      if(ativo&&ed.vez===geracao){ed.p.legenda=r.legenda||"";ed.p.atualizarLegenda?.();if(painelLegenda.open)painelLegenda.close();aviso("Legenda salva.");}
    }catch(err){if(edicaoLegenda===ed&&painelLegenda.open)aviso(err.message,legendaStatus);}
    finally{salvandoLegenda=false;legendaSalvar.disabled=legendaTexto.disabled=false;}
  });
  function abrirExclusao(p,card){
    if(!p.pode_excluir||p.oculto||excluindo)return;
    exclusao={p,card,vez:geracao};
    const objeto=quantidade(p)>1?"este carrossel com "+quantidade(p)+" fotos":p.tipo==="video"?"este vídeo":p.tipo==="figurinha"?"esta figurinha":"esta foto";
    $m("mural-excluir-texto").textContent=p.estado==="falhou"
      ?"Remover este envio que não foi concluído? Não há foto ou vídeo salvo."
      :"Excluir "+objeto+" do Mural? O Master poderá restaurar a publicação.";
    aviso("",avisoExcluir);painelExcluir.showModal();
  }
  painelExcluir.addEventListener("close",()=>{exclusao=null;aviso("",avisoExcluir);});
  confirmarExcluir.addEventListener("click",async()=>{
    const e=exclusao;if(!e||excluindo)return;
    excluindo=true;confirmarExcluir.disabled=true;
    try{
      await api("POST",idUrl(e.p)+"/excluir",{confirmar:true});
      if(ativo&&e.vez===geracao){
        if(painelExcluir.open)painelExcluir.close();
        e.card.remove();
        sessao(true); // invalida uma leitura do feed que ainda esteja em andamento
        const vez=geracao;
        await carregar(true);
        if(ativo&&vez===geracao)aviso("Publicação excluída do Mural.");
      }
    }catch(err){if(exclusao===e&&painelExcluir.open)aviso(err.message,avisoExcluir);}
    finally{excluindo=false;confirmarExcluir.disabled=false;}
  });
  function fecharVistas(){
    pedidoVistas++;
    pessoasVistas.replaceChildren();aviso("",avisoVistas);
    if(painelVistas.open)painelVistas.close();
  }
  const envio = $m("mural-envio"), conversa = $m("mural-conversa"), arquivo = $m("mural-arquivo");
  const BASE = "/api/mural", MB = 1024 * 1024, MAX_FOTOS=5, LIMITE_INLINE=10;
  const progressoEnvio=$m("mural-envio-progresso"), barraEnvio=$m("mural-envio-barra"), percentualEnvio=$m("mural-envio-percentual");
  const fecharEnvio=envio.querySelector("[data-mural-fechar]");
  let envioAcompanhado=null;
  function progresso(valor){
    if(!progressoEnvio||!barraEnvio||!percentualEnvio)return;
    progressoEnvio.hidden=false;
    if(valor===null){barraEnvio.removeAttribute("value");percentualEnvio.textContent="";return;}
    const pct=Math.max(0,Math.min(100,Math.floor(valor)));
    barraEnvio.value=pct;percentualEnvio.textContent=pct+"%";
  }
  function limparProgresso(){
    if(progressoEnvio)progressoEnvio.hidden=true;
    if(barraEnvio)barraEnvio.value=0;
    if(percentualEnvio)percentualEnvio.textContent="0%";
  }
  // XHR conserva o POST bruto e informa bytes enviados pelo navegador.
  function postarComProgresso(dados,headers,signal,onProgress,onSent){
    return new Promise((resolve,reject)=>{
      const xhr=new XMLHttpRequest(), abortar=()=>xhr.abort(), terminar=()=>signal.removeEventListener("abort",abortar);
      xhr.open("POST",BASE);
      for(const [k,v] of Object.entries(headers))xhr.setRequestHeader(k,v);
      xhr.upload.addEventListener("progress",e=>onProgress(e.lengthComputable&&e.total>0?100*e.loaded/e.total:null));
      xhr.upload.addEventListener("load",onSent);
      xhr.addEventListener("load",()=>{terminar();let json={};try{json=JSON.parse(xhr.responseText)||{};}catch{}resolve({status:xhr.status,ok:xhr.status>=200&&xhr.status<300,json});});
      xhr.addEventListener("error",()=>{terminar();reject(Error("Não foi possível confirmar o envio. Confere o Mural antes de tentar de novo."));});
      xhr.addEventListener("abort",()=>{terminar();reject(new DOMException("Envio interrompido","AbortError"));});
      if(signal.aborted){reject(new DOMException("Envio interrompido","AbortError"));return;}
      signal.addEventListener("abort",abortar,{once:true});xhr.send(dados);
    });
  }
  const novasReacoes = {coracao:["❤️","Coração"], palmas:["👏","Palmas"], alegria:["😄","Sorriso"],
    maos:["🙌","Mãos pra cima"], oracao:["🙏","Oração"], joinha:["👍","Joinha"]};
  const reacoes = {...novasReacoes, estrela:["🌟","Estrela"], abraco:["🤗","Abraço"]};
  const fdata = new Intl.DateTimeFormat("pt-BR", {day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit",timeZone:"America/Sao_Paulo"});
  const fmt = timestamp => Number.isFinite(Number(timestamp)) && Number(timestamp) > 0 ? fdata.format(Number(timestamp) * 1000) : "";
  let congregacao = null, podeModerar = false, ativo = false, moderacao = false, somente = true, video = false, cursor = null, geracao = 0, carregando = false, timer;
  let atual = null, fotoAtual=1, abrirDe = null, prepara = null, midiaArquivo = null, fotoObjeto = null, comentando = null, comentarDe = null, enviando = false;
  const el = (tag, texto, cls) => {const n=document.createElement(tag); if(texto!=null)n.textContent=texto; if(cls)n.className=cls; return n;};
  const btn = (txt, click, cls="ghost") => {const b=el("button",txt,cls);b.type="button";b.addEventListener("click",click);return b;};
  const icones = {
    coracao:'<path d="M20.8 4.9a5.5 5.5 0 0 0-7.8 0l-1 1-1-1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.3a5.5 5.5 0 0 0 0-7.8Z"/>',
    comentario:'<path d="M21 11.5a8.8 8.8 0 0 1-9 8.5 9.9 9.9 0 0 1-3.3-.6L3 21l1.6-4.6A8.1 8.1 0 0 1 3 11.5 8.8 8.8 0 0 1 12 3a8.8 8.8 0 0 1 9 8.5Z"/>',
    enviar:'<path d="m22 2-7 20-4-9-9-4 20-7ZM22 2 11 13"/>',
    compartilhar:'<path d="M12 15V3m-5 5 5-5 5 5M5 12v8a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-8"/>',
    baixar:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4"/>',
    olho:'<path d="M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6S2 12 2 12Z"/><circle cx="12" cy="12" r="2.5"/>',
    publicar:'<rect x="3" y="3" width="18" height="18" rx="4"/><path d="M12 7v10m-5-5h10"/>',
    moderar:'<path d="M12 22s7-3 7-9V6l-7-3-7 3v7c0 6 7 9 7 9Z"/><path d="m9 12 2 2 4-4"/>',
    voltar:'<path d="m12 19-7-7 7-7m-7 7h15"/>',
    editar:'<path d="m15 5 4 4M4 20l4-1 12-12-4-4L4 15l-1 5Z"/>',
    lixeira:'<path d="M3 6h18M8 6V3h8v3m3 0-1 15H6L5 6m5 4v7m4-7v7"/>',
    mais:'<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    expandir:'<path d="m6 9 6 6 6-6"/>',
  };
  function icone(nome){
    const n=document.createElementNS("http://www.w3.org/2000/svg","svg");
    for(const [k,v] of Object.entries({viewBox:"0 0 24 24",fill:"none",stroke:"currentColor","stroke-width":"1.8","stroke-linecap":"round","stroke-linejoin":"round","aria-hidden":"true"}))n.setAttribute(k,v);
    n.innerHTML=icones[nome];
    return n;
  }
  function iconeContador(b,n,rotulo){
    b.querySelector("[data-mural-numero]").textContent=String(Number(n||0));
    b.setAttribute("aria-label",rotulo);b.title=rotulo;
  }
  function acaoIcone(nome,click){
    const b=btn(null,click,"mural-icone");
    const q=el("span");q.dataset.muralNumero="";q.setAttribute("aria-hidden","true");
    b.append(icone(nome),q);return b;
  }
  // A short press toggles the current reaction; a hold reveals the same six choices.
  let menuReacao=null;
  function controlarMenuReacao(b,menu,abrir){
    if(abrir){if(menuReacao&&menuReacao.menu!==menu)menuReacao.fechar();menuReacao={b,menu,fechar:()=>controlarMenuReacao(b,menu,false)};}
    else if(menuReacao?.menu===menu)menuReacao=null;
    menu.hidden=!abrir;b.setAttribute("aria-expanded",String(abrir));
  }
  document.addEventListener("pointerdown",e=>{const m=menuReacao;if(m&&!m.b.contains(e.target)&&!m.menu.contains(e.target))m.fechar();},true);
  document.addEventListener("keydown",e=>{if(e.key==="Escape"&&menuReacao){const m=menuReacao;m.fechar();m.b.focus({preventScroll:true});e.preventDefault();e.stopPropagation();}},true);
  function toqueReacao(b,menu,escolha,curtir){
    let timer=null,press=null,suprimir=false;
    const cancelar=()=>{clearTimeout(timer);timer=null;press=null;};
    const abrir=()=>{if(b.disabled||!b.isConnected)return;suprimir=true;escolha(true);};
    b.classList.add("mural-toque-reacao");
    b.setAttribute("aria-keyshortcuts","Shift+F10 ArrowDown");
    b.addEventListener("pointerdown",e=>{
      if(!e.isPrimary||e.button!==0||b.disabled)return;
      cancelar();suprimir=false;press={id:e.pointerId,x:e.clientX,y:e.clientY};
      timer=setTimeout(()=>{timer=null;if(press)abrir();},450);
    });
    b.addEventListener("pointermove",e=>{if(press?.id===e.pointerId&&Math.hypot(e.clientX-press.x,e.clientY-press.y)>12){if(timer)suprimir=true;cancelar();}});
    b.addEventListener("pointerup",cancelar);b.addEventListener("pointercancel",()=>{suprimir=true;cancelar();});
    b.addEventListener("pointerleave",e=>{if(e.pointerType==="mouse"&&press){suprimir=true;cancelar();}});
    b.addEventListener("contextmenu",e=>{e.preventDefault();cancelar();abrir();});
    b.addEventListener("keydown",e=>{if(e.key==="ArrowDown"||(e.shiftKey&&e.key==="F10")){e.preventDefault();escolha(true);menu.querySelector("button")?.focus();}});
    b.addEventListener("click",e=>{
      if(suprimir&&e.detail!==0){suprimir=false;e.preventDefault();return;}
      suprimir=false;if(b.disabled)return;
      if(!menu.hidden){escolha(false);return;}
      curtir();
    });
  }
  const viewerReagir=$m("mural-viewer-reagir"), viewerComentar=$m("mural-viewer-comentar"), viewerReacoes=$m("mural-viewer-reacoes");
  for(const [b,icon] of [[share,"compartilhar"],[download,"baixar"]]){
    b.replaceChildren(icone(icon));b.title=b.getAttribute("aria-label");
  }
  function atualizarViewer(p){
    if(!viewer.open||atual!==p)return;
    viewerReagir.disabled=!!(p.oculto||somente||moderacao);
    viewerReagir.classList.toggle("mural-curtiu",!!p.reacao);
    viewerReagir.dataset.reacao=p.reacao||"";viewerReagir.setAttribute("aria-pressed",String(!!p.reacao));
    viewerReagir.replaceChildren(icone("coracao"),el("span",String(Number(p.curtidas||0))));
    viewerReagir.setAttribute("aria-label","Curtir · "+contar(p.curtidas,"reação","reações"));
    viewerComentar.replaceChildren(icone("comentario"),el("span",String(Number(p.comentarios||0))));
    viewerComentar.setAttribute("aria-label",(somente||moderacao||p.oculto?"Abrir comentários":"Comentar")+" · "+contar(p.comentarios,"comentário","comentários"));
    viewerReagir.title=viewerReagir.getAttribute("aria-label")+" · Segura para escolher outra reação";viewerComentar.title=viewerComentar.getAttribute("aria-label");
    for(const b of viewerReacoes.querySelectorAll("[data-reacao]"))b.setAttribute("aria-pressed",String(b.dataset.reacao===p.reacao));
    const antiga=viewerReacoes.querySelector(".mural-retirar-antiga");
    if(antiga)antiga.hidden=!p.reacao||!!novasReacoes[p.reacao];
  }
  function escolhaViewer(abrir){
    controlarMenuReacao(viewerReagir,viewerReacoes,abrir);
  }
  function prepararReacoesViewer(p){
    viewerReacoes.replaceChildren();escolhaViewer(false);
    const criar=(key,emoji,nome)=>{
      const b=btn(null,()=>acaoSeguro(b,async()=>{
        if(atual!==p||!viewer.open||p.oculto||somente||moderacao)return;
        await p.aplicarReacao?.(key);
        if(atual!==p||!viewer.open)return;
        atualizarViewer(p);escolhaViewer(false);viewerReagir.focus({preventScroll:true});
      },$m("mural-viewer-status")),key?"":"mural-retirar-antiga");
      if(key){b.dataset.reacao=key;b.setAttribute("aria-label",nome);b.title=nome;b.append(el("span",emoji));}
      else b.textContent=nome;
      viewerReacoes.append(b);
    };
    for(const [key,[emoji,nome]] of Object.entries(novasReacoes))criar(key,emoji,nome);
    criar(null,"","Remover reação");
    atualizarViewer(p);
  }
  toqueReacao(viewerReagir,viewerReacoes,escolhaViewer,()=>{
    const p=atual;if(!p)return;
    acaoSeguro(viewerReagir,async()=>{await p.aplicarReacao?.(p.reacao?null:"coracao");},$m("mural-viewer-status"));
  });
  viewerComentar.addEventListener("click",()=>{if(atual){escolhaViewer(false);abrirComentarios(atual,viewerComentar);}});
  const modo = () => moderacao ? "?modo=moderacao" : "";
  const idUrl = p => BASE + "/" + Number(p.id);
  async function api(method, url, body) {
    const r = await chamar(method, url, body);
    if (!r.ok) throw Error(r.erro || "Sem conexão. Tenta de novo.");
    return r;
  }
  function urlMidia(p, mini=false, baixar=false, foto=1) {
    try {
      const u = new URL(mini ? p.miniatura : p.midia, location.origin);
      if (u.origin !== location.origin || !u.pathname.startsWith(idUrl(p) + "/")) return "";
      if (moderacao) u.searchParams.set("modo","moderacao");
      if (baixar) u.searchParams.set("baixar","1");
      if(foto>1)u.searchParams.set("foto",String(foto));
      return u.pathname + u.search;
    } catch { return ""; }
  }
  function contar(n, singular, plural) {return Number(n || 0) + " " + (Number(n) === 1 ? singular : plural);}
  function aviso(msg, alvo=status){alvo.textContent=msg;}
  function acaoSeguro(b, acao, alvo=status) {
    if(b.disabled)return;
    b.disabled=true;
    Promise.resolve().then(acao).catch(e=>aviso(e.message,alvo)).finally(()=>b.disabled=false);
  }
  function quantidade(p){return Math.min(MAX_FOTOS,Math.max(1,Math.trunc(Number(p.fotos)||1)));}
  // Lazy nativo sem dimensões na imagem considera muitos cards próximos da tela.
  // Observa o espaço real de cada card, inclusive o recorte horizontal do álbum.
  const iniciarMidia = new WeakMap();
  const observadorMidia = typeof IntersectionObserver==="function" ? new IntersectionObserver(entradas=>{
    for(const e of entradas)if(e.isIntersecting&&e.intersectionRatio>0){
      observadorMidia.unobserve(e.target);const iniciar=iniciarMidia.get(e.target);
      iniciarMidia.delete(e.target);if(e.target.isConnected)iniciar?.();
    }
  },{threshold:.01}) : null;
  // Count an impression when loaded media is visibly on screen for a full second.
  // The server keeps one record per user/post; repeat scroll or open cannot inflate it.
  const vistos=new Map(),emTela=new Map();
  function registrarVisualizacao(p){
    if(!ativo||moderacao||p.oculto||vistos.has(p.id))return;
    const vez=geracao;vistos.set(p.id,true);
    api("POST",idUrl(p)+"/visualizar",{}).then(r=>{if(vez===geracao){p.visualizacoes=r.visualizacoes;p.atualizarContadores?.();}})
      .catch(()=>{if(vez===geracao)vistos.delete(p.id);});
  }
  const podeContar=(b,o)=>ativo&&!moderacao&&!document.hidden&&!document.querySelector("dialog[open]")&&o.visivel&&b.isConnected&&!!b.querySelector("img")?.complete&&b.querySelector("img")?.naturalWidth>0;
  function agendarVista(b){
    const o=emTela.get(b);if(!o||vistos.has(o.p.id)||o.timer||!podeContar(b,o))return;
    o.timer=setTimeout(()=>{o.timer=null;if(podeContar(b,o))registrarVisualizacao(o.p);},1000);
  }
  const observadorVistas=typeof IntersectionObserver==="function"?new IntersectionObserver(entradas=>{
    for(const e of entradas){const o=emTela.get(e.target);if(!o)continue;o.visivel=e.isIntersecting&&e.intersectionRatio>=.35;
      if(o.visivel)agendarVista(e.target);else{clearTimeout(o.timer);o.timer=null;}}
  },{threshold:[0,.35]}) : null;
  function limparObservadorVistas(reset=false){observadorVistas?.disconnect();for(const o of emTela.values())clearTimeout(o.timer);emTela.clear();if(reset)vistos.clear();}
  document.addEventListener("visibilitychange",()=>{for(const [b,o] of emTela){clearTimeout(o.timer);o.timer=null;if(!document.hidden)agendarVista(b);}});
  document.addEventListener("close",()=>{for(const b of emTela.keys())agendarVista(b);},true);
  function miniatura(p,foto,rotulo){
    const pre=btn(null,()=>abrirMidia(p,pre,foto),"mural-preview");
    pre.setAttribute("aria-label",rotulo);
    if(observadorVistas&&!moderacao&&!p.oculto){emTela.set(pre,{p,visivel:false,timer:null});observadorVistas.observe(pre);}
    const pequena=urlMidia(p,true,false,foto), grande=urlMidia(p,false,false,foto);
    const pixels=Math.min(innerWidth,34*16)*Math.max(1,devicePixelRatio||1);
    const alta=p.tipo==="foto"&&pixels>480&&pequena&&grande&&grande!==pequena;
    const src=pequena||grande;
    if(src){
      pre.classList.add("mural-preparando-foto");
      const img=el("img");img.alt="";img.decoding="async";
      const visivel=()=>{if(pre.isConnected)pre.classList.remove("mural-preparando-foto");};
      const promover=()=>{
        if(!alta||!pre.isConnected)return;
        const n=el("img");n.alt="";n.decoding="async";
        n.addEventListener("load",()=>{if(pre.isConnected){img.replaceWith(n);visivel();agendarVista(pre);}},{once:true});
        n.src=grande;
      };
      img.addEventListener("load",()=>{visivel();promover();agendarVista(pre);},{once:true});
      img.addEventListener("error",()=>{visivel();promover();},{once:true});
      const iniciar=()=>{img.src=src;pre.prepend(img);};
      if(observadorMidia){iniciarMidia.set(pre,iniciar);observadorMidia.observe(pre);}
      else {img.loading="lazy";iniciar();}
    }
    if(p.tipo==="video")pre.append(el("span","▶ Vídeo","mural-play"));
    else if(!src)pre.textContent="Abrir foto";
    if(!urlMidia(p,false,false,foto))pre.disabled=true;
    return pre;
  }
  function carrossel(p){
    const total=quantidade(p);
    if(total===1)return miniatura(p,1,p.tipo==="video"?"Abrir vídeo":p.tipo==="figurinha"?"Abrir figurinha":"Abrir foto");
    const n=el("div",null,"mural-album"), faixa=el("div",null,"mural-album-faixa"),
      controle=el("div",null,"mural-album-controle"), pos=el("span");
    pos.setAttribute("aria-live","polite");
    faixa.setAttribute("role","group");faixa.setAttribute("aria-label","Carrossel de fotos");
    let indice=0;
    function mostrar(){
      pos.textContent=(indice+1)+" / "+total;
      pos.setAttribute("aria-label","Foto "+(indice+1)+" de "+total);
      anterior.disabled=indice===0;proxima.disabled=indice===total-1;
    }
    function mover(d){
      const alvo=Math.max(0,Math.min(total-1,indice+d));
      faixa.scrollTo({left:alvo*faixa.clientWidth,behavior:"instant"});
    }
    const anterior=btn("‹",()=>mover(-1),"mural-icone"), proxima=btn("›",()=>mover(1),"mural-icone");
    anterior.setAttribute("aria-label","Foto anterior no carrossel");proxima.setAttribute("aria-label","Próxima foto no carrossel");
    for(let i=1;i<=total;i++)faixa.append(miniatura(p,i,"Abrir foto "+i+" de "+total));
    faixa.addEventListener("scroll",()=>{
      const nova=Math.max(0,Math.min(total-1,Math.round(faixa.scrollLeft/Math.max(1,faixa.clientWidth))));
      if(nova!==indice){indice=nova;mostrar();}
    },{passive:true});
    controle.append(anterior,pos,proxima);n.append(faixa,controle);mostrar();return n;
  }
  function cartao(p) {
    const n=el("article",null,"mural-card"), cab=el("header");
    const autor=p.autor||"Participante", nome=el("div",null,"mural-autor"), marca=el("span",
      autor.trim().split(/\s+/).filter(Boolean).slice(0,2).map(x=>Array.from(x)[0]).join("").toLocaleUpperCase("pt-BR"),"mural-avatar");
    marca.setAttribute("aria-hidden","true");
    nome.append(el("strong",autor),el("time",fmt(p.criado)));
    cab.append(marca,nome);
    let editarLegenda=null;
    if(painelLegenda&&p.pode_editar_legenda&&!somente&&!moderacao&&!p.oculto){
      editarLegenda=btn(null,()=>abrirLegenda(p,editarLegenda),"mural-icone mural-editar-legenda");
      editarLegenda.setAttribute("aria-haspopup","dialog");editarLegenda.append(icone("editar"));cab.append(editarLegenda);
    }
    if(p.pode_excluir && !moderacao && !p.oculto){
      const excluir=btn(null,()=>abrirExclusao(p,n),"mural-icone mural-lixeira");
      excluir.setAttribute("aria-label","Excluir publicação");excluir.title="Excluir publicação";
      excluir.setAttribute("aria-haspopup","dialog");excluir.append(icone("lixeira"));cab.append(excluir);
    }
    n.append(cab);
    if (moderacao && (p.oculto || p.denuncias)) {
      const flag=el("p",[p.oculto ? "Publicação ocultada" : "",p.denuncias ? contar(p.denuncias,"denúncia","denúncias") : ""].filter(Boolean).join(" · "));
      flag.dataset.muralOculto="";n.append(flag);
    }
    if (p.estado!=="pronto") {
      n.append(el("p",p.estado==="falhou" ? (p.erro || "Não consegui processar. Tenta com outro arquivo.") : "Preparando a mídia…"));
    } else {
      n.append(carrossel(p));
      const legenda=el("p",null,"mural-legenda");
      p.atualizarLegenda=()=>{
        legenda.textContent=p.legenda||"";legenda.hidden=!p.legenda;
        if(editarLegenda){const rotulo=p.legenda?"Editar legenda":"Adicionar legenda";editarLegenda.title=rotulo;editarLegenda.setAttribute("aria-label",rotulo);}
      };
      p.atualizarLegenda();n.append(legenda);
      const a=el("div",null,"mural-acoes mural-acoes-feed");
      const stickers=el("div",null,"mural-reacoes mural-reacoes-flutuante");
      stickers.hidden=true;
      let reagir=null;
      function escolha(abrir){
        controlarMenuReacao(reagir,stickers,abrir);
      }
      if(!p.oculto && !somente){
        let reagindo=false;
        p.aplicarReacao=async key=>{
          if(reagindo)return;
          reagindo=true;
          try{
            const r=await api("POST",idUrl(p)+"/reacao",{reacao:p.reacao===key?null:key});
            p.reacao=r.reacao;p.curtidas=r.curtidas;p.reacoes=r.reacoes;
            fecharReacoesInline();p.atualizarContadores();
          }finally{reagindo=false;}
        };
        reagir=acaoIcone("coracao",()=>{});
        toqueReacao(reagir,stickers,escolha,()=>acaoSeguro(reagir,async()=>{
          await p.aplicarReacao(p.reacao?null:"coracao");
          reagir.classList.remove("mural-anima");void reagir.offsetWidth;reagir.classList.add("mural-anima");
        }));
        reagir.setAttribute("aria-expanded","false");
        stickers.id="mural-reacoes-"+Number(p.id);
        reagir.setAttribute("aria-controls",stickers.id);
        stickers.setAttribute("role","group");stickers.setAttribute("aria-label","Escolhe uma reação");
        for(const [key,[emoji,nome]] of Object.entries(novasReacoes)){
          const b=btn(null,()=>acaoSeguro(b,async()=>{
            await p.aplicarReacao(key);
            for(const item of stickers.children)item.setAttribute("aria-pressed",String(item.dataset.reacao===p.reacao));
            escolha(false);reagir.focus({preventScroll:true});
            reagir.classList.remove("mural-anima");void reagir.offsetWidth;reagir.classList.add("mural-anima");
          }),"");
          b.dataset.reacao=key;b.setAttribute("aria-label",nome);b.title=nome;b.setAttribute("aria-pressed",String(p.reacao===key));
          const icon=el("span",emoji);icon.setAttribute("aria-hidden","true");b.append(icon);stickers.append(b);
        }
        const limparAntiga=btn("Remover reação",()=>acaoSeguro(limparAntiga,async()=>{
          await p.aplicarReacao(null);
          escolha(false);reagir.focus({preventScroll:true});
        }),"mural-retirar-antiga");
        limparAntiga.hidden=!p.reacao||!!novasReacoes[p.reacao];
        stickers.append(limparAntiga);
        p.esconderReacaoAntiga=()=>{limparAntiga.hidden=!p.reacao||!!novasReacoes[p.reacao];};
        stickers.addEventListener("keydown",e=>{if(e.key==="Escape"){escolha(false);reagir.focus();}});
      }else{
        reagir=acaoIcone("coracao",()=>{});reagir.disabled=true;
      }
      const comentario=btn(null,()=>abrirComentarios(p,comentario),"mural-icone");
      const rotuloComentario=somente||moderacao?"Abrir comentários":"Escrever comentário";
      comentario.setAttribute("aria-label",rotuloComentario);comentario.title=rotuloComentario;
      comentario.append(icone("comentario"));
      const inline=el("section",null,"mural-comentarios-inline");
      inline.id="mural-conversa-"+Number(p.id);inline.hidden=true;
      inline.setAttribute("aria-label","Comentários da publicação");
      const expandir=acaoIcone("expandir",()=>{
        const abrir=inline.hidden;inline.hidden=!abrir;atualizarRotulo();
        if(abrir)carregarInline();
      });
      expandir.classList.add("mural-expandir");
      expandir.setAttribute("aria-controls",inline.id);
      function atualizarRotulo(){
        const total=contar(p.comentarios,"comentário","comentários");
        expandir.setAttribute("aria-expanded",String(!inline.hidden));
        iconeContador(expandir,p.comentarios,(inline.hidden?"Mostrar ":"Recolher ")+total);
      }
      function mostrarInline(lista,abrirModal=true){
        if(inline.hidden||!inline.isConnected)return;
        if(lista.length>LIMITE_INLINE){
          inline.hidden=true;atualizarRotulo();
          if(abrirModal&&!conversa.open)abrirComentarios(p,expandir,{comentarios:lista,total:lista.length});
          return;
        }
        inline.replaceChildren(...(lista.length?lista.map(c=>{
          const linha=el("p");linha.append(el("strong",c.autor||"Participante"),document.createTextNode(" "+(c.texto||"")));return linha;
        }):[el("p","Ainda não há comentários.")]));
      }
      let leitura=0;
      async function carregarInline(){
        const vez=++leitura;
        inline.replaceChildren(el("p","Carregando comentários…"));
        try{
          const r=await api("GET",idUrl(p)+"/comentarios"+modo());
          if(vez!==leitura||inline.hidden||!inline.isConnected)return;
          const lista=Array.isArray(r.comentarios)?r.comentarios:[];
          if(!moderacao)p.atualizarComentarios(lista.length,lista);
          else mostrarInline(lista);
        }catch(e){
          if(vez===leitura&&!inline.hidden&&inline.isConnected)inline.replaceChildren(el("p",e.message));
        }
      }
      p.atualizarComentarios=(total,lista,abrirModal=true)=>{
        p.comentarios=total;atualizarRotulo();
        if(lista)mostrarInline(lista,abrirModal);
        atualizarViewer(p);
      };
      atualizarRotulo();
      const enviar=acaoIcone("enviar",()=>{abrirMidia(p,enviar);if(viewer.open&&!share.disabled)share.focus();});
      enviar.disabled=!urlMidia(p);
      const vistas=podeModerar
        ? btn(null,()=>abrirVistas(p),"mural-icone mural-vistas")
        : el("span",null,"mural-vistas");
      if(podeModerar){
        vistas.setAttribute("aria-haspopup","dialog");
        vistas.setAttribute("aria-controls",painelVistas.id);
      }
      const reacoesInline=el("ul",null,"mural-reacoes-inline");
      reacoesInline.id="mural-lista-reacoes-"+Number(p.id);reacoesInline.hidden=true;
      reacoesInline.setAttribute("aria-label","Reações da publicação");
      let leituraReacoes=0;
      function fecharReacoesInline(){
        ++leituraReacoes;reacoesInline.hidden=true;
      }
      const resumo=btn(null,async()=>{
        const vez=++leituraReacoes;
        reacoesInline.hidden=!reacoesInline.hidden;
        atualizarResumo();
        if(reacoesInline.hidden)return;
        reacoesInline.replaceChildren(el("li","Carregando reações…"));
        try{
          const lista=await buscarReacoes(p);
          if(vez!==leituraReacoes||reacoesInline.hidden||!reacoesInline.isConnected)return;
          if(lista.length>LIMITE_INLINE){
            reacoesInline.hidden=true;atualizarResumo();abrirReacoes(p,resumo,lista);
          }else{
            reacoesInline.replaceChildren(...(lista.length?lista.map(linhaReacao):[el("li","Ainda não há reações.")]));
          }
        }catch(e){
          if(vez===leituraReacoes&&!reacoesInline.hidden&&reacoesInline.isConnected)reacoesInline.replaceChildren(el("li",e.message));
        }
      },"mural-icone mural-expandir mural-resumo-reacoes");
      resumo.setAttribute("aria-controls",reacoesInline.id);
      function atualizarResumo(){
        const total=contar(p.curtidas,"reação","reações");
        resumo.setAttribute("aria-label",(reacoesInline.hidden?"Mostrar ":"Recolher ")+total);
        resumo.title=resumo.getAttribute("aria-label");
        resumo.setAttribute("aria-expanded",String(!reacoesInline.hidden));
      }
      p.atualizarContadores=()=>{
        reagir.setAttribute("aria-label",p.oculto||somente?"Reações":"Reagir");
        reagir.title=p.oculto||somente?"Reações":"Toca para curtir ou remover. Segura para escolher outra reação.";
        reagir.classList.toggle("mural-curtiu",!!p.reacao);
        reagir.dataset.reacao=p.reacao||"";reagir.setAttribute("aria-pressed",String(!!p.reacao));
        p.esconderReacaoAntiga?.();
        for(const item of stickers.querySelectorAll("[data-reacao]"))item.setAttribute("aria-pressed",String(item.dataset.reacao===p.reacao));
        atualizarViewer(p);
        const chaves=Object.keys(reacoes).filter(k=>Number(p.reacoes?.[k])>0);
        resumo.hidden=!chaves.length;
        atualizarResumo();
        const icones=el("span",null,"mural-resumo-icones");
        icones.setAttribute("aria-hidden","true");
        for(const k of chaves.slice(0,3))icones.append(el("span",reacoes[k][0]));
        resumo.replaceChildren(icones,el("span",String(Number(p.curtidas||0))),icone("expandir"));
        iconeContador(enviar,p.compartilhamentos,"Compartilhar · "+contar(p.compartilhamentos,"compartilhamento","compartilhamentos"));
        const texto=contar(p.visualizacoes,"visualização","visualizações");
        const num=el("span",String(Number(p.visualizacoes||0)));num.setAttribute("aria-hidden","true");
        vistas.title=podeModerar?texto+" · Ver quem visualizou":texto;
        vistas.replaceChildren(icone("olho"),num);
        if(podeModerar)vistas.setAttribute("aria-label",vistas.title);
        else vistas.append(el("span",texto,"mural-sr"));
      };
      const grupoReacoes=el("div",null,"mural-grupo-acoes mural-grupo-reacoes");
      grupoReacoes.append(reagir,resumo,stickers);
      const grupoComentarios=el("div",null,"mural-grupo-acoes mural-grupo-comentarios");
      grupoComentarios.append(comentario,expandir);
      p.atualizarContadores();a.append(grupoReacoes,grupoComentarios,enviar,vistas);
      n.append(a,reacoesInline,inline);
    }
    if(moderacao && p.estado==="pronto"){
      const op=el("div",null,"mural-acoes");
      const alterar=btn(p.oculto?"Restaurar publicação":"Ocultar publicação",()=>acaoSeguro(alterar,async()=>{
        await api("POST",idUrl(p)+"/moderacao",{oculto:!p.oculto,limpar_denuncias:true});await carregar(true);
      }));op.append(alterar);
      if(p.denuncias && !p.oculto){
        const resolver=btn("Manter publicação",()=>acaoSeguro(resolver,async()=>{
          await api("POST",idUrl(p)+"/moderacao",{oculto:false,limpar_denuncias:true});await carregar(true);
        }));op.append(resolver);
      }
      n.append(op);
    }
    return n;
  }
  let assinaturaFeed="";
  async function carregar(reiniciar,consultando=false) {
    if(!ativo||carregando)return;
    const vez=geracao;carregando=true;mais.disabled=true;
    const query=new URLSearchParams();
    if(moderacao)query.set("modo","moderacao");
    if(!reiniciar && cursor!=null)query.set("antes",String(cursor));
    try{
      const r=await api("GET",BASE+"?"+query.toString());
      if(!ativo||vez!==geracao)return;
      somente=!!r.somente_leitura;video=!!r.video;
      arquivo.accept=video?"image/*,video/*,.heic,.heif":"image/*,.heic,.heif";
      publicar.hidden=somente||moderacao;
      $m("mural-arquivo-aviso").hidden=!somente;
      const posts=Array.isArray(r.posts)?r.posts:[];
      const assinatura=JSON.stringify(posts);
      // Durante o processamento, evita reconstruir o feed e baixar novamente fotos
      // que já foram vistas só porque o timer conferiu o status do envio.
      if(consultando&&assinatura!==assinaturaFeed&&(viewer.open||conversa.open||painelLegenda?.open)){
        clearTimeout(timer);timer=setTimeout(()=>carregar(true,true),3500);return;
      }
      if(!consultando||assinatura!==assinaturaFeed){
        if(reiniciar){menuReacao?.fechar();observadorMidia?.disconnect();limparObservadorVistas();feed.replaceChildren();}
        feed.append(...posts.map(cartao));
        cursor=r.proximo;mais.hidden=cursor==null;
      }
      if(reiniciar)assinaturaFeed=assinatura;
      if(!feed.childElementCount)feed.append(el("p",moderacao?"Nenhuma publicação para revisar.":"Ainda não há publicações.","mural-recado"));
      if(reiniciar){
        const acompanhado=envioAcompanhado;
        if(acompanhado&&acompanhado.vez===vez&&!moderacao){
          const p=posts.find(p=>Number(p.id)===acompanhado.id);
          if(p&&p.estado==="pronto"){
            aviso(acompanhado.tipo==="video"?"Vídeo publicado com sucesso.":"Publicação concluída com sucesso.");envioAcompanhado=null;
          }else if(p&&p.estado==="falhou"){
            aviso(p.erro||"O arquivo foi recebido, mas não foi possível preparar a publicação.");envioAcompanhado=null;
          }else if(Date.now()>acompanhado.ate){
            aviso("Arquivo recebido. Confere o estado da publicação no Mural.");envioAcompanhado=null;
          }else aviso(acompanhado.tipo==="video"?"Vídeo recebido. Preparando publicação…":"Arquivo recebido. Preparando publicação…");
        }else if(!consultando)aviso("");
      }
      clearTimeout(timer);
      if(!moderacao&&(envioAcompanhado||posts.some(p=>p.estado==="processando")))timer=setTimeout(()=>carregar(true,true),3500);
    }catch(e){if(ativo&&vez===geracao){
      if(envioAcompanhado&&Date.now()<envioAcompanhado.ate){
        aviso("Arquivo recebido. Aguardando conexão para confirmar a publicação.");
        clearTimeout(timer);timer=setTimeout(()=>carregar(true,true),3500);
      }else{envioAcompanhado=null;aviso(e.message);}
    }}
    finally{if(vez===geracao){carregando=false;mais.disabled=false;}}
  }
  function sessao(abrir) {envioAcompanhado=null;menuReacao?.fechar();fecharVistas();observadorMidia?.disconnect();limparObservadorVistas(true);assinaturaFeed="";geracao++;ativo=abrir;carregando=false;cursor=null;clearTimeout(timer);}
  function topo(){
    const modoBtn=$m("mural-modo"), nome=congregacao?.trim()||"Congregação Sarandi";
    const nomeCompleto=/^congregação\s/i.test(nome)?nome:"Congregação "+nome;
    $m("mural-titulo").textContent=moderacao?"Moderação":nomeCompleto;
    modoBtn.hidden = !podeModerar;
    modoBtn.setAttribute("aria-pressed",String(moderacao));
    modoBtn.title=moderacao?"Voltar ao mural":"Moderação";
    modoBtn.setAttribute("aria-label",modoBtn.title);
    modoBtn.replaceChildren(icone(moderacao?"voltar":"moderar"));
    publicar.setAttribute("aria-label","Publicar");publicar.title="Publicar";
    publicar.replaceChildren(icone("publicar"));
  }
  const adminMural=$m("mural-admin"),adminForm=$m("mural-admin-form"),adminMaster=$m("mural-limite-master"),adminUsuario=$m("mural-limite-usuario"),adminSalvar=$m("mural-admin-salvar"),adminStatus=$m("mural-admin-status"),adminUso=$m("mural-admin-uso");
  let adminVez=0,adminAtivo=false,adminPronto=false;
  function adminTravar(travar){adminMaster.disabled=adminUsuario.disabled=adminSalvar.disabled=travar;}
  function adminExibir(d){
    adminMaster.value=d.limite_master;adminUsuario.value=d.limite_usuario;
    const mb=n=>(Number(n)/1048576).toLocaleString("pt-BR",{maximumFractionDigits:1});
    adminUso.textContent="Tuas publicações nas últimas 24h: "+d.usadas_master+" · Espaço do Mural: "+mb(d.espaco_usado)+" / "+mb(d.espaco_total)+" MB.";
  }
  window.muralAdminAbrir=async eu=>{
    if(eu?.tipo!=="master")return window.muralAdminFechar();
    const vez=++adminVez;adminAtivo=true;adminPronto=false;adminMural.hidden=false;
    adminUso.textContent="";adminStatus.textContent="Carregando limites.";adminTravar(true);
    try{const d=await api("GET",BASE+"/admin/limites");if(!adminAtivo||vez!==adminVez)return;adminExibir(d);adminStatus.textContent="";adminPronto=true;adminTravar(false);}
    catch(e){if(adminAtivo&&vez===adminVez)adminStatus.textContent=e.message;}
  };
  window.muralAdminFechar=()=>{adminVez++;adminAtivo=adminPronto=false;adminMural.hidden=true;adminMural.open=false;adminTravar(true);};
  adminForm.addEventListener("submit",async e=>{
    e.preventDefault();if(!adminAtivo||!adminPronto||adminSalvar.disabled)return;
    const vez=adminVez;adminTravar(true);adminStatus.textContent="Salvando limites.";
    try{
      const d=await api("POST",BASE+"/admin/limites",{limite_master:Number(adminMaster.value),limite_usuario:Number(adminUsuario.value)});
      if(!adminAtivo||vez!==adminVez)return;adminExibir(d);adminStatus.textContent="Limites salvos.";
    }catch(e){if(adminAtivo&&vez===adminVez)adminStatus.textContent=e.message;}
    finally{if(adminAtivo&&vez===adminVez)adminTravar(false);}
  });
  window.muralAbrir = (eu) => {
    congregacao=eu?.congregacao?.nome;podeModerar=eu?.tipo==="master";
    sessao(true);moderacao=false;topo();
    feed.replaceChildren();mais.hidden=publicar.hidden=true;aviso("Carregando.");carregar(true);
  };
  window.muralFechar = () => {
    if(!ativo)return;
    sessao(false);[viewer,envio,conversa,painelReacoes,painelExcluir,painelLegenda].forEach(d=>{if(d?.open)d.close();});
    feed.replaceChildren();aviso("");
  };
  mais.addEventListener("click",()=>carregar(false));
  $m("mural-modo").addEventListener("click",()=>{
    if(!podeModerar)return;
    moderacao=!moderacao;sessao(true);feed.replaceChildren();mais.hidden=publicar.hidden=true;
    topo();
    aviso("Carregando…");carregar(true);
  });
  for(const b of document.querySelectorAll("[data-mural-fechar]"))b.addEventListener("click",()=>b.closest("dialog").close());
  const moldura=$m("mural-moldura"),molduraJW=$m("mural-moldura-jw"), previasEnvio=$m("mural-envio-previas");
  let urlsEnvio=[], carregarMoldura;
  const areaMascotes=$m("mural-mascotes"),checksMascotes=[...areaMascotes.querySelectorAll('[name="mural-mascotes"]')],consentMascotes=$m("mural-mascotes-consent"),gerarMascotes=$m("mural-mascotes-gerar"),previaMascotes=$m("mural-mascotes-previa"),BASE_MASCOTES="/api/figurinhas/mural";
  let mascotesDisponiveis=false,mascotesGerando=false,mascotesFoto=null,mascotesUrl=null,mascotesJob=null,mascotesAbort=null,mascotesSeq=0,consultaMascotes=0;
  const escolhasMascotes=()=>checksMascotes.filter(c=>c.checked).map(c=>c.value);
  function limparMascotes(){
    mascotesSeq++;mascotesAbort?.abort();mascotesAbort=null;mascotesGerando=false;
    if(mascotesJob!=null){const id=mascotesJob;mascotesJob=null;fetch(BASE_MASCOTES+"/"+id,{method:"DELETE",credentials:"same-origin"}).catch(()=>{});}
    if(mascotesUrl)URL.revokeObjectURL(mascotesUrl);mascotesUrl=null;mascotesFoto=null;previaMascotes.hidden=true;previaMascotes.querySelector("img").removeAttribute("src");
  }
  function atualizarMascotes(){
    const files=Array.from(arquivo.files||[]),ok=files.length===1&&!files.some(eVideo),escolhido=escolhasMascotes().length>0;
    areaMascotes.hidden=!mascotesDisponiveis;
    if(!ok)for(const b of checksMascotes)b.checked=false;
    for(const b of checksMascotes)b.disabled=!ok||enviando||mascotesGerando;
    $m("mural-mascotes-detalhe").textContent=!ok?"A opção de IA está disponível para uma foto por vez.":"Escolhe um, os dois ou nenhum. A IA escolhe o melhor lugar e pose.";
    $m("mural-mascotes-consent-opcao").hidden=!ok||!escolhido;consentMascotes.disabled=mascotesGerando||enviando;
    gerarMascotes.hidden=!ok||!escolhido;gerarMascotes.disabled=mascotesGerando||enviando||!consentMascotes.checked;
    gerarMascotes.textContent=mascotesGerando?"Gerando prévia…":mascotesFoto?"Gerar outra prévia":"Gerar prévia com mascotes";
    arquivo.disabled=enviando||mascotesGerando;moldura.disabled=molduraJW.disabled=enviando||mascotesGerando||files.some(eVideo);
    $m("mural-enviar").disabled=enviando||mascotesGerando||(ok&&escolhido&&!mascotesFoto);
  }
  async function consultarMascotes(){
    mascotesDisponiveis=false;atualizarMascotes();const vez=++consultaMascotes;
    try{const r=await fetch(BASE_MASCOTES+"/disponivel",{cache:"no-store",credentials:"same-origin"}),j=await r.json();if(envio.open&&vez===consultaMascotes&&r.ok){mascotesDisponiveis=!!j.disponivel;atualizarMascotes();}}catch{}
  }
  for(const b of checksMascotes)b.addEventListener("change",()=>{limparMascotes();consentMascotes.checked=false;atualizarMascotes();});
  consentMascotes.addEventListener("change",atualizarMascotes);
  gerarMascotes.addEventListener("click",async()=>{
    const f=arquivo.files?.[0],sel=escolhasMascotes();if(!f||arquivo.files.length!==1||eVideo(f)||!sel.length||!consentMascotes.checked||mascotesGerando||enviando)return;
    limparMascotes();const vez=++mascotesSeq,controle=new AbortController(),al=$m("mural-envio-status");mascotesAbort=controle;mascotesGerando=true;atualizarMascotes();aviso("A IA está escolhendo a posição e a pose dos mascotes. Aguarda a prévia…",al);
    const validar=()=>envio.open&&ativo&&vez===mascotesSeq&&!controle.signal.aborted;
    try{
      const form=new FormData();const imagem=await reduzirFoto(f);if(!validar())return;
      form.append("foto",imagem,f.name);form.append("consentimento","sim");form.append("chave",crypto.randomUUID?crypto.randomUUID():Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join(""));sel.forEach(m=>form.append("mascotes",m));
      const r=await fetch(BASE_MASCOTES+"/gerar",{method:"POST",headers:{"X-Anotar-Figurinha":"1"},body:form,credentials:"same-origin",signal:controle.signal});let j=await r.json();if(!r.ok)throw Error(j.erro||"Não consegui iniciar a geração.");if(!validar())return;mascotesJob=j.id;const fim=Date.now()+240000;
      while(j.estado==="processando"&&Date.now()<fim){await new Promise(resolve=>setTimeout(resolve,2200));if(!validar())return;const q=await fetch(BASE_MASCOTES+"/"+mascotesJob,{cache:"no-store",signal:controle.signal,credentials:"same-origin"});j=await q.json();if(!q.ok)throw Error(j.erro||"Não consegui consultar a prévia.");}
      if(j.estado!=="pronto")throw Error(j.erro||"A geração demorou demais. A foto original continua disponível.");
      const q=await fetch(BASE_MASCOTES+"/"+mascotesJob+"/imagem",{cache:"no-store",credentials:"same-origin",signal:controle.signal});if(!q.ok)throw Error("Não consegui abrir a prévia.");const blob=await q.blob();if(!validar())return;
      mascotesFoto=new File([blob],"foto-com-mascotes.png",{type:"image/png"});mascotesUrl=URL.createObjectURL(mascotesFoto);previaMascotes.querySelector("img").src=mascotesUrl;previaMascotes.hidden=false;const id=mascotesJob;mascotesJob=null;fetch(BASE_MASCOTES+"/"+id,{method:"DELETE",credentials:"same-origin"}).catch(()=>{});aviso("Prévia pronta. Confere a imagem e publica se gostares.",al);previaMascotes.scrollIntoView({block:"nearest"});
    }catch(e){if(validar())aviso(e.message||"Não consegui gerar os mascotes. A foto original foi preservada.",al);}
    finally{if(vez===mascotesSeq){mascotesGerando=false;mascotesAbort=null;atualizarMascotes();}}
  });
  const eVideo=f=>/^video\//i.test(f.type)||/\.(mov|mp4|m4v|webm)$/i.test(f.name);
  function limparPrevias(){
    urlsEnvio.forEach(u=>URL.revokeObjectURL(u));urlsEnvio=[];
    previasEnvio.replaceChildren();previasEnvio.hidden=true;
  }
  function selecionados(){
    limparPrevias();
    const files=Array.from(arquivo.files||[]), temVideo=files.some(eVideo);
    const titulo=$m("mural-seletor-titulo"), detalhe=$m("mural-seletor-detalhe");
    titulo.textContent=files.length?(temVideo?"Vídeo selecionado":files.length+" foto(s) selecionada(s)"):(video?"Selecionar fotos ou vídeo":"Selecionar fotos");
    detalhe.textContent=files.length?(temVideo?"Somente um vídeo por publicação":"Conferir arquivos selecionados"):(video?"Até 5 fotos ou 1 vídeo de até 60 s (80 MB)":"Até 5 fotos por publicação");
    $m("mural-seletor-acao").textContent=files.length?"Alterar seleção":"Escolher arquivos";
    if(temVideo)moldura.checked=molduraJW.checked=false;
    moldura.disabled=molduraJW.disabled=temVideo||enviando;
    $m("mural-moldura-detalhe").textContent=temVideo?"Indisponível para vídeos":"Somente fotos · formato automático";
    if(!files.length)return;
    for(const file of files.slice(0,MAX_FOTOS)){
      const item=el("div",null,"mural-envio-previa"), rotulo=el("span",eVideo(file)?"Vídeo":"Foto");
      item.append(rotulo);item.title=file.name;previasEnvio.append(item);
      if(!eVideo(file)){
        const u=URL.createObjectURL(file);urlsEnvio.push(u);
        const img=el("img");img.alt=file.name;img.onload=()=>{if(item.isConnected)rotulo.hidden=true;};
        img.onerror=()=>{img.remove();rotulo.hidden=false;};
        item.append(img);rotulo.hidden=true;img.src=u;
      }
    }
    previasEnvio.hidden=false;
  }
  arquivo.addEventListener("change",()=>{limparMascotes();consentMascotes.checked=false;selecionados();atualizarMascotes();});
  moldura.addEventListener("change",()=>{if(moldura.checked)molduraJW.checked=false;});
  molduraJW.addEventListener("change",()=>{if(molduraJW.checked)moldura.checked=false;});
  function obterMoldura(){
    if(window.AnMolduraCampanha)return Promise.resolve(window.AnMolduraCampanha);
    if(!carregarMoldura)carregarMoldura=new Promise((resolve,reject)=>{
      const tag=document.createElement("script");
      tag.src="/mural-moldura.js?v=2";tag.onload=()=>window.AnMolduraCampanha?resolve(window.AnMolduraCampanha):reject(Error("Moldura indisponível. Tenta novamente."));
      tag.onerror=()=>{tag.remove();reject(Error("Não foi possível carregar a moldura. Tenta novamente."));};
      document.head.append(tag);
    }).catch(e=>{carregarMoldura=null;throw e;});
    return carregarMoldura;
  }
  publicar.addEventListener("click",()=>{
    if(somente||moderacao||enviando)return;
    limparProgresso();limparMascotes();$m("mural-form").reset();selecionados();aviso(video?"":"Vídeo indisponível neste momento. Podes publicar uma foto.",$m("mural-envio-status"));envio.showModal();consultarMascotes();
  });
  envio.addEventListener("cancel",e=>{if(enviando)e.preventDefault();});
  envio.addEventListener("close",()=>{limparProgresso();consultaMascotes++;limparMascotes();limparPrevias();if(!enviando){$m("mural-form").reset();moldura.disabled=molduraJW.disabled=false;}if(ativo)publicar.focus({preventScroll:true});});
  async function reduzirFoto(file,forcar=false){
    const heif=/^image\/hei[cf]$/i.test(file.type)||/\.hei[cf]$/i.test(file.name);
    if((!heif&&!/^(image\/(jpeg|png|webp))$/i.test(file.type))||file.size>12*MB)return file;
    let bitmap, url;
    try{
      try {
        bitmap=await createImageBitmap(file,{imageOrientation:"from-image"});
      } catch (e) {
        if(!heif)throw e;
        url=URL.createObjectURL(file);
        bitmap=new Image();bitmap.src=url;await bitmap.decode();
      }
      if(!bitmap.width||!bitmap.height)return file;
      // JPEG/PNG/WebP normais seguem intactos: só o servidor faz a compressão.
      // Converte HEIC, dimensões acima do limite ou lotes que excedem 20 MB.
      if(!heif&&!forcar&&bitmap.width*bitmap.height<=32000000&&Math.max(bitmap.width,bitmap.height)<=16000)return file;
      const escala=Math.min(1,1920/Math.max(bitmap.width,bitmap.height)),cv=document.createElement("canvas");
      cv.width=Math.max(1,Math.round(bitmap.width*escala));cv.height=Math.max(1,Math.round(bitmap.height*escala));
      const ctx=cv.getContext("2d");ctx.fillStyle="#fff";ctx.fillRect(0,0,cv.width,cv.height);ctx.imageSmoothingQuality="high";ctx.drawImage(bitmap,0,0,cv.width,cv.height);
      const compacta=await new Promise(resolve=>cv.toBlob(resolve,"image/jpeg",.94));
      return compacta && (heif||escala<1||compacta.size<file.size) ? compacta : file;
    }catch{return file;}finally{bitmap?.close?.();if(url)URL.revokeObjectURL(url);}
  }
  $m("mural-form").addEventListener("submit",async e=>{
    e.preventDefault();if(enviando||!ativo||somente||moderacao)return;
    const al=$m("mural-envio-status"), b=$m("mural-enviar");
    if(mascotesGerando)return;const originais=Array.from(arquivo.files||[]);
    if(escolhasMascotes().length&&!mascotesFoto)return aviso("Gera e confere a prévia dos mascotes antes de publicar.",al);
    const files=mascotesFoto?[mascotesFoto]:originais;
    if(!files.length)return;
    const videos=files.filter(eVideo);
    if(videos.length && files.length!==1)return aviso("Envia um vídeo por vez e sem fotos junto.",al);
    if(files.length>MAX_FOTOS)return aviso("Escolhe até "+MAX_FOTOS+" fotos por publicação.",al);
    const tipo=videos.length?"video":"foto";
    if(tipo==="video"&&!video)return aviso("Vídeo indisponível. Escolhe uma foto.",al);
    if(files.some(f=>!f.size||f.size>(tipo==="video"?80:12)*MB))return aviso("Limite: 12 MB por foto ou 80 MB por vídeo.",al);
    const modelo=tipo==="foto"?(molduraJW.checked?"jw":moldura.checked?"campanha":""):"",comMoldura=!!modelo,nomeCongregacao=congregacao;
    const legenda=legendaNova?.value.trim()||"";
    // Fecha o teclado sem alterar escala ou bloquear o zoom manual.
    if(document.activeElement===legendaNova)legendaNova.blur();
    enviando=true;b.disabled=arquivo.disabled=moldura.disabled=molduraJW.disabled=true;if(fecharEnvio)fecharEnvio.disabled=true;if(legendaNova)legendaNova.disabled=true;atualizarMascotes();
    limparProgresso();
    aviso(comMoldura?"Aplicando a moldura da campanha…":files.length>1?"Preparando as fotos…":"Enviando…",al);const vez=geracao;
    const c=new AbortController(), limite=setTimeout(()=>c.abort(),tipo==="video"?240000:120000);
    try{
      const partes=[];
      const reduzirLote=files.length>1&&files.reduce((soma,f)=>soma+f.size,0)>20*MB;
      const moldurador=comMoldura?await obterMoldura():null;
      for(const file of files){
        if(!ativo||vez!==geracao)return;
        partes.push(comMoldura?await moldurador.aplicar(file,nomeCongregacao,modelo):tipo==="foto"?await reduzirFoto(file,reduzirLote&&file.size>4*MB):file);
      }
      if(!ativo||vez!==geracao)return;
      const album=partes.length>1;
      if(album && partes.reduce((soma,f)=>soma+f.size,0)>20*MB)
        return aviso("Juntas, as fotos podem somar até 20 MB. Escolhe menos fotos.",al);
      const dados=album?new Blob(partes,{type:"application/octet-stream"}):partes[0];
      const headers={"X-Mural-Tipo":tipo,"Content-Type":dados.type||"application/octet-stream"};
      if(album)headers["X-Mural-Fotos"]=partes.map(f=>f.size).join(",");
      if(legenda)headers["X-Mural-Legenda"]=btoa(String.fromCharCode(...new TextEncoder().encode(legenda)));
      progresso(0);
      // Rola somente o dialogo: scrollIntoView pode tambem mover a pagina no iOS.
      if(progressoEnvio){
        const r=progressoEnvio.getBoundingClientRect(), painel=envio.getBoundingClientRect();
        if(r.bottom>painel.bottom-12)envio.scrollTop+=r.bottom-painel.bottom+12;
      }
      aviso(tipo==="video"?"Enviando vídeo…":"Enviando arquivo…",al);
      const aindaAtual=()=>ativo&&vez===geracao&&envio.open;
      const r=await postarComProgresso(dados,headers,c.signal,pct=>{if(aindaAtual())progresso(pct);},()=>{
        if(aindaAtual()){progresso(100);aviso("Envio concluído. Aguardando confirmação do servidor…",al);}
      });
      if(r.status===401){deslogar();return;}
      const j=r.json;
      if(!r.ok)throw Error(j.erro||"Não consegui publicar. Confere o arquivo e tenta de novo.");
      if(!Number.isInteger(Number(j.id))||Number(j.id)<=0)throw Error("Não consegui confirmar o recebimento. Confere o Mural antes de tentar de novo.");
      if(ativo&&vez===geracao){
        envioAcompanhado={id:Number(j.id),vez,tipo,ate:Date.now()+5*60*1000};
        envio.close();aviso(tipo==="video"?"Vídeo recebido. Preparando publicação…":"Arquivo recebido. Preparando publicação…");
        if(carregando){clearTimeout(timer);timer=setTimeout(()=>carregar(true,true),3500);}else void carregar(true);
      }
    }catch(ex){if(ativo&&vez===geracao)aviso(ex.name==="AbortError"?"Envio demorou demais. Confere o mural antes de tentar de novo.":ex.message,al);}
    finally{clearTimeout(limite);limparProgresso();enviando=false;b.disabled=arquivo.disabled=false;if(fecharEnvio)fecharEnvio.disabled=false;if(legendaNova)legendaNova.disabled=false;moldura.disabled=molduraJW.disabled=Array.from(arquivo.files||[]).some(eVideo);if(!envio.open){$m("mural-form").reset();limparPrevias();moldura.disabled=molduraJW.disabled=false;}atualizarMascotes();}
  });
  function nomeArquivo(p,foto){
    return "Anotar-mural-"+Number(p.id)+(foto>1?"-foto-"+foto:"")+(p.tipo==="video"?".mp4":p.tipo==="figurinha"?".webp":".jpg");
  }
  function abrirMidia(p, gatilho, foto=1) {
    if(!urlMidia(p,false,false,foto)||viewer.open)return;
    menuReacao?.fechar();atual=p;abrirDe=gatilho;
    $m("mural-viewer-t").textContent=p.autor||"Publicação";
    viewer.showModal();prepararReacoesViewer(p);mostrarMidia(foto);
    registrarVisualizacao(p);
  }
  function liberarFoto(){
    if(fotoObjeto){URL.revokeObjectURL(fotoObjeto);fotoObjeto=null;}
  }
  function mostrarMidia(foto){
    const p=atual;
    if(!p||foto<1||foto>quantidade(p))return;
    const url=urlMidia(p,false,false,foto);if(!url)return;
    prepara?.abort();prepara=null;liberarFoto();fotoAtual=foto;midiaArquivo=null;share.disabled=false;
    const mensagem=$m("mural-viewer-status"), total=quantidade(p);
    $m("mural-viewer-controle").hidden=total<2;
    $m("mural-viewer-pos").textContent="Foto "+foto+" de "+total;
    $m("mural-viewer-anterior").disabled=foto<=1;
    $m("mural-viewer-proxima").disabled=foto>=total;
    download.href=urlMidia(p,false,true,foto);download.setAttribute("download",nomeArquivo(p,foto));
    const n=el(p.tipo==="video"?"video":"img");
    if(p.tipo==="video"){n.controls=true;n.playsInline=true;n.preload="metadata";n.setAttribute("aria-label","Vídeo da publicação");}
    else n.alt=total>1?"Foto "+foto+" de "+total:"Foto da publicação de "+(p.autor||"participante");
    const podeCompartilhar=typeof navigator.share==="function"&&typeof File==="function";
    const fotoUnica=(p.tipo==="foto"||p.tipo==="figurinha")&&podeCompartilhar&&typeof URL.createObjectURL==="function";
    if(!fotoUnica)n.src=url;
    visual.replaceChildren(n);
    aviso("",mensagem);
    if(podeCompartilhar){
      const controle=new AbortController();
      prepara=controle;share.disabled=true;aviso("Preparando o arquivo para compartilhar…",mensagem);
      fetch(url,{signal:controle.signal,credentials:"same-origin",cache:"no-store"}).then(r=>{
        if(!r.ok)throw Error();return r.blob();
      }).then(async blob=>{
        if(atual!==p||!viewer.open||prepara!==controle)return;
        if(fotoUnica){
          fotoObjeto=URL.createObjectURL(blob);n.src=fotoObjeto;
        }
        if(p.tipo==="figurinha"){
          const u=new URL(url,location.href);u.searchParams.set("compartilhar","1");
          const r=await fetch(u,{signal:controle.signal,credentials:"same-origin",cache:"no-store"});if(!r.ok)throw Error();
          blob=await r.blob();if(atual!==p||!viewer.open||prepara!==controle)return;
        }
        const tipo=p.tipo==="figurinha"?blob.type:p.tipo==="video"?"video/mp4":"image/jpeg";
        if(p.tipo==="figurinha"&&!["video/mp4","image/jpeg"].includes(tipo))throw Error();
        const nome=p.tipo==="figurinha"?"Anotar-mural-"+Number(p.id)+(tipo==="video/mp4"?".mp4":".jpg"):nomeArquivo(p,foto);
        const file=new File([blob],nome,{type:tipo});
        if(!navigator.canShare||navigator.canShare({files:[file]}))midiaArquivo=file;
      }).catch(()=>{
        if(fotoUnica&&atual===p&&viewer.open&&prepara===controle&&!n.src)n.src=url;
      }).finally(()=>{
        if(atual!==p||!viewer.open||prepara!==controle)return;
        share.disabled=false;aviso("",mensagem);
      });
    }
  }
  $m("mural-viewer-anterior").addEventListener("click",()=>mostrarMidia(fotoAtual-1));
  $m("mural-viewer-proxima").addEventListener("click",()=>mostrarMidia(fotoAtual+1));
  viewer.addEventListener("keydown",e=>{
    if(!atual||quantidade(atual)<2)return;
    if(e.key==="ArrowLeft"||e.key==="ArrowRight"){e.preventDefault();mostrarMidia(fotoAtual+(e.key==="ArrowLeft"?-1:1));}
  });
  let toqueAlbum;
  visual.addEventListener("touchstart",e=>{
    toqueAlbum=atual&&quantidade(atual)>1&&e.touches.length===1?[e.touches[0].clientX,e.touches[0].clientY]:null;
  },{passive:true});
  visual.addEventListener("touchend",e=>{
    if(!toqueAlbum||!e.changedTouches.length)return;
    const t=e.changedTouches[0], dx=t.clientX-toqueAlbum[0], dy=t.clientY-toqueAlbum[1];toqueAlbum=null;
    if(Math.abs(dx)>45&&Math.abs(dx)>Math.abs(dy)*1.4)mostrarMidia(fotoAtual+(dx<0?1:-1));
  },{passive:true});
  visual.addEventListener("touchcancel",()=>{toqueAlbum=null;},{passive:true});
  function contarCompartilhar(p){
    if(p.oculto)return;
    api("POST",idUrl(p)+"/compartilhar",{}).then(r=>{p.compartilhamentos=r.compartilhamentos;p.atualizarContadores?.();}).catch(()=>{});
  }
  // iOS standalone cannot reliably dismiss an attachment opened by a download link.
  // Use the already prepared file while the user gesture is still active; never navigate away.
  const iosSalvar=()=>/iPad|iPhone|iPod/i.test(navigator.userAgent)||(navigator.platform==="MacIntel"&&navigator.maxTouchPoints>1);
  download.addEventListener("click",e=>{
    if(!iosSalvar())return;
    e.preventDefault();const p=atual,msg=$m("mural-viewer-status");if(!p)return;
    const alternativa=()=>{if(atual===p&&viewer.open)aviso(p.tipo==="video"?"Não foi possível abrir o menu de salvar. Tenta o botão Compartilhar ou abre o Anotar no Safari.":"Mantém o dedo sobre a imagem e escolhe Salvar em Fotos, ou tenta Compartilhar.",msg);};
    if(!midiaArquivo){if(share.disabled){aviso("Preparando o arquivo. Toca em baixar novamente em instantes.",msg);return;}alternativa();return;}
    try{navigator.share({files:[midiaArquivo]}).then(()=>{if(atual===p&&viewer.open)aviso("",msg);}).catch(err=>{if(err.name!=="AbortError")alternativa();});}catch{alternativa();}
  });
  share.addEventListener("click",()=>{
    const p=atual;if(!p)return;
    const msg=$m("mural-viewer-status"),alternativa=()=>{
      if(p.tipo==="figurinha"){
        aviso("Baixa a cópia com fundo branco para compartilhar.",msg);
        const u=new URL(urlMidia(p,false,true,fotoAtual),location.href);u.searchParams.set("compartilhar","1");
        const a=el("a"," Baixar para compartilhar");a.href=u.href;a.setAttribute("download","");msg.append(a);
      }else aviso("Toca no ícone de baixar e compartilha o arquivo na rede social que preferir.",msg);
    };
    if(!midiaArquivo)return alternativa();
    try{
      navigator.share({files:[midiaArquivo]}).then(()=>{contarCompartilhar(p);if(atual===p&&viewer.open)aviso("",msg);}).catch(e=>{if(e.name!=="AbortError")alternativa();});
    }catch{alternativa();}
  });
  viewer.addEventListener("click",e=>{if(e.target===viewer||e.target===visual)viewer.close();});
  viewer.addEventListener("close",()=>{
    prepara?.abort();prepara=null;liberarFoto();midiaArquivo=null;atual=null;download.removeAttribute("href");
    const v=visual.querySelector("video");if(v){v.pause();v.removeAttribute("src");v.load();}
    escolhaViewer(false);viewerReacoes.replaceChildren();
    visual.replaceChildren();aviso("",$m("mural-viewer-status"));abrirDe?.focus({preventScroll:true});abrirDe=null;
  });
  async function abrirVistas(p){
    if(!podeModerar||!ativo||painelVistas.open)return;
    const pedido=++pedidoVistas;
    pessoasVistas.replaceChildren();aviso("Carregando…",avisoVistas);
    painelVistas.showModal();
    try{
      const r=await api("GET",idUrl(p)+"/visualizacoes"+modo());
      if(pedido!==pedidoVistas||!painelVistas.open)return;
      const nomes=r.pessoas;
      pessoasVistas.replaceChildren(...nomes.map(nome=>el("li",nome)));
      p.visualizacoes=nomes.length;p.atualizarContadores?.();
      aviso(nomes.length?contar(nomes.length,"pessoa visualizou","pessoas visualizaram"):"Nenhuma visualização ainda.",avisoVistas);
    }catch(e){if(pedido===pedidoVistas&&painelVistas.open)aviso(e.message,avisoVistas);}
  }
  painelVistas.addEventListener("close",()=>{if(!painelVistas.open)fecharVistas();});
  function linhaReacao(x){
    const linha=el("li"), tipo=el("span",reacoes[x.reacao][0]);
    tipo.setAttribute("role","img");tipo.setAttribute("aria-label",reacoes[x.reacao][1]);
    linha.append(el("span",x.nome||"Conta removida"),tipo);return linha;
  }
  async function buscarReacoes(p){
    const r=await api("GET",idUrl(p)+"/reacoes"+modo());
    return (Array.isArray(r.reacoes)?r.reacoes:[]).filter(x=>Object.hasOwn(reacoes,x.reacao));
  }
  async function abrirReacoes(p,gatilho,dados){
    if(painelReacoes.open)return;
    const pedido=++pedidoReacoes;reacoesDe=gatilho;
    filtrosReacoes.replaceChildren();pessoasReacoes.replaceChildren();aviso("Carregando reações…",avisoReacoes);
    painelReacoes.showModal();
    try{
      const lista=dados??await buscarReacoes(p);
      if(pedido!==pedidoReacoes||!painelReacoes.open)return;
      const totais={};
      for(const x of lista)totais[x.reacao]=(totais[x.reacao]||0)+1;
      p.reacoes=totais;p.curtidas=lista.length;p.atualizarContadores?.();
      const acoes=new Map();
      function mostrar(chave){
        for(const [k,b] of acoes)b.setAttribute("aria-pressed",String(k===chave));
        const visiveis=chave?lista.filter(x=>x.reacao===chave):lista;
        pessoasReacoes.replaceChildren(...visiveis.map(linhaReacao));
        aviso(!lista.length?"Ainda não há reações.":contar(visiveis.length,"reação","reações"),avisoReacoes);
      }
      if(lista.length){
        const opcoes=[["","Todas",lista.length],...Object.keys(reacoes).filter(k=>totais[k]).map(k=>[k,reacoes[k][0],totais[k]])];
        for(const [k,rotulo,total] of opcoes){
          const b=btn(rotulo+" "+total,()=>mostrar(k),"mural-filtro-reacao");
          b.setAttribute("aria-label",(k?reacoes[k][1]:"Todas")+": "+total);acoes.set(k,b);filtrosReacoes.append(b);
        }
      }
      mostrar("");
    }catch(e){if(pedido===pedidoReacoes&&painelReacoes.open)aviso(e.message,avisoReacoes);}
  }
  painelReacoes.addEventListener("close",()=>{
    pedidoReacoes++;filtrosReacoes.replaceChildren();pessoasReacoes.replaceChildren();aviso("",avisoReacoes);
    const foco=reacoesDe;reacoesDe=null;
    if(ativo&&foco?.isConnected){if(!foco.hidden)foco.focus({preventScroll:true});else publicar.focus({preventScroll:true});}
  });
  async function listarComentarios(p,dados) {
    const destino=$m("mural-comentarios"), msg=$m("mural-conversa-status");
    try{
      const r=dados??await api("GET",idUrl(p)+"/comentarios"+modo());
      if(comentando!==p||!conversa.open)return;
      const lista=Array.isArray(r.comentarios)?r.comentarios:[];
      if(!lista.length)destino.replaceChildren(el("p","Ainda não há comentários."));
      else destino.replaceChildren(...lista.map(c=>{
        const n=el("article",null,"mural-comentario");
        n.append(el("strong",c.autor||"Participante"),el("p",c.texto));
        const cUrl=idUrl(p)+"/comentarios/"+Number(c.id);
        if(moderacao){
          if(c.oculto||c.denuncias)n.append(el("p",[c.oculto?"Ocultado":"",c.denuncias?contar(c.denuncias,"denúncia","denúncias"):""].filter(Boolean).join(" · ")));
          const controle=btn(c.oculto?"Restaurar comentário":"Ocultar comentário",()=>acaoSeguro(controle,async()=>{
            await api("POST",cUrl+"/moderacao",{oculto:!c.oculto,limpar_denuncias:true});await listarComentarios(p);await carregar(true);
          },msg));n.append(controle);
          if(c.denuncias && !c.oculto){
            const manter=btn("Manter comentário",()=>acaoSeguro(manter,async()=>{
              await api("POST",cUrl+"/moderacao",{oculto:false,limpar_denuncias:true});await listarComentarios(p);
            },msg));n.append(manter);
          }
        }else if(podeModerar){
          const ocultar=btn("Ocultar comentário",()=>acaoSeguro(ocultar,async()=>{
            await api("POST",cUrl+"/moderacao",{oculto:true});await listarComentarios(p);
          },msg));n.append(ocultar);
        }
        return n;
      }));
      if(!moderacao)p.atualizarComentarios?.(r.total??lista.length,lista);
    }catch(e){if(comentando===p)aviso(e.message,msg);}
  }
  function abrirComentarios(p,gatilho,dados){
    comentando=p;comentarDe=gatilho;
    $m("mural-comentarios").replaceChildren();
    aviso("",$m("mural-conversa-status"));
    $m("mural-comentar").hidden=somente||moderacao||p.oculto;
    $m("mural-comentar").reset();
    conversa.showModal();listarComentarios(p,dados);
  }
  conversa.addEventListener("close",()=>{comentando=null;$m("mural-comentarios").replaceChildren();comentarDe?.focus({preventScroll:true});comentarDe=null;});
  $m("mural-comentar").addEventListener("submit",e=>{
    e.preventDefault();const p=comentando, t=$m("mural-texto"), texto=t.value.trim();
    if(!p||!texto||somente||moderacao)return;
    acaoSeguro(e.currentTarget.querySelector("button"),async()=>{
      await api("POST",idUrl(p)+"/comentarios",{texto});
      if(ativo){p.atualizarComentarios?.(Number(p.comentarios||0)+1);}
      if(comentando===p&&conversa.open){t.value="";conversa.close();}
      const vez=geracao;
      api("GET",idUrl(p)+"/comentarios").then(r=>{
        if(ativo&&vez===geracao&&Array.isArray(r.comentarios))p.atualizarComentarios?.(r.total??r.comentarios.length,r.comentarios,false);
      }).catch(()=>{});
    },$m("mural-conversa-status"));
  });
})();
