(() => {
"use strict";
const $=id=>document.getElementById(id), base="/api/registro-rapido", master=location.pathname.endsWith("/master");
const key=location.hash.slice(1), storage="anotar-rapido:"+key;
const msg=t=>{$("mensagem").textContent=t||""};
const avisoConvite=t=>{const link=$("voltar");$("mensagem").after(link);link.hidden=false;msg(t)};
const texto=(tag,v,cls)=>{const e=document.createElement(tag);e.textContent=v;if(cls)e.className=cls;return e};
const botao=(str,fn)=>{const b=texto("button",str);b.type="button";b.addEventListener("click",fn);return b};
const novoId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
const mostraData=iso=>new Intl.DateTimeFormat("pt-BR",{dateStyle:"short",timeStyle:"short",timeZone:"America/Sao_Paulo"}).format(new Date(iso));
const limpa=s=>s.trim().replace(/\s+/gu," ");
const norm=s=>limpa(s).normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
const casaId=(rua,num)=>norm(rua)+"#"+num;
const rotulo=res=>res==="nc"?"Não em casa":"Atendeu";
const linhaVazia=()=>({numero:"",resultado:"",quando:0});
async function api(sufixo,dados,token=master?null:key){
  const headers={};
  if(token)dados={...dados,convite:token};
  if(dados)headers["Content-Type"]="application/json";
  const ctl=new AbortController(), timeout=setTimeout(()=>ctl.abort(),12000);
  try {
    const r=await fetch(base+sufixo,{method:dados?"POST":"GET",headers,body:dados?JSON.stringify(dados):undefined,
      credentials:token?"omit":"same-origin",cache:"no-store",signal:ctl.signal});
    const v=await r.json();
    if(!r.ok)throw Object.assign(new Error(v.erro||"Não deu pra completar. Tente de novo."),{status:r.status});
    return v;
  } catch(e){
    if(e.status)throw e;
    throw new Error("Não consegui confirmar o envio. Confira a conexão e tente de novo.");
  } finally {clearTimeout(timeout)}
}

async function atualizarMaster(){
  const v=await api("/master");
  $("cong-nome").hidden=false;$("cong-nome").textContent=v.congregacao;
  $("ativos").replaceChildren();
  if(!v.links.length)$("ativos").append(texto("p","Nenhum link ativo.","sub"));
  for(const l of v.links){
    const item=texto("div","","bloco"), fim=mostraData(l.expira*1000);
    item.append(texto("p","Link "+l.id+(l.destinatario?" · "+l.destinatario:"")+" · vence "+fim,"sub"),botao("Encerrar link",async()=>{
      if(!confirm("Encerrar este link? Os envios salvos ficam disponíveis."))return;
      try{await api("/master/"+l.id+"/encerrar",{encerrar:true});await atualizarMaster();msg("Link encerrado.")}catch(e){msg(e.message)}
    }));
    $("ativos").append(item);
  }
  $("envios").replaceChildren();
  if(!v.envios.length)$("envios").append(texto("p","Nenhum envio por aqui ainda.","sub"));
  for(const x of v.envios){
    const item=texto("div","","bloco");
    item.append(texto("strong",x.rua+", "+x.numero+" · "+rotulo(x.resultado),"linha-info"),
      texto("p",x.nome+" · "+mostraData(x.anotado)+(x.tentativa?" · "+x.tentativa+"ª tentativa":""),"sub"));
    $("envios").append(item);
  }
}
if(master){
  $("voltar").hidden=false;$("master").hidden=false;
  $("atualizar").onclick=()=>atualizarMaster().then(()=>msg("Envios atualizados.")).catch(e=>msg(e.message));
  $("mostrar-qr").onclick=()=>{
    const box=$("qr-rapido"), mostrar=box.hidden;
    try{
      if(mostrar){
        const qr=qrcode(0,"M");qr.addData($("link").value);qr.make();
        const img=document.createElement("img");img.src=qr.createDataURL(6,24);img.alt="QR Code do link do Registro rápido";box.replaceChildren(img);
      }
      box.hidden=!mostrar;$("mostrar-qr").setAttribute("aria-expanded",String(mostrar));
      $("mostrar-qr").textContent=mostrar?"Ocultar QR Code":"Mostrar QR Code";
    }catch{msg("Não consegui gerar o QR Code. Use Copiar link.")}
  };
  $("gerar").onclick=async()=>{const b=$("gerar");b.disabled=true;try{
    $("compartilhar").hidden=true;
    const v=await api("/master",{criar:true,nome:limpa($("nome-convidado").value),horas:Number($("duracao").value)}), url=location.origin+"/registro-rapido#"+v.chave;
    $("verificar").hidden=true;
    $("verificar").onclick=()=>validarNovo(v.chave);
    $("expira").textContent="Válido até "+mostraData(v.expira*1000);
    $("copiar").textContent="Copiar link";$("copia-status").textContent="";
    $("qr-rapido").hidden=true;$("qr-rapido").replaceChildren();$("mostrar-qr").setAttribute("aria-expanded","false");$("mostrar-qr").textContent="Mostrar QR Code";
    $("link").value=url;$("abrir").href=url;$("compartilhar").hidden=false;
    await validarNovo(v.chave);
    await atualizarMaster();
  }catch(e){msg(e.message)}finally{b.disabled=false}};
  async function validarNovo(chave){
    const verificar=$("verificar"),acoes=$("compartilhar-acoes");
    acoes.hidden=true;verificar.hidden=true;msg("Conferindo o novo convite…");
    try{await api("/validar",{},chave);acoes.hidden=false;msg("Link gerado. Copie pra enviar pelo WhatsApp.")}
    catch(e){verificar.hidden=false;msg(e.status===410?"O servidor não reconheceu este convite. Não compartilhe.":"Não consegui verificar agora. Confira a conexão e toque em Verificar convite.")}
  }
  $("copiar").onclick=async()=>{
    const campo=$("link"), botao=$("copiar"), status=$("copia-status"), valor=campo.value;
    try{await navigator.clipboard.writeText(valor);if(campo.value===valor){botao.textContent="✓ Copiado";status.textContent="Link copiado. Já podes colar no WhatsApp."}}
    catch{if(campo.value===valor){campo.focus();campo.select();campo.setSelectionRange(0,valor.length);status.textContent="Não consegui copiar automaticamente. Toque e segure no link e escolha Copiar."}}
  };
  atualizarMaster().catch(e=>msg(e.message));return;
}
addEventListener("hashchange",()=>location.reload());
if(!/^[A-Za-z0-9_-]{43}$/.test(key)){avisoConvite("Link incompleto. Abra o convite que tu recebeu ou peça um novo ao responsável.");return}
let s,ocupado=false,gpsId=0;
try{s=JSON.parse(sessionStorage.getItem(storage))}catch{}
s=s||{nome:"",rua:"",linhas:[],pendentes:[],volta:0,modo:"rua",turno:novoId(),enviando:null,teveEnvio:false};
function salvar(){try{if(s.fim)sessionStorage.setItem(storage,JSON.stringify({fim:true}));else sessionStorage.setItem(storage,JSON.stringify(s))}catch{}}
function pendentesVolta(){return s.pendentes.filter(v=>v.tentativa===s.volta-1)}
function pinta(){
  $("publico").hidden=!!s.fim;
  if(s.fim){msg("Enviado! Pode fechar esta tela.");return}
  const lock=!!s.enviando;
  $("inicio").hidden=s.modo!=="rua";$("casas").hidden=s.modo!=="casas";$("pendencias").hidden=s.modo!=="voltas";
  $("nome").value=s.nome;
  $("nome").readOnly=!!s.nomeConfirmado||s.teveEnvio||lock;
  $("nova-rua").hidden=s.modo!=="casas"||lock;
  pintaTentar(lock);
  $("encerrar").hidden=lock||(!s.teveEnvio&&s.modo!=="casas");
  $("repetir").hidden=!lock;$("repetir").disabled=ocupado;
  $("confirma-rua").disabled=lock;
  if(s.modo==="casas"){ $("rua-atual").textContent=s.rua; pintaLinhas(); }
  if(s.modo==="voltas")pintaVolta();
}
function pintaTentar(lock=!!s.enviando){
  $("tentar").hidden=lock||!(s.pendentes.length||s.linhas.some(l=>l.resultado==="nc"))||(s.modo==="voltas"&&pendentesVolta().length>0);
}
function pintaLinhas(){
  const caixa=$("linhas");caixa.replaceChildren();
  s.linhas.forEach((l,i)=>{
    const row=texto("div","","numero"), n=document.createElement("input");
    n.inputMode="numeric";n.maxLength=11;n.placeholder="Nº";n.autocomplete="off";n.setAttribute("aria-label","Número da casa "+(i+1));n.value=l.numero;n.disabled=!!s.enviando;
    n.addEventListener("input",()=>{l.numero=n.value;l.resultado="";l.quando=0;for(const b of row.querySelectorAll("button"))b.setAttribute("aria-pressed","false");salvar();pintaTentar()});
    row.append(n);
    for(const res of ["nc","atendeu"]){
      const b=botao(rotulo(res),()=>{
        const num=limpa(n.value).toUpperCase();
        if(!/^[0-9]{1,10}[A-Z]?$/.test(num)){msg("Digite o número da casa primeiro.");n.focus();return}
        if(s.linhas.some((a,j)=>j!==i&&limpa(a.numero).toUpperCase()===num)){msg("Este número já está nesta rua.");n.focus();return}
        l.numero=num;l.resultado=res;l.quando=Date.now();msg("");pintaTentar();
        if(i===s.linhas.length-1&&s.linhas.length<80){
          s.linhas.push(linhaVazia());salvar();pintaLinhas();
          $("linhas").children[i+1].querySelector("input").focus({preventScroll:true});
        }else{for(const k of row.querySelectorAll("button"))k.setAttribute("aria-pressed",String(k.dataset.res===res));salvar()}
      });
      b.dataset.res=res;b.setAttribute("aria-pressed",String(l.resultado===res));b.disabled=!!s.enviando;row.append(b);
    }
    caixa.append(row);
  });
}
function pintaVolta(){
  $("volta").textContent=s.volta+"ª volta";
  const at=pendentesVolta(), div=$("lista-pendente");div.replaceChildren();
  $("pendencias-ajuda").textContent=at.length?"Marque o resultado de cada casa.":s.pendentes.length?"Terminou esta volta. Toque em Tentar de novo se quiser voltar.":"Não ficou nenhuma casa pra tentar neste turno.";
  const ruas=new Map();
  for(const v of at){
    let sec=ruas.get(v.rua);
    if(!sec){sec=texto("div","","bloco");sec.append(texto("h3",v.rua));div.append(sec);ruas.set(v.rua,sec)}
    const row=texto("div","","numero");row.append(texto("strong",v.numero));
    for(const res of ["nc","atendeu"]){
      const b=botao(rotulo(res),()=>prepara(v.rua,[{numero:v.numero,resultado:res,quando:Date.now()}],"retorno",v.id));b.disabled=!!s.enviando;row.append(b);
    }
    sec.append(row);
  }
}
function prepara(rua,linhas,destino,retorno=null){
  if(ocupado||s.enviando)return;
  s.enviando={dados:{nome:s.nome,rua,linhas,lote:novoId(),turno:s.turno,retorno:!!retorno},destino,retorno};
  salvar();enviar();
}
async function enviar(){
  if(ocupado||!s.enviando)return;
  const {dados,destino,retorno}=s.enviando;
  ocupado=true;pinta();msg("Enviando…");
  try{
    await api("/enviar",dados);
    s.enviando=null;s.teveEnvio=true;
    if(retorno){
      const v=s.pendentes.find(x=>x.id===retorno);
      if(v){v.tentativa++;if(dados.linhas[0].resultado==="atendeu"||v.tentativa>=4)s.pendentes=s.pendentes.filter(x=>x.id!==retorno)}
    }else{
      for(const v of dados.linhas){
        const id=casaId(dados.rua,v.numero);s.pendentes=s.pendentes.filter(x=>x.id!==id);
        if(v.resultado==="nc")s.pendentes.push({id,rua:dados.rua,numero:v.numero,tentativa:1});
      }
      s.rua="";s.linhas=[];$("rua").value="";
    }
    if(destino==="fim"){s={fim:true};salvar();pinta();return}
    if(destino==="voltas"){s.modo="voltas";s.volta=s.pendentes.length?Math.min(...s.pendentes.map(v=>v.tentativa))+1:2}
    if(destino==="nova"){s.modo="rua";limpaGps()}
    salvar();pinta();msg(destino==="nova"?"Rua enviada. Agora escolha a próxima.":"");
    if(destino==="nova")$("gps").focus({preventScroll:true});
    else if(destino==="voltas")$("volta").focus({preventScroll:true});
  }catch(e){
    if(e.status===400||e.status===409){s.enviando=null;salvar()}
    if(e.status===410)avisoConvite(e.message);else msg(e.message);
  }finally {ocupado=false;pinta()}
}
function acao(destino){
  if(ocupado||s.enviando)return;
  if(s.modo==="casas"){
    const usadas=s.linhas.filter(x=>x.numero.trim()||x.resultado);
    if(usadas.some(x=>!x.resultado||!x.quando||!/^[0-9]{1,10}[A-Za-z]?$/.test(limpa(x.numero)))){
      msg("Confira o número e marque o resultado de cada casa.");return;
    }
    if(usadas.length){prepara(s.rua,usadas.map(x=>({...x,numero:limpa(x.numero).toUpperCase()})),destino);return}
    if(!s.teveEnvio){msg("Anote pelo menos uma casa antes de continuar.");return}
  }
  if(destino==="fim"){s={fim:true};salvar();pinta();return}
  if(destino==="nova"){s.rua="";s.linhas=[];s.modo="rua";limpaGps();$("rua").value=""}
  if(destino==="voltas"&&s.pendentes.length){s.modo="voltas";s.volta=Math.min(...s.pendentes.map(v=>v.tentativa))+1}
  salvar();pinta();msg("");
  if(destino==="voltas")$("volta").focus({preventScroll:true});
}
function limpaGps(){gpsId++;$("gps-msg").textContent="";$("gps-opcoes").replaceChildren();$("gps").disabled=false}
$("nome").oninput=()=>{s.nome=$("nome").value;salvar()};
$("escolha-rua").onsubmit=e=>{
  e.preventDefault();if(s.enviando)return;
  const nome=limpa($("nome").value),rua=limpa($("rua").value);
  if(!nome){msg("Digite teu nome primeiro.");$("nome").focus();return}
  if(!rua){msg("Digite a rua ou use o pin.");$("rua").focus();return}
  s.nome=nome;s.rua=rua;s.modo="casas";s.linhas=[linhaVazia()];limpaGps();salvar();pinta();msg("");
  $("linhas").querySelector("input").focus({preventScroll:true});
};
$("gps").onclick=()=>{
  if(s.enviando)return;
  limpaGps();const id=gpsId;const m=$("gps-msg");m.textContent="Buscando a rua…";$("gps").disabled=true;
  const fim=t=>{if(id===gpsId){m.textContent=t;$("gps").disabled=false}};
  if(!navigator.geolocation){fim("Digite o nome da rua.");return}
  navigator.geolocation.getCurrentPosition(async p=>{
    if(id!==gpsId)return;
    try{
      const {latitude,longitude,accuracy}=p.coords;
      const r=await api("/localizar",{latitude,longitude,precisao:accuracy});
      if(id!==gpsId)return;
      if(!r.ruas.length){fim("Não encontrei rua próxima. Digite o nome da rua.");return}
      fim("Toque no nome da tua rua.");
      for(const rua of r.ruas)$("gps-opcoes").append(botao(rua,()=>{limpaGps();$("rua").value=rua;$("confirma-rua").focus()}));
    }catch(e){
      if(e.status===410&&id===gpsId){fim("");avisoConvite(e.message)}
      else fim("Não consegui localizar. Digite o nome da rua.");
    }
  },()=>fim("Não consegui acessar a localização. Digite o nome da rua."),{enableHighAccuracy:true,timeout:8500,maximumAge:5000});
};
$("nova-rua").onclick=()=>acao("nova");$("tentar").onclick=()=>acao("voltas");$("encerrar").onclick=()=>acao("fim");$("repetir").onclick=enviar;
if(s.fim){pinta();return}
api("/validar",{}).then(v=>{if(v.nome){s.nome=v.nome;s.nomeConfirmado=true;salvar()}pinta();if(s.enviando)msg("Confira se o último envio foi concluído.");}).catch(e=>{
  if(e.status===410&&!s.enviando){try{sessionStorage.removeItem(storage)}catch{}}
  if((!e.status&&s.teveEnvio)||s.enviando)pinta();
  if(e.status===410)avisoConvite(e.message);
  else msg(e.status?e.message:"Sem conexão. Abra o link com internet para começar.");
});
})();
