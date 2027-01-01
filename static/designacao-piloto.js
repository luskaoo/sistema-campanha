/* Designação e presença: dados reais por congregação, validados pelo servidor. */
(() => {
"use strict";
const faixas=["Adulto","Jovem adulto","Adolescente","Criança"];
function menor(p){return ["Adolescente","Criança"].includes(p?.faixa);}
const aprovadoA2=p=>p?.vinculo==="sarandi";
const convidado=p=>p?.vinculo==="fora";
const vinculoDefinido=p=>["sarandi","publicador","fora"].includes(p?.vinculo);
function compativelA2(ps){const n=ps.filter(convidado).length;return ps.every(vinculoDefinido)&&(!n||ps.length>=2&&!ps.some(p=>p.vinculo==="publicador"));}
const rotuloA2=v=>({sarandi:"Voluntário (A2 Aprovada)",publicador:"Publicador (sem A2)",fora:"Convidado (Fora)"}[v]||"Não informado");
function casalConfirmado(ps){return ps.length===2&&ps.every(p=>p&&["Adulto","Jovem adulto"].includes(p.faixa))&&new Set(ps.map(p=>p.grupo)).size===2&&ps[0].conjuge===ps[1].id&&ps[1].conjuge===ps[0].id;}
function grupoSeguro(ids,pessoas){const ps=ids.map(id=>pessoas.find(p=>p.id===id));return compativelA2(ps)&&ps.every(p=>p&&["H","M"].includes(p.grupo)&&faixas.includes(p.faixa))&&(new Set(ps.map(p=>p.grupo)).size===1||casalConfirmado(ps))&&ps.filter(menor).length<=1&&ps.some(p=>!menor(p))&&(!ps.some(p=>p.faixa==="Criança")||ps.length===3&&ps.filter(p=>!menor(p)).length===2);}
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
  if(adultos.length){const par=locais.find(g=>g.ids.length===2);if(par)par.ids.push(adultos.shift());else locais.push({ids:[adultos.shift()],quadras:[]});}
  grupos.push(...locais);
 }
 if(!grupos.length)throw Error("Selecione os participantes.");
 return grupos;
}
// Categorias independentes de idade e grupo. Locais sem A2 trabalham
// com outros locais; convidados podem estar entre si ou com voluntários aprovados.
function duplasA2(pessoas,rng,cache,modoMistura=0){
 const grupos=[];
 for(const tipo of ["H","M"]){
  const ps=embaralhar(pessoas.filter(p=>p.grupo===tipo&&vinculoDefinido(p)),rng);
  const a=ps.filter(p=>!menor(p)&&aprovadoA2(p)),b=ps.filter(p=>!menor(p)&&p.vinculo==="publicador"),c=ps.filter(p=>!menor(p)&&convidado(p));
  const menores=ps.filter(menor).sort((x,y)=>Number(y.faixa==="Criança")-Number(x.faixa==="Criança")||x.vinculo.localeCompare(y.vinculo));
  // Reuse the count plan across shuffled names when minimizing repeated pairs.
  const key=tipo+":"+menores.map(m=>m.faixa+":"+m.vinculo).join("|");
  const memo=cache.get(key)||new Map();cache.set(key,memo);
  function resolver(i,x,y,z){
   const key=i+":"+x+":"+y+":"+z;if(memo.has(key))return memo.get(key);
   if(i===menores.length)return {n:x+y+z-Number(z===1&&x===0),mistura:Math.min(x,z)};
   const m=menores[i];let melhor={n:-1};
   for(const total of m.faixa==="Criança"?[2]:[1,2]){
    for(let ap=0;ap<=total;ap++)for(let local=0;local<=total-ap;local++){
     const guest=total-ap-local;
     if(ap>x||local>y||guest>z)continue;
     const nc=guest+Number(convidado(m)),nl=local+Number(m.vinculo==="publicador");
     if(nc&&nl)continue;
     const resto=resolver(i+1,x-ap,y-local,z-guest),n=total+1+resto.n;
     const mistura=resto.mistura+(nc&&(ap+Number(aprovadoA2(m)))?nc:0);
     if(n>melhor.n||n===melhor.n&&mistura>melhor.mistura)melhor={n,mistura,ap,local,guest};
    }
   }
   const pular=resolver(i+1,x,y,z);if(pular.n>melhor.n||pular.n===melhor.n&&pular.mistura>melhor.mistura)melhor={...pular,pular:true};
   memo.set(key,melhor);return melhor;
  }
  for(let i=0;i<menores.length;i++){
   const e=resolver(i,a.length,b.length,c.length);if(e.pular)continue;
   grupos.push({ids:[...a.splice(0,e.ap),...b.splice(0,e.local),...c.splice(0,e.guest),menores[i]].map(p=>p.id),quadras:[]});
  }
  // Prioritize a local approved volunteer with a guest. Try fewer mixed pairs only
  // when this avoids stranding another compatible participant.
  const max=Math.min(a.length,c.length),misturas=modoMistura===0?max:modoMistura===1?Math.max(0,max-1):modoMistura===2?0:Math.floor(rng()*(max+1));
  for(let i=0;i<misturas;i++)grupos.push({ids:[a.shift().id,c.shift().id],quadras:[]});
  while(c.length>=2)grupos.push({ids:c.splice(0,c.length===3?3:2).map(p=>p.id),quadras:[]});
  if(c.length){
   const p=c.shift(),par=grupos.find(g=>g.ids.length===2&&g.ids.every(id=>ps.some(q=>q.id===id))&&grupoSeguro([...g.ids,p.id],ps));
   if(par)par.ids.push(p.id);
  }
  const locais=embaralhar([...a,...b],rng);
  while(locais.length>=2)grupos.push({ids:locais.splice(0,locais.length===3?3:2).map(p=>p.id),quadras:[]});
  if(locais.length){const p=locais.shift(),par=grupos.find(g=>g.ids.length===2&&g.ids.every(id=>ps.some(q=>q.id===id))&&grupoSeguro([...g.ids,p.id],ps));if(par)par.ids.push(p.id);else grupos.push({ids:[p.id],quadras:[]});}
 }
 return grupos;
}
const HISTORICO=[];
const chavePar=(a,b)=>[a,b].sort((x,y)=>x-y).join(":");
function repeticoes(grupos,historico=HISTORICO){
 const anteriores=historico.flatMap(g=>g.flatMap((a,i)=>g.slice(i+1).map(b=>chavePar(a,b))));
 const atual=grupos.flatMap(g=>g.ids.flatMap((a,i)=>g.ids.slice(i+1).map(b=>chavePar(a,b))));
 return atual.reduce((total,p)=>total+anteriores.filter(x=>x===p).length,0);
}
function duplas(pessoas,rng=Math.random,historico=HISTORICO,parcial=false){
 const ps=pessoas.filter(p=>p.selecionado);
 if(!ps.length){if(parcial)return [];throw Error("Selecione os participantes.");}
 if(ps.some(p=>!["H","M"].includes(p.grupo)||!faixas.includes(p.faixa)))throw Error("Confirme o grupo e a faixa etária dos participantes.");
 const mista=ps.some(p=>convidado(p)||!vinculoDefinido(p));
 const cache=new Map();
 const casais=ps.filter(p=>Number.isInteger(p.conjuge)&&p.id<p.conjuge).map(p=>[p.id,p.conjuge]).filter(ids=>grupoSeguro(ids,ps)&&casalConfirmado(ids.map(id=>ps.find(p=>p.id===id))));
 // Compare safe matches with and without the confirmed couples; never sacrifice coverage of minors.
 const gerar=(modo=0,modoMistura=0)=>{
  if(!casais.length)return mista||parcial?duplasA2(ps,rng,cache,modoMistura):duplasBase(pessoas,rng);
  const escolhidos=casais.filter(()=>modo===1||modo===2&&rng()<.5),usados=new Set(escolhidos.flat());
  return [...escolhidos.map(ids=>({ids:[...ids],quadras:[]})),...duplasA2(ps.filter(p=>!usados.has(p.id)),rng,cache,modoMistura)];
 };
 const cont=g=>g.flatMap(x=>x.ids).length;
 const porId=new Map(ps.map(p=>[p.id,p]));
 // Coverage and avoiding isolated participants come first. Prefer fewer spouse pairs when
 // everyone can be accompanied; then maximize guest integration and spread mixed groups,
 // and use the partner history as the final tie-breaker.
 const avaliarNota=g=>{
  let misturados=0,gruposMistos=0;
  for(const grupo of g){
   const integrantes=grupo.ids.map(id=>porId.get(id)),n=integrantes.filter(convidado).length;
   if(n&&integrantes.some(aprovadoA2)){misturados+=n;gruposMistos++;}
  }
  return [cont(g),-g.filter(x=>x.ids.length===1).length,-g.filter(x=>casalConfirmado(x.ids.map(id=>porId.get(id)))).length,misturados,gruposMistos,-repeticoes(g,historico)];
 };
 let melhor=gerar(),nota=avaliarNota(melhor);
 const avaliar=g=>{const n=avaliarNota(g),i=n.findIndex((v,i)=>v!==nota[i]);if(i>=0&&n[i]>nota[i]){melhor=g;nota=n;}};
 if(mista){avaliar(gerar(0,1));avaliar(gerar(0,2));}
 if(casais.length){avaliar(gerar(1));if(mista){avaliar(gerar(1,1));avaliar(gerar(1,2));}}
 if(casais.length||mista)for(let i=0;i<32;i++)avaliar(gerar(casais.length?2:0,i%4));
 for(let i=0;i<250&&nota[5]<0;i++)avaliar(gerar(casais.length?2:0,mista?i%4:0));
 if(!parcial&&cont(melhor)!==ps.length)throw Error(mista?"Confere os vínculos e a companhia compatível: convidado não trabalha com publicador sem A2.":"Faltam adultos do mesmo grupo para acompanhar os menores.");
 return melhor;
}
const limiteQuadra=(limite,q)=>typeof limite==="function"?limite(q):limite;
function capacidade(config,chave){const [n,q]=String(chave).split(":");const c=config[n];return c?.limites?.[q]??c?.limite??0;}
function definirLimitePadrao(config,n,l){
 if(!Number.isInteger(l)||l<1||l>20)return false;
 const c=config[n];if(c){c.limite=l;delete c.limites;}return true;
}
// Preserva as duplas e as atribuições válidas; solta apenas atribuições automáticas acima do novo limite.
function ajustarAoLimite(grupos,quadras,limite){
 const usados={},disponiveis=new Set(quadras);
 return grupos.map(g=>{const qs=g.quadras.filter(q=>{
  if(!disponiveis.has(q))return false;
  if(g.excessos?.includes(q))return true;
  usados[q]=(usados[q]||0)+1;return usados[q]<=limiteQuadra(limite,q);
 });const novo={...g,quadras:qs};if(g.excessos)novo.excessos=g.excessos.filter(q=>qs.includes(q));return novo;});
}
function quadrasExcedidas(grupos,quadras,limite){
 return quadras.filter(q=>grupos.filter(g=>g.quadras.includes(q)&&!g.excessos?.includes(q)).length>limiteQuadra(limite,q));
}
function distribuir(grupos,quadras,limite,rng=Math.random,parcial=false){
 if(new Set(quadras).size!==quadras.length||quadras.some(q=>!Number.isInteger(limiteQuadra(limite,q))||limiteQuadra(limite,q)<1||limiteQuadra(limite,q)>20))throw Error("Confira as quadras e o limite.");
 const vagas=quadras.flatMap(q=>Array(limiteQuadra(limite,q)).fill(q));
 if(!parcial&&grupos.length>vagas.length)throw Error("Não há vagas para todas as duplas. Acrescente outro território.");
 return grupos.map((g,i)=>({...g,quadras:i<vagas.length?[vagas[i]]:[]}));
}
function distribuirPendentes(grupos,quadras,limite,rng=Math.random){
 // Complete cada quadra até o limite antes de avançar. Preserva as atribuições anteriores.
 const ordem=[...new Set(quadras)].sort((a,b)=>String(a).localeCompare(String(b),"pt-BR",{numeric:true}));
 const vagas=ordem.flatMap(q=>Array(Math.max(0,limiteQuadra(limite,q)-grupos.filter(g=>g.quadras.includes(q)).length)).fill(q));
 return grupos.map(g=>g.quadras.length?{...g,quadras:[...g.quadras]}:{...g,quadras:vagas.length?[vagas.shift()]:[]});
}
// A prévia ainda não enviada pode ser redistribuída explicitamente, sem refazer as duplas.
// Preserva as atribuições múltiplas e os excessos manuais válidos.
function recalcularQuadras(grupos,quadras,limite){
 const base=grupos.map(g=>g.quadras.length>1||g.excessos?.length?{...g,quadras:[...g.quadras]}:{...g,quadras:[]});
 return distribuirPendentes(ajustarAoLimite(base,quadras,limite),quadras,limite);
}
function proporPendentes(pessoas,grupos,presentes,config={},historico=[],comTerritorio=false,rng=Math.random){
 const ocupados=new Set(grupos.flatMap(g=>g.ids)),pendentes=pessoas.filter(p=>presentes.includes(p.id)&&!ocupados.has(p.id));
 const validos=pendentes.filter(p=>["H","M"].includes(p.grupo)&&faixas.includes(p.faixa));
 if(!validos.length)return {novos:[],restantes:pendentes};
 let novos=duplas(validos.map(p=>({...p,selecionado:true})),rng,historico,true);
 if(comTerritorio){
  const chaves=Object.entries(config).flatMap(([n,c])=>c.quadras.filter(q=>capacidade(config,n+":"+q)>0).map(q=>n+":"+q)),anteriores=grupos.filter(g=>g.quadras.length);
  novos=distribuirPendentes([...anteriores,...novos],chaves,q=>capacidade(config,q),rng).slice(anteriores.length);
 }
 const incluidos=new Set(novos.flatMap(g=>g.ids));
 return {novos,restantes:pendentes.filter(p=>!incluidos.has(p.id))};
}
function validar(grupos,pessoas,quadras,limite){
 if(!grupos.length)return "Gere as duplas antes de simular o envio.";
 const ids=grupos.flatMap(g=>g.ids),sel=pessoas.filter(p=>p.selecionado).map(p=>p.id);
 if(ids.length!==sel.length||new Set(ids).size!==ids.length||ids.some(id=>!sel.includes(id)))return "Confira a presença e a composição das duplas.";
 for(const g of grupos){
  if(g.ids.length<1||g.ids.length>3||!grupoSeguro(g.ids,pessoas))return "Há uma dupla ou trio inválido.";
  if(!g.quadras.length||new Set(g.quadras).size!==g.quadras.length||g.quadras.some(q=>!quadras.includes(q)))return "Escolha pelo menos uma quadra válida para cada dupla.";
 }
 for(const q of quadras)if(grupos.filter(g=>g.quadras.includes(q)).length>limiteQuadra(limite,q))return "Quadra "+q+" excede o limite de duplas.";
 return "";
}
function trocar(grupos,pessoas,gidx,oldId,newId){
 const primeiro=pessoas.find(p=>p.id===oldId),segundo=pessoas.find(p=>p.id===newId);
 const outro=grupos.findIndex(g=>g.ids.includes(newId));
 if(!primeiro||!segundo||outro<0||outro===gidx||!grupos[gidx]?.ids.includes(oldId))return false;
 const a=grupos[gidx].ids.map(id=>id===oldId?newId:id),b=grupos[outro].ids.map(id=>id===newId?oldId:id);if(!grupoSeguro(a,pessoas)||!grupoSeguro(b,pessoas))return false;grupos[gidx].ids=a;grupos[outro].ids=b;return true;
}
// A geometria existente representa as regioes dos cartoes, ainda sujeitas a revisao.
function quadrasGeograficas(t,cid){
 const g=t?.geometria;if(!g)return [];
 const polys=g.type==="Polygon"?[g.coordinates]:g.type==="MultiPolygon"?g.coordinates:[];
 // Somente os contornos reais: vias da malha não criam novas quadras.
 return polys.filter(poly=>{const r=poly[0],o=r[0];return Math.abs(r.slice(0,-1).reduce((a,p,i)=>a+(p[0]-o[0])*(r[i+1][1]-o[1])-(r[i+1][0]-o[0])*(p[1]-o[1]),0))/2>=1;});
}
function centroQuadra(poly){
 const r=poly[0],xs=r.map(p=>p[0]),ys=r.map(p=>p[1]),x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
 const mid=[(x0+x1)/2,(y0+y1)/2],pontos=[];
 for(let i=1;i<12;i++)for(let j=1;j<12;j++){const p=[x0+(x1-x0)*i/12,y0+(y1-y0)*j/12];if(porPonto(r,p)&&!poly.slice(1).some(r=>porPonto(r,p)))pontos.push(p);}
 const d=p=>(p[0]-mid[0])**2+(p[1]-mid[1])**2;return pontos.sort((a,b)=>d(a)-d(b))[0]||mid;
}
// Preserve original group indices so every action still addresses exactly that pair/trio.
function gruposPorTerritorio(config,grupos){
 const territorios=Object.keys(config).map(n=>({n,indices:grupos.map((g,i)=>({i,qs:g.quadras.filter(q=>q.split(":")[0]===n).map(q=>Number(q.split(":")[1]))})).filter(g=>g.qs.length).sort((a,b)=>Math.min(...a.qs)-Math.min(...b.qs)||a.i-b.i).map(g=>g.i)}));
 const incluidos=new Set(territorios.flatMap(t=>t.indices));
 return {territorios,sem:grupos.map((g,i)=>i).filter(i=>!incluidos.has(i))};
}

// Cobertura do piloto: evolução por quadra, independente das anotações.
const statusQuadra={concluida:"Concluída",parcial:"Parcial",pendente:"Não trabalhada"};
function quadrasEnviadasTeste(t){
 return [...new Set([...(t.quadras_enviadas||[]),...Object.values(t.recebidas||{}).flatMap(r=>r.quadras||[])])].sort((a,b)=>{const [tn,qn]=a.split(":").map(Number),[tm,qm]=b.split(":").map(Number);return tn-tm||qn-qm;});
}
function coberturaQuadras(cobertura,territorios,n){
 const total=Number(territorios[n])||0,estado=cobertura[n]?.quadras||{};
 return Array.from({length:total},(_,i)=>({q:i+1,status:estado[i+1]?.status||"pendente"}));
}
function fecharCoberturaTeste(cobertura,t,territorios,escolhas,quando){
 const enviadas=quadrasEnviadasTeste(t),keys=Object.keys(escolhas);
 if(keys.length!==enviadas.length||enviadas.some(k=>!Object.hasOwn(escolhas,k))||keys.some(k=>!enviadas.includes(k)||!Object.hasOwn(statusQuadra,escolhas[k])))throw Error("Confere cada quadra designada.");
 const novo=structuredClone(cobertura),ns=new Set(enviadas.map(k=>k.split(":")[0]));
 for(const n of ns){
  const total=Number(territorios[n]);if(!Number.isInteger(total)||total<1)throw Error("Configura a quantidade de quadras.");
  const anterior=novo[n]||{quadras:{},ultimaConclusao:null,ultimoTrabalho:null,turnos:[]};
  if(anterior.turnos.some(x=>x.id===t.id))throw Error("Esta saída já foi conferida.");
  const estavaCompleto=coberturaQuadras(novo,territorios,n).every(q=>q.status==="concluida");
  // Uma nova volta só começa se o dirigente realmente inicia um novo ciclo.
  if(estavaCompleto)anterior.quadras={};
  for(const k of enviadas.filter(k=>k.startsWith(n+":"))){
   const q=Number(k.split(":")[1]);if(q<1||q>total)throw Error("Quadra inválida.");
   if(anterior.quadras[q]?.status==="concluida")continue;
   // Uma quadra parcial de um turno anterior não volta a zero por não ter sido trabalhada hoje.
   if(escolhas[k]==="pendente"&&anterior.quadras[q]?.status==="parcial")continue;
   anterior.quadras[q]={status:escolhas[k],quando,saida:t.id};
  }
  const trabalhadas=enviadas.filter(k=>k.startsWith(n+":")&&escolhas[k]!=="pendente");
  if(trabalhadas.length)anterior.ultimoTrabalho=quando;
  anterior.turnos.push({id:t.id,inicio:t.inicio,quando,quadras:Object.fromEntries(enviadas.filter(k=>k.startsWith(n+":")).map(k=>[k,escolhas[k]]))});
  novo[n]=anterior;
  if(coberturaQuadras(novo,territorios,n).every(q=>q.status==="concluida"))anterior.ultimaConclusao=quando;
 }
 return novo;
}
function contextoRegistroTeste(quadras,escolhida,referencia){
 const permitidas=[...new Set(quadras||[])];
 const contexto=permitidas.includes(escolhida)?escolhida:permitidas.length===1?permitidas[0]:null;
 const ref=Number(referencia)||null;
 if(!contexto)return {territorio:ref,quadra:null,fonte:ref?"Endereço":"A confirmar",conferir:!ref};
 const [territorio,quadra]=contexto.split(":").map(Number);
 if(ref&&ref!==territorio)return {territorio:null,quadra:null,designado:territorio,quadraDesignada:quadra,referencia:ref,fonte:"Divergência",conferir:true};
 return {territorio,quadra,fonte:ref?"Designação + endereço":"Designação",conferir:false};
}
if(typeof module!=="undefined"&&module.exports){module.exports={modoInicialCampo,grupoSeguro,aprovadoA2,duplas,distribuir,distribuirPendentes,recalcularQuadras,validar,trocar,repeticoes,quadrasGeograficas,gruposPorTerritorio,capacidade,definirLimitePadrao,ajustarAoLimite,quadrasExcedidas,proporPendentes,quadrasEnviadasTeste,coberturaQuadras,fecharCoberturaTeste,contextoRegistroTeste};return;}
const $=id=>document.getElementById(id);
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pencil='<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m14 5 5 5M4 20l4-1 12-12-4-4L4 15z"/></svg>';
const pin='<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M20 10c0 6-8 11-8 11S4 16 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.6"/></svg>';
const svgLink='<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M10 13a3.5 3.5 0 0 0 5 0l4-4a3.5 3.5 0 0 0-5-5l-2 2m2 5a3.5 3.5 0 0 0-5 0l-4 4a3.5 3.5 0 0 0 5 5l2-2"/></svg>';
const svgQR='<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M3 3h6v6H3zm12 0h6v6h-6zM3 15h6v6H3zm12 0h2m4 0v6h-6v-2"/></svg>';
async function compartilharDesignacao(qr,i){
 const st=S,gp=st.grupos[i];if(st.simulacao){msg("Link e QR reais não são gerados na simulação.");return;}if(!gp?.quadras?.length){msg("Designa as quadras antes de compartilhar.");return}
 if(JSON.stringify(st.config)!==JSON.stringify(st.d.turno.config||{})||JSON.stringify(st.grupos)!==JSON.stringify(st.d.turno.grupos||{})){msg("Gera e salva a prévia antes de compartilhar.");return;}
 const chave=JSON.stringify([st.d.id,gp.ids,gp.quadras]),chaveGrupo=[...gp.ids].sort((a,b)=>a-b).join(":");const saved=st.links?.get(chave);let link=saved?.digest===st.d.turno.links?.[chaveGrupo]&&saved?.expira>Date.now()/1000?saved.link:null;
 try{
  if(!link){const v=await api("designacao/link",{id:st.d.id,rev:st.d.rev,usuarios:gp.ids});if(S!==st)return;st.d.rev=v.rev;link=location.origin+v.link;(st.d.turno.links??={})[chaveGrupo]=v.digest;st.d.turno.publicada_em??=Date.now()/1000;st.ui.editando=false;render();(st.links??=new Map()).set(chave,{link,digest:v.digest,expira:v.expira})}
 }catch(e){msg(e.message);return}
 const dlg=document.createElement("dialog");
 dlg.className="nc-modal";dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3>Link da dupla</h3><button type="button" class="modal-fechar-x" aria-label="Fechar">&times;</button></div><p class="nc-nota">Sem login. Mostra somente esta designação até '+esc(dataHora(st.links.get(chave).expira))+'. Compartilha apenas com a dupla.</p><input readonly aria-label="Link da designação" value="'+esc(link)+'"><div id="des-qr"></div><p class="nc-nota" role="status"></p><button type="button" class="nc-primario saida-largo">Copiar link</button>';
 document.body.append(dlg);dlg.querySelector(".modal-fechar-x").onclick=()=>dlg.close();
 dlg.querySelector(".nc-primario").onclick=async()=>{try{await navigator.clipboard.writeText(link);dlg.querySelector('[role=status]').textContent="Link copiado."}catch{dlg.querySelector("input").select()}};
 if(qr){const code=qrcode(0,"M");code.addData(link);code.make();const img=document.createElement("img");img.src=code.createDataURL(6,24);img.alt="QR Code da Designação";img.className="nc-qr";dlg.querySelector("#des-qr").append(img)}
 dlg.addEventListener("close",()=>dlg.remove(),{once:true});dlg.showModal();
}

