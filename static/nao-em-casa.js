(async()=>{
"use strict";
const root=document.getElementById("nc-app"), ext=document.getElementById("nc-publico");
const treino=window.treinoAnotar?.tipo==="nc"?window.treinoAnotar:null;
const token=location.hash.match(/^#nc-([A-Za-z0-9_-]{43})$/)?.[1];
const E=(tag,text="",cls="")=>{const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e};
const B=(label,fn,cls="")=>{const b=E("button",label,cls);b.type="button";b.onclick=fn;return b};
const opt=(label,value)=>new Option(label,value);
const prefix="/api/nao-em-casa";
const rotulosNC={nc:"Não em casa",atendeu:"Atendeu",re:"Revisita",eb:"Estudo",nao_visitar:"Não visitar"};
const dia=t=>new Date(t*1000).toLocaleString("pt-BR",{timeZone:"America/Sao_Paulo",dateStyle:"short",timeStyle:"short"});
const statusLista=l=>l.ativa!==false&&l.encerramento_manual?"Até o dirigente encerrar":(l.ativa!==false?"Até ":"Encerrada em ")+dia(l.expira);
const casaTexto=a=>a.rua+", "+a.numero+(a.unidade?" · "+a.unidade:"");
function rotaSemGps(a,cidade){
  const box=E("div"),link=window.AnotarMaps.link(a.rua,a.numero,cidade);
  link.title="Abrir primeiro endereço";link.setAttribute("aria-label","Abrir primeiro endereço no Google Maps");
  box.append(E("p","Não foi possível comparar as distâncias. Podes começar pelo primeiro endereço pendente:"),E("strong",a.rua+", "+a.numero));
  modal("Abrir rota",box,[link]);
}
function rotaMaisProxima(l,casas,rotulo){
  return window.AnotarMaps.proxima(casas,l.pontos_navegacao||{},l.cidade_navegacao||"",rotaSemGps,rotulo);
}

async function api(url,j,pub=false){
  const c=new AbortController(),timer=setTimeout(()=>c.abort(),12000);
  try{
    const r=await fetch(prefix+url,{method:j?"POST":"GET",credentials:pub?"omit":"same-origin",cache:"no-store",
      signal:c.signal,headers:j?{"Content-Type":"application/json"}:{},body:j?JSON.stringify(j):undefined});
    const v=await r.json().catch(()=>null);
    if(r.status>=500)throw Object.assign(new Error("O servidor não conseguiu completar esta operação. Tente novamente."),{status:r.status});
    if(!r.ok)throw Object.assign(new Error(v?.erro||"Não foi possível completar."),{status:r.status});
    if(v===null)throw Object.assign(new Error("O servidor devolveu uma resposta inesperada. Tente novamente."),{status:502});
    return v;
  }catch(e){
    if(e.status)throw e;
    if(e.name==="AbortError")throw new Error("O servidor demorou para responder. Tente novamente.");
    throw new Error("Sem conexão. Confira a internet e tente novamente.");
  }
  finally{clearTimeout(timer)}
}
let modalSeq=0;
function modal(t,content,actions){
  const d=E("dialog","","nc-modal"), a=E("div","","nc-acoes");
  const close=B("",()=>d.close(),"modal-fechar-x");
  close.setAttribute("aria-label","Fechar");
  close.innerHTML='<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true" focusable="false"><path d="m6 6 12 12M18 6 6 18"/></svg>';
  const titulo=E("h3",t);titulo.id="nc-modal-titulo-"+(++modalSeq);
  d.setAttribute("aria-labelledby",titulo.id);close.autofocus=true;
  const topo=E("div","","u-modal-topo modal-topo-x");topo.append(titulo,close);
  a.append(...actions);d.append(topo,content,a);document.body.append(d);
  d.addEventListener("close",()=>d.remove(),{once:true});d.showModal();
  return d;
}
function icone(tipo,rotulo,fn){
  const b=B("",fn,"nc-icone");
  const paths={enviar:"M22 2 9.5 14.5M22 2l-8 20-4.5-7.5L2 10 22 2Z",link:"M10 13a3.5 3.5 0 0 0 5 0l4-4a3.5 3.5 0 0 0-5-5l-2 2m2 5a3.5 3.5 0 0 0-5 0l-4 4a3.5 3.5 0 0 0 5 5l2-2",qr:"M3 3h6v6H3zm12 0h6v6h-6zM3 15h6v6H3zm12 0h2m4 0v6h-6v-2",editar:"M15 5l4 4M4 20l4-1 12-12-4-4L4 15l0 5Z",reorganizar:"M4 11a8 8 0 0 1 14-5l2 2m0-5v5h-5M20 13a8 8 0 0 1-14 5l-2-2m0 5v-5h5",lixeira:"M3 6h18M8 6V4h8v2m3 0-1 14H6L5 6m5 4v6m4-6v6"};
  b.title=rotulo;b.setAttribute("aria-label",rotulo);
  b.innerHTML='<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="'+paths[tipo]+'"/></svg>';
  return b;
}
const campo=(label,el)=>{const l=E("label",label);l.append(el);return l};
function ler(k,d){try{return JSON.parse(localStorage.getItem(k))??d}catch{return d}}
function salvar(k,v){try{localStorage.setItem(k,JSON.stringify(v));return true}catch{return false}}
function filaTela(container,usuario,chavePublica=null,digest="",demo=null){
  const externo=!!chavePublica||!!demo;
  const key=externo?"anotar-nc:publico:"+digest:"anotar-nc:conta:"+usuario.congregacao?.id+":"+usuario.id;
  const cache=key+":listas", fila=key+":fila";
  const s=E("p","","nc-status"), wrap=E("div");
  s.setAttribute("role","status");container.replaceChildren(s,wrap);
  let listas=[], mandando=false, repetir=false, repetirManual=false, final=!!demo?.feito(), enviandoTreino=false;
  let recuperacaoAberta=false;
  const mesma=(a,b)=>a.lista===b.lista&&a.casa===b.casa&&(a.tentativa||1)===(b.tentativa||1);
  const mesmaCasa=(a,b)=>a.lista===b.lista&&a.casa===b.casa;
  const enderecoFila=x=>x.endereco||"Lista "+x.lista+" · endereço "+x.casa;
  const etiquetaFila=x=>x.falha?"Não enviado: "+x.falha:"Aguardando envio.";
  const permanentes=new Set([400,404,409,410,413,422]);
  function filaComEnderecos(){
    const q=ler(fila,[]), antiga=ler(cache,{});
    let mudou=false;
    const enriquecida=q.map(x=>{
      if(x.endereco)return x;
      const a=[...listas,...(antiga.listas||[])].find(l=>l.id===x.lista)?.casas.find(v=>v.id===x.casa);
      if(!a)return x;
      mudou=true;return {...x,endereco:casaTexto(a),territorio:a.territorio};
    });
    // Em aparelhos antigos, guardar o endereço antes de a lista expirar ou desaparecer.
    // Se faltar espaço, preservar o cache anterior para ainda poder identificar a fila.
    return {q:enriquecida,guardado:!mudou||salvar(fila,enriquecida)};
  }
  function alterarFila(x,fn){
    return salvar(fila,ler(fila,[]).flatMap(a=>mesma(a,x)?fn(a):[a]));
  }
  function copiarPendencias(q){
    const texto=["Anotações de Não em Casa não enviadas — verificar antes de lançar novamente.",...q.map(x=>
      enderecoFila(x)+(x.territorio?" · Território "+x.territorio:"")+" · "+(rotulosNC[x.resultado]||x.resultado)+
      " · Tentativa "+(x.tentativa||1)+" · "+dia(x.quando/1000)+" · "+etiquetaFila(x))].join("\n");
    const box=E("div"), campoTexto=E("textarea"), msg=E("p","Selecione e copie para apresentar à liderança.","nc-nota");
    campoTexto.readOnly=true;campoTexto.value=texto;campoTexto.rows=9;campoTexto.style.width="100%";campoTexto.style.fontSize="16px";campoTexto.setAttribute("aria-label","Relatório de anotações não enviadas");
    box.append(campoTexto,msg);
    modal("Anotações não enviadas",box,[B("Copiar relatório",async()=>{
      try{await navigator.clipboard.writeText(texto);msg.textContent="Relatório copiado. As anotações continuam neste aparelho.";}
      catch{campoTexto.focus();campoTexto.select();msg.textContent="Selecione e copie o texto.";}
    },"nc-primario")]);
  }
  function removerPendencia(x){
    const box=E("div"), msg=E("p","","nc-status");
    box.append(E("p",enderecoFila(x)+" · "+(rotulosNC[x.resultado]||x.resultado)),
      E("p","Remova somente se esta anotação já foi conferida pela liderança. Isso não altera registros no servidor."),msg);
    const d=modal("Remover anotação do aparelho?",box,[B("Remover anotação",()=>{
      if(mandando){msg.textContent="A sincronização está em andamento. Tente depois.";return;}
      const q=ler(fila,[]);
      if(q.some(a=>mesmaCasa(a,x)&&(a.tentativa||1)>(x.tentativa||1))){msg.textContent="Confira primeiro as tentativas posteriores deste endereço.";return;}
      const atual=q.find(a=>mesma(a,x));
      if(!atual||atual.resultado!==x.resultado||atual.quando!==x.quando){msg.textContent="A anotação mudou. Feche e confira a fila novamente.";return;}
      if(!alterarFila(x,()=>[])){msg.textContent="Não consegui atualizar a fila.";return;}
      d.close();s.textContent="Anotação removida deste aparelho após conferência.";render();
    })]);
  }
  function montarRecuperacao(q){
    const card=E("article","","nc-card nc-recuperacao"),det=E("details"), itens=E("div");
    const falhas=q.filter(x=>x.falha).length;
    det.open=recuperacaoAberta||falhas>0;
    det.ontoggle=()=>{recuperacaoAberta=det.open};
    det.append(E("summary","Anotações não enviadas ("+q.length+")"));
    itens.append(E("p","As anotações permanecem neste aparelho, mesmo que a lista encerre. Confira as recusadas com a liderança.","nc-nota"));
    const acoes=E("div","","nc-acoes");
    const sync=B("Sincronizar anotações",()=>carregar(true,true),"nc-primario");
    sync.disabled=mandando;
    acoes.append(sync,B("Ver relatório",()=>copiarPendencias(filaComEnderecos().q)));
    for(const x of q){
      const row=E("div"), aux=E("p",etiquetaFila(x),"nc-status");
      row.style.cssText="border-top:1px solid var(--line);padding:.5rem 0;overflow-wrap:anywhere";
      row.append(E("strong",enderecoFila(x)),E("p",(x.territorio?"Território "+x.territorio+" · ":"")+
        (rotulosNC[x.resultado]||x.resultado)+" · Tentativa "+(x.tentativa||1)+" · "+dia(x.quando/1000),"nc-nota"),aux);
      if(x.falha&&x.permanente&&!q.some(y=>mesmaCasa(x,y)&&(y.tentativa||1)>(x.tentativa||1))){
        const btn=B("Remover após conferência",()=>removerPendencia(x));btn.disabled=mandando;row.append(btn);
      }
      itens.append(row);
    }
    det.append(itens);card.append(det,acoes);wrap.append(card);
  }
  const resultados=new Map(), rodadas=new Map(), abertas=new Set();
  const chaveVoltas=key+":voltas";
  const salvas=demo?{}:ler(chaveVoltas,{});
  for(const [id,d] of Object.entries(salvas||{})){
    if(d?.expira>Date.now()&&Array.isArray(d.casas))rodadas.set(Number(id),new Map(d.casas));
  }
  function guardarVolta(l,casas){
    rodadas.set(l.id,casas);
    if(demo)return;
    const atual=ler(chaveVoltas,{});
    for(const [id,d] of Object.entries(atual))if(d.expira<=Date.now())delete atual[id];
    atual[l.id]={expira:l.expira*1000,casas:[...casas]};
    salvar(chaveVoltas,atual);
  }
  const ultimo=(a,q)=>q.filter(x=>x.casa===a.id).at(-1)||resultados.get(a.id);
  const tentativas=(a,q)=>Math.max(a.tentativas||0,a.estado?1:0,ultimo(a,q)?.tentativa||0);
  async function concluirTreino(){
    if(enviandoTreino||!resultados.size)return;
    enviandoTreino=true;render();
    try{await demo.concluir();final=true;resultados.clear();s.textContent="";window.celebrarEnvioRapido?.()}
    catch(e){s.textContent=e.status?e.message:"Conecte à internet para concluir o treino.";if(e.status===410){listas=[];resultados.clear()}}
    finally{enviandoTreino=false;render()}
  }
  function nomeCong(nome){
    if(!externo)return;
    const el=document.getElementById("cong-nome");
    if(el){el.textContent=nome||"";el.hidden=!nome}
  }
  function render(){
    wrap.replaceChildren();
    if(final){
      const card=E("div","","nc-card");
      card.append(E("h3","Treinamento concluído"),E("p","Nenhum registro foi enviado."));wrap.append(card);return;
    }
    const q=demo?[]:filaComEnderecos().q;
    if(!listas.length)wrap.append(E("p","Nenhuma lista ativa.","nc-nota"));
    for(const l of listas){
      const card=E("article","","nc-card");
      const topoRota=E("div","","nc-rota-cab");topoRota.append(E("h3",externo?l.nome:"Minha lista"));
      card.append(topoRota,E("p",statusLista(l),"nc-nota"));
      const feito=a=>!!(a.estado||ultimo(a,q));
      const concluidas=l.casas.filter(feito).length;
      const progresso=E("progress");progresso.max=l.casas.length||1;progresso.value=concluidas;progresso.className="nc-minha-progresso";
      card.append(E("p",concluidas+" de "+l.casas.length+" endereços anotados","nc-nota"),progresso);
      const det=E("details"), pendentes=E("div"), rodada=rodadas.get(l.id);
      det.open=abertas.has(l.id);
      const resumo=E("summary"), seta=E("span",det.open?"⌄":"›");seta.setAttribute("aria-hidden","true");
      resumo.style.display="flex";resumo.style.justifyContent="space-between";
      resumo.append(E("span","Anotações feitas ("+concluidas+")"),seta);
      det.ontoggle=()=>{if(det.open)abertas.add(l.id);else abertas.delete(l.id);seta.textContent=det.open?"⌄":"›"};
      det.append(resumo);
      const possiveis=l.casas.filter(a=>(ultimo(a,q)?.resultado||a.resultado)==="nc"&&tentativas(a,q)<4&&a.estado!=="arquivado"&&ultimo(a,q)?.acao!=="corrigir");
      const emVolta=a=>possiveis.includes(a)&&rodada?.get(a.id)===tentativas(a,q);
      const marcada=a=>feito(a)&&!emVolta(a);
      const faltam=l.casas.filter(emVolta).length;
      const restantes=l.casas.filter(a=>!marcada(a)).length;
      if(restantes)card.append(B("Próximo endereço · "+restantes+" pendentes",()=>pendentes.querySelector(".nc-casa")?.scrollIntoView({block:"center"}),"nc-primario"));
      resumo.firstElementChild.textContent="Anotações feitas ("+l.casas.filter(marcada).length+")";
      if(faltam)card.append(E("p","Nova volta · "+faltam+(faltam===1?" endereço falta":" endereços faltam"),"nc-nota"));
      const ruas=new Map();
      if(!demo&&l.casas.some(a=>!marcada(a))&&Date.now()<l.expira*1000)
        topoRota.append(rotaMaisProxima(l,()=>l.casas.filter(a=>!marcada(a)),"Google Maps: casa pendente mais próxima da lista"));
      for(const a of [...l.casas.filter(a=>!marcada(a)),...l.casas.filter(marcada)]){
        const titulo=(l.blocos>1&&a.bloco?"Bloco "+a.bloco+" · ":"")+a.rua+" · Território "+a.territorio;
        const alvo=marcada(a)?det:pendentes;
        if(ruas.get(alvo)!==titulo){
          ruas.set(alvo,titulo);
          const cabRua=E("div","","nc-rota-cab");cabRua.append(E("h4",titulo));
          if(!demo&&!marcada(a)&&Date.now()<l.expira*1000)cabRua.append(rotaMaisProxima(l,
            ()=>l.casas.filter(x=>!marcada(x)&&x.rua===a.rua&&x.territorio===a.territorio&&x.bloco===a.bloco),
            "Google Maps: primeira casa pendente em "+a.rua));
          alvo.append(cabRua);
        }
        const row=E("div","","nc-casa"), n=E("span",a.numero+(a.unidade?" · "+a.unidade:""));
        if(a.unidade||String(a.numero).trim().length>5)row.classList.add("nc-casa-longa");
        const p=ultimo(a,q);
        row.append(n);
        if(marcada(a)){
          const marcado=p?.resultado||a.resultado;
          const status=E("div"), selo=E("span",rotulosNC[marcado],"nc-selo");
          selo.dataset.res=marcado;
          const linha=E("div","","nc-selo-linha");linha.append(selo);
          if(["nc","atendeu"].includes(marcado)&&Date.now()<l.expira*1000&&(demo||p&&!p.acao||a.pode_corrigir&&!p)){
            const editar=icone("editar","Alterar resultado: "+casaTexto(a),()=>editarResultado(l,a,marcado));
            editar.classList.add("nc-editar-resultado");editar.disabled=mandando;linha.append(editar);
          }
          status.append(linha);
          if((p&&!demo)||a.estado==="revisar")status.append(E("small",p?(p.falha?"Não enviado":"Aguardando envio"):"Em conferência","nc-selo-status"));
          const n=tentativas(a,q);
          if(n>1)status.append(E("small",n+" tentativas","nc-selo-status"));
          row.append(status);
        }else{
          const b1=B("Não em casa",()=>confirmarResultado(l,a,"nc"),"nc-ausente");
          const b2=B("Atendeu",()=>confirmarResultado(l,a,"atendeu"),"nc-atendeu");
          b1.disabled=b2.disabled=Date.now()>=l.expira*1000;
          row.append(b1,b2);
          if(!externo){
            const outro=B("Outro",()=>outros(l,a),"nc-outro");
            outro.disabled=b1.disabled;
            outro.setAttribute("aria-label","Outros resultados: "+casaTexto(a));
            row.append(outro);
          }
        }
        alvo.append(row);
      }
      card.append(pendentes);
      if(l.casas.some(marcada))card.append(det);
      if(concluidas===l.casas.length&&possiveis.length&&!l.casas.some(emVolta)&&Date.now()<l.expira*1000){
        card.append(B("Tentar novamente ("+possiveis.length+")",()=>{
          guardarVolta(l,new Map(possiveis.map(a=>[a.id,tentativas(a,q)])));render();
        },"nc-primario"));
      }
      if(!l.casas.length)card.append(E("p","Não há endereços disponíveis nesta lista.","nc-nota"));
      wrap.append(card);
    }
    if(q.length)montarRecuperacao(q);
    if(demo&&listas.length){
      const enviar=B("Enviar e encerrar",concluirTreino,"nc-primario nc-treino-fim");
      enviar.disabled=enviandoTreino||!resultados.size;wrap.append(enviar);
    }
  }
  function outros(l,a){
    const box=E("div","","nc-opcoes");
    const d=modal("Outros resultados",box,[]);
    for(const r of ["re","eb","nao_visitar"]){
      const b=B(rotulosNC[r],()=>{d.close();detalhar(l,a,r)});
      b.dataset.res=r;box.append(b);
    }
  }
  function detalhar(l,a,resultado){
    const box=E("div","","nc-detalhes"), msg=E("p","","nc-status");
    msg.setAttribute("role","alert");
    const nome=E("input"), tel=E("input"), cons=E("input"), dia=E("input"), hora=E("input"), obs=E("textarea");
    nome.maxLength=80;tel.type="tel";tel.maxLength=20;cons.type="checkbox";
    dia.type="date";dia.max="2027-01-31";hora.type="time";obs.maxLength=1000;obs.rows=2;
    box.append(E("p",casaTexto(a),"nc-nota"));
    if(resultado!=="nao_visitar"){
      const consentimento=E("label","","anotar-consentimento");
      consentimento.append(cons,E("span","A pessoa concordou em guardar o contato"));
      box.append(campo("Nome do morador (opcional)",nome),campo("WhatsApp (opcional)",tel),consentimento);
    }
    if(resultado==="re")box.append(campo("Próxima visita (opcional)",dia),campo("Hora (opcional)",hora));
    box.append(campo("Observações (opcional)",obs),msg);
    const confirmar=B("Confirmar",async()=>{
      if((nome.value.trim()||tel.value.trim())&&!cons.checked){msg.textContent="Confirme que a pessoa concordou em guardar o contato.";cons.focus();return;}
      if(hora.value&&!dia.value||!dia.checkValidity()){msg.textContent="Confira o dia e a hora da próxima visita.";dia.focus();return;}
      if(!navigator.onLine){msg.textContent="Conecte-se à internet para salvar este resultado.";return;}
      confirmar.disabled=true;msg.textContent="";
      try{
        const tentativa=tentativas(a,ler(fila,[]))+1;
        await api("/minhas/"+l.id,{casa:a.id,tentativa,resultado,quando:Date.now(),contato:nome.value.trim(),contato_tel:tel.value.trim(),
          consentiu:cons.checked,proximo_dia:dia.value,proximo_hora:hora.value,obs:obs.value.trim()});
        a.resultado=resultado;a.estado="enviado";a.tentativas=tentativa;render();d.close();s.textContent="Resultado salvo.";await carregar();
      }catch(e){msg.textContent=[404,409,410].includes(e.status)?e.message+" Os dados continuam neste formulário; não foram enviados. Fala com o dirigente antes de fechar.":e.message;}
      finally{confirmar.disabled=false;}
    },"nc-primario");
    const d=modal(rotulosNC[resultado],box,[confirmar]);
  }
  function confirmarResultado(l,a,resultado){
    const box=E("div"),selo=E("span",rotulosNC[resultado],"nc-selo");
    selo.dataset.res=resultado;box.append(E("p",casaTexto(a),"nc-nota"),selo);
    const d=modal("Confirmar resultado?",box,[B("Confirmar",()=>{d.close();marcar(l,a,resultado)},"nc-primario")]);
  }
  function editarResultado(l,a,anterior){
    const novo=anterior==="nc"?"atendeu":"nc";
    const box=E("div"),msg=E("p","","nc-status"),selo=E("span",rotulosNC[novo],"nc-selo");
    selo.dataset.res=novo;box.append(E("p",casaTexto(a),"nc-nota"),E("p","De "+rotulosNC[anterior]+" para:"),selo,msg);
    const d=modal("Alterar resultado?",box,[B("Confirmar",async()=>{
      if(mandando){msg.textContent="Aguarde a sincronização.";return}
      const atual=listas.find(x=>x.id===l.id)?.casas.find(x=>x.id===a.id);
      if(!atual||Date.now()>=l.expira*1000){msg.textContent="A lista encerrou ou mudou. Atualize antes de alterar.";return}
      const q=demo?[]:ler(fila,[]),p=ultimo(atual,q),r=p?.resultado||atual.resultado,n=tentativas(atual,q);
      if(r!==anterior||n!==tentativas(a,q)||p?.acao){msg.textContent="O resultado mudou. Feche e confira novamente.";return}
      if(demo){resultados.set(a.id,{resultado:novo,tentativa:n});d.close();render();return}
      const base={lista:l.id,casa:a.id,tentativa:n,resultado:novo,resultado_anterior:anterior,acao:"corrigir",editado:Date.now(),quando:p?.quando||atual.quando,
        versao:atual.versao,pendente_local:!!p,endereco:casaTexto(a),territorio:a.territorio};
      if(!p&&!atual.pode_corrigir){msg.textContent="Atualize a lista antes de corrigir.";return}
      const nova=p?q.map(x=>mesma(x,p)?base:x):[...q,base];
      if(!salvar(fila,nova)){msg.textContent="Não consegui guardar a alteração neste aparelho.";return}
      // Não iniciar nova volta enquanto uma correção ainda aguarda sincronização.
      const rodada=rodadas.get(l.id);if(rodada?.has(a.id)){rodada.delete(a.id);guardarVolta(l,rodada)}
      d.close();s.textContent="Resultado corrigido neste aparelho.";render();await carregar(true);
    },"nc-primario")]);
  }
  async function marcar(l,a,resultado){
    if(demo){
      if(!final&&!enviandoTreino&&Date.now()<l.expira*1000){resultados.set(a.id,{resultado,tentativa:tentativas(a,[])+1});render()}
      return;
    }
    const q=ler(fila,[]);
    const n=tentativas(a,q), anterior=ultimo(a,q)?.resultado||a.resultado;
    if(n && (n>=4||anterior!=="nc"||rodadas.get(l.id)?.get(a.id)!==n))return;
    if(Date.now()>=l.expira*1000){s.textContent="Esta lista já terminou.";return}
    q.push({lista:l.id,casa:a.id,tentativa:n+1,resultado,quando:Date.now(),endereco:casaTexto(a),territorio:a.territorio});
    if(!salvar(fila,q)){s.textContent="Não consegui guardar no aparelho. Não feche a tela e tente novamente.";return}
    s.textContent="Anotado neste aparelho.";render();
    await carregar(true);
  }
  async function carregar(sincronizar=false,manual=false){
    if(!container.isConnected)return;
    if(demo){
      if(final||enviandoTreino){render();return}
      try{
        const d=await demo.api("validar");listas=d.listas;nomeCong(d.congregacao);s.textContent="";
      }catch(e){
        if(e.status===410){listas=[];resultados.clear()}
        s.textContent=e.status?e.message:"Conecte à internet para abrir o treinamento.";
      }
      render();return;
    }
    if(mandando){repetir ||= sincronizar;repetirManual ||= manual;return}
    mandando=true;
    const antes=filaComEnderecos();
    let falha="", enviados=0;
    try{
      if(sincronizar){
        const bloqueadas=[];
        for(const x of antes.q){
          if(!container.isConnected)break;
          const bloqueio=bloqueadas.find(a=>mesmaCasa(a,x));
          if(bloqueio){
            // Outra tentativa da mesma casa não pode ultrapassar uma anterior recusada.
            if(!x.falha)alterarFila(x,a=>[{...a,falha:"Aguarda a conferência de uma tentativa anterior.",permanente:!!bloqueio.permanente}]);
            continue;
          }
          if(x.permanente&&!manual){bloqueadas.push(x);continue;}
          try{
            const dados={lista:x.lista,casa:x.casa,tentativa:x.tentativa||1,resultado:x.resultado,quando:x.quando};
            if(x.acao==="corrigir")Object.assign(dados,{acao:x.acao,resultado_anterior:x.resultado_anterior,editado:x.editado,versao:x.versao,pendente_local:x.pendente_local});
            const retorno=await (externo?api("/externo",{token:chavePublica,...dados},true):api("/minhas/"+x.lista,dados));
            if(retorno.ok!==true||!["enviado","revisar","arquivado"].includes(retorno.estado))throw new Error("Resposta inesperada. A anotação continua guardada.");
            if(!alterarFila(x,()=>[]))throw new Error("Não consegui atualizar a fila deste aparelho.");
            const casa=listas.find(l=>l.id===x.lista)?.casas.find(a=>a.id===x.casa);
            if(casa&&(casa.tentativas||0)<=(x.tentativa||1)){
              Object.assign(casa,{estado:retorno.estado,resultado:x.resultado,tentativas:x.tentativa||1,quando:retorno.quando,versao:retorno.versao,pode_corrigir:!!retorno.versao&&(!externo||retorno.estado==="revisar")});
              const guardado=ler(cache,{});if(antes.guardado)salvar(cache,{...guardado,listas,guardado:Date.now()});
            }
            enviados++;
          }catch(e){
            falha=e.message;
            alterarFila(x,a=>[{...a,endereco:x.endereco||a.endereco,territorio:x.territorio||a.territorio,falha:e.message,permanente:permanentes.has(e.status)}]);
            bloqueadas.push({...x,permanente:permanentes.has(e.status)});
            if(!e.status||e.status===401||e.status===403||e.status===429||e.status>=500)break;
          }
        }
      }
      try{
        const d=externo?await api("/externo",{token:chavePublica},true):await api("/minhas");
        listas=d.listas;
        nomeCong(d.congregacao);
        if(antes.guardado)salvar(cache,{listas,congregacao:d.congregacao,guardado:Date.now()});
        s.textContent=falha||(enviados?"Anotações enviadas.":"");
      }catch(e){
        if(e.status&&e.status<500&&e.status!==429){
          listas=[];if(antes.guardado)salvar(cache,{listas,guardado:Date.now()});
          s.textContent=falha||(enviados?"Anotações enviadas. Esta lista foi encerrada.":e.message);
        }else{
          const antigo=ler(cache,{});
          if(Date.now()-antigo.guardado<172800000)nomeCong(antigo.congregacao);
          listas=(Date.now()-antigo.guardado<172800000?antigo.listas:[])?.filter(l=>l.expira*1000>Date.now())||[];
          s.textContent=falha||(!navigator.onLine?"Sem internet. As anotações guardadas serão enviadas quando a conexão voltar.":e.message);
        }
      }
    }finally{
      mandando=false;
      if(container.isConnected){render();if(repetir){const m=repetirManual;repetir=repetirManual=false;carregar(true,m)}}
    }
  }
  return carregar;
}
function metrica(rotulo,n){
  const el=E("div","","nc-metrica");el.append(E("strong",String(n)),E("span",rotulo));return el;
}
function limparNCAcoes(){
 for(const id of ["nc-abrir-presenca","nc-reiniciar"]){const b=document.getElementById(id);if(b){b.hidden=true;b.disabled=true;b.onclick=null;}}
}
function painel(container,semGerencia=()=>{}){
  const status=E("p","","nc-status"), form=E("div","","nc-fluxo"), listas=E("section","","nc-listas-gestao"), previa=E("div"), presentes=E("fieldset","","nc-presentes");
  let etapa=1,modo="duplas",inicial=true;
  const etapas=E("div","","ncp-etapas saida-etapas"), resumo=E("div","","ncp-resumo saida-resumo"), palco=E("div","","nc-fluxo-palco"), modos=E("div","","ncp-modos saida-modos");
  const configCard=E("div","","nc-card ncp-config"), painelAcoes=E("div","","ncp-acoes saida-proximos");
  let gruposLocais=[], reqAtual=null, botaoSalvar=null;
  const erroGeracao=window.AnotarSaidas.avisoAcao("nc-erro-geracao");
  function ir(n){etapa=n;if(n===1&&estado.listas.some(l=>l.ativa)){uiTurno.aberto=true;montarTurno();}window.AnotarSaidas.mostrarErroAcao(erroGeracao,"",false);montarEtapa();form.scrollIntoView({block:"start"});}
  function ocupados(){return new Set((estado.listas||[]).filter(l=>l.ativa).flatMap(l=>l.dupla||[l.usuario]));}
  function idsMarcados(){return [...presentes.querySelectorAll("input:checked")].map(x=>Number(x.value));}
  function pendentes(){const o=ocupados();return (turno?.ativa?turno.turno.presentes:idsMarcados()).filter(i=>!o.has(i));}
  function limparGruposLocais(){
    const ids=pendentes(),ps=turno?.pessoas||[];
    gruposLocais=gruposLocais.map(g=>({...g,ids:g.ids.filter(id=>ids.includes(id))})).filter(g=>g.ids.length&&(g.manual||window.AnotarSaidas.grupoSeguro(g.ids,ps)));
  }
  function restaurarConfig(){
    if(!turno?.ativa)return;
    const ls=estado.listas.filter(l=>l.saida_id===turno.id).sort((a,b)=>b.id-a.id),ultima=ls[0];
    const cfg=turno.turno.config_nc||(ultima&&{modo:ls.some(l=>l.dupla?.length>1)?"duplas":"individual",limite:ultima.limite,territorios:ultima.territorios_geracao??null});
    if(!cfg)return;
    modo=cfg.modo;limite.value=cfg.limite;territoriosSelecionados=cfg.territorios;atualizarTerritorio();
  }
  function botaoGerarAtrasados(){const b=B(rotuloGerar(),()=>acao(b,()=>planejar(),true),"nc-primario saida-largo");b.dataset.ncGerarAtrasados="";b.setAttribute("aria-describedby",erroGeracao.id);return b;}
  function rotuloGerar(){const n=pendentes().length;return "Gerar listas para "+n+(n===1?" presente":" presentes");}
  async function voltarListas(){if(operando)return;etapa=4;uiTurno.aberto=false;try{await carregar();}catch(e){status.textContent=e.message||"Não foi possível atualizar as listas.";montarEtapa();}}
  function usarPrevia(p,abrir=false){
    if(!p?.req||!p?.dados)return;
    reqAtual=structuredClone(p.req);gruposLocais=reqAtual.grupos_novos.map(g=>({...g,quadras:[]}));
    modo=reqAtual.modo_nc;limite.value=reqAtual.limite;territoriosSelecionados=reqAtual.territorio;atualizarTerritorio();
    if(turno?.turno)turno.turno.previa_nc=p;
    mostrarPrevia(structuredClone(p.dados),reqAtual,structuredClone(p.originais));
    if(abrir)etapa=3;
  }
  function limparPrevia(){reqAtual=null;previa.replaceChildren();gruposLocais=[];if(turno?.turno)delete turno.turno.previa_nc;}
  async function cancelarPrevia(){
    const req=reqAtual;if(!req)return;
    if(!await window.confirmarAnotar("Cancelar esta prévia?","Somente as listas ainda não salvas serão descartadas. Presenças e listas salvas continuam.","Cancelar prévia"))return;
    if(req!==reqAtual)throw Error("A prévia mudou. Atualize antes de cancelar.");
    await api("/previa",{acao:"cancelar",confirmar:true,saida_id:req.saida_id,token_previa:req.token_previa});
    limparPrevia();etapa=2;await carregar();
  }
  function rotuloPendentes(){const n=pendentes().length;return n===1?"1 presente sem lista":n+" presentes sem lista";}
  function montarEtapa(){
    if(!container.isConnected)return;
    atualizarTopo();etapas.replaceChildren();
    if(!turno?.ativa){etapas.hidden=resumo.hidden=true;listas.hidden=false;palco.innerHTML=window.AnotarSaidas.presencaFechadaHTML(turno);painelAcoes.replaceChildren();if(estado.listas.some(l=>l.ativa)){painelAcoes.append(atualiza);palco.append(painelAcoes);}return;}
    limparGruposLocais();resumo.hidden=false;
    const temListas=estado.listas.some(l=>l.ativa||l.saida_id===turno.id);
    const nomesEtapas=["Presença","Organizar","Conferir","Em andamento"];
    etapas.classList.add("saida-quatro-etapas");
    nomesEtapas.forEach((nome,i)=>{
      const n=i+1,b=B("",()=>{
        if(n===etapa||operando)return;
        if(n===4){voltarListas();return;}
        ir(n);
      });
      b.innerHTML=window.AnotarSaidas.iconeEtapa(i);b.append(E("span",nome));b.disabled=false;b.setAttribute("aria-current",n===etapa?"step":"false");etapas.append(b);
    });
    etapas.hidden=false;listas.hidden=etapa!==4&&temListas||etapa===2||etapa===3;
    resumo.replaceChildren(E("strong",["","Quem está presente?","Como vamos trabalhar?","Conferir listas","Saída em andamento"][etapa]),window.AnotarSaidas.botaoCardPresentes(()=>turno,rotuloPendentes));
    palco.replaceChildren();painelAcoes.replaceChildren();
    const ajuda=window.AnotarSaidas.cardAjudantes(()=>turno,acaoTurno);if(ajuda&&etapa!==4)palco.append(ajuda);
    if(etapa===1){
      const c=E("div","","nc-card");
      c.append(turnoPresenca);
      palco.append(c);
      painelAcoes.append(atualiza,temListas&&pendentes().length?botaoGerarAtrasados():B(temListas?"Ver listas ativas":"Continuar",()=>{if(!pendentes().length){if(temListas){voltarListas();return;}window.AnotarSaidas.mostrarErroAcao(erroGeracao,"Marca ao menos uma pessoa sem lista ativa.");return;}ir(2);},"nc-primario"));
    }else if(etapa===2){
      modos.replaceChildren();
      for(const [v,n,desc] of [["duplas","Listas para duplas","Uma lista compartilhada pelo grupo."],["individual","Listas individuais","Uma lista para cada participante."]]){
        const b=B("",()=>{modo=v;montarEtapa();});b.append(E("strong",n),E("small",desc));b.setAttribute("aria-pressed",String(modo===v));modos.append(b);
      }
      limiteLabel.textContent="Máximo de casas por "+(modo==="duplas"?"grupo":"pessoa");
      palco.append(modos,configCard);
      painelAcoes.append(B("Voltar",()=>ir(1),"ghost"),gerar);
    }else if(etapa===3){
      if(reqAtual)palco.append(previa);else palco.append(E("p","Nenhuma prévia gerada. Organiza os presentes para gerar as listas.","nc-nota"));
      painelAcoes.append(B("Voltar",()=>ir(2),"ghost"));
      if(reqAtual){
        const cancelar=B("Cancelar prévia",()=>acao(cancelar,cancelarPrevia,true),"ghost");
        painelAcoes.append(cancelar);
        if(botaoSalvar)painelAcoes.append(botaoSalvar);
      }
    }else{
      const novas=estado.listas.filter(l=>l.ativa&&!l.no_app&&l.pode_anotar);
      if(novas.length){const b=B("Enviar "+novas.length+(novas.length===1?" lista pendente":" listas pendentes"),()=>listas.querySelector("[data-nc-enviar-todas]")?.click(),"nc-primario saida-largo");b.dataset.ncEnviarPendentes="";palco.append(b);}
      if(!temListas)palco.append(E("p","Nenhuma lista salva nesta saída.","nc-nota"),B("Organizar presentes",()=>ir(2),"nc-primario saida-largo"));else if(pendentes().length){palco.append(botaoGerarAtrasados(),erroGeracao);}
      if(turno?.ativa){palco.append(turnoPresenca);}
      const opts=E("details","","saida-opcoes");opts.open=!!uiTurno.opcoes;opts.ontoggle=()=>uiTurno.opcoes=opts.open;opts.append(E("summary","Outras opções"));if(ajuda)opts.append(ajuda);opts.append(atualiza);palco.append(opts);
    }
    if(etapa<=3&&painelAcoes.lastElementChild){painelAcoes.lastElementChild.setAttribute("aria-describedby",erroGeracao.id);painelAcoes.append(erroGeracao);}
    palco.append(painelAcoes);
    if(modo==="duplas"&&etapa!==3){
      const c=window.AnotarSaidas.avisoClassificacao(()=>container.isConnected?turno:null,()=>pendentes(),async j=>{
        if(consultaTurno)await consultaTurno;
        if(!container.isConnected||!turno?.ativa)throw Error("A saída mudou. Abre novamente.");
        const req={acao:"classificar_lote",classificacoes:[{usuario:j.usuario,grupo:j.grupo,faixa:j.faixa}]};
        if(!await acaoTurno(req)){montarEtapa();throw Error(status.textContent||"Aguarda a atualização e tenta novamente.");}
        limparGruposLocais();window.AnotarSaidas.mostrarErroAcao(erroGeracao,"",false);montarEtapa();
      });
      if(c)painelAcoes.append(c);
    }
    if(turno?.ativa&&turnoDuplas.childElementCount){const d=E("details","","saida-opcoes");d.append(E("summary","Histórico de saídas"),turnoDuplas);palco.append(d);}
  }
  status.setAttribute("role","status");
  const limite=E("input");limite.type="number";limite.min=1;limite.max=80;limite.value=20;
  let territoriosSelecionados=null;
  const territorio=B("Todos",abrirTerritorios,"nc-territorio-abrir");
  territorio.setAttribute("aria-haspopup","dialog");
  territorio.setAttribute("aria-label","Selecionar territórios: Todos");
  function chaveTerritorios(){return JSON.stringify(territoriosSelecionados)}
  function atualizarTerritorio(){
    const ns=territoriosSelecionados;
    territorio.textContent=ns===null?"Todos":ns.length===1?"T"+ns[0]:ns.length+" territ.";
    territorio.setAttribute("aria-label","Selecionar territórios: "+(ns===null?"Todos":ns.join(", ")));
    total.replaceChildren(metricaDetalhes("Não em casa · total","total"),metricaDetalhes("Disponíveis","disponiveis"));
  }
  function abrirTerritorios(){
    let selecao=territoriosSelecionados===null?null:new Set(territoriosSelecionados);
    const box=E("div","","nc-territorio-box"),grade=E("div","","nc-territorio-grade");
    const resumo=E("p","","nc-nota");resumo.setAttribute("role","status");
    const numeros=[...new Set([...Object.keys(estado.territorios_total||{}).map(Number),...Object.keys(estado.territorios||{}).map(Number),...(selecao||[])])].sort((a,b)=>a-b);
    const todos=B("Todos",()=>{selecao=null;desenhar()});
    const aplicar=B("Aplicar",()=>{
      const anterior=chaveTerritorios();
      territoriosSelecionados=selecao===null?null:[...selecao].sort((a,b)=>a-b);
      atualizarTerritorio();
      if(anterior!==chaveTerritorios())previa.replaceChildren();
      dlg.close();
    },"nc-primario");
    const tiles=numeros.map(n=>{
      const q=estado.territorios?.[n]||0;
      const b=B("",()=>{
        if(selecao===null)selecao=new Set([n]);
        else if(selecao.has(n))selecao.delete(n);
        else selecao.add(n);
        desenhar();
      });
      b.setAttribute("aria-label","Território "+n+" ("+q+" disponíveis)");
      b.append(E("strong",String(n)),E("small",String(q)));
      return [n,b];
    });
    grade.setAttribute("role","group");grade.setAttribute("aria-label","Territórios disponíveis");
    grade.append(...tiles.map(x=>x[1]));
    function desenhar(){
      todos.setAttribute("aria-pressed",String(selecao===null));
      for(const [n,b] of tiles)b.setAttribute("aria-pressed",String(selecao!==null&&selecao.has(n)));
      const q=selecao===null?(estado.disponiveis||0):[...selecao].reduce((s,n)=>s+(estado.territorios?.[n]||0),0);
      resumo.textContent=(selecao===null?"Todos os territórios":selecao.size+" selecionado(s)")+" · "+q+" disponíveis";
      aplicar.disabled=selecao!==null&&!selecao.size;
    }
    box.append(todos,grade,resumo);
    const dlg=modal("Selecionar territórios",box,[aplicar]);dlg.classList.add("nc-territorio-modal");
    desenhar();
  }
  limite.inputMode="numeric";limite.id="nc-fluxo-limite";
  const linha=(rotulo,controle)=>{const r=E("div","","ncp-campo"),l=E(controle.tagName==="BUTTON"?"span":"label",rotulo);if(controle.id)l.htmlFor=controle.id;r.append(l,controle);return r;};
  const limLinha=linha("Máximo de casas por grupo",limite),limiteLabel=limLinha.firstElementChild;
  const total=E("div","","ncp-totais");
  configCard.append(total,limLinha,linha("Territórios",territorio));
  let turno=null,uiTurno={},turnoOcupado=false,turnoMutacao=false,consultaTurno=null;
  const turnoTopo=E("div"),turnoPresenca=E("div"),turnoDuplas=E("div");
  function estadoTopo(){
    if(!container.isConnected)return;
    const reiniciar=document.getElementById("nc-reiniciar"),presenca=document.getElementById("nc-abrir-presenca");
    const ocupado=turnoMutacao||operando;
    const reiniciarBloqueado=true;
    if(presenca&&!presenca.hidden&&presenca.disabled!==ocupado)presenca.disabled=ocupado;
    if(reiniciar&&!reiniciar.hidden&&reiniciar.disabled!==reiniciarBloqueado)reiniciar.disabled=reiniciarBloqueado;
  }
  function atualizarTopo(){
    const reiniciar=document.getElementById("nc-reiniciar"),abrir=document.getElementById("nc-abrir-presenca");
    if(!reiniciar||!abrir||!container.isConnected)return;
    if(turno?.pode_encerrar===false){limparNCAcoes();return;}
    reiniciar.hidden=!!turno?.ajudante;
    const ok=()=>container.isConnected&&!container.closest(".page")?.hidden&&!turnoOcupado&&!operando;
    window.AnotarSaidas.botaoTurno(abrir,!!turno?.ativa,"Encerrar lista",async()=>{
      const ativaEsperada=!!turno?.ativa,idEsperado=turno?.id;
      // Wait for an in-flight GET rather than dimming the button or losing the tap.
      await uiTurno.fila;if(consultaTurno)await consultaTurno;
      if(!ok()){status.textContent="Aguarda a atualização da saída e tenta novamente.";return;}
      if(ativaEsperada!==!!turno?.ativa||idEsperado!==turno?.id){status.textContent="A saída mudou. Confere e tenta novamente.";return;}
      if(!turno?.ativa){if(turno?.ajudante)return;await acao(abrir,async()=>{await iniciarSaida();uiTurno.aberto=true;etapa=1;montarTurno();montarEtapa();});return;}
      encerrarSaida();
    },turnoMutacao||operando);
    estadoTopo();
    reiniciar.onclick=null;reiniciar.title="A saída permanece ativa até ser encerrada.";
    function encerrarSaida(){if(!ok()||!turno?.ativa||turno?.pode_encerrar===false)return;const id=turno.id,rev=turno.rev;confirmar("Encerrar listas desta saída?","As listas vinculadas à saída serão encerradas; registros e retornos serão preservados.","Encerrar",async()=>{
      if(consultaTurno)await consultaTurno;
      if(!ok()||!turno?.ativa||turno?.pode_encerrar===false||turno.id!==id||turno.rev!==rev)throw Error("A saída mudou. Confere e tenta novamente.");
      if(!await acaoTurno({acao:"encerrar"}))throw Error(status.textContent||"Não foi possível encerrar.");
      await carregar();etapa=1;montarEtapa();
    });}
  }
  async function acaoTurno(j=null){
    if(j&&consultaTurno)await consultaTurno;
    if(turnoOcupado)return false;turnoOcupado=true;turnoMutacao=["iniciar","encerrar"].includes(j?.acao);
    let liberarConsulta;
    if(!j)consultaTurno=new Promise(resolve=>{liberarConsulta=resolve;});
    else estadoTopo();
    try{const novo=await window.AnotarSaidas.api("nc",j?{...j,id:turno?.id,rev:turno?.rev}:null);
      if(!j&&turno&&novo.rev===turno.rev&&novo.ativa===turno.ativa)return true;
      if(!j&&(uiTurno.novo||uiTurno.editar)){status.textContent="A presença mudou. Atualiza quando terminares a edição.";return true;}
      if(novo.id!==turno?.id){uiTurno.aberto=true;uiTurno.busca="";if(turno){etapa=1;previa.replaceChildren();reqAtual=null;gruposLocais=[];window.AnotarSaidas.mostrarErroAcao(erroGeracao,"",false);}}const gruposMudaram=!!turno&&(JSON.stringify(turno.turno?.grupos||[])!==JSON.stringify(novo.turno?.grupos||[])||turno.ativa!==novo.ativa);
      turno=novo;if(!novo.gerencia){semGerencia();return false;}
      if(gruposMudaram){estado=await api("/gestao");if(!container.isConnected)return false;atualizarTerritorio();desenharPresentes();render();}
      const protegida=turno.turno?.previa_nc;
      if(protegida&&reqAtual?.token_previa!==protegida.token)usarPrevia(protegida,inicial);
      else if(!protegida&&reqAtual?.token_previa){limparPrevia();if(etapa===3)etapa=estado.listas.some(l=>l.ativa)?4:2;}
      montarTurno();montarEtapa();return true}
    catch(e){status.textContent=e.message;if(e.status===409)try{turno=await window.AnotarSaidas.api("nc");montarTurno()}catch{}return false}
    finally{
      turnoOcupado=false;turnoMutacao=false;
      if(liberarConsulta){consultaTurno=null;liberarConsulta();}
      if(j)estadoTopo();
    }
  }
  function montarTurno(){
    if(!turno)return;
    turnoTopo.replaceChildren();turnoPresenca.replaceChildren();turnoDuplas.replaceChildren();
    presentes.hidden=turno.ativa;
    if(!turno.ativa)return;
    turnoTopo.append(E("p",window.AnotarSaidas.statusSaida(turno),"nc-nota"));
    uiTurno.aberto??=etapa!==4;uiTurno.compacto=true;
    uiTurno.calendarioPresenca=datasNC;
    uiTurno.filtroPresenca=p=>{const datas=calendarioNC.valor();return !datas||p.vinculo!=="fora"||!p.chegada||!p.saida||Boolean(p.chegada<=datas.fim&&p.saida>=datas.inicio);};
    uiTurno.bloqueadoPresenca=p=>ocupados().has(p.id);
    window.AnotarSaidas.montarPresenca(turnoPresenca,"nc",()=>turno,acaoTurno,uiTurno);
    turnoDuplas.innerHTML=window.AnotarSaidas.registroSaida(turno);
  }
  async function iniciarSaida(){
    if(turno?.ativa)return;
    const marcar=idsMarcados().filter(i=>!ocupados().has(i));
    if(!await acaoTurno({acao:"iniciar"}))throw Error(status.textContent||"Não foi possível abrir a presença.");
    for(const id of marcar){
      if(turno.turno.presentes.includes(id))continue;
      if(!await window.AnotarSaidas.presencaComConfirmacao("nc",turno,id,true,acaoTurno))throw Error("Confere a presença antes de gerar listas.");
    }
  }
  async function planejar(gs=null){
    if(!Number.isInteger(Number(limite.value))||Number(limite.value)<1||Number(limite.value)>80)throw Error("Informe um limite de 1 a 80 casas.");
    if(!turno?.ativa)await iniciarSaida();
    if(reqAtual&&!gs&&!await window.confirmarAnotar("Recalcular prévia?","Os endereços e os grupos da prévia atual serão recalculados. A saída e as listas já salvas continuam.","Recalcular"))return;
    const ids=pendentes();
    if(!ids.length)throw Error("Nenhum presente sem lista ativa.");
    if(!gs){
      const anteriores=(turno.turno.grupos||[]).filter(g=>g.ids.every(i=>ids.includes(i)));
      if(modo==="individual")gs=ids.map(i=>({ids:[i],quadras:[]}));
      else if(gruposLocais.length){limparGruposLocais();gs=gruposLocais.length?gruposLocais:window.AnotarSaidas.sugerir({...turno,turno:{...turno.turno,presentes:ids}});}
      else if(anteriores.length&&anteriores.flatMap(g=>g.ids).sort().join()===ids.slice().sort().join())gs=anteriores;
      else gs=window.AnotarSaidas.sugerir({...turno,turno:{...turno.turno,presentes:ids}});
    }
    if(!gs.length)throw Error("Nenhum grupo compatível. Confere a classificação e os vínculos dos presentes.");
    const req={usuarios:gs.map(g=>g.ids[0]),limite:Number(limite.value),territorio:territoriosSelecionados===null?null:[...territoriosSelecionados],saida_id:turno.id,saida_rev:turno.rev,grupos_novos:gs.map(g=>({ids:g.ids,...(g.manual?{manual:true}:{})})),modo_nc:modo,persistir_previa:true,...(reqAtual?.token_previa?{token_previa:reqAtual.token_previa}:{})};
    const d=await api("/gerar",req);
    if(!container.isConnected)return;
    if(!d.listas?.some(l=>l.casas.length))throw Error("Nenhum endereço pôde ser incluído nas listas. Confere os territórios selecionados e a disponibilidade.");
    if(!d.previa)throw Error("A prévia não foi protegida pelo servidor. Atualize e tente novamente.");
    usarPrevia(d.previa,true);ir(3);
  }
  const gerar=B("Gerar listas",()=>acao(gerar,()=>planejar(),true),"nc-primario");
  const atualiza=B("Atualizar",()=>acao(atualiza,async()=>{
    atualiza.textContent="Atualizando…";
    try{await carregar();status.textContent="Listas atualizadas.";}
    finally{atualiza.textContent="Atualizar";}
  }),"ghost");
  form.append(etapas,resumo,palco);
  container.classList.add("nc-gestao-shell");container.replaceChildren(status,form,listas);
  let estado={listas:[]}, links=new Map(), detalhesAbertos=new Map();
  let operando=false;
  async function acao(b,fn,local=false,erroModal=null){
    if(operando)return false;
    operando=true;estadoTopo();b.disabled=true;status.textContent="";
    if(local)window.AnotarSaidas.mostrarErroAcao(erroGeracao,"",false);
    try{await fn();return true}catch(e){if(erroModal?.isConnected)window.AnotarSaidas.mostrarErroAcao(erroModal,e.message||"Não foi possível concluir. Tenta novamente.",false);else if(local&&erroGeracao.isConnected)window.AnotarSaidas.mostrarErroAcao(erroGeracao,e.message||"Não foi possível concluir. Tenta novamente.");else status.textContent=e.message;return false}
    finally{b.disabled=false;operando=false;estadoTopo();}
  }
  function mostrarPrevia(d,req,originais){
    previa.replaceChildren();
    const card=E("article","","nc-card nc-previa-unificada"), area=E("div","","nc-previa-lista-unificada"), totais=E("div","","nc-totais previa"),avisoSem=E("p","","ncp-alerta");
    const get=l=>d.listas.find(x=>x.usuario===l);
    async function moverCasa(a,de,para,sel){
      if(operando||reqAtual!==req)return;
      const nova=para?get(para):null;
      if(nova&&nova.casas.length>=req.limite){status.textContent="A outra lista já chegou ao limite.";sel.value="";return;}
      const listas=Object.fromEntries(d.listas.map(l=>[l.usuario,l.casas.filter(x=>!(l===de&&x.local===a.local)).map(x=>({local:x.local,origem:x.origem}))]));
      if(nova)listas[nova.usuario].push({local:a.local,origem:a.origem});
      const ok=await acao(sel,async()=>{
        const r=await api("/previa",{acao:"editar",saida_id:req.saida_id,token_previa:req.token_previa,listas});
        if(container.isConnected){usarPrevia(r.previa);montarEtapa();}
      },true);
      if(!ok&&sel.isConnected)sel.value="";
    }
    const editar=()=>{
      area.replaceChildren();
      for(const l of d.listas){
        const det=E("details","","nc-previa-pessoa"), aberto=l.aberto??false;det.open=aberto;
        det.ontoggle=()=>{l.aberto=det.open};
        const resumo=E("summary","","nc-previa-resumo");
        const seta=E("span",">","nc-previa-seta");seta.setAttribute("aria-hidden","true");
        const qtd=E("strong",String(l.casas.length),"nc-previa-quantidade");const unidade=l.casas.length===1?"casa":"casas";qtd.setAttribute("aria-label",l.casas.length+" "+unidade);qtd.append(E("small",unidade,"nc-previa-unidade"));
        resumo.append(seta,E("span",l.nome,"nc-previa-nome"),qtd);
        if(req.modo_nc==="duplas"){
          const i=gruposLocais.findIndex(g=>g.ids[0]===l.usuario);
          if(i>=0){
            const lapis=icone("editar","Editar dupla "+l.nome,async e=>{
              e.preventDefault();e.stopPropagation();if(operando)return;
              const id=turno?.id,rev=turno?.rev,box=E("div"),erro=window.AnotarSaidas.avisoAcao("nc-troca-modal-erro"),alvo=E("div","","nc-previa-editor");
              box.append(alvo,erro);const dlg=modal("Editar dupla",box,[]);
              const dLocal={...turno,turno:{...turno.turno,presentes:pendentes()}},ui={somente:i,edicao:i,enderecosAlterados:()=>d.listas.some(x=>x.alterada)};
              let trocando=false;dlg.addEventListener("cancel",ev=>{if(trocando)ev.preventDefault();});
              window.AnotarSaidas.previaDuplas(alvo,dLocal,gruposLocais,ui,async(gs,erroTroca)=>{
                if(!gs){window.AnotarSaidas.mostrarErroAcao(erro,erroTroca,false);return;}
                if(!container.isConnected||turno?.id!==id||turno?.rev!==rev||reqAtual!==req){window.AnotarSaidas.mostrarErroAcao(erro,"A prévia mudou. Fecha e abre novamente.",false);return;}
                trocando=true;const x=dlg.querySelector(".modal-fechar-x");x.disabled=true;
                try{if(await acao(lapis,()=>planejar(gs),true,erro)&&dlg.open)dlg.close();}
                finally{trocando=false;x.disabled=false;}
              },"nc");
            });
            lapis.classList.add("nc-previa-lapis");lapis.dataset.ncEditarDupla=String(i);resumo.classList.add("nc-previa-com-lapis");resumo.append(lapis);
          }
        }
        det.append(resumo);
        if(l.casas.length){
          const nota=l.alterada?"Prévia alterada: os blocos serão conferidos ao salvar.":
            l.blocos?(l.blocos===1?"1 bloco próximo":l.blocos+" blocos próximos; pode haver deslocamento maior entre blocos")+(l.distancia_conferida?" · Maior distância dentro de um bloco: "+l.distancia_m+" m.":" · Alguns endereços sem coordenada confirmada; confere as ruas e números."):
            l.distancia_conferida?"Maior distância estimada: "+l.distancia_m+" m.":"Sem localização confirmada em parte da lista: confira a rua e os números próximos.";
          det.append(E("p",nota,"nc-nota nc-distancia-previa"));
        }
        let ultimoBloco=null;
        for(const a of l.casas){
          if(!l.alterada&&l.blocos>1&&a.bloco!==ultimoBloco){ultimoBloco=a.bloco;det.append(E("p","Bloco "+a.bloco+" · Território "+a.territorio,"nc-nota nc-bloco-rota"));}
          const linha=E("div","","nc-linha"), sel=E("select");
          sel.setAttribute("aria-label","Mover "+casaTexto(a));
          sel.append(opt("Mover ou retirar",""),opt("Retirar da lista","retirar"),...d.listas.filter(x=>x!==l).map(x=>opt(x.nome,x.usuario)));
          sel.onchange=()=>{if(sel.value)moverCasa(a,l,sel.value==="retirar"?null:Number(sel.value),sel);};
          linha.append(E("span",casaTexto(a)+" · T"+a.territorio),sel);det.append(linha);
        }
        area.append(det);
      }
      const usados=new Set(d.listas.flatMap(l=>l.casas.map(a=>a.local)));
      const sem=d.listas.filter(l=>!l.casas.length).length;avisoSem.hidden=!sem;avisoSem.textContent=sem+" grupo(s) sem endereços disponíveis. Continuam na fila de presentes sem lista.";salvarListas.disabled=!usados.size;
      totais.replaceChildren(metrica("Total disponível",d.total),metrica("Na prévia",usados.size),metrica("Sem lista",d.total-usados.size));
      const retirados=originais.filter(a=>!usados.has(a.local));
      for(const a of retirados){
        const linha=E("div","","nc-linha"), sel=E("select");
        sel.append(opt("Devolver para…",""),...d.listas.map(x=>opt(x.nome,x.usuario)));
        sel.setAttribute("aria-label","Devolver "+casaTexto(a));
        sel.onchange=()=>{if(sel.value)moverCasa(a,null,Number(sel.value),sel);};
        linha.append(E("span",casaTexto(a)),sel);area.append(linha);
      }
    };
    const salvarListas=B("Salvar listas",()=>acao(salvarListas,async()=>{
      const dados=Object.fromEntries(d.listas.map(l=>[l.usuario,l.casas.map(a=>({local:a.local,origem:a.origem}))]));
      await api("/gerar",{...req,listas:dados});
      previa.replaceChildren();reqAtual=null;etapa=4;uiTurno.aberto=false;uiTurno.previaAberta=false;if(req.saida_id)await acaoTurno();await carregar();montarEtapa();status.textContent="Listas salvas. Envia as pendentes pelo Anotar, link ou QR Code.";
    },true),"nc-primario");
    const idsCobertos=new Set(req.grupos_novos.flatMap(g=>g.ids)),semGrupo=pendentes().filter(i=>!idsCobertos.has(i));
    if(req.modo_nc==="duplas"&&semGrupo.length){
      const pend=E("section","","saida-previa-pendentes"),acoes=E("div","","saida-previa-acoes");
      pend.append(E("strong",semGrupo.length+" presente(s) sem dupla"),E("p",semGrupo.map(id=>turno.pessoas.find(p=>p.id===id)?.nome||"Participante").join(", "),"nc-nota"),E("p","Os grupos existentes ficam preservados. Os endereços da prévia serão recalculados ao incluir novos participantes.","nc-nota"));
      const sugerir=B("Sugerir duplas dos pendentes",()=>acao(sugerir,async()=>{
        if(!container.isConnected||!turno?.ativa)throw Error("A saída mudou.");
        const ids=pendentes(),ocup=new Set(gruposLocais.flatMap(g=>g.ids)),falt=window.AnotarSaidas.faltamClassificar(turno,ids.filter(i=>!ocup.has(i)));
        if(falt.length)throw Error("Classifica primeiro: "+falt.map(p=>p.nome).join(", ")+". Volta à Presença.");
        const novos=window.AnotarSaidas.proporPendentes(turno.pessoas,gruposLocais,ids,{},turno.historico||[],false).novos;
        if(!novos.length)throw Error("Nenhuma nova dupla compatível. Escolhe Incluir presentes sem dupla.");
        if(d.listas.some(l=>l.alterada)&&!await window.confirmarAnotar("Recalcular endereços?","Os endereços ajustados manualmente na prévia poderão mudar.","Recalcular"))return;
        await planejar([...gruposLocais,...novos]);
      },true),"nc-primario");
      const incluir=B("Incluir presentes sem dupla",()=>{const id=turno.id,rev=turno.rev;window.AnotarSaidas.incluirPendentesLocal(turno,gruposLocais,pendentes(),async gs=>{
        if(!container.isConnected||turno.id!==id||turno.rev!==rev)throw Error("A presença mudou. Fecha e abre novamente.");
        if(d.listas.some(l=>l.alterada)&&!await window.confirmarAnotar("Recalcular endereços?","Os endereços ajustados manualmente na prévia poderão mudar.","Recalcular"))return;
        await planejar(gs);
      });},"ghost");
      acoes.append(sugerir,incluir);pend.append(acoes);previa.append(pend);
    }
    card.prepend(E("h3","Prévia das listas"),E("p",req.modo_nc==="duplas"?"Toca no lápis para alterar a dupla e no nome para conferir os endereços. Até "+req.limite+(req.limite===1?" casa":" casas")+" por grupo, em quantidades equilibradas. Priorizamos o mesmo território e blocos próximos de até 500 m.":"Até "+req.limite+(req.limite===1?" casa":" casas")+" por pessoa, em quantidades equilibradas. Priorizamos o mesmo território e blocos próximos.","nc-nota"),totais,avisoSem);
    botaoSalvar=salvarListas;
    card.append(area);
    previa.append(card);editar();
  }
  async function compartilhar(l,qr){
    let convite=links.get(l.id);
    if(!convite||convite.expira<=Date.now()/1000){const v=await api("/listas/"+l.id,{acao:"link"});convite={link:location.origin+v.link,expira:v.expira||l.expira};links.set(l.id,convite)}
    const link=convite.link;
    const box=E("div"), input=E("input");input.readOnly=true;input.value=link;input.setAttribute("aria-label","Link da lista");
    const feedback=E("p","","nc-nota");
    if(qr){
      const q=qrcode(0,"M");q.addData(link);q.make();
      const img=E("img","","nc-qr");img.src=q.createDataURL(6,24);img.alt="QR Code da lista";box.append(img);
    }
    box.append(E("p","Link externo válido até "+dia(convite.expira)+". A saída permanece sob controle do dirigente.","nc-nota"),input,feedback);
    modal(l.nome,box,[B("Copiar link",async()=>{
      try{await navigator.clipboard.writeText(link);feedback.textContent="Link copiado."}
      catch{input.focus();input.select();feedback.textContent="Selecione e copie o link."}
    })]);
  }
  function confirmar(t,txt,rotulo,fn){
    const aviso=E("p",txt),msg=E("p","","nc-status"),box=E("div");box.append(aviso,msg);
    const b=B(rotulo,async()=>{b.disabled=true;try{await fn();d.close()}catch(e){msg.textContent=e.message}finally{b.disabled=false}},"nc-primario");
    const d=modal(t,box,[b]);
  }
  async function reorganizarPendencias(ids){
    const dados=await api("/reorganizar",{listas:ids});
    const box=E("div"),msg=E("p","","nc-status");
    box.append(E("p","Mantém a lista, os resultados registrados e o vínculo com a saída. Somente os endereços pendentes poderão mudar.","nc-nota"));
    for(const l of dados.listas){
      const det=E("details","", "nc-reorganizar-pessoa");
      det.open=dados.listas.length===1;
      det.append(E("summary",l.nome+" · "+l.pendentes_antes+" → "+l.pendentes_depois+" pendentes"));
      det.append(E("p",l.trabalhados+" trabalhados preservados · "+l.mantidos+" pendentes mantidos · "+l.retirados+" retirados · "+l.novos+" novos","nc-nota"));
      if(l.pendentes_depois)det.append(E("p",l.blocos?(l.blocos+" bloco(s)"+(l.distancia_conferida?" · Maior distância dentro de um bloco: "+l.distancia_m+" m":" · Confere os endereços sem coordenada.")):l.distancia_conferida?"Maior percurso estimado: "+l.distancia_m+" m":"Endereços sem coordenada confirmada: confira as ruas e números.","nc-nota"));
      for(const a of l.casas)det.append(E("p",casaTexto(a)+" · T"+a.territorio,"nc-nota"));
      box.append(det);
    }
    if(!dados.retirados&&!dados.novos)box.append(E("p","A prévia não precisa alterar as listas atuais.","nc-nota"));
    const chk=E("input");chk.type="checkbox";
    const lab=E("label","","anotar-consentimento nc-reorg-confirmar");
    lab.append(chk,E("span","Confirmei que os publicadores sincronizaram as anotações e pausaram o trabalho."));
    box.append(lab,E("p","Se chegar uma anotação offline anterior à reorganização, ela ficará disponível para conferência da liderança.","nc-nota"),msg);
    const efetivar=B("Reorganizar",async()=>{
      efetivar.disabled=true;
      try{
        const r=await api("/reorganizar",{listas:ids,versao:dados.versao,confirmar:true,sincronizado:chk.checked});
        d.close();await carregar();status.textContent="Listas reorganizadas: "+r.novos+" endereço(s) incluído(s), "+r.retirados+" pendência(s) liberada(s).";
      }catch(e){msg.textContent=e.message;efetivar.disabled=true;}
    },"nc-primario");
    efetivar.disabled=true;
    chk.onchange=()=>{efetivar.disabled=!chk.checked||(!dados.retirados&&!dados.novos)};
    const d=modal("Reorganizar pendências",box,[efetivar]);
  }
  async function editarDuplaSalva(l){
    if(!turno?.gerencia||!turno.ativa)return;
    const id=turno.id,rev=turno.rev,ls=estado.listas.filter(x=>x.ativa&&x.saida_id===id&&Array.isArray(x.dupla)&&x.dupla.every(uid=>turno.turno.presentes.includes(uid)));
    const i=ls.findIndex(x=>x.id===l.id);if(i<0){status.textContent="A lista mudou. Atualiza antes de editar.";return;}
    const grupos=ls.map(x=>({ids:[...x.dupla],quadras:[]}));
    const dLocal={...turno,turno:{...turno.turno,presentes:turno.turno.presentes.filter(uid=>!ocupados().has(uid)||grupos.some(g=>g.ids.includes(uid)))}};
    const box=E("div"),alvo=E("div","","nc-previa-editor"),erro=window.AnotarSaidas.avisoAcao("nc-troca-salva-erro");
    box.append(E("p","Escolhe qualquer presente. As casas e os registros ficam onde estão; quem sair sem substituição fica disponível.","nc-nota"),alvo,erro);
    const dlg=modal("Editar dupla salva",box,[]);let ocupado=false;
    dlg.addEventListener("cancel",e=>{if(ocupado)e.preventDefault();});
    window.AnotarSaidas.previaDuplas(alvo,dLocal,grupos,{somente:i,edicao:i},async(gs,msg,troca)=>{
      if(!gs){window.AnotarSaidas.mostrarErroAcao(erro,msg,false);return;}
      if(ocupado)return;ocupado=true;const x=dlg.querySelector(".modal-fechar-x");x.disabled=true;
      try{
       const j=ls.findIndex(y=>JSON.stringify(y.dupla)===JSON.stringify(troca.grupo_b));
       if((troca.grupo_b.length&&j<0)||turno?.id!==id||turno?.rev!==rev||!turno.gerencia)throw Error("As listas mudaram. Fecha e abre novamente.");
       await window.AnotarSaidas.api("nc",{acao:"trocar_dupla_nc",id,rev,...troca,lista_a:l.id,lista_b:ls[j]?.id??null,confirmar_sincronizado:true});
       links.delete(l.id);if(j>=0)links.delete(ls[j].id);dlg.close();await carregar();status.textContent="Duplas atualizadas. Casas e registros preservados.";
      }catch(e){window.AnotarSaidas.mostrarErroAcao(erro,e.message,false);}
      finally{ocupado=false;x.disabled=false;}
    },"nc-salvas");
  }
  function podeReorganizar(l){return l.ativa&&l.casas.filter(a=>a.estado).length<l.limite}
  function render(){
    const encerradasAbertas=!!listas.querySelector(".nc-encerradas")?.open;
    listas.replaceChildren();
    const ativas=estado.listas.filter(l=>l.ativa), antigas=estado.listas.filter(l=>!l.ativa);
    const ativos=E("div"), arq=E("details","","nc-encerradas");arq.open=encerradasAbertas;arq.hidden=!antigas.length;arq.append(E("summary","Listas encerradas · "+antigas.length));
    const topAtivas=E("div","","nc-listas-titulo"), enviarTodos=icone("enviar","Enviar todas pelo Anotar",()=>{
      const aptas=ativas.filter(l=>l.pode_anotar&&!l.no_app).length;
      const pendentes=ativas.filter(l=>!l.pode_anotar&&!l.no_app).length;
      confirmar("Enviar listas pelo Anotar?",
        aptas+" lista(s) ficarão disponíveis para seus respectivos usuários."+
        (pendentes?" "+pendentes+" sem acesso ativo continuarão disponíveis por link ou QR Code.":""),
        "Enviar",async()=>{
          const resultado=await api("/listas/enviar-anotar",{listas:ativas.map(l=>l.id),confirmar:true});
          await carregar();
          status.textContent=resultado.enviadas+" lista(s) enviada(s) pelo Anotar."+
            (resultado.ja_enviadas?" "+resultado.ja_enviadas+" já enviada(s).":"")+
            (resultado.sem_acesso?" "+resultado.sem_acesso+" precisam de link ou QR Code.":"")+
            (resultado.encerradas?" "+resultado.encerradas+" encerrada(s).":"");
        });
    });
    enviarTodos.disabled=!ativas.some(l=>l.pode_anotar&&!l.no_app);enviarTodos.dataset.ncEnviarTodas="";enviarTodos.hidden=!!turno?.ativa;
    const reorgTodas=icone("reorganizar","Reorganizar todas as listas",()=>acao(reorgTodas,()=>reorganizarPendencias(ativas.filter(podeReorganizar).map(l=>l.id))));
    reorgTodas.disabled=!ativas.some(podeReorganizar);
    const icons=E("div","","nc-icones");icons.append(reorgTodas,enviarTodos);
    topAtivas.append(E("h3","Listas ativas"),icons);
    const busca=E("input");busca.type="search";busca.placeholder="Buscar dupla ou participante";busca.setAttribute("aria-label","Buscar listas");
    busca.oninput=()=>{const termo=disponibilidade.norm(busca.value);for(const c of ativos.querySelectorAll(".nc-card-gestao"))c.hidden=!disponibilidade.norm(c.querySelector("h4")?.textContent).includes(termo);};
    const visualizar=B("Ver como publicador",()=>{
      const box=E("div"),sel=E("select"),alvo=E("div");
      sel.append(opt("Escolher participante",""),...(estado.usuarios||[]).map(p=>opt(p.nome,p.id)));
      function mostrar(){
        alvo.replaceChildren();if(!sel.value)return;
        const id=Number(sel.value),ls=ativas.filter(l=>(l.dupla||[l.usuario]).includes(id)&&l.no_app);
        if(!ls.length){alvo.append(E("p","Nenhuma lista recebida pelo Anotar.","nc-nota"));return;}
        for(const l of ls){
          const card=E("article","","nc-card"),feitas=l.casas.filter(a=>a.estado).length,prog=E("progress");prog.max=l.casas.length||1;prog.value=feitas;prog.className="nc-minha-progresso";
          card.append(E("h3","Minha lista"),E("strong",l.nome),E("p",statusLista(l),"nc-nota"),E("p",feitas+" trabalhadas · "+(l.casas.length-feitas)+" pendentes","nc-nota"),prog);
          for(const a of l.casas){const r=E("div","","nc-linha");r.append(E("span",casaTexto(a)+" · T"+a.territorio),E("small",a.estado?(rotulosNC[a.resultado]||"Anotado"):"Pendente","nc-nota"));card.append(r);}
          alvo.append(card);
        }
      }
      sel.onchange=mostrar;box.append(E("p","Apenas consulta. Nenhum resultado é alterado.","nc-nota"),campo("Publicador",sel),alvo);modal("Ver como publicador",box,[]);
    },"ghost");
    const ferramentas=E("div","","nc-listas-ferramentas saida-listas-ferramentas saida-ferramentas-compactas");visualizar.setAttribute("aria-label","Ver como publicador");visualizar.title="Ver como publicador";visualizar.classList.add("saida-consultar");visualizar.innerHTML='<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6z"/><circle cx="12" cy="12" r="2.5"/></svg>';ferramentas.append(busca,visualizar);
    ativos.classList.add("nc-listas-corpo");listas.append(topAtivas,ferramentas,ativos,arq);listas.classList.toggle("nc-sem-ativas",!ativas.length);
    if(!ativas.length)ativos.append(E("p","Nenhuma lista ativa.","nc-nota"));
    function operar(l,j){return api("/listas/"+l.id,j).then(carregar)}
    for(const l of estado.listas){
      const card=E("article","","nc-card nc-card-gestao"), top=E("div","","nc-top"), botoes=E("div","","nc-icones");
      top.append(E("h4",l.nome),E("span",l.casas.length+(l.casas.length===1?" casa":" casas"),"nc-contagem-lista"));
      if(l.ativa){
        if(turno?.gerencia&&l.saida_id===turno.id&&Array.isArray(l.dupla)&&l.dupla.every(uid=>turno.turno?.presentes.includes(uid))){
          const lapis=icone("editar","Editar dupla "+l.nome,()=>editarDuplaSalva(l));
          top.append(lapis);
        }
        const app=icone("enviar","Enviar pelo Anotar",()=>acao(app,async()=>{await operar(l,{acao:"anotar"});status.textContent="Lista disponível no Anotar de "+l.nome+"."}));
        const link=icone("link","Link da lista",()=>acao(link,()=>compartilhar(l,false)));
        const qr=icone("qr","QR Code da lista",()=>acao(qr,()=>compartilhar(l,true)));
        if(l.no_app){
          app.disabled=true;app.classList.add("nc-app-enviado");
          app.title="Enviada pelo Anotar";app.setAttribute("aria-label","Enviada pelo Anotar");
          app.innerHTML='<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12 4 4L19 6"/></svg>';
        }else if(!l.pode_anotar){
          app.disabled=true;app.title="Convite pendente: usar link ou QR Code";app.setAttribute("aria-label",app.title);
        }
        const reorg=icone("reorganizar","Reorganizar pendências de "+l.nome,()=>acao(reorg,()=>reorganizarPendencias([l.id])));
        reorg.disabled=!podeReorganizar(l);
        botoes.append(reorg,app,link,qr);
      }else if(l.pode_excluir){
        const excluir=icone("lixeira","Excluir lista encerrada",()=>confirmar("Excluir lista?",
          "A lista sai desta tela. As visitas já registradas e os resultados recebidos são preservados.",
          "Excluir lista",()=>operar(l,{acao:"excluir",confirmar:true})));
        excluir.classList.add("nc-excluir");botoes.append(excluir);
      }
      const feitos=l.casas.filter(x=>x.estado).length, conferir=l.casas.filter(x=>x.estado==="revisar").length;
      const resultados=E("div","","nc-resultados-gestao");
      resultados.setAttribute("aria-label","Resultados da lista");
      for(const [res,rotulo] of Object.entries(rotulosNC)){
        const qtd=l.casas.filter(a=>a.estado&&a.estado!=="arquivado"&&a.resultado===res).length;
        if(qtd){const selo=E("span",rotulo+" "+qtd,"nc-resultado-contagem nc-selo");selo.dataset.res=res;resultados.append(selo)}
      }
      const pendentes=l.casas.length-feitos;
      if(pendentes)resultados.append(E("span","Pendentes "+pendentes,"nc-resultado-contagem nc-selo"));
      const arquivados=l.casas.filter(a=>a.estado==="arquivado").length;
      if(arquivados)resultados.append(E("span","Arquivados "+arquivados,"nc-resultado-contagem nc-selo"));
      const det=E("details");
      det.open=detalhesAbertos.get(l.id)??(conferir>0||(l.ativa&&feitos>0&&feitos===l.casas.length));
      det.ontoggle=()=>detalhesAbertos.set(l.id,det.open);
      det.append(E("summary","Ver endereços e resultados"));
      for(const a of l.casas){
        const linha=E("div","","nc-linha");linha.append(E("span",casaTexto(a)+" · T"+a.territorio));
        if(a.estado==="revisar"){
          const btn=B(rotulosNC[a.resultado]+" · conferir"+(a.tentativas>1?" ("+a.tentativas+" tentativas)":"") ,()=>{
            const box=E("div");box.append(E("p",casaTexto(a)),E("p",l.nome+" marcou "+rotulosNC[a.resultado]+"."));
            if(a.tentativas>1)box.append(E("p",a.tentativas+" tentativas nesta lista; publicar inclui as tentativas pendentes em ordem."));
            const mensagem=E("p","","nc-status");box.append(mensagem);
            const revisar=async ac=>{try{await api("/revisar/"+a.id,{acao:ac});d.close();await carregar()}catch(e){mensagem.textContent=e.message}};
            const d=modal("Conferir retorno",box,[B("Arquivar sem publicar",()=>confirmar("Arquivar retorno?","O retorno fica no histórico, sem criar uma tentativa em Registros.","Arquivar",()=>revisar("arquivar"))),B("Enviar para Registros",()=>revisar("confirmar"),"nc-primario")]);
          });
          const res=E("div","","nc-resultado-linha");
          res.append(btn);linha.append(res);
        }else if(a.estado){
          const res=E("div","","nc-resultado-linha");
          const selo=E("span",rotulosNC[a.resultado]||"Resultado registrado","nc-selo");
          selo.dataset.res=a.resultado;
          res.append(selo);
          if(a.estado==="arquivado")res.append(E("small","Arquivado · não publicado","nc-selo-status"));
          if(a.tentativas>1)res.append(E("small",a.tentativas+" tentativas","nc-selo-status"));
          linha.append(res);
        }else if(l.ativa){
          const res=E("div","","nc-resultado-linha nc-pendente-gestao");
          const editar=icone("editar","Alterar "+casaTexto(a),()=>{
            const box=E("div","","nc-detalhes"),sel=E("select"),msg=E("p","","nc-status");
            sel.setAttribute("aria-label","Ação para o endereço");
            sel.append(opt("Escolha uma ação",""),opt("Retirar da lista","retirar"),...ativas.filter(x=>x.id!==l.id).map(x=>opt("Mover para "+x.nome,x.id)));
            box.append(E("p",casaTexto(a)+" · T"+a.territorio,"nc-nota"),campo("Ação",sel),msg);
            const b=B("Confirmar",async()=>{
              const valor=sel.value;if(!valor)return;
              b.disabled=true;sel.disabled=true;
              try{await operar(l,{acao:valor==="retirar"?"retirar":"mover",casa:a.id,destino:Number(valor)||null});d.close()}
              catch(e){msg.textContent=e.message}
              finally{b.disabled=false;sel.disabled=false}
            },"nc-primario");
            b.disabled=true;sel.onchange=()=>{b.disabled=!sel.value;msg.textContent=""};
            const d=modal("Alterar endereço na lista",box,[b]);
          });
          editar.classList.add("nc-alterar-endereco");
          res.append(E("span","Pendente","nc-selo"),editar);linha.append(res);
        }else{
          linha.append(E("span","Não anotado","nc-selo"));
        }
        det.append(linha);
      }
      const info=E("div","","nc-nota nc-info-lista");info.append(E("span",statusLista(l),"nc-validade-lista"));
      if(l.no_app){
        const selo=E("span","","nc-enviada");
        const check=E("span","✓");check.setAttribute("aria-hidden","true");
        selo.append(check,"Enviada pelo Anotar");info.append(selo);
      }else if(!l.pode_anotar&&l.ativa){
        info.append(E("span","Convite pendente: usar link ou QR Code"));
      }
      if(l.ativa&&l.casas.some(a=>!a.estado)){
        const rota=rotaMaisProxima(l,()=>l.casas.filter(a=>!a.estado),"Google Maps: casa pendente mais próxima da lista de "+l.nome);
        rota.classList.add("nc-rota-gestao");
        info.append(rota);
      }
      const progresso=E("p","","nc-nota nc-progresso-lista");
      progresso.append(E("span",feitos+"/"+l.casas.length+" trabalhados"),E("span",conferir+" a conferir"));
      card.append(top,info,progresso,resultados,det);
      if(botoes.childElementCount||l.ativa){
        const rodape=E("div","","nc-rodape-lista");rodape.append(botoes);
        if(l.ativa){
          const encerrar=B("Encerrar",()=>confirmar("Encerrar lista?","Ela some do menu do publicador. Casas sem atendimento voltam à fila quando não houver envio para conferir.","Encerrar",()=>operar(l,{acao:"encerrar"})),"nc-encerrar-lista");
          encerrar.setAttribute("aria-label","Encerrar lista");rodape.append(encerrar);
        }
        card.append(rodape);
      }
      if(!l.ativa&&l.casas.some(x=>x.estado==="revisar"))ativos.append(card);else(l.ativa?ativos:arq).append(card);
    }
  }
  const filtroNC=E("div","","nc-filtro-presentes"), buscaNC=E("input");
  buscaNC.type="search";buscaNC.placeholder="Buscar por nome";buscaNC.setAttribute("aria-label","Buscar por nome");
  buscaNC.addEventListener("input",()=>desenharPresentes(true));
  const datasNC=E("details","","u-periodo");datasNC.id="nc-datas";
  datasNC.innerHTML=`
    <summary id="nc-cal-resumo">Selecionar período</summary>
    <p id="nc-cal-orienta" aria-live="polite"></p>
    <div class="u-cal-nav">
      <button id="nc-cal-anterior" type="button" aria-label="Mês anterior">‹</button>
      <strong id="nc-cal-mes" aria-live="polite"></strong>
      <button id="nc-cal-proximo" type="button" aria-label="Próximo mês">›</button>
    </div>
    <div class="u-cal-grade" id="nc-cal-grade" role="group" aria-label="Dias do mês"></div>`;
  const resumoNC=datasNC.querySelector("summary");
  const fecharDatasNC=()=>{datasNC.open=false;resumoNC.focus({preventScroll:true});};
  const calendarioNC=disponibilidade.calendario(datasNC,()=>{
    if(turno?.ativa)montarTurno();else desenharPresentes(true);
    // O calendário compartilhado restaura o foco no dia ao redesenhar.
    queueMicrotask(fecharDatasNC);
  },{prefixo:"nc-cal"});
  const hojeNC=disponibilidade.hoje();
  calendarioNC.abrir({inicio:hojeNC,fim:hojeNC});
  datasNC.append(B("Todas as datas",()=>{
    calendarioNC.limpar();
  },""));
  filtroNC.append(buscaNC,datasNC);
  const opcoesPresentes=E("div","","nc-lista-presentes"), contagem=E("p","","nc-presentes-contagem");
  opcoesPresentes.tabIndex=0;
  opcoesPresentes.setAttribute("role","group");
  opcoesPresentes.setAttribute("aria-label","Lista de participantes");
  contagem.setAttribute("role","status");
  let previaAberta=true;
  const corpoPrevio=E("div","","saida-presenca-corpo");
  const alternarPrevio=window.AnotarSaidas.botaoListaPresenca(0,previaAberta,()=>{previaAberta=!previaAberta;corpoPrevio.hidden=!previaAberta;contarPresentes();});
  function contarPresentes(){
    const n=opcoesPresentes.querySelectorAll("input:checked").length;
    contagem.textContent=n===1?"1 pessoa selecionada":n+" pessoas selecionadas";window.AnotarSaidas.atualizarBotaoListaPresenca(alternarPrevio,n,previaAberta);
  }
  opcoesPresentes.addEventListener("change",()=>{contarPresentes();resumo.querySelector("[data-card-presentes]")?.atualizar();});
  corpoPrevio.append(filtroNC,opcoesPresentes,contagem);presentes.append(E("legend","Quem está presente?","nc-presenca-legenda"),alternarPrevio,corpoPrevio);
  function desenharPresentes(reiniciar=false){
    if(!Array.isArray(estado.usuarios))return;
    const topo=opcoesPresentes.scrollTop;
    const selecionados=new Set([...opcoesPresentes.querySelectorAll("input:checked")].map(x=>Number(x.value)));
    const datas=calendarioNC.valor(), busca=disponibilidade.norm(buscaNC.value);
    opcoesPresentes.replaceChildren();
    const lista=[...estado.usuarios].sort((a,b)=>a.nome.localeCompare(b.nome,"pt-BR"));
    let visiveis=0;
    for(const p of lista){
      const chk=E("input");chk.type="checkbox";chk.value=p.id;chk.disabled=ocupados().has(p.id);chk.checked=!chk.disabled&&selecionados.has(p.id);
      const periodo=disponibilidade.periodo(p);
      const lab=E("label");
      const disponivel=!datas || p.vinculo!=="fora" ||
        Boolean(p.chegada&&p.saida&&p.chegada<=datas.fim&&p.saida>=datas.inicio);
      lab.hidden=!chk.checked&&(!disponivel||!disponibilidade.norm(p.nome).includes(busca));
      if(lab.hidden)lab.style.display="none";else visiveis++;
      lab.append(chk,E("span",p.nome+(!p.entra?" · Pendente":"")+(periodo?" · "+periodo:"")));
      opcoesPresentes.append(lab);
    }
    if(!visiveis)opcoesPresentes.append(E("p","Nenhum nome neste filtro.","nc-presentes-vazia"));
    opcoesPresentes.scrollTop=reiniciar?0:topo;
    contarPresentes();
  }
  function metricaDetalhes(rotulo,grupo){
    const selecionados=territoriosSelecionados===null?null:[...territoriosSelecionados];
    const mapa=grupo==="total"?estado.territorios_total:estado.territorios;
    const valor=selecionados===null?estado[grupo]:selecionados.reduce((n,t)=>n+(mapa?.[t]||0),0);
    const numero=E("strong",String(valor??0));
    const botao=B("",()=>abrirDetalhes(rotulo,grupo,numero,selecionados),"nc-metrica nc-metrica-detalhes");
    const linha=E("span",rotulo,"nc-metrica-rotulo");
    const seta=E("span");seta.setAttribute("aria-hidden","true");
    seta.innerHTML='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="m9 6 6 6-6 6"/></svg>';
    linha.append(seta);
    botao.append(numero,linha);botao.setAttribute("aria-haspopup","dialog");
    return botao;
  }
  function abrirDetalhes(rotulo,grupo,numero,selecionados){
    const corpo=E("div","","nc-metrica-corpo");
    const desc=E("p",grupo==="total"?"Inclui os endereços já reservados em listas e os que aguardam revisão.":"Endereços que podem entrar numa nova lista.","nc-nota");
    if(selecionados!==null)desc.append(E("span"," Território(s): "+selecionados.map(n=>"T"+n).join(", ") + "."));
    const aviso=E("p","Carregando…","nc-nota");aviso.setAttribute("role","status");
    const casas=E("ul","","nc-metrica-lista");
    const mais=B("Carregar mais",()=>buscar(),"nc-metrica-mais");mais.hidden=true;
    corpo.append(desc,aviso,casas,mais);
    const dlg=modal(rotulo,corpo,[]);dlg.classList.add("nc-metrica-modal");
    let pos=0, carregando=false;
    async function buscar(){
      if(carregando||pos===null)return;
      carregando=true;mais.disabled=true;
      try{
        const d=await api("/gestao/detalhes?grupo="+grupo+"&offset="+pos+(selecionados===null?"":"&territorios="+encodeURIComponent(selecionados.join(","))));
        if(!dlg.open)return;
        const primeira=pos===0;
        for(const a of d.casas){
          const li=E("li");
          li.append(E("strong",casaTexto(a)));
          const info="Território "+a.territorio+(grupo==="total"?(a.disponivel?" · Disponível":" · Em lista ou revisão"):"");
          li.append(E("small",info));casas.append(li);
        }
        pos=d.proximo;mais.hidden=pos===null;mais.textContent="Carregar mais";
        if(primeira)numero.textContent=String(d.total);
        aviso.textContent=d.total?(d.total===1?"1 endereço":d.total+" endereços"):"Nenhum endereço neste total.";
      }catch(e){
        if(!dlg.open)return;
        aviso.textContent=e.message;mais.hidden=false;mais.textContent="Tentar novamente";
      }finally{carregando=false;mais.disabled=false}
    }
    buscar();
  }
  async function carregar(){
    try{estado=await api("/gestao");}catch(e){if(e.status===403){semGerencia();return;}throw e;}
    atualizarTerritorio();
    desenharPresentes();
    if(window.AnotarSaidas)await acaoTurno();
    if(!container.isConnected)return;
    render();
    if(inicial){inicial=false;if(reqAtual){etapa=3;}else{restaurarConfig();if(estado.listas.some(l=>l.ativa||turno?.ativa&&l.saida_id===turno.id)){etapa=4;uiTurno.aberto=false;montarTurno();}}}
    montarEtapa();
  }
  const ronda=setInterval(()=>{
    if(!container.isConnected||container.closest(".page")?.hidden){clearInterval(ronda);return;}
    if(!operando&&navigator.onLine&&document.visibilityState==="visible")acaoTurno();
  },12000);
  return carregar;
}
let atual, participante=false;
window.ncFechar=()=>{limparNCAcoes();if(root){root.replaceChildren();atual=null;participante=false;}};
if(root){
  window.ncAbrir=usuario=>{
    if(!usuario)return;
    const mount=E("div");root.replaceChildren(mount);
    const podeGerenciar=["master","admin","dirigente"].includes(usuario.tipo);
    // A liderança entra na gestão, como em Designação; a própria lista continua acessível.
    // Publicadores e uso offline abrem as listas pessoais.
    let pessoal=!podeGerenciar||!navigator.onLine;
    const acoes=E("div","","nc-acoes nc-visoes"), conteudo=E("div");
    const gestao=B("Gerenciar listas",()=>abrir(false));
    const minhas=B("Minhas listas",()=>abrir(true));
    const resposta=B("Tentar novamente",()=>abrir(pessoal));
    function erro(e){
      const aviso=E("p",e.message,"nc-status");aviso.setAttribute("role","alert");
      conteudo.replaceChildren(aviso,resposta);
    }
    acoes.hidden=true;acoes.setAttribute("role","group");acoes.setAttribute("aria-label","Não em Casa");acoes.append(minhas,gestao);mount.append(acoes);
    mount.append(conteudo);
    function abrir(verMinhas){
      limparNCAcoes();pessoal=verMinhas;
      participante=pessoal;
      for(const [btn,selecionado] of [[gestao,!pessoal],[minhas,pessoal]]){
        btn.classList.toggle("nc-primario",selecionado);btn.setAttribute("aria-pressed",String(selecionado));
      }
      // Um carregamento anterior não deve redesenhar a vista depois de trocar de aba.
      const alvo=E("div");conteudo.replaceChildren(alvo);
      if(pessoal&&window.AnotarSaidas&&navigator.onLine){
        const pres=E("div","","nc-card");conteudo.prepend(pres);
        const mostrar=async()=>{
          try{
            const d=await window.AnotarSaidas.api("nc");
            if(!pres.isConnected)return;
            acoes.hidden=!d.gerencia;
            const b=B(d.presente?"Retirar minha presença":"Marcar presença",async()=>{
              b.disabled=true;try{const ok=await window.AnotarSaidas.presencaComConfirmacao("nc",d,null,!d.presente,async j=>{await window.AnotarSaidas.api("nc",{...j,id:d.id});return true});if(ok){await mostrar();if(atual)await atual(true)}else b.disabled=false}catch(e){pres.append(E("p",e.message,"nc-nota"));b.disabled=false}
            },d.presente?"ghost saida-largo":"nc-primario saida-largo saida-marcar-presenca");
            if(!d.presente)b.innerHTML=window.AnotarSaidas.rotuloPresenca();
            pres.replaceChildren(E("h3","Presença em Não em Casa"),E("p",d.ativa?(d.presente?"Presença confirmada":"Marca tua presença para o dirigente"):"Nenhuma saída de duplas ativa.","nc-nota"));
            if(d.ativa){if(d.presente_outra_saida&&!d.presente)pres.append(E("p","Já estás presente no Campo. Retira a presença lá antes de entrar em Não em Casa.","nc-nota"));else pres.append(b);if(d.presente&&!d.recebida)pres.append(E("p","Aguardando lista do dirigente.","nc-nota"));if(d.recebida)pres.append(E("p",d.recebida.nomes.join(" | "),"nc-nota"));const recibo=E("div");recibo.innerHTML=window.AnotarSaidas.reciboSaida(d);pres.append(recibo)}
          }catch(e){if(pres.isConnected)pres.replaceChildren(E("p",e.message,"nc-nota"))}
        };mostrar();
        const ronda=setInterval(()=>{if(!pres.isConnected||document.getElementById("nao-em-casa").hidden){clearInterval(ronda);return;}mostrar()},12000);
      }
      const carregar=pessoal?filaTela(alvo,usuario):painel(alvo,()=>{if(alvo.isConnected){acoes.hidden=true;abrir(true);}});
      atual=carregar;
      carregar(true).catch(e=>{if(alvo.isConnected)erro(e)});
    }
    if(navigator.onLine&&window.AnotarSaidas){
      window.AnotarSaidas.api("nc").then(d=>{if(!mount.isConnected)return;acoes.hidden=!d.gerencia;abrir(!d.gerencia);}).catch(()=>{if(mount.isConnected)abrir(true);});
    }else abrir(pessoal);
  };
}
if(treino&&ext){
  ext.hidden=false;document.querySelector("main h2").textContent="Não em Casa";
  participante=true;atual=filaTela(ext,null,null,"",treino);atual(true);
  addEventListener("hashchange",()=>location.reload());
}else if(token&&ext){
  ext.hidden=false;
  const h=document.querySelector("main h2");if(h)h.textContent="Não em Casa";
  const bytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(token));
  const digest=Array.from(new Uint8Array(bytes),x=>x.toString(16).padStart(2,"0")).join("");
  participante=true;atual=filaTela(ext,null,token,digest);atual(true);
}
window.dispatchEvent(new Event("nc-pronto"));
window.addEventListener("online",()=>atual?.(true).catch(()=>{}));
if(root||ext)setInterval(()=>{
  if(participante&&navigator.onLine&&document.visibilityState==="visible"&&
    (ext&&!ext.hidden||root&&!root.closest(".page").hidden))atual?.(true).catch(()=>{});
},30000);
})();
