const assert=require("node:assert/strict"),m=require("./static/designacao-piloto.js");
function pessoasIniciais(){return Array.from({length:20},(_,i)=>({id:i+1,nome:"Teste "+(i+1),vinculo:"sarandi",grupo:[0,1,2,3,8,11,12,13,14,15].includes(i)?"H":"M",faixa:["Adulto","Adulto","Adolescente","Jovem adulto","Adulto","Criança","Adulto","Jovem adulto","Adolescente","Adulto"][i]||"Adulto",selecionado:false}));}
for(let i=0;i<200;i++){
 const p=pessoasIniciais().map((p,i)=>({...p,selecionado:i<8||i===9})),g=m.duplas(p),d=m.distribuir(g,[1,2],2);
 assert.equal(m.validar(d,p,[1,2],2),"");
 for(const a of d){const ps=a.ids.map(id=>p.find(x=>x.id===id));assert.equal(new Set(ps.map(x=>x.grupo)).size,1);assert.ok(ps.filter(x=>["Criança","Adolescente"].includes(x.faixa)).length<=1);if(ps.some(x=>x.faixa==="Criança"))assert.equal(ps.filter(x=>["Adulto","Jovem adulto"].includes(x.faixa)).length,2);}
 assert.throws(()=>m.distribuir(g,[1],2));
 const crianca=d.find(x=>x.ids.includes(6)),outro=d.find(x=>x.ids.includes(3));assert.equal(m.trocar(d,p,d.indexOf(crianca),6,3),false);
 assert.ok(m.validar([{ids:[6,5],quadras:[1]}],p,[1],2));
 const semAdultos=p.map(x=>({...x,selecionado:[3,6].includes(x.id)}));assert.throws(()=>m.duplas(semAdultos));
}
console.log("200 sorteios e proteções de idade, gênero, capacidade e trocas aprovados.");

const p=pessoasIniciais().map((p,i)=>({...p,selecionado:i<8||i===9})),g=m.duplas(p);
assert.equal(new Set(m.distribuir(g,[1,2,3,4,5,6],2).flatMap(x=>x.quadras)).size,2);
assert.equal(new Set(m.distribuir(g,[1,2,3,4,5,6],4).flatMap(x=>x.quadras)).size,1);
const historico=[[1,2],[1,3],[5,6],[5,7]];
const sugestao=m.duplas(p,Math.random,historico);
assert.ok(m.repeticoes(sugestao,historico)<=2);
console.log("Distribuicao por capacidade e preferencia por novos parceiros aprovadas.");
// Multi-território: 10 duplas, quatro vagas em T9-Q1 e oito no segundo território.
const grupos10=Array.from({length:10},(_,i)=>({ids:[i*2+1,i*2+2],quadras:[]}));
const cap=q=>q.startsWith("9:")?4:2;
const parcial=m.distribuir(grupos10,["9:1"],cap,Math.random,true);
assert.equal(parcial.filter(g=>g.quadras.length).length,4);
assert.equal(parcial.filter(g=>!g.quadras.length).length,6);
const completo=m.distribuir(parcial,["9:1","10:1","10:2","10:3","10:4"],cap,Math.random,true);
assert.ok(completo.every(g=>g.quadras.length));
assert.deepEqual(completo.map(g=>g.ids),grupos10.map(g=>g.ids));
console.log("Distribuição parcial, múltiplos territórios e preservação das duplas OK.");

assert.ok(pessoasIniciais().every(p=>!p.selecionado));

const solo=[{id:1,nome:"Adulto",vinculo:"sarandi",grupo:"H",faixa:"Adulto",selecionado:true}];
assert.deepEqual(m.duplas(solo),[{ids:[1],quadras:[]}]);
assert.equal(m.validar(m.distribuir(m.duplas(solo),[1],2),solo,[1],2),"");
for(const faixa of ["Adolescente","Criança"]){
 const menorSolo=[{...solo[0],faixa}];
 assert.throws(()=>m.duplas(menorSolo));
 assert.ok(m.validar([{ids:[1],quadras:[1]}],menorSolo,[1],2));
}
const ambos=[...solo,{...solo[0],id:2,grupo:"M"}];
assert.deepEqual(m.duplas(ambos).map(g=>g.ids),[[1],[2]]);
console.log("Designação individual de adulto permitida; menores sozinhos bloqueados.");