const svgSend='<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" aria-hidden="true"><path d="M22 2 9.5 14.5M22 2l-8 20-4.5-7.5L2 10 22 2Z"/></svg>';
const svgPresenca='<svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="9" cy="5" r="2.6"/><path d="M3 15v-3a3 3 0 0 1 3-3h5l6-5V2M7 13v8m5-8v8"/></svg>';
const rotuloPresenca=()=>svgPresenca+'<span>Marcar presença</span>';
const arrow='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';
const nomeGrupo=(g,ps)=>g.ids.map(id=>ps.find(p=>p.id===id)?.nome||"Participante").join(" | ");
const dataHora=v=>new Date(v*1000).toLocaleString("pt-BR",{dateStyle:"short",timeStyle:"short"});
const op=(v,t,sel)=>'<option value="'+esc(v)+'" '+(String(v)===String(sel)?"selected":"")+'>'+esc(t)+'</option>';
const icon=(label,svg,attr="",disabled=false)=>'<button type="button" class="saida-icone nc-icone" title="'+esc(label)+'" aria-label="'+esc(label)+'" '+attr+(disabled?" disabled":"")+'>'+svg+'</button>';
const btn=(id,t,prim=false)=>'<button type="button" id="'+id+'" class="saida-largo '+(prim?"nc-primario":"ghost")+'">'+esc(t)+'</button>';
const statusSaida=d=>d.encerramento_manual?"Até o dirigente encerrar":"Até "+dataHora(d.expira);
async function api(tipo,j){
 const r=await fetch("/api/saidas/"+tipo,{method:j?"POST":"GET",credentials:"same-origin",cache:"no-store",headers:j?{"Content-Type":"application/json"}:{},body:j?JSON.stringify(j):undefined});
 const d=await r.json().catch(()=>({}));if(!r.ok)throw Object.assign(Error(d.erro||"Não foi possível acessar a saída."),{status:r.status});return d;
}
function preservar(el,redesenhar,selector,focus){
 const lista=el.querySelector(selector),top=lista?.scrollTop||0,area=$("anotar-area-rolagem"),at=area?.scrollTop||0,y=window.scrollY;
 redesenhar();if(focus)el.querySelector(focus)?.focus({preventScroll:true});const n=el.querySelector(selector);if(n)n.scrollTop=top;if(area)area.scrollTop=at;window.scrollTo(window.scrollX,y);
}
function nomesPresentes(d){const ids=new Set(d.turno?.presentes||[]);return (d.pessoas||[]).map(p=>({...p,selecionado:ids.has(p.id)}));}
function motivoSemGrupo(ps){
 const presentes=ps.filter(p=>p.selecionado);
 const prefixo="Nenhum grupo compatível. ";
 if(!presentes.length)return "Marca pelo menos uma pessoa.";
 if(presentes.some(p=>!vinculoDefinido(p)))return prefixo+"Confere o vínculo dos presentes em Usuários.";
 if(presentes.length===1&&convidado(presentes[0]))return prefixo+"O convidado precisa de outro convidado ou voluntário com A2 aprovada.";
 if(presentes.length===2){
  if(presentes.some(convidado)&&presentes.some(p=>p.vinculo==="publicador"))return prefixo+"Convidado não pode trabalhar com publicador sem A2 aprovada. Escolhe outro convidado ou voluntário com A2.";
  if(!presentes.some(menor)&&presentes[0].grupo!==presentes[1].grupo&&!casalConfirmado(presentes))return prefixo+"Há um homem e uma mulher sem vínculo de cônjuge. Se forem casados entre si, vincula os dois em Usuários > Classificação > Cônjuge; senão, marca outra companhia compatível.";
 }
 if(presentes.some(menor))return prefixo+"Cada criança precisa de dois adultos e cada adolescente de um, do mesmo grupo e com vínculo compatível.";
 return prefixo+"Confere o grupo e os vínculos. Convidados podem trabalhar entre si ou com voluntários A2, não com publicadores sem A2.";
}
function faltamClassificar(d,ids=d?.turno?.presentes||[]){
 const selecionados=new Set(ids);return (d?.pessoas||[]).filter(p=>selecionados.has(p.id)&&(!["H","M"].includes(p.grupo)||!faixas.includes(p.faixa)));
}
function avisoClassificacao(ler,ids,salvar){
 const pendentes=faltamClassificar(ler(),ids());if(!pendentes.length)return null;
 const box=document.createElement("section");box.className="saida-classificar-pendentes";
 const titulo=document.createElement("strong");titulo.textContent=pendentes.length===1?"1 presente sem classificação":pendentes.length+" presentes sem classificação";
 const lista=document.createElement("ul");for(const p of pendentes){const li=document.createElement("li");li.textContent=p.nome;lista.append(li);}
 const b=document.createElement("button");b.type="button";b.className="ghost saida-largo";b.textContent="Editar classificação";b.setAttribute("aria-haspopup","dialog");
 b.onclick=()=>modalClassificarPresentes(ler,ids,salvar);box.append(titulo,lista,b);return box;
}
function modalClassificarPresentes(ler,ids,salvar){
 const base=ler();if(!base)return;const pendentes=faltamClassificar(base,ids());if(!pendentes.length)return;
 const dlg=document.createElement("dialog");dlg.className="nc-modal saida-classificar-modal";
 dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3 id="saida-classificar-titulo">Classificar presentes</h3><button type="button" class="modal-fechar-x" aria-label="Fechar">×</button></div><p class="nc-nota">Confere o grupo e a faixa etária de cada pessoa. A presença e as listas já enviadas serão preservadas.</p><div class="saida-classificar-lista"></div><p role="status" class="nc-nota" data-classificar-status></p>';
 dlg.setAttribute("aria-labelledby","saida-classificar-titulo");
 const lista=dlg.querySelector(".saida-classificar-lista"),nota=dlg.querySelector("[data-classificar-status]"),x=dlg.querySelector(".modal-fechar-x");
 let ocupado=false;
 const atualizar=()=>{const falta=faltamClassificar(ler(),ids());nota.textContent=falta.length?falta.length+" presente(s) ainda sem classificação.":"Tudo certo! Fecha e continua a geração.";if(!falta.length)for(const row of lista.children)row.hidden=true;};
 for(const p of pendentes){
  const row=document.createElement("section");row.className="saida-classificar-item";row.dataset.classificarId=p.id;
  row.innerHTML='<strong>'+esc(p.nome)+'</strong><div class="saida-classificar-campos"><label>Grupo<select data-classificar-grupo>'+op("","Selecionar",p.grupo)+op("H","Homem",p.grupo)+op("M","Mulher",p.grupo)+'</select></label><label>Faixa etária<select data-classificar-faixa>'+op("","Selecionar",p.faixa)+faixas.map(f=>op(f,f,p.faixa)).join("")+'</select></label></div><p class="saida-erro-acao" role="alert" hidden></p><button type="button" class="nc-primario saida-largo">Salvar classificação</button>';
  const g=row.querySelector("[data-classificar-grupo]"),f=row.querySelector("[data-classificar-faixa]"),b=row.querySelector("button"),aviso=row.querySelector("[role=alert]");
  b.onclick=async()=>{
   if(ocupado)return;
   mostrarErroAcao(aviso,"",false);
   if(!["H","M"].includes(g.value)||!faixas.includes(f.value)){mostrarErroAcao(aviso,"Seleciona o grupo e a faixa etária.",false);return;}
   const agora=ler();
   if(!agora||agora.id!==base.id||!faltamClassificar(agora,ids()).some(q=>q.id===p.id)){mostrarErroAcao(aviso,"O cadastro ou a presença mudou. Fecha e abre novamente.",false);return;}
   ocupado=true;for(const bt of lista.querySelectorAll("button"))bt.disabled=true;x.disabled=true;
   try{await salvar({acao:"classificar",usuario:p.id,grupo:g.value,faixa:f.value});row.remove();atualizar();}
   catch(e){if(ler()?.id===base.id&&!faltamClassificar(ler(),ids()).some(q=>q.id===p.id)){row.remove();atualizar();nota.textContent="Cadastro atualizado em outra tela. "+nota.textContent;}else mostrarErroAcao(aviso,e.message||"Não foi possível salvar. Tenta novamente.",false);}
   finally{ocupado=false;for(const bt of lista.querySelectorAll("button"))bt.disabled=false;x.disabled=false;}
  };
  lista.append(row);
 }
 x.onclick=()=>{if(!ocupado)dlg.close();};dlg.addEventListener("cancel",e=>{if(ocupado)e.preventDefault();});dlg.addEventListener("close",()=>dlg.remove(),{once:true});
 document.body.append(dlg);atualizar();dlg.showModal();
}
function sugerir(d){const ps=nomesPresentes(d),faltam=faltamClassificar(d);if(faltam.length)throw Error("Classifica antes de sugerir duplas: "+faltam.map(p=>p.nome).join(", ")+".");const gs=duplas(ps,Math.random,d.historico||[],ps.some(p=>p.selecionado&&!aprovadoA2(p)));if(!gs.length)throw Error(motivoSemGrupo(ps));return gs;}
function modalRetirada(nome,tipo){
 return new Promise(resolve=>{
  const dlg=document.createElement("dialog");dlg.className="nc-modal saida-retirada";
  dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3>Confirmar retirada de presença?</h3><button type="button" class="modal-fechar-x" aria-label="Fechar">&times;</button></div><p class="nc-nota">'+esc(nome||"Tua presença")+' será retirada. '+(tipo==="nc"?"A lista continua com quem permanecer; se todos saírem, será encerrada. Conclui qualquer formulário e sincroniza as anotações antes de sair. Links anteriores podem precisar ser gerados novamente.":"O dirigente poderá reorganizar a dupla.")+'</p><label>Observação: onde parou?<textarea maxlength="500" rows="3" placeholder="Ex.: Rua X, nº 100, lado par"></textarea></label><button type="button" class="nc-primario saida-largo">Confirmar retirada</button>';
  let resultado=null;dlg.querySelector(".modal-fechar-x").onclick=()=>dlg.close();dlg.querySelector(".nc-primario").onclick=()=>{resultado=dlg.querySelector("textarea").value.trim();dlg.close()};
  dlg.addEventListener("close",()=>{dlg.remove();resolve(resultado)},{once:true});document.body.append(dlg);dlg.showModal();
 });
}
async function presencaComConfirmacao(tipo,d,id,presente,executar){
 const j={acao:"presenca",presente,...(id==null?{}:{usuario:id})};
 let fonte=d;
 if(presente){if(d.simulacao)fonte={ativa:false,em_trabalho:false,em_trabalho_ids:[]};else try{fonte=await api(tipo==="designacao"?"nc":"designacao")}catch{return false}}
 const trabalhando=id==null?fonte.em_trabalho:(fonte.em_trabalho_ids||[]).includes(id);
 const mudando=presente&&fonte.ativa&&(id==null?fonte.presente:(fonte.turno?.presentes||[]).includes(id));
 if(mudando){
  if(!trabalhando&&!await confirmarAnotar("Mudar de saída?","A presença na outra saída será retirada. Confirma somente se a pessoa realmente mudou de atividade.","Mudar de saída"))return false;
  j.confirmar_troca=true;j.saida_origem=fonte.id;
 }
 if(trabalhando&&(!presente||fonte.ativa)){
  const obs=await modalRetirada(id==null?null:fonte.pessoas?.find(p=>p.id===id)?.nome,presente?(tipo==="nc"?"designacao":"nc"):tipo);
  if(obs===null)return false;j.confirmar_saida=true;j.observacao=obs;
 }
 return await executar(j);
}
function registroSaida(d){
 const rs=d.turno?.saidas_registradas||[];
 if(!rs.length)return "";
 return '<details class="nc-card saida-registros"><summary><strong>Saídas antecipadas ('+rs.length+')</strong></summary>'+rs.map(r=>'<div class="saida-registro"><strong>'+esc(d.pessoas?.find(p=>p.id===r.id)?.nome||"Participante")+'</strong><small>'+esc(dataHora(r.quando))+(r.retornou?' &middot; Retornou '+esc(dataHora(r.retornou)):'')+'</small>'+(r.observacao?'<p>'+esc(r.observacao)+'</p>':'<p>Sem observação.</p>')+(r.quadras?.length?'<small>'+esc(r.quadras.map(q=>"T"+q.replace(":"," Q")).join(", "))+'</small>':'')+'</div>').join("")+'</details>';
}
function reciboSaida(d){
 const r=d.saida_registrada;
 return r?'<div class="nc-status"><strong>Saída registrada</strong><p>'+esc(dataHora(r.quando))+'</p>'+(r.observacao?'<p>'+esc(r.observacao)+'</p>':'')+'</div>':d.aguardando_revisao?'<p class="nc-status">O companheiro saiu. Aguarda uma nova orientação do dirigente.</p>':"";
}
function textoPresentes(n){return n+(n===1?" presente":" presentes");}
function cardAjudantes(ler,salvar){
 const d=ler();if(!d?.ativa||d.simulacao)return null;
 if(!d.pode_compartilhar&&!d.ajudante)return null;
 const box=document.createElement("div");box.className="saida-ajudantes";
 if(d.ajudante){const p=document.createElement("p");p.className="nc-nota";p.textContent="Ajudante nesta saída · Responsável: "+(d.responsavel||"Dirigente");box.append(p);return box;}
 const b=document.createElement("button");b.type="button";b.className="ghost saida-ajudantes-botao";b.dataset.ajudantes="";b.setAttribute("aria-haspopup","dialog");
 const count=d.turno?.ajudantes?.length||0;
 b.innerHTML='<span>Compartilhar gestão</span><small>'+count+(count===1?" ajudante":" ajudantes")+'</small>'+arrow;
 b.onclick=()=>{
  const base=ler();if(!base?.pode_compartilhar||!base.ativa)return;
  const escolhidos=new Set(base.turno?.ajudantes||[]),pessoas=(base.pessoas||[]).filter(p=>p.entra&&p.tipo!=="master"&&p.id!==base.turno.dirigente).sort((a,b)=>a.nome.localeCompare(b.nome,"pt-BR"));
  for(const id of escolhidos)if(!pessoas.some(p=>p.id===id))escolhidos.delete(id);
  const dlg=document.createElement("dialog");dlg.className="nc-modal saida-ajudantes-modal";dlg.setAttribute("aria-labelledby","saida-ajudantes-titulo");
  dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3 id="saida-ajudantes-titulo">Ajudantes da saída</h3><button type="button" class="modal-fechar-x" aria-label="Fechar">&times;</button></div><p class="nc-nota">Seleciona quem pode ajudar a organizar e distribuir nesta saída. O responsável, os ajudantes autorizados e o Master podem encerrar a saída. Somente o responsável e o Master podem compartilhar a gestão. A autorização termina com a saída.</p><input type="search" placeholder="Buscar por nome" aria-label="Buscar ajudante"><p class="saida-ajudantes-total" role="status"></p><div class="saida-ajudantes-lista"></div><p class="saida-erro-acao" role="alert" hidden></p><button type="button" class="nc-primario saida-largo">Salvar ajudantes</button>';
  const busca=dlg.querySelector("input"),lista=dlg.querySelector(".saida-ajudantes-lista"),total=dlg.querySelector(".saida-ajudantes-total"),erro=dlg.querySelector("[role=alert]"),bt=dlg.querySelector(".nc-primario"),x=dlg.querySelector(".modal-fechar-x");let enviando=false;
  const atualizarTotal=()=>{total.textContent=escolhidos.size+(escolhidos.size===1?" ajudante selecionado":" ajudantes selecionados");};
  const desenhar=()=>{lista.replaceChildren();for(const p of pessoas.filter(p=>normalizarBusca(p.nome).includes(normalizarBusca(busca.value)))){
    const label=document.createElement("label"),cb=document.createElement("input"),nome=document.createElement("span");cb.type="checkbox";cb.checked=escolhidos.has(p.id);cb.dataset.ajudanteId=p.id;nome.textContent=p.nome;cb.onchange=()=>{if(cb.checked)escolhidos.add(p.id);else escolhidos.delete(p.id);atualizarTotal();};label.append(cb,nome);lista.append(label);}
    if(!lista.children.length){const p=document.createElement("p");p.className="nc-nota";p.textContent="Nenhum participante encontrado.";lista.append(p);}atualizarTotal();
  };
  busca.oninput=desenhar;desenhar();
  bt.onclick=async()=>{if(enviando)return;const atuais=ler();if(!atuais?.pode_compartilhar||atuais.id!==base.id||JSON.stringify(atuais.turno?.ajudantes||[])!==JSON.stringify(base.turno?.ajudantes||[])){mostrarErroAcao(erro,"A autorização mudou. Fecha e abre novamente.",false);return;}
   enviando=true;bt.disabled=x.disabled=true;try{if(await salvar({acao:"ajudantes",usuarios:[...escolhidos],anterior:base.turno?.ajudantes||[]}))dlg.close();else mostrarErroAcao(erro,"Não foi possível salvar. Atualiza antes de tentar novamente.",false);}catch(e){mostrarErroAcao(erro,e.message,false);}finally{enviando=false;bt.disabled=x.disabled=false;}
  };
  x.onclick=()=>dlg.close();dlg.addEventListener("cancel",e=>{if(enviando)e.preventDefault();});dlg.addEventListener("close",()=>dlg.remove(),{once:true});document.body.append(dlg);dlg.showModal();
 };
 box.append(b);return box;
}
function botaoCardPresentes(ler,detalhe=()=>""){
 const b=document.createElement("button");b.type="button";b.className="saida-card-presentes";b.dataset.cardPresentes="";b.setAttribute("aria-haspopup","dialog");
 const listaAtual=()=>{const d=ler();if(!d)return [];const porId=new Map((d.pessoas||[]).map(p=>[p.id,p.nome]));return [...new Set(d.turno?.presentes||[])].map(id=>porId.get(id)||"Participante").sort((a,b)=>a.localeCompare(b,"pt-BR"));};
 const rotulo=document.createElement("span"),nota=document.createElement("small"),seta=document.createElement("span");
 rotulo.className="saida-card-presentes-contagem";nota.className="saida-card-presentes-nota";seta.className="saida-card-presentes-seta";seta.innerHTML=arrow;b.append(rotulo,nota,seta);
 b.atualizar=()=>{const n=listaAtual().length,extra=detalhe();rotulo.textContent=textoPresentes(n);nota.textContent=extra||"";nota.hidden=!extra;b.setAttribute("aria-label","Ver lista de presentes: "+textoPresentes(n));};
 b.onclick=()=>{
  const nomes=listaAtual(),dlg=document.createElement("dialog");dlg.className="nc-modal saida-presentes-modal";dlg.setAttribute("aria-labelledby","saida-presentes-modal-titulo");
  dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3 id="saida-presentes-modal-titulo">Presentes</h3><button type="button" class="modal-fechar-x" aria-label="Fechar">&times;</button></div>';
  const total=document.createElement("p");total.className="saida-presentes-total";total.textContent=textoPresentes(nomes.length);dlg.append(total);
  if(nomes.length){const ul=document.createElement("ul");ul.className="saida-presentes-nomes";for(const nome of nomes){const li=document.createElement("li");li.textContent=nome;ul.append(li);}dlg.append(ul);}
  else{const vazio=document.createElement("p");vazio.className="nc-nota";vazio.textContent="Nenhuma pessoa marcou presença.";dlg.append(vazio);}
  dlg.querySelector(".modal-fechar-x").onclick=()=>dlg.close();dlg.addEventListener("close",()=>{dlg.remove();if(b.isConnected)b.focus({preventScroll:true});else document.querySelector('.page:not([hidden]) [data-card-presentes]')?.focus({preventScroll:true});},{once:true});
  document.body.append(dlg);dlg.showModal();
 };
 b.atualizar();return b;
}
function rotuloListaPresenca(n,aberto){
 return '<span class="nc-contagem-lista">'+textoPresentes(n)+'</span><span>'+(aberto?"Recolher lista":"Mostrar lista")+'</span>'+arrow;
}
function botaoListaPresenca(n,aberto,fn){
 const b=document.createElement("button");b.type="button";b.className="saida-presenca-toggle";b.dataset.presToggle="";
 atualizarBotaoListaPresenca(b,n,aberto);b.onclick=fn;return b;
}
function atualizarBotaoListaPresenca(b,n,aberto){
 b.setAttribute("aria-expanded",String(aberto));b.setAttribute("aria-label",aberto?"Recolher lista de usuários":"Mostrar lista de usuários");b.innerHTML=rotuloListaPresenca(n,aberto);
}
function botaoTurno(b,ativa,encerrar,fn,desabilitado=false){
 // Repeated read-only refreshes must not change a stable control or its opacity.
 const rotulo=ativa?encerrar:"Iniciar";
 if(b.hidden)b.hidden=false;
 if(b.disabled!==desabilitado)b.disabled=desabilitado;
 if(b.textContent!==rotulo)b.textContent=rotulo;
 if(b.classList.contains("saida-turno-ativa")!==!!ativa)b.classList.toggle("saida-turno-ativa",!!ativa);
 b.onclick=fn;
}
function presencaFechadaHTML(d){const fim=d?.ultimo_encerramento;return '<div class="nc-card saida-presenca-fechada"><h3>Presença fechada</h3><p class="nc-nota">Toca em Iniciar para abrir a presença aos publicadores. A saída fica aberta até encerrares.</p>'+(fim?'<p class="nc-nota saida-ultimo-encerramento">Última saída encerrada por <strong>'+esc(fim.nome)+'</strong> · '+esc(dataHora(fim.quando))+'</p>':"")+'</div>';}
function montarPresenca(raiz,tipo,ler,executar,ui){
 const d=ler(),ps=nomesPresentes(d),aberto=ui.aberto??false,n=ps.filter(p=>p.selecionado).length;
 const lista=ps.filter(p=>p.selecionado||!ui.filtroPresenca||ui.filtroPresenca(p)).filter(p=>ui.piloto?normalizarBusca(p.nome).includes(normalizarBusca(ui.busca||"")):(p.selecionado||p.nome.toLocaleLowerCase("pt-BR").includes((ui.busca||"").toLocaleLowerCase("pt-BR"))));
 raiz.innerHTML='<button type="button" class="saida-presenca-toggle" data-pres-toggle></button>'+
 (aberto?'<div class="saida-presenca-corpo"><input type="search" placeholder="Buscar por nome" aria-label="Buscar por nome" data-pres-busca value="'+esc(ui.busca||"")+'"><div class="nc-lista-presentes saida-lista-presentes">'+lista.map(p=>'<div class="saida-pessoa"><label><input type="checkbox" data-pres-id="'+p.id+'" '+(p.selecionado?"checked":ui.bloqueadoPresenca?.(p)?"disabled":"")+'><span>'+esc(p.nome)+'<small>'+esc(p.tipo)+' · '+esc(rotuloA2(p.vinculo))+' · '+(p.grupo==="H"?"Homem":p.grupo==="M"?"Mulher":"Classificar")+' · '+esc(p.faixa||"Faixa não informada")+(!p.entra?" · Convite pendente":"")+'</small></span></label>'+icon("Classificar "+p.nome,pencil,'data-pres-editar="'+p.id+'"')+'</div>'+
 (ui.editar===p.id?'<div class="saida-inset"><label>Grupo<select data-pres-grupo>'+op("","Selecionar",p.grupo)+op("H","Homem",p.grupo)+op("M","Mulher",p.grupo)+'</select></label><label>Faixa etária<select data-pres-faixa>'+op("","Selecionar",p.faixa)+faixas.map(f=>op(f,f,p.faixa)).join("")+'</select></label><button class="nc-primario" type="button" data-pres-classificar="'+p.id+'">Salvar classificação</button></div>':"")).join("")+'</div><button type="button" class="ghost saida-largo" data-pres-novo>+ Novo participante</button>'+
 (ui.novo?'<div class="saida-inset"><label>Nome<input data-pres-nome maxlength="80"></label><label>Vínculo<select data-pres-vinculo>'+op("publicador","Publicador (sem A2)","publicador")+(ui.piloto||(typeof eu!=="undefined"&&eu?.tipo==="master")?op("sarandi","Voluntário (A2 Aprovada)","publicador"):"")+op("fora","Convidado (Fora)","publicador")+'</select></label><button type="button" class="nc-primario" data-pres-cadastrar>Cadastrar convite pendente</button></div>':"")+'</div>':"");
 const redraw=()=>montarPresenca(raiz,tipo,ler,executar,ui);
 const alternar=raiz.querySelector("[data-pres-toggle]");atualizarBotaoListaPresenca(alternar,n,aberto);if(ui.compacto){alternar.setAttribute("aria-label",aberto?"Recolher presença":"Editar presença");alternar.innerHTML='<span>'+(aberto?"Recolher presença":"Editar presença")+'</span>'+arrow;alternar.classList.add("saida-presenca-compacta");}alternar.onclick=()=>{ui.aberto=!aberto;redraw();raiz.querySelector("[data-pres-toggle]")?.focus({preventScroll:true});};
 if(!aberto)return;
 const buscar=raiz.querySelector("[data-pres-busca]");
 if(ui.calendarioPresenca)buscar.after(ui.calendarioPresenca);buscar.oninput=()=>{ui.busca=buscar.value;const pos=buscar.selectionStart;redraw();const b=raiz.querySelector("[data-pres-busca]");b.focus({preventScroll:true});b.setSelectionRange(pos,pos)};
 raiz.querySelectorAll("[data-pres-id]").forEach(t=>t.onchange=async()=>{const id=Number(t.dataset.presId),top=raiz.querySelector(".saida-lista-presentes").scrollTop,area=$("anotar-area-rolagem"),at=area?.scrollTop||0,y=window.scrollY;const valor=t.checked;t.disabled=true;ui.fila=Promise.resolve(ui.fila).then(()=>presencaComConfirmacao(tipo,ler(),id,valor,executar));const ok=await ui.fila;if(!ok&&t.isConnected){t.checked=!valor;t.disabled=false;}const nova=raiz.id?$(raiz.id):raiz,l=nova?.querySelector(".saida-lista-presentes");if(l)l.scrollTop=top;if(area)area.scrollTop=at;window.scrollTo(window.scrollX,y);});
 raiz.querySelectorAll("[data-pres-editar]").forEach(t=>t.onclick=()=>{ui.editar=ui.editar===Number(t.dataset.presEditar)?null:Number(t.dataset.presEditar);preservar(raiz,redraw,".saida-lista-presentes")});
 raiz.querySelectorAll("[data-pres-classificar]").forEach(t=>t.onclick=async()=>{const ok=await executar({acao:"classificar",usuario:Number(t.dataset.presClassificar),grupo:raiz.querySelector("[data-pres-grupo]").value,faixa:raiz.querySelector("[data-pres-faixa]").value});if(ok){ui.editar=null;redraw()}});
 raiz.querySelector("[data-pres-novo]").hidden=!!d.ajudante;raiz.querySelector("[data-pres-novo]").onclick=()=>{if(!d.ajudante){ui.novo=!ui.novo;redraw()}};
 if(ui.novo)raiz.querySelector("[data-pres-cadastrar]").onclick=async()=>{const ok=await executar({acao:"novo",nome:raiz.querySelector("[data-pres-nome]").value,vinculo:raiz.querySelector("[data-pres-vinculo]").value});if(ok){ui.novo=false;redraw()}};
}
function previaDuplas(raiz,d,grupos,ui,alterar,prefix){
 const candidatos=(i,a)=>d.turno.presentes.filter(b=>b!==a&&!grupos[i].ids.includes(b)).map(b=>({b,j:grupos.findIndex(g=>g.ids.includes(b))}));
 const compor=(i,a,b)=>{if(!d.turno.presentes.includes(a)||!d.turno.presentes.includes(b)||!grupos[i].ids.includes(a)||grupos[i].ids.includes(b))return null;const gs=structuredClone(grupos),j=gs.findIndex(g=>g.ids.includes(b));gs[i].ids=gs[i].ids.map(id=>id===a?b:id);gs[i].manual=true;if(j>=0){gs[j].ids=gs[j].ids.map(id=>id===b?a:id);gs[j].manual=true;}return {gs,j};};
 const ps=d.pessoas||[];
 raiz.innerHTML=grupos.length?grupos.map((g,i)=>ui.somente!=null&&ui.somente!==i?"":'<article class="nc-card nc-card-gestao saida-previa-grupo"><div class="nc-top saida-previa-topo"><h4>'+esc(nomeGrupo(g,ps))+'</h4><span class="nc-contagem-lista">'+(g.ids.length===1?"Individual":g.ids.length===3?"Trio":"Dupla")+'</span>'+(ui.somente==null?icon("Editar dupla",pencil,'data-par-editar="'+i+'"'):"")+'</div>'+
 (ui.edicao===i?'<div class="saida-inset"><label>'+(g.ids.length===2?"Manter na dupla":"Quem sai deste grupo?")+'<select data-par-antigo>'+g.ids.map(id=>op(id,ps.find(p=>p.id===id)?.nome,"")).join("")+'</select></label><label>Quem entra nesta dupla?<select data-par-novo></select></label><p class="nc-nota" data-par-aviso role="status"></p><button type="button" class="ghost" data-par-trocar="'+i+'">Trocar os dois</button></div>':"")+
 '</article>').join(""):'<p class="nc-nota">Marca os presentes e sugere as duplas.</p>';
 raiz.querySelectorAll("[data-par-editar]").forEach(b=>b.onclick=()=>{ui.edicao=ui.edicao===Number(b.dataset.parEditar)?null:Number(b.dataset.parEditar);previaDuplas(raiz,d,grupos,ui,alterar,prefix)});
 const antigo=raiz.querySelector("[data-par-antigo]"),novo=raiz.querySelector("[data-par-novo]"),aviso=raiz.querySelector("[data-par-aviso]"),troca=raiz.querySelector("[data-par-trocar]");
 if(prefix==="des"&&S?.ui?.buscaDupla)filtrarDesignacoes();
 if(antigo&&novo&&troca){
  const i=Number(troca.dataset.parTrocar);
  const sai=()=>grupos[i].ids.length===2?grupos[i].ids.find(id=>id!==Number(antigo.value)):Number(antigo.value);
  const nome=id=>ps.find(p=>p.id===id)?.nome||"Participante";
  function opcoes(){const cs=candidatos(i,sai());novo.innerHTML=op("","Selecionar","")+cs.map(({b,j})=>op(b,nome(b)+(j<0?" · Sem grupo":" · Grupo "+(j+1)),"")).join("");troca.disabled=true;aviso.textContent=cs.length?"Edição manual pelo dirigente. Escolhe quem entra no lugar de "+nome(sai())+".":"Não há outro presente disponível."; }
  function resultado(){const b=Number(novo.value),x=novo.value?compor(i,sai(),b):null;if(!x)return null;return { ...x,nomes:[nomeGrupo(x.gs[i],ps),x.j>=0?nomeGrupo(x.gs[x.j],ps):nome(sai())+" fica sem grupo"]};}
  antigo.onchange=opcoes;novo.onchange=()=>{const r=resultado();troca.disabled=!r;aviso.textContent=r?"Os grupos ficarão assim: "+r.nomes.join(" · "):"Escolhe quem entra na dupla.";};opcoes();
  troca.onclick=async()=>{const a=sai(),b=Number(novo.value),r=resultado();if(!r)return;
   const outro=grupos.find(g=>g.ids.includes(b)),publicadas=prefix==="des"&&[...grupos[i].ids,...(outro?.ids||[])].some(id=>d.turno.recebidas?.[id]);
   const texto="Edição manual sob responsabilidade do dirigente. Os grupos ficarão assim: "+r.nomes.join(" · ")+(prefix==="nc-salvas"?". Os endereços e resultados ficam nas respectivas listas. Pede aos envolvidos que concluam qualquer formulário aberto e sincronizem todas as anotações no celular original. Se alguém estiver sem internet, aguarda. Links e QR Codes anteriores serão invalidados.":prefix==="nc"?". Os endereços da prévia serão recalculados.":" As demais duplas e quadras serão mantidas.")+(publicadas?" As designações alteradas deverão ser reenviadas.":"");
   if(!await confirmarAnotar("Confirmar troca?",texto,"Trocar"))return;
   troca.disabled=true;ui.edicao=null;await alterar(r.gs,null,{participante:a,com:b,grupo_a:grupos[i].ids,grupo_b:outro?.ids||[],manual:true,confirmar_publicadas:!!publicadas});if(troca.isConnected)troca.disabled=false;
  };
 }
}
function incluirPendentesLocal(d,grupos,ids,aplicar){
 const usados=new Set(grupos.flatMap(g=>g.ids)),pend=(d.pessoas||[]).filter(p=>ids.includes(p.id)&&!usados.has(p.id));
 if(!pend.length)return;
 const dlg=document.createElement("dialog");dlg.className="nc-modal des-pend-modal";
 dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3>Incluir presentes sem dupla</h3><button type="button" class="modal-fechar-x" aria-label="Fechar">×</button></div><p class="nc-nota">Escolhe quem chegou e o grupo compatível. As listas já enviadas serão mantidas.</p><div class="des-pend-list">'+pend.map(p=>'<label><input type="checkbox" data-pend-local="'+p.id+'"><span>'+esc(p.nome)+'</span></label>').join("")+'</div><label>Incluir em<select data-pend-destino></select></label><p class="nc-nota" role="status" data-pend-nota></p><button type="button" class="nc-primario saida-largo" data-pend-salvar>Confirmar inclusão</button>';
 const destino=dlg.querySelector("[data-pend-destino]"),nota=dlg.querySelector("[data-pend-nota]"),salvar=dlg.querySelector("[data-pend-salvar]");
 const escolhidos=()=>[...dlg.querySelectorAll("[data-pend-local]:checked")].map(x=>Number(x.dataset.pendLocal));
 const opcoes=()=>{const sel=escolhidos(),antes=destino.value,validos=sel.length?grupos.map((g,i)=>({g,i})).filter(({g})=>g.ids.length+sel.length<=3&&grupoSeguro([...g.ids,...sel],d.pessoas)):[];destino.innerHTML=validos.map(({g,i})=>op(i,nomeGrupo(g,d.pessoas),antes)).join("")+(sel.length&&sel.length<=3&&grupoSeguro(sel,d.pessoas)?op("novo","Novo grupo",antes):"");if(!destino.options.length)destino.innerHTML=op("","Nenhum grupo compatível","");atualizar();};
 function atualizar(){const sel=escolhidos(),g=destino.value!==""&&destino.value!=="novo"?grupos[Number(destino.value)]:null;const todos=[...(g?.ids||[]),...sel];salvar.disabled=!(sel.length&&destino.value!==""&&todos.length<=3&&grupoSeguro(todos,d.pessoas));nota.textContent=salvar.disabled?"Seleciona participantes e um grupo compatível.":"Grupo: "+nomeGrupo({ids:todos},d.pessoas);}
 dlg.querySelectorAll("[data-pend-local]").forEach(c=>c.onchange=opcoes);destino.onchange=atualizar;
 salvar.onclick=async()=>{if(salvar.disabled)return;const gs=structuredClone(grupos),sel=escolhidos();if(destino.value==="novo")gs.push({ids:sel,quadras:[]});else gs[Number(destino.value)].ids.push(...sel);salvar.disabled=true;try{await aplicar(gs);dlg.close();}catch(e){nota.textContent=e.message;salvar.disabled=false;}};
 dlg.querySelector(".modal-fechar-x").onclick=()=>dlg.close();dlg.addEventListener("close",()=>dlg.remove(),{once:true});document.body.append(dlg);opcoes();dlg.showModal();
}
let S=null,seq=0,timer=null;
function porPonto(r,p){let inside=false;for(let i=0,j=r.length-1;i<r.length;j=i++){const [x,y]=r[i],[a,b]=r[j];if((y>p[1])!==(b>p[1])&&p[0]<(a-x)*(p[1]-y)/(b-y)+x)inside=!inside;}return inside;}
function pathGeo(g){return g.map(r=>r.map((p,i)=>(i?"L":"M")+Number(p[0])+" "+(-Number(p[1]))).join(" ")+" Z").join(" ");}
function rotaTerritorio(n){
 const r=S.mapa?.territorios?.find(x=>Number(x.numero)===Number(n))?.rota;
 return Array.isArray(r)&&r.length===2&&r.every(Number.isFinite)?'<a class="saida-icone nc-rota-gestao" target="_blank" rel="noopener noreferrer" href="https://www.google.com/maps/dir/?api=1&amp;destination='+r.join("%2C")+'" aria-label="Google Maps: território '+Number(n)+'" title="Google Maps">'+pin+'</a>':"";
}
let seqMascaraMapa=0;
function mapaBloco(n,qs,q,config=null){
 const t=S.mapa?.territorios?.find(x=>Number(x.numero)===n),link=rotaTerritorio(n);
 let corpo=S.publico?'<img class="des-mapa-foto" alt="Cartão do território" data-mapa-publico="'+n+'">':'<img class="des-mapa-foto" alt="Cartão do território" src="/api/territorios/'+Number(S.cid)+'/'+n+'">';
 if(t?.bbox?.length===4&&t.geometria){
  const [x0,y0,x1,y1]=t.bbox,w=x1-x0,h=y1-y0,pad=Math.max(w,h)*.08,tam=Math.max(w,h)*.042,polys=t.quadras_geo?.map(g=>g.type==="Polygon"?[g.coordinates]:g.coordinates)||quadrasGeograficas(t,S.cid).map(poly=>[poly]),manual=Array.isArray(t.quadras_marcas)&&t.quadras_marcas.length===q&&t.quadras_marcas.every(p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite)),ok=polys.length===q||manual,auto=ok&&!manual;
  const areas=polys.map((poly,i)=>'<path class="des-quadra-area" data-quadra="'+(i+1)+'" '+(auto&&config?'data-des-capacidade="'+n+':'+(i+1)+'" role="button" tabindex="0" aria-label="Território '+n+', quadra '+(i+1)+', '+ocupacaoQuadra(n+":"+(i+1),{[n]:config})+'"':'')+' d="'+poly.map(pathGeo).join(" ")+'" fill="'+(auto&&qs.includes(i+1)?"#ff8a00":"#e2e4e5")+'" fill-opacity=".75" stroke="#8b8985" stroke-width="'+tam/13+'" fill-rule="evenodd"/>').join("");
  const pontos=manual?t.quadras_marcas:auto?polys.map(poly=>centroQuadra(poly.reduce((a,b)=>b[0].length>a[0].length?b:a))):[];
  const rotulos=pontos.map((p,i)=>{return '<g'+(manual?' data-quadra-marca="'+(i+1)+'"':'')+(config?(manual?' class="des-quadra-area" data-des-capacidade="'+n+':'+(i+1)+'" role="button" tabindex="0" aria-label="Território '+n+', quadra '+(i+1)+', '+ocupacaoQuadra(n+":"+(i+1),{[n]:config})+'"':' pointer-events="none"'):'')+'><circle cx="'+p[0]+'" cy="'+(-p[1])+'" r="'+tam+'" fill="'+(qs.includes(i+1)?"#ff8a00":"#f9f9f9")+'" stroke="#8b8985" stroke-width="'+tam/13+'"/><text x="'+p[0]+'" y="'+(-p[1]+tam*.31)+'" font-size="'+tam*.9+'" text-anchor="middle">'+(i+1)+'</text>'+(config&&qs.includes(i+1)?'<text data-des-limite-rotulo="'+n+':'+(i+1)+'" x="'+p[0]+'" y="'+(-p[1]+tam*1.65)+'" font-size="'+tam*.72+'" font-weight="700" text-anchor="middle" fill="#39230f" stroke="#fff" stroke-width="'+tam*.12+'" paint-order="stroke">'+ocupacaoQuadra(n+":"+(i+1),{[n]:config})+'</text>':"")+'</g>'}).join("");
  const ruas=Object.values(S.mapa.ruas||{}).flat().filter(l=>Math.max(l[0],l[2])>=x0-pad&&Math.min(l[0],l[2])<=x1+pad&&Math.max(l[1],l[3])>=y0-pad&&Math.min(l[1],l[3])<=y1+pad);
   // Rótulos da malha real; evita sobrepor os números das quadras e mantém as linhas internas ocultas.
   const nomes=[],ocupados=[],centros=pontos;
   const fonte=Math.max(w,h)*.034;
   for(const [nome,ls] of Object.entries(S.mapa.ruas||{})){
    const candidatos=ls.map(l=>({l,p:[(l[0]+l[2])/2,(l[1]+l[3])/2],len:Math.hypot(l[2]-l[0],l[3]-l[1])})).filter(({p})=>p[0]>x0-pad+fonte*.5&&p[0]<x1+pad-fonte*.5&&p[1]>y0-pad+fonte*.5&&p[1]<y1+pad-fonte*.5&&!polys.some(poly=>poly.some(r=>porPonto(r[0],p)&&!r.slice(1).some(h=>porPonto(h,p)))));
    candidatos.sort((a,b)=>b.len-a.len);
    if(candidatos.length)nomes.push({nome,candidatos,peso:candidatos.reduce((a,b)=>a+b.len,0)});
   }
   const rotulosRuas=nomes.sort((a,b)=>b.peso-a.peso).map(({nome,candidatos})=>{
    for(const {l,p} of candidatos){
     let ang=Math.atan2(l[1]-l[3],l[2]-l[0]);if(ang>Math.PI/2)ang-=Math.PI;if(ang<-Math.PI/2)ang+=Math.PI;
     const largura=Math.min(Math.max(w,h)*.85,Math.max(fonte*2,nome.length*fonte*.54)),altura=fonte*1.3,wx=Math.abs(Math.cos(ang))*largura+Math.abs(Math.sin(ang))*altura,hy=Math.abs(Math.sin(ang))*largura+Math.abs(Math.cos(ang))*altura;
     if(p[0]-wx/2<x0-pad||p[0]+wx/2>x1+pad||p[1]-hy/2<y0-pad||p[1]+hy/2>y1+pad||centros.some(c=>Math.abs(c[0]-p[0])<wx/2+tam&&Math.abs(c[1]-p[1])<hy/2+tam)||ocupados.some(c=>Math.abs(c.x-p[0])<(c.w+wx)/2&&Math.abs(c.y-p[1])<(c.h+hy)/2))continue;
     ocupados.push({x:p[0],y:p[1],w:wx,h:hy});
     return '<text class="des-rua-nome" pointer-events="none" x="'+p[0]+'" y="'+(-p[1])+'" transform="rotate('+(ang*180/Math.PI)+' '+p[0]+' '+(-p[1])+')" dominant-baseline="central" font-size="'+fonte+'" font-weight="600" text-anchor="middle" fill="#344854" stroke="#f5f2e9" stroke-width="'+fonte*.23+'" stroke-linejoin="round" paint-order="stroke">'+esc(nome)+'</text>';
    }return "";
   }).join("");
   const mid="des-ruas-exteriores-"+(++seqMascaraMapa),mask='<defs><mask id="'+mid+'" maskUnits="userSpaceOnUse" maskContentUnits="userSpaceOnUse" x="'+(x0-pad)+'" y="'+(-y1-pad)+'" width="'+(w+2*pad)+'" height="'+(h+2*pad)+'"><rect x="'+(x0-pad)+'" y="'+(-y1-pad)+'" width="'+(w+2*pad)+'" height="'+(h+2*pad)+'" fill="white"/>'+polys.map(poly=>'<path d="'+poly.map(pathGeo).join(" ")+'" fill="black" fill-rule="evenodd"/>').join("")+'</mask></defs>';
  const nota=manual?"Numeração definida pelo Master.":ok?"Limites sugeridos; confere no mapa original.":Number.isInteger(q)&&q>0?""+q+" quadras cadastradas, "+polys.length+" áreas delimitadas no mapa. O mapa fica sem números até corrigir a demarcação. Toca nos cards Q1, Q2 etc. para consultar as quadras.":"Falta cadastrar e demarcar as quadras; rota abre o território.";
  corpo='<svg class="des-mapa-svg" role="'+(config&&ok?'group':'img')+'" aria-label="'+(config&&ok?'Mapa interativo, selecionar quadras e definir capacidade':'Mapa com limites sugeridos')+'" viewBox="'+[x0-pad,-y1-pad,w+2*pad,h+2*pad].join(" ")+'">'+mask+'<rect x="'+(x0-pad)+'" y="'+(-y1-pad)+'" width="'+(w+2*pad)+'" height="'+(h+2*pad)+'" fill="#f5f2e9"/>'+areas+'<g class="des-ruas-exteriores" pointer-events="none" mask="url(#'+mid+')">'+ruas.map(l=>'<line x1="'+l[0]+'" y1="'+(-l[1])+'" x2="'+l[2]+'" y2="'+(-l[3])+'" stroke="#b9bab3" stroke-width="'+tam/7+'"/>').join("")+'</g>'+rotulosRuas+rotulos+'</svg><p class="nc-nota">'+nota+'</p>'+(!ok&&!S.publico?'<details><summary>Ver cartão original</summary><img class="des-mapa-foto" alt="Cartão original do território" src="/api/territorios/'+Number(S.cid)+'/'+n+'" loading="lazy"></details>':"");
 }
 if(S.publico&&t?.geometria)corpo+='<details><summary>Ver cartão original</summary><img class="des-mapa-foto" alt="Cartão do território" data-mapa-publico="'+n+'"></details>';
 return '<div class="des-map-head"><strong>Território '+String(n).padStart(2,"0")+'</strong>'+link+'</div>'+corpo;
}
function companhiasHTML(g){
 const cs=g.companhias_quadra||[];if(!cs.length||g.revisar)return "";
 return '<div class="des-companhias"><p class="nc-nota"><strong>Na mesma quadra</strong></p>'+cs.map(c=>'<p class="nc-nota">'+esc(c.nomes.join(" | "))+(g.quadras.length>1?' <small>('+esc(c.quadras.map(q=>"T"+q.replace(":"," Q")).join(", "))+')</small>':"")+'</p>').join("")+'</div>';
}
function companhiasSim(t,rr,pessoas){
 if(!rr||rr.revisar||!rr.quadras.length)return [];
 const grupos=new Map();
 for(const r of Object.values(t.recebidas)){const qs=r.quadras.filter(q=>rr.quadras.includes(q));if(r.revisar||!qs.length||r.ids.some(id=>rr.ids.includes(id)||!t.presentes.includes(id)))continue;
  const k=[...r.ids].sort((a,b)=>a-b).join(":"),g=grupos.get(k)||{nomes:r.ids.map(id=>pessoas.find(p=>p.id===id)?.nome||"Participante"),quadras:[]};g.quadras=[...new Set([...g.quadras,...qs])];grupos.set(k,g);
 }return [...grupos.values()];
}
function atribuidas(g){return g.quadras.reduce((o,x)=>{const [n,q]=x.split(":").map(Number);(o[n]??=[]).push(q);return o},{});}
function abrirMapaGeral(g){
 const asign=atribuidas(g),mapa=S.mapa;
 if(!mapa?.bbox?.length||!mapa.territorios?.length){msg("O mapa geral ainda não está disponível nesta congregação.");return;}
 const dlg=document.createElement("dialog");dlg.className="nc-modal saida-mapa-geral";
 dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3>Mapa geral da designação</h3><button type="button" class="modal-fechar-x" aria-label="Fechar">×</button></div><div class="saida-mapa-area"></div>';
 document.body.append(dlg);const area=dlg.querySelector(".saida-mapa-area");
 const ampliar=n=>{const qs=asign[n];if(!qs)return;area.innerHTML='<button type="button" class="ghost saida-largo" data-mapa-voltar>Mapa geral</button><p class="nc-nota">Quadras designadas: '+qs.join(", ")+'</p><div data-des-consulta-territorio="'+n+'">'+mapaBloco(Number(n),qs,g.quantidades?.[n]||S.quantidades?.[n])+'</div>';ligarConsultaQuadras(area,g);area.querySelector("[data-mapa-voltar]").onclick=geral};
 function geral(){
  const [x0,y0,x1,y1]=mapa.bbox,w=x1-x0,h=y1-y0,pad=Math.max(w,h)*.035;
  const areas=mapa.territorios.filter(t=>t.geometria).map(t=>{
   const n=Number(t.numero),sel=!!asign[n],polys=t.geometria.type==="Polygon"?[t.geometria.coordinates]:t.geometria.coordinates;
   const path=polys.map(poly=>pathGeo(poly)).join(" ");
   return '<path data-territorio-geral="'+n+'" '+(sel?'tabindex="0" role="button" aria-label="Ampliar território '+n+'"':'')+' d="'+path+'" fill="'+(sel?"#ff8a00":"#dedfe1")+'" stroke="'+(sel?"#aa5d0b":"#a9abad")+'" stroke-width="'+Math.max(w,h)/500+'" fill-rule="evenodd"/>';
  }).join("");
  const rotulos=mapa.territorios.filter(t=>asign[t.numero]&&t.bbox).map(t=>{const [a,b,c,d]=t.bbox;return '<text x="'+((a+c)/2)+'" y="'+(-(b+d)/2)+'" text-anchor="middle" font-size="'+Math.max(w,h)/36+'" font-weight="700" fill="#402000" pointer-events="none">'+Number(t.numero)+'</text>'}).join("");
  area.innerHTML='<p class="nc-nota">Em laranja, os territórios da tua designação. Toca para ampliar.</p><svg class="saida-mapa-svg" role="img" aria-label="Mapa geral com territórios designados em destaque" viewBox="'+[x0-pad,-y1-pad,w+2*pad,h+2*pad].join(" ")+'"><rect x="'+(x0-pad)+'" y="'+(-y1-pad)+'" width="'+(w+2*pad)+'" height="'+(h+2*pad)+'" fill="#f4f4f4"/>'+areas+rotulos+'</svg>'+Object.keys(asign).map(n=>'<div class="des-map-head"><button type="button" class="ghost saida-largo" data-ampliar-territorio="'+n+'">Ampliar território '+n+'</button>'+rotaTerritorio(n)+'</div>').join("");
  area.querySelectorAll("[data-ampliar-territorio]").forEach(b=>b.onclick=()=>ampliar(b.dataset.ampliarTerritorio));
  area.querySelectorAll("[data-territorio-geral][role=button]").forEach(el=>{el.onclick=()=>ampliar(el.dataset.territorioGeral);el.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();ampliar(el.dataset.territorioGeral)}}});
 }
 dlg.querySelector(".modal-fechar-x").onclick=()=>dlg.close();dlg.addEventListener("close",()=>dlg.remove(),{once:true});geral();dlg.showModal();
}
function avisoAcao(id,texto=""){
 const p=document.createElement("p");p.id=id;p.className="saida-erro-acao";p.setAttribute("role","alert");p.setAttribute("aria-atomic","true");
 mostrarErroAcao(p,texto,false);return p;
}
function mostrarErroAcao(p,texto,rolar=true){
 if(!p)return;
 p.textContent=texto||"";p.hidden=!texto;
 if(texto&&rolar&&p.isConnected)p.scrollIntoView({block:"center",behavior:"instant"});
}
function msg(t,alvo=null){
 if(alvo==="des-gerar-erro"&&S){
  S.ui.erroGeracao=t||"";const aviso=$(alvo);
  if($("des-msg"))$("des-msg").textContent="";
  if(aviso)mostrarErroAcao(aviso,t);
  return;
 }
 if($("des-msg"))$("des-msg").textContent=t||"";
 if(alvo&&$(alvo)){$(alvo).textContent=t||"";if(t)$(alvo).scrollIntoView({block:"nearest",behavior:"instant"});}
}
function pendenciaDuplas(d,grupos){
 const presentes=new Set(d.turno?.presentes||[]),ids=grupos.flatMap(g=>g.ids),faltam=[...presentes].filter(i=>!ids.includes(i)).length;
 if(!presentes.size)return "Marca os presentes primeiro.";
 if(!grupos.length)return designacaoPublicada(d.turno)?"Usa Sugerir duplas dos pendentes.":"Toca em Sugerir duplas.";
 if(faltam||ids.length!==presentes.size||new Set(ids).size!==ids.length||ids.some(i=>!presentes.has(i)))return (faltam?faltam+" presente(s) sem dupla. ":"As presenças mudaram. ")+(designacaoPublicada(d.turno)?"Usa Sugerir duplas dos pendentes ou inclui manualmente.":"Confere as pendências para incluir ou ajustar sem refazer as duplas.");
 return "";
}
function pendenciaEnvio(d,grupos,config,somente=false){
 const ids=grupos.flatMap(g=>g.ids);
 if(!ids.length)return "Sugere as duplas primeiro.";
 if(new Set(ids).size!==ids.length||ids.some(i=>!d.turno?.presentes.includes(i))||grupos.some(g=>!g.manual&&!grupoSeguro(g.ids,d.pessoas)))return "Confere as presenças e os grupos antes de enviar.";
 if(somente?JSON.stringify(grupos.map(g=>g.ids))!==JSON.stringify(d.turno.grupos.map(g=>g.ids)):(JSON.stringify(grupos)!==JSON.stringify(d.turno.grupos)||JSON.stringify(config)!==JSON.stringify(d.turno.config||{})))return somente?"Gera e salva a prévia antes de enviar.":"Toca em Atualizar distribuição para salvar os limites antes de enviar.";
 return "";
}
function parRecebido(t,g,id){const r=t.recebidas?.[id];return !!r&&!r.revisar&&JSON.stringify(r.ids)===JSON.stringify(g.ids);}
function recebidaAtual(t,g,id){
 const r=t.recebidas?.[id];return parRecebido(t,g,id)&&JSON.stringify([...r.quadras].sort())===JSON.stringify([...g.quadras].sort());
}
function sincronizarDesignacao(s,d,preservarConfig){
 const anterior=s.d,base=anterior?.turno?.config||{},atual=d.turno?.config||{};
 const manter=preservarConfig&&d.ativa&&anterior?.id===d.id&&JSON.stringify(base)===JSON.stringify(atual)&&JSON.stringify(s.config)!==JSON.stringify(base);
 s.d=d;
 if(d.ajudante&&!s.novoFluxo){s.novoFluxo=true;$("designacao")?.classList.add("des-piloto-novo");}
 if(!d.gerencia)s.aba="minha";
 if(designacaoPublicada(d.turno)&&!designacaoPublicada(anterior?.turno)){s.ui.aberto=false;s.ui.etapa=4;}
 if(s.novoFluxo&&(!anterior||anterior.id!==d.id)){s.ui.erroGeracao="";s.ui.etapa=designacaoPublicada(d.turno)?4:d.turno?.grupos?.length?3:1;s.ui.modo=modoInicialCampo(d.turno,atual);s.ui.aberto=!designacaoPublicada(d.turno);}
 if(!manter)s.config=JSON.parse(JSON.stringify(atual));
 s.grupos=JSON.parse(JSON.stringify(d.turno?.grupos||[]));
 if(manter)s.grupos=s.grupos.map(g=>({...g,quadras:g.quadras.filter(q=>s.config[q.split(":")[0]]?.quadras.includes(Number(q.split(":")[1])))}));
}
async function atualizar(j=null,esperado=S){
 const s=S;if(!s||s!==esperado)return false;
 if(j&&acoesEdicao.includes(j.acao)){if(emConsulta(s)){msg("Toca em Alterar designação antes de editar.");return false;}if(s.ui.editando)j={...j,confirmar_edicao:true};}
 const pedir=dados=>s.simulacao?Promise.resolve(simularAcao(s,dados)):api("designacao",dados);
 if(s.ocupado)return false;s.ocupado=true;
 try{let d=await pedir(j?{...j,id:s.d?.id,rev:s.d?.rev}:null);if(S!==s)return false;if(!j&&!s.suprimirRetomar&&d.pode_retomar&&!d.recebida){try{d=await pedir({acao:"retomar",id:d.id,rev:d.rev})}catch{}if(S!==s)return false} s.suprimirRetomar=false;if(j?.acao==="reiniciar"){if(s.piloto||s.novoFluxo){s.ui.etapa=1;s.ui.modo="territorio";s.ui.aberto=true;}s.limite=2;s.territorio="";s.ui.verSemQuadra=false;}if(["enviar","reiniciar","encerrar"].includes(j?.acao)){s.ui.editando=false;s.ui.edicao=null;}sincronizarDesignacao(s,d,!j||["presenca","classificar","classificar_lote","novo","prazo","trocar_dupla","enviar","incluir_pendentes","sugerir_pendentes"].includes(j.acao));render();if(j)msg(s.simulacao?(j.acao==="enviar"?"Envio simulado. Nada foi enviado.":"Teste atualizado. Nada foi salvo."):["iniciar","encerrar"].includes(j.acao)?"":"Atualizado.");return true;}
 catch(e){if(S===s){if(e.status===409){try{const d=await pedir(null);if(S!==s)return false;sincronizarDesignacao(s,d,true);render();}catch{}}
 const alvo=j?.acao==="enviar"?"des-envio-aviso":j?.acao==="previa"?(s.acaoPrevia||"des-quadras-aviso"):j?.acao==="ajustar_quadra"?"des-envio-aviso":j?.acao==="trocar_dupla"?"des-sortear-aviso":null;
 const texto=e.status===409&&j?.acao==="previa"&&alvo!=="des-gerar-erro"?"A saída mudou enquanto preparavas a prévia. Confere os presentes e tenta novamente.":e.message;
 msg(texto,alvo);}return false;}
 finally{s.ocupado=false;}
}
function selecionarTerritorios(){
 const s=S;if(emConsulta(s)){msg("Toca em Alterar designação antes de editar.");return;}const mapa=s.d.territorios||{}, escolhidos=new Set(Object.keys(s.config)),dlg=document.createElement("dialog");
 dlg.className="nc-modal nc-territorio-modal";
 dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3>Selecionar territórios</h3><button type="button" class="modal-fechar-x" aria-label="Fechar">×</button></div><div class="nc-territorio-box"><p class="nc-nota">Marca um ou mais territórios. Se ainda não tiver quadras cadastradas, toca para configurar.</p><div class="nc-territorio-grade" role="group" aria-label="Territórios disponíveis"></div><div data-des-config-quadras></div><p class="nc-nota" role="status" data-des-territorios-resumo></p></div><div class="nc-acoes"><button class="nc-primario" type="button" data-des-aplicar>Aplicar</button></div>';
 const grade=dlg.querySelector(".nc-territorio-grade"), editar=dlg.querySelector("[data-des-config-quadras]");
 function desenhar(){
  grade.innerHTML=Object.keys(mapa).sort((a,b)=>Number(a)-Number(b)).map(n=>'<button type="button" data-des-selecionar="'+n+'" aria-pressed="'+escolhidos.has(n)+'" aria-label="Território '+n+(mapa[n]?' ('+mapa[n]+' quadras)':' (configurar quadras)')+'"><strong>'+n+'</strong><small>'+(mapa[n]?mapa[n]+' Q':'Config.')+'</small></button>').join("");
  dlg.querySelector("[data-des-territorios-resumo]").textContent=escolhidos.size+" selecionado(s)";
  grade.querySelectorAll("[data-des-selecionar]").forEach(b=>b.onclick=()=>{
   if(S!==s||!dlg.open)return;
   const n=b.dataset.desSelecionar;
   if(mapa[n]){escolhidos.has(n)?escolhidos.delete(n):escolhidos.add(n);editar.replaceChildren();desenhar();return;}
   editar.innerHTML='<details><summary>Ver mapa original T'+n+'</summary><img alt="Mapa do território '+n+'" style="width:100%;max-height:300px;object-fit:contain" src="/api/territorios/'+Number(s.cid)+'/'+Number(n)+'"></details><div id="des-territorio-quadras"></div>';
   const aplicar=q=>{if(S!==s||!dlg.open)return;mapa[n]=q;s.d.territorios[n]=q;s.quantidades={...s.quantidades,[n]:q};if(s.simulacao)s.simData.territorios[n]=q;escolhidos.add(n);editar.replaceChildren();desenhar();};
   if(s.simulacao){
    const area=editar.querySelector("#des-territorio-quadras");area.innerHTML='<p class="nc-nota">Quantidade temporária, somente neste teste.</p><label>Quantidade de quadras<input type="number" min="1" max="40" aria-label="Quantidade de quadras"></label><button type="button" class="ghost saida-largo">Aplicar no teste</button>';
    area.querySelector("button").onclick=()=>{const q=Number(area.querySelector("input").value);if(Number.isInteger(q)&&q>=1&&q<=40)aplicar(q);else area.querySelector("p").textContent="Informe de 1 a 40 quadras, somente no teste.";};
   }else abrirConfigQuadras("des-territorio-quadras",{tipo:s.tipo},s.cid,Number(n),aplicar);
  });
 }
 dlg.querySelector(".modal-fechar-x").onclick=()=>dlg.close();
 dlg.querySelector("[data-des-aplicar]").onclick=()=>{
  if(S!==s||!s.d.ativa||emConsulta(s)){dlg.close();return;}
  const novo={};
  for(const n of escolhidos){const q=s.d.territorios[n]||mapa[n];if(q){const pendentes=s.piloto&&s.simData.cobertura?.[n]?coberturaQuadras(s.simData.cobertura,s.d.territorios,n).filter(x=>x.status!=="concluida").map(x=>x.q):[];novo[n]=s.config[n]||{limite:s.limite||2,quadras:pendentes.length?pendentes:Array.from({length:q},(_,i)=>i+1)};}}
  s.config=novo;s.ui.verSemQuadra=false;
  if(!novo[s.territorio])s.territorio=Object.keys(novo)[0]||"";
  s.grupos=s.grupos.map(g=>({...g,quadras:g.quadras.filter(q=>chaves().includes(q))}));
  dlg.close();preservar($("des-conteudo"),render,".saida-lista-presentes");
 };
 dlg.addEventListener("close",()=>dlg.remove(),{once:true});document.body.append(dlg);desenhar();dlg.showModal();
}
function chaves(){return Object.entries(S.config).flatMap(([n,c])=>c.quadras.map(k=>n+":"+k))}
function cap(q){return capacidade(S.config,q)}
function ocupacaoQuadra(q,config=S.config){const l=capacidade(config,q),n=S.grupos.filter(g=>g.quadras.includes(q)).length;return n+"/"+l+" "+(l===1?"dupla":"duplas");}
function textoLimiteTerritorio(k,c){return "T"+k+" · "+c.quadras.length+" Q · "+c.limite+" padrão · "+c.quadras.reduce((s,q)=>s+cap(k+":"+q),0)+" vagas";}
function textoResumoTerritorio(k,c,grupos){return "T"+k+" · "+c.quadras.length+" quadras selecionadas · "+c.quadras.reduce((s,q)=>s+cap(k+":"+q),0)+" vagas · "+grupos.filter(g=>g.quadras.some(q=>q.startsWith(k+":"))).length+" grupos atribuídos";}
function resumoVagas(grupos){return "Vagas: "+chaves().reduce((s,k)=>s+cap(k),0)+" · Duplas: "+grupos.length+" · Sem quadras: "+grupos.filter(g=>!g.quadras.length).length;}
function atualizarLimitesVisuais(n){
 const s=S,c=s.config[n],grupos=s.grupos;
 if(c){
  const foco=document.querySelector('[data-des-foco="'+n+'"]'),mapa=document.querySelector('[data-des-mapa="'+n+'"]');
  if(foco){foco.textContent="T"+n+" · "+c.quadras.length+"Q";foco.title=textoLimiteTerritorio(n,c);}
  if(mapa){
   const resumo=mapa.querySelector("[data-des-resumo-territorio]");if(resumo)resumo.textContent=textoResumoTerritorio(n,c,grupos);
   mapa.querySelectorAll("button[data-des-capacidade]").forEach(b=>{b.innerHTML=ocupacaoQuadra(b.dataset.desCapacidade)+" "+pencil;});
   mapa.querySelectorAll("path[data-des-capacidade],g[data-des-capacidade]").forEach(b=>{const q=b.dataset.desCapacidade.split(":")[1];b.setAttribute("aria-label","Território "+n+", quadra "+q+", "+ocupacaoQuadra(b.dataset.desCapacidade));});
   mapa.querySelectorAll("[data-des-limite-rotulo]").forEach(b=>{b.textContent=ocupacaoQuadra(b.dataset.desLimiteRotulo);});
  }
 }
 if($("des-vagas-resumo"))$("des-vagas-resumo").textContent=resumoVagas(grupos);
 const aviso=pendenciaDuplas(s.d,grupos);
 if($("des-quadras-aviso"))$("des-quadras-aviso").textContent=aviso||avisoQuadras(grupos,grupos.filter(g=>!g.quadras.length).length,s.d.turno);
 const pendente=pendenciaEnvio(s.d,grupos,s.config);if(pendente&&$("des-envio-aviso"))$("des-envio-aviso").textContent=pendente;
}
function estadoPrevia(s,ocupado){
 s.gerandoPrevia=ocupado;const b=$("des-distribuir");if(b){b.disabled=ocupado||emConsulta(s);b.textContent=ocupado?"Atualizando distribuição…":s.novoFluxo||s.piloto?"Atualizar distribuição":"Gerar prévia das quadras";b.setAttribute("aria-busy",String(ocupado));}
}
function designacaoPublicada(t){return !!(t&&(t.publicada_em||Object.keys(t.recebidas||{}).length||Object.keys(t.links||{}).length));}
function emConsulta(s){return designacaoPublicada(s.d.turno)&&!s.ui.editando;}
const acoesEdicao=["previa","trocar_dupla","ajustar_quadra","prazo","encerrar_grupo"];
function gruposNaQuadra(s,chave){
 const grupos=s.grupos.filter(g=>g.quadras.includes(chave)),t=s.d.turno;
 const linhas=grupos.map(g=>{
  const enviados=g.ids.filter(id=>recebidaAtual(t,g,id)).length;
  const status=enviados===g.ids.length?"Enviada":enviados?"Envio parcial":"Pendente de envio";
  return '<div class="des-cap-grupo"><span>'+esc(nomeGrupo(g,s.d.pessoas))+'</span><small class="'+(enviados===g.ids.length?'des-cap-enviada':'')+'">'+status+'</small></div>';
 });
 return linhas.length?'<section class="des-cap-grupos" aria-label="Grupos nesta quadra"><strong>Grupos nesta quadra ('+grupos.length+')</strong><div class="des-cap-lista">'+linhas.join("")+'</div></section>':"";
}
function editarCapacidadeQuadra(chave){
 const s=S,[n,v]=chave.split(":"),q=Number(v),c=s.config[n];if(!c||!Number.isInteger(q)||q<1||q>s.d.territorios[n])return;
 if(emConsulta(s)){
  const dlg=document.createElement("dialog");dlg.className="nc-modal des-capacidade-modal des-quadra-consulta";dlg.setAttribute("aria-labelledby","des-consulta-titulo");
  dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3 id="des-consulta-titulo">Território '+Number(n)+' · Quadra '+q+'</h3><button type="button" class="modal-fechar-x" aria-label="Fechar">&times;</button></div>'+(gruposNaQuadra(s,chave)||'<p class="nc-nota">Nenhum grupo atribuído.</p>')+'<p class="nc-nota">Limite: '+cap(chave)+' duplas. Para editar, usa Alterar designação.</p>';
  dlg.querySelector(".modal-fechar-x").onclick=()=>dlg.close();dlg.addEventListener("close",()=>dlg.remove(),{once:true});document.body.append(dlg);dlg.showModal();return;
 }
 const dlg=document.createElement("dialog");dlg.className="nc-modal nc-territorio-modal des-capacidade-modal";dlg.setAttribute("aria-labelledby","des-capacidade-titulo");
 dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3 id="des-capacidade-titulo">Território '+Number(n)+' · Quadra '+q+'</h3><button type="button" class="modal-fechar-x" aria-label="Fechar" autofocus><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true" focusable="false"><path d="m6 6 12 12M18 6 6 18"/></svg></button></div><div class="nc-territorio-box">'+gruposNaQuadra(s,chave)+'<label class="des-cap-numero"><span>Limite de pares</span><input type="number" min="0" max="20" step="1" inputmode="numeric" id="des-capacidade-valor" value="'+cap(chave)+'"></label><label class="des-cap-usar"><input type="checkbox" id="des-capacidade-usar"><span>Usar esta quadra na saída</span></label><div class="des-cap-padrao"><div class="nc-nota">'+(!s.grupos.some(g=>g.quadras.includes(chave))?'Nenhum grupo atribuído<br>':'')+'Limite padrão: '+c.limite+'</div><button type="button" id="des-capacidade-padrao">Usar padrão</button></div><p class="nc-nota" role="status" id="des-capacidade-aviso"></p></div><div class="nc-acoes"><button type="button" class="nc-primario" id="des-capacidade-aplicar">Aplicar</button></div>';
 const valor=dlg.querySelector("#des-capacidade-valor"),usar=dlg.querySelector("#des-capacidade-usar");let usarPadrao=!Object.prototype.hasOwnProperty.call(c.limites||{},String(q));usar.checked=c.quadras.includes(q);
 dlg.querySelector(".modal-fechar-x").onclick=()=>dlg.close();
 valor.oninput=()=>{usarPadrao=false;if(valor.value!==""&&Number(valor.value)===0)usar.checked=false;dlg.querySelector("#des-capacidade-aviso").textContent="";};
 usar.onchange=()=>{if(usar.checked&&valor.value!==""&&Number(valor.value)===0){valor.value=c.limite;usarPadrao=true;}};
 dlg.querySelector("#des-capacidade-padrao").onclick=()=>{valor.value=c.limite;usarPadrao=true;dlg.querySelector("#des-capacidade-aviso").textContent="";};
 dlg.querySelector("#des-capacidade-aplicar").onclick=()=>{
  if(S!==s||s.config[n]!==c||emConsulta(s)){dlg.close();return;}
  const l=Number(valor.value);if(valor.value.trim()===""||!Number.isInteger(l)||l<0||l>20){dlg.querySelector("#des-capacidade-aviso").textContent="Informe um limite entre 0 e 20.";return;}
  if(usarPadrao){if(c.limites){delete c.limites[String(q)];if(!Object.keys(c.limites).length)delete c.limites;}}
  else (c.limites??={})[String(q)]=l;
  c.quadras=(usar.checked&&l>0?[...new Set([...c.quadras,q])]:c.quadras.filter(v=>v!==q)).sort((a,b)=>a-b);
  s.territorio=n;s.grupos=s.grupos.map(g=>({...g,quadras:g.quadras.filter(v=>chaves().includes(v))}));
  dlg.close();preservar($("des-conteudo"),render,".saida-lista-presentes");
  if(s.grupos.length&&JSON.stringify(s.config)!==JSON.stringify(s.d.turno.config||{})&&(s.ui.etapa===3||designacaoPublicada(s.d.turno)))msg("Limite alterado. Toca em Atualizar distribuição antes de enviar.","des-quadras-aviso");
 };
 dlg.addEventListener("close",()=>dlg.remove(),{once:true});document.body.append(dlg);dlg.showModal();
}
function avisoQuadras(grupos,faltam,t){
 if(!chaves().length)return "Nenhuma quadra selecionada. Podes enviar somente a dupla.";
 const excedidas=quadrasExcedidas(grupos,chaves(),cap);
 if(excedidas.length)return "Acima do limite: "+excedidas.map(q=>"T"+q.replace(":"," Q")).join(", ")+". Gera uma nova prévia para redistribuir somente as atribuições excedentes.";
 const livres=chaves().reduce((s,k)=>s+Math.max(0,cap(k)-grupos.filter(g=>g.quadras.includes(k)).length),0);
 if(faltam){if(livres>=faltam)return "Há vagas suficientes. Toca em Gerar prévia das quadras para completar as duplas.";
  if(livres)return "Há "+livres+" vagas livres para "+faltam+" duplas. Gera a prévia e complementa as "+(faltam-livres)+" restantes.";
  return "Faltam vagas para "+faltam+" dupla(s). Acrescenta outro território ou faz um ajuste manual.";
 }
 return JSON.stringify(S.config)!==JSON.stringify(t.config||{})?"A seleção mudou. Toca em Atualizar distribuição antes de enviar.":"Todas as duplas têm quadra.";
}
function salvarPrevia(grupos,alvo="des-quadras-aviso"){S.acaoPrevia=alvo;return atualizar({acao:"previa",grupos,config:S.config,preservar_duplas:alvo==="des-quadras-aviso",pendentes_a2:grupos.flatMap(g=>g.ids).length<S.d.turno.presentes.length});}
function pendentesDesignacao(d,grupos){const ids=new Set(grupos.flatMap(g=>g.ids));return (d.pessoas||[]).filter(p=>d.turno.presentes.includes(p.id)&&!ids.has(p.id));}
function modoTerritorio(t,cfg){return t.modo_designacao==="territorio"||(!t.modo_designacao&&Object.keys(cfg||{}).length>0);}
// Fresh outings start with territory; saved or already generated pairs retain their mode.
function modoInicialCampo(t,cfg){if(!t||(!t.modo_designacao&&!t.grupos?.length&&!Object.keys(cfg||{}).length))return "territorio";return modoTerritorio(t,cfg)?"territorio":"pares";}
function idsParaEnviar(t,grupos,somente=false){return grupos.flatMap(g=>g.ids.filter(id=>!(somente?parRecebido(t,g,id):recebidaAtual(t,g,id))));}
const normalizarBusca=v=>String(v||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLocaleLowerCase("pt-BR").trim();
function filtrarDesignacoes(){
 const s=S,termo=normalizarBusca(s.ui.buscaDupla),matches=g=>normalizarBusca(nomeGrupo(g,s.d.pessoas)).includes(termo);
 document.querySelectorAll("#designacao .des-active-card").forEach(c=>c.hidden=!!termo&&!matches(s.grupos[Number(c.dataset.desGrupo)]));
 document.querySelectorAll("#des-pares .saida-previa-grupo").forEach((c,i)=>c.hidden=!!termo&&!matches(s.grupos[i]));
 document.querySelectorAll("#designacao .des-territorio-grupo").forEach(c=>{c.hidden=termo?![...c.querySelectorAll(".des-active-card")].some(x=>!x.hidden):c.dataset.desGrupoTerritorio!==((s.ui.verSemQuadra||!Object.keys(s.config).length)?"sem":s.territorio);const mapa=c.querySelector(".des-territorio-preview");if(mapa)mapa.hidden=!!termo;});
 const resumo=$("des-busca-resumo");if(resumo){resumo.replaceChildren();if(termo){const encontrados=s.grupos.map((g,i)=>({g,i})).filter(({g})=>matches(g));resumo.append(document.createTextNode(encontrados.length+" grupo(s) encontrado(s)."));for(const {g,i} of encontrados){const b=document.createElement("button");b.type="button";b.className="des-pend-item";b.textContent=nomeGrupo(g,s.d.pessoas);b.onclick=()=>{const pre=document.querySelectorAll("#des-pares .saida-previa-grupo")[i];if(pre&&!pre.hidden&&pre.getClientRects().length){pre.scrollIntoView({block:"center"});return;}const card=document.querySelector('.des-active-card[data-des-grupo="'+i+'"]:not([hidden])'),det=card?.closest(".saida-acoes-individuais");if(det)det.open=true;card?.scrollIntoView({block:"center"});};resumo.append(b);}}}
}
function abrirPendentes(inicial=null){
 const s=S,d=s.d,t=d.turno,rev=d.rev,pend=pendentesDesignacao(d,s.grupos);
 if(!pend.length){msg("Marca a presença dos atrasados primeiro.");return;}
 const dlg=document.createElement("dialog");dlg.className="nc-modal des-pend-modal";
 dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3>Incluir presentes sem dupla</h3><button type="button" class="modal-fechar-x" aria-label="Fechar">&times;</button></div><p class="nc-nota">Seleciona quem chegou e mantém as outras duplas.</p><div class="des-pend-list">'+pend.map(p=>'<label><input type="checkbox" data-pend-id="'+p.id+'" '+(p.id===inicial?'checked':'')+'><span>'+esc(p.nome)+(!["H","M"].includes(p.grupo)||!faixas.includes(p.faixa)?'<small>Classificação pendente</small>':'')+'</span></label>').join("")+'</div><label>Incluir em<select id="des-pend-destino"></select></label><label id="des-pend-quadra-label">Quadra<select id="des-pend-quadra"></select></label><p class="nc-nota" id="des-pend-resultado" role="status"></p><label class="des-confirmar-publicadas" hidden><input type="checkbox" id="des-pend-confirmar"><span>Confirmo alterar este grupo já enviado. Será necessário reenviá-lo.</span></label><button type="button" class="nc-primario saida-largo" id="des-pend-salvar">Confirmar inclusão</button>';
 const dest=dlg.querySelector("#des-pend-destino"),quadra=dlg.querySelector("#des-pend-quadra"),nota=dlg.querySelector("#des-pend-resultado"),salvar=dlg.querySelector("#des-pend-salvar");
 const confirmacao=dlg.querySelector("#des-pend-confirmar"),confirmLabel=confirmacao.closest("label");
 const publicadas=g=>!!g&&(g.ids.some(id=>t.recebidas?.[id])||!!t.links?.[[...g.ids].sort((a,b)=>a-b).join(":")]);
 const escolhidos=()=>[...dlg.querySelectorAll("[data-pend-id]:checked")].map(x=>Number(x.dataset.pendId));
 const grupo=()=>dest.value==="novo"?null:s.grupos[Number(dest.value)];
 const candidatos=ids=>s.grupos.map((g,i)=>({g,i})).filter(({g})=>g.ids.length+ids.length<=3&&g.ids.every(id=>t.presentes.includes(id))&&grupoSeguro([...g.ids,...ids],d.pessoas));
 const novasQuadras=()=>chaves().filter(q=>t.config?.[q.split(":")[0]]?.quadras.includes(Number(q.split(":")[1]))&&s.grupos.filter(g=>g.quadras.includes(q)).length<capacidade(t.config,q));
 function ajustar(){
  const ids=escolhidos(),anterior=dest.value,opcoes=ids.length?candidatos(ids):[];
  const novo=ids.length>=1&&ids.length<=3&&grupoSeguro(ids,d.pessoas);
  dest.innerHTML=opcoes.map(({g,i})=>op(i,nomeGrupo(g,d.pessoas),anterior)).join("")+(novo?op("novo","Novo grupo",anterior):"");
  if(!dest.options.length)dest.innerHTML=op("","Nenhum grupo compatível","");
  mostrar();
 }
 function mostrar(){
  const ids=escolhidos(),g=dest.value!==""?grupo():null,valid=ids.length>0&&ids.length<=3&&dest.value!==""&&grupoSeguro([...(g?.ids||[]),...ids],d.pessoas);
  const antiga=quadra.value;
  quadra.innerHTML=op("","Definir depois",antiga)+novasQuadras().map(q=>op(q,"T"+q.replace(":"," · Q"),antiga)).join("");
  const ocultar=!!g?.quadras.length||!chaves().length;
  dlg.querySelector("#des-pend-quadra-label").hidden=ocultar;if(ocultar)quadra.value="";
  nota.textContent=valid?"Grupo: "+nomeGrupo({ids:[...(g?.ids||[]),...ids]},d.pessoas)+(g?.quadras.length?" · mantém "+g.quadras.map(q=>"T"+q.replace(":"," Q")).join(", "):"")+". Nada será enviado até confirmares o envio.":"Seleciona participantes classificados e um grupo compatível. Criança precisa de dois adultos.";
  confirmLabel.hidden=!publicadas(g);confirmacao.checked=false;salvar.disabled=!valid||!confirmLabel.hidden;
  confirmacao.onchange=()=>salvar.disabled=!valid||!confirmacao.checked;
 }
 dlg.querySelectorAll("[data-pend-id]").forEach(x=>x.onchange=ajustar);dest.onchange=mostrar;
 dlg.querySelector(".modal-fechar-x").onclick=()=>dlg.close();
 salvar.onclick=async()=>{
  const ids=escolhidos(),g=grupo();
  if(S!==s||s.d.rev!==rev){nota.textContent="A saída mudou. Fecha e abre novamente para conferir.";return;}
  if(publicadas(g)&&!confirmacao.checked)return;
  if(S!==s||s.d.rev!==rev){nota.textContent="A saída mudou. Fecha e abre novamente.";return;}
  salvar.disabled=true;
  const ok=await atualizar({acao:"incluir_pendentes",usuarios:ids,grupo:g?.ids||[],quadra:quadra.value,confirmar_publicadas:!!publicadas(g)},s);
  if(ok){dlg.close();msg("Participantes incluídos. Confere as pendências e envia somente os grupos alterados.");}else{nota.textContent=$("des-msg")?.textContent||"Não foi possível incluir. Confere e tenta novamente.";salvar.disabled=false;}
 };
 dlg.addEventListener("close",()=>dlg.remove(),{once:true});document.body.append(dlg);ajustar();dlg.showModal();
}
function sugerirAtrasados(){
 const s=S,t=s.d.turno,rev=s.d.rev;
 if(JSON.stringify(s.config)!==JSON.stringify(t.config||{})||JSON.stringify(s.grupos)!==JSON.stringify(t.grupos||[])){msg("Gera a prévia das alterações antes de sugerir os pendentes.");return;}
 const {novos,restantes}=proporPendentes(s.d.pessoas,t.grupos,t.presentes,t.config,s.d.historico||[],modoTerritorio(t,t.config));
 const dlg=document.createElement("dialog");dlg.className="nc-modal des-pend-modal";
 dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3>Sugerir somente os pendentes</h3><button type="button" class="modal-fechar-x" aria-label="Fechar">&times;</button></div><p class="nc-nota">As duplas já designadas e seus envios serão mantidos.</p>'+
 (novos.length?'<section class="des-pend-secao"><strong>Novos grupos ('+novos.length+')</strong><div class="des-pend-nomes">'+novos.map(g=>'<div class="des-pend-grupo"><strong>'+esc(nomeGrupo(g,s.d.pessoas))+'</strong><small>'+esc(g.quadras.length?g.quadras.map(q=>"T"+q.replace(":"," · Q")).join(", "):"Sem quadra")+'</small></div>').join("")+'</div></section>':'<p class="nc-nota">Não há combinação compatível entre os pendentes.</p>')+
 (restantes.length?'<p class="nc-nota">Ainda sem dupla (classificação ou acompanhante necessário): '+esc(restantes.map(p=>p.nome).join(", "))+'. Usa Incluir presentes sem dupla para resolver manualmente.</p>':"")+
 (novos.length?'<button class="nc-primario saida-largo" type="button" id="des-sugerir-pendentes-confirmar">Confirmar novos grupos</button>':"");
 dlg.querySelector(".modal-fechar-x").onclick=()=>dlg.close();dlg.addEventListener("close",()=>dlg.remove(),{once:true});
 const b=dlg.querySelector("#des-sugerir-pendentes-confirmar");if(b)b.onclick=async()=>{if(S!==s||s.d.rev!==rev){dlg.close();msg("A saída mudou. Sugere os pendentes novamente.");return;}b.disabled=true;const ok=await atualizar({acao:"sugerir_pendentes",grupos:novos},s);if(ok){dlg.close();msg("Novos grupos incluídos. Confere e envia somente os pendentes.");}else{dlg.close();}};
 document.body.append(dlg);dlg.showModal();
}
function painelPendencias(d,grupos,config){
 const t=d.turno,sem=pendentesDesignacao(d,grupos),territorio=modoTerritorio(t,config),semQ=territorio?grupos.map((g,i)=>({g,i})).filter(({g})=>!g.quadras.length):[],enviar=idsParaEnviar(t,grupos,!territorio),faltamEnvio=grupos.map((g,i)=>({g,i})).filter(({g})=>g.ids.some(id=>enviar.includes(id)));
 const linhas=(list,titulo,fn)=>list.length?'<div class="des-pend-secao"><strong>'+titulo+' ('+list.length+')</strong><div class="des-pend-nomes">'+list.map(fn).join("")+'</div></div>':"";
 return '<div class="nc-card des-pendencias" id="des-pendencias"><h3>Pendências da designação</h3>'+(!sem.length&&!semQ.length&&!faltamEnvio.length?'<p class="nc-nota">Nenhuma pendência neste momento.</p>':"")+
 linhas(sem,"Presentes sem dupla",p=>'<button type="button" class="des-pend-item" data-des-incluir="'+p.id+'">'+esc(p.nome)+' <span>+</span></button>')+
 linhas(semQ,"Grupos sem quadra",({g,i})=>'<button type="button" class="des-pend-item" data-des-localizar="'+i+'">'+esc(nomeGrupo(g,d.pessoas))+' <span>Q</span></button>')+
 linhas(faltamEnvio,"Pendentes de envio",({g,i})=>'<button type="button" class="des-pend-item" data-des-localizar="'+i+'">'+esc(nomeGrupo(g,d.pessoas))+' <span>›</span></button>')+
 (sem.length?(designacaoPublicada(t)?btn("des-sortear-pendentes","Sugerir duplas dos pendentes",true):"")+btn("des-incluir-atrasados","Incluir presentes sem dupla",!designacaoPublicada(t)):"")+btn("des-marcar-atrasados","Marcar presença de atrasados")+(enviar.length?btn("des-enviar-pendentes","Enviar somente pendentes",true):"")+
 '<label class="des-busca-grupo"><input id="des-busca-dupla" aria-label="Buscar dupla ou participante" type="search" placeholder="Buscar dupla ou participante" value="'+esc(S.ui.buscaDupla||"")+'"></label><p class="nc-nota" id="des-busca-resumo" aria-live="polite"></p></div>';
}
function gruposTerritorioSim(t,rr,pessoas){
 if(!rr||rr.revisar||!rr.quadras.length)return {};
 const ns=new Set(rr.quadras.map(q=>q.split(":")[0])),out={};
 for(const r of Object.values(t.recebidas)){if(r.revisar||!r.ids.every(id=>t.presentes.includes(id)))continue;
  for(const q of r.quadras){if(!ns.has(q.split(":")[0]))continue;const nomes=r.ids.map(id=>pessoas.find(p=>p.id===id)?.nome||"Participante"),lista=(out[q]??=[]);if(!lista.some(a=>JSON.stringify(a)===JSON.stringify(nomes)))lista.push(nomes);}
 }return out;
}
function consultaQuadra(g,chave){
 const [n,q]=chave.split(":");if(!g||g.revisar||!g.quadras.some(k=>k.split(":")[0]===n))return;
 const nomes=g.grupos_territorio?.[chave]||[],dlg=document.createElement("dialog");dlg.className="nc-modal des-consulta-quadra";
 dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3>Território '+esc(n)+' · Quadra '+esc(q)+'</h3><button type="button" class="modal-fechar-x" aria-label="Fechar">×</button></div><p class="nc-nota">Grupos com designação enviada</p>'+(nomes.length?nomes.map(a=>'<p class="des-consulta-nomes">'+esc(a.join(" | "))+'</p>').join(""):'<p>Nenhum grupo designado nesta quadra.</p>');
 document.body.append(dlg);dlg.querySelector("button").onclick=()=>dlg.close();dlg.addEventListener("close",()=>dlg.remove(),{once:true});dlg.showModal();
}
function ligarConsultaQuadras(raiz,g){
 if(!g||g.revisar)return;
 for(const box of raiz.querySelectorAll("[data-des-consulta-territorio]")){
  const n=box.dataset.desConsultaTerritorio,ms=box.querySelectorAll("g[data-quadra-marca]"),qs=ms.length?ms:box.querySelectorAll("path[data-quadra]"),q=g.quantidades?.[n]||S.quantidades?.[n];
  if(qs.length===q){const svg=box.querySelector("svg.des-mapa-svg");svg?.setAttribute("role","group");svg?.setAttribute("aria-label","Mapa para consultar grupos por quadra");qs.forEach(b=>{const num=b.dataset.quadraMarca||b.dataset.quadra;b.dataset.desConsulta=n+":"+num;b.setAttribute("role","button");b.setAttribute("tabindex","0");b.setAttribute("aria-label","Ver pessoas da quadra "+num);});}
 }
 raiz.querySelectorAll("[data-des-consulta]").forEach(b=>{b.onclick=()=>consultaQuadra(g,b.dataset.desConsulta);if(["path","g"].includes(b.tagName.toLowerCase()))b.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();consultaQuadra(g,b.dataset.desConsulta)}};});
}

