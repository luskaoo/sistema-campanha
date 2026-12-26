/* Designacao: simulacao local. Nenhuma escrita, nenhum dado de usuario real. */
(() => {
"use strict";
const ficticios = [
["André Demo","H","Voluntário"],["Bruno Demo","H","Voluntário"],["Caio Demo","H","Convidado"],["Daniel Demo","H","Voluntário"],
["Elisa Demo","M","Voluntário"],["Fernanda Demo","M","Convidado"],["Gabriela Demo","M","Voluntário"],["Helena Demo","M","Convidado"],
["Igor Demo","H","Convidado"],["Julia Demo","M","Voluntário"],["Luciana Demo","M","Voluntário"],["Mateus Demo","H","Voluntário"],
["Nicolas Demo","H","Voluntário"],["Otávio Demo","H","Convidado"],["Paulo Demo","H","Voluntário"],["Rafael Demo","H","Voluntário"],
["Sofia Demo","M","Voluntário"],["Tamara Demo","M","Convidado"],["Valéria Demo","M","Voluntário"],["Yasmin Demo","M","Voluntário"]
];
const faixas=["Adulto","Jovem adulto","Adolescente","Criança"];
function menor(p){return ["Adolescente","Criança"].includes(p?.faixa);}
function pessoasIniciais(){return ficticios.map(([nome,grupo,vinculo],i)=>({id:i+1,nome,grupo,vinculo,perfil:i===0||i===4?"Master":i===3||i===7?"Dirigente":"Publicador",faixa:["Adulto","Adulto","Adolescente","Jovem adulto","Adulto","Criança","Adulto","Jovem adulto","Adolescente","Adulto","Adulto","Adulto"][i]||"Adulto",selecionado:false,pendente:false}));}
function grupoSeguro(ids,pessoas){const ps=ids.map(id=>pessoas.find(p=>p.id===id));return ps.every(p=>p&&faixas.includes(p.faixa))&&new Set(ps.map(p=>p.grupo)).size===1&&ps.filter(menor).length<=1&&ps.some(p=>!menor(p))&&(!ps.some(p=>p.faixa==="Criança")||ps.length===3&&ps.filter(p=>!menor(p)).length===2);}
function embaralhar(a,rng=Math.random){const b=[...a];for(let i=b.length-1;i>0;i--){const j=Math.floor(rng()*(i+1));[b[i],b[j]]=[b[j],b[i]];}return b;}
function duplasBase(pessoas,rng=Math.random){
 const selecionados=pessoas.filter(p=>p.selecionado);
 if(selecionados.some(p=>!["H","M"].includes(p.grupo)))throw Error("Confirme o grupo de todos os participantes selecionados.");
 const grupos=[];
 for(const tipo of ["H","M"]){
  const ps=selecionados.filter(p=>p.grupo===tipo),adultos=embaralhar(ps.filter(p=>!menor(p)).map(p=>p.id),rng),menores=embaralhar(ps.filter(menor).map(p=>p.id),rng),locais=[];
  const criancas=menores.filter(id=>ps.find(p=>p.id===id).faixa==="Criança"),adolescentes=menores.filter(id=>!criancas.includes(id));
  if(criancas.length*2+adolescentes.length>adultos.length)throw Error("Faltam adultos do mesmo grupo: cada criança precisa de dois adultos e cada adolescente de um.");
  for(const id of criancas)locais.push({ids:[adultos.shift(),adultos.shift(),id],quadras:[]});
  for(const id of adolescentes)locais.push({ids:[adultos.shift(),id],quadras:[]});
  while(adultos.length>=2)locais.push({ids:adultos.splice(0,adultos.length===3?3:2),quadras:[]});
  if(adultos.length){const par=locais.find(g=>g.ids.length===2);if(!par)throw Error("Há uma pessoa sem parceiro. Selecione mais alguém do mesmo grupo.");par.ids.push(adultos.shift());}
  grupos.push(...locais);
 }
 if(!grupos.length)throw Error("Selecione os participantes.");
 return grupos;
}
const HISTORICO=[[1,2],[1,3],[2,4],[5,7],[5,6],[7,8],[8,10],[5,8]];
const chavePar=(a,b)=>[a,b].sort((x,y)=>x-y).join(":");
function repeticoes(grupos,historico=HISTORICO){
 const anteriores=historico.flatMap(g=>g.flatMap((a,i)=>g.slice(i+1).map(b=>chavePar(a,b))));
 const atual=grupos.flatMap(g=>g.ids.flatMap((a,i)=>g.ids.slice(i+1).map(b=>chavePar(a,b))));
 return atual.reduce((total,p)=>total+anteriores.filter(x=>x===p).length,0);
}
function duplas(pessoas,rng=Math.random,historico=HISTORICO){
 let melhor=duplasBase(pessoas,rng),nota=repeticoes(melhor,historico);
 for(let i=0;i<250&&nota>0;i++){const g=duplasBase(pessoas,rng),n=repeticoes(g,historico);if(n<nota){melhor=g;nota=n;}}
 return melhor;
}
const limiteQuadra=(limite,q)=>typeof limite==="function"?limite(q):limite;
function distribuir(grupos,quadras,limite,rng=Math.random,parcial=false){
 if(new Set(quadras).size!==quadras.length||quadras.some(q=>!Number.isInteger(limiteQuadra(limite,q))||limiteQuadra(limite,q)<1||limiteQuadra(limite,q)>20))throw Error("Confira as quadras e o limite.");
 const vagas=embaralhar(quadras,rng).flatMap(q=>Array(limiteQuadra(limite,q)).fill(q));
 if(!parcial&&grupos.length>vagas.length)throw Error("Não há vagas para todas as duplas. Acrescente outro território.");
 return grupos.map((g,i)=>({...g,quadras:i<vagas.length?[vagas[i]]:[]}));
}
function validar(grupos,pessoas,quadras,limite){
 if(!grupos.length)return "Gere as duplas antes de simular o envio.";
 const ids=grupos.flatMap(g=>g.ids),sel=pessoas.filter(p=>p.selecionado).map(p=>p.id);
 if(ids.length!==sel.length||new Set(ids).size!==ids.length||ids.some(id=>!sel.includes(id)))return "Confira a presença e a composição das duplas.";
 for(const g of grupos){
  if(g.ids.length<2||g.ids.length>3||!grupoSeguro(g.ids,pessoas))return "Há uma dupla ou trio inválido.";
  if(!g.quadras.length||new Set(g.quadras).size!==g.quadras.length||g.quadras.some(q=>!quadras.includes(q)))return "Escolha pelo menos uma quadra válida para cada dupla.";
 }
 for(const q of quadras)if(grupos.filter(g=>g.quadras.includes(q)).length>limiteQuadra(limite,q))return "Quadra "+q+" excede o limite de duplas.";
 return "";
}
function trocar(grupos,pessoas,gidx,oldId,newId){
 const primeiro=pessoas.find(p=>p.id===oldId),segundo=pessoas.find(p=>p.id===newId);
 const outro=grupos.findIndex(g=>g.ids.includes(newId));
 if(!primeiro||!segundo||primeiro.grupo!==segundo.grupo||outro<0||outro===gidx||!grupos[gidx]?.ids.includes(oldId))return false;
 const a=grupos[gidx].ids.map(id=>id===oldId?newId:id),b=grupos[outro].ids.map(id=>id===newId?oldId:id);if(!grupoSeguro(a,pessoas)||!grupoSeguro(b,pessoas))return false;grupos[gidx].ids=a;grupos[outro].ids=b;return true;
}
// A geometria existente representa as regioes dos cartoes, ainda sujeitas a revisao.
function recortarAnel(anel,a,b,lado){
 const sinal=p=>lado*((b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]));
 const pontos=anel.slice(0,-1),out=[];
 for(let i=0;i<pontos.length;i++){
  const p=pontos[i],q=pontos[(i+1)%pontos.length],sp=sinal(p),sq=sinal(q);
  if(sp>=0)out.push(p);
  if((sp>=0)!==(sq>=0)){const f=sp/(sp-sq);out.push([p[0]+(q[0]-p[0])*f,p[1]+(q[1]-p[1])*f]);}
 }
 return out.length>=3?[...out,out[0]]:[];
}
function quadrasGeograficas(t,cid){
 const g=t?.geometria;if(!g)return [];
 const polys=g.type==="Polygon"?[g.coordinates]:g.type==="MultiPolygon"?g.coordinates:[];
 // Territorio 09 de Sarandi: quatro quadras confirmadas no piloto.
 // Avenida Setecentos Quatro atravessa a regiao oeste. Recorte indicativo
 // pela linha entre os extremos da via, sem modificar o mapa cadastrado.
 if(Number(cid)===1&&Number(t.numero)===9&&polys.length===3&&t.bbox?.[0]>286900&&t.bbox?.[0]<286930&&t.bbox?.[2]>287140&&t.bbox?.[2]<287170){
  const oeste=polys.reduce((a,b)=>Math.min(...a[0].map(p=>p[0]))<Math.min(...b[0].map(p=>p[0]))?a:b);
  const a=[286912.5,1680973.8],b=[287013.6,1680947.4];
  const cortes=[-1,1].map(lado=>oeste.map(r=>recortarAnel(r,a,b,lado)).filter(r=>r.length>=4));
  if(cortes.every(p=>p.length))return [...cortes,...polys.filter(p=>p!==oeste)];
 }
 return polys;
}
function centroQuadra(poly){
 const r=poly[0],xs=r.map(p=>p[0]),ys=r.map(p=>p[1]),x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
 const mid=[(x0+x1)/2,(y0+y1)/2],pontos=[];
 for(let i=1;i<12;i++)for(let j=1;j<12;j++){const p=[x0+(x1-x0)*i/12,y0+(y1-y0)*j/12];if(porPonto(r,p)&&!poly.slice(1).some(r=>porPonto(r,p)))pontos.push(p);}
 const d=p=>(p[0]-mid[0])**2+(p[1]-mid[1])**2;return pontos.sort((a,b)=>d(a)-d(b))[0]||mid;
}
if(typeof module!=="undefined"&&module.exports){module.exports={pessoasIniciais,duplas,distribuir,validar,trocar,repeticoes,quadrasGeograficas};return;}
const $=id=>document.getElementById(id);
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pencil='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m14 5 5 5M4 20l4-1 12-12-4-4L4 15z"/></svg>';
const pin='<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M20 10c0 6-8 11-8 11S4 16 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.6"/></svg>';

let S=null,N=null,geracao=0,contaPiloto="",contaNC="",prazoTimer=null,prazoNCTimer=null;
const contextoPiloto=eu=>eu?.tipo==="master"?String(eu.id)+":"+String(eu.congregacao?.id):"";
function novo(){return {pessoas:pessoasIniciais(),inicio:Date.now(),horas:8,expira:Date.now()+8*3600000,encerrada:false,grupos:[],territorios:[],territorio:null,cid:null,mapa:null,limites:{},escolhidos:{},quantidades:{},quantidade:0,limite:2,quadras:[],enviado:null,enviados:[],recebidas:{},avisos:[],aba:"gerenciar",pessoa:1,edicao:null,filtro:"",novo:false,editarPessoa:null};}
const nome=id=>S.pessoas.find(p=>p.id===id)?.nome||"";
const nomes=g=>g.ids.map(nome).join(" e ");
const msg=t=>{if($("des-msg"))$("des-msg").textContent=t||"";};
function invalidar(){S.grupos=[];S.enviado=null;S.edicao=null;}
function saidaAtiva(){return !!S&&!S.encerrada&&Date.now()<S.expira;}
function reprogramarPrazo(){
 clearTimeout(prazoTimer);if(!saidaAtiva())return;
 prazoTimer=setTimeout(()=>{if(!S)return;S.encerrada=true;msg("Prazo encerrado. Nenhuma designação ativa.");render();if(!$("nao-em-casa").hidden&&typeof eu!=="undefined")ncPresencas("nao-em-casa",eu);},Math.max(1,S.expira-Date.now()));
}
function novaSaida(){const {territorios,cid,mapa,quantidades}=S;S={...novo(),territorios,cid,mapa,quantidades};reprogramarPrazo();msg("Nova saída simulada: ninguém presente.");}
function validadeHTML(){return '<div class="des-card"><h3>Saída ativa (simulação)</h3><p class="des-note">Válida até '+esc(new Date(S.expira).toLocaleString("pt-BR"))+'.</p><label>Validade<select id="des-prazo">'+[2,4,8,12].map(h=>'<option value="'+h+'" '+(S.horas===h?"selected":"")+'>'+h+' horas</option>').join("")+'</select></label><button type="button" class="ghost" id="des-encerrar">Encerrar designação</button></div>';}
function porPonto(r,p){let inside=false;for(let i=0,j=r.length-1;i<r.length;j=i++){const [x,y]=r[i],[a,b]=r[j];if((y>p[1])!==(b>p[1])&&p[0]<(a-x)*(p[1]-y)/(b-y)+x)inside=!inside;}return inside;}
function pathGeo(g){const polys=g.type==="Polygon"?[g.coordinates]:g.coordinates;return polys.map(poly=>poly.map(r=>r.map((p,i)=>(i?"L":"M")+Number(p[0])+" "+(-Number(p[1]))).join(" ")+" Z").join(" ")).join(" ");}
function territorioAtual(numero=S.territorio){return S.mapa?.territorios?.find(t=>Number(t.numero)===numero);}
function todasQuadras(){return Array.from({length:S.quantidade||0},(_,i)=>i+1);}
const todasChaves=()=>Object.entries(S.escolhidos).flatMap(([n,c])=>c.quadras.map(q=>n+":"+q));
const cap=q=>S.escolhidos[String(q).split(":")[0]]?.limite||0;
const labelQuadra=q=>{const [n,b]=String(q).split(":");return "T"+n.padStart(2,"0")+" · Q"+b;};
function selecionarTerritorio(n){
 S.territorio=n||null;S.quantidade=S.quantidades[n]??0;
 if(n&&!S.escolhidos[n])S.escolhidos[n]={limite:S.limites[n]||2,quadras:todasQuadras()};
 S.limite=S.escolhidos[n]?.limite||2;S.quadras=S.escolhidos[n]?.quadras||[];
}
function salvarAtivo(){if(S.territorio)S.escolhidos[S.territorio]={limite:S.limite,quadras:[...S.quadras]};}
function mapasDesignados(g){
 const porTerr={};for(const chave of g.quadras){const [n,q]=chave.split(":").map(Number);(porTerr[n]??=[]).push(q);}
 return Object.entries(porTerr).map(([n,qs])=>'<div class="des-inset"><strong>Quadras '+qs.join(", ")+'</strong>'+mapaBloco(qs,Number(n),g.quantidades[n]??0)+'</div>').join("");
}
function resumoTerritorios(){
 const chaves=todasChaves(),total=chaves.reduce((n,q)=>n+cap(q),0),faltam=Math.max(0,S.grupos.length-total),pend=S.grupos.filter(g=>!g.quadras.length).length;
 return '<div class="des-inset"><strong>Territórios nesta saída</strong>'+Object.entries(S.escolhidos).map(([n,c])=>'<div class="des-heading"><button type="button" class="des-individual" data-foco-terr="'+n+'">T'+n.padStart(2,"0")+' · '+c.quadras.length+' quadras × '+c.limite+' duplas</button><button type="button" class="des-icon" aria-label="Retirar território '+n+'" data-remover-terr="'+n+'">✕</button></div>').join("")+'<p class="des-note">Vagas: '+total+' · Duplas/trios: '+S.grupos.length+' · Sem designação: '+pend+'.</p>'+(faltam?'<p class="des-banner">Faltam vagas para '+faltam+' dupla(s). Acrescenta outro território ou mais quadras.</p>':'')+'</div>';
}
function mapaHTML(destaques=[],numero=S.territorio,quantidade=S.quantidade){
 const t=territorioAtual(numero),regioes=quadrasGeograficas(t,S.cid);
 if(t&&Array.isArray(t.bbox)&&t.geometria){
  const [x0,y0,x1,y1]=t.bbox,w=x1-x0,h=y1-y0,pad=Math.max(w,h)*.08;
  const ruas=Object.values(S.mapa.ruas||{}).flat().filter(l=>Math.max(l[0],l[2])>=x0-pad&&Math.min(l[0],l[2])<=x1+pad&&Math.max(l[1],l[3])>=y0-pad&&Math.min(l[1],l[3])<=y1+pad);
  const r=Math.max(w,h)*.042,coincide=regioes.length===quantidade;
  const areas=regioes.map((poly,i)=>'<path data-regiao="'+(i+1)+'" d="'+pathGeo({type:"Polygon",coordinates:poly})+'" fill="'+(coincide&&destaques.includes(i+1)?"#ff8a00":"#f4d9ab")+'" fill-opacity="'+(coincide&&destaques.includes(i+1)?".65":".34")+'" stroke="#b76f15" stroke-width="'+r/13+'" fill-rule="evenodd"/>').join("");
  const rotulos=coincide?regioes.map((poly,i)=>{const p=centroQuadra(poly);return '<g><circle cx="'+p[0]+'" cy="'+(-p[1])+'" r="'+r+'" fill="'+(destaques.includes(i+1)?"#ff8a00":"#fff")+'" stroke="#a35c12" stroke-width="'+r/13+'"/><text x="'+p[0]+'" y="'+(-p[1]+r*.31)+'" font-size="'+r*.9+'" font-weight="700" text-anchor="middle" fill="#442700">'+(i+1)+'</text></g>';}).join(""):"";
  return '<svg class="des-mapa-svg" role="img" aria-label="Mapa real com limites sugeridos das quadras" viewBox="'+[x0-pad,-y1-pad,w+2*pad,h+2*pad].join(" ")+'"><rect x="'+(x0-pad)+'" y="'+(-y1-pad)+'" width="'+(w+2*pad)+'" height="'+(h+2*pad)+'" fill="#f5f2e9"/>'+areas+ruas.map(l=>'<line x1="'+l[0]+'" y1="'+(-l[1])+'" x2="'+l[2]+'" y2="'+(-l[3])+'" stroke="#b9bab3" stroke-width="'+r/7+'" />').join("")+rotulos+'</svg>';
 }
 if(!numero)return "";
 return '<div class="des-mapa-foto"><img alt="Cartão real do território" src="/api/territorios/'+Number(S.cid)+'/'+Number(numero)+'"></div>';
}
function rota(numero=S.territorio){const t=territorioAtual(numero);const r=t?.rota;return Array.isArray(r)&&r.length===2&&r.every(Number.isFinite)?'<a class="des-icon" target="_blank" rel="noopener noreferrer" href="https://www.google.com/maps/dir/?api=1&amp;destination='+r.join("%2C")+'" aria-label="Abrir rota ao território no Google Maps" title="Google Maps: rota ao território">'+pin+'</a>':"";}
function mapaBloco(q,numero=S.territorio,quantidade=S.quantidade){const conferido=quadrasGeograficas(territorioAtual(numero),S.cid).length===quantidade&&quantidade>0;return '<div class="des-map-head"><strong>Território '+String(numero??"—").padStart(2,"0")+'</strong>'+rota(numero)+'</div>'+mapaHTML(q,numero,quantidade)+'<p class="des-note">' +(conferido?'Mapa real. Limites sugeridos a conferir; a rota abre o território.':'Quantidade manual: falta demarcar as quadras no mapa. A rota abre o território.')+ '</p>';}
function preservarRolagem(seletor,redesenhar,foco){
 const lista=document.querySelector(seletor),topo=lista?.scrollTop||0;
 const externo=$("anotar-area-rolagem"),area=externo?.scrollTop||0,janela=window.scrollY;
 redesenhar();
 if(foco)document.querySelector(foco)?.focus({preventScroll:true});
 const nova=document.querySelector(seletor);if(nova)nova.scrollTop=topo;
 if(externo)externo.scrollTop=area;
 window.scrollTo(window.scrollX,janela);
}
function render(){
 if(!S||!$("des-conteudo")||$("designacao").hidden)return;
 $("des-gerenciar").classList.toggle("on",S.aba==="gerenciar");$("des-minha").classList.toggle("on",S.aba==="minha");
 $("des-gerenciar").setAttribute("aria-pressed",String(S.aba==="gerenciar"));$("des-minha").setAttribute("aria-pressed",String(S.aba==="minha"));
 const el=$("des-conteudo");
 if(!saidaAtiva()){el.innerHTML='<div class="des-card"><h3>Designação encerrada</h3><p>Não há saída ativa. Aguarda o dirigente iniciar outra.</p>'+(S.aba==="gerenciar"?'<button type="button" class="send" id="des-nova-saida">Iniciar nova saída</button>':'')+'</div>';return;}
 if(S.aba==="minha"){
  const pessoa=S.pessoas.find(p=>p.id===S.pessoa)||S.pessoas[0],g=S.recebidas[pessoa.id],revisao=S.avisos.find(a=>a.pendentes.includes(pessoa.id)),retirou=S.avisos.some(a=>a.id===pessoa.id);
  el.innerHTML='<div class="des-card"><label>Simular login de</label><select id="des-pessoa">'+S.pessoas.map(p=>'<option value="'+p.id+'" '+(p.id===pessoa.id?"selected":"")+'>'+esc(p.nome)+(p.perfil&&p.perfil!=="Publicador"?" ("+esc(p.perfil)+")":"")+'</option>').join("")+'</select></div>'+
  (g?'<div class="des-card"><p class="des-note">DESIGNAÇÃO SIMULADA · NÃO ENVIADA DE VERDADE</p><h3>'+esc(nomes(g))+'</h3>'+(revisao?'<div class="des-banner">Aguardando revisão do dirigente. '+esc(nome(revisao.id))+' retirou a presença. Não inicies a atividade até receber a nova designação.</div>':mapasDesignados(g)+'<p>Ao chegar, faz as anotações na página Registro.</p>')+'<button class="ghost" type="button" id="des-ausente">Retirar presença e avisar o dirigente (simulação)</button></div>':pessoa.selecionado?'<div class="des-card"><h3>Aguardando designação</h3><p>Presença confirmada. Aguarda o dirigente enviar tua designação.</p><button class="ghost" type="button" id="des-ausente">Retirar minha presença (simulação)</button></div>':'<div class="des-card"><h3>'+(retirou?"Presença retirada":"Nenhuma designação neste momento")+'</h3><p>'+(retirou?"Dirigente avisado na simulação. Podes confirmar presença novamente.":"Confirma tua presença para o dirigente preparar as duplas.")+'</p><button class="send" type="button" id="des-presenca">Estou presente</button></div>');return;
 }
 const sel=S.pessoas.filter(p=>p.selecionado),lista=S.pessoas.filter(p=>p.nome.toLowerCase().includes(S.filtro.toLowerCase()));
 el.innerHTML=validadeHTML()+(S.avisos.length?'<div class="des-banner" role="status"><strong>Alterações de presença após envio (simuladas)</strong>'+S.avisos.map(a=>'<p>'+esc(nome(a.id))+' retirou a presença. '+(a.pendentes.length?"Revisar designação de "+esc(a.pendentes.map(nome).join(", "))+".":"Designação revisada.")+'</p>').join("")+'</div>':'')+'<div class="des-card"><div class="des-heading"><h3>1. Quem está presente?</h3><span class="des-badge">'+sel.length+' selecionados</span></div><input type="search" id="des-busca" placeholder="Buscar nome" value="'+esc(S.filtro)+'"><div class="des-pessoas">'+lista.map(p=>'<div class="des-person-wrap"><label class="des-row"><input data-presente="'+p.id+'" type="checkbox" '+(p.selecionado?"checked":"")+'><span><b>'+esc(p.nome)+'</b><small>'+esc(p.perfil||"Publicador")+' · '+esc(p.vinculo)+' · '+(p.grupo==="H"?"Homem":p.grupo==="M"?"Mulher":"Confirmar grupo")+" · "+esc(p.faixa)+(p.pendente?" · Convite pendente (simulado)":"")+'</small></span></label><button type="button" class="des-icon" data-pessoa-editar="'+p.id+'" aria-label="Editar classificação de '+esc(p.nome)+'">'+pencil+'</button></div>'+(S.editarPessoa===p.id?'<div class="des-inset"><label>Grupo<select id="des-class-grupo"><option value="H" '+(p.grupo==="H"?"selected":"")+'>Homem</option><option value="M" '+(p.grupo==="M"?"selected":"")+'>Mulher</option></select></label><label>Faixa etária<select id="des-class-faixa">'+faixas.map(f=>'<option '+(f===p.faixa?"selected":"")+'>'+f+'</option>').join("")+'</select></label><button type="button" class="ghost" id="des-class-ok">Aplicar somente nesta simulação</button></div>':'')).join("")+'</div><button type="button" class="ghost" id="des-selecionar-todos">Selecionar todos os fictícios</button><button type="button" class="ghost" id="des-add">+ Novo participante (teste)</button>'+(S.novo?'<div class="des-inset"><label>Nome fictício<input id="des-novo-nome" maxlength="60" placeholder="Nome"></label><label>Vínculo<select id="des-vinculo"><option>Voluntário</option><option>Convidado</option></select></label><label>Grupo para dupla<select id="des-grupo"><option value="">Selecionar</option><option value="H">Homem</option><option value="M">Mulher</option></select></label><label>Faixa etária<select id="des-faixa">'+faixas.map(f=>'<option>'+f+'</option>').join("")+'</select></label><button type="button" class="ghost" id="des-add-confirmar">Incluir na simulação</button></div>':'')+'<button type="button" class="send" id="des-sortear">Sugerir duplas</button></div>'+
 '<div class="des-card"><h3>2. Prévia das duplas</h3><p class="des-note">Sorteio prioriza combinações que não se repetem no histórico fictício. '+(S.grupos.length?"Repetições no histórico: "+repeticoes(S.grupos)+".":"")+'</p>'+(S.grupos.length?S.grupos.map((g,i)=>'<div class="des-pair"><div class="des-heading"><div><small>'+(g.ids.length===3?"Trio ":"Dupla ")+(i+1)+'</small><b>'+esc(nomes(g))+'</b></div><button type="button" class="des-icon" data-editar="'+i+'" aria-label="Editar dupla '+(i+1)+'">'+pencil+'</button></div>'+(S.edicao===i?'<div class="des-inset"><label>Trocar participante<select id="des-antigo">'+g.ids.map(id=>'<option value="'+id+'">'+esc(nome(id))+'</option>').join("")+'</select></label><label>Com participante de outra dupla<select id="des-novo">'+S.grupos.filter((_,j)=>i!==j).flatMap(x=>x.ids).filter(id=>S.pessoas.find(p=>p.id===id)?.grupo===S.pessoas.find(p=>p.id===g.ids[0])?.grupo).map(id=>'<option value="'+id+'">'+esc(nome(id))+'</option>').join("")+'</select></label><button class="ghost" type="button" id="des-trocar">Trocar</button></div>':'')+'</div>').join(""):'<p class="des-note">Seleciona os presentes e gera uma sugestão.</p>')+'</div>'+
 '<div class="des-card"><h3>3. Territórios e quadras</h3>'+resumoTerritorios()+'<label>Acrescentar ou escolher território<select id="des-territorio"><option value="">Selecionar território</option>'+S.territorios.map(n=>'<option value="'+n+'" '+(n===S.territorio?"selected":"")+'>'+String(n).padStart(2,"0")+(S.escolhidos[n]?" · incluído":"")+'</option>').join("")+'</select></label><label>Duplas por quadra<input type="number" min="1" max="20" id="des-limite" value="'+S.limite+'" inputmode="numeric"></label>'+(S.territorio?'<p class="des-note">'+(S.quantidade?S.quantidade+" quadra(s) cadastrada(s) em Territórios.":"Quantidade não cadastrada. Configura em Territórios antes de distribuir.")+'</p>'+(!S.quantidade?'<button type="button" class="ghost" id="des-configurar">Configurar em Territórios</button>':'')+'<div class="des-q">'+todasQuadras().map(q=>'<label><input type="checkbox" data-quadra="'+q+'" '+(S.quadras.includes(q)?"checked":"")+'> Q'+q+'</label>').join("")+'</div>'+mapaBloco([]):'<p class="des-note">Acrescenta um ou mais territórios reais da congregação.</p>')+'<button type="button" class="ghost" id="des-distribuir">Sortear quadras / gerar nova prévia</button></div>'+
 '<div class="des-card"><h3>4. Conferir e enviar (simulação)</h3>'+(S.grupos.length?S.grupos.map((g,i)=>'<div class="des-pair"><strong>'+esc(nomes(g))+'</strong>'+(!g.quadras.length?'<p class="des-note">Sem designação</p>':'')+'<div class="des-q">'+todasChaves().map(q=>'<label><input type="checkbox" data-atribuicao="'+i+':'+q+'" '+(g.quadras.includes(q)?"checked":"")+'> '+labelQuadra(q)+'</label>').join("")+'</div><div class="des-envios">'+g.ids.map(id=>'<button type="button" class="des-individual" data-envio="'+id+'">'+(S.enviado&&S.enviados.includes(id)?"✓ Simulado: ":"Enviar a ")+esc(nome(id))+'</button>').join("")+'</div></div>').join("")+'<p class="des-note">Podes marcar mais de uma quadra para cada dupla, inclusive de territórios diferentes.</p>':'<p class="des-note">Gera a distribuição para conferir e ajustar.</p>')+'<button type="button" class="send" id="des-enviar">Simular envio para todos</button><button type="button" class="ghost" id="des-reset">Reiniciar simulação</button></div>';
}
function refazerQuadras(){if(!S.grupos.length)return;try{S.grupos=distribuir(S.grupos,todasChaves(),cap,Math.random,true);S.enviado=null;const faltam=S.grupos.filter(g=>!g.quadras.length).length;msg(faltam?"Prévia parcial: "+faltam+" dupla(s) sem quadras. Acrescente outro território.":"Prévia completa; aguarda tua confirmação.");}catch(e){S.grupos.forEach(g=>g.quadras=[]);msg(e.message);}}
function simularEnvio(ids){
 const erro=validar(S.grupos,S.pessoas,todasChaves(),cap);if(!todasChaves().length||erro)throw Error(erro||"Selecione o território.");
 if(!S.enviado){S.enviado=JSON.parse(JSON.stringify(S.grupos));S.enviados=[];}
 for(const id of ids){const g=S.grupos.find(g=>g.ids.includes(id));if(g)S.recebidas[id]={ids:[...g.ids],quadras:[...g.quadras],quantidades:{...S.quantidades}};for(const a of S.avisos)a.pendentes=a.pendentes.filter(p=>p!==id);}
 S.enviados=[...new Set([...S.enviados,...ids])];msg("Envio apenas simulado para "+ids.length+" participante(s). Nenhum dado gravado.");
}
function alterarPresenca(p,presente){
 if(!p||p.selecionado===presente)return;
 const transferiu=presente&&NCAtiva()&&contaNC===contaPiloto&&retirarNC(p.id);
 if(transferiu)N.aviso="Presença transferida de Não em Casa para Designação.";
 p.selecionado=presente;
 if(!presente){
  const g=S.recebidas[p.id];
  if(g){S.avisos.push({id:p.id,pendentes:g.ids.filter(id=>id!==p.id&&S.pessoas.find(u=>u.id===id)?.selecionado)});delete S.recebidas[p.id];}
  for(const a of S.avisos)a.pendentes=a.pendentes.filter(id=>id!==p.id);
  msg(g?"Presença retirada. O dirigente foi avisado na simulação.":"Presença retirada na simulação.");
 }else msg(transferiu?"Presença transferida de Não em Casa para Designação.":"Presença confirmada na simulação.");
 invalidar();
}
function clicar(e){
 if(!S)return;
 const t=e.target.closest("button");if(!t)return;
 if(t.id==="des-gerenciar"||t.id==="des-minha"){S.aba=t.id==="des-gerenciar"?"gerenciar":"minha";render();return;}
 if(t.id==="des-nova-saida"){novaSaida();render();return;}
 if(!saidaAtiva()){msg("Esta saída encerrou. Inicia uma nova em Gerenciar.");render();return;}
 if(t.dataset.focoTerr!==undefined){selecionarTerritorio(Number(t.dataset.focoTerr));render();return;}
 if(t.dataset.removerTerr!==undefined){const n=Number(t.dataset.removerTerr);delete S.escolhidos[n];S.grupos.forEach(g=>g.quadras=g.quadras.filter(q=>!q.startsWith(n+":")));S.enviado=null;if(S.territorio===n)selecionarTerritorio(Number(Object.keys(S.escolhidos)[0])||null);render();return;}
 if(t.dataset.envio!==undefined){try{simularEnvio([Number(t.dataset.envio)]);render();}catch(err){msg(err.message);}return;}
 if(t.dataset.pessoaEditar!==undefined){const id=Number(t.dataset.pessoaEditar);S.editarPessoa=S.editarPessoa===id?null:id;render();return;}
 if(t.dataset.editar!==undefined){S.edicao=S.edicao===Number(t.dataset.editar)?null:Number(t.dataset.editar);render();return;}
 try{
 switch(t.id){
 case "des-presenca":case "des-ausente":{const p=S.pessoas.find(p=>p.id===S.pessoa);alterarPresenca(p,t.id==="des-presenca");break;}
 case "des-class-ok":{const p=S.pessoas.find(p=>p.id===S.editarPessoa);p.grupo=$("des-class-grupo").value;p.faixa=$("des-class-faixa").value;S.editarPessoa=null;invalidar();break;}
 case "des-encerrar":S.encerrada=true;clearTimeout(prazoTimer);msg("Designação encerrada na simulação.");break;
 case "des-selecionar-todos":S.pessoas.forEach(p=>alterarPresenca(p,true));invalidar();preservarRolagem("#designacao .des-pessoas",render,"#des-selecionar-todos");return;
 case "des-add":S.novo=!S.novo;break;
 case "des-add-confirmar":{const n=$("des-novo-nome").value.trim(),grupo=$("des-grupo").value;if(!n||!grupo)throw Error("Informe o nome fictício e o grupo.");if(S.pessoas.some(p=>p.nome.toLowerCase()===n.toLowerCase()))throw Error("Já existe um participante com esse nome.");S.pessoas.push({id:Math.max(...S.pessoas.map(p=>p.id))+1,nome:n,grupo,perfil:"Publicador",faixa:$("des-faixa").value,vinculo:$("des-vinculo").value,selecionado:true,pendente:true});S.novo=false;invalidar();break;}
 case "des-sortear":S.grupos=duplas(S.pessoas);S.enviado=null;S.edicao=null;msg("Prévia de duplas gerada. Repetições no histórico fictício: "+repeticoes(S.grupos)+".");break;
 case "des-trocar":if(!trocar(S.grupos,S.pessoas,S.edicao,Number($("des-antigo").value),Number($("des-novo").value)))throw Error("A troca precisa preservar o mesmo grupo e a regra de acompanhamento de crianças e adolescentes.");S.edicao=null;S.enviado=null;break;
 case "des-configurar":if(typeof ir==="function")ir("territorios",true);return;
 case "des-distribuir":if(!todasChaves().length)throw Error("Escolha territórios com quadras cadastradas.");if(!S.grupos.length)throw Error("Primeiro sugira as duplas.");refazerQuadras();break;
 case "des-enviar":{simularEnvio(S.grupos.flatMap(g=>g.ids));if(!S.enviados.includes(S.pessoa))S.pessoa=S.enviados[0];S.aba="minha";break;}
 case "des-reset":{novaSaida();break;}
 default:return;
 }
 render();
 }catch(err){msg(err.message);}
}
function mudar(e){
 if(!S)return;const t=e.target;
 if(!saidaAtiva()){render();return;}
 if(t.id==="des-prazo"){const h=Number(t.value);if(![2,4,8,12].includes(h))return;S.horas=h;S.expira=Date.now()+h*3600000;reprogramarPrazo();msg("Validade atualizada.");}
 else if(t.dataset.presente){const id=Number(t.dataset.presente);alterarPresenca(S.pessoas.find(p=>p.id===id),t.checked);preservarRolagem("#designacao .des-pessoas",render,document.activeElement===t?'[data-presente="'+id+'"]':null);return;}
 else if(t.id==="des-pessoa"){S.pessoa=Number(t.value);}
 else if(t.id==="des-territorio"){selecionarTerritorio(Number(t.value)||null);S.enviado=null;}

 else if(t.id==="des-limite"){const n=Number(t.value);if(!Number.isInteger(n)||n<1||n>20){msg("Escolha entre 1 e 20.");t.value=S.limite;return;}S.limite=n;S.limites[S.territorio]=n;salvarAtivo();refazerQuadras();}
 else if(t.dataset.quadra){const q=Number(t.dataset.quadra);S.quadras=t.checked?[...S.quadras,q].sort((a,b)=>a-b):S.quadras.filter(x=>x!==q);salvarAtivo();refazerQuadras();}
 else if(t.dataset.atribuicao){const [i,n,k]=t.dataset.atribuicao.split(":"),q=n+":"+k,g=S.grupos[Number(i)];const novo=t.checked?[...g.quadras,q].sort():g.quadras.filter(x=>x!==q);if(t.checked&&S.grupos.filter(g=>g.quadras.includes(q)).length>=cap(q)){t.checked=false;msg(labelQuadra(q)+" já atingiu o limite.");return;}g.quadras=novo;S.enviado=null;}
 else return;render();
}
let instalado=false;
async function abrir(eu){
 if(eu?.tipo!=="master")return;
 const contexto=contextoPiloto(eu);if((S&&contaPiloto!==contexto)||(N&&contaNC!==contexto))fechar("",null);
 if(!instalado){instalado=true;const raiz=$("designacao");raiz.addEventListener("click",clicar);raiz.addEventListener("change",mudar);raiz.addEventListener("input",e=>{if(S&&e.target.id==="des-busca"){S.filtro=e.target.value;const p=e.target.selectionStart;render();$("des-busca").focus();$("des-busca").setSelectionRange(p,p);}});}
 if(S){render();return;}
 S=novo();contaPiloto=contexto;reprogramarPrazo();const vez=++geracao;render();msg("Carregando territórios da congregação…");
 try{const r=await fetch("/api/territorios",{cache:"no-store"});if(!r.ok)throw Error();const d=await r.json();if(vez!==geracao||!S)return;S.cid=d.congregacao;S.quantidades=d.quadras||{};S.territorios=d.numeros.filter(n=>!d.inativos.includes(n));if(d.dinamico){const m=await fetch("/api/territorios/dinamico",{cache:"no-store"});if(m.ok){const mapa=await m.json();if(vez!==geracao||!S)return;S.mapa=mapa;}}if(vez!==geracao||!S)return;msg(S.territorios.length?"Pronto para simular.":"Não há territórios ativos nesta congregação.");render();}
 catch{if(vez===geracao&&S)msg("Não foi possível carregar os mapas reais.");}
}
function fechar(p,eu){
 const contexto=contextoPiloto(eu);
 if(p==="nao-em-casa"&&(!S||contaPiloto===contexto)&&(!N||contaNC===contexto))return;
 if(S){S=null;clearTimeout(prazoTimer);contaPiloto="";geracao++;if($("des-conteudo"))$("des-conteudo").replaceChildren();msg("");}
 if(N){N=null;clearTimeout(prazoNCTimer);contaNC="";}
}
function novaNC(){return {presentes:new Set(),pessoa:1,horas:8,expira:Date.now()+8*3600000,encerrada:false,gestao:false,aviso:"",grupos:[],edicao:null,recebidas:{},revisoes:new Set()};}
function NCAtiva(){return !!N&&!N.encerrada&&Date.now()<N.expira;}
function programarNC(conta){
 clearTimeout(prazoNCTimer);
 if(NCAtiva())prazoNCTimer=setTimeout(()=>{if(!N)return;N.encerrada=true;ncPresencas("nao-em-casa",conta);},Math.max(1,N.expira-Date.now()));
}
function pessoasNC(){return pessoasIniciais().map(p=>({...p,selecionado:N.presentes.has(p.id)}));}
function nomesNC(g){const pessoas=pessoasNC();return g.ids.map(id=>pessoas.find(p=>p.id===id)?.nome||"").join(" e ");}
function invalidarNC(){N.grupos=[];N.edicao=null;}
function retirarNC(id){
 if(!N.presentes.delete(id))return false;
 const recebida=N.recebidas[id];
 if(recebida)for(const outro of recebida.ids)if(outro!==id&&N.presentes.has(outro)&&N.recebidas[outro])N.revisoes.add(outro);
 // Também revisa envios individuais quando a pessoa retirada ainda não recebeu.
 for(const [outro,g] of Object.entries(N.recebidas))if(Number(outro)!==id&&g.ids.includes(id)&&N.presentes.has(Number(outro)))N.revisoes.add(Number(outro));
 delete N.recebidas[id];N.revisoes.delete(id);invalidarNC();
 return true;
}
function confirmarNC(ids){
 const ps=pessoasNC(),esperados=ps.filter(p=>p.selecionado).map(p=>p.id),todos=N.grupos.flatMap(g=>g.ids);
 if(!todos.length||todos.length!==esperados.length||new Set(todos).size!==todos.length||todos.some(id=>!esperados.includes(id))||N.grupos.some(g=>g.ids.length<2||g.ids.length>3||!grupoSeguro(g.ids,ps)))throw Error("Confere a prévia e as presenças antes de enviar.");
 for(const id of ids){const g=N.grupos.find(g=>g.ids.includes(id));if(g){N.recebidas[id]={ids:[...g.ids]};N.revisoes.delete(id);}}
 N.aviso="Envio de dupla apenas simulado. As listas reais de endereços não foram alteradas.";
}
function previaNC(){
 const grupos=N.grupos,ps=pessoasNC();
 return '<div class="nc-piloto-duplas"><strong>Duplas de Não em Casa</strong><p class="des-note">Mesmas regras da Designação e histórico fictício. O dirigente confere antes de enviar.</p><button class="ghost" type="button" id="nc-piloto-sortear">Sugerir duplas</button>'+
 (N.revisoes.size?'<p role="status" class="des-note">Aguardam revisão do dirigente: '+[...N.revisoes].map(id=>esc(ps.find(p=>p.id===id)?.nome)).join(", ")+'.</p>':'')+
 grupos.map((g,i)=>'<div class="nc-piloto-dupla"><div class="des-config-linha"><strong>'+(g.ids.length===3?"Trio ":"Dupla ")+(i+1)+' · '+esc(nomesNC(g))+'</strong><button type="button" class="des-config-editar" data-nc-editar="'+i+'" aria-label="Editar dupla de Não em Casa '+(i+1)+'">'+pencil+'</button></div>'+
 (N.edicao===i?'<label>Trocar participante<select id="nc-piloto-antigo">'+g.ids.map(id=>'<option value="'+id+'">'+esc(ps.find(p=>p.id===id).nome)+'</option>').join("")+'</select></label><label>Com participante de outra dupla<select id="nc-piloto-novo-par">'+grupos.filter((_,j)=>j!==i).flatMap(x=>x.ids).filter(id=>ps.find(p=>p.id===id).grupo===ps.find(p=>p.id===g.ids[0]).grupo).map(id=>'<option value="'+id+'">'+esc(ps.find(p=>p.id===id).nome)+'</option>').join("")+'</select></label><button type="button" class="ghost" id="nc-piloto-trocar">Trocar</button>':'')+
 g.ids.map(id=>'<button type="button" class="ghost" data-nc-enviar="'+id+'">'+(N.recebidas[id]&&!N.revisoes.has(id)&&N.recebidas[id].ids.join()===g.ids.join()?"✓ Simulado: ":"Enviar a ")+esc(ps.find(p=>p.id===id).nome)+'</button>').join("")+'</div>').join("")+
 (grupos.length?'<button class="ghost" type="button" id="nc-piloto-enviar-todos">Simular envio para todos</button>':'')+'</div>';
}
function marcarNC(id,presente){
 if(!NCAtiva()||!pessoasIniciais().some(p=>p.id===id))return;
 if(!presente){retirarNC(id);N.aviso="Presença retirada de Não em Casa.";return;}
 const p=S?.pessoas.find(p=>p.id===id);
 const mudou=saidaAtiva()&&contaPiloto===contaNC&&p?.selecionado;
 if(mudou)alterarPresenca(p,false);
 if(!N.presentes.has(id)){N.presentes.add(id);invalidarNC();}
 N.aviso=mudou?"Presença transferida para Não em Casa. Dirigente da Designação avisado se já havia envio.":"Presença confirmada em Não em Casa.";
}
function ncPresencas(p,eu){
 const raiz=$("nc-presenca-piloto");if(!raiz)return;
 raiz.hidden=p!=="nao-em-casa"||eu?.tipo!=="master"||!navigator.onLine||$("nao-em-casa").hidden;
 if(raiz.hidden){raiz.replaceChildren();return;}
 const contexto=contextoPiloto(eu);
 if(!N||contaNC!==contexto){N=novaNC();contaNC=contexto;programarNC(eu);}
 const pessoas=pessoasNC(),ativos=NCAtiva(),minha=N.recebidas[N.pessoa];
 raiz.innerHTML='<strong>Presença em Não em Casa · piloto</strong><p class="des-note">Saída independente da Designação. A presença em uma desmarca a outra. Somente dados fictícios.</p>'+
 '<div role="status" class="des-note" id="nc-piloto-aviso">'+esc(N.aviso)+'</div>'+
 (ativos?'<p class="des-note">Válida até '+esc(new Date(N.expira).toLocaleString("pt-BR"))+'.</p><label>Simular login de <select id="nc-piloto-pessoa">'+pessoas.map(p=>'<option value="'+p.id+'" '+(p.id===N.pessoa?"selected":"")+'>'+esc(p.nome)+'</option>').join("")+'</select></label><button class="ghost" type="button" id="nc-piloto-minha">'+(N.presentes.has(N.pessoa)?"Retirar minha presença":"Estou presente")+'</button>'+
 (minha?'<p class="des-note">'+(N.revisoes.has(N.pessoa)?"Aguardando revisão do dirigente.":"Dupla confirmada (simulação): "+esc(nomesNC(minha)))+'</p>':N.presentes.has(N.pessoa)?'<p class="des-note">Aguardando a dupla de Não em Casa.</p>':'')+
 '<button class="ghost" type="button" id="nc-piloto-gestao">' +N.presentes.size+' presentes · Quem está presente?</button>'+
 (N.gestao?'<div class="nc-piloto-pessoas">'+pessoas.map(p=>'<label><input type="checkbox" data-nc-presente="'+p.id+'" '+(N.presentes.has(p.id)?"checked":"")+'>'+esc(p.nome)+'</label>').join("")+'</div>'+previaNC()+'<label>Validade<select id="nc-piloto-prazo">'+[2,4,8,12].map(h=>'<option value="'+h+'" '+(N.horas===h?"selected":"")+'>'+h+' horas</option>').join("")+'</select></label><button class="ghost" type="button" id="nc-piloto-encerrar">Encerrar saída de Não em Casa (simulação)</button>':''):'<p>Saída de Não em Casa encerrada.</p><button class="ghost" type="button" id="nc-piloto-nova">Iniciar nova saída de Não em Casa</button>');
 const redesenhar=()=>ncPresencas("nao-em-casa",eu);
 if(!ativos){$("nc-piloto-nova").onclick=()=>{N=novaNC();programarNC(eu);redesenhar();};return;}
 $("nc-piloto-pessoa").onchange=e=>{N.pessoa=Number(e.target.value);redesenhar();};
 $("nc-piloto-minha").onclick=()=>{marcarNC(N.pessoa,!N.presentes.has(N.pessoa));redesenhar();};
 $("nc-piloto-gestao").onclick=()=>{N.gestao=!N.gestao;redesenhar();};
 raiz.querySelectorAll("[data-nc-presente]").forEach(t=>t.onchange=()=>{const id=Number(t.dataset.ncPresente);marcarNC(id,t.checked);preservarRolagem("#nc-presenca-piloto .nc-piloto-pessoas",redesenhar,document.activeElement===t?'[data-nc-presente="'+id+'"]':null);});
 if(N.gestao){
  const executar=fn=>{try{if(NCAtiva())fn();}catch(e){N.aviso=e.message;}redesenhar();};
  $("nc-piloto-sortear").onclick=()=>executar(()=>{N.grupos=duplas(pessoasNC());N.edicao=null;N.aviso="Prévia de duplas pronta; aguarda confirmação do dirigente.";});
  raiz.querySelectorAll("[data-nc-editar]").forEach(t=>t.onclick=()=>{N.edicao=N.edicao===Number(t.dataset.ncEditar)?null:Number(t.dataset.ncEditar);redesenhar();});
  if($("nc-piloto-trocar"))$("nc-piloto-trocar").onclick=()=>executar(()=>{if(!trocar(N.grupos,pessoasNC(),N.edicao,Number($("nc-piloto-antigo").value),Number($("nc-piloto-novo-par").value)))throw Error("A troca precisa preservar o mesmo grupo e a regra de menores.");N.edicao=null;N.aviso="Troca aplicada à prévia."});
  raiz.querySelectorAll("[data-nc-enviar]").forEach(t=>t.onclick=()=>executar(()=>confirmarNC([Number(t.dataset.ncEnviar)])));
  if($("nc-piloto-enviar-todos"))$("nc-piloto-enviar-todos").onclick=()=>executar(()=>confirmarNC(N.grupos.flatMap(g=>g.ids)));
  $("nc-piloto-prazo").onchange=e=>{const h=Number(e.target.value);if([2,4,8,12].includes(h)){N.horas=h;N.expira=Date.now()+h*3600000;programarNC(eu);redesenhar();}};
  $("nc-piloto-encerrar").onclick=()=>{N.encerrada=true;clearTimeout(prazoNCTimer);redesenhar();};
 }
}
window.designacaoPilotoNC=ncPresencas;
// A configuração definitiva do mapa é separada da simulação, somente Master no piloto.
function abrirConfigQuadras(id,conta,cid,numero){
 const raiz=$(id);if(!raiz)return;
 const token=(raiz._quadrasToken||0)+1;raiz._quadrasToken=token;
 raiz.replaceChildren();raiz.hidden=true;
 if(conta?.tipo!=="master"||!Number.isInteger(Number(cid))||Number(cid)<1||!Number.isInteger(Number(numero))||Number(numero)<1)return;
 const url="/api/territorios/"+Number(cid)+"/"+Number(numero)+"/quadras";
 const atual=()=>raiz._quadrasToken===token&&raiz.closest("dialog")?.open;
 raiz.hidden=false;raiz.textContent="Carregando quadras…";
 let dados,editando=false,ocupado=false;
 function render(aviso=""){
  if(!atual()||!dados)return;
  const q=dados.quantidade,s=dados.sugerida;
  raiz.innerHTML='<div class="des-config-linha"><strong>'+(q===null?"Quadras não configuradas":q+(q===1?" quadra cadastrada":" quadras cadastradas"))+'</strong><button type="button" class="des-config-editar" aria-label="Editar quantidade de quadras" title="Editar quantidade de quadras">'+pencil+'</button></div>'+
   (q===null&&s!==null?'<small>Sugestão pelo mapa: '+s+'. Confere antes de salvar.</small>':"")+
   (editando?'<div class="des-config-form"><label>Quantidade de quadras<input type="number" min="1" max="40" inputmode="numeric" value="'+(q??s??"")+'" aria-label="Quantidade de quadras"></label><button type="button" class="ghost des-config-salvar">Salvar</button></div>':"")+
   '<small role="status" class="des-config-aviso">'+esc(aviso)+'</small>';
  raiz.querySelector(".des-config-editar").onclick=()=>{if(!ocupado){editando=!editando;render();}};
  const salvar=raiz.querySelector(".des-config-salvar");
  if(salvar)salvar.onclick=async()=>{
   if(ocupado||!atual())return;
   const n=Number(raiz.querySelector("input").value);
   if(!Number.isInteger(n)||n<1||n>40){render("Informe de 1 a 40 quadras.");return;}
   ocupado=true;salvar.disabled=true;
   try{
    const r=await fetch(url,{method:"PUT",cache:"no-store",headers:{"Content-Type":"application/json"},body:JSON.stringify({quantidade:n,anterior:dados.quantidade})});
    const d=await r.json();if(!atual())return;
    if(!r.ok)throw Error(d.erro||"Não foi possível salvar.");
    dados=d;editando=false;render("Quantidade salva. Será usada na Designação.");
   }catch(e){if(atual())render(e.message||"Não foi possível salvar.");}
   finally{ocupado=false;}
  };
 }
 fetch(url,{cache:"no-store"}).then(async r=>{const d=await r.json();if(!r.ok)throw Error(d.erro||"Quadras indisponíveis.");return d;}).then(d=>{if(!atual())return;dados=d;render();}).catch(()=>{if(atual())raiz.textContent="Não foi possível carregar a configuração de quadras.";});
}
window.anotarQuadrasConfig={abrir:abrirConfigQuadras};
window.designacaoPilotoAbrir=abrir;window.designacaoPilotoFechar=fechar;
})();