const etapa1=[{ids:[1,2],quadras:["9:1"],excessos:["9:1"]},{ids:[3,4],quadras:[]},{ids:[5,6],quadras:[]}];
const etapa2=m.distribuirPendentes(etapa1,["9:1","10:1","10:2"],()=>1,()=>0.5);
assert.deepEqual(etapa2[0],etapa1[0]);
assert.equal(etapa2.filter(g=>g.quadras.length).length,3);
assert.deepEqual(new Set(etapa2.slice(1).flatMap(g=>g.quadras)),new Set(["10:1","10:2"]));
console.log("Complementação de territórios preserva designações já atribuídas.");

const g16=Array.from({length:16},(_,i)=>({ids:[i*2+1,i*2+2],quadras:[]}));
const q9=[1,2,3].map(q=>"9:"+q),q13=Array.from({length:8},(_,i)=>"13:"+(i+1)),capacity=q=>q.startsWith("9:")?8:2;
const all16=m.distribuirPendentes(g16,[...q9,...q13],capacity,()=>0.5);
assert.equal(all16.filter(g=>g.quadras.length).length,16);
assert.deepEqual([...q9,...q13].map(q=>all16.filter(g=>g.quadras.includes(q)).length),[8,8,0,...Array(8).fill(0)]);
const sete=m.distribuirPendentes(g16.slice(0,7),["6:1","6:2","6:3","7:1"],q=>q==="6:1"?8:4);
assert.ok(sete.every(g=>g.quadras[0]==="6:1"));
const quatorze=m.distribuirPendentes(g16.slice(0,14),["6:1","6:2","6:3","7:1"],q=>q==="6:1"?8:4);
assert.deepEqual(["6:1","6:2","6:3","7:1"].map(q=>quatorze.filter(g=>g.quadras.includes(q)).length),[8,4,2,0]);
const prior=g16.map((g,i)=>({...g,quadras:i<4?[q13[Math.floor(i/2)]]:[]}));
const filled=m.distribuirPendentes(prior,[...q9,...q13],capacity,()=>0.5);
assert.deepEqual(filled.slice(0,4),prior.slice(0,4));
assert.ok(filled.every(g=>g.quadras.length));
const rectangle=(a,b,c,d)=>[[[a,b],[c,b],[c,d],[a,d],[a,b]]];
const map9={numero:9,bbox:[286921,1680900,287150,1681100],geometria:{type:"MultiPolygon",coordinates:[rectangle(286921,1680900,286995,1681100),rectangle(287005,1680900,287069,1681100),rectangle(287079,1680900,287150,1681100)]}};
assert.equal(m.quadrasGeograficas(map9,1).length,3);
console.log("Quadras preenchidas até o limite em ordem, 7/14 duplas, preservação e territórios restantes vazios OK.");

const grouped=m.gruposPorTerritorio({"9":{},"13":{},"21":{}},[
 {ids:[1,2],quadras:["13:2","9:2"]},
 {ids:[3,4],quadras:["9:1"]},
 {ids:[5,6],quadras:["21:1"]},
 {ids:[7,8],quadras:[]},
 {ids:[9,10],quadras:["13:1"]}]);
assert.deepEqual(grouped,{territorios:[{n:"9",indices:[1,0]},{n:"13",indices:[4,0]},{n:"21",indices:[2]}],sem:[3]});
console.log("Ordem mapa/cards por território, dupla em dois mapas e sem quadra OK.");