function mapaCoberturaTeste(s,n,quadras){
 const html=mapaBloco(Number(n),[],s.d.territorios[n]);
 const wrap=document.createElement("div");wrap.innerHTML=html;wrap.querySelector(".des-map-head")?.remove();
 const ms=wrap.querySelectorAll("g[data-quadra-marca]"),areas=ms.length?ms:wrap.querySelectorAll("path[data-quadra]");
 for(const el of areas.length===quadras.length?areas:[]){
  const estado=quadras.find(x=>x.q===Number(el.dataset.quadraMarca||el.dataset.quadra))?.status||"pendente";
  (el.querySelector("circle")||el).classList.add("cov-mapa-"+estado);
 }
 return wrap.innerHTML;
}
function resumoCoberturaTeste(s,n){
 const quadras=coberturaQuadras(s.simData.cobertura||{},s.d.territorios,n),done=quadras.filter(q=>q.status==="concluida").length,parciais=quadras.filter(q=>q.status==="parcial").length;
 return {quadras,done,parciais,total:quadras.length,pendentes:quadras.filter(q=>q.status!=="concluida").map(q=>q.q)};
}
function gridCoberturaTeste(quadras){
 return '<div class="cov-grade">'+quadras.map(x=>'<div class="cov-q cov-'+x.status+'"><strong>Q'+x.q+'</strong><small>'+statusQuadra[x.status]+'</small></div>').join("")+'</div>';
}
function fecharSaidaTeste(s){
 const t=s.d.turno,qs=quadrasEnviadasTeste(t),ns=[...new Set(qs.map(q=>q.split(":")[0]))];if(!qs.length)return false;
 const escolhas=Object.fromEntries(qs.map(q=>[q,""])),dlg=document.createElement("dialog");dlg.className="nc-modal cov-fechar";
 dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3>Conferir quadras trabalhadas</h3><button type="button" class="modal-fechar-x" aria-label="Fechar">&times;</button></div><p class="nc-nota">Somente no teste. Confirma as quadras efetivamente trabalhadas; as demais ficam pendentes.</p><button type="button" class="ghost saida-largo" data-cov-todas>Marcar todas as designadas concluídas</button><div data-cov-lista></div><p class="nc-nota" role="status" data-cov-resumo></p><button type="button" class="nc-primario saida-largo" data-cov-confirmar disabled>Encerrar saída de teste</button>';
 function desenhar(){
  const lista=dlg.querySelector("[data-cov-lista]");
  lista.innerHTML=ns.map(n=>{
   const prev=resumoCoberturaTeste(s,n),mapa=prev.quadras.map(x=>({...x,status:escolhas[n+":"+x.q]||x.status}));
   return '<section class="cov-territorio"><h4>Território '+esc(n)+'</h4>'+mapaCoberturaTeste(s,n,mapa)+prev.quadras.map(x=>{
    const k=n+":"+x.q,designada=Object.hasOwn(escolhas,k);
    return '<div class="cov-linha"><strong>Q'+x.q+'</strong>'+(designada?'<select aria-label="Situação T'+n+' Q'+x.q+'" data-cov-q="'+k+'"><option value="">Conferir</option>'+Object.entries(statusQuadra).map(([v,label])=>op(v,label,escolhas[k])).join("")+'</select>':'<span class="cov-q cov-'+x.status+'">'+statusQuadra[x.status]+' · não designada</span>')+'</div>';
   }).join("")+'</section>';
  }).join("");
  lista.querySelectorAll("[data-cov-q]").forEach(el=>el.onchange=()=>{escolhas[el.dataset.covQ]=el.value;desenhar();lista.querySelector('[data-cov-q="'+el.dataset.covQ+'"]')?.focus();});
  const falta=Object.values(escolhas).filter(x=>!x).length;dlg.querySelector("[data-cov-confirmar]").disabled=!!falta;
  dlg.querySelector("[data-cov-resumo]").textContent=falta?falta+" quadra(s) designada(s) ainda para conferir.":"Todas as quadras designadas foram conferidas.";
 }
 dlg.querySelector("[data-cov-todas]").onclick=()=>{for(const q of qs)escolhas[q]="concluida";desenhar();};
 dlg.querySelector(".modal-fechar-x").onclick=()=>dlg.close();
 dlg.querySelector("[data-cov-confirmar]").onclick=async()=>{if(S!==s||s.d.id!==t.id||Object.values(escolhas).some(x=>!x))return;const b=dlg.querySelector("[data-cov-confirmar]");b.disabled=true;if(await atualizar({acao:"encerrar",cobertura:escolhas},s))dlg.close();else b.disabled=false;};
 dlg.addEventListener("close",()=>dlg.remove(),{once:true});document.body.append(dlg);desenhar();dlg.showModal();return true;
}
function renderCoberturaEncerrada(s,el){
 const c=s.simData.cobertura||{},ns=Object.keys(c).sort((a,b)=>Number(a)-Number(b));
 el.innerHTML='<div class="nc-card"><h3>Saída de teste encerrada</h3><p class="nc-nota">Nada foi gravado na base real. As pendências ficam neste teste até saíres dele.</p></div>'+
 ns.map(n=>{const r=resumoCoberturaTeste(s,n),a=c[n];return '<article class="nc-card cov-resumo"><h3>Território '+esc(n)+'</h3><p><strong>'+r.done+' de '+r.total+' quadras concluídas</strong> · '+r.parciais+(r.parciais===1?' parcial':' parciais')+'</p>'+mapaCoberturaTeste(s,n,r.quadras)+gridCoberturaTeste(r.quadras)+'<p class="nc-nota">Último trabalho: '+(a.ultimoTrabalho?esc(dataHora(a.ultimoTrabalho)):"Sem registro")+'<br>Última conclusão integral: '+(a.ultimaConclusao?esc(dataHora(a.ultimaConclusao)):"Ainda não concluído")+'</p>'+(r.pendentes.length?'<button class="nc-primario saida-largo" type="button" data-cov-retomar="'+n+'">Retomar '+r.pendentes.length+' quadra(s) pendente(s)</button>':"")+'</article>';}).join("")+
 '<div class="nc-card"><h3>Registros simulados</h3><p class="nc-nota">'+(s.simData.registros_teste?.length||0)+' anotação(ões) preservada(s) por saída.</p><div class="cov-registros">'+(s.simData.registros_teste||[]).map(r=>'<p>'+esc(r.nome)+' · '+esc(r.rua)+' '+esc(r.numero)+'<br><small>'+esc(r.resultado.fonte)+' · '+(r.resultado.territorio?'T'+r.resultado.territorio+(r.resultado.quadra?' Q'+r.resultado.quadra:''):'A conferir')+' · '+esc(dataHora(r.quando))+'</small></p>').join("")+'</div></div>'+btn("des-zerar-cobertura","Reiniciar todo o teste");
 el.querySelectorAll("[data-cov-retomar]").forEach(b=>b.onclick=()=>{const n=b.dataset.covRetomar,r=resumoCoberturaTeste(s,n);novoTeste(s,s.baseSim,true);const cfg={limite:s.limite||2,quadras:r.pendentes};s.config={[n]:cfg};s.simData.turno.config=structuredClone(s.config);s.d=simVista(s);s.territorio=n;s.ui.modo="territorio";s.ui.etapa=1;render();});
 el.querySelector("#des-zerar-cobertura").onclick=async()=>{if(await confirmarAnotar("Reiniciar todo o teste?","Descarta apenas as anotações e o progresso simulados.","Reiniciar")&&S===s){novoTeste(s,s.baseSim);render();}};
}
function registroCoberturaTeste(s,d,alvo){
 const g=d.recebida,qs=g?.quadras||[];
 const box=document.createElement("section");box.className="nc-card cov-registro";box.innerHTML='<h4>Simular registro</h4><p class="nc-nota">Endereço fictício. Testa o contexto de designação e a conferência sem gravar visitas reais.</p><label>Local de trabalho<select data-cov-local>'+(!qs.length?'<option value="">Sem território designado</option>':(qs.length>1?'<option value="">Selecionar quadra</option>':"")+qs.map(q=>op(q,"T"+q.replace(":"," · Q"),qs.length===1?q:"")).join(""))+'</select></label><div class="cov-endereco"><label>Rua<input type="text" value="Rua Exemplo" maxlength="120" data-cov-rua></label><label>Número<input type="text" value="710" maxlength="20" data-cov-numero></label></div><label>Resultado da validação do endereço<select data-cov-ref><option value="0">Não localizado na base</option>'+Object.keys(s.d.territorios).map(n=>op(n,"Endereço confirmado no T"+n,"")).join("")+'</select></label><p role="status" data-cov-contexto class="nc-nota"></p><button type="button" class="nc-primario saida-largo" data-cov-registrar>Registrar visita de teste</button>';
 function resultado(){return contextoRegistroTeste(qs,box.querySelector("[data-cov-local]").value,Number(box.querySelector("[data-cov-ref]").value));}
 function atualizarContexto(){const r=resultado();box.querySelector("[data-cov-contexto]").textContent=r.conferir?(r.designado?"Divergência: designação T"+r.designado+" e endereço T"+r.referencia+". A confirmar.":"Território a confirmar."):"T"+r.territorio+(r.quadra?" · Q"+r.quadra:"")+" · "+r.fonte;box.querySelector("[data-cov-registrar]").disabled=qs.length>1&&!box.querySelector("[data-cov-local]").value;}
 box.querySelectorAll("select").forEach(sel=>sel.onchange=atualizarContexto);
 box.querySelector("[data-cov-registrar]").onclick=()=>{if(S!==s||!s.d.ativa||s.d.id!==d.id)return;const rua=box.querySelector("[data-cov-rua]").value.trim(),numero=box.querySelector("[data-cov-numero]").value.trim();if(!rua||!numero){box.querySelector("[data-cov-contexto]").textContent="Informe rua e número.";return;}const r=resultado(),uid=Number(alvo);const participante=s.d.pessoas.find(x=>x.id===uid);(s.simData.registros_teste??=[]).push({usuario:uid,nome:participante?.nome||"Publicador",saida:d.id,quando:Date.now()/1000,rua,numero,resultado:r});box.querySelector("[data-cov-contexto]").textContent="Anotação simulada guardada nesta saída. "+(r.conferir?"A confirmar.":"T"+r.territorio+" · "+r.fonte);};
 atualizarContexto();return box;
}
function renderPublicador(el,d,executar=null,leitura=false){
 const g=d.recebida,ativo=d.ativa,consulta=!!g&&!g.revisar,retirar=ativo&&d.presente;
 const acao=leitura?"":ativo&&!d.presente&&d.presente_outra_saida?'<p class="nc-nota">Já estás presente em Não em Casa. Retira a presença lá antes de entrar no Campo.</p>':ativo&&!d.presente?'<button type="button" id="des-presenca" class="saida-largo nc-primario saida-marcar-presenca">'+rotuloPresenca()+'</button>':"";
 const mapas=g?Object.entries(atribuidas(g)).map(([n,qs])=>{
  const q=g.quantidades?.[n]||S.quantidades?.[n],itens=Number.isInteger(q)?Array.from({length:q},(_,i)=>'<button type="button" data-des-consulta="'+n+':'+(i+1)+'" class="des-q-consulta'+(qs.includes(i+1)?' minha':'')+'">Q'+(i+1)+'</button>').join(""):"";
  return '<div class="des-publicador-mapa" data-des-consulta-territorio="'+n+'"><p class="des-publicador-quadra">Território '+esc(n)+' · '+(qs.length===1?"Quadra ":"Quadras ")+esc(qs.join(", "))+'</p>'+mapaBloco(Number(n),qs,q)+(consulta&&itens?'<p class="nc-nota">Toca numa quadra para ver os grupos designados.</p><div class="des-consulta-grade">'+itens+'</div>':"")+'</div>';
 }).join(""):"";
 el.innerHTML='<article class="nc-card des-publicador-card"><h3>Minha designação</h3>'+(!ativo?'<p>Nenhuma saída ativa. Aguarda o dirigente iniciar.</p>':!d.presente&&!g?'<p>Confirma tua presença para receber a designação.</p>'+acao:d.presente&&!g?'<strong class="des-presente">Presença confirmada</strong><p>Aguardando designação do dirigente.</p>':g?'<strong class="des-presente">Designação recebida</strong><p class="nc-nota">Companheiro'+(g.nomes.length>2?"s":"")+'</p><h4 class="des-publicador-nomes">'+esc(g.nomes.join(" | "))+'</h4>'+(g.revisar?'<p class="nc-status">O companheiro saiu. Aguarda a revisão do dirigente antes de continuar.</p>':g.quadras.length?mapas+companhiasHTML(g)+(S.mapa?.territorios?.length?'<button type="button" data-des-mapa-geral class="ghost saida-largo">Mapa geral</button>':""):'<p class="nc-status">'+(g.modo_saida==="pares"?"Designação somente de duplas. Combina o local com o dirigente.":"Aguardando território do dirigente.")+'</p>')+(consulta&&!leitura?btn("des-ir-registro","Iniciar registros",true):""):"")+(ativo?'<p class="nc-nota">'+statusSaida(d)+'</p>':"")+(retirar&&!leitura?'<button type="button" id="des-presenca" class="des-retirar-presenca">Retirar presença</button>':"")+reciboSaida(d)+'</article>';
 if(!leitura&&el.querySelector("#des-presenca"))el.querySelector("#des-presenca").onclick=()=>presencaComConfirmacao("designacao",d,null,!d.presente,executar);
 if(el.querySelector("#des-ir-registro"))el.querySelector("#des-ir-registro").onclick=()=>window.ir?.("registrar",true);
 if(el.querySelector("[data-des-mapa-geral]"))el.querySelector("[data-des-mapa-geral]").onclick=()=>abrirMapaGeral(g);
 ligarConsultaQuadras(el,g);
}
function visualizarPublicador(s){
 const dlg=document.createElement("dialog");dlg.className="nc-modal des-visualizar-publicador";
 const ps=s.d.pessoas||[];
 dlg.innerHTML='<div class="u-modal-topo modal-topo-x"><h3>Visão do publicador</h3><button type="button" class="modal-fechar-x" aria-label="Fechar">×</button></div><p class="nc-nota">'+(s.piloto?'Somente simulação. Nenhuma ação real em nome do participante.':'Somente consulta. Nenhuma ação em nome do participante.')+'</p><label>Publicador<select data-des-visualizar><option value="">Selecionar</option>'+ps.map(p=>op(p.id,p.nome,"")).join("")+'</select></label><div data-des-vista></div>';
 document.body.append(dlg);let rev=0;const seleciona=dlg.querySelector("select"),alvo=dlg.querySelector("[data-des-vista]");
 seleciona.onchange=async()=>{const id=Number(seleciona.value),n=++rev;if(!id){alvo.replaceChildren();return;}alvo.textContent="Carregando…";try{
  let d;if(s.simulacao){d=simVista({...s,simUid:id});}else{const r=await fetch("/api/saidas/designacao/visualizar-publicador/"+id,{cache:"no-store"});if(!r.ok)throw Error("Participante indisponível.");d=await r.json();}
  if(dlg.open&&S===s&&n===rev){renderPublicador(alvo,d,null,true);if(s.piloto&&s.simulacao&&d.recebida&&!d.recebida.revisar)alvo.append(registroCoberturaTeste(s,d,id));}
 }catch(e){if(dlg.open&&n===rev)alvo.textContent=e.message;}};
 dlg.querySelector(".modal-fechar-x").onclick=()=>dlg.close();dlg.addEventListener("close",()=>dlg.remove(),{once:true});dlg.showModal();
}
function limparAcoesTopo(){
 for(const id of ["des-iniciar","des-reiniciar"]){const b=$(id);if(b){b.hidden=true;b.disabled=true;b.onclick=null;}}
}
function render(){
 if(!S?.d||$("designacao").hidden)return;
 const gerencia=S.d.gerencia&&S.aba==="gestao";
 const reiniciar=$("des-reiniciar");
 if(gerencia&&S.d.pode_encerrar!==false){
  reiniciar.hidden=!!S.d.ajudante;
  reiniciar.disabled=!S.simulacao||!!S.d.ajudante||!S.d.ativa;
  const s=S;botaoTurno($("des-iniciar"),s.d.ativa,"Encerrar designação",async()=>{
   await s.ui.fila;if(S!==s||s.aba!=="gestao")return;if(s.ocupado||s.gerandoPrevia){msg("Aguarda a atualização e tenta novamente.");return;}
   if(!s.d.ativa){if(s.d.ajudante)return;if(s.piloto&&s.simData){novoTeste(s,s.baseSim,true);render();return;}await atualizar({acao:"iniciar"},s);return;}
   await encerrarDesignacao();
  });
 }else limparAcoesTopo();
 const estado=S,d=S.d,el=$("des-conteudo"),g=d.recebida;el.classList.toggle("des-consulta",d.ativa&&d.gerencia&&estado.aba==="gestao"&&emConsulta(estado));el.classList.toggle("des-publicada",d.ativa&&d.gerencia&&estado.aba==="gestao"&&designacaoPublicada(d.turno));
 const executar=j=>atualizar(j,estado);const buscaAtiva=document.activeElement?.id==="des-busca-dupla";renderSimToolbar(estado);
 $("des-gerenciar").hidden=!d.gerencia;$("des-minha").hidden=!d.gerencia;$("des-minha").parentElement.hidden=!d.gerencia||!!estado.piloto;$("des-minha").setAttribute("aria-pressed",String(S.aba==="minha"));$("des-gerenciar").setAttribute("aria-pressed",String(S.aba==="gestao"));$("des-gerenciar").classList.toggle("nc-primario",S.aba==="gestao");$("des-minha").classList.toggle("nc-primario",S.aba==="minha");
 if(S.aba==="minha"||!d.gerencia){
  renderPublicador(el,d,executar,false);return;
 }
 if(!d.ativa){if(estado.piloto&&estado.simData){renderCoberturaEncerrada(estado,el);return;}if(estado.piloto){el.innerHTML='<div class="nc-card"><h3>Teste encerrado</h3><p>Nenhuma saída real foi alterada.</p></div>';return;}el.innerHTML=presencaFechadaHTML(d);return;}
 const t=d.turno,Smap=d.territorios||{},n=S.config[S.territorio]?S.territorio:(S.territorio=Object.keys(S.config)[0]||""),atual=S.config[n],grupos=S.grupos,ns=Object.keys(S.config),pendencia=pendenciaDuplas(d,grupos),envioPendente=pendenciaEnvio(d,grupos,S.config),enviados=grupos.reduce((n,g)=>n+g.ids.filter(id=>recebidaAtual(t,g,id)).length,0),nomesEnviados=grupos.reduce((n,g)=>n+g.ids.filter(id=>parRecebido(t,g,id)).length,0),faltam=grupos.filter(g=>!g.quadras.length).length;
 const agrupamento=gruposPorTerritorio(S.config,grupos),bloqueada=emConsulta(S);
 if(!agrupamento.sem.length)S.ui.verSemQuadra=false;
 if(bloqueada)S.ui.edicao=null;
 const cardGrupo=(i,k)=>{const g=grupos[i];return '<article class="nc-card nc-card-gestao des-active-card" data-des-grupo="'+i+'"><div class="nc-top"><h4>'+esc(nomeGrupo(g,d.pessoas))+'</h4><span class="nc-contagem-lista">'+g.quadras.length+(g.quadras.length===1?' quadra':' quadras')+'</span></div><p class="nc-nota">'+(g.excessos?.length?'Exceção manual autorizada · ':'') +statusSaida(d)+'</p><div class="des-atribuicoes">'+Object.entries(atribuidas(g)).sort(([a],[b])=>Number(b===k)-Number(a===k)).map(([n,qs])=>'<div class="des-atribuicao"><span><strong>T'+String(n).padStart(2,"0")+'</strong> &middot; '+qs.map(q=>"Q"+q).join(", ")+'</span>'+rotaTerritorio(n)+'</div>').join("")+'</div>'+(Object.keys(atribuidas(g)).length>1?'<p class="nc-nota des-multi-territorio">Dupla em mais de um território. As ações valem para toda a dupla.</p>':"")+'<details><summary>Ver e ajustar quadras</summary><div class="des-q">'+chaves().map(q=>'<label><input type="checkbox" data-des-atribuicao="'+i+'|'+q+'" '+(g.quadras.includes(q)?"checked":"")+'>T'+q.replace(":"," Q")+'</label>').join("")+'</div></details><div class="nc-rodape-lista"><div class="nc-icones">'+icon("Editar dupla",pencil,'data-des-editar="'+i+'"')+icon("Enviar pelo Anotar",svgSend,'data-des-enviar="'+i+'"')+icon("Link da designação",svgLink,'data-des-link="'+i+'"',!g.quadras.length||S.simulacao)+icon("QR Code da designação",svgQR,'data-des-qr="'+i+'"',!g.quadras.length||S.simulacao)+'</div><button type="button" class="saida-encerrar nc-encerrar-lista" data-des-encerrar="'+i+'">Encerrar</button></div><div class="des-envios">'+g.ids.map(id=>'<button type="button" class="des-individual" data-des-individual="'+id+'">'+(recebidaAtual(t,g,id)?"✓ ":parRecebido(t,g,id)?"Enviar quadras a ":"Enviar a ")+esc(d.pessoas.find(p=>p.id===id)?.nome)+'</button>').join("")+'</div></article>';};
 const quadraCard=(k,c,q)=>{
  const total=ocupacaoQuadra(k+":"+q),chave=k+":"+q;
  if(bloqueada)return '<div class="des-quadra-config"><button type="button" data-des-capacidade="'+chave+'" class="des-cap-btn des-q-leitura" aria-label="Ver grupos T'+k+' Q'+q+'"><strong>Q'+q+'</strong><span>'+total+'</span></button></div>';
  return '<div class="des-quadra-config"><label><input type="checkbox" data-des-quadra="'+q+'" data-des-territorio-num="'+k+'" '+(c.quadras.includes(q)?"checked":"")+'>Q'+q+'</label><button type="button" data-des-capacidade="'+chave+'" class="des-cap-btn" aria-label="Definir limite T'+k+' Q'+q+'">'+total+' '+pencil+'</button></div>';
 };
 const mapaTerritorio=(k,c)=>(!Smap[k]?'<p class="nc-nota">Configura a quantidade de quadras em Territórios.</p>':'<p class="nc-nota" data-des-resumo-territorio>'+esc(textoResumoTerritorio(k,c,grupos))+'</p><div class="des-q">'+Array.from({length:Smap[k]},(_,i)=>quadraCard(k,c,i+1)).join("")+'</div><p class="nc-nota">'+(bloqueada?'Toca no card Q1, Q2 etc. para ver os grupos. Número atribuído / limite.':'Número atribuído / limite. Toca no contador para ver os grupos e ajustar. Zero exclui a quadra desta saída.')+'</p>'+mapaBloco(Number(k),c.quadras,Smap[k],c));
 el.innerHTML='<div class="nc-card"><h3>Designações do turno</h3>'+(designacaoPublicada(t)?'<p class="nc-nota des-modo">'+(bloqueada?'Designação enviada · modo de consulta':'Modo de edição · alterações só chegam aos participantes após envio')+'</p>'+btn("des-modo-edicao",bloqueada?"Alterar designação":"Concluir alterações",!bloqueada):"")+'<div class="nc-config"><label>'+(ns.length>1&&n?'Limite de pares · T'+n:'Limite de pares')+'<input id="des-limite" type="number" inputmode="numeric" min="1" max="20" step="1" value="'+(atual?.limite||S.limite||2)+'"></label><label>Território<button type="button" id="des-territorio" class="nc-territorio-abrir" aria-haspopup="dialog" aria-label="Selecionar territórios: '+esc(ns.join(", ")||"nenhum")+'">'+(ns.length===1?"T"+ns[0]:ns.length?ns.length+" territ.":"Selecionar")+'</button></label></div><p class="nc-nota">'+statusSaida(d)+'</p></div>'+
 painelPendencias(d,grupos,S.config)+'<div class="nc-card"><div id="des-presenca-lista"></div>'+btn("des-sortear","Sugerir duplas",true)+'<p id="des-sortear-aviso" role="status" class="nc-nota">'+esc(pendencia)+'</p></div><h3 id="des-titulo-previa">Prévia das duplas</h3><div id="des-pares"></div><div class="nc-card" id="des-opcoes-envio">'+btn("des-apenas-pares","Designar somente pares",true)+btn("des-pares-territorio","Designar pares com território")+'</div>'+
 '<div class="nc-card" id="des-territorios-card"><h3>Territórios e quadras</h3><div class="des-territorio-tabs">'+Object.entries(S.config).map(([k,c])=>'<div class="nc-top des-config-territorio"><button type="button" data-des-foco="'+k+'" aria-pressed="'+(k===n&&!S.ui.verSemQuadra)+'">T'+k+' · '+c.quadras.length+'Q' +'</button><button type="button" class="saida-icone" data-des-retirar="'+k+'" aria-label="Retirar território '+k+'">×</button></div>').join("")+(agrupamento.sem.length?'<button type="button" data-des-sem aria-pressed="'+(S.ui.verSemQuadra||!ns.length)+'">Sem quadra ('+agrupamento.sem.length+')</button>':"")+'</div>'+
 btn("des-distribuir","Gerar prévia das quadras",true)+'<p class="nc-nota" id="des-vagas-resumo">'+esc(resumoVagas(grupos))+'</p><p class="nc-nota" id="des-quadras-aviso" role="status">'+esc(pendencia||avisoQuadras(grupos,faltam,t))+'</p></div>'+
 '<div class="nc-listas-titulo"><h3>Designações ativas</h3>'+icon("Enviar para todos",svgSend,'id="des-enviar"',!grupos.length)+'</div><p class="nc-nota" id="des-envio-aviso" role="status">'+esc(envioPendente||(enviados+" de "+grupos.flatMap(g=>g.ids).length+" participantes receberam a designação."+(nomesEnviados>enviados?" "+(nomesEnviados-enviados)+" receberam o par; falta atualizar as quadras.":"")+(faltam?" "+faltam+" dupla(s) sem quadra. Podes enviar somente os nomes para elas.":"")))+'</p>'+
 agrupamento.territorios.map(({n:k,indices})=>'<div class="des-territorio-grupo" data-des-grupo-territorio="'+k+'"><div class="nc-card des-territorio-preview" data-des-mapa="'+k+'">'+mapaTerritorio(k,S.config[k])+'</div>'+(indices.length?indices.map(i=>cardGrupo(i,k)).join(""):'<p class="nc-nota des-sem-grupos">Nenhuma dupla atribuída a este território.</p>')+'</div>').join("")+
 (agrupamento.sem.length?'<div class="des-territorio-grupo" data-des-grupo-territorio="sem"><h3>Duplas sem quadra</h3>'+agrupamento.sem.map(i=>cardGrupo(i,"")).join("")+'</div>':"")+

 registroSaida(d)+btn("des-atualizar","Atualizar");
 S.ui.compacto=!!estado.novoFluxo;montarPresenca($("des-presenca-lista"),"designacao",()=>estado.d,executar,S.ui);
 previaDuplas($("des-pares"),d,grupos,S.ui,(gs,erro,troca)=>troca?executar({acao:"trocar_dupla",...troca}):msg(erro,"des-sortear-aviso"),"des");
 if(bloqueada){for(const id of ["des-limite","des-territorio","des-sortear","des-distribuir"])$(id).disabled=true;el.querySelectorAll("[data-des-quadra],[data-des-atribuicao],[data-des-retirar],[data-des-editar],[data-par-editar],[data-des-encerrar]").forEach(b=>b.disabled=true);}
 if($("des-modo-edicao"))$("des-modo-edicao").onclick=async()=>{const s=S;if(emConsulta(s)){s.ui.editando=true;render();return;}const alterou=JSON.stringify(s.config)!==JSON.stringify(s.d.turno.config||{})||JSON.stringify(s.grupos)!==JSON.stringify(s.d.turno.grupos||[]);if(alterou){if(!await confirmarAnotar("Descartar alterações não salvas?","Gera a prévia antes de concluir se quiseres manter as alterações.","Descartar"))return;if(S!==s)return;sincronizarDesignacao(s,s.d,false);}s.ui.editando=false;s.ui.edicao=null;render();};
 $("des-territorio").onclick=selecionarTerritorios;
 $("des-reiniciar").onclick=async()=>{const s=S;try{
  await s.ui.fila;if(S!==s||!s.simulacao||s.ocupado||s.gerandoPrevia||!s.d.ativa||!s.d.gerencia||s.d.ajudante||s.aba!=="gestao")return;
  const rev=s.d.rev,id=s.d.id;
  if(!await confirmarAnotar("Reiniciar designação?","As duplas, territórios e quadras desta saída serão limpos. As designações já enviadas e seus links deixarão de valer. Presenças, saída aberta, anotações e histórico serão mantidos. Não em Casa não será alterado.","Reiniciar"))return;
  if(S!==s||s.d.id!==id||s.d.rev!==rev){msg("A saída mudou. Confere e tenta novamente.");return;}
  if(await executar({acao:"reiniciar",confirmar_reinicio:true}))msg("Designação reiniciada. Presenças mantidas. Sugere as duplas novamente.");
 }catch(e){msg(e.message);}};

 // Atualiza as capacidades no próprio DOM, sem recriar o botão que pode estar sendo tocado enquanto o teclado perde o foco.
 const limiteCampo=$("des-limite");
 const aplicarLimite=()=>{if(emConsulta(S))return false;const l=Number(limiteCampo.value);if(!definirLimitePadrao(S.config,n,l)){limiteCampo.setAttribute("aria-invalid","true");return false;}limiteCampo.removeAttribute("aria-invalid");S.limite=l;atualizarLimitesVisuais(n);return true;};
 limiteCampo.oninput=aplicarLimite;
 limiteCampo.onchange=()=>{if(!aplicarLimite()){limiteCampo.value=atual?.limite||S.limite||2;limiteCampo.removeAttribute("aria-invalid");msg("Limite entre 1 e 20.");}};
 estadoPrevia(estado,!!estado.gerandoPrevia);
 el.querySelectorAll("[data-des-foco]").forEach(b=>b.onclick=()=>{S.territorio=b.dataset.desFoco;S.ui.verSemQuadra=false;render()});
 if(el.querySelector("[data-des-sem]"))el.querySelector("[data-des-sem]").onclick=()=>{S.ui.verSemQuadra=true;render();};
 el.querySelectorAll("[data-des-retirar]").forEach(b=>b.onclick=()=>{delete S.config[b.dataset.desRetirar];if(S.territorio===b.dataset.desRetirar)S.territorio="";S.grupos=S.grupos.map(g=>({...g,quadras:g.quadras.filter(q=>!q.startsWith(b.dataset.desRetirar+":"))}));render()});
 el.querySelectorAll("[data-des-quadra]").forEach(b=>b.onchange=()=>{const q=Number(b.dataset.desQuadra),k=b.dataset.desTerritorioNum,c=S.config[k];if(!c)return;S.territorio=k;if(b.checked&&cap(k+":"+q)===0){delete c.limites[String(q)];if(!Object.keys(c.limites).length)delete c.limites;}c.quadras=(b.checked?[...c.quadras,q]:c.quadras.filter(v=>v!==q)).sort((a,b)=>a-b);S.grupos=S.grupos.map(g=>({...g,quadras:g.quadras.filter(q=>chaves().includes(q))}));preservar(el,render,".saida-lista-presentes")});
 el.querySelectorAll("[data-des-capacidade]").forEach(b=>{b.onclick=()=>editarCapacidadeQuadra(b.dataset.desCapacidade);if(["path","g"].includes(b.tagName.toLowerCase()))b.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();editarCapacidadeQuadra(b.dataset.desCapacidade);}}});
 $("des-sortear").onclick=async()=>{const s=S;if(emConsulta(s))return;try{await s.ui.fila;if(S!==s||emConsulta(s))return;
 const rev=s.d.rev;
 if(s.grupos.length&&!await confirmarAnotar("Gerar as duplas novamente?","Isso reorganiza as duplas atuais e retira as quadras da prévia. As designações previamente enviadas não serão substituídas até um novo envio.","Gerar novamente"))return;
 if(S!==s)return;if(s.d.rev!==rev){msg("As presenças mudaram. Confere e confirma novamente.","des-sortear-aviso");return;}await salvarPrevia(sugerir(s.d),"des-sortear-aviso")}catch(e){msg(e.message,"des-sortear-aviso")}};
 $("des-distribuir").onclick=async()=>{const s=S;if(s.gerandoPrevia||emConsulta(s))return;estadoPrevia(s,true);try{
 await s.ui.fila;if(S!==s)return;
 // Se uma consulta estiver em andamento, espera em vez de descartar o toque.
 const cfgAntes=JSON.stringify(s.config);const fim=Date.now()+5000;while(S===s&&s.ocupado&&Date.now()<fim)await new Promise(r=>setTimeout(r,50));
 if(S!==s)return;if(s.ocupado)throw Error("A atualização ainda está em andamento. Toca novamente em alguns segundos.");
 if(!await atualizar()||S!==s){if(S===s)msg("Não foi possível atualizar a saída. Confere a conexão e tenta novamente.","des-quadras-aviso");return;}
 if(!s.d.ativa)throw Error("A saída foi encerrada. Inicia outra saída.");
 if(cfgAntes!==JSON.stringify(s.config))throw Error("A configuração mudou em outra tela. Confere os limites e atualiza novamente.");
 if(!chaves().length)throw Error("Nenhuma quadra selecionada. Podes enviar apenas as duplas ou configurar outro território.");
 // A geração das quadras mantém a composição das duplas já sugeridas.
 const grupos=s.grupos;
 if(!grupos.length||grupos.some(g=>!g.manual&&!grupoSeguro(g.ids,s.d.pessoas)||g.ids.some(i=>!s.d.turno.presentes.includes(i))))throw Error("Confere as duplas antes de definir quadras.");
 const publicada=designacaoPublicada(s.d.turno),excedidas=quadrasExcedidas(grupos,chaves(),cap),base=ajustarAoLimite(grupos,chaves(),cap);
 const novos=publicada?distribuirPendentes(base,chaves(),cap):recalcularQuadras(grupos,chaves(),cap);
 const mudou=JSON.stringify(novos.map(g=>g.quadras))!==JSON.stringify(grupos.map(g=>g.quadras));
 if((publicada&&excedidas.length)||(!publicada&&mudou&&grupos.some(g=>g.quadras.length))){
  const rev=s.d.rev,cfg=JSON.stringify(s.config);
  const titulo=publicada?"Redistribuir quadras excedidas?":"Atualizar distribuição da prévia?";
  const texto=publicada?"Só as atribuições acima do novo limite serão reorganizadas. As demais duplas e quadras ficam como estão. Nada será enviado automaticamente.":"As quadras da prévia podem mudar para preencher cada uma até o limite, antes de passar à próxima. A composição das duplas será mantida. Nada será enviado.";
  if(!await confirmarAnotar(titulo,texto,publicada?"Gerar nova prévia":"Atualizar distribuição"))return;
  if(S!==s||rev!==s.d.rev||cfg!==JSON.stringify(s.config)){msg("A saída mudou. Confere antes de reorganizar.","des-quadras-aviso");return;}
 }
 const ok=await salvarPrevia(novos,"des-quadras-aviso");
 if(ok&&S===s){const faltam=s.grupos.filter(g=>!g.quadras.length).length;msg("Prévia gerada. "+(faltam? "Ainda há "+faltam+" dupla(s) sem quadra. Acrescenta território ou ajusta o limite.":"Todas as duplas têm quadra.")+" Nada foi enviado.","des-quadras-aviso");}
 }catch(e){if(S===s)msg(e.message,"des-quadras-aviso")}finally{if(S===s)estadoPrevia(s,false);else s.gerandoPrevia=false;}};
 el.querySelectorAll("[data-des-atribuicao]").forEach(b=>b.onchange=()=>{
 if(JSON.stringify(S.config)!==JSON.stringify(t.config||{})){b.checked=!b.checked;msg("Gera a prévia para salvar os limites e a seleção antes de ajustar os cards.","des-quadras-aviso");return;}
 const [i,q]=b.dataset.desAtribuicao.split("|"),gp=grupos[Number(i)],marcar=b.checked;
 const acima=marcar&&!gp.quadras.includes(q)&&grupos.filter(g=>g.quadras.includes(q)).length>=cap(q);
 const acao=()=>atualizar({acao:"ajustar_quadra",usuarios:gp.ids,quadra:q,marcar,exceder:acima});
 if(acima){b.checked=false;if(gp.quadras.length){msg("Só uma dupla ainda sem designação pode exceder o limite manualmente.");return;}
 confirmar({titulo:"Quadra no limite",rotulo:"Incluir dupla",texto:"A quadra ficará acima do limite definido. Confirmas a inclusão manual?",acao:acao});}
 else acao();
 });
 el.querySelectorAll("[data-des-editar]").forEach(b=>b.onclick=()=>{S.ui.edicao=Number(b.dataset.desEditar);previaDuplas($("des-pares"),d,grupos,S.ui,(gs,erro,troca)=>troca?executar({acao:"trocar_dupla",...troca}):msg(erro,"des-sortear-aviso"),"des");$("des-pares").scrollIntoView({block:"center"})});
 const enviar=(ids,somente=false)=>{if(!ids.length){msg("Sugere as duplas primeiro.","des-sortear-aviso");return;}const s=S,aviso=pendenciaEnvio(s.d,s.grupos,s.config,somente);if(aviso){msg(aviso,"des-envio-aviso");return;}
 const alvos=s.grupos.filter(g=>g.ids.some(id=>ids.includes(id))),sem=alvos.filter(g=>!g.quadras.length).length,rev=s.d.rev;
 confirmar({titulo:somente?"Designar somente pares?":sem?"Enviar duplas sem quadras?":"Enviar designação?",rotulo:somente||sem?"Enviar duplas":"Enviar",texto:somente?"Envia somente a composição dos pares. As quadras já entregues serão preservadas e as demais poderão ser enviadas depois.":sem?sem+" dupla(s) ainda não têm quadra. Queres enviar somente os nomes para elas? As demais receberão suas quadras. Podes complementar depois.":"A designação ficará disponível no Anotar dos participantes selecionados.",acao:async()=>{if(S!==s||s.d.rev!==rev){msg("A saída mudou. Confere antes de enviar.","des-envio-aviso");return false;}return atualizar({acao:"enviar",usuarios:ids,confirmar_sem_quadras:!!sem,somente_pares:somente},s);}})};
 $("des-apenas-pares").onclick=()=>enviar(grupos.flatMap(g=>g.ids),true);
 $("des-pares-territorio").onclick=()=>{if(!chaves().length){selecionarTerritorios();return;}if(grupos.some(g=>g.quadras.length)&&!pendenciaEnvio(S.d,S.grupos,S.config)){enviar(grupos.flatMap(g=>g.ids));return;}$("des-territorios-card").scrollIntoView({block:"start"});};
 $("des-enviar").onclick=()=>enviar(grupos.flatMap(g=>g.ids));
 el.querySelectorAll("[data-des-enviar]").forEach(b=>b.onclick=()=>enviar(grupos[Number(b.dataset.desEnviar)].ids));
 el.querySelectorAll("[data-des-link]").forEach(b=>b.onclick=()=>compartilharDesignacao(false,Number(b.dataset.desLink)));el.querySelectorAll("[data-des-qr]").forEach(b=>b.onclick=()=>compartilharDesignacao(true,Number(b.dataset.desQr)));
 el.querySelectorAll("[data-des-individual]").forEach(b=>b.onclick=()=>enviar([Number(b.dataset.desIndividual)]));
 el.querySelectorAll("[data-des-encerrar]").forEach(b=>b.onclick=()=>{confirmar({titulo:"Encerrar esta dupla?",rotulo:"Encerrar",texto:"A designação será retirada do Anotar desta dupla.",acao:async()=>atualizar({acao:"encerrar_grupo",usuarios:grupos[Number(b.dataset.desEncerrar)].ids})})});
 const busca=$("des-busca-dupla");busca.oninput=()=>{S.ui.buscaDupla=busca.value;filtrarDesignacoes();};filtrarDesignacoes();if(buscaAtiva)busca.focus({preventScroll:true});
 if($("des-incluir-atrasados"))$("des-incluir-atrasados").onclick=()=>abrirPendentes();
 if($("des-sortear-pendentes"))$("des-sortear-pendentes").onclick=sugerirAtrasados;
 el.querySelectorAll("[data-des-incluir]").forEach(b=>b.onclick=()=>abrirPendentes(Number(b.dataset.desIncluir)));
 $("des-marcar-atrasados").onclick=()=>{S.ui.aberto=true;montarPresenca($("des-presenca-lista"),"designacao",()=>S.d,executar,S.ui);$("des-presenca-lista").scrollIntoView({block:"start"});$("des-presenca-lista").querySelector("[data-pres-busca]")?.focus({preventScroll:true});};
 el.querySelectorAll("[data-des-localizar]").forEach(b=>b.onclick=()=>{const i=Number(b.dataset.desLocalizar),gp=S.grupos[i];S.ui.buscaDupla="";const n=gp?.quadras[0]?.split(":")[0];S.ui.verSemQuadra=!n;if(n)S.territorio=n;render();const card=el.querySelector('.des-territorio-grupo:not([hidden]) .des-active-card[data-des-grupo="'+i+'"]');if(card){if(!emConsulta(S))card.querySelector("details").open=true;card.scrollIntoView({block:"center"});}});
 if($("des-enviar-pendentes"))$("des-enviar-pendentes").onclick=()=>{const somente=!modoTerritorio(S.d.turno,S.config);enviar(idsParaEnviar(S.d.turno,S.grupos,somente),somente);};
 $("des-atualizar").onclick=()=>atualizar();
 async function encerrarDesignacao(){
  const s=S;await s.ui.fila;if(S!==s||s.ocupado||s.gerandoPrevia||!s.d.ativa||!s.d.gerencia||s.d.pode_encerrar===false||s.aba!=="gestao")return;const t=s.d.turno,rev=s.d.rev,id=s.d.id;if(s.piloto&&s.simulacao&&fecharSaidaTeste(s))return;const mesmaSaida=()=>{if(S===s&&s.d.ativa&&s.d.id===id&&s.d.rev===rev)return true;if(S===s)msg("A saída mudou. Confere e tenta novamente.");return false;};const nums=[...new Set([...(t.territorios_enviados||[]),...Object.values(t.recebidas||{}).flatMap(r=>(r.quadras||[]).map(q=>Number(q.split(":")[0])))])].filter(n=>s.d.territorios?.[n]).sort((a,b)=>a-b);
  if(!s.simulacao&&nums.length&&window.selecionarTrabalhoTerritorios){
    const dia=new Intl.DateTimeFormat("sv-SE",{timeZone:"America/Sao_Paulo"}).format(new Date(t.inicio*1000));
    const sel=await window.selecionarTrabalhoTerritorios(nums,dia,true);if(!sel||!mesmaSaida())return;
    await atualizar({acao:"encerrar",territorios_trabalhados:sel.numeros});
  }else if(await confirmarAnotar("Encerrar saída?","As designações deixarão de aparecer. O histórico permanece.","Encerrar")&&mesmaSaida())await atualizar({acao:"encerrar"});
 }
 if(estado.piloto||estado.novoFluxo)organizarPiloto(estado,el);
}

