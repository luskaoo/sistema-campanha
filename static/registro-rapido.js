(async () => {
"use strict";
const $=id=>document.getElementById(id), base="/api/registro-rapido", master=location.pathname.endsWith("/master");
const key=location.hash.slice(1);
if(key.startsWith("nc-")||key.startsWith("treino-nc-"))return;
const treino=window.treinoAnotar?.tipo==="rapido"?window.treinoAnotar:null;
if(key.startsWith("treino-")&&!treino)return;
const msg=t=>{$("mensagem").textContent=t||""};
const avisoConvite=t=>{const link=$("voltar");$("mensagem").after(link);link.hidden=false;msg(t)};
const texto=(tag,v,cls)=>{const e=document.createElement(tag);e.textContent=v;if(cls)e.className=cls;return e};
const botao=(str,fn)=>{const b=texto("button",str);b.type="button";b.addEventListener("click",fn);return b};
const novoId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
const mostraData=iso=>new Intl.DateTimeFormat("pt-BR",{dateStyle:"short",timeStyle:"short",timeZone:"America/Sao_Paulo"}).format(new Date(iso));
const nomeCong=v=>{const el=$("cong-nome");el.textContent=v||"";el.hidden=!v};
const limpa=s=>s.trim().replace(/\s+/gu," ");
const norm=s=>limpa(s).normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
const casaId=(rua,num)=>norm(rua)+"#"+num;
const rotulo=res=>res==="nc"?"Não em casa":res==="nao_visitar"?"Pediu para não receber visitas":"Atendeu";
const linhaVazia=()=>({numero:"",resultado:"",quando:0});
async function api(sufixo,dados,token=master?null:key){
  if(treino){
    if(!["/validar","/localizar","/ruas"].includes(sufixo))throw new Error("O treino não envia anotações.");
    return treino.api(sufixo.slice(1),dados);
  }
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

let usuarios = [], gestorMaster = false;
let periodoRR = null;
function escolhasUsuario(primeiro,filtrar=false){
  const data=periodoRR?.inicio||disponibilidade.hoje();
  const lista=filtrar?usuariosDaBusca():disponibilidade.ordenar(usuarios,data);
  if(filtrar&&periodoRR)return [new Option(primeiro,""),...lista.map(u=>new Option(rotuloUsuarioRR(u),u.id))];
  const rotulo=rotuloUsuarioRR;
  const grupos=[["Disponíveis hoje",true],["Outros usuários",false]].map(([nome,valor])=>{
    const g=document.createElement("optgroup");g.label=nome;
    g.append(...lista.filter(u=>disponibilidade.noDia(u,data)===valor).map(u=>new Option(rotulo(u),u.id)));
    return g;
  });
  return [new Option(primeiro,""),...grupos.filter(g=>g.children.length)];
}
const rotuloUsuarioRR=u=>u.nome+(u.pendente?" · Pendente":"")+(u.vinculo==="fora"?" · "+disponibilidade.periodo(u):"");
function usuariosDaBusca(){
  const busca=disponibilidade.norm($("rr-busca").value);
  const disponivel=u=>!periodoRR||u.vinculo!=="fora"||(u.chegada&&u.saida&&u.chegada<=periodoRR.fim&&u.saida>=periodoRR.inicio);
  return disponibilidade.ordenar(usuarios.filter(u=>disponivel(u)&&disponibilidade.norm(u.nome).includes(busca)),periodoRR?.inicio||disponibilidade.hoje());
}
function desenharDestino(sugerir=false){
  const pessoa=$("rr-usuario"), escolhida=pessoa.value, lista=usuariosDaBusca(), achados=$("rr-achados");
  pessoa.replaceChildren(...escolhasUsuario(lista.length?"Selecione o usuário":"Nenhum usuário encontrado",true));
  if([...pessoa.options].some(u=>u.value===escolhida))pessoa.value=escolhida;
  achados.hidden=!sugerir||!$("rr-busca").value.trim();
  if(achados.hidden){achados.replaceChildren();return;}
  if(!lista.length){achados.replaceChildren(texto("p","Nenhum usuário encontrado.","sub"));return;}
  achados.replaceChildren(...lista.slice(0,8).map(u=>botao(rotuloUsuarioRR(u),()=>{
    $("rr-busca").value="";desenharDestino();pessoa.value=String(u.id);pessoa.focus({preventScroll:true});
  })));
  if(lista.length>8)achados.append(texto("p","Continue digitando para refinar a busca.","sub"));
}
function filtrarPessoasRR(){
  const extra=texto("div",""), box=$("rr-calendario-template").content.firstElementChild.cloneNode(true);
  const cal=disponibilidade.calendario(box);
  cal.abrir(periodoRR);box.open=true;
  const limpar=botao("Limpar período",()=>{cal.limpar();box.open=true;});limpar.className="rr-limpar-periodo";
  extra.append(box,limpar);
  pedirConfirmacao("Filtrar usuários","Selecione o período de disponibilidade.","Aplicar",()=>{
    periodoRR=cal.valor();$("rr-filtro-indicador").hidden=!periodoRR;
    $("rr-filtro-pessoas").setAttribute("aria-label",periodoRR?"Filtrar usuários: período selecionado":"Filtrar usuários");
    desenharDestino(true);return true;
  },extra);
}
async function atualizarMaster(){
  const v=await api("/master");
  usuarios=v.usuarios;gestorMaster=v.master;
  desenharDestino();
  nomeCong(v.congregacao);
  const t=$("rr-territorio"), anterior=t.value;
  t.replaceChildren(new Option("Selecione",""),...v.territorios.map(n=>new Option("Território "+n,n)));
  if(v.territorios.includes(Number(anterior)))t.value=anterior;
  $("ativos").replaceChildren();
  if(!v.links.length)$("ativos").append(texto("p","Nenhum link ativo.","sub"));
  for(const l of v.links){
    const item=texto("div","","bloco"), fim=mostraData(l.expira*1000);
    item.append(texto("p","Link "+l.id+(l.destinatario?" · "+l.destinatario:"")+" · "+(l.territorio?"Território "+l.territorio:"Sem território")+" · vence "+fim,"sub"));
    const acoes=texto("div","","acoes");
    const reenviar=botao("Reenviar",()=>reabrirConvite(l,reenviar));
    if(gestorMaster){
      const visualizar=botao("Visualizar",()=>verProgresso(l,visualizar));acoes.append(visualizar);
    }
    if(l.pode_reenviar)acoes.append(reenviar);
    else item.append(texto("p","Link antigo sem usuário vinculado. Não pode ser reenviado.","sub"));
    if(l.pode_encerrar)acoes.append(botao("Encerrar",()=>{
      pedirConfirmacao("Encerrar link?","O link deixa de receber anotações. Para recuperar rascunhos sincronizados, use Visualizar.","Encerrar",async(erro)=>{
        try{await api("/master/"+l.id+"/encerrar",{encerrar:true})}
        catch(e){(erro||msg)(e.message);return false}
        esquecerConvite(l.id);
        if($("compartilhar").dataset.convite===String(l.id))$("compartilhar").hidden=true;
        try{await atualizarMaster();msg("Link encerrado.")}
        catch{msg("Link encerrado. Toque em Atualizar envios para recarregar a lista.")}
        return true;
      });
    }));
    item.append(acoes);
    $("ativos").append(item);
  }
  const filtro=$("rr-filtro-territorio"), escolhido=filtro.value;
  const numeros=[...new Set(v.territorios.concat(v.envios.concat(v.relatorios||[]).map(e=>e.territorio).filter(Boolean)))].sort((a,b)=>a-b);
  filtro.replaceChildren(new Option("Todos os territórios",""),...numeros.map(n=>new Option("Território "+n,n)));
  if(v.envios.concat(v.relatorios||[]).some(e=>!e.territorio))filtro.add(new Option("Sem território","sem"));
  if(Array.from(filtro.options).some(o=>o.value===escolhido))filtro.value=escolhido;
  const pintar=()=>{
    pintaEnvios(v.envios,filtro.value);
    const lista=$("rr-relatorios"), dados=(v.relatorios||[]).filter(x=>!filtro.value||(x.territorio?String(x.territorio):"sem")===filtro.value);
    lista.replaceChildren();
    $("rr-relatorios-card").hidden=!dados.length;
    for(const x of dados){
      const item=texto("div","","bloco");
      item.append(texto("p",x.nome+" · "+mostraData(x.enviado)+(x.territorio?" · Território "+x.territorio:""),"sub"),
        texto("p",x.observacao,"rr-observacao"));lista.append(item);
    }
  };
  filtro.onchange=pintar;pintar();
}
const idEndereco=x=>JSON.stringify([x.rua_chave,x.numero,x.territorio,x.complemento,x.bloco,x.apto]);
function pedirConfirmacao(titulo,descricao,acao,fn,extra=null){
  if(window.parent!==window&&typeof window.parent.confirmar==="function"){
    window.parent.confirmar({titulo,texto:descricao,rotulo:acao,extra,acao:(_motivo,d)=>fn(d.msg)});
    window.parent.document.getElementById("excluir-voltar").focus();
    return;
  }
  const d=$("rr-confirmar"), sim=$("rr-confirmar-sim"), nao=$("rr-confirmar-nao");
  $("rr-confirmar-titulo").textContent=titulo;$("rr-confirmar-texto").textContent=descricao;
  sim.textContent=acao;
  $("rr-confirmar-extra").replaceChildren(...(extra?[extra]:[]));$("rr-confirmar-erro").textContent="";
  sim.onclick=async()=>{
    sim.disabled=true;
    try{if(await fn(t=>{$("rr-confirmar-erro").textContent=t}))d.close()}
    finally{sim.disabled=false}
  };
  nao.onclick=()=>d.close();
  d.showModal();nao.focus();
}
async function verProgresso(l,b){
  b.disabled=true;
  try{
    const url="/master/"+l.id+"/progresso", d=await api(url,{});
    const box=texto("div","","rr-previa"), lista=texto("ol","","rr-previa-lista");
    const rotulos={rascunho:"Rascunho sincronizado",recebida:"Recebida",registros:"Em Registros"};
    for(const a of d.itens){
      lista.append(texto("li",a.rua+", "+a.numero+" · "+rotulo(a.resultado)+" · "+rotulos[a.estado]));
    }
    if(d.total>d.itens.length)box.append(texto("p","Mostrando as últimas "+d.itens.length+" anotações."));
    if(d.total)box.append(lista);
    if(!d.pode_concluir){
      if(window.parent!==window&&typeof window.parent.confirmar==="function"){
        pedirConfirmacao(d.nome,d.total?d.total+" anotações":"Nenhuma anotação sincronizada.","Fechar",async()=>true,box);
        return;
      }
      const dialog=$("rr-confirmar");
      $("rr-confirmar-titulo").textContent=d.nome;
      $("rr-confirmar-texto").textContent=d.total?d.total+" anotações":"Nenhuma anotação sincronizada.";
      $("rr-confirmar-extra").replaceChildren(box);$("rr-confirmar-erro").textContent="";
      $("rr-confirmar-sim").hidden=true;
      const voltar=$("rr-confirmar-nao");voltar.onclick=()=>dialog.close();
      dialog.addEventListener("close",()=>$("rr-confirmar-sim").hidden=false,{once:true});
      dialog.showModal();voltar.focus();return;
    }
    pedirConfirmacao(d.nome,d.total+" anotações · "+d.rascunhos+" em rascunho. Concluir encerra o link e recupera só o que já sincronizou.",
      "Concluir turno",async erro=>{
        try{await api(url,{concluir:true,assinatura:d.assinatura})}catch(e){erro(e.message);return false}
        esquecerConvite(l.id);
        if($("compartilhar").dataset.convite===String(l.id))$("compartilhar").hidden=true;
        try{await atualizarMaster();msg("Turno concluído. Confira em Últimos envios.")}
        catch{msg("Turno concluído. Toque em Atualizar envios.")}
        return true;
      },box);
  }catch(e){msg(e.message)}
  finally{b.disabled=false}
}
async function excluirEnvio(x,todo,controle,erro){
  const status=$("rr-exclusao-status");
  status.textContent="";controle.disabled=true;
  try{
    const r=await api("/master/"+x.link_id+"/excluir",{confirmar:true,lote:x.lote,ordem:x.ordem,
      ...(todo?{escopo:"endereco",total:x.total_endereco}:{})});
    status.textContent=todo?(r.excluidas===1?"Endereço excluído.":r.excluidas+" tentativas excluídas."):"Tentativa excluída.";
    try{await atualizarMaster()}catch{status.textContent+=" Toque em Atualizar envios para recarregar a lista."}
    return true;
  }catch(e){(erro||((t)=>{status.textContent=t}))(e.message);return false}
  finally{controle.disabled=false}
}
function lixeira(rotulo,acao,icone="lixeira"){
  const b=botao("",()=>acao(b));b.className="rr-lixeira";b.title=rotulo;b.setAttribute("aria-label",rotulo);
  b.innerHTML='<svg aria-hidden="true" width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+({lixeira:"M3 6h18M9 6V4h6v2M5 6l1 14h12l1-14M10 10v6m4-6v6",enviar:"M21 3 3 10l7 3 3 8 8-18ZM10 13 21 3",alterar:"m4 16-1 5 5-1L20 8l-4-4L4 16Zm10-10 4 4"})[icone]+'"/></svg>';
  b.classList.add("rr-"+icone);
  return b;
}
const cardApi=(x,dados)=>api("/master/"+x.link_id+"/card",{lote:x.lote,ordem:x.ordem,...dados});
const unidade=x=>[x.bloco&&"Bloco "+x.bloco,x.apto&&"Apto "+x.apto,x.complemento].filter(Boolean).join(" · ");
const enderecoCompleto=x=>(x.rua||x.endereco)+", "+x.numero+(unidade(x)?" · "+unidade(x):"");
function criarUsuario(destino){
  const campo=document.createElement("input");campo.maxLength=80;campo.autocomplete="off";
  pedirConfirmacao("Novo publicador","A conta ficará pendente, sem senha. Criar o usuário não envia convite de acesso ao Anotar.",
    "Cadastrar",async erro=>{
      try{
        const u=await api("/master/usuarios",{nome:limpa(campo.value)});
        if(!usuarios.some(x=>x.id===u.id))usuarios.push({...u,pendente:true});
        const pessoa=$("rr-usuario"), anterior=pessoa.value;
        if(destino==="link")$("rr-busca").value="";
        desenharDestino();
        pessoa.value=destino==="link"?String(u.id):anterior;
        if(typeof destino==="function") await destino(u);
        return true;
      }catch(e){erro(e.message);return false}
    },painelCampo("Nome do publicador",campo));
}
function associar(x){
  const select=document.createElement("select");
  select.append(...escolhasUsuario("Selecione o usuário"),new Option("+ Novo usuário","novo"));
  const enviar=async (id)=>{
    await cardApi(x,{acao:"associar",usuario_id:id});
    await recarregarCard("Turno vinculado ao usuário.");
  };
  pedirConfirmacao("Vincular a um usuário",x.nome+" é o nome informado no link. O vínculo vale para todas as anotações deste turno.",
    "Vincular",async erro=>{
      if(select.value==="novo"){
        // Abre a próxima etapa só depois de fechar a confirmação atual.
        setTimeout(()=>criarUsuario(u=>enviar(u.id)),50);
        return true;
      }
      try{await enviar(Number(select.value));return true}catch(e){erro(e.message);return false}
    },painelCampo("Usuário da congregação",select));
}
function painelCampo(nome,controle){
  const rot=texto("label",nome);rot.append(controle);return rot;
}
async function abrirEdicao(x,b){
  const status=$("rr-exclusao-status");status.textContent="";b.disabled=true;
  try{
    const v=await cardApi(x,{acao:"revisar"}), box=texto("div","","rr-edicao"), campos={};
    for(const [k,n,max] of [["rua","Rua",150],["numero","Número",11],["complemento","Complemento",60],["bloco","Bloco",30],["apto","Apartamento",30]]){
      const campo=document.createElement("input");campo.type="text";campo.maxLength=max;campo.value=v.endereco[k]||"";
      campos[k]=campo;box.append(painelCampo(n,campo));
    }
    const terr=document.createElement("select");campos.territorio=terr;
    const opcoes=[...$("rr-territorio").options].slice(1).map(o=>o.value);
    if(v.endereco.territorio&&!opcoes.includes(String(v.endereco.territorio)))opcoes.push(String(v.endereco.territorio));
    terr.append(new Option("Sem território",""),...opcoes.map(n=>new Option("Território "+n,n)));
    terr.value=v.endereco.territorio||"";box.append(painelCampo("Território",terr));
    pedirConfirmacao("Alterar endereço?",v.total+" tentativa(s) serão ajustadas. Resultados e horários não mudam.","Salvar alterações",async erro=>{
      const ajuste=Object.fromEntries(Object.entries(campos).map(([k,f])=>[k,k==="territorio"?(Number(f.value)||null):limpa(f.value)]));
      try{await cardApi(x,{acao:"alterar",versao:v.versao,...ajuste})}catch(e){erro(e.message);return false}
      await recarregarCard("Endereço atualizado.");return true;
    },box);
  }catch(e){status.textContent=e.message}
  finally{b.disabled=false}
}
async function recarregarCard(aviso){
  const status=$("rr-exclusao-status");status.textContent=aviso;
  try{await atualizarMaster()}catch{status.textContent+=" Toque em Atualizar envios para recarregar a lista."}
}
async function abrirEnvio(x,b){
  const status=$("rr-exclusao-status");status.textContent="";b.disabled=true;
  try{
    const v=await cardApi(x,{acao:"prever"}), d=v.destino, extra=texto("div","","rr-previa"),
      lista=texto("ol","","rr-previa-lista");
    for(const t of v.tentativas)lista.append(texto("li",mostraData(t.quando)+" · "+rotulo(t.resultado)+" · "+t.usuario_nome));
    if(d.existentes)extra.append(texto("p","Já há "+d.existentes+" tentativa(s) neste card em Registros; as novas serão acrescentadas."));
    if(d.nao_visitar)extra.append(texto("p","Este envio inclui um pedido para não receber visitas e bloqueará novas visitas neste endereço."));
    extra.append(lista);
    pedirConfirmacao("Enviar para Registros?",enderecoCompleto(d)+" · Território "+d.territorio+". "+v.tentativas.length+" tentativa(s) serão enviadas.","Enviar para Registros",async erro=>{
      try{await cardApi(x,{acao:"enviar",confirmar:true,versao:v.versao})}catch(e){erro(e.message);return false}
      await recarregarCard("Enviado para Registros.");return true;
    },extra);
  }catch(e){status.textContent=e.message;if(e.status===409 && e.message.startsWith("Vincule"))b.closest(".rr-card").querySelector("details").open=true}
  finally{b.disabled=false}
}
function pintaEnvios(envios,filtro){
  const itens=envios.filter(x=>!filtro||(x.territorio?String(x.territorio):"sem")===filtro);
  const abertos=new Set(Array.from($("envios").querySelectorAll("details[open]"),el=>el.dataset.casa));
  $("envios").replaceChildren();
  if(!itens.length)$("envios").append(texto("p","Nenhum envio neste filtro.","sub"));
  const enderecos=new Map();
  for(const x of itens){
    const id=idEndereco(x);
    if(!enderecos.has(id))enderecos.set(id,[]);
    enderecos.get(id).push(x);
  }
  for(const [primeiro,...outros] of enderecos.values()){
    const endereco=enderecoCompleto(primeiro), total=primeiro.total_endereco,
      terr=primeiro.territorio?"Território "+primeiro.territorio:"Sem território",
      card=texto("div","","bloco rr-card"), det=texto("details",""),
      cab=texto("summary",endereco+" · "+total+(total===1?" tentativa":" tentativas"),"linha-info"),
      excluirCard=lixeira("Excluir todas as tentativas de "+endereco,b=>
        pedirConfirmacao("Excluir endereço?",endereco+" · "+terr+". "+(total===1?"A única tentativa será removida.":"Todas as "+total+" tentativas deste card serão removidas.")+" Os outros cards não mudam.","Excluir endereço",erro=>excluirEnvio(primeiro,true,b,erro)));
    det.dataset.casa=idEndereco(primeiro);det.open=abertos.has(det.dataset.casa);
    det.append(cab,texto("p","Último resultado: "+rotulo(primeiro.resultado),"sub"));
    const turnos=new Set();
    for(const x of [primeiro,...outros]){
      const linha=texto("p",(x.tentativa?x.tentativa+"ª tentativa · ":"")+rotulo(x.resultado),"linha-info");
      linha.append(texto("small",(x.usuario_nome||x.nome)+" · "+mostraData(x.anotado),"sub rr-autor"));
      const excluir=lixeira("Excluir tentativa de "+x.nome,b=>
        pedirConfirmacao("Excluir tentativa?",x.nome+" · "+endereco+". As outras tentativas ficam como estão.","Excluir tentativa",erro=>excluirEnvio(x,false,b,erro)));
      const item=texto("div","","rr-envio");item.append(linha);if(gestorMaster)item.append(excluir);det.append(item);
      const turno=x.link_id+":"+x.turno;
      if(!x.usuario_id&&!turnos.has(turno)){
        turnos.add(turno);
        const vincular=botao("Vincular usuário",()=>associar(x));
        vincular.setAttribute("aria-label","Vincular usuário: "+x.nome);
        det.append(vincular);
      }
    }
    const acoes=texto("div","","rr-card-acoes");
    acoes.append(lixeira("Enviar para Registros: "+endereco,b=>abrirEnvio(primeiro,b),"enviar"));
    if(gestorMaster)acoes.append(lixeira("Alterar endereço: "+endereco,b=>abrirEdicao(primeiro,b),"alterar"),excluirCard);
    card.append(det,acoes,texto("p",terr,"sub rr-territorio-card"));
    $("envios").append(card);
  }
}
const chaveConvite=id=>"anotar-master-convite:"+id;
function guardarConvite(v){
  try{sessionStorage.setItem(chaveConvite(v.id),JSON.stringify({chave:v.chave,expira:v.expira}))}catch{}
}
function esquecerConvite(id){try{sessionStorage.removeItem(chaveConvite(id))}catch{}}
function lerConvite(l){
  try{
    const v=JSON.parse(sessionStorage.getItem(chaveConvite(l.id)));
    if(v?.expira===l.expira&&/^[A-Za-z0-9_-]{43}$/.test(v.chave))return v.chave;
  }catch{}
  return "";
}
async function mostrarConvite(v,reenvio,nova){
  const area=$("compartilhar"), verificar=$("verificar"),acoes=$("compartilhar-acoes");
  const url=location.origin+"/registro-rapido#"+v.chave, ajuda=$("rr-convite-ajuda");
  area.dataset.convite=v.id;
  $("expira").textContent="Válido até "+mostraData(v.expira*1000);
  $("copiar").textContent="Copiar link";$("copia-status").textContent="";
  $("qr-rapido").hidden=true;$("qr-rapido").replaceChildren();$("mostrar-qr").setAttribute("aria-expanded","false");$("mostrar-qr").textContent="Mostrar QR Code";
  ajuda.hidden=!nova;
  ajuda.textContent=nova?"Esta é outra cópia do mesmo convite. Quem já começou um turno deve continuar pelo endereço original do link.":"";
  $("link").value=url;$("abrir").href=url;area.hidden=false;
  const conferir=async()=>{
    acoes.hidden=true;verificar.hidden=true;msg("Conferindo o convite.");
    try{
      await api("/validar",{},v.chave);if($("link").value!==url)return;
      acoes.hidden=false;
      if(reenvio&&$("qr-rapido").hidden)$("mostrar-qr").click();
      msg(reenvio?"Link e QR Code prontos pra compartilhar.":"Link gerado. Copie pra enviar pelo WhatsApp.");
    }catch(e){
      if($("link").value!==url)return;
      verificar.hidden=false;msg(e.status===410?"Este convite não está disponível. Não compartilhe.":"Não consegui verificar agora. Toque em Verificar convite.");
    }
  };
  verificar.onclick=conferir;
  await conferir();
  if(reenvio&&$("link").value===url)area.scrollIntoView({block:"nearest"});
}
async function reabrirConvite(l,b){
  b.disabled=true;
  try{
    const chave=lerConvite(l);
    if(chave){await mostrarConvite({...l,chave},true,false);return}
    const copia=await api("/master/"+l.id+"/reenviar",{reenviar:true});
    guardarConvite(copia);await mostrarConvite(copia,true,true);
  }catch(e){msg(e.message)}
  finally{b.disabled=false}
}
if(master){
  const embutido=window.self!==window.top;
  document.body.classList.toggle("embutido",embutido);
  $("nav-master").hidden=embutido;$("master").hidden=false;
  $("rr-busca").addEventListener("input",()=>desenharDestino(true));
  $("rr-usuario").addEventListener("change",()=>{ $("rr-busca").value="";desenharDestino(); });
  $("rr-filtro-pessoas").onclick=filtrarPessoasRR;
  $("rr-novo-usuario").onclick=()=>criarUsuario("link");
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
    if(!$("rr-usuario").value){msg("Selecione ou cadastre o usuário do convite.");$("rr-usuario").focus();return}
    const v=await api("/master",{criar:true,usuario_id:Number($("rr-usuario").value),horas:Number($("duracao").value),territorio:Number($("rr-territorio").value)});
    guardarConvite(v);await mostrarConvite(v,false,false);await atualizarMaster();
  }catch(e){msg(e.message)}finally{b.disabled=false}};
  $("copiar").onclick=async()=>{
    const campo=$("link"), botao=$("copiar"), status=$("copia-status"), valor=campo.value;
    try{await navigator.clipboard.writeText(valor);if(campo.value===valor){botao.textContent="✓ Copiado";status.textContent="Link copiado. Já podes colar no WhatsApp."}}
    catch{if(campo.value===valor){campo.focus();campo.select();campo.setSelectionRange(0,valor.length);status.textContent="Não consegui copiar automaticamente. Toque e segure no link e escolha Copiar."}}
  };
  atualizarMaster().catch(e=>msg(e.message));return;
}
addEventListener("hashchange",()=>location.reload());
if(!treino&&!/^[A-Za-z0-9_-]{43}$/.test(key)){avisoConvite("Link incompleto. Abra o convite que tu recebeu ou peça um novo ao responsável.");return}
const digest=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(key));
const prefix="anotar-rapido-v2:", storage=prefix+Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,"0")).join("");
const ttl=48*60*60*1000;
const novo=(nome="",fixo=false)=>({nome:nome||"",nomeConfirmado:fixo,rua:"",linhas:[],pendentes:[],volta:0,modo:"rua",turno:novoId(),fila:[],casas:{},teveEnvio:false});
let s,raw=null,ocupado=false,gpsId=0,expirado=false,erro="",guardado=true,rascunhoTimer=0;
let rascunhoEnviado="";
try{
  if(!treino)for(const k of Object.keys(localStorage)){
    if(k.startsWith(prefix)&&!(JSON.parse(localStorage.getItem(k))?.ate>Date.now()))localStorage.removeItem(k);
  }
  if(!treino){raw=localStorage.getItem(storage);s=JSON.parse(raw)}
  if(!treino&&!s){
    const anterior="anotar-rapido:"+key;
    s=JSON.parse(sessionStorage.getItem(anterior));
    if(s){
      s.validado=true;s.casas={};s.fila=[];
      if(s.enviando){s.fila.push(s.enviando.dados);aplicar(s.enviando);delete s.enviando}
      if(salvar())sessionStorage.removeItem(anterior);
    }
  }
}catch{}
s=s||novo();if(treino?.feito())s.fim=true;nomeCong(s.congregacao);
s.fila=s.fila||[];s.casas=s.casas||[];
function salvar(){
  if(treino)return true;
  try{
    if(localStorage.getItem(storage)!==raw){location.reload();return false}
    s.ate=Date.now()+ttl;
    if(s.modo==="casas"&&s.rua&&!s.encerrado){
      s.loteRua ||= novoId();s.revRua=(s.revRua||0)+1;
    }
    const atualizado=JSON.stringify(s);
    localStorage.setItem(storage,atualizado);raw=atualizado;guardado=true;
  }catch{guardado=false}
  statusEnvio();if(guardado)programarRascunho();return guardado;
}
addEventListener("storage",e=>{if(!treino&&e.key===storage&&e.newValue!==raw)location.reload()});
function programarRascunho(){
  if(treino)return;
  clearTimeout(rascunhoTimer);
  if(s.validado&&s.modo==="casas"&&s.rua&&s.loteRua&&!s.encerrado&&!s.fim&&!expirado&&navigator.onLine){
    rascunhoTimer=setTimeout(sincronizarRascunho,300);
  }
}
async function sincronizarRascunho(){
  if(!s.validado||s.modo!=="casas"||!s.rua||!s.loteRua||s.encerrado||s.fim||expirado||!navigator.onLine||ocupado||s.fila.length)return;
  const d={turno:s.turno,lote:s.loteRua,rua:s.rua,rev:s.revRua,
    linhas:s.linhas.filter(x=>x.resultado&&x.quando).map(({numero,resultado,quando})=>({numero,resultado,quando}))};
  const k=d.lote+":"+d.rev;if(k===rascunhoEnviado)return;
  try{await api("/rascunho",d);rascunhoEnviado=k}catch{}
}
function statusEnvio(){
  $("estado-envio").textContent=!guardado?"Não consegui guardar neste celular. Não feche esta tela."
    :s.fila?.length?(expirado?"Convite indisponível. Os envios pendentes estão salvos neste celular."
      :ocupado?"Enviando…":erro||"Salvo neste celular · aguardando internet"):"";
  $("repetir").hidden=ocupado||expirado||!s.fila?.length||!navigator.onLine;
}
function contagem(incluirRua=false){
  const casas={...s.casas};
  if(incluirRua&&s.modo==="casas")for(const x of s.linhas)if(x.resultado)casas[casaId(s.rua,x.numero)]={...x,rua:s.rua};
  const lista=Object.values(casas);
  return {lista,total:lista.length,nc:lista.filter(x=>x.resultado==="nc").length};
}
function resumo(c){return c.total+" "+(c.total===1?"casa anotada":"casas anotadas")+" · "+c.nc+" Não em casa";}
function pendentesVolta(){return s.pendentes.filter(v=>v.tentativa===s.volta-1)}
function pinta(){
  $("publico").hidden=!s.validado||!!s.fim||!!s.encerrado||expirado;
  $("recibo").hidden=!(s.fim||s.encerrado);
  $("recibo-titulo").textContent=s.fim?(treino?"Treinamento concluído":"Registro enviado"):"Turno encerrado neste celular";
  $("recibo-resumo").textContent=treino&&s.fim?"Nenhum registro foi enviado.":s.totalFinal?resumo({total:s.totalFinal,nc:s.ncFinal}):"";
  $("novo-turno").hidden=!!treino||!s.fim||!navigator.onLine||expirado;
  statusEnvio();
  if($("publico").hidden)return;
  $("inicio").hidden=s.modo!=="rua";$("casas").hidden=s.modo!=="casas";$("pendencias").hidden=s.modo!=="voltas";
  $("nome").value=s.nome;
  $("nome").readOnly=!!s.nomeConfirmado||s.teveEnvio;
  $("nova-rua").hidden=s.modo!=="casas";
  $("encerrar").hidden=!s.teveEnvio&&s.modo!=="casas";
  if(s.modo==="casas"){$("rua-atual").textContent=s.rua;$("rua-atual").classList.toggle("rua-do-pin",!!s.ruaDoPin);pintaLinhas()}
  if(s.modo==="voltas")pintaVolta();
  pintaTentar();
}
function pintaTentar(){
  const bt=$("tentar"), falta=s.modo==="voltas"&&pendentesVolta().length;
  bt.hidden=!!falta||!(s.pendentes.length||s.linhas.some(l=>l.resultado==="nc"));
  bt.textContent=s.modo==="voltas"?"Começar a "+(s.volta+1)+"ª volta · "+s.pendentes.length+(s.pendentes.length===1?" casa":" casas"):"Tentar de novo";
}
function pintaResultado(row,resultado){
  row.classList.toggle("resultado-marcado",!!resultado);
  for(const b of row.querySelectorAll("button[data-res]")){
    const res=b.dataset.res, marcado=res===resultado;
    b.hidden=!!resultado&&!marcado;
    b.setAttribute("aria-pressed",String(marcado));
    b.textContent=marcado&&res==="nao_visitar"?"Pediu para não visitar":rotulo(res);
    if(marcado)b.setAttribute("aria-label",rotulo(res)+". Toque para desfazer.");
    else b.removeAttribute("aria-label");
  }
}
function pintaLinhas(){
  const caixa=$("linhas");caixa.replaceChildren();
  s.linhas.forEach((l,i)=>{
    const row=texto("div","","numero"), n=document.createElement("input");
    n.inputMode="numeric";n.maxLength=11;n.placeholder="Nº";n.autocomplete="off";n.setAttribute("aria-label","Número da casa "+(i+1));n.value=l.numero;n.disabled=false;
    const contato=texto("p","","contato-recente");contato.hidden=true;contato.setAttribute("aria-live","polite");
    let espera, consulta=0;
    const verificar=()=>{
      clearTimeout(espera);contato.hidden=true;contato.textContent="";
      const rodada=++consulta, numero=n.value.trim(), rua=s.rua;
      if(treino||!navigator.onLine||l.resultado||!/^\d{1,8}$/.test(numero))return;
      espera=setTimeout(async()=>{
        if(!n.isConnected||l.resultado||s.modo!=="casas")return;
        try{
          const r=await api("/contato-recente",{rua,numero});
          const dias=r.dias_desde_contato;
          if(!navigator.onLine||!n.isConnected||rodada!==consulta||l.resultado||s.modo!=="casas"||s.rua!==rua||!Number.isInteger(dias))return;
          contato.hidden=false;
          contato.textContent=dias===0?"Já houve um contato neste endereço hoje.":"Já houve um contato neste endereço há "+(dias===1?"1 dia.":dias+" dias.");
        }catch{} // a consulta nunca atrapalha a anotação
      },550);
    };
    n.addEventListener("input",()=>{l.numero=n.value;l.resultado="";l.quando=0;pintaResultado(row,l.resultado);salvar();pintaTentar();verificar()});
    row.append(n);
    for(const res of l.resultado==="nao_visitar"?["nc","atendeu","nao_visitar"]:["nc","atendeu"]){
      const b=botao(rotulo(res),()=>{
        if(l.resultado===res){
          l.resultado="";l.quando=0;pintaResultado(row,l.resultado);salvar();pintaTentar();
          row.querySelector('button[data-res="nc"]').focus({preventScroll:true});verificar();return;
        }
        const num=limpa(n.value).toUpperCase();
        if(!/^[0-9]{1,10}[A-Z]?$/.test(num)){msg("Digite o número da casa primeiro.");n.focus();return}
        if(s.linhas.some((a,j)=>j!==i&&limpa(a.numero).toUpperCase()===num)){msg("Este número já está nesta rua.");n.focus();return}
        l.numero=num;l.resultado=res;l.quando=Date.now();msg("");pintaTentar();verificar();
        if(i===s.linhas.length-1&&s.linhas.length<80){
          s.linhas.push(linhaVazia());salvar();pintaLinhas();
          window.focarCampoAnotar($("linhas").children[i+1].querySelector("input"));
        }else{pintaResultado(row,l.resultado);salvar()}
      });
      b.dataset.res=res;if(res==="nao_visitar")b.classList.add("discreto");b.setAttribute("aria-pressed",String(l.resultado===res));row.append(b);
    }
    pintaResultado(row,l.resultado);row.append(contato);caixa.append(row);if(l.numero&&!l.resultado)verificar();
  });
}
function pintaVolta(){
  $("volta").textContent=s.volta+"ª volta";
  const at=pendentesVolta(), div=$("lista-pendente");div.replaceChildren();
  $("pendencias-ajuda").textContent=at.length?(at.length===1?"Falta 1 casa nesta volta.":"Faltam "+at.length+" casas nesta volta."):s.pendentes.length?"Terminou esta volta. Se quiser, comece a próxima.":"Não ficou nenhuma casa pra tentar neste turno.";
  const ruas=new Map();
  for(const v of at){
    let sec=ruas.get(v.rua);
    if(!sec){sec=texto("div","","bloco");sec.append(texto("h3",v.rua));div.append(sec);ruas.set(v.rua,sec)}
    const row=texto("div","","numero");row.append(texto("strong",v.numero));
    for(const res of ["nc","atendeu"]){
      const b=botao(rotulo(res),()=>prepara(v.rua,[{numero:v.numero,resultado:res,quando:Date.now()}],"retorno",v.id));b.dataset.res=res;if(res==="nao_visitar")b.classList.add("discreto");row.append(b);
    }
    sec.append(row);
  }
}
function prepararRecibo(){
  if(!s.encerrado||s.fila.length)return;
  s={fim:true,validado:true,totalFinal:s.totalFinal,ncFinal:s.ncFinal,nomeFixo:s.nomeConfirmado?s.nome:"",congregacao:s.congregacao,fila:[]};salvar();
  window.celebrarEnvioRapido?.();
}
function aplicar({dados,destino,retorno}){
  s.teveEnvio=true;
  for(const v of dados.linhas)s.casas[casaId(dados.rua,v.numero)]={rua:dados.rua,numero:v.numero,resultado:v.resultado};
  if(retorno){
    const v=s.pendentes.find(x=>x.id===retorno);
    if(v){v.tentativa++;if(dados.linhas[0].resultado!=="nc"||v.tentativa>=4)s.pendentes=s.pendentes.filter(x=>x.id!==retorno)}
  }else{
    for(const v of dados.linhas){
      const id=casaId(dados.rua,v.numero);s.pendentes=s.pendentes.filter(x=>x.id!==id);
      if(v.resultado==="nc")s.pendentes.push({id,rua:dados.rua,numero:v.numero,tentativa:1});
    }
    s.rua="";s.ruaDigitada="";s.linhas=[];s.loteRua=null;s.revRua=0;$("rua").value="";
  }
  if(destino==="fim")encerrarLocal();
  if(destino==="voltas"){s.modo="voltas";s.volta=s.pendentes.length?Math.min(...s.pendentes.map(v=>v.tentativa))+1:2}
  if(destino==="nova"){s.modo="rua";limpaGps()}
}
function encerrarLocal(){
  const c=contagem(), obs=(s.observacao||"").trim();
  if(obs&&!treino)s.fila.push({tipo:"relatorio",turno:s.turno,observacao:obs});
  s.encerrado=true;s.totalFinal=c.total;s.ncFinal=c.nc;prepararRecibo();
}
function prepara(rua,linhas,destino,retorno=null){
  if(expirado||s.encerrado||s.fim)return;
  if(s.fila.length>=300){msg("Conecte à internet para enviar as anotações antes de continuar.");return}
  const dados={nome:s.nome,rua,linhas,lote:retorno?novoId():s.loteRua||novoId(),turno:s.turno,retorno:!!retorno};
  if(!treino)s.fila.push(dados);aplicar({dados,destino,retorno});
  salvar();msg(destino==="nova"?"Agora escolha a próxima rua.":"");pinta();enviar();
  if(destino==="nova")$("gps").focus({preventScroll:true});
  if(destino==="voltas")$("volta").focus({preventScroll:true});
}
async function enviar(){
  if(treino||ocupado||!s.fila.length||!navigator.onLine)return;
  ocupado=true;erro="";statusEnvio();
  try{
    while(s.fila.length){
      const lote=s.fila[0];
      await api(lote.tipo==="relatorio"?"/relatorio":"/enviar",lote);
      s.fila.shift();salvar();
    }
    prepararRecibo();
    if(!s.fim&&!expirado)msg("Anotações enviadas.");
  }catch(e){
    if(e.status===410)expirado=true;
    erro=e.status?"Não consegui enviar. As anotações continuam neste celular.":"Salvo neste celular · aguardando internet";
  }finally{ocupado=false;if(s.fim||s.encerrado||expirado)pinta();else statusEnvio();programarRascunho()}
}
function acao(destino){
  if(expirado||s.encerrado||s.fim)return;
  if(s.modo==="casas"){
    const usadas=s.linhas.filter(x=>x.numero.trim()||x.resultado);
    if(usadas.some(x=>!x.resultado||!x.quando||!/^[0-9]{1,10}[A-Za-z]?$/.test(limpa(x.numero)))){
      msg("Confira o número e marque o resultado de cada casa.");return;
    }
    if(destino==="revisar"&&(usadas.length||s.teveEnvio)){revisar();return}
    if(usadas.length){prepara(s.rua,usadas.map(x=>({...x,numero:limpa(x.numero).toUpperCase()})),destino);return}
    if(!s.teveEnvio){msg("Anote pelo menos uma casa antes de continuar.");return}
  }
  if(destino==="revisar"){revisar();return}
  if(destino==="fim"){encerrarLocal();salvar();pinta();enviar();return}
  if(destino==="nova"){s.rua="";s.ruaDigitada="";s.linhas=[];s.loteRua=null;s.revRua=0;s.modo="rua";limpaGps();$("rua").value=""}
  if(destino==="voltas"&&s.pendentes.length){s.modo="voltas";s.volta=Math.min(...s.pendentes.map(v=>v.tentativa))+1}
  salvar();pinta();msg("");
  if(destino==="voltas")$("volta").focus({preventScroll:true});
}
function revisar(){
  const c=contagem(true);$("revisar-resumo").textContent=resumo(c);
  $("revisar-detalhes").open=false;
  $("rr-observacao").value=s.observacao||"";
  $("revisar-lista").replaceChildren(...c.lista.map(v=>texto("li",v.rua+", "+v.numero+" · "+rotulo(v.resultado))));
  $("revisar").showModal();
}
function limpaGps(){gpsId++;$("gps-msg").textContent="";$("gps-opcoes").replaceChildren();$("gps").disabled=false}
$("nome").oninput=()=>{s.nome=$("nome").value;salvar()};
let ruaTimer, ruaVez=0;
function limparSugestoes(){
  clearTimeout(ruaTimer);ruaVez++;$("rua-opcoes").replaceChildren();
}
$("rua").oninput=()=>{
  $("rua").classList.remove("rua-do-pin");
  s.ruaDigitada=$("rua").value;salvar();limparSugestoes();
  const termo=limpa(s.ruaDigitada), vez=ruaVez;
  if(termo.length<3||!navigator.onLine)return;
  ruaTimer=setTimeout(async()=>{
    try{
      const r=await api("/ruas",{termo});
      if(vez!==ruaVez||s.modo!=="rua"||limpa($("rua").value)!==termo)return;
      for(const rua of r.ruas)$("rua-opcoes").append(botao(rua,()=>{
        limparSugestoes();limpaGps();$("rua").classList.remove("rua-do-pin");$("rua").value=rua;s.ruaDigitada=rua;salvar();$("confirma-rua").focus();
      }));
    }catch{}
  },250);
};
$("rua").value=s.ruaDigitada||"";
$("escolha-rua").onsubmit=e=>{
  e.preventDefault();if(expirado)return;
  const nome=limpa($("nome").value),rua=limpa($("rua").value);
  if(!nome){msg("Digite teu nome primeiro.");$("nome").focus();return}
  if(!rua){msg("Digite a rua ou use o pin.");$("rua").focus();return}
  limparSugestoes();s.nome=nome;s.rua=rua;s.ruaDoPin=$("rua").classList.contains("rua-do-pin");$("rua").classList.remove("rua-do-pin");s.ruaDigitada="";s.modo="casas";s.linhas=[linhaVazia()];limpaGps();salvar();pinta();msg("");
  window.focarCampoAnotar($("linhas").querySelector("input"));
};
$("gps").onclick=()=>{
  if(!navigator.onLine){$("gps-msg").textContent="Sem internet. Digite o nome da rua.";return}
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
      for(const rua of r.ruas)$("gps-opcoes").append(botao(rua,()=>{limparSugestoes();limpaGps();$("rua").classList.add("rua-do-pin");$("rua").value=rua;s.ruaDigitada=rua;salvar();$("confirma-rua").focus()}));
    }catch(e){
      if(e.status===410&&id===gpsId){fim("");avisoConvite(e.message)}
      else fim("Não consegui localizar. Digite o nome da rua.");
    }
  },()=>fim("Não consegui acessar a localização. Digite o nome da rua."),{enableHighAccuracy:true,timeout:8500,maximumAge:5000});
};
$("nova-rua").onclick=()=>acao("nova");
$("tentar").onclick=()=>acao("voltas");
$("encerrar").onclick=()=>acao("revisar");
$("rr-observacao").oninput=()=>{s.observacao=$("rr-observacao").value;salvar()};
$("confirmar-fim").onclick=async()=>{
  if(!treino){$("revisar").close();acao("fim");return}
  const b=$("confirmar-fim");b.disabled=true;
  try{await treino.concluir();$("revisar").close();acao("fim")}
  catch(e){$("revisar").close();if(e.status===410){expirado=true;pinta()}msg(e.status?e.message:"Conecte à internet para concluir o treino.")}
  finally{b.disabled=false}
};
$("voltar-revisao").onclick=()=>$("revisar").close();
$("repetir").onclick=enviar;
$("novo-turno").onclick=()=>{
  if(treino)return;
  s={...novo(s.nomeFixo,!!s.nomeFixo),validado:true,congregacao:s.congregacao};salvar();msg("");pinta();
};
async function conferir(){
  try{
    const v=await api("/validar",{});
    if(treino&&!s.fim)$("treino-aviso").lastChild.textContent="Use números de exemplo. Nada será salvo em Registros. · "+v.territorio;
    const estavaBloqueado=expirado;expirado=false;s.validado=true;
    if(!s.fim&&v.nome){s.nome=v.nome;s.nomeConfirmado=true}
    const mudouCong=v.congregacao!==s.congregacao;
    s.congregacao=v.congregacao;nomeCong(s.congregacao);
    if(!raw||mudouCong||v.nome&&!s.fim)salvar();
    if($("publico").hidden||estavaBloqueado||s.fim)pinta();
    if(!treino&&"serviceWorker" in navigator)navigator.serviceWorker.register("/offline.js").catch(()=>{});
    enviar();programarRascunho();
  }catch(e){
    if(e.status===410){expirado=true;avisoConvite(s.validado?"Convite indisponível. O que ainda não foi enviado continua salvo neste celular por um tempo.":"Este link venceu ou foi encerrado. Peça outro ao responsável.");if(s.fila.length)enviar()}
    else if(!s.validado)msg("Sem conexão. Abra o link com internet para começar.");
    pinta();
  }
}
addEventListener("online",conferir);
addEventListener("offline",()=>{document.querySelectorAll("#linhas .contato-recente").forEach(el=>{el.hidden=true;el.textContent=""});statusEnvio()});
if(s.validado||s.fim){pinta();if(!s.fim&&!s.encerrado&&s.nome)msg("Continuando teu turno neste celular.")}
if(treino&&s.fim)pinta();
else if(navigator.onLine)conferir();
else if(!s.validado)msg("Sem conexão. Abra o link com internet para começar.");
})();