const variable={"9":{limite:2,quadras:[1,2,3],limites:{"1":4,"2":3}}};
const qkeys=["9:1","9:2","9:3"],lc=q=>m.capacidade(variable,q);
const nove=m.distribuirPendentes(g16,qkeys,lc,()=>0.5);
assert.deepEqual(qkeys.map(q=>nove.filter(g=>g.quadras.includes(q)).length),[4,3,2]);
assert.equal(nove.filter(g=>g.quadras.length===0).length,7);
variable["9"].limites["1"]=2;
assert.deepEqual(m.quadrasExcedidas(nove,qkeys,lc),["9:1"]);
const limitada=m.ajustarAoLimite(nove,qkeys,lc);
assert.deepEqual(qkeys.map(q=>limitada.filter(g=>g.quadras.includes(q)).length),[2,3,2]);
assert.ok(nove.every((g,i)=>!g.quadras.includes("9:1")?JSON.stringify(g)===JSON.stringify(limitada[i]):true));
assert.deepEqual(nove.map(g=>g.ids),limitada.map(g=>g.ids));
const manual=[{ids:[1,2],quadras:["9:1"]},{ids:[3,4],quadras:["9:1"],excessos:["9:1"]}];
assert.deepEqual(m.ajustarAoLimite(manual,["9:1"],()=>1),manual);
console.log("Capacidades 4/3/2, redução e preservação de duplas/ exceção manual OK.");

const allCfg={"9":{limite:2,quadras:[1,2,3],limites:{"1":4,"2":3}},"13":{limite:2,quadras:[1,2],limites:{"1":5}}};
assert.equal(m.definirLimitePadrao(allCfg,"9",6),true);
assert.deepEqual(allCfg["9"],{limite:6,quadras:[1,2,3]});
assert.deepEqual([1,2,3].map(q=>m.capacidade(allCfg,"9:"+q)),[6,6,6]);
assert.equal(m.capacidade(allCfg,"13:1"),5);
assert.equal(m.definirLimitePadrao(allCfg,"9",21),false);
assert.equal(m.capacidade(allCfg,"9:1"),6);
console.log("Limite geral atualiza todas as quadras do território ativo, mantendo os demais.");

// Four late adults can form two groups; a child with no compatible adult remains pending.
{
 const pessoas=[1,2,3,4,5,6].map(id=>({id,nome:"Teste "+id,vinculo:"sarandi",grupo:"H",faixa:"Adulto"})).concat([{id:7,nome:"Menor Teste",vinculo:"sarandi",grupo:"M",faixa:"Criança"}]);
 const antes=[{ids:[1,2],quadras:["9:1"]}],copy=JSON.stringify(antes);
 const result=m.proporPendentes(pessoas,antes,pessoas.map(p=>p.id),{"9":{quadras:[1,2],limite:1}},[],true,()=>.3);
 assert.equal(JSON.stringify(antes),copy);
 assert.deepEqual(result.novos.flatMap(g=>g.ids).sort((a,b)=>a-b),[3,4,5,6]);
 assert.equal(result.novos.filter(g=>g.quadras.length).length,1);
 assert.equal(result.novos.find(g=>g.quadras.length).quadras[0],"9:2");
 assert.deepEqual(result.restantes.map(p=>p.id),[7]);
 console.log("Sugestão dos pendentes: grupos existentes preservados, vaga respeitada e criança sem acompanhante mantida pendente.");
}

