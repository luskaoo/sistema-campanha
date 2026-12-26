const assert=require("node:assert/strict"),m=require("./static/designacao-piloto.js");
function pessoasIniciais(){return Array.from({length:20},(_,i)=>({id:i+1,nome:"Teste "+(i+1),grupo:[0,1,2,3,8,11,12,13,14,15].includes(i)?"H":"M",faixa:["Adulto","Adulto","Adolescente","Jovem adulto","Adulto","Criança","Adulto","Jovem adulto","Adolescente","Adulto"][i]||"Adulto",selecionado:false}));}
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

const solo=[{id:1,nome:"Adulto",grupo:"H",faixa:"Adulto",selecionado:true}];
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
