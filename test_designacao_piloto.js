const assert=require("node:assert/strict"),m=require("./static/designacao-piloto.js");
for(let i=0;i<200;i++){
 const p=m.pessoasIniciais(),g=m.duplas(p),d=m.distribuir(g,[1,2],2);
 assert.equal(m.validar(d,p,[1,2],2),"");
 for(const a of d){const ps=a.ids.map(id=>p.find(x=>x.id===id));assert.equal(new Set(ps.map(x=>x.grupo)).size,1);assert.ok(ps.filter(x=>["Criança","Adolescente"].includes(x.faixa)).length<=1);if(ps.some(x=>x.faixa==="Criança"))assert.equal(ps.filter(x=>["Adulto","Jovem adulto"].includes(x.faixa)).length,2);}
 assert.throws(()=>m.distribuir(g,[1],2));
 const crianca=d.find(x=>x.ids.includes(6)),outro=d.find(x=>x.ids.includes(3));assert.equal(m.trocar(d,p,d.indexOf(crianca),6,3),false);
 assert.ok(m.validar([{ids:[6,5],quadras:[1]}],p,[1],2));
 const semAdultos=p.map(x=>({...x,selecionado:[3,6].includes(x.id)}));assert.throws(()=>m.duplas(semAdultos));
}
console.log("200 sorteios e proteções de idade, gênero, capacidade e trocas aprovados.");

const p=m.pessoasIniciais(),g=m.duplas(p);
assert.equal(new Set(m.distribuir(g,[1,2,3,4,5,6],2).flatMap(x=>x.quadras)).size,2);
assert.equal(new Set(m.distribuir(g,[1,2,3,4,5,6],4).flatMap(x=>x.quadras)).size,1);
const historico=[[1,2],[1,3],[5,6],[5,7]];
const sugestao=m.duplas(p,Math.random,historico);
assert.ok(m.repeticoes(sugestao,historico)<=2);
console.log("Distribuicao por capacidade e preferencia por novos parceiros aprovadas.");