// Cobertura: foi enviada uma quadra não significa que ela foi concluída.
const territorioTeste={"17":7,"18":2};
const turno1={id:"manha",inicio:100,recebidas:{1:{quadras:["17:1","17:2"]},2:{quadras:["17:1"]},3:{quadras:["17:3"]}}};
assert.deepEqual(m.quadrasEnviadasTeste(turno1),["17:1","17:2","17:3"]);
assert.throws(()=>m.fecharCoberturaTeste({},turno1,territorioTeste,{"17:1":"concluida"},200));
let cobertura=m.fecharCoberturaTeste({},turno1,territorioTeste,{"17:1":"concluida","17:2":"parcial","17:3":"pendente"},200);
assert.equal(m.coberturaQuadras(cobertura,territorioTeste,"17").filter(q=>q.status==="concluida").length,1);
assert.equal(cobertura["17"].ultimaConclusao,null);
assert.equal(cobertura["17"].ultimoTrabalho,200);
assert.throws(()=>m.fecharCoberturaTeste(cobertura,turno1,territorioTeste,{"17:1":"concluida","17:2":"parcial","17:3":"pendente"},200));
const turno2={id:"tarde",inicio:300,recebidas:{1:{quadras:["17:2","17:3","17:4","17:5","17:6","17:7"]}}};
cobertura=m.fecharCoberturaTeste(cobertura,turno2,territorioTeste,{"17:2":"concluida","17:3":"concluida","17:4":"concluida","17:5":"concluida","17:6":"concluida","17:7":"concluida"},400);
assert.equal(cobertura["17"].ultimaConclusao,400);
assert.equal(cobertura["17"].ultimoTrabalho,400);
assert.equal(cobertura["17"].turnos.length,2);
const ctx=m.contextoRegistroTeste(["17:1"],"",null);
assert.deepEqual(ctx,{territorio:17,quadra:1,fonte:"Designação",conferir:false});
assert.equal(m.contextoRegistroTeste(["17:1"],"",17).fonte,"Designação + endereço");
assert.equal(m.contextoRegistroTeste(["17:1"],"",18).territorio,null);
assert.equal(m.contextoRegistroTeste(["17:1"],"",18).conferir,true);
assert.equal(m.contextoRegistroTeste(["17:1","18:2"],"18:2",0).territorio,18);
assert.equal(m.contextoRegistroTeste([],null,18).fonte,"Endereço");
assert.equal(m.contextoRegistroTeste([],null,null).conferir,true);
console.log("Cobertura parcial, retomada e atribuição contextual sem sobrescrever conflitos: OK");

// Updating an unpublished preview fills earlier blocks to the new limit; group membership is unchanged.
{
 const a=require("./static/designacao-piloto.js");
 const grupos=[{ids:[1,2],quadras:["17:1"]},{ids:[3,4],quadras:["17:2"]},{ids:[5,6],quadras:["17:3"]},{ids:[7,8],quadras:["17:4"]}];
 const chaves=["17:1","17:2","17:3","17:4"],cap=q=>q==="17:1"?3:1;
 const novos=a.recalcularQuadras(grupos,chaves,cap);
 require("assert").deepStrictEqual(novos.map(g=>g.ids),grupos.map(g=>g.ids));
 require("assert").deepStrictEqual(novos.map(g=>g.quadras),[["17:1"],["17:1"],["17:1"],["17:2"]]);
 require("assert").deepStrictEqual(a.distribuirPendentes(grupos,chaves,cap),grupos);
 console.log("Atualizacao da previa nao enviada prioriza quadra e preserva composicao; enviada preserva atribuicoes.");
}

