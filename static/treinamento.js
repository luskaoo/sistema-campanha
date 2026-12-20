(()=>{
"use strict";
const el=(tag,text="",className="")=>{
  const e=document.createElement(tag);e.textContent=text;if(className)e.className=className;return e;
};
function bt(text,fn){
  const b=el("button",text);b.type="button";b.onclick=fn;return b;
}
async function api(path,body,pub=false){
  const ctrl=new AbortController(), timeout=setTimeout(()=>ctrl.abort(),12000);
  try{
    const r=await fetch("/api/treinamento"+path,{method:body?"POST":"GET",cache:"no-store",credentials:pub?"omit":"same-origin",
      signal:ctrl.signal,headers:body?{"Content-Type":"application/json"}:{},body:body?JSON.stringify(body):undefined});
    const v=await r.json();
    if(!r.ok)throw Object.assign(new Error(v.erro||"Não consegui abrir o treinamento."),{status:r.status});
    return v;
  }finally{clearTimeout(timeout)}
}
const titulos={rapido:"Registro rápido",nc:"Não em Casa"};
const formato=t=>new Intl.DateTimeFormat("pt-BR",{dateStyle:"short",timeStyle:"short",timeZone:"America/Sao_Paulo"}).format(t*1000);
const href=l=>location.origin+"/registro-rapido#treino-"+l.tipo+"-"+l.chave;
const paths={
  link:"M10 13a3.5 3.5 0 0 0 5 0l4-4a3.5 3.5 0 0 0-5-5l-2 2m2 5a3.5 3.5 0 0 0-5 0l-4 4a3.5 3.5 0 0 0 5 5l2-2",
  qr:"M3 3h6v6H3zm12 0h6v6h-6zM3 15h6v6H3zm12 0h2m4 0v6h-6v-2"
};
function icone(tipo,nome,fn){
  const b=bt("",fn);b.className="nc-icone";b.title=nome;b.setAttribute("aria-label",nome);
  b.innerHTML='<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="'+paths[tipo]+'"/></svg>';
  return b;
}
function janela(titulo,conteudo,acoes=[]){
  const d=el("dialog","","nc-modal"), barra=el("div","","nc-acoes"), h=el("h3",titulo);
  h.id="treino-modal-titulo";d.setAttribute("aria-labelledby",h.id);
  const voltar=bt("Voltar",()=>d.close());voltar.autofocus=true;
  barra.append(voltar,...acoes);d.append(h,conteudo,barra);document.body.append(d);
  d.addEventListener("close",()=>d.remove(),{once:true});d.showModal();return d;
}
function compartilhar(link,qr){
  const url=href(link), box=el("div"), input=el("input"), aviso=el("p","","nc-nota");
  input.value=url;input.readOnly=true;input.setAttribute("aria-label","Link de treinamento");
  aviso.setAttribute("role","status");
  if(qr){
    const q=qrcode(0,"M");q.addData(url);q.make();
    const img=el("img","","nc-qr");img.src=q.createDataURL(6,24);img.alt="QR Code do treinamento";box.append(img);
  }
  const abrir=el("a","Abrir para testar");abrir.href=url;abrir.target="_blank";abrir.rel="noopener noreferrer";
  box.append(input,aviso,abrir);
  janela(titulos[link.tipo]+" · Treinamento",box,[bt("Copiar link",async()=>{
    try{await navigator.clipboard.writeText(url);aviso.textContent="Link copiado."}
    catch{input.focus();input.select();aviso.textContent="Toque e segure no link para copiar."}
  })]);
}
window.abrirTreinamento=()=>{
  const root=document.getElementById("treino-gestao");
  const status=el("p","","nc-status"), controles=el("div","","nc-acoes"), lista=el("div");
  status.setAttribute("role","status");
  const acao=async(b,fn)=>{
    b.disabled=true;status.textContent="";
    try{await fn()}catch(e){status.textContent=e.status?e.message:"Não consegui conectar. Tente novamente."}
    finally{b.disabled=false}
  };
  for(const tipo of Object.keys(titulos)){
    const b=bt("Gerar link · "+titulos[tipo],()=>acao(b,async()=>{
      const link=await api("",{tipo});compartilhar(link,true);await listar();
    }));b.className="nc-primario";controles.append(b);
  }
  async function listar(){
    const {links}=await api("");
    lista.replaceChildren(el("h3","Links ativos"));
    if(!links.length)lista.append(el("p","Nenhum link ativo.","nc-nota"));
    for(const l of links){
      const card=el("article","","nc-card"), cab=el("div","","nc-top"), botoes=el("div","","nc-icones");
      const enc=bt("Inativar",()=>{
        const erro=el("p","","nc-status"), texto=el("div");
        erro.setAttribute("role","alert");
        texto.append(el("p","Ninguém mais poderá concluir este treino pelo link."),erro);
        const ok=bt("Inativar",async()=>{
          ok.disabled=true;
          try{await api("/encerrar",{chave:l.chave});d.close()}
          catch(e){erro.textContent=e.message;return}
          finally{ok.disabled=false}
          try{await listar();status.textContent="Link inativado."}catch{status.textContent="Link inativado. Atualize a página pra ver a lista."}
        });
        const d=janela("Inativar treinamento?",texto,[ok]);
      });
      botoes.append(icone("link","Link: "+titulos[l.tipo],()=>compartilhar(l,false)),
        icone("qr","QR Code: "+titulos[l.tipo],()=>compartilhar(l,true)));
      cab.append(el("h4",titulos[l.tipo]),botoes);
      card.append(cab,el("p","Válido até "+formato(l.expira),"nc-nota"),enc);lista.append(card);
    }
  }
  root.replaceChildren(el("p","É só treino: não cria registros.","nc-nota"),controles,status,lista);
  listar().catch(e=>{status.textContent=e.status?e.message:"Não consegui carregar os links. Tente novamente."});
};
window.celebrarEnvioRapido=()=>{
  const pop=document.getElementById("rr-pop");
  if(!pop)return;
  pop.classList.remove("on");void pop.offsetWidth;pop.classList.add("on");
};
const teste=location.hash.match(/^#treino-(rapido|nc)-([A-Za-z0-9_-]{43})$/);
if(!teste||!document.getElementById("treino-aviso"))return;
const [,tipo,chave]=teste, final="anotar-treino-concluido:"+chave;
document.getElementById("treino-aviso").hidden=false;
let concluido=false;
const feito=()=>{
  if(concluido)return true;
  try{return !!localStorage.getItem(final)}catch{return false}
};
const concluir=async()=>{
  await api("/publico/validar",{tipo,chave},true);
  concluido=true;
  try{localStorage.setItem(final,"1")}catch{}
};
window.treinoAnotar={tipo,feito,concluir,api:(acao,dados={})=>api("/publico/"+acao,{...dados,tipo,chave},true)};
addEventListener("storage",e=>{if(e.key===final&&e.newValue)location.reload()});
})();
