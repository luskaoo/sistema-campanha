(() => {
  "use strict";
  const $m = id => document.getElementById(id);
  const feed = $m("mural-feed"), status = $m("mural-status"), publicar = $m("mural-publicar"), mais = $m("mural-mais");
  const viewer = $m("mural-viewer"), visual = $m("mural-viewer-midia"), share = $m("mural-compartilhar"), download = $m("mural-baixar");
  const envio = $m("mural-envio"), conversa = $m("mural-conversa"), arquivo = $m("mural-arquivo");
  const BASE = "/api/mural", MB = 1024 * 1024;
  const reacoes = {coracao:["❤️","Coração"], palmas:["👏","Palmas"], estrela:["🌟","Estrela"], alegria:["😄","Alegria"], abraco:["🤗","Abraço"]};
  const fdata = new Intl.DateTimeFormat("pt-BR", {day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit",timeZone:"America/Sao_Paulo"});
  const fmt = timestamp => Number.isFinite(Number(timestamp)) && Number(timestamp) > 0 ? fdata.format(Number(timestamp) * 1000) : "";
  let ativo = false, moderacao = false, somente = true, video = false, cursor = null, geracao = 0, carregando = false, timer;
  let atual = null, abrirDe = null, prepara = null, midiaArquivo = null, comentando = null, comentarDe = null, enviando = false;
  const el = (tag, texto, cls) => {const n=document.createElement(tag); if(texto!=null)n.textContent=texto; if(cls)n.className=cls; return n;};
  const btn = (txt, click, cls="ghost") => {const b=el("button",txt,cls);b.type="button";b.addEventListener("click",click);return b;};
  const modo = () => moderacao ? "?modo=moderacao" : "";
  const idUrl = p => BASE + "/" + Number(p.id);
  async function api(method, url, body) {
    const r = await chamar(method, url, body);
    if (!r.ok) throw Error(r.erro || "Sem conexão. Tenta de novo.");
    return r;
  }
  function urlMidia(p, mini=false, baixar=false) {
    try {
      const u = new URL(mini ? p.miniatura : p.midia, location.origin);
      if (u.origin !== location.origin || !u.pathname.startsWith(idUrl(p) + "/")) return "";
      if (moderacao) u.searchParams.set("modo","moderacao");
      if (baixar) u.searchParams.set("baixar","1");
      return u.pathname + u.search;
    } catch { return ""; }
  }
  function contar(n, singular, plural) {return Number(n || 0) + " " + (Number(n) === 1 ? singular : plural);}
  function contadores(host, p) {
    host.replaceChildren(
      el("span",contar(p.curtidas,"curtida","curtidas")),
      el("span",contar(p.visualizacoes,"visualização","visualizações")),
      el("span",contar(p.compartilhamentos,"compartilhamento","compartilhamentos"))
    );
  }
  function aviso(msg, alvo=status){alvo.textContent=msg;}
  function acaoSeguro(b, acao, alvo=status) {
    if(b.disabled)return;
    b.disabled=true;
    Promise.resolve().then(acao).catch(e=>aviso(e.message,alvo)).finally(()=>b.disabled=false);
  }
  function cartao(p) {
    const n=el("article",null,"mural-card"), cab=el("header");
    cab.append(el("span",p.autor||"Participante"),el("time",fmt(p.criado)));
    n.append(cab);
    if (moderacao && (p.oculto || p.denuncias)) {
      const flag=el("p",[p.oculto ? "Publicação ocultada" : "",p.denuncias ? contar(p.denuncias,"denúncia","denúncias") : ""].filter(Boolean).join(" · "));
      flag.dataset.muralOculto="";n.append(flag);
    }
    if (p.estado!=="pronto") {
      n.append(el("p",p.estado==="falhou" ? (p.erro || "Não consegui processar. Tenta com outro arquivo.") : "Preparando a mídia…"));
    } else {
      const pre=btn(p.tipo==="video" ? "▶" : "",()=>abrirMidia(p,pre),"mural-preview");
      pre.setAttribute("aria-label",p.tipo==="video"?"Abrir vídeo":"Abrir foto");
      const src=urlMidia(p,true);
      if(src){const img=el("img");img.alt="";img.loading="lazy";img.decoding="async";img.src=src;pre.replaceChildren(img);}
      if(p.tipo==="video")pre.append(el("span","▶ Vídeo","mural-play"));
      else if(!src)pre.textContent="Abrir foto";
      if(!urlMidia(p))pre.disabled=true;
      n.append(pre);
      const faixa=el("div",null,"mural-contadores");contadores(faixa,p);n.append(faixa);
      p.atualizarContadores=()=>contadores(faixa,p);
      if(!p.oculto && !somente){
        const stickers=el("div",null,"mural-reacoes");
        stickers.setAttribute("role","group");stickers.setAttribute("aria-label","Reações animadas");
        for(const [key,[emoji,nome]] of Object.entries(reacoes)){
          const b=btn(null,()=>acaoSeguro(b,async()=>{
            const r=await api("POST",idUrl(p)+"/reacao",{reacao:p.reacao===key?null:key});
            p.reacao=r.reacao;p.curtidas=r.curtidas;p.atualizarContadores();
            for(const item of stickers.children)item.setAttribute("aria-pressed",String(item.dataset.reacao===p.reacao));
            b.classList.remove("mural-anima");void b.offsetWidth;b.classList.add("mural-anima");
          }),"");
          b.dataset.reacao=key;b.setAttribute("aria-label",nome);b.title=nome;b.setAttribute("aria-pressed",String(p.reacao===key));
          const icon=el("span",emoji);icon.setAttribute("aria-hidden","true");b.append(icon);stickers.append(b);
        }
        n.append(stickers);
      }
      const a=el("div",null,"mural-acoes");
      const comentario=btn(contar(p.comentarios,"comentário","comentários"),()=>abrirComentarios(p,comentario));
      p.atualizarComentarios=total=>{p.comentarios=total;comentario.textContent=contar(total,"comentário","comentários");};
      a.append(comentario);
      if(!moderacao && !p.oculto && !somente){
        const reportar=btn("Denunciar",()=>acaoSeguro(reportar,async()=>{
          await api("POST",idUrl(p)+"/denunciar",{});aviso("Denúncia enviada para moderação.");
        }));
        a.append(reportar);
      }
      n.append(a);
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
  async function carregar(reiniciar) {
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
      if(reiniciar) feed.replaceChildren();
      feed.append(...posts.map(cartao));
      cursor=r.proximo;mais.hidden=cursor==null;
      if(!feed.childElementCount)feed.append(el("p",moderacao?"Nenhuma publicação para revisar.":"Ainda não há publicações.","mural-recado"));
      if(reiniciar)aviso("");
      clearTimeout(timer);
      if(!moderacao&&posts.some(p=>p.estado==="processando"))timer=setTimeout(()=>carregar(true),3500);
    }catch(e){if(ativo&&vez===geracao)aviso(e.message);}
    finally{if(vez===geracao){carregando=false;mais.disabled=false;}}
  }
  function sessao(abrir) {geracao++;ativo=abrir;carregando=false;cursor=null;clearTimeout(timer);}
  window.muralAbrir = () => {
    sessao(true);moderacao=false;$m("mural-modo").setAttribute("aria-pressed","false");$m("mural-modo").textContent="Moderação";
    feed.replaceChildren();mais.hidden=publicar.hidden=true;aviso("Carregando…");carregar(true);
  };
  window.muralFechar = () => {
    if(!ativo)return;
    sessao(false);[viewer,envio,conversa].forEach(d=>{if(d.open)d.close();});
    feed.replaceChildren();aviso("");
  };
  mais.addEventListener("click",()=>carregar(false));
  $m("mural-modo").addEventListener("click",e=>{
    moderacao=!moderacao;sessao(true);feed.replaceChildren();mais.hidden=publicar.hidden=true;
    e.currentTarget.setAttribute("aria-pressed",String(moderacao));e.currentTarget.textContent=moderacao?"Voltar ao mural":"Moderação";
    aviso("Carregando…");carregar(true);
  });
  for(const b of document.querySelectorAll("[data-mural-fechar]"))b.addEventListener("click",()=>b.closest("dialog").close());
  publicar.addEventListener("click",()=>{
    if(somente||moderacao||enviando)return;
    $m("mural-form").reset();aviso(video?"":"Vídeo indisponível neste momento. Podes publicar uma foto.",$m("mural-envio-status"));envio.showModal();
  });
  envio.addEventListener("close",()=>{if(ativo)publicar.focus({preventScroll:true});});
  async function reduzirFoto(file){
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
      const escala=Math.min(1,1440/Math.max(bitmap.width,bitmap.height)),cv=document.createElement("canvas");
      cv.width=Math.max(1,Math.round(bitmap.width*escala));cv.height=Math.max(1,Math.round(bitmap.height*escala));
      const ctx=cv.getContext("2d");ctx.fillStyle="#fff";ctx.fillRect(0,0,cv.width,cv.height);ctx.drawImage(bitmap,0,0,cv.width,cv.height);
      const compacta=await new Promise(resolve=>cv.toBlob(resolve,"image/jpeg",.82));
      return compacta && (heif||escala<1||compacta.size<file.size) ? compacta : file;
    }catch{return file;}finally{bitmap?.close?.();if(url)URL.revokeObjectURL(url);}
  }
  $m("mural-form").addEventListener("submit",async e=>{
    e.preventDefault();if(enviando||!ativo||somente||moderacao)return;
    const al=$m("mural-envio-status"), b=$m("mural-enviar"), file=arquivo.files?.[0];
    if(!file?.size)return;
    const tipo=/^video\//i.test(file.type)||/\.(mov|mp4|m4v|webm)$/i.test(file.name)?"video":"foto";
    if(tipo==="video"&&!video)return aviso("Vídeo indisponível. Escolhe uma foto.",al);
    if(file.size>(tipo==="video"?30:12)*MB)return aviso("Arquivo muito grande. Escolhe outro para publicar.",al);
    enviando=true;b.disabled=true;aviso("Enviando…",al);const vez=geracao;
    const c=new AbortController(), limite=setTimeout(()=>c.abort(),120000);
    try{
      const dados=tipo==="foto"?await reduzirFoto(file):file;
      if(!ativo||vez!==geracao)return;
      const r=await fetch(BASE,{method:"POST",headers:{"X-Mural-Tipo":tipo,"Content-Type":dados.type||"application/octet-stream"},body:dados,signal:c.signal,credentials:"same-origin"});
      if(r.status===401){deslogar();return;}
      const j=await r.json().catch(()=>({}));
      if(!r.ok)throw Error(j.erro||"Não consegui publicar. Confere o arquivo e tenta de novo.");
      if(ativo&&vez===geracao){envio.close();aviso("Mídia enviada para preparação.");await carregar(true);}
    }catch(ex){if(ativo&&vez===geracao)aviso(ex.name==="AbortError"?"Envio demorou demais. Confere o mural antes de tentar de novo.":ex.message,al);}
    finally{clearTimeout(limite);enviando=false;b.disabled=false;}
  });
  function nomeArquivo(p){return "Anotar-mural-"+Number(p.id)+(p.tipo==="video"?".mp4":".jpg");}
  function abrirMidia(p, gatilho) {
    const url=urlMidia(p);if(!url||viewer.open)return;
    atual=p;abrirDe=gatilho;midiaArquivo=null;share.disabled=false;
    const mensagem=$m("mural-viewer-status");
    $m("mural-viewer-t").textContent=p.autor||"Publicação";
    download.href=urlMidia(p,false,true);download.setAttribute("download",nomeArquivo(p));
    const n=el(p.tipo==="video"?"video":"img");
    if(p.tipo==="video"){n.controls=true;n.playsInline=true;n.preload="metadata";n.setAttribute("aria-label","Vídeo da publicação");}
    else n.alt="Foto da publicação de "+(p.autor||"participante");
    n.src=url;visual.replaceChildren(n);viewer.showModal();
    aviso("",mensagem);
    if(!p.oculto)api("POST",idUrl(p)+"/visualizar",{}).then(r=>{p.visualizacoes=r.visualizacoes;p.atualizarContadores?.();}).catch(()=>{});
    if(typeof navigator.share==="function" && typeof File==="function"){
      const controle=new AbortController();
      prepara=controle;share.disabled=true;aviso("Preparando o arquivo para compartilhar…",mensagem);
      fetch(url,{signal:controle.signal,credentials:"same-origin",cache:"no-store"}).then(r=>{
        if(!r.ok)throw Error();return r.blob();
      }).then(blob=>{
        if(atual!==p || !viewer.open)return;
        const tipo=p.tipo==="video"?"video/mp4":"image/jpeg";
        const file=new File([blob],nomeArquivo(p),{type:tipo});
        if(!navigator.canShare||navigator.canShare({files:[file]}))midiaArquivo=file;
      }).catch(()=>{}).finally(()=>{
        if(atual!==p||!viewer.open)return;
        share.disabled=false;aviso("",mensagem);
      });
    }
  }
  function contarCompartilhar(p){
    if(p.oculto)return;
    api("POST",idUrl(p)+"/compartilhar",{}).then(r=>{p.compartilhamentos=r.compartilhamentos;p.atualizarContadores?.();}).catch(()=>{});
  }
  share.addEventListener("click",()=>{
    const p=atual;if(!p)return;
    const msg=$m("mural-viewer-status"),alternativa=()=>aviso("Toca em Baixar e anexa o arquivo numa conversa do WhatsApp.",msg);
    contarCompartilhar(p);
    if(!midiaArquivo)return alternativa();
    try{
      navigator.share({files:[midiaArquivo]}).then(()=>aviso("",msg)).catch(e=>{if(e.name!=="AbortError")alternativa();});
    }catch{alternativa();}
  });
  viewer.addEventListener("click",e=>{if(e.target===viewer||e.target===visual)viewer.close();});
  viewer.addEventListener("close",()=>{
    prepara?.abort();prepara=null;midiaArquivo=null;atual=null;download.removeAttribute("href");
    const v=visual.querySelector("video");if(v){v.pause();v.removeAttribute("src");v.load();}
    visual.replaceChildren();aviso("",$m("mural-viewer-status"));abrirDe?.focus({preventScroll:true});abrirDe=null;
  });
  async function listarComentarios(p) {
    const destino=$m("mural-comentarios"), msg=$m("mural-conversa-status");
    try{
      const r=await api("GET",idUrl(p)+"/comentarios"+modo());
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
        }else if(!somente){
          const rep=btn("Denunciar comentário",()=>acaoSeguro(rep,async()=>{await api("POST",cUrl+"/denunciar",{});aviso("Denúncia enviada para moderação.",msg);},msg));n.append(rep);
        }
        return n;
      }));
      if(!moderacao)p.atualizarComentarios?.(r.total??lista.length);
    }catch(e){if(comentando===p)aviso(e.message,msg);}
  }
  function abrirComentarios(p,gatilho){
    comentando=p;comentarDe=gatilho;
    $m("mural-comentarios").replaceChildren();
    aviso("",$m("mural-conversa-status"));
    $m("mural-comentar").hidden=somente||moderacao||p.oculto;
    $m("mural-comentar").reset();
    conversa.showModal();listarComentarios(p);
  }
  conversa.addEventListener("close",()=>{comentando=null;$m("mural-comentarios").replaceChildren();comentarDe?.focus({preventScroll:true});comentarDe=null;});
  $m("mural-comentar").addEventListener("submit",e=>{
    e.preventDefault();const p=comentando, t=$m("mural-texto"), texto=t.value.trim();
    if(!p||!texto||somente||moderacao)return;
    acaoSeguro(e.currentTarget.querySelector("button"),async()=>{
      await api("POST",idUrl(p)+"/comentarios",{texto});
      if(comentando===p){t.value="";await listarComentarios(p);}
    },$m("mural-conversa-status"));
  });
})();