// Guests can accompany other guests or approved local volunteers. Local publishers without A2
// may work with local publishers and volunteers. An unknown vínculo stays pending.
{
 const ps=[
  {id:1,vinculo:"sarandi"}, {id:2,vinculo:"publicador"},
  {id:3,vinculo:"fora"}, {id:4,vinculo:""},
  {id:5,vinculo:"sarandi"}, {id:6,vinculo:"publicador"},
  {id:7,vinculo:"fora"}
 ].map(p=>({...p,grupo:"H",faixa:"Adulto",selecionado:true}));
 for(const ids of [[2,3],[1,2,3],[2,3,7],[3],[4]])assert.equal(m.grupoSeguro(ids,ps),false);
 for(const ids of [[1,5],[1,3],[3,7],[1,3,7],[2,6],[1,2],[1,5,3],[2,6,1],[2]])assert.equal(m.grupoSeguro(ids,ps),true);
 for(let i=0;i<200;i++){
  const gs=m.duplas(ps,Math.random,[],true);
  assert.equal(gs.flatMap(g=>g.ids).length,6);
  assert.ok(gs.every(g=>m.grupoSeguro(g.ids,ps)));
 }
 // Preserve scarce approved volunteers for guests even when local pairs are possible.
 const mix=[ps[0],ps[4],ps[2],ps[1],ps[5],{...ps[1],id:9}];
 for(let i=0;i<50;i++){
  const all=m.duplas(mix,Math.random,[],true);
  assert.equal(all.flatMap(g=>g.ids).length,6);
  assert.ok(all.every(g=>m.grupoSeguro(g.ids,mix)));
 }
 const insuf=ps.filter(p=>p.id!==5);
 const gs=m.duplas(insuf,Math.random,[],true);
 assert.equal(gs.flatMap(g=>g.ids).length,5);
 assert.deepEqual(m.duplas([ps[2],ps[6]],Math.random,[],true).flatMap(g=>g.ids).sort(),[3,7]);
 for(let i=0;i<200;i++){
   const onlyGuests=[ps[2],ps[6],{...ps[2],id:10},{...ps[2],id:11},{...ps[2],id:12}];
   const all=m.duplas(onlyGuests,Math.random,[],true);
   assert.equal(all.flatMap(g=>g.ids).length,5);
   assert.ok(all.every(g=>m.grupoSeguro(g.ids,onlyGuests)));
   const mixed=m.duplas([ps[2],ps[6],ps[0]],Math.random,[],true);
   assert.equal(mixed.flatMap(g=>g.ids).length,3);
   assert.ok(mixed.every(g=>m.grupoSeguro(g.ids,ps)));
 }
 assert.throws(()=>m.duplas(insuf),/vínculos/);
 const crianca={id:8,vinculo:"fora",grupo:"H",faixa:"Criança",selecionado:true};
 const g=m.duplas([ps[0],ps[1],ps[4],crianca],Math.random,[],true);
 assert.equal(g.flatMap(g=>g.ids).length,4);
 assert.deepEqual(new Set(g.find(x=>x.ids.includes(8)).ids),new Set([1,5,8]));
 assert.ok(g.every(g=>m.grupoSeguro(g.ids,[ps[0],ps[1],ps[4],crianca])));
 const rest=m.proporPendentes(ps,[{ids:[1,3],quadras:[]}],[1,2,3,4,5,6,7],{},[],false);
 assert.ok(rest.novos.every(g=>m.grupoSeguro(g.ids,ps)));
 assert.equal(rest.novos.flatMap(g=>g.ids).length,4);
 const casal=[{...ps[2],id:30,grupo:"H",conjuge:31},{...ps[6],id:31,grupo:"M",conjuge:30}];
 assert.equal(m.grupoSeguro([30,31],casal),true);
 assert.equal(m.grupoSeguro([30,31],[casal[0],{...casal[1],conjuge:null}]),false);
 assert.equal(m.grupoSeguro([30,31],[casal[0],{...casal[1],vinculo:"publicador"}]),false);
 assert.equal(m.grupoSeguro([30,31],[casal[0],{...casal[1],faixa:"Adolescente"}]),false);
 assert.equal(m.grupoSeguro([30,31,1],[...casal,ps[0]]),false);
 for(let i=0;i<100;i++)assert.deepEqual(m.duplas(casal,Math.random,[],true).flatMap(g=>g.ids).sort(),[30,31]);
 const familia=[{...casal[0],vinculo:"sarandi"},{...casal[1],vinculo:"sarandi"},{...ps[0],id:32,faixa:"Adolescente"}];
 for(let i=0;i<50;i++){
  const gs=m.duplas(familia,Math.random,[],true);assert.equal(gs.flatMap(g=>g.ids).length,3);
  assert.ok(gs.every(g=>m.grupoSeguro(g.ids,familia)));
 }
 console.log("A2: tres vinculos, duplas e trios, acompanhantes, menores, pendencias, trocas e casais validados.");
}

 // Integration is a preference, not a new compatibility restriction.
 {
  const mk=(vinculos)=>vinculos.map((vinculo,i)=>({id:i+1,vinculo,grupo:"H",faixa:"Adulto",selecionado:true}));
  const mix=(g,p)=>g.filter(x=>x.ids.some(id=>p.find(y=>y.id===id).vinculo==="fora")&&x.ids.some(id=>p.find(y=>y.id===id).vinculo==="sarandi"));
  const balanced=mk(["sarandi","sarandi","fora","fora"]);
  const scarcity=mk(["sarandi","fora","fora","publicador"]);
  const moreGuests=mk(["sarandi","sarandi","fora","fora","fora","publicador"]);
  for(let i=0;i<100;i++){
   const g=m.duplas(balanced,Math.random,[[1,3],[1,4],[2,3],[2,4]],true);
   assert.equal(mix(g,balanced).length,2);
   assert.ok(g.every(x=>m.grupoSeguro(x.ids,balanced)));
   const s=m.duplas(scarcity,Math.random,[],true);
   assert.equal(s.flatMap(x=>x.ids).length,4);
   assert.ok(s.every(x=>x.ids.length===2&&m.grupoSeguro(x.ids,scarcity)));
   const a=m.duplas(moreGuests,Math.random,[],true);
   assert.equal(a.flatMap(x=>x.ids).length,6);
   assert.ok(a.every(x=>x.ids.length===2&&m.grupoSeguro(x.ids,moreGuests)));
   assert.equal(mix(a,moreGuests).length,1);
  }
  const past=[[1,3],[2,4]];
  const g=m.duplas(balanced,Math.random,past,true);
  assert.equal(m.repeticoes(g,past),0);
  const late=m.proporPendentes(balanced,[{ids:[1,3],quadras:[]}],[1,2,3,4],{},[],false);
  assert.deepEqual(late.novos.flatMap(g=>g.ids).sort(),[2,4]);
  console.log("INTEGRACAO_A2_OK: preferencia por misturas, excecoes para evitar isolados, historico e atrasados.");
 }