// Novo fluxo somente para o ambiente de teste Master. Usa as mesmas operações de simulação.
async function abrirPilotoNovo(eu){
 if(eu?.tipo!=="master")return;
 fechar();const pagina=$("designacao");pagina.classList.add("des-piloto-novo");$("des-titulo").textContent="Campo (teste)";$("des-minha").parentElement.hidden=true;
 const s=S={piloto:true,simulacao:true,tipo:"master",cid:eu.congregacao?.id,eu,aba:"gestao",ui:{piloto:true,etapa:1,aberto:true},config:{},grupos:[],limite:2};
 $("des-conteudo").textContent="Carregando ambiente de teste…";msg("");renderSimToolbar(s);
 try{
  const r=await fetch("/api/saidas/designacao/simulacao",{cache:"no-store"});if(!r.ok)throw Error("Teste exclusivo do Master.");const d=await r.json();if(S!==s)return;if(Number(d.congregacao)!==Number(s.cid))throw Error("Congregação indisponível.");
  s.baseSim=structuredClone(d.territorios);s.basePessoas=structuredClone(d.pessoas);novoTeste(s,s.baseSim);s.simData.turno.presentes=[];s.d=simVista(s);render();
  const m=await fetch("/api/territorios/dinamico",{cache:"no-store"});if(m.ok&&S===s){s.mapa=await m.json();render();}
 }catch(e){if(S===s){$("des-conteudo").textContent="";msg(e.message);}}
}
function iconeEtapa(i){const paths=['<circle cx="12" cy="6" r="3"/><path d="M5 20v-3a7 7 0 0 1 14 0v3"/><path d="m16 9 2 2 4-4"/>','<path d="M4 6h16M4 12h16M4 18h16"/><circle cx="8" cy="6" r="2" fill="white"/><circle cx="16" cy="12" r="2" fill="white"/><circle cx="10" cy="18" r="2" fill="white"/>','<rect x="5" y="4" width="14" height="17" rx="2"/><path d="m8 12 3 3 5-6"/>','<circle cx="12" cy="12" r="9"/><path d="M12 7v5l4 2"/>'];return '<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+paths[i]+'</svg>';}
function organizarPiloto(s,el){
 if(!s.novoFluxo&&(!s.simulacao||s.tipo!=="master"))return;
 const t=s.d.turno,grupos=s.grupos,publicada=designacaoPublicada(t),edicao=s.ui.editando,etapa=s.ui.etapa||(publicada?4:1),modo=s.ui.modo||modoInicialCampo(t,s.config);
 const $el=id=>el.querySelector("#"+id),make=(tag,cl,html="")=>{const a=document.createElement(tag);a.className=cl;if(html)a.innerHTML=html;return a;};
 const presentes=t.presentes.length,sem=pendentesDesignacao(s.d,grupos).length,semQ=grupos.filter(g=>!g.quadras.length).length,recebidos=grupos.flatMap(g=>g.ids.filter(id=>recebidaAtual(t,g,id))).length;
 const pendencia=$el("des-pendencias"),presenca=$el("des-presenca-lista").parentElement,config=$el("des-limite").closest(".nc-card"),territorios=$el("des-territorios-card"),previa=$el("des-pares"),tituloPrevia=$el("des-titulo-previa"),envio=$el("des-envio-aviso"),mapas=[...el.querySelectorAll(".des-territorio-grupo")],registro=el.querySelector(".saida-registros");
 const botao=(texto,fn,prim=true)=>{const b=make("button",prim?"nc-primario saida-largo":"ghost saida-largo");b.type="button";b.textContent=texto;b.onclick=fn;return b;};
 const irEtapa=async n=>{if(n===etapa||s.ocupado||s.ui.gerando)return;const alterou=JSON.stringify(s.config)!==JSON.stringify(t.config||{})||JSON.stringify(s.grupos)!==JSON.stringify(t.grupos||[]);if(alterou){if(!await confirmarAnotar("Sair desta etapa?","Há ajustes não salvos. Descartar somente esses ajustes?","Descartar ajustes"))return;if(S!==s)return;sincronizarDesignacao(s,s.d,false);}s.ui.etapa=n;s.ui.erroGeracao="";s.ui.buscaDupla="";s.ui.edicao=null;render();$("des-titulo").scrollIntoView({block:"start"});};
 const etapas=make("div","des-piloto-etapas saida-etapas saida-quatro-etapas");["Presença","Organizar","Conferir","Em andamento"].forEach((nome,i)=>{const b=make("button","",iconeEtapa(i)+'<span>'+nome+'</span>');b.type="button";b.setAttribute("aria-current",i+1===etapa?"step":"false");b.onclick=()=>irEtapa(i+1);etapas.append(b);});
 const palco=make("div","des-piloto-palco"),resumo=make("div","des-piloto-resumo saida-resumo",'<strong>'+({"1":"Quem está presente?","2":"Como vamos trabalhar?","3":"Conferir designação","4":"Saída em andamento"}[etapa])+'</strong>');
 resumo.append(botaoCardPresentes(()=>S===s?s.d:null,()=>publicada?(sem?sem+(sem===1?" presente sem dupla":" presentes sem dupla"):recebidos+" designados"):(grupos.length?grupos.length+(grupos.length===1?" grupo":" grupos"):"")));
 const stash=make("div","des-piloto-oculto");stash.hidden=true;for(const c of [...el.children])stash.append(c);el.append(etapas,resumo,palco,stash);etapas.hidden=false;
 const ajuda=cardAjudantes(()=>S===s?s.d:null,j=>atualizar(j,s));if(ajuda&&!publicada)resumo.after(ajuda);
 const acoes=make("div","des-piloto-acoes saida-proximos"),erroGeracao=avisoAcao("des-gerar-erro",s.ui.erroGeracao||"");
 const mostrarPresenca=()=>{palco.append(presenca);$el("des-sortear").hidden=true;$el("des-sortear-aviso").hidden=true;};
 const mostrarConfiguracao=(comMapas)=>{
  config.querySelector("h3").textContent="Configurar saída";config.querySelector(".nc-nota:not(.des-modo)")?.classList.add("des-piloto-validade");palco.append(config,territorios);territorios.querySelector("h3").textContent="Territórios selecionados";$el("des-distribuir").hidden=!publicada;$el("des-quadras-aviso").hidden=!publicada;$el("des-vagas-resumo").textContent="Capacidade: "+chaves().reduce((x,q)=>x+cap(q),0)+" grupos";territorios.querySelector("[data-des-sem]")?.classList.add("des-piloto-ocultar");
  if(comMapas)for(const m of mapas){m.classList.add("des-piloto-so-mapa");palco.append(m);}
 };
 if(etapa===1){
  mostrarPresenca();
  acoes.append($el("des-atualizar"),botao("Continuar",async()=>{await s.ui.fila;if(S!==s)return;if(!s.d.turno.presentes.length){msg("Marca pelo menos uma pessoa.","des-gerar-erro");return;}const incompletos=nomesPresentes(s.d).filter(p=>p.selecionado&&(!["H","M"].includes(p.grupo)||!faixas.includes(p.faixa)));if(incompletos.length){msg("Classifica os presentes antes de continuar: "+incompletos.map(p=>p.nome).join(", "),"des-gerar-erro");return;}msg("");irEtapa(2);}));
 }else if(etapa===2&&publicada){
  palco.append(make("p","nc-nota","As designações salvas são preservadas. Organiza somente os presentes ainda sem dupla."));
  if(sem){const b=$el("des-sortear-pendentes");if(b){b.textContent="Designar "+sem+(sem===1?" presente":" presentes");palco.append(b);}const incluir=$el("des-incluir-atrasados");if(incluir)palco.append(incluir);}
  else palco.append(make("p","nc-nota","Nenhum presente sem dupla."));
  const ajustar=$el("des-modo-edicao");if(ajustar)palco.append(ajustar);if(edicao)mostrarConfiguracao(false);
  acoes.append(botao("Em andamento",()=>irEtapa(4),false));
 }else if(etapa===2){
  const modos=make("div","des-piloto-modos saida-modos");for(const [v,n,desc] of [["pares","Somente duplas","Organizar companheiros, sem definir quadras."],["territorio","Duplas com território","Distribuir as duplas nas quadras disponíveis."]]){const b=make("button","",'<strong>'+n+'</strong><small>'+desc+'</small>');b.type="button";b.setAttribute("aria-pressed",String(v===modo));b.onclick=()=>{s.ui.modo=v;s.ui.erroGeracao="";if(v==="territorio")s.ui.verSemQuadra=false;render()};modos.append(b);}palco.append(modos);
  if(modo==="territorio")mostrarConfiguracao(true);
  const gerar=botao("Gerar designação",async()=>{
   if(s.ui.gerando)return;
   s.ui.gerando=true;gerar.disabled=true;msg("","des-gerar-erro");
   try{await s.ui.fila;if(S!==s)return;if(s.ocupado){msg("Aguarda a atualização das presenças e tenta novamente.","des-gerar-erro");return;}if(modo==="territorio"&&!chaves().length){msg("Seleciona pelo menos uma quadra, ou escolhe Somente duplas.","des-gerar-erro");return;}
    const idAtuais=s.grupos.flatMap(g=>g.ids),manter=s.grupos.length>0&&idAtuais.every(id=>s.d.turno.presentes.includes(id))&&s.grupos.every(g=>g.manual||grupoSeguro(g.ids,s.d.pessoas));
    if(s.grupos.length&&!manter)throw Error("A presença mudou. Volta à Presença para conferir as duplas antes de gerar.");
    let gs=manter?structuredClone(s.grupos):sugerir(s.d);if(modo==="pares"){s.config={};gs=gs.map(g=>({ids:g.ids,quadras:[],...(g.manual?{manual:true}:{})}));}else{const excedidas=quadrasExcedidas(gs,chaves(),cap);if(excedidas.length&&!await confirmarAnotar("Redistribuir quadras excedidas?","Apenas as atribuições que ultrapassaram o novo limite serão redistribuídas.","Gerar"))return;gs=manter&&!designacaoPublicada(s.d.turno)&&JSON.stringify(s.config)!==JSON.stringify(s.d.turno.config||{})?recalcularQuadras(gs,chaves(),cap):distribuirPendentes(ajustarAoLimite(gs,chaves(),cap),chaves(),cap);}
    if(S!==s)return;s.ui.etapa=3;s.ui.verSemQuadra=false;s.acaoPrevia="des-gerar-erro";const ok=await atualizar({acao:"previa",grupos:gs,config:s.config,preservar_duplas:!!manter&&modo==="territorio",pendentes_a2:gs.flatMap(g=>g.ids).length<s.d.turno.presentes.length},s);if(!ok){if(S!==s)return;s.ui.etapa=2;if(!s.ui.erroGeracao)s.ui.erroGeracao="Não foi possível gerar a designação. Confere a conexão e tenta novamente.";render();if($("des-gerar-erro"))mostrarErroAcao($("des-gerar-erro"),s.ui.erroGeracao);else msg(s.ui.erroGeracao);return;}s.ui.erroGeracao="";if(s.simulacao){s.simData.turno.modo_designacao=modo;s.d=simVista(s);}render();$("des-titulo").scrollIntoView({block:"start"});
   }catch(e){if(S===s)msg(e.message||"Não foi possível gerar a designação.","des-gerar-erro");}
   finally{s.ui.gerando=false;if(s.acaoPrevia==="des-gerar-erro")s.acaoPrevia=null;if(S===s&&$("des-gerar-designacao"))$("des-gerar-designacao").disabled=false;}
  });
  gerar.id="des-gerar-designacao";gerar.disabled=!!s.ui.gerando;acoes.append(botao("Voltar",()=>irEtapa(1),false),gerar);
 }else if(etapa===4&&!publicada){
  palco.append(make("p","nc-nota","Nenhuma designação enviada nesta saída."),botao("Conferir designação",()=>irEtapa(3)));
 }else if(etapa===3&&!grupos.length){
  palco.append(make("p","nc-nota","Nenhuma prévia gerada. Organiza os presentes para gerar a designação."),botao("Organizar presentes",()=>irEtapa(2)));
 }else{
  const busca=pendencia.querySelector(".des-busca-grupo"),buscaResumo=$el("des-busca-resumo");
  if(publicada&&etapa===3){
   const sec=make("section","saida-previa-conferencia");sec.append(tituloPrevia,make("p","nc-nota","Toca no lápis para editar manualmente uma dupla ou trio."),previa);const erro=avisoAcao("des-previa-troca-erro");sec.append(erro);
   previaDuplas(previa,s.d,s.grupos,s.ui,async(gs,erroTroca,troca)=>{if(!troca){mostrarErroAcao(erro,erroTroca);return;}s.ui.editando=true;if(!await atualizar({acao:"trocar_dupla",...troca},s))mostrarErroAcao($("des-previa-troca-erro"),$("des-msg")?.textContent||"Não foi possível trocar.");},"des");
   palco.append(sec);const send=$el("des-enviar-pendentes");if(send){send.textContent="Enviar designações pendentes";palco.append(send);}acoes.append(botao("Em andamento",()=>irEtapa(4),false));palco.append(acoes);return;
  }
  if(publicada){
   const send=$el("des-enviar-pendentes");if(send){send.textContent="Enviar designações pendentes";palco.append(send);}
   if(sem){const b=$el("des-sortear-pendentes");if(b){b.textContent="Designar "+sem+(sem===1?" presente":" presentes");b.classList.add("saida-largo");palco.append(b);}}
   const marcar=$el("des-marcar-atrasados");palco.append(presenca);$el("des-sortear").hidden=true;$el("des-sortear-aviso").hidden=true;marcar.hidden=true;
   const opcoes=make("details","saida-opcoes","<summary>Outras opções</summary>");opcoes.open=!!s.ui.opcoes||!!edicao;opcoes.ontoggle=()=>{s.ui.opcoes=opcoes.open;};if(ajuda)opcoes.append(ajuda);
   const incluir=$el("des-incluir-atrasados");if(incluir)opcoes.append(incluir);
   opcoes.append($el("des-atualizar"));palco.append(opcoes);const ajustes=make("div","des-saida-ajustes");ajustes.append($el("des-modo-edicao"));palco.append(ajustes);
   if(edicao)mostrarConfiguracao(false);
   if(!edicao){if(modoTerritorio(t,s.config))palco.append(territorios);else mapas.forEach(m=>{if(m.dataset.desGrupoTerritorio==="sem")m.querySelector("h3").textContent="Duplas designadas";});$el("des-distribuir").hidden=true;$el("des-vagas-resumo").hidden=true;$el("des-quadras-aviso").hidden=true;}
  }else{if(modo==="territorio"&&semQ){const aviso=make("div","des-piloto-alerta",'<strong>'+semQ+' grupo(s) sem quadra</strong><span>Acrescenta território ou envia somente os nomes para esses grupos.</span>');aviso.append(botao("Ajustar territórios",()=>irEtapa(2),false));palco.append(aviso);}territorios.querySelector("h3").textContent="Conferir grupos";palco.append(territorios);$el("des-distribuir").hidden=modo!=="territorio";$el("des-vagas-resumo").hidden=modo!=="territorio";$el("des-quadras-aviso").hidden=modo!=="territorio";}
  if(!publicada&&sem){const faltando=pendentesDesignacao(s.d,grupos);const aviso=make("div","des-piloto-alerta","<strong>"+sem+" presente(s) sem dupla</strong><span>Os grupos anteriores ficam preservados. Sugere novos grupos ou inclui os presentes manualmente.</span>");aviso.append(make("span","",esc(faltando.map(p=>p.nome).join(", "))),botao("Sugerir duplas dos pendentes",()=>sugerirAtrasados(),true),botao("Incluir presentes sem dupla",()=>abrirPendentes(),false));palco.append(aviso);}
  if(!publicada&&modo==="pares")territorios.hidden=true;
  const ferramentas=make("div","saida-listas-ferramentas saida-ferramentas-compactas");const consultar=botao("Ver como publicador",()=>visualizarPublicador(s),false);consultar.setAttribute("aria-label","Ver como publicador");consultar.title="Ver como publicador";consultar.classList.add("saida-consultar");consultar.innerHTML='<svg width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6z"/><circle cx="12" cy="12" r="2.5"/></svg>';ferramentas.append(busca,consultar);palco.append(ferramentas,buscaResumo,envio);if(!publicada)envio.textContent=pendenciaEnvio(s.d,s.grupos,s.config,modo==="pares")||"Confere os nomes e as quadras antes de enviar. Nada foi enviado.";else if(!modoTerritorio(t,s.config))envio.textContent="";
  if(!publicada){
   const sec=make("section","saida-previa-conferencia");sec.append(tituloPrevia,make("p","nc-nota","Toca no lápis ao lado de uma dupla para trocar participantes antes de enviar."),previa);
   const erroTroca=avisoAcao("des-previa-troca-erro");sec.append(erroTroca);
   previaDuplas(previa,s.d,s.grupos,s.ui,async(gs,erro,troca)=>{
    if(!troca){mostrarErroAcao(erroTroca,erro);return;}
    if(!await atualizar({acao:"trocar_dupla",...troca},s))mostrarErroAcao($("des-previa-troca-erro"),$("des-msg")?.textContent||"Não foi possível trocar. Confere a saída e tenta novamente.");
   },"des");
   palco.append(sec);
  }
  const acoesIndividuais=!publicada&&modo==="pares"&&mapas.length?make("details","nc-card saida-acoes-individuais","<summary>Outras ações das duplas</summary>"):null;
  if(acoesIndividuais)palco.append(acoesIndividuais);
  for(const m of mapas){(acoesIndividuais||palco).append(m);for(const c of m.querySelectorAll(".des-active-card")){
    const i=Number(c.dataset.desGrupo),g=grupos[i],cont=c.querySelector(".nc-contagem-lista"),nota=c.querySelector(".nc-nota"),acoesGrupo=c.querySelector(".nc-rodape-lista"),ind=c.querySelector(".des-envios");
    if(cont)cont.textContent=g.ids.length===3?"Trio":g.ids.length===1?"Individual":"Dupla";if(nota)nota.textContent=publicada?"Enviado "+g.ids.filter(id=>recebidaAtual(t,g,id)).length+"/"+g.ids.length:"";
    const menu=make("details","des-piloto-grupo-acoes","<summary>Ações da dupla</summary>");menu.append(acoesGrupo,ind);c.append(menu);for(const b of c.querySelectorAll("[data-des-editar]"))b.onclick=()=>{s.ui.edicao=i;render();const p=$el("des-pares");p.scrollIntoView({block:"center"});};
    if(!publicada||edicao){const b=botao("Trocar participante",()=>{s.ui.edicao=i;render();$el("des-pares").scrollIntoView({block:"center"});},false);b.classList.add("des-piloto-troca");c.querySelector(".nc-top").after(b);}
   }}
  if(publicada&&s.ui.edicao!=null&&!emConsulta(s)){const i=s.ui.edicao,card=[...el.querySelectorAll('.des-active-card[data-des-grupo="'+i+'"]')].find(c=>!c.closest(".des-territorio-grupo").hidden);if(card){previa.classList.add("des-piloto-trocar");previa.style.setProperty("--editar",String(i));[...previa.children].forEach((c,k)=>c.hidden=k!==i);card.append(previa);}}
  if(registro)palco.append(registro);
  if(!publicada)acoes.append(botao("Voltar",()=>irEtapa(2),false),botao("Enviar designações",()=>{if(modo==="pares")$el("des-apenas-pares").click();else $el("des-enviar").click();}));
 }
 if(acoes.childElementCount){if(etapa===1||etapa===2){acoes.lastElementChild.setAttribute("aria-describedby",erroGeracao.id);acoes.append(erroGeracao);}palco.append(acoes);}
 const idsClassificar=()=>publicada?pendentesDesignacao(s.d,s.grupos).map(p=>p.id):s.d.turno?.presentes||[];
 const classificar=avisoClassificacao(()=>S===s?s.d:null,idsClassificar,async j=>{
  if(S!==s||!s.d.ativa)throw Error("A saída mudou. Abre novamente.");
  s.ui.erroGeracao="";const req=s.simulacao?j:{acao:"classificar_lote",classificacoes:[{usuario:j.usuario,grupo:j.grupo,faixa:j.faixa}]};if(!await atualizar(req,s))throw Error($("des-msg")?.textContent||"Aguarda a atualização e tenta novamente.");
 });
 if(classificar){if(etapa===1||etapa===2)acoes.append(classificar);else palco.prepend(classificar);}

}

function simVista(s){
 const d=structuredClone(s.simData),t=d.turno,id=s.simUid;
 d.simulacao=true;d.gerencia=true;d.ativa=!!t&&!t.encerrada;d.id=d.ativa?t.id:null;d.expira=d.ativa?t.expira:null;d.encerramento_manual=!!d.ativa;
 d.presente=!!t?.presentes.includes(id);d.recebida=d.ativa?t.recebidas[id]||null:null;
 if(d.recebida){d.recebida.nomes=d.recebida.ids.map(i=>d.pessoas.find(p=>p.id===i).nome);d.recebida.companhias_quadra=companhiasSim(t,d.recebida,d.pessoas);d.recebida.grupos_territorio=gruposTerritorioSim(t,d.recebida,d.pessoas);d.recebida.modo_saida=t.modo_designacao||"pares";}
 d.em_trabalho_ids=d.ativa?Object.keys(t.recebidas).map(Number):[];d.em_trabalho=d.em_trabalho_ids.includes(id);
 d.saida_registrada=[...(t?.saidas_registradas||[])].reverse().find(r=>r.id===id&&!r.retornou)||null;
 return d;
}
function simularAcao(s,j){
 if(!s.simulacao)throw Error("Teste indisponível.");
 if(!j)return simVista(s);
 const d=s.simData,t=d.turno,uid=j.usuario??s.simUid,agora=Date.now()/1000;
 if(t&&!t.encerrada)t.quadras_enviadas=quadrasEnviadasTeste(t);
 if(j.acao==="iniciar"){d.turno={id:"teste-"+agora,horas:8,encerramento_manual:true,expira:253402214400,presentes:[],grupos:[],config:{},recebidas:{},saidas_registradas:[]};}
 else if(j.acao==="novo"){const nome=String(j.nome||"").trim();if(!nome)throw Error("Informe o nome.");d.pessoas.push({id:Math.min(0,...d.pessoas.map(p=>p.id))-1,nome,tipo:"publicador",vinculo:j.vinculo,grupo:"",faixa:"",entra:false});}
 else if(j.acao==="classificar"){const p=d.pessoas.find(p=>p.id===uid);if(!p||!["H","M"].includes(j.grupo)||!faixas.includes(j.faixa))throw Error("Confere a classificação.");p.grupo=j.grupo;p.faixa=j.faixa;t.grupos=t.grupos.filter(g=>!g.ids.includes(uid));}
 else if(!t||t.encerrada)throw Error("Inicia a saída de teste.");
 else if(j.acao==="presenca"){
  if(j.presente){if(!t.presentes.includes(uid))t.presentes.push(uid);const r=[...t.saidas_registradas].reverse().find(x=>x.id===uid&&!x.retornou);if(r){r.retornou=agora;if(grupoSeguro(r.ids,d.pessoas)&&r.quando>(t.reiniciada_em||0)&&r.ids.every(i=>t.presentes.includes(i))&&!t.grupos.some(g=>g.ids.some(i=>r.ids.includes(i)))){const gp={ids:r.ids,quadras:r.quadras};t.grupos.push(gp);for(const i of r.recebidos)t.recebidas[i]={...gp,revisar:false};}}}
  else{const gp=t.grupos.find(g=>g.ids.includes(uid));if(gp&&Object.keys(t.recebidas).some(i=>gp.ids.includes(Number(i)))){if(!j.confirmar_saida)throw Error("Confirma a retirada.");t.saidas_registradas.push({id:uid,quando:agora,observacao:j.observacao||"",ids:[...gp.ids],quadras:[...gp.quadras],recebidos:gp.ids.filter(i=>t.recebidas[i])});for(const i of gp.ids)if(t.recebidas[i])t.recebidas[i].revisar=true;delete t.recebidas[uid];}t.presentes=t.presentes.filter(i=>i!==uid);t.grupos=t.grupos.filter(g=>!g.ids.includes(uid));}
 }
 else if(j.acao==="previa"){
  const ids=j.grupos.flatMap(g=>g.ids);if((j.preservar_duplas?JSON.stringify(j.grupos.map(g=>g.ids))!==JSON.stringify(t.grupos.map(g=>g.ids)):!j.pendentes_a2&&ids.length!==t.presentes.length)||new Set(ids).size!==ids.length||ids.some(i=>!t.presentes.includes(i))||j.grupos.some(g=>!g.manual&&!grupoSeguro(g.ids,d.pessoas)))throw Error("Confere os presentes e as duplas.");if(j.preservar_duplas)t.modo_designacao="territorio";
  const cap={};for(const [n,c] of Object.entries(j.config)){if(!d.territorios[n]||!Number.isInteger(c.limite)||c.limite<1||c.limite>20||c.quadras.some(q=>!Number.isInteger(q)||q<1||q>d.territorios[n])||Object.entries(c.limites||{}).some(([q,l])=>String(Number(q))!==q||!Number.isInteger(Number(q))||Number(q)<1||Number(q)>d.territorios[n]||!Number.isInteger(l)||l<0||l>20))throw Error("Confere as quadras e os limites.");for(const q of c.quadras){const l=capacidade(j.config,n+":"+q);if(l===0)throw Error("Quadra com limite zero deve ficar fora da saída.");cap[n+":"+q]=l;}}
  for(const [q,n] of Object.entries(cap))if(j.grupos.filter(g=>g.quadras.includes(q)&&!g.excessos?.includes(q)).length>n)throw Error("Limite de duplas excedido.");
  if(j.grupos.some(g=>g.quadras.some(q=>!cap[q])))throw Error("Quadra indisponível.");
  t.config=structuredClone(j.config);t.grupos=structuredClone(j.grupos);
 }
 else if(j.acao==="trocar_dupla"){const a=t.grupos.findIndex(g=>g.ids.includes(j.participante)),b=t.grupos.findIndex(g=>g.ids.includes(j.com));if(a<0||a===b||!t.presentes.includes(j.com)||JSON.stringify(t.grupos[a].ids)!==JSON.stringify(j.grupo_a)||JSON.stringify(t.grupos[b]?.ids||[])!==JSON.stringify(j.grupo_b))throw Error("Confere as duplas.");const afetados=[...t.grupos[a].ids,...(t.grupos[b]?.ids||[])];if(afetados.some(i=>t.recebidas[i])&&!j.confirmar_publicadas)throw Error("Confirma a troca das duplas enviadas.");if(j.manual){t.grupos[a].ids=t.grupos[a].ids.map(i=>i===j.participante?j.com:i);t.grupos[a].manual=true;if(b>=0){t.grupos[b].ids=t.grupos[b].ids.map(i=>i===j.com?j.participante:i);t.grupos[b].manual=true;}}else if(!trocar(t.grupos,d.pessoas,a,j.participante,j.com))throw Error("Troca inválida.");afetados.forEach(i=>delete t.recebidas[i]);}
 else if(j.acao==="sugerir_pendentes"){
  const ids=j.grupos.flatMap(g=>g.ids),ocupados=t.grupos.flatMap(g=>g.ids);
  if(!ids.length||new Set(ids).size!==ids.length||ids.some(id=>!t.presentes.includes(id)||ocupados.includes(id))||j.grupos.some(g=>!grupoSeguro(g.ids,d.pessoas)))throw Error("Confere os pendentes.");
  const usados={};t.grupos.forEach(g=>g.quadras.forEach(q=>usados[q]=(usados[q]||0)+1));
  for(const g of j.grupos){for(const k of g.quadras){const [n,q]=k.split(":");if(!t.config[n]?.quadras.includes(Number(q))||(usados[k]||0)>=capacidade(t.config,k))throw Error("Quadra sem vaga.");usados[k]=(usados[k]||0)+1;}}
  t.grupos.push(...structuredClone(j.grupos));
 }
 else if(j.acao==="incluir_pendentes"){
  const ids=j.usuarios,g=j.grupo.length?t.grupos.find(x=>JSON.stringify(x.ids)===JSON.stringify(j.grupo)):null;
  if(j.grupo.length&&!g||!ids.length||new Set(ids).size!==ids.length||ids.some(i=>!t.presentes.includes(i)||t.grupos.some(x=>x.ids.includes(i)))||[...(g?.ids||[]),...ids].length>3||!grupoSeguro([...(g?.ids||[]),...ids],d.pessoas))throw Error("Confere participantes e grupo.");
  if(j.quadra){const [n,q]=j.quadra.split(":");if(g?.quadras.length||!t.config[n]?.quadras.includes(Number(q))||t.grupos.filter(x=>x.quadras.includes(j.quadra)).length>=capacidade(t.config,j.quadra))throw Error("Quadra sem vaga.");}
  if(g){if(g.ids.some(i=>t.recebidas[i])&&!j.confirmar_publicadas)throw Error("Confirma alteração do grupo enviado.");g.ids.forEach(i=>delete t.recebidas[i]);g.ids.push(...ids);if(j.quadra)g.quadras=[j.quadra];}
  else t.grupos.push({ids:[...ids],quadras:j.quadra?[j.quadra]:[]});
  if(j.quadra)t.modo_designacao="territorio";
 }
 else if(j.acao==="ajustar_quadra"){const gp=t.grupos.find(g=>JSON.stringify(g.ids)===JSON.stringify(j.usuarios));if(!gp)throw Error("Dupla não encontrada.");if(j.marcar){if(!gp.quadras.includes(j.quadra)){const [n,q]=j.quadra.split(":");if(!t.config[n]?.quadras.includes(Number(q)))throw Error("Quadra indisponível.");const cheia=t.grupos.filter(g=>g.quadras.includes(j.quadra)).length>=capacidade(t.config,j.quadra);if(cheia&&(gp.quadras.length||j.exceder!==true))throw Error("Quadra no limite.");gp.quadras.push(j.quadra);t.modo_designacao="territorio";if(cheia)(gp.excessos??=[]).push(j.quadra);}}else {gp.quadras=gp.quadras.filter(q=>q!==j.quadra);if(gp.excessos)gp.excessos=gp.excessos.filter(q=>q!==j.quadra);}}
 else if(j.acao==="enviar"){
  for(const gp of t.grupos.filter(g=>g.ids.some(i=>j.usuarios.includes(i)))){
   if(!gp.quadras.length&&!j.somente_pares&&!j.confirmar_sem_quadras)throw Error("Confirma o envio sem quadras.");
   for(const i of gp.ids.filter(i=>j.usuarios.includes(i))){if(j.somente_pares&&recebidaAtual(t,gp,i)&&t.recebidas[i].quadras.length)continue;t.recebidas[i]={ids:[...gp.ids],quadras:j.somente_pares?[]:[...gp.quadras],revisar:false,quantidades:structuredClone(d.territorios)};}
  }
  t.publicada_em??=agora;
  if(!j.somente_pares&&t.grupos.some(g=>g.quadras.length&&g.ids.some(i=>j.usuarios.includes(i))))t.modo_designacao="territorio";
  else if(j.somente_pares&&t.grupos.flatMap(g=>g.ids).every(i=>j.usuarios.includes(i))&&!Object.values(t.recebidas).some(r=>r.quadras.length))t.modo_designacao="pares";
 }
 else if(j.acao==="encerrar_grupo"){t.grupos=t.grupos.filter(g=>JSON.stringify(g.ids)!==JSON.stringify(j.usuarios));t.presentes=t.presentes.filter(i=>!j.usuarios.includes(i));j.usuarios.forEach(i=>delete t.recebidas[i]);}
 else if(j.acao==="reiniciar"){if(j.confirmar_reinicio!==true)throw Error("Confirma o reinício.");t.reiniciada_em=agora;t.grupos=[];t.config={};t.recebidas={};delete t.modo_designacao;delete t.publicada_em;}
 else if(j.acao==="encerrar"){
  if(s.piloto&&quadrasEnviadasTeste(t).length)d.cobertura=fecharCoberturaTeste(d.cobertura||{},t,d.territorios,j.cobertura||{},agora);
  t.encerrada=true;
 }
 else throw Error("Ação não disponível no teste.");
 if(d.turno){d.turno.quadras_enviadas=quadrasEnviadasTeste(d.turno);if(s.piloto){
   const h=d.historico_designacoes??=[],atuais=d.turno.encerrada?{}:d.turno.recebidas;
   for(const r of h.filter(x=>x.ate===null)){const atual=atuais[r.usuario];if(r.saida!==d.turno.id||!atual||atual.revisar||JSON.stringify(atual.quadras)!==JSON.stringify(r.quadras))r.ate=agora;}
   for(const [usuario,r] of Object.entries(atuais)){if(r.revisar||h.some(x=>x.ate===null&&x.usuario===Number(usuario)&&x.saida===d.turno.id))continue;h.push({usuario:Number(usuario),saida:d.turno.id,inicio:agora,ate:null,quadras:[...r.quadras]});}
 }}
 d.rev++;return simVista(s);
}
function novoTeste(s,territorios,continuar=false){
 const anterior=continuar?s.simData:null;
 const agora=Date.now()/1000,ps=structuredClone(s.basePessoas);
 const classificados=ps.filter(p=>["H","M"].includes(p.grupo)&&faixas.includes(p.faixa));
 let iniciais=classificados.slice(0,34);
 // A default test selection must not strand minors without eligible adults.
 for(const grupo of ["H","M"]){
  const locais=iniciais.filter(p=>p.grupo===grupo),adultos=locais.filter(p=>!menor(p)).length,necessarios=locais.reduce((n,p)=>n+(p.faixa==="Criança"?2:p.faixa==="Adolescente"?1:0),0);
  if(necessarios>adultos)iniciais=iniciais.filter(p=>p.grupo!==grupo||!menor(p));
 }
 s.simData={rev:0,territorios:structuredClone(territorios),pessoas:ps,historico:[],cobertura:anterior?.cobertura||{},registros_teste:anterior?.registros_teste||[],historico_designacoes:anterior?.historico_designacoes||[],turno:{id:"teste-"+agora+"-"+Math.random().toString(36).slice(2,8),inicio:agora,horas:8,encerramento_manual:true,expira:253402214400,presentes:iniciais.map(p=>p.id),grupos:[],config:{},recebidas:{},saidas_registradas:[]}};
 s.config={};s.grupos=[];s.territorio="";s.ui=s.piloto?{piloto:true,aberto:true,etapa:1,modo:"territorio"}:{};s.simUid=iniciais[0]?.id??ps[0]?.id;s.aba="gestao";s.d=simVista(s);s.quantidades=structuredClone(territorios);
}
function ligarAbas(s){
 $("des-minha").onclick=()=>{if(S===s){s.aba="minha";if(s.simulacao)s.d=simVista(s);render()}};
 $("des-gerenciar").onclick=()=>{if(S===s){s.aba="gestao";render()}};
}
async function iniciarSimulacao(s){
 if(S!==s||s.tipo!=="master"||s.simulacao)return;
 try{
  const r=await fetch("/api/saidas/designacao/simulacao",{cache:"no-store"});if(!r.ok)throw Error("Teste exclusivo do Master.");
  const d=await r.json();if(S!==s||Number(d.congregacao)!==Number(s.cid))return;
  clearInterval(timer);const teste=S={simulacao:true,tipo:"master",cid:s.cid,eu:s.eu,mapa:s.mapa,baseSim:structuredClone(d.territorios),basePessoas:structuredClone(d.pessoas),limite:2};novoTeste(teste,teste.baseSim);ligarAbas(teste);msg("");render();
  if(!teste.mapa){const m=await fetch("/api/territorios/dinamico",{cache:"no-store"});if(m.ok&&S===teste){teste.mapa=await m.json();render();}}
 }catch(e){msg(e.message);}
}
function renderSimToolbar(s){
 const box=$("des-simulacao");if(!box)return;
 box.hidden=s.tipo!=="master";if(box.hidden){box.replaceChildren();return;}
 if(s.piloto){box.innerHTML='<div class="des-piloto-faixa"><strong>AMBIENTE DE TESTE</strong><span>Nada é salvo ou enviado.</span><a class="saida-sair-teste" href="#/designacao">Sair do teste</a></div>';box.querySelector('a').onclick=e=>{e.preventDefault();window.ir?.('designacao',true);};return;}
 if(!s.simulacao&&s.novoFluxo){box.hidden=true;box.replaceChildren();return;}
  if(!s.simulacao){box.innerHTML=btn("des-testar","Ambiente de teste (Master)");$("des-testar").onclick=()=>iniciarSimulacao(s);return;}
 box.innerHTML='<div class="nc-card" style="background:#fff0dc"><strong>SIMULAÇÃO · somente Master</strong><p class="nc-nota">Nomes, classificações e mapas reais em uma cópia temporária. Presenças, alterações e envios são apenas testes. Ao sair, tudo é descartado.</p>'+btn("des-reiniciar-teste","Reiniciar teste")+btn("des-sair-teste","Voltar ao Campo")+(s.aba==="minha"?'<label>Visualizar como participante<select id="des-sim-usuario">'+s.d.pessoas.map(p=>op(p.id,p.nome,s.simUid)).join("")+'</select></label>':"")+'</div>';
 $("des-reiniciar-teste").onclick=async()=>{if(await confirmarAnotar("Reiniciar teste?","Somente os dados fictícios deste teste serão descartados.","Reiniciar")&&S===s){novoTeste(s,s.baseSim);msg("");render();}};
 $("des-sair-teste").onclick=()=>abrir(s.eu,true);if($("des-sim-usuario"))$("des-sim-usuario").onchange=e=>{s.simUid=Number(e.target.value);s.d=simVista(s);render();};
}
async function abrir(eu,suprimirRetomar=false){

 limparAcoesTopo();clearInterval(timer);$("designacao").classList.remove("des-piloto-novo");$("des-titulo").textContent="Campo";const novoFluxo=["master","admin","dirigente"].includes(eu.tipo);$("designacao").classList.toggle("des-piloto-novo",novoFluxo);const s=S={novoFluxo,aba:!window.anotarDesignacaoMinha&&["master","admin","dirigente"].includes(eu.tipo)?"gestao":"minha",ui:{},cid:eu.congregacao?.id,tipo:eu.tipo,eu,suprimirRetomar,config:{},grupos:[],limite:2};seq++;window.anotarDesignacaoMinha=false;
 ligarAbas(s);if($("des-simulacao")){$("des-simulacao").hidden=true;$("des-simulacao").replaceChildren();}
 $("des-conteudo").textContent="Carregando…";msg("");
 await atualizar();if(S!==s)return;
 try{const r=await fetch("/api/territorios",{cache:"no-store"}),t=await r.json();if(S!==s)return;s.quantidades=t.quadras||{};if(t.dinamico){const m=await fetch("/api/territorios/dinamico",{cache:"no-store"});if(m.ok&&S===s)s.mapa=await m.json();}render()}catch{}
 timer=setInterval(async()=>{if(S!==s||s.ocupado||$("designacao").hidden)return;try{const d=await api("designacao");if(S!==s||s.ocupado||d.rev<s.d?.rev||d.rev===s.d?.rev&&d.ativa===s.d?.ativa)return;if(!d.gerencia){sincronizarDesignacao(s,d,false);s.aba="minha";render()}else if(s.aba==="minha"){sincronizarDesignacao(s,d,true);render()}else if(!s.ui.novo&&!s.ui.editar&&(JSON.stringify(s.config)===JSON.stringify(s.d?.turno?.config||{})||d.id===s.d?.id&&JSON.stringify(d.turno?.config||{})===JSON.stringify(s.d?.turno?.config||{}))){sincronizarDesignacao(s,d,true);preservar($("des-conteudo"),render,".saida-lista-presentes")}else msg("A saída mudou. Toca em Atualizar para conferir as presenças.")}catch{}},12000);
}
function fechar(){clearInterval(timer);S=null;seq++;limparAcoesTopo();if($("des-conteudo"))$("des-conteudo").replaceChildren();if($("des-simulacao")){$("des-simulacao").hidden=true;$("des-simulacao").replaceChildren();}}
// A configuração definitiva do mapa é separada da simulação, somente Master no piloto.
function abrirConfigQuadras(id,conta,cid,numero,aoSalvar=null){
 const raiz=$(id);if(!raiz)return;
 const token=(raiz._quadrasToken||0)+1;raiz._quadrasToken=token;
 raiz.replaceChildren();raiz.hidden=true;
 if(!["master","admin","dirigente"].includes(conta?.tipo)||!Number.isInteger(Number(cid))||Number(cid)<1||!Number.isInteger(Number(numero))||Number(numero)<1)return;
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
    const d=await r.json();
    if(!r.ok)throw Error(d.erro||"Não foi possível salvar.");
    // Notify the visible territory mosaic only after the real server confirms.
    window.dispatchEvent(new CustomEvent("anotar-quadras-alteradas",{detail:{cid:Number(cid),numero:Number(numero),quantidade:d.quantidade}}));
    if(!atual())return;
    dados=d;editando=false;render("Quantidade salva. Será usada na Designação.");if(aoSalvar)aoSalvar(d.quantidade);
   }catch(e){if(atual())render(e.message||"Não foi possível salvar.");}
   finally{ocupado=false;}
  };
 }
 fetch(url,{cache:"no-store"}).then(async r=>{const d=await r.json();if(!r.ok)throw Error(d.erro||"Quadras indisponíveis.");return d;}).then(d=>{if(!atual())return;dados=d;render();}).catch(()=>{if(atual())raiz.textContent="Não foi possível carregar a configuração de quadras.";});
}
window.anotarQuadrasConfig={abrir:abrirConfigQuadras};
let atalhoSeq=0,atalhoTimer=null;
async function atualizarAtalho(eu){
 clearInterval(atalhoTimer);const seq=++atalhoSeq,b=$("des-atalho-registro");if(!b)return;b.hidden=true;
 if(!eu||!navigator.onLine)return;
 const check=async()=>{try{const d=await api("designacao");if(seq!==atalhoSeq||$("registrar").hidden)return;b.hidden=!d.ativa||(!d.presente&&!d.recebida&&(d.outra_saida_ativa||d.presente_outra_saida));b.classList.remove("des-atalho-presenca");if(d.recebida||d.presente)b.textContent=d.recebida?"Ver minha designação":"Aguardando designação - consultar";else b.textContent="Abrir Campo";}catch{if(seq===atalhoSeq)b.hidden=true;}};
 b.onclick=()=>{window.anotarDesignacaoMinha=true;window.ir?.("designacao",true);};await check();if(seq===atalhoSeq)atalhoTimer=setInterval(check,12000);
}
window.designacaoAtalho=atualizarAtalho;window.designacaoFecharAtalho=()=>{++atalhoSeq;clearInterval(atalhoTimer);if($("des-atalho-registro"))$("des-atalho-registro").hidden=true;};
window.designacaoAbrir=abrir;window.designacaoFechar=fechar;window.designacaoPilotoAbrir=abrirPilotoNovo;
window.AnotarSaidas={iconeEtapa,rotuloA2,api,montarPresenca,previaDuplas,sugerir,trocar,btn,esc,dataHora,presencaComConfirmacao,registroSaida,reciboSaida,rotuloPresenca,statusSaida,textoPresentes,cardAjudantes,botaoCardPresentes,botaoListaPresenca,atualizarBotaoListaPresenca,botaoTurno,presencaFechadaHTML,avisoAcao,mostrarErroAcao,faltamClassificar,avisoClassificacao,incluirPendentesLocal,proporPendentes,grupoSeguro};
async function abrirPublica(){
 const alvo=$("des-publico");if(!alvo)return;
 const token=location.hash.slice(1);let urls=[],timer=null,ocupado=false,versao="";
 const liberar=()=>{urls.forEach(x=>URL.revokeObjectURL(x));urls=[]};
 const consulta=async(j={})=>fetch("/api/saidas/designacao/externo",{method:"POST",credentials:"omit",cache:"no-store",headers:{"Content-Type":"application/json"},body:JSON.stringify({token,...j})});
 async function carregar(){
  if(ocupado)return;ocupado=true;
  try{
   const r=await consulta();if(!r.ok)throw Error(r.status===404?"Este link venceu ou a designação foi alterada. Pede um novo ao dirigente.":"Não foi possível abrir a designação.");
   const d=await r.json();const chave=JSON.stringify(d);
   if(versao!==chave){
    liberar();versao=chave;S={publico:true,cid:d.congregacao,mapa:d.mapa,quantidades:d.quantidades};
    alvo.innerHTML='<article class="nc-card"><h2>'+esc(d.nomes.join(" | "))+'</h2><p class="nc-nota">Até '+esc(dataHora(d.expira))+'</p>'+Object.entries(atribuidas(d)).map(([n,qs])=>'<div class="des-publico-territorio"><p class="nc-nota">Quadra'+(qs.length===1?'':'s')+' '+qs.join(", ")+'</p>'+mapaBloco(Number(n),qs,d.quantidades[n])+'</div>').join("")+'<p>Combina as anotações com teu companheiro ou dirigente.</p></article>';
    for(const img of alvo.querySelectorAll("[data-mapa-publico]")){
     const m=await consulta({acao:"mapa",numero:Number(img.dataset.mapaPublico)});
     if(m.ok){const u=URL.createObjectURL(await m.blob());urls.push(u);img.src=u}else img.replaceWith(document.createTextNode("Mapa indisponível."));
    }
   }
   clearTimeout(timer);timer=setTimeout(carregar,Math.max(1000,Math.min(15000,d.expira*1000-Date.now()+100)));
  }catch(e){liberar();versao="";alvo.textContent=e.message||"Designação indisponível.";clearTimeout(timer);timer=setTimeout(carregar,15000)}
  finally{ocupado=false}
 }
 if(!/^[A-Za-z0-9_-]{43}$/.test(token)){alvo.textContent="Link inválido. Pede um novo ao dirigente.";return}
 await carregar();window.addEventListener("pagehide",()=>{clearTimeout(timer);liberar()});window.addEventListener("pageshow",e=>{if(e.persisted){versao="";carregar()}});
}
if($("des-publico"))abrirPublica();
})();
