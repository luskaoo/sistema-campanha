(() => {
"use strict";
const $=id=>document.getElementById(id),BASE="/api/figurinhas";
const form=$("fig-form"),foto=$("fig-foto"),consent=$("fig-consentimento"),galeria=$("fig-galeria"),escopo=$("fig-escopo");
const filtroUsuario=$("fig-usuario"),blocoFiltro=$("fig-galeria-filtro");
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
function guardarFoto(id,dados,tipo,expressao,estilo,mascotes){
 if(!conta?.id||!dados)return;
 const vence=Date.now()+PRAZO_FOTO;
 try{sessionStorage.setItem(CACHE_FOTO,JSON.stringify({uid:conta.id,cong:conta.congregacao?.id,id,dados,tipo,expressao,estilo,mascotes,vence}));agendarLimpeza(vence);}catch{}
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
  selecionarEstilo(c.estilo);for(const b of form.querySelectorAll("[name=fig-mascotes]"))b.checked=Array.isArray(c.mascotes)&&c.mascotes.includes(b.value);
  agendarLimpeza(c.vence);
 }catch{limparCacheFoto();limparFoto();}
}
foto.addEventListener("change",()=>{
 limparFoto();limparCacheFoto();consent.checked=false;
 const f=foto.files?.[0];if(f)visualizarFoto(f);
 atualizarBotao();
});
const aguardandoGeracao=r=>["fila","processando"].includes(r?.estado);
function atualizarBotao(){
 const bloqueado=enviando||aguardandoGeracao(rascunho)||alterandoRascunho;
 $("fig-gerar").disabled=bloqueado||!config?.ativo||config.restantes!==null&&config.restantes<=0;
 $("fig-gerar").hidden=!!rascunho;
 $("fig-limpar").hidden=!!rascunho||!fotoAtual;
 $("fig-novamente").disabled=bloqueado||!config?.ativo||config.restantes!==null&&config.restantes<=0;
 $("fig-salvar").disabled=bloqueado;
 $("fig-cancelar").disabled=alterandoRascunho;
 foto.disabled=consent.disabled=enviando||aguardandoGeracao(rascunho);
 $("fig-expressao").disabled=foto.disabled;$("fig-estilo").disabled=foto.disabled;for(const b of estilos)b.disabled=foto.disabled;for(const b of form.querySelectorAll("[name=fig-mascotes]"))b.disabled=foto.disabled;
 document.querySelectorAll('[name="fig-tipo"]').forEach(e=>e.disabled=foto.disabled);
}
function progresso(id,etapa,rotulo){
 const bar=$(id);bar.hidden=!etapa;
 bar.dataset.etapa=etapa||"";bar.setAttribute("aria-valuetext",rotulo||"");
 if(etapa==="pronto")bar.setAttribute("aria-valuenow","100");else bar.removeAttribute("aria-valuenow");
}
function mostrarRascunho(r){
 clearTimeout(rascunhoTimer);rascunho=r||null;
 const box=$("fig-resultado"),im=$("fig-resultado-img");
 box.hidden=!rascunho;im.hidden=!r||r.estado!=="pronto";
 if(r?.estado==="pronto")progresso("fig-resultado-progresso","pronto","Figurinha pronta");
 else if(aguardandoGeracao(r))progresso("fig-resultado-progresso",r.em_fila?"fila":"gerando",r.em_fila?"Posição na fila: "+(r.posicao_fila||1):"Gerando figurinha");
 else progresso("fig-resultado-progresso",null);
 if(!r){im.removeAttribute("src");texto("fig-resultado-status","");atualizarBotao();return;}
 $("fig-salvar").hidden=r.estado!=="pronto";
 $("fig-novamente").hidden=aguardandoGeracao(r);
 if(r.estado==="pronto"){
  const src=linkImagem(r.id);
  if(im.getAttribute("src")!==src)im.src=src;
  texto("fig-resultado-status",r.tipo==="animada"?"Figurinha animada pronta. Salva se gostaste!":"Figurinha pronta. Salva se gostaste!");
 }else if(aguardandoGeracao(r)){
  im.removeAttribute("src");texto("fig-resultado-status",r.em_fila?("Tua figurinha está na fila. Posição: "+(r.posicao_fila||1)+". Podes sair desta tela; o pedido continua aguardando."):"A IA está criando tua figurinha. Pode demorar um pouco.");
  const vez=geracao;rascunhoTimer=setTimeout(()=>carregarConfig(vez),3500);
 }else{im.removeAttribute("src");texto("fig-resultado-status",r.erro||"Não foi possível gerar. Podes tentar novamente.");}
 atualizarBotao();
}
$("fig-limpar").addEventListener("click",()=>{form.reset();selecionarEstilo("3d");limparFoto();limparCacheFoto();atualizarBotao();texto("fig-gerar-status","");});
$("fig-novamente").addEventListener("click",()=>{
 if(aguardandoGeracao(rascunho))return;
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
function linkImagem(id){return BASE+"/"+Number(id)+"/imagem";}
const iconesGaleria={
 whats:'<path d="M20.5 11.8a8.6 8.6 0 0 1-8.7 8.6 8.8 8.8 0 0 1-4.1-1L3 21l1.6-4.4A8.6 8.6 0 1 1 20.5 11.8Z"/><path d="M8.3 7.8c.4-.3.7-.2 1 .1l1.2 1.9c.3.4.1.6-.3 1l-.4.4c.8 1.6 1.7 2.5 3.3 3.2l.5-.5c.3-.3.6-.4.9-.2l1.8 1.1c.4.3.3.5.2.9-.2 1-.9 1.5-2 1.4-3.8-.4-7.5-4-7.8-7.4-.1-.9.3-1.5.9-1.9Z"/>',
 mural:'<path d="M4 5h16a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1Z"/><path d="M3 16l5-5 4 4 3-3 6 6M18 2v6m-3-3h6"/><circle cx="8" cy="8" r="1"/>',
 compartilhar:'<circle cx="18" cy="5" r="3"/><circle cx="6" cy="12" r="3"/><circle cx="18" cy="19" r="3"/><path d="m8.7 10.5 6.6-4m-6.6 7 6.6 4"/>',
 transferir:'<path d="M4 7h14m-4-4 4 4-4 4M20 17H6m4-4-4 4 4 4"/>',
 excluir:'<path d="M3 6h18M8 6V3h8v3m3 0-1 15H6L5 6m3 4v7m4-7v7m4-7v7"/>'
};
function botao(t,fn,cls="ghost"){const b=node("button",t,cls);b.type="button";b.addEventListener("click",fn);return b;}
function acaoGaleria(nome,rotulo,fn){const b=botao("",fn,"fig-icone fig-acao-"+nome);b.title=rotulo;b.setAttribute("aria-label",rotulo);b.innerHTML='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+iconesGaleria[nome]+'</svg>';return b;}
const exportDlg=$("fig-exportar"), exportOpcoes=$("fig-exportar-opcoes");
let exportVez=0,waPoll=null;
$("fig-exportar-x").onclick=()=>exportDlg.close();
exportDlg.addEventListener("close",()=>{exportVez++;clearTimeout(waPoll);exportOpcoes.replaceChildren();});
function consultarPedido(h,vez){
 clearTimeout(waPoll);
 if(vez!==exportVez||!exportDlg.open)return;
 waPoll=setTimeout(async()=>{
  if(vez!==exportVez||!exportDlg.open)return;
  try{
   const r=await api("/whatsapp/pedido/"+encodeURIComponent(h));
   if(vez!==exportVez||!exportDlg.open)return;
   if(r.estado==="aceito")texto("fig-exportar-status","A Meta aceitou o envio. Confere a conversa com FGC Tecnologia.");
   else if(["falhou","cancelado","expirado"].includes(r.estado))texto("fig-exportar-status",r.erro||"Não foi possível enviar. Fecha e tenta novamente.");
   else consultarPedido(h,vez);
  }catch{if(vez===exportVez)texto("fig-exportar-status","Não consegui conferir o envio. Confere o WhatsApp.");}
 },2500);
}
function receberOficial(item,p,vez){
 if(vez!==exportVez||!exportDlg.open)return;
 exportOpcoes.replaceChildren();texto("fig-exportar-titulo","Quer receber tua figurinha do Anotar?");texto("fig-exportar-texto","A FGC Tecnologia envia a figurinha original ao WhatsApp do teu próprio cadastro.");
 const formwa=node("form",null,"field"),label=node("label","Teu número de WhatsApp");
 const tel=node("input");tel.type="tel";tel.inputMode="tel";tel.autocomplete="tel";tel.required=true;tel.maxLength=30;tel.id="fig-whatsapp-numero";label.htmlFor=tel.id;
 tel.value=p.telefone?"+"+p.telefone:p.sugerido?"+"+p.sugerido:"";tel.readOnly=!!p.bloqueado;
 const nota=node("small",p.bloqueado?"Usa o telefone vinculado ao teu cadastro. Para corrigir, fala com o Master.":"Inclui DDD e número. Para celular brasileiro, o sistema completa +55 e o nono dígito.");
 const consentir=node("label",null,"sn consentir"),checkbox=node("input");checkbox.type="checkbox";checkbox.required=true;
 consentir.append(checkbox,node("span","Confirmo que este WhatsApp é meu e autorizo a FGC Tecnologia a enviar a figurinha solicitada."));
 const submit=node("button","Receber figurinha","send");submit.type="submit";formwa.append(label,tel,nota,consentir,submit);exportOpcoes.append(formwa);
 formwa.addEventListener("submit",async e=>{
  e.preventDefault();if(submit.disabled||!checkbox.checked)return;submit.disabled=true;texto("fig-exportar-status","Preparando solicitação.");
  try{
   await post("/whatsapp/perfil",{telefone:tel.value,confirmar:true});
   const r=await post("/whatsapp/solicitar",{item,confirmar:true});
   if(vez!==exportVez||!exportDlg.open)return;
   formwa.remove();
   if(r.url){
     const a=node("a","Abrir WhatsApp e enviar solicitação","send");a.href=r.url;a.target="_blank";a.rel="noopener noreferrer";exportOpcoes.append(a);
     texto("fig-exportar-status","Envia a mensagem que abrir na conversa FGC Tecnologia para receber tua figurinha. O código vale 15 minutos.");
   }else texto("fig-exportar-status","Enviando a figurinha para teu número.");
   consultarPedido(r.pedido,vez);
  }catch(e){if(vez===exportVez)texto("fig-exportar-status",e.message);submit.disabled=false;}
 });
}
async function abrirEnvioWhatsApp(r){
 if(exportDlg.open||(!r.meu&&!r.compartilhada))return;
 const vez=++exportVez;
 texto("fig-exportar-titulo","Quer receber tua figurinha do Anotar?");
 texto("fig-exportar-texto","A FGC Tecnologia envia a figurinha original ao WhatsApp do teu próprio cadastro.");
 texto("fig-exportar-status","Preparando solicitação.");exportOpcoes.replaceChildren();exportDlg.showModal();
 try{
  const p=await api("/whatsapp/perfil");if(vez!==exportVez||!exportDlg.open)return;
  if(!p.disponivel){texto("fig-exportar-status","O envio pelo WhatsApp ainda não está liberado para tua conta.");return;}
  texto("fig-exportar-status","");receberOficial(r.id,p,vez);
 }catch(e){if(vez===exportVez&&exportDlg.open)texto("fig-exportar-status",e.message);}
}
async function publicarMural(r,botao){
 if(!ativo||!conta||!r.meu||botao.disabled)return;
 botao.disabled=true;const vez=geracao,uid=conta.id,cid=conta.congregacao?.id;
 const local=botao.closest('.fig-item').querySelector('.fig-acao-status');
 const estado=t=>{local.textContent=t;local.hidden=!t;texto("fig-galeria-status",t);};
 const atual=()=>ativo&&vez===geracao&&conta?.id===uid&&conta?.congregacao?.id===cid;
 try{
  const sim=await (window.confirmarAnotar?window.confirmarAnotar("Publicar no Mural?","A figurinha ficará visível aos participantes da tua congregação. Confirma que tens autorização das pessoas retratadas para publicar.","Publicar"):Promise.resolve(confirm("Publicar no Mural da congregação?")));
  if(!sim||!atual())return;
  const foto=await fetch(linkImagem(r.id),{credentials:"same-origin",cache:"no-store"});if(!foto.ok)throw Error("Figurinha indisponível.");const blob=await foto.blob();if(!atual())return;
  const resp=await fetch("/api/mural",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"image/webp","X-Mural-Tipo":"figurinha"},body:blob});
  const j=await resp.json().catch(()=>({}));if(!resp.ok)throw Error(j.erro||"Não consegui publicar a figurinha.");if(atual())estado("Figurinha enviada para o Mural. Aguarda a preparação.");
 }catch(e){if(atual())estado(e.message);}finally{botao.disabled=false;}
}
async function transferirFigurinha(r){
 if(!ativo||conta?.tipo!=="master"||exportDlg.open)return;
 const vez=++exportVez,sessao=geracao;
 const atual=()=>ativo&&sessao===geracao&&vez===exportVez&&exportDlg.open&&conta?.tipo==="master";
 texto("fig-exportar-titulo","Transferir figurinha");texto("fig-exportar-texto","Escolhe quem vai receber. A figurinha sai da galeria atual e continua visível ao Master em Todas as figurinhas.");
 texto("fig-exportar-status","Carregando usuários.");exportOpcoes.replaceChildren();exportDlg.showModal();
 try{
  const dados=await api("/"+r.id+"/destinatarios");if(!atual())return;
  if(dados.proprietario!==r.proprietario){texto("fig-exportar-status","A figurinha mudou de dono. Atualiza a galeria.");return;}
  if(!dados.usuarios.length){texto("fig-exportar-status","Nenhum outro usuário ativo desta congregação.");return;}
  const f=node("form",null,"field"),label=node("label","Destinatário"),sel=node("select");sel.id="fig-transferir-destino";sel.required=true;label.htmlFor=sel.id;
  const busca=node("input");busca.type="search";busca.placeholder="Buscar por nome";busca.setAttribute("aria-label","Buscar destinatário");
  function filtrar(){const anterior=sel.value,normalizar=t=>t.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();sel.replaceChildren();const vazio=node("option","Seleciona um usuário");vazio.value="";sel.append(vazio);for(const u of dados.usuarios.filter(u=>normalizar(u.nome).includes(normalizar(busca.value)))){const o=node("option",u.nome);o.value=String(u.id);sel.append(o);}if([...sel.options].some(o=>o.value===anterior))sel.value=anterior;}
  busca.addEventListener("input",filtrar);filtrar();
  const autorizar=node("label",null,"sn consentir"),check=node("input");check.type="checkbox";check.required=true;autorizar.append(check,node("span","Confirmo que tenho autorização das pessoas retratadas para entregar esta figurinha ao destinatário."));
  const submit=node("button","Transferir","send");submit.type="submit";f.append(label,busca,sel,autorizar,submit);exportOpcoes.append(f);texto("fig-exportar-status","");
  f.addEventListener("submit",async e=>{e.preventDefault();if(!atual()||submit.disabled||!sel.value||!check.checked)return;submit.disabled=true;
   try{const d=await post("/"+r.id+"/transferir",{destinatario:Number(sel.value),proprietario:r.proprietario,confirmar:true});if(!atual())return;exportDlg.close();await carregarGaleria();if(ativo&&sessao===geracao)texto("fig-galeria-status","Figurinha transferida para "+d.destinatario+".");}
   catch(err){if(atual()){texto("fig-exportar-status",err.message);submit.disabled=false;}}
  });
 }catch(err){if(atual())texto("fig-exportar-status",err.message);}
}
async function compartilharFigurinha(r){
 if(!ativo||!r.meu||!r.pode_compartilhar||exportDlg.open)return;
 const vez=++exportVez,sessao=geracao;
 const atual=()=>ativo&&sessao===geracao&&vez===exportVez&&exportDlg.open;
 texto("fig-exportar-titulo","Compartilhar figurinha");
 texto("fig-exportar-texto","Escolhe quem pode receber esta figurinha. Ela continua na tua galeria e pode ser retirada a qualquer momento; cópias já recebidas no WhatsApp não são apagadas.");
 texto("fig-exportar-status","Carregando usuários…");exportOpcoes.replaceChildren();exportDlg.showModal();
 try{
  const d=await api("/"+r.id+"/compartilhar");if(!atual())return;
  const iniciais=new Set(d.selecionados),selecionados=new Set(d.selecionados),f=node("form",null,"field");
  const busca=node("input");busca.type="search";busca.placeholder="Buscar por nome";busca.setAttribute("aria-label","Buscar usuário para compartilhar");
  const lista=node("div",null,"fig-share-list"),estado=node("p",null,"resumo"),botoes=node("div",null,"fig-abas");
  const todos=botao("Compartilhar com todos",()=>{for(const u of d.usuarios)selecionados.add(u.id);render();});
  const limpar=botao("Desmarcar todos",()=>{selecionados.clear();render();});
  botoes.append(todos,limpar);
  const consentir=node("label",null,"fig-share-consent"),check=node("input");check.type="checkbox";
  consentir.append(check,node("span","Confirmo que as pessoas retratadas autorizaram compartilhar com os usuários selecionados, que poderão receber a figurinha no WhatsApp."));
  const salvar=node("button","Salvar compartilhamento","send");salvar.type="submit";
  const normalizar=t=>t.normalize("NFD").replace(/[̀-ͯ]/g,"").toLowerCase();
  function render(){
   lista.replaceChildren();
   for(const u of d.usuarios.filter(u=>normalizar(u.nome).includes(normalizar(busca.value)))){
    const l=node("label",null,"fig-share-person"),cb=node("input");cb.type="checkbox";cb.checked=selecionados.has(u.id);cb.value=u.id;
    cb.onchange=()=>{if(cb.checked)selecionados.add(u.id);else selecionados.delete(u.id);resumo();};
    l.append(cb,node("span",u.nome));lista.append(l);
   }
   if(!lista.childElementCount)lista.append(node("p","Nenhum usuário encontrado.","resumo"));
   resumo();
  }
  function resumo(){
   const n=selecionados.size,novos=[...selecionados].some(id=>!iniciais.has(id));
   estado.textContent=n+(n===1?" pessoa selecionada":" pessoas selecionadas");
   consentir.hidden=!novos;check.required=novos;
   salvar.textContent=n?"Salvar compartilhamento":"Retirar compartilhamento";
   todos.disabled=!d.usuarios.length||n===d.usuarios.length;limpar.disabled=!n;
  }
  busca.oninput=render;f.append(botoes,busca,lista,estado,consentir,salvar);exportOpcoes.append(f);render();texto("fig-exportar-status","");
  f.addEventListener("submit",async e=>{
   e.preventDefault();if(!atual()||salvar.disabled)return;salvar.disabled=true;
   try{
    const r2=await post("/"+r.id+"/compartilhar",{modo:"usuarios",usuarios:[...selecionados],revisao:d.revisao,confirmar:true,consentimento:check.checked});
    if(!atual())return;exportDlg.close();await carregarGaleria();if(ativo&&sessao===geracao)texto("fig-galeria-status",r2.total?"Compartilhamento salvo.":"Compartilhamento retirado.");
   }catch(err){if(atual()){texto("fig-exportar-status",err.message);salvar.disabled=false;}}
  });
 }catch(err){if(atual())texto("fig-exportar-status",err.message);}
}
function cartao(r){
 const c=node("article",null,"fig-item"),a=node("div",null,"fig-acoes");
 if(r.estado==="pronto"){
  const im=node("img");im.src=linkImagem(r.id);im.alt="Figurinha";im.loading="lazy";c.append(im);
  if(r.autor)c.append(node("p",r.compartilhada?"Compartilhada por "+r.autor:r.autor));
  if(r.meu||r.compartilhada)a.append(acaoGaleria("whats","Enviar pelo WhatsApp",()=>abrirEnvioWhatsApp(r)));
  if(r.meu){const mural=acaoGaleria("mural","Publicar no Mural",()=>publicarMural(r,mural));a.append(mural);if(r.pode_compartilhar){a.append(acaoGaleria("compartilhar","Compartilhar figurinha",()=>compartilharFigurinha(r)));if(r.compartilhamentos)c.append(node("small","Compartilhada com "+r.compartilhamentos+(r.compartilhamentos===1?" pessoa":" pessoas"),"fig-compartilhada-meta"));}}
  if(!r.compartilhada&&conta?.tipo==="master"&&r.salvo&&r.proprietario)a.append(acaoGaleria("transferir","Transferir figurinha",()=>transferirFigurinha(r)));
 }else{c.append(node("p",aguardandoGeracao(r)?(r.em_fila?"Na fila · posição "+(r.posicao_fila||1):"Criando tua figurinha."):r.erro||"Geração não concluída."));if(r.autor)c.append(node("p",r.autor));}
 if(!r.compartilhada&&!aguardandoGeracao(r)){
  a.append(acaoGaleria("excluir","Excluir figurinha",async()=>{
   if(!await (window.confirmarAnotar?window.confirmarAnotar("Excluir figurinha?","A figurinha será removida da galeria. Uma cópia publicada no Mural permanece lá.","Excluir"):Promise.resolve(confirm("Excluir figurinha?"))))return;
   try{await post("/"+r.id+"/excluir",{confirmar:true});carregarGaleria();carregarConfig(geracao);}
   catch(e){texto("fig-galeria-status",e.message);}
  }));
 }
 if(a.childElementCount){a.style.setProperty("--acoes",a.childElementCount);c.append(a);if(r.meu&&r.estado==="pronto"){const status=node("small",null,"resumo fig-acao-status");status.hidden=true;status.setAttribute("role","status");c.append(status);}}return c;
}
function atualizarFiltroUsuarios(usuarios,selecionado){
 const nomeAnterior=filtroUsuario.selectedOptions[0]?.textContent||"Usuário selecionado";
 const opcoes=[new Option("Todos os usuários","")];
 for(const u of usuarios)opcoes.push(new Option(u.nome+" ("+u.total+")",String(u.id)));
 if(selecionado&&!usuarios.some(u=>String(u.id)===selecionado))
  opcoes.push(new Option(nomeAnterior.replace(/ \(\d+\)$/,"")+" (0)",selecionado));
 filtroUsuario.replaceChildren(...opcoes);filtroUsuario.value=selecionado;
}
function limparGaleriaFiltro(){
 proximo=null;$("fig-mais").hidden=true;galeria.replaceChildren();texto("fig-galeria-total","");texto("fig-galeria-status","Carregando.");
}
async function carregarGaleria(mais=false){
 if(!ativo||mais&&!proximo)return;clearTimeout(timer);const vez=geracao,ordem=++pedido;
 const todas=conta?.tipo==="master"&&escopo.value==="todas",compartilhadas=escopo.value==="compartilhadas",usuario=todas?filtroUsuario.value:"";
 try{
  const q=new URLSearchParams({escopo:todas?"todas":compartilhadas?"compartilhadas":"minhas"});
  if(usuario)q.set("usuario",usuario);
  if(mais&&proximo)q.set("antes",String(proximo));
  const r=await api("?"+q);if(!ativo||vez!==geracao||ordem!==pedido)return;
  if(!mais)galeria.replaceChildren();
  for(const i of r.itens||[])galeria.append(cartao(i));
  proximo=r.proximo;$("fig-mais").hidden=!proximo;
  if(todas&&Array.isArray(r.usuarios))atualizarFiltroUsuarios(r.usuarios,usuario);
  const total=Number.isSafeInteger(r.total)?r.total:null;
  texto("fig-galeria-total",total===null?"":"Total: "+total+(total===1?" figurinha":" figurinhas")+(usuario&&Number.isSafeInteger(r.total_geral)?" de "+r.total_geral:""));
  texto("fig-galeria-status",galeria.childElementCount?"":compartilhadas?"Ainda não há figurinhas compartilhadas contigo.":"Ainda não há figurinhas.");
  if((r.itens||[]).some(aguardandoGeracao)){
   timer=setTimeout(()=>{carregarGaleria();carregarConfig(geracao);},3500);
  }
 }catch(e){if(ativo&&vez===geracao&&ordem===pedido)texto("fig-galeria-status",e.message);}
}
$("fig-mais").addEventListener("click",()=>carregarGaleria(true));
$("fig-atualizar").addEventListener("click",()=>{carregarConfig(geracao);carregarGaleria();});
function mostrarAbas(){
 const master=conta?.tipo==="master",todas=master&&escopo.value==="todas";
 for(const b of document.querySelectorAll("[data-fig-aba]")){b.hidden=b.dataset.figAba==="todas"&&!master;b.setAttribute("aria-pressed",String(b.dataset.figAba===escopo.value));}
 document.querySelector(".fig-galeria-head h3").textContent=todas?"Todas as figurinhas":escopo.value==="compartilhadas"?"Compartilhadas comigo":"Minhas figurinhas";
 blocoFiltro.hidden=!todas;
}
function mudarAba(aba){
 if(aba==="todas"&&conta?.tipo!=="master")return;
 escopo.value=aba;mostrarAbas();filtroUsuario.replaceChildren(new Option("Todos os usuários",""));
 limparGaleriaFiltro();carregarGaleria();
}
escopo.addEventListener("change",()=>mudarAba(escopo.value));
for(const b of document.querySelectorAll("[data-fig-aba]"))b.onclick=()=>mudarAba(b.dataset.figAba);
filtroUsuario.addEventListener("change",()=>{limparGaleriaFiltro();carregarGaleria();});
window.figurinhasAbrir=eu=>{
 conta=eu;ativo=true;geracao++;pedido++;form.hidden=true;config=null;form.reset();selecionarEstilo("3d");limparFoto();mostrarRascunho(null);
 const master=eu?.tipo==="master";
 limparGaleriaFiltro();escopo.hidden=true;escopo.value=master?"todas":"minhas";mostrarAbas();filtroUsuario.replaceChildren(new Option("Todos os usuários",""));
 texto("fig-disponibilidade","Carregando…");texto("fig-gerar-status","");texto("fig-galeria-status","");
 carregarConfig(geracao);carregarGaleria();
};
window.figurinhasFechar=()=>{
 if(!ativo)return;progresso("fig-enviando-progresso",null);if(exportDlg.open)exportDlg.close();ativo=false;conta=null;config=null;geracao++;pedido++;clearTimeout(timer);clearTimeout(rascunhoTimer);mostrarRascunho(null);
 limparFoto();form.reset();selecionarEstilo("3d");form.hidden=true;limparGaleriaFiltro();blocoFiltro.hidden=true;filtroUsuario.replaceChildren(new Option("Todos os usuários",""));texto("fig-gerar-status","");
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
 e.preventDefault();if(enviando||alterandoRascunho||aguardandoGeracao(rascunho)||!ativo||!config?.ativo||config.restantes!==null&&config.restantes<=0)return;
 const f=fotoAtual;if(!f||!consent.checked)return texto("fig-gerar-status","Escolhe uma foto e confirma a autorização.");
 const tipo=form.querySelector("[name=fig-tipo]:checked")?.value||"estatica",expressao=$("fig-expressao").value.trim(),estilo=$("fig-estilo").value,mascotes=[...form.querySelectorAll("[name=fig-mascotes]:checked")].map(b=>b.value);
 if(f.size>12*1024*1024)return texto("fig-gerar-status","A foto pode ter no máximo 12 MB.");
 enviando=true;atualizarBotao();const vez=geracao;texto("fig-gerar-status","Preparando foto…");progresso("fig-enviando-progresso","preparando","Preparando foto");
 try{
  const arquivo=arquivoPronto||await prepararFoto(f);
  let dados=null;try{dados=await dadosFoto(arquivo);}catch{}
  if(!ativo||vez!==geracao)return;
  const body=new FormData();body.append("foto",arquivo);body.append("consentimento","sim");body.append("chave",chave());body.append("tipo",tipo);body.append("expressao",expressao);body.append("estilo",estilo);for(const m of mascotes)body.append("mascotes",m);
  progresso("fig-enviando-progresso","enviando","Enviando foto");const r=await api("/gerar",{method:"POST",headers:{"X-Anotar-Figurinha":"1"},body});
  if(!ativo||vez!==geracao)return;
  arquivoPronto=arquivo;vinculoFoto=r.id;guardarFoto(r.id,dados,tipo,expressao,estilo,mascotes);
  progresso("fig-enviando-progresso",null);mostrarRascunho({id:r.id,estado:r.estado,tipo:tipo,em_fila:r.em_fila,posicao_fila:r.posicao_fila});texto("fig-gerar-status","Pedido recebido. Acompanha o andamento abaixo.");
  await carregarConfig(vez);
 }catch(err){if(ativo&&vez===geracao)texto("fig-gerar-status",err.message);}
 finally{enviando=false;progresso("fig-enviando-progresso",null);if(ativo)atualizarBotao();}
});
const admin=$("fig-admin");
const waAdmin=$("wa-admin");let waAdminVez=0,waBusy=false;
const waSegredos=["wa-token","wa-app-secret","wa-verify"];
function waLimpar(){for(const id of waSegredos)$(id).value="";}
function waFechar(){waAdminVez++;waAdmin.hidden=true;waAdmin.open=false;waLimpar();waSegredos.forEach(limparSeloApi);}
function seloApi(id,configurado){const s=$(id+"-selo");s.hidden=false;s.textContent=configurado?"Cadastrado":"Não cadastrado";s.classList.toggle("cadastrado",!!configurado);}
function limparSeloApi(id){const s=$(id+"-selo");s.hidden=true;s.textContent="";s.classList.remove("cadastrado");}
function waEstado(d){
 seloApi("wa-token",d.token_configurado);seloApi("wa-app-secret",d.segredo_configurado);seloApi("wa-verify",d.verificacao_configurada);
 $("wa-numero").value=d.numero?"+"+d.numero:"";$("wa-phone-id").value=d.phone_id;$("wa-waba-id").value=d.waba_id;$("wa-limite").value=d.limite;$("wa-modo").value=d.modo;
 texto("wa-admin-estado",(d.token_configurado?"Token cadastrado":"Sem token")+" · "+(d.segredo_configurado?"App Secret cadastrado":"Sem App Secret")+" · "+(d.verificacao_configurada?"Token de verificação cadastrado":"Sem token de verificação")+" · "+(d.testado?"Conexão confirmada":"Conexão não testada")+" · "+(d.webhook?"Webhook confirmado":"Webhook pendente")+" · "+d.pedidos_hoje+" solicitações em 24h.");
 $("wa-teste-envio").disabled=d.modo==="off"||!d.testado||!d.webhook;
 waLimpar();
}
async function carregarWaAdmin(){
 const vez=++waAdminVez;waSegredos.forEach(limparSeloApi);if(adminConta?.tipo!=="master"){waFechar();return;}
 try{const d=await api("/whatsapp/admin");if(vez!==waAdminVez||adminConta?.tipo!=="master")return;waEstado(d);waAdmin.hidden=false;}
 catch(e){if(vez===waAdminVez){waAdmin.hidden=false;texto("wa-admin-estado",e.message);}}
}
function waTravar(v){waBusy=v;$("wa-admin-salvar").disabled=v;$("wa-admin-teste").disabled=v;}
$("wa-admin-form").addEventListener("submit",async e=>{
 e.preventDefault();if(waBusy||adminConta?.tipo!=="master")return;
 const vez=waAdminVez;waTravar(true);
 try{const d=await post("/whatsapp/admin",{numero:$("wa-numero").value,phone_id:$("wa-phone-id").value.trim(),waba_id:$("wa-waba-id").value.trim(),token:$("wa-token").value.trim(),app_secret:$("wa-app-secret").value.trim(),verify:$("wa-verify").value.trim(),modo:$("wa-modo").value,limite:+$("wa-limite").value});
 if(vez===waAdminVez){waEstado(d);texto("wa-admin-status","Configuração salva. Se alteraste credenciais, a integração permanece desativada até testar.");}}
 catch(e){if(vez===waAdminVez)texto("wa-admin-status",e.message);}
 finally{waLimpar();waTravar(false);}
});
$("wa-admin-teste").addEventListener("click",async()=>{
 if(waBusy||adminConta?.tipo!=="master")return;const vez=waAdminVez;waTravar(true);texto("wa-admin-status","Conferindo conexão com a Meta.");
 try{const d=await post("/whatsapp/admin/testar",{});if(vez===waAdminVez){texto("wa-admin-status","Conexão confirmada: "+d.nome+". Nenhuma mensagem enviada.");carregarWaAdmin();}}
 catch(e){if(vez===waAdminVez)texto("wa-admin-status",e.message);}
 finally{waTravar(false);}
});
$("wa-teste-envio").addEventListener("click",async()=>{
 if(exportDlg.open||adminConta?.tipo!=="master")return;
 try{const p=await api("/whatsapp/perfil");if(!p.disponivel||adminConta?.tipo!=="master")return;
 const vez=++exportVez;texto("fig-exportar-status","");exportDlg.showModal();receberOficial(0,p,vez);}
 catch(e){texto("wa-admin-status",e.message);}
});

function adminEstado(r){
 seloApi("fig-admin-chave",r.chave_configurada);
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
 const vez=++adminPedido;limparSeloApi("fig-admin-chave");
 try{const r=await api("/admin");if(vez!==adminPedido||adminConta?.tipo!=="master")return;adminEstado(r);admin.hidden=false;}
 catch(e){if(vez===adminPedido){admin.hidden=false;texto("fig-admin-chave-estado",e.message);}}
}
window.figurinhasAdminAbrir=eu=>{adminConta=eu;admin.hidden=true;texto("fig-admin-status","");carregarAdmin();carregarWaAdmin();};
window.figurinhasAdminFechar=()=>{adminPedido++;adminConta=null;admin.hidden=true;admin.open=false;$("fig-admin-chave").value="";limparSeloApi("fig-admin-chave");waFechar();};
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