assert.equal(m.modoInicialCampo(null,{}),"territorio");
assert.equal(m.modoInicialCampo({grupos:[]},{}),"territorio");
assert.equal(m.modoInicialCampo({grupos:[{ids:[1,2]}]},{}),"pares");
assert.equal(m.modoInicialCampo({grupos:[{ids:[1,2]}]},{"1":{quadras:[1]}}),"territorio");
assert.equal(m.modoInicialCampo({modo_designacao:"pares",grupos:[{ids:[1,2]}]},{}),"pares");
console.log("CAMPO_TERRITORIO_PADRAO_PRESERVA_PARES_EXISTENTES_OK");

// Spouses are valid, but cannot be preferred merely to avoid repeated partners.
{
 const ps=[{id:1,grupo:"H",conjuge:3},{id:2,grupo:"H",conjuge:4},{id:3,grupo:"M",conjuge:1},{id:4,grupo:"M",conjuge:2}].map(p=>({...p,vinculo:"sarandi",faixa:"Adulto",selecionado:true}));
 const hist=[[1,2],[3,4]];
 const mixed=g=>g.filter(x=>new Set(x.ids.map(id=>ps.find(p=>p.id===id).grupo)).size>1).length;
 for(let i=0;i<100;i++){
  const g=m.duplas(ps,Math.random,hist,true);
  assert.equal(g.flatMap(x=>x.ids).length,4);assert.equal(mixed(g),0);assert.ok(g.every(x=>m.grupoSeguro(x.ids,ps)));
  const only=[ps[0],ps[2]];assert.deepEqual(m.duplas(only,Math.random,hist,true).flatMap(x=>x.ids).sort(),[1,3]);
  const guests=ps.map(p=>({...p,vinculo:p.grupo==="H"?"sarandi":"fora"}));
  assert.equal(mixed(m.duplas(guests,Math.random,hist,true)),0);
 }
 const six=[...ps,{...ps[0],id:5,conjuge:null},{...ps[2],id:6,conjuge:null}];
 const g=m.duplas(six,Math.random,[[1,2,5],[3,4,6]],true);
 assert.equal(g.flatMap(x=>x.ids).length,6);assert.ok(g.every(x=>x.ids.length===3&&m.grupoSeguro(x.ids,six)));
 console.log("Casais somente quando necessarios para cobertura/companhia: 100 sorteios e trios OK.");
}
