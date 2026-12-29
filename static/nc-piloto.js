/* Master-only NC simulation. No production mutation routes, no local storage. */
(()=>{
"use strict";
const root=document.getElementById("ncp-app");
if(!root)return;
let S=null;
const E=(tag,text="",cls="")=>{const n=document.createElement(tag);n.textContent=text;if(cls)n.className=cls;return n;};
const B=(text,fn,primary=false)=>{const b=E("button",text,primary?"nc-primario":"ghost");b.type="button";b.onclick=fn;return b;};
const ctrl=(name,node)=>{const l=E("label",name);l.append(node);return l;};
const option=(text,val)=>new Option(text,String(val));
const norm=x=>String(x||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
const addr=a=>a.rua+", "+a.numero+(a.unidade?" · "+a.unidade:"");
const statusNome={nc:"Não em casa",atendeu:"Atendeu",re:"Revisita",eb:"Estudo",nao_visitar:"Não visitar"};
const endpoint="/api/nao-em-casa/piloto";
async function api(j){
 const r=await fetch(endpoint,{method:j?"POST":"GET",cache:"no-store",credentials:"same-origin",headers:j?{"Content-Type":"application/json"}:{},body:j?JSON.stringify(j):undefined});
 const d=await r.json();if(!r.ok||d.simulacao!==true)throw Error(d.erro||"Piloto indisponível.");return d;
}
function msg(t){if(S){S.msg=t;const p=root.querySelector(".ncp-msg");if(p)p.textContent=t;}}
function pessoa(id){return S.pessoas.find(p=>p.id===id);}
function nomes(g){return g.ids.map(i=>pessoa(i)?.nome||"Participante").join(" | ");}
function forma(g){return g.ids.length===3?"Trio":g.ids.length===2?"Dupla":"Individual";}
const card=()=>E("article","","nc-card");
function ir(n){S.etapa=n;S.msg="";S.erroGeracao="";render();document.getElementById("ncp-titulo").scrollIntoView({block:"start"});}
function dialog(t,conteudo,acoes=[]){
 const d=E("dialog","","nc-modal ncp-modal"),top=E("div","","u-modal-topo modal-topo-x"),x=B("×",()=>d.close());
 x.className="modal-fechar-x";x.setAttribute("aria-label","Fechar");top.append(E("h3",t),x);
 d.append(top,conteudo);if(acoes.length){const a=E("div","","nc-acoes");a.append(...acoes);d.append(a);}
 document.body.append(d);d.addEventListener("close",()=>d.remove(),{once:true});d.showModal();return d;
}
async function confirmar(t,desc,rotulo){return new Promise(resolve=>{
 const box=E("div");box.append(E("p",desc));
 let aceito=false;const d=dialog(t,box,[B(rotulo,()=>{aceito=true;d.close();},true)]);
 d.addEventListener("close",()=>resolve(aceito),{once:true});
});}
function erroGeracao(t){if(!S)return;S.erroGeracao=t||"";window.AnotarSaidas.mostrarErroAcao(root.querySelector("#ncp-erro-geracao"),t);}
function tarefa(fn,local=false){return async()=>{const s=S;if(!s||s.busy)return;s.busy=true;msg("");if(local)erroGeracao("");try{await fn(s);}catch(e){if(S===s){if(local)erroGeracao(e.message||"Não foi possível gerar as listas.");else msg(e.message);}}finally{if(S===s){s.busy=false;root.querySelectorAll("[data-ncp-busy]").forEach(b=>b.disabled=false);}}};}
function acao(text,fn,primary=true,local=false){const b=B(text,()=>{if(!S?.busy){b.disabled=true;tarefa(fn,local)();}},primary);b.dataset.ncpBusy="";if(local)b.setAttribute("aria-describedby","ncp-erro-geracao");return b;}
function dadosReq(grupos,excluir=[],listas=undefined,limite=S.limite){
 return {modo:S.modo,grupos:grupos.map(g=>({ids:[...g.ids],...(g.manual?{manual:true}:{})})),territorios:S.territorios===null?null:[...S.territorios],limite,excluir,...(listas===undefined?{}:{listas})};
}
function gruposPara(ids){
 if(!ids.length)throw Error("Marca pelo menos uma pessoa.");
 if(S.modo==="individual")return ids.map(id=>({ids:[id],casas:[]}));
 return window.AnotarSaidas.sugerir({pessoas:S.pessoas,turno:{presentes:ids},historico:S.historico}).map(g=>({ids:g.ids,casas:[]}));
}
function chaves(grupos){return grupos.flatMap(g=>g.casas.map(a=>a.chave));}
function enviados(){return S.publicadas.filter(g=>!g.encerrada);}
function semLista(){const ocupados=new Set(enviados().filter(g=>g.casas.length).flatMap(g=>g.ids));return [...S.presentes].filter(i=>!ocupados.has(i));}
function listaPresenca(alvo,pendentes=false){
 const busca=E("input");busca.type="search";busca.placeholder="Buscar por nome";busca.setAttribute("aria-label","Buscar participante");
 const cont=E("p","","nc-nota"),lista=E("div","","ncp-presentes nc-lista-presentes");
 const ocupados=new Set(enviados().flatMap(g=>g.ids));
 const s=S;const corpo=E("div","","saida-presenca-corpo");s.presAberta??=!pendentes;
 const rotular=()=>{alternar.setAttribute("aria-expanded",String(s.presAberta));alternar.textContent=s.presAberta?"Recolher presença":"Editar presença";};const alternar=window.AnotarSaidas.botaoListaPresenca(s.presentes.size,s.presAberta,()=>{s.presAberta=!s.presAberta;corpo.hidden=!s.presAberta;rotular();});alternar.classList.add("saida-presenca-compacta");rotular();
 corpo.hidden=!s.presAberta;
 function desenhar(){
  cont.textContent="";rotular();
  lista.replaceChildren();
  for(const p of S.pessoas.filter(p=>norm(p.nome).includes(norm(busca.value)))){
   const l=E("label"),c=E("input");c.type="checkbox";c.checked=S.presentes.has(p.id);c.disabled=pendentes&&ocupados.has(p.id);c.setAttribute("aria-label",p.nome);
   const t=E("span",p.nome+(p.entra?"":" · Convite pendente"));t.append(E("small",window.AnotarSaidas.rotuloA2(p.vinculo)));if(!p.grupo||!p.faixa)t.append(E("small","Classificação pendente"));
   l.append(c,t);c.onchange=()=>{if(c.checked)S.presentes.add(p.id);else S.presentes.delete(p.id);rotular();s.cardPresentes?.atualizar();if(pendentes)atualizarAlerta();};
   lista.append(l);
  }
  if(!lista.children.length)lista.append(E("p","Nenhum participante encontrado.","nc-nota"));
 }
 busca.oninput=desenhar;desenhar();corpo.append(busca,lista,cont);alvo.append(alternar,corpo);
}
function atualizarAlerta(){const el=root.querySelector("[data-ncp-gerar-atrasados]"),n=semLista().length;if(el){el.textContent="Gerar listas para "+n+(n===1?" presente":" presentes");el.hidden=!n;}S.cardPresentes?.atualizar();}
function territorioPicker(){
 const box=E("div"),g=E("div","","nc-territorio-grade ncp-territorios"),res=E("p","","nc-nota");
 let sel=S.territorios===null?null:new Set(S.territorios);
 const todos=B("Todos",()=>{sel=null;desenhar();});
 const nums=[...new Set([...Object.keys(S.estoque.territorios_total||{}),...Object.keys(S.estoque.territorios)])].map(Number).sort((a,b)=>a-b);
 const tiles=nums.map(n=>{const b=B("",()=>{if(sel===null)sel=new Set([n]);else if(sel.has(n))sel.delete(n);else sel.add(n);desenhar();});b.append(E("strong","T"+n),E("small",String(S.estoque.territorios[n]||0)));b.setAttribute("aria-label","Território "+n);return [n,b]});
 g.append(...tiles.map(x=>x[1]));
 const aplicar=B("Aplicar",()=>{S.territorios=sel===null?null:[...sel].sort((a,b)=>a-b);d.close();render();},true);
 function desenhar(){todos.setAttribute("aria-pressed",String(sel===null));for(const [n,b] of tiles)b.setAttribute("aria-pressed",String(sel!==null&&sel.has(n)));res.textContent=(sel===null?S.estoque.disponiveis:[...sel].reduce((n,t)=>n+(S.estoque.territorios[t]||0),0))+" endereços disponíveis";aplicar.disabled=sel!==null&&!sel.size;}
 box.append(todos,g,res);const d=dialog("Selecionar territórios",box,[aplicar]);desenhar();
}
function etapas(){
 const e=E("div","","ncp-etapas saida-etapas saida-quatro-etapas");
 ["Presença","Organizar","Conferir","Em andamento"].forEach((n,i)=>{const b=B("",async()=>{if(i+1===S.etapa||S.busy)return;if(S.etapa===3&&S.rascunho.length&&i!==2){if(!await confirmar("Sair da prévia?","A prévia ainda não foi salva.","Descartar prévia"))return;S.rascunho=[];}if(i===0)S.presAberta=true;if(i===1)S.aditivo=S.publicadas.length>0;ir(i+1);});b.innerHTML=window.AnotarSaidas.iconeEtapa(i);b.append(E("span",n));b.setAttribute("aria-current",i+1===S.etapa?"step":"false");e.append(b);});
 return e;
}
function barra(...bs){const a=E("div","","ncp-acoes saida-proximos");a.append(...bs);if(bs.some(b=>b.getAttribute("aria-describedby")==="ncp-erro-geracao"))a.append(window.AnotarSaidas.avisoAcao("ncp-erro-geracao",S.erroGeracao));return a;}
function resumo(){const g=S.rascunho||[],n=semLista().length;return S.etapa===4?n+(n===1?" presente sem lista":" presentes sem lista"):g.length?g.length+(g.length===1?" grupo":" grupos"):"";}
function planejar(soPendentes=false){
 return async s=>{
  const ids=soPendentes?semLista():[...s.presentes];
  let gs;
  if(!soPendentes&&s.rascunho.length&&s.rascunhoModo===s.modo&&[...s.rascunho.flatMap(g=>g.ids)].sort().join()===ids.sort().join())gs=s.rascunho.map(g=>({ids:g.ids,casas:[]}));
  else gs=gruposPara(ids);
  const r=await api(dadosReq(gs,chaves(enviados())));
  if(S!==s)return;
  if(!r.listas?.some(l=>l.casas.length))throw Error("Nenhum endereço pôde ser incluído nas listas. Confere os territórios e a disponibilidade.");
  s.erroGeracao="";s.rascunho=r.listas;s.rascunhoModo=s.modo;s.retiradas=[];s.total=r.total;s.aditivo=soPendentes;s.etapa=3;s.msg="";render();
 };
}
function trocarModal(ix,publicada=false){
 const s=S,gs=publicada?enviados():s.rascunho,g=gs[ix],box=E("div"),fixo=E("select"),novo=E("select"),nota=E("p","","nc-status");
 // In a trio, choose the member who leaves; in a pair, explicitly choose who stays.
 fixo.append(...g.ids.map(id=>option(pessoa(id).nome,id)));
 const disponiveis=[...s.presentes].filter(id=>!g.ids.includes(id)&&(publicada||!enviados().some(o=>o.ids.includes(id))));
 novo.append(option("Escolher participante",""),...disponiveis.map(id=>option(pessoa(id).nome,id)));
 const obter=()=>{const copia=gs.map(z=>({ids:[...z.ids],manual:z.manual})),fica=Number(fixo.value),sai=g.ids.length===2?g.ids.find(id=>id!==fica):fica,alvo=Number(novo.value);if(!disponiveis.includes(alvo))return null;const j=copia.findIndex(z=>z.ids.includes(alvo));copia[ix].ids=copia[ix].ids.map(id=>id===sai?alvo:id);copia[ix].manual=true;if(j>=0){copia[j].ids=copia[j].ids.map(id=>id===alvo?sai:id);copia[j].manual=true;}return copia;};
 const ok=B("Aplicar troca",()=>{const cps=obter();if(!cps)return;cps.forEach((gp,i)=>{gs[i].ids=gp.ids;gs[i].manual=gp.manual;});d.close();render();},true);
 function atualizar(){const cps=obter();ok.disabled=!cps;nota.textContent=cps?"Edição manual: "+nomes(cps[ix]):"Escolhe qualquer participante presente."; }
 box.append(ctrl(g.ids.length===2?"Manter nesta dupla":"Participante que sai",fixo),ctrl("Trazer de outro grupo",novo),nota);fixo.onchange=novo.onchange=atualizar;const d=dialog("Trocar participante",box,[ok]);atualizar();
}
function mover(a,origem){
 const s=S,box=E("div"),sel=E("select");
 sel.append(option("Escolher destino",""),...(origem===null?[]:[option("Retirar da prévia","retirar")]),...s.rascunho.map((g,i)=>({g,i})).filter(({g,i})=>i!==origem&&g.casas.length<s.limite).map(({g,i})=>option(nomes(g),i)));
 box.append(E("p",addr(a)),ctrl("Destino",sel),E("p","O percurso será revalidado antes de simular o envio.","nc-nota"));
 const b=B("Aplicar",()=>{if(sel.value==="")return;if(origem!==null)s.rascunho[origem].casas=s.rascunho[origem].casas.filter(x=>x.chave!==a.chave);else s.retiradas=s.retiradas.filter(x=>x.chave!==a.chave);if(sel.value==="retirar")s.retiradas.push(a);else s.rascunho[Number(sel.value)].casas.push(a);d.close();render();},true);
 const d=dialog("Alterar endereço",box,[b]);
}
function listaCard(g,i,publicada=false){
 const c=card(),head=E("div","","ncp-lista-head");head.append(E("strong",nomes(g)),E("span",g.casas.length+" casas","nc-contagem-lista"));c.append(head);
 if(publicada){
  const feitos=g.casas.filter(a=>a.resultado).length,prog=E("progress");prog.max=g.casas.length||1;prog.value=feitos;
  c.append(E("p",(g.encerrada?"Encerrada · ":"Enviada (simulada) · ")+feitos+"/"+g.casas.length+" trabalhadas","nc-nota"),prog,E("small",g.encerrada?"Encerrada":"Até o dirigente encerrar","nc-nota"));
 }else{c.append(E("p",forma(g)+(g.casas.length?" · "+(g.blocos?g.blocos+" bloco(s)"+(g.distancia_conferida?" · Até "+g.distancia_m+" m dentro de um bloco":" · Confira as ruas sem coordenadas"):g.distancia_conferida?"Percurso até "+g.distancia_m+" m":"Confira as ruas sem coordenadas"):" · Sem endereços disponíveis"),"nc-nota"));if(S.modo==="duplas")c.append(B("Trocar participante",()=>trocarModal(i)));}
 const d=E("details"),sum=E("summary","Ver endereços ("+g.casas.length+")");d.append(sum);
 for(const a of g.casas){const row=E("div","","ncp-endereco");row.append(E("span",addr(a)+" · T"+a.territorio));if(!publicada)row.append(B("Alterar",()=>mover(a,i)));else row.append(E("small",a.resultado?statusNome[a.resultado]:"Pendente","nc-nota"));d.append(row);}
 c.append(d);
 if(publicada&&!g.encerrada){
  c.append(B("Editar dupla salva",()=>trocarModal(enviados().indexOf(g),true)));const menu=E("details");menu.append(E("summary","Ações da lista"),B("Ver como publicador",()=>vista(g.ids[0])),B("Link / QR de teste",()=>{const box=E("p","Este piloto não cria links ou QR reais. Na versão definitiva esta ação abrirá o convite da lista.");dialog("Compartilhar lista",box);}),B("Reorganizar pendências",tarefa(async s=>{
   if(!await confirmar("Reorganizar pendências?","Mantém os resultados registrados e troca somente as casas pendentes.","Reorganizar"))return;
   const feitas=g.casas.filter(a=>a.resultado);const outros=enviados().filter(o=>o!==g);const cap=(g.limite||s.limite)-feitas.length;
   if(cap<=0){msg("Não há vagas nesta lista.");return;}
   const r=await api(dadosReq([g],[...chaves(outros),...feitas.map(a=>a.chave)],undefined,cap));
   if(S!==s)return;g.casas=[...feitas,...r.listas[0].casas];render();msg("Pendências reorganizadas no piloto.");
  }),false),B("Encerrar lista",async()=>{if(!await confirmar("Encerrar lista?","Somente no piloto.","Encerrar"))return;g.encerrada=true;render();}));
  c.append(menu);
 }
 return c;
}
function vista(id){
 const s=S,box=E("div"),sel=E("select"),alvo=E("div");
 sel.append(option("Selecionar publicador",""),...s.pessoas.map(p=>option(p.nome,p.id)));
 if(id)sel.value=String(id);
 function montar(){
  alvo.replaceChildren();if(!sel.value)return;
  const pid=Number(sel.value),p=pessoa(pid),g=enviados().find(g=>g.ids.includes(pid)),c=card();
  c.append(E("h3","Minha lista"));
  if(!s.presentes.has(pid)&&!g){const b=B("Marcar presença",()=>{s.presentes.add(pid);montar();},true);b.classList.add("saida-marcar-presenca");b.innerHTML=window.AnotarSaidas.rotuloPresenca();c.append(E("p","Confirma tua presença para o dirigente."),b);}
  else if(!g){c.append(E("strong","Presença confirmada","ncp-confirmada"),E("p","Aguardando lista do dirigente."));}
  else{
   c.append(E("strong","Lista recebida (piloto)","ncp-confirmada"),E("h4",nomes(g)),E("p","Território(s) "+[...new Set(g.casas.map(a=>a.territorio))].join(", ")+" · "+g.casas.length+" casas","nc-nota"),E("small",g.encerrada?"Encerrada":"Até o dirigente encerrar","nc-nota"));
   const feitos=g.casas.filter(a=>a.resultado&&!a.volta),pend=g.casas.filter(a=>!a.resultado||a.volta),prog=E("progress");prog.max=g.casas.length||1;prog.value=feitos.length;
   c.append(E("p",feitos.length+" trabalhadas · "+pend.length+" pendentes"),prog,E("p","Resultados simulados, não enviados ao sistema.","nc-nota"));
   if(pend.length)c.append(B("Próximo endereço",()=>alvo.querySelector(".ncp-pendente")?.scrollIntoView({block:"center"}),true));
   function marcar(a,res){a.resultado=res;a.tentativas=(a.tentativas||0)+1;delete a.volta;montar();}
   let rua="";
   for(const a of pend){
    const t=a.rua+" · T"+a.territorio;if(t!==rua){c.append(E("h4",t));rua=t;}
    const linha=E("div","","nc-casa ncp-pendente");linha.append(E("span",a.numero+(a.unidade?" · "+a.unidade:"")),B("Não em casa",()=>marcar(a,"nc")),B("Atendeu",()=>marcar(a,"atendeu")));
    linha.children[1].className="nc-ausente";linha.children[2].className="nc-atendeu";
    const outro=B("Outro",()=>{const x=E("div");for(const res of ["re","eb","nao_visitar"])x.append(B(statusNome[res],()=>{d2.close();marcar(a,res);}));const d2=dialog("Outros resultados (piloto)",x);});outro.className="nc-outro";linha.append(outro);c.append(linha);
   }
   if(feitos.length){const d=E("details");d.append(E("summary","Anotações feitas ("+feitos.length+")"));for(const a of feitos){const row=E("div","","ncp-endereco");row.append(E("span",addr(a)+" · "+statusNome[a.resultado]),B("Corrigir",()=>{const box=E("div");for(const r of ["nc","atendeu","re","eb","nao_visitar"])box.append(B(statusNome[r],()=>{a.resultado=r;d3.close();montar();}));const d3=dialog("Corrigir resultado",box);}));d.append(row);}c.append(d);}
   const retornar=feitos.filter(a=>a.resultado==="nc"&&(a.tentativas||0)<4);if(!pend.length&&retornar.length)c.append(B("Tentar novamente ("+retornar.length+")",()=>{retornar.forEach(a=>a.volta=true);montar();},true));
  }
  if(s.presentes.has(pid)&&!g)c.append(B("Retirar presença",()=>{s.presentes.delete(pid);montar();}));
  alvo.append(c);
 }
 sel.onchange=montar;box.append(E("p","Visão de teste. Nenhum resultado será registrado.","nc-nota"),ctrl("Publicador",sel),alvo);montar();
 const d=dialog("Ver como publicador",box);d.addEventListener("close",()=>{if(S===s)render();});
}
function render(){
 const s=S;if(!s)return;root.replaceChildren();
 const topo=E("div","","ncp-faixa");topo.append(E("strong","AMBIENTE DE TESTE"),E("span","Nada será gravado ou enviado."));const sair=E("a","Sair do teste","saida-sair-teste");sair.href="#/nao-em-casa";sair.onclick=e=>{e.preventDefault();window.ir?.("nao-em-casa",true);};topo.append(sair);const m=E("p",s.msg||"","nc-status ncp-msg");m.setAttribute("role","status");root.append(topo,m);
 root.append(etapas());
 const t=E("div","","ncp-resumo saida-resumo");t.append(E("strong",s.etapa===1?"Quem está presente?":s.etapa===2?"Como vamos trabalhar?":s.etapa===3?"Conferir listas":"Saída em andamento"),s.cardPresentes=window.AnotarSaidas.botaoCardPresentes(()=>S===s?{pessoas:s.pessoas,turno:{presentes:[...s.presentes]}}:null,resumo));root.append(t);
 if(s.etapa===1){
  const c=card();listaPresenca(c,s.publicadas.length>0);root.append(c,barra(B("Continuar",()=>{if(!s.presentes.size){msg("Seleciona pelo menos uma pessoa.");return;}s.aditivo=s.publicadas.length>0;ir(2);},true)));
 }else if(s.etapa===2){
  const modos=E("div","","ncp-modos saida-modos");for(const [v,n,desc] of [["duplas","Listas para duplas","Uma lista compartilhada pelo grupo."],["individual","Listas individuais","Uma lista para cada participante."]]){const b=B("",()=>{s.modo=v;render();});b.append(E("strong",n),E("small",desc));b.setAttribute("aria-pressed",String(s.modo===v));modos.append(b);}
  const c=card(),tot=E("div","","ncp-totais");c.classList.add("ncp-config");
  const contar=(mapa,global)=>s.territorios===null?global:s.territorios.reduce((n,t)=>n+(mapa?.[t]||0),0);
  for(const [valor,rotulo] of [[contar(s.estoque.territorios_total,s.estoque.total),"Não em casa"],[contar(s.estoque.territorios,s.estoque.disponiveis),"disponíveis"]]){const qtd=E("div","","ncp-total");qtd.append(E("strong",String(valor)),E("small",rotulo));tot.append(qtd);}
  const linhaConfig=(rotulo,controle,id)=>{const linha=E("div","","ncp-campo");controle.id=id;const titulo=E(controle.tagName==="BUTTON"?"span":"label",rotulo);if(titulo.tagName==="LABEL")titulo.htmlFor=id;linha.append(titulo,controle);return linha;};
  const lim=E("input");lim.type="number";lim.inputMode="numeric";lim.min="1";lim.max="80";lim.value=s.limite;lim.oninput=()=>s.limite=Number(lim.value);
  const selecionados=s.territorios===null?"Todos":s.territorios.map(n=>"T"+n).join(", ");
  const tb=B(s.territorios!==null&&s.territorios.length>3?s.territorios.length+" territórios":selecionados,territorioPicker);tb.title=selecionados;
  c.append(tot,linhaConfig("Máximo de casas por "+(s.modo==="duplas"?"grupo":"pessoa"),lim,"ncp-limite"),linhaConfig("Territórios",tb,"ncp-territorios"));
  root.append(modos,c,barra(B("Voltar",()=>ir(1)),acao("Gerar listas",async st=>{if(!Number.isInteger(st.limite)||st.limite<1||st.limite>80)throw Error("Informe um limite de 1 a 80 casas.");await planejar(st.publicadas.length>0)(st);},true,true)));
 }else if(s.etapa===3&&!s.rascunho.length){
  root.append(E("p","Nenhuma prévia gerada. Organiza os presentes para gerar as listas.","nc-nota"),B("Organizar presentes",()=>ir(2),true));
 }else if(s.etapa===4&&!s.publicadas.length){
  root.append(E("p","Nenhuma lista salva nesta saída.","nc-nota"),B("Organizar presentes",()=>ir(2),true));
 }else if(s.etapa===3){
  const casas=s.rascunho.reduce((n,g)=>n+g.casas.length,0),sem=s.rascunho.filter(g=>!g.casas.length);
  root.append(E("p",casas+" casas na prévia · "+Math.max(0,s.total-casas)+" sem lista","ncp-faixa"));
  if(sem.length)root.append(E("p",sem.length+" grupo(s) sem endereços disponíveis. Nenhum endereço distante será incluído.","ncp-alerta"));
  const faltando=semLista().filter(id=>!s.rascunho.some(g=>g.ids.includes(id)));if(s.modo==="duplas"&&faltando.length)root.append(E("p",faltando.length+" presente(s) sem dupla compatível. Confere a companhia compatível e os vínculos: "+faltando.map(id=>pessoa(id).nome).join(", "),"ncp-alerta"));
  for(const [i,g] of s.rascunho.entries())root.append(listaCard(g,i));
  if(s.retiradas.length){const c=card();c.append(E("h4","Retirados da prévia"));for(const a of s.retiradas)c.append(B(addr(a),()=>mover(a,null)));root.append(c);}
  root.append(barra(B("Voltar",()=>ir(2)),acao("Simular envio",async st=>{
   if(!casas)throw Error("Não há endereços para enviar.");
   if(!await confirmar("Simular envio?","Nenhuma lista real será criada, reservada ou enviada.","Confirmar teste"))return;
   const r=await api(dadosReq(st.rascunho,chaves(enviados()),st.rascunho.map(g=>g.casas.map(a=>a.chave))));
   if(S!==st)return;
   const novas=r.listas.filter(g=>g.casas.length);st.publicadas.push(...novas.map(g=>({...g,limite:st.limite})));st.historico.push(...novas.map(g=>g.ids));st.rascunho=[];st.retiradas=[];st.etapa=4;st.presAberta=false;render();msg("Envio simulado. Nenhum registro real foi criado.");
  })),B("Ver como publicador",()=>vista()));
 }else{
  const gerar=acao("",planejar(true),true,true);gerar.dataset.ncpGerarAtrasados="";root.append(barra(gerar));atualizarAlerta();
  const pres=E("div","","nc-card");listaPresenca(pres,true);root.append(pres);
  const busca=E("input");busca.type="search";busca.placeholder="Buscar dupla ou participante";busca.setAttribute("aria-label","Buscar listas");
  const listas=E("div","","ncp-listas");
  function desenhar(){listas.replaceChildren();for(const [i,g] of s.publicadas.filter(g=>norm(nomes(g)).includes(norm(busca.value))).entries())listas.append(listaCard(g,i,true));}busca.oninput=desenhar;desenhar();
  root.append(busca,listas,B("Ver como publicador",()=>vista()));
 }
 const reiniciar=document.getElementById("ncp-reiniciar"),turno=document.getElementById("ncp-presenca-topo");
 reiniciar.hidden=false;reiniciar.disabled=!s.ativa;
 reiniciar.onclick=()=>{if(!s.busy)tarefa(async st=>{if(await confirmar("Reiniciar o piloto?","Descarta a simulação atual, sem alterar o sistema real.","Reiniciar")&&S===st)window.ncPilotoAbrir(st.eu);})();};
 window.AnotarSaidas.botaoTurno(turno,s.ativa,"Encerrar lista",()=>{
  if(s.busy)return;
  if(!s.ativa){s.ativa=true;s.presAberta=true;s.etapa=1;render();return;}
  tarefa(async st=>{if(await confirmar("Encerrar saída de teste?","Encerra somente as listas simuladas. Nada será alterado no sistema real.","Encerrar")&&S===st){enviados().forEach(g=>g.encerrada=true);st.rascunho=[];st.retiradas=[];st.presentes.clear();st.etapa=1;st.presAberta=true;st.ativa=false;render();msg("Saída de teste encerrada.");}})();
 });
 if(!s.ativa){root.replaceChildren(topo,m);const c=E("div");c.innerHTML=window.AnotarSaidas.presencaFechadaHTML();root.append(c.firstElementChild);}
}
function limparTopo(){for(const id of ["ncp-presenca-topo","ncp-reiniciar"]){const b=document.getElementById(id);if(b){b.hidden=true;b.disabled=true;b.onclick=null;}}}
window.ncPilotoFechar=()=>{S=null;limparTopo();root.replaceChildren();};
window.ncPilotoAbrir=async eu=>{
 if(eu?.tipo!=="master"){window.ncPilotoFechar();return;}
 limparTopo();const s=S={eu,ativa:true,etapa:1,pessoas:[],presentes:new Set(),modo:"duplas",limite:20,territorios:null,rascunho:[],publicadas:[],retiradas:[],historico:[],total:0,msg:"",busy:false};
 root.replaceChildren(E("p","Carregando dados de teste...","nc-nota"));
 try{const d=await api();if(S!==s)return;s.pessoas=d.pessoas;s.estoque=d;render();}
 catch(e){if(S===s)root.replaceChildren(E("p",e.message,"nc-status"),B("Tentar novamente",()=>window.ncPilotoAbrir(eu),true));}
};
})();
