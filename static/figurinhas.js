(() => {
"use strict";
const $=id=>document.getElementById(id),BASE="/api/figurinhas";
const form=$("fig-form"),foto=$("fig-foto"),consent=$("fig-consentimento"),galeria=$("fig-galeria"),escopo=$("fig-escopo");
let ativo=false,conta=null,geracao=0,pedido=0,timer=null,previaUrl=null,proximo=null,enviando=false,config=null;
let fotoAtual=null,arquivoPronto=null,vinculoFoto=null,cacheTimer=null;
const CACHE_FOTO="anotar-figurinha-rascunho-v1",PRAZO_FOTO=30*60*1000;
let adminConta=null,adminPedido=0,adminOcupado=false,rascunho=null,rascunhoTimer=null,alterandoRascunho=false;
const estilos=[...document.querySelectorAll('[data-fig-estilo]')];
function selecionarEstilo(v){const valor=["3d","cartoon","realista","caricatura"].includes(v)?v:"3d";$("fig-estilo").value=valor;for(const b of estilos)b.setAttribute("aria-pressed",String(b.dataset.figEstilo===valor));}
for(const b of estilos)b.addEventListener("click",()=>selecionarEstilo(b.dataset.figEstilo));
const texto=(id,t)=>{$(id).textContent=t||"";};
const node=(tag,t,cls)=>{const e=document.createElement(tag);if(t)e.textContent=t;if(cls)e.className=cls;return e;};
const chave=()=>crypto.randomUUID?crypto.randomUUID():Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
async function api(path,options={}){
 const r=await fetch(BASE+path,{credentials:"same-origin",cache:"no-store",...options});
 const j=await r.json().catch(()=>({}));
 if(!r.ok)throw Error(j.erro||j.mensagem||"Não foi possível concluir.");
 return j;
}
function post(path,obj){return api(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(obj)});}
function limparCacheFoto(){try{sessionStorage.removeItem(CACHE_FOTO);}catch{}clearTimeout(cacheTimer);}
function limparFoto(){
 fotoAtual=null;arquivoPronto=null;vinculoFoto=null;
 if(previaUrl)URL.revokeObjectURL(previaUrl);previaUrl=null;
 $("fig-foto-previa").removeAttribute("src");$("fig-foto-previa").hidden=true;
 texto("fig-foto-titulo","Escolher foto");$("fig-limpar").hidden=true;
}
window.figurinhasLimparSessao=()=>{limparCacheFoto();limparFoto();form.reset();selecionarEstilo("3d");};
function visualizarFoto(f,nome){
 if(previaUrl)URL.revokeObjectURL(previaUrl);
 fotoAtual=f;texto("fig-foto-titulo",nome||f.name||"Foto selecionada");$("fig-limpar").hidden=false;
 const im=$("fig-foto-previa");previaUrl=URL.createObjectURL(f);
 im.onload=()=>{im.hidden=false;};im.onerror=()=>{im.hidden=true;};im.src=previaUrl;
}
function dadosFoto(f){return new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(f);});}
function agendarLimpeza(vencimento){
 clearTimeout(cacheTimer);cacheTimer=setTimeout(()=>{limparCacheFoto();if(vinculoFoto){limparFoto();consent.checked=false;atualizarBotao();}},Math.max(0,vencimento-Date.now()));
}
function guardarFoto(id,dados,tipo,expressao,estilo){
 if(!conta?.id||!dados)return;
 const vence=Date.now()+PRAZO_FOTO;
 try{sessionStorage.setItem(CACHE_FOTO,JSON.stringify({uid:conta.id,cong:conta.congregacao?.id,id,dados,tipo,expressao,estilo,vence}));agendarLimpeza(vence);}catch{}
}
function recuperarFoto(r){
 if(fotoAtual)return;
 let c;try{c=JSON.parse(sessionStorage.getItem(CACHE_FOTO)||"null");}catch{limparCacheFoto();return;}
 if(!c)return;
 if(!r||c.id!==r.id||c.uid!==conta?.id||c.cong!==conta?.congregacao?.id||c.vence<=Date.now()||typeof c.dados!=="string"||c.dados.length>1_100_000){limparCacheFoto();return;}
 try{
  const m=/^data:(image\/jpeg|image\/png|image\/webp);base64,([A-Za-z0-9+/=]+)$/.exec(c.dados);
  if(!m)throw Error();
  const bytes=Uint8Array.from(atob(m[2]),s=>s.charCodeAt(0));
  arquivoPronto=new File([bytes],"foto-anterior."+({ "image/jpeg":"jpg","image/png":"png","image/webp":"webp"}[m[1]]),{type:m[1]});
  visualizarFoto(arquivoPronto,"Foto da geração anterior");vinculoFoto=r.id;consent.checked=true;
  const tipo=c.tipo==="animada"?"animada":"estatica";form.querySelector('[name="fig-tipo"][value="'+tipo+'"]').checked=true;
  $("fig-expressao").value=typeof c.expressao==="string"?c.expressao.slice(0,100):"";
  selecionarEstilo(c.estilo);
  agendarLimpeza(c.vence);
 }catch{limparCacheFoto();limparFoto();}
}
foto.addEventListener("change",()=>{
 limparFoto();limparCacheFoto();consent.checked=false;
 const f=foto.files?.[0];if(f)visualizarFoto(f);
 atualizarBotao();
});
function atualizarBotao(){
 const bloqueado=enviando||rascunho?.estado==="processando"||alterandoRascunho;
 $("fig-gerar").disabled=bloqueado||!config?.ativo||config.restantes!==null&&config.restantes<=0;
 $("fig-gerar").hidden=!!rascunho;
 $("fig-limpar").hidden=!!rascunho||!fotoAtual;
 $("fig-novamente").disabled=bloqueado||!config?.ativo||config.restantes!==null&&config.restantes<=0;
 $("fig-salvar").disabled=bloqueado;
 $("fig-cancelar").disabled=alterandoRascunho;
 foto.disabled=consent.disabled=enviando||rascunho?.estado==="processando";
 $("fig-expressao").disabled=foto.disabled;$("fig-estilo").disabled=foto.disabled;for(const b of estilos)b.disabled=foto.disabled;
 document.querySelectorAll('[name="fig-tipo"]').forEach(e=>e.disabled=foto.disabled);
}
function mostrarRascunho(r){
 clearTimeout(rascunhoTimer);rascunho=r||null;
 const box=$("fig-resultado"),im=$("fig-resultado-img");
 box.hidden=!rascunho;im.hidden=!r||r.estado!=="pronto";
 if(!r){im.removeAttribute("src");texto("fig-resultado-status","");atualizarBotao();return;}
 $("fig-salvar").hidden=r.estado!=="pronto";
 $("fig-novamente").hidden=r.estado==="processando";
 if(r.estado==="pronto"){
  const src=linkImagem(r.id);
  if(im.getAttribute("src")!==src)im.src=src;
  texto("fig-resultado-status",r.tipo==="animada"?"Figurinha animada pronta. Salva se gostaste!":"Figurinha pronta. Salva se gostaste!");
 }else if(r.estado==="processando"){
  im.removeAttribute("src");texto("fig-resultado-status","A IA está criando tua figurinha. Pode demorar um pouco…");
  const vez=geracao;rascunhoTimer=setTimeout(()=>carregarConfig(vez),3500);
 }else{im.removeAttribute("src");texto("fig-resultado-status",r.erro||"Não foi possível gerar. Podes tentar novamente.");}
 atualizarBotao();
}
$("fig-limpar").addEventListener("click",()=>{form.reset();selecionarEstilo("3d");limparFoto();limparCacheFoto();atualizarBotao();texto("fig-gerar-status","");});
$("fig-novamente").addEventListener("click",()=>{
 if(rascunho?.estado==="processando")return;
 if(!fotoAtual){texto("fig-resultado-status","A foto anterior não está mais disponível nesta aba. Seleciona a mesma foto uma vez para continuar.");return;}
 form.requestSubmit();
});
async function concluirRascunho(acao){
 const r=rascunho;if(!r||alterandoRascunho)return;
 alterandoRascunho=true;atualizarBotao();const vez=geracao;
 try{
  await post("/"+r.id+"/"+acao,{});
  if(ativo&&vez===geracao){
   mostrarRascunho(null);form.reset();selecionarEstilo("3d");limparFoto();limparCacheFoto();
   texto("fig-gerar-status",acao==="salvar"?"Figurinha salva na tua galeria.":"Prévia descartada.");
   await Promise.all([carregarConfig(vez),carregarGaleria()]);
  }
 }catch(e){if(ativo&&vez===geracao)texto("fig-resultado-status",e.message);}
 finally{alterandoRascunho=false;if(ativo)atualizarBotao();}
}
$("fig-salvar").addEventListener("click",()=>concluirRascunho("salvar"));
$("fig-cancelar").addEventListener("click",()=>concluirRascunho("cancelar"));
async function carregarConfig(vez){
 try{
  const r=await api("/config");if(!ativo||vez!==geracao)return;
  config=r;form.hidden=!r.ativo;
  texto("fig-disponibilidade",r.ativo?(r.restantes===null?"Escolhe uma foto para criar uma figurinha. Limite de gasto diário ativo.":r.restantes>0?"Escolhe uma foto para criar uma figurinha. "+r.restantes+" geração(ões) disponível(is) hoje." :(r.orcamento_atingido?"Orçamento diário atingido. Tenta amanhã ou fala com o Master.":"Limite diário atingido. Tenta amanhã.")):"A criação de figurinhas ainda não está liberada para tua conta.");
  if(vinculoFoto&&r.rascunho?.id!==vinculoFoto){limparFoto();limparCacheFoto();consent.checked=false;foto.value="";}
  recuperarFoto(r.rascunho);mostrarRascunho(r.rascunho);
 }catch(e){if(ativo&&vez===geracao){form.hidden=true;texto("fig-disponibilidade",e.message);}}
}
function linkImagem(id,fmt="webp",baixar=false){return BASE+"/"+Number(id)+"/imagem?formato="+fmt+(baixar?"&baixar=1":"");}
async function compartilhar(i){
 try{
  const r=await fetch(linkImagem(i,"webp"),{credentials:"same-origin",cache:"no-store"});
  if(!r.ok)throw Error("Figurinha indisponível.");
  const file=new File([await r.blob()],"figurinha-porto-alegre-"+i+".webp",{type:"image/webp"});
  if(navigator.share&&navigator.canShare?.({files:[file]})){await navigator.share({files:[file]});return;}
  const a=node("a");a.href=linkImagem(i,"webp",true);a.download=file.name;a.click();texto("fig-galeria-status","Arquivo baixado. Abre o WhatsApp para anexá-lo.");
 }catch(e){if(e.name!=="AbortError")texto("fig-galeria-status",e.message);}
}
function botao(t,fn,cls="ghost"){const b=node("button",t,cls);b.type="button";b.addEventListener("click",fn);return b;}
function cartao(r){
 const c=node("article",null,"fig-item");
 if(r.estado==="pronto"){
  const im=node("img");im.src=linkImagem(r.id);im.alt="Figurinha";im.loading="lazy";c.append(im);
  if(r.autor)c.append(node("p",r.autor));
  const a=node("div",null,"fig-acoes");
  const webp=node("a","WebP");webp.href=linkImagem(r.id,"webp",true);webp.setAttribute("aria-label","Baixar figurinha WebP");
  a.append(webp);
  if(r.tipo!=="animada"){const png=node("a","PNG");png.href=linkImagem(r.id,"png",true);png.setAttribute("aria-label","Baixar figurinha PNG");a.append(png);}
  const share=botao("WhatsApp",()=>compartilhar(r.id),"ghost");share.setAttribute("aria-label","Compartilhar no WhatsApp");share.title="Compartilhar no WhatsApp";share.style.fontSize=".76rem";share.style.minHeight="36px";share.style.padding=".3rem .55rem";
  a.append(share);c.append(a);
 }else{c.append(node("p",r.estado==="processando"?"Criando tua figurinha…":r.erro||"Geração não concluída."));if(r.autor)c.append(node("p",r.autor));}
 if(r.estado!=="processando"){
  const del=botao("",async()=>{
   if(!await (window.confirmarAnotar?window.confirmarAnotar("Excluir figurinha?","A figurinha será removida da galeria.","Excluir"):Promise.resolve(confirm("Excluir figurinha?"))))return;
   try{await post("/"+r.id+"/excluir",{confirmar:true});carregarGaleria();carregarConfig(geracao);}
   catch(e){texto("fig-galeria-status",e.message);}
  },"fig-icone");
  del.setAttribute("aria-label","Excluir figurinha");del.title="Excluir figurinha";
  del.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6h18M8 6V3h8v3m3 0-1 15H6L5 6m3 4v7m4-7v7m4-7v7"/></svg>';
  c.append(del);
 }
 return c;
}
async function carregarGaleria(mais=false){
 if(!ativo)return;clearTimeout(timer);const vez=geracao,ordem=++pedido;
 try{
  const q=new URLSearchParams({escopo:conta?.tipo==="master"?escopo.value:"minhas"});
  if(mais&&proximo)q.set("antes",String(proximo));
  const r=await api("?"+q);if(!ativo||vez!==geracao||ordem!==pedido)return;
  if(!mais)galeria.replaceChildren();
  for(const i of r.itens||[])galeria.append(cartao(i));
  proximo=r.proximo;$("fig-mais").hidden=!proximo;
  texto("fig-galeria-status",galeria.childElementCount?"":"Ainda não há figurinhas.");
  if((r.itens||[]).some(i=>i.estado==="processando")){
   timer=setTimeout(()=>{carregarGaleria();carregarConfig(geracao);},3500);
  }
 }catch(e){if(ativo&&vez===geracao)texto("fig-galeria-status",e.message);}
}
$("fig-mais").addEventListener("click",()=>carregarGaleria(true));
$("fig-atualizar").addEventListener("click",()=>{carregarConfig(geracao);carregarGaleria();});
escopo.addEventListener("change",()=>{document.querySelector(".fig-galeria-head h3").textContent=escopo.value==="todas"?"Todas as figurinhas":"Minha galeria";carregarGaleria();});
window.figurinhasAbrir=eu=>{
 conta=eu;ativo=true;geracao++;pedido++;form.hidden=true;config=null;form.reset();selecionarEstilo("3d");limparFoto();mostrarRascunho(null);
 galeria.replaceChildren();escopo.hidden=eu?.tipo!=="master";escopo.value="minhas";
 document.querySelector(".fig-galeria-head h3").textContent="Minha galeria";
 texto("fig-disponibilidade","Carregando…");texto("fig-gerar-status","");texto("fig-galeria-status","");
 carregarConfig(geracao);carregarGaleria();
};
window.figurinhasFechar=()=>{
 if(!ativo)return;ativo=false;conta=null;config=null;geracao++;pedido++;clearTimeout(timer);clearTimeout(rascunhoTimer);mostrarRascunho(null);
 limparFoto();form.reset();selecionarEstilo("3d");form.hidden=true;galeria.replaceChildren();texto("fig-gerar-status","");
};
async function prepararFoto(file){
 const heic=/\.hei[cf]$/i.test(file.name)||/^image\/hei[cf]$/i.test(file.type);
 if(!heic&&file.size<=750*1024)return file;
 let bitmap,url,cv;
 try{
  try{bitmap=await createImageBitmap(file,{imageOrientation:"from-image"});}
  catch{url=URL.createObjectURL(file);bitmap=new Image();bitmap.src=url;await bitmap.decode();}
  const fator=Math.min(1,1536/Math.max(bitmap.width,bitmap.height));
  cv=document.createElement("canvas");cv.width=Math.round(bitmap.width*fator);cv.height=Math.round(bitmap.height*fator);
  const ctx=cv.getContext("2d");ctx.fillStyle="#fff";ctx.fillRect(0,0,cv.width,cv.height);ctx.drawImage(bitmap,0,0,cv.width,cv.height);
  for(const q of [.92,.85,.76,.65,.50]){
   const blob=await new Promise(r=>cv.toBlob(r,"image/jpeg",q));
   if(blob&&blob.size<=750*1024)return new File([blob],"foto.jpg",{type:"image/jpeg"});
  }
  throw Error();
 }catch{throw Error("Não consegui preparar esta foto. Tenta usar uma foto JPG ou PNG menor.");}
 finally{bitmap?.close?.();if(url)URL.revokeObjectURL(url);if(cv)cv.width=cv.height=1;}
}
form.addEventListener("submit",async e=>{
 e.preventDefault();if(enviando||alterandoRascunho||rascunho?.estado==="processando"||!ativo||!config?.ativo||config.restantes!==null&&config.restantes<=0)return;
 const f=fotoAtual;if(!f||!consent.checked)return texto("fig-gerar-status","Escolhe uma foto e confirma a autorização.");
 const tipo=form.querySelector("[name=fig-tipo]:checked")?.value||"estatica",expressao=$("fig-expressao").value.trim(),estilo=$("fig-estilo").value;
 if(f.size>12*1024*1024)return texto("fig-gerar-status","A foto pode ter no máximo 12 MB.");
 enviando=true;atualizarBotao();const vez=geracao;texto("fig-gerar-status","Preparando foto…");
 try{
  const arquivo=arquivoPronto||await prepararFoto(f);
  let dados=null;try{dados=await dadosFoto(arquivo);}catch{}
  if(!ativo||vez!==geracao)return;
  const body=new FormData();body.append("foto",arquivo);body.append("consentimento","sim");body.append("chave",chave());body.append("tipo",tipo);body.append("expressao",expressao);body.append("estilo",estilo);
  const r=await api("/gerar",{method:"POST",headers:{"X-Anotar-Figurinha":"1"},body});
  if(!ativo||vez!==geracao)return;
  arquivoPronto=arquivo;vinculoFoto=r.id;guardarFoto(r.id,dados,tipo,expressao,estilo);
  mostrarRascunho({id:r.id,estado:r.estado,tipo:tipo});texto("fig-gerar-status","Figurinha em preparação. Salva a prévia quando estiver pronta.");
  await carregarConfig(vez);
 }catch(err){if(ativo&&vez===geracao)texto("fig-gerar-status",err.message);}
 finally{enviando=false;if(ativo)atualizarBotao();}
});
const admin=$("fig-admin");
function adminEstado(r){
 texto("fig-admin-chave-estado",r.chave_configurada?"Chave da IA cadastrada (criptografada).":"Nenhuma chave da IA cadastrada.");
 const modelos=$("fig-admin-modelo");modelos.replaceChildren(...r.modelos.map(m=>new Option(m,m)));
 modelos.value=r.modelo;$("fig-admin-qualidade").value=r.qualidade;$("fig-admin-prompt").value=r.prompt;
 $("fig-admin-acesso").value=r.acesso;$("fig-admin-ativo").checked=r.ativo;
 $("fig-admin-usuario").value=r.limite_usuario;$("fig-admin-total").value=r.limite_total;
 $("fig-admin-gasto").value=(r.limite_gasto_centavos/100).toFixed(2);
 const usd=n=>new Intl.NumberFormat("pt-BR",{style:"currency",currency:"USD",currencyDisplay:"code",minimumFractionDigits:2,maximumFractionDigits:4}).format(n);
 texto("fig-admin-orcamento","Gasto estimado hoje: "+usd(r.gasto_estimado_micro/1e6)+" · Reserva/pendências: "+usd(r.reservado_micro/1e6)+" · Disponível: "+usd(Math.max(0,r.limite_gasto_centavos/100-(r.gasto_estimado_micro+r.reservado_micro)/1e6)));

 $("fig-admin-chave").value="";$("fig-admin-remover").checked=false;
 texto("fig-admin-uso","Gerações hoje: "+r.geracoes_hoje+(r.limite_total?" / "+r.limite_total:" (sem teto por quantidade)")+" · API cobrada por geração.");
}
async function carregarAdmin(){
 if(adminConta?.tipo!=="master"){admin.hidden=true;return;}
 const vez=++adminPedido;
 try{const r=await api("/admin");if(vez!==adminPedido||adminConta?.tipo!=="master")return;adminEstado(r);admin.hidden=false;}
 catch(e){if(vez===adminPedido){admin.hidden=false;texto("fig-admin-chave-estado",e.message);}}
}
window.figurinhasAdminAbrir=eu=>{adminConta=eu;admin.hidden=true;texto("fig-admin-status","");carregarAdmin();};
window.figurinhasAdminFechar=()=>{adminPedido++;adminConta=null;admin.hidden=true;admin.open=false;$("fig-admin-chave").value="";};
function adminTravar(sim){adminOcupado=sim;$("fig-admin-teste").disabled=$("fig-admin-salvar").disabled=sim;}
$("fig-admin-form").addEventListener("submit",async e=>{
 e.preventDefault();if(adminOcupado||adminConta?.tipo!=="master")return;adminTravar(true);
 const vez=adminPedido;
 try{
  const r=await post("/admin",{
   api_key:$("fig-admin-chave").value.trim(),remover_chave:$("fig-admin-remover").checked,
   modelo:$("fig-admin-modelo").value,qualidade:$("fig-admin-qualidade").value,prompt:$("fig-admin-prompt").value,
   acesso:$("fig-admin-acesso").value,ativo:$("fig-admin-ativo").checked,limite_usuario:+$("fig-admin-usuario").value,limite_total:+$("fig-admin-total").value,limite_gasto_centavos:Math.round(Number($("fig-admin-gasto").value)*100)
  });
  if(adminPedido===vez){adminEstado(r);texto("fig-admin-status","Configuração salva.");}
 }catch(e){if(adminPedido===vez)texto("fig-admin-status",e.message);}
 finally{$("fig-admin-chave").value="";adminTravar(false);}
});
$("fig-admin-teste").addEventListener("click",async()=>{
 if(adminOcupado||adminConta?.tipo!=="master")return;adminTravar(true);
 const vez=adminPedido;texto("fig-admin-status","Testando conexão…");
 try{const r=await post("/admin/testar",{api_key:$("fig-admin-chave").value.trim(),modelo:$("fig-admin-modelo").value});
  if(adminPedido===vez)texto("fig-admin-status",r.mensagem+" Nenhuma imagem foi gerada.");
 }catch(e){if(adminPedido===vez)texto("fig-admin-status",e.message);}
 finally{adminTravar(false);}
});
})();