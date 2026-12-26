(()=>{
"use strict";
const NS="http://www.w3.org/2000/svg";
const mk=(tag,attrs={})=>{const e=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));return e;};
const partes=g=>g.type==="Polygon"?[g.coordinates]:g.coordinates;
const path=g=>partes(g).map(p=>p.map(r=>r.map(([x,y],i)=>(i?"L":"M")+x+" "+(-y)).join(" ")+"Z").join(" ")).join(" ");
const dentro=(r,p)=>{let ok=false;for(let i=0,j=r.length-1;i<r.length;j=i++){const [x,y]=r[i],[a,b]=r[j];if((y>p[1])!==(b>p[1])&&p[0]<(a-x)*(p[1]-y)/(b-y)+x)ok=!ok;}return ok;};
function centro(g){
 let maior=null,tam=-1;
 for(const p of partes(g)){const r=p[0],xs=r.map(a=>a[0]),ys=r.map(a=>a[1]),x=Math.min(...xs),y=Math.min(...ys),w=Math.max(...xs)-x,h=Math.max(...ys)-y;
  if(w*h<=tam)continue;let melhor=null,dist=Infinity;
  for(let i=1;i<14;i++)for(let j=1;j<14;j++){const q=[x+w*i/14,y+h*j/14];if(dentro(r,q)&&!p.slice(1).some(a=>dentro(a,q))){const d=(i-7)**2+(j-7)**2;if(d<dist){dist=d;melhor=q}}}
  if(melhor){maior=melhor;tam=w*h;}
 }return maior||partes(g)[0][0][0];
}
window.anotarEditarQuadras=async({cid,territorio:t,ruas,aoSalvar})=>{
 if(document.getElementById("geo-editor-quadras"))return;
 const dlg=document.createElement("dialog");dlg.id="geo-editor-quadras";dlg.setAttribute("aria-labelledby","geo-editor-titulo");dlg.innerHTML='<div class="geo-editor-topo"><h3 id="geo-editor-titulo"></h3><button type="button" class="modal-fechar-x" aria-label="Fechar"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg></button></div><p id="geo-editor-status" role="status">Carregando quadras...</p><svg id="geo-editor-svg" role="group" aria-label="Quadras numeradas para edição" preserveAspectRatio="xMidYMid meet"></svg><div class="geo-editor-acoes"><button class="ghost" data-ed-modo="dividir" type="button">Dividir</button><button class="ghost" data-ed-modo="unir" type="button">Unir</button><button class="ghost" data-ed-desfazer type="button">Desfazer</button><button class="ghost" data-ed-original type="button">Original</button></div><button type="button" class="send" id="geo-editor-salvar" disabled>Salvar quadras</button>';
 const $=id=>dlg.querySelector(id),svg=$("#geo-editor-svg"),status=$("#geo-editor-status"),save=$("#geo-editor-salvar");$("#geo-editor-titulo").textContent="Editar quadras · T"+String(t.numero).padStart(2,"0");
 document.body.append(dlg);dlg.showModal();let fechado=false,dados=null,areas=[],ops=[],modo="",selec=new Set(),pontos=[],ocupado=false,fechando=false;
 const url="/api/territorios/"+cid+"/"+t.numero+"/quadras-geograficas";
 const [a,b,c,d]=t.bbox,pad=Math.max(c-a,d-b)*.06;svg.setAttribute("viewBox",[a-pad,-d-pad,c-a+2*pad,d-b+2*pad].join(" "));
 const botoes=[...dlg.querySelectorAll(".geo-editor-acoes button")];
 function mensagem(txt){status.textContent=txt;}
 function controles(){for(const el of botoes)el.disabled=!dados||ocupado;$("[data-ed-desfazer]").disabled=!ops.length||ocupado;save.disabled=!dados||ocupado||dados.ocupado||(!ops.length&&dados.cadastrada===areas.length);for(const el of dlg.querySelectorAll("[data-ed-modo]"))el.setAttribute("aria-pressed",String(el.dataset.edModo===modo));}
 function desenhar(){svg.replaceChildren();const esc=Math.max(c-a,d-b),font=esc*.038;
  const bg=mk("g",{"pointer-events":"none"});for(const segs of Object.values(ruas||{}))for(const [x,y,x2,y2] of segs)if(Math.max(x,x2)>=a-pad&&Math.min(x,x2)<=c+pad&&Math.max(y,y2)>=b-pad&&Math.min(y,y2)<=d+pad)bg.append(mk("line",{x1:x,y1:-y,x2,y2:-y2,stroke:"#b7bcb3","stroke-width":1.2,"vector-effect":"non-scaling-stroke"}));svg.append(bg);
  for(let i=0;i<areas.length;i++){const g=areas[i],q=i+1,p=mk("path",{d:path(g),fill:selec.has(q)?"#ff8a00":"#e8c492","fill-opacity":.65,stroke:"#9a5b19","stroke-width":2,"fill-rule":"evenodd","data-editor-quadra":q,tabindex:0,role:"button","aria-label":"Quadra "+q});p.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();selecionar(q)}});svg.append(p);const [x,y]=centro(g),r=font*.77;svg.append(mk("circle",{cx:x,cy:-y,r,fill:"white",stroke:"#80551e","stroke-width":1,"vector-effect":"non-scaling-stroke","pointer-events":"none"}));const label=mk("text",{x,y:-y,"font-size":font,"dominant-baseline":"central","text-anchor":"middle",fill:"#603600","font-weight":"700","pointer-events":"none"});label.textContent=q;svg.append(label);}
  for(const [x,y] of pontos)svg.append(mk("circle",{cx:x,cy:-y,r:font*.35,fill:"#1479bc",stroke:"white","stroke-width":2,"vector-effect":"non-scaling-stroke","pointer-events":"none"}));controles();
 }
 async function api(method,body){const r=await fetch(url,{method,cache:"no-store",credentials:"same-origin",headers:body?{"Content-Type":"application/json"}:{},body:body?JSON.stringify(body):undefined});const v=await r.json();if(!r.ok)throw Error(v.erro||"Não foi possível editar as quadras.");return v;}
 function instrucoes(){if(!dados)return;const prefix=areas.length+" quadra(s) na prévia. ";mensagem(dados.ocupado?prefix+"Designação ativa: podes simular, mas não salvar.":modo==="dividir"?prefix+(selec.size?"Marca dois pontos da linha que divide a quadra.":"Seleciona a quadra que desejas dividir."):modo==="unir"?prefix+"Seleciona duas ou mais quadras e toca em Unir novamente.":prefix+"Escolhe Dividir ou Unir. Nada será salvo até confirmares.");}
 async function previa(novas){if(ocupado||!dados)return;ocupado=true;controles();try{const r=await api("POST",{revisao:dados.revisao,operacoes:novas});if(fechado)return;ops=novas;areas=r.areas;modo="";selec.clear();pontos=[];instrucoes()}catch(e){if(!fechado){pontos=[];mensagem(e.message)}}finally{ocupado=false;if(!fechado)desenhar()}}
 function selecionar(q){if(ocupado||!dados)return;if(modo==="dividir"){selec=new Set([q]);pontos=[]}else if(modo==="unir"){if(selec.has(q))selec.delete(q);else selec.add(q)}else{selec=new Set([q]);}desenhar();instrucoes();}
 svg.onclick=e=>{if(ocupado||!dados)return;const q=Number(e.target.dataset?.editorQuadra);if(modo==="dividir"&&selec.size===1){const inv=svg.getScreenCTM()?.inverse();if(!inv)return;const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(inv);pontos.push([p.x,-p.y]);desenhar();if(pontos.length===2)previa([...ops,{acao:"dividir",quadra:[...selec][0],pontos:pontos.slice()}]);return;}if(q)selecionar(q);};
 for(const el of dlg.querySelectorAll("[data-ed-modo]"))el.onclick=()=>{const m=el.dataset.edModo;if(m==="unir"&&modo===m&&selec.size>=2){previa([...ops,{acao:"unir",quadras:[...selec]}]);return;}if(modo!==m){modo=m;pontos=[];if(m==="dividir"&&selec.size>1)selec.clear();}desenhar();instrucoes();};
 $("[data-ed-desfazer]").onclick=()=>previa(ops.slice(0,-1));$("[data-ed-original]").onclick=()=>previa([...ops,{acao:"original"}]);
 async function fechar(){if(fechando||ocupado)return;fechando=true;const ok=!ops.length||await confirmarAnotar("Descartar edição?","A prévia não foi salva.","Descartar");fechando=false;if(ok)dlg.close();}
 $(".modal-fechar-x").onclick=fechar;dlg.addEventListener("cancel",e=>{e.preventDefault();fechar()});dlg.addEventListener("close",()=>{fechado=true;dlg.remove()},{once:true});
 save.onclick=async()=>{if(save.disabled||!dados||ocupado)return;if(!await confirmarAnotar("Salvar "+areas.length+" quadras?","A quantidade e as divisões serão atualizadas para as próximas designações, sem alterar o território ou os registros.","Salvar quadras"))return;if(fechado||ocupado)return;ocupado=true;controles();try{const r=await api("PUT",{revisao:dados.revisao,operacoes:ops,confirmar:true});if(fechado)return;dlg.close();await aoSalvar?.(r);}catch(e){if(!fechado)mensagem(e.message)}finally{ocupado=false;if(!fechado)controles()}};
 controles();try{dados=await api("GET");if(fechado)return;areas=dados.areas;desenhar();instrucoes()}catch(e){if(!fechado)mensagem(e.message)}
};
})();
