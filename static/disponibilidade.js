"use strict";
window.disponibilidade = (() => {
  const privilegios = {anciao:"Ancião",servo:"Servo",pioneiro:"Pioneiro",publicador:"Publicador"};
  const hoje = () => new Intl.DateTimeFormat("en-CA",{timeZone:"America/Sao_Paulo",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date());
  const noDia = (u,d) => u.situacao!=="inativo" && (u.vinculo!=="fora" || Boolean(u.chegada&&u.saida&&u.chegada<=d&&d<=u.saida));
  const norm = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().trim();
  const ordenar = (us,d) => [...us].sort((a,b)=>Number(noDia(b,d))-Number(noDia(a,d))||a.nome.localeCompare(b.nome,"pt-BR"));
  const curta = d => d.slice(8,10)+"/"+d.slice(5,7);
  const periodo = u => u.chegada&&u.saida ? curta(u.chegada)+" a "+curta(u.saida) : u.vinculo==="fora" ? "Sem período definido" : "";
  function filtro(mudou, comBusca=true) {
    const box=document.createElement("div"), dia=document.createElement("input"), busca=document.createElement("input");
    box.style.cssText="display:flex;gap:.5rem;flex-wrap:wrap;align-items:center;margin:.45rem 0";
    dia.type="date";dia.value=hoje();dia.setAttribute("aria-label","Data de disponibilidade");
    const label=document.createElement("label");label.append("Data: ",dia);box.append(label);
    dia.addEventListener("change",()=>mudou());
    if(comBusca){
      busca.type="search";busca.placeholder="Buscar por nome";busca.setAttribute("aria-label","Buscar por nome");
      busca.style.cssText="flex:1;min-width:8rem";box.prepend(busca);
      busca.addEventListener("input",()=>mudou());
    }
    return {box,data:()=>dia.value||hoje(),busca:()=>norm(busca.value)};
  }
  function calendario(raiz,mudou=()=>{},{umDiaAoConfirmar=false,textoConfirmar="Ver resultados",prefixo="",aoIniciar=()=>{}}={}) {
    const doc=raiz.ownerDocument, q=s=>prefixo ? raiz.querySelector(s.replace("#fu-cal-","#"+prefixo+"-")) : raiz.querySelector(s)||raiz.querySelector(s.replace("#fu-cal-","#rr-cal-"));
    const el=(tag,cls,txt)=>{const e=doc.createElement(tag);e.textContent=txt||"";return e;};
    let periodo=null,rascunho="",mes=hoje().slice(0,7);
const fmtMes = new Intl.DateTimeFormat("pt-BR",{month:"long",year:"numeric",timeZone:"UTC"});
const fmtDia = new Intl.DateTimeFormat("pt-BR",{dateStyle:"full",timeZone:"UTC"});
const jsData = dia => new Date(dia+"T00:00:00Z");
const diaCurto = dia => dia.split("-").reverse().join("/");
function desenhar(foco="") {
  const primeiro = jsData(mes+"-01"), grade=q("#fu-cal-grade"), atual=hoje();
  const ano=primeiro.getUTCFullYear(), indiceMes=primeiro.getUTCMonth();
  q("#fu-cal-mes").textContent=fmtMes.format(primeiro);
  q("#fu-cal-resumo").textContent=rascunho ? "Início: "+diaCurto(rascunho) : !periodo ? "Selecionar período" :
    periodo.inicio===periodo.fim ? "Dia "+diaCurto(periodo.inicio) : diaCurto(periodo.inicio)+" a "+diaCurto(periodo.fim);
  q("#fu-cal-orienta").textContent=rascunho
    ? (umDiaAoConfirmar ? "Um dia: toque em "+textoConfirmar+". Período: toque no último dia." : "Agora toque no último dia.")
    : (umDiaAoConfirmar ? "Escolha um dia ou o início de um período." : "Toque no primeiro e no último dia.");
  const semana=["Domingo","Segunda","Terça","Quarta","Quinta","Sexta","Sábado"];
  grade.replaceChildren(...semana.map(nome=>{const d=el("abbr","",nome[0]);d.title=nome;return d;}));
  for(let i=0;i<primeiro.getUTCDay();i++)grade.append(el("span"));
  let ref;
  const total=new Date(Date.UTC(ano,indiceMes+1,0)).getUTCDate();
  for(let i=1;i<=total;i++){
    const dia=mes+"-"+String(i).padStart(2,"0"), botao=el("button","",String(i));botao.type="button";
    const dentro=rascunho ? dia===rascunho : Boolean(periodo && dia>=periodo.inicio && dia<=periodo.fim);
    botao.dataset.dia=dia;botao.setAttribute("aria-pressed",String(dentro));botao.setAttribute("aria-label",fmtDia.format(jsData(dia)));
    if(dia===atual)botao.setAttribute("aria-current","date");
    if(dentro&&(dia===rascunho||dia===periodo?.inicio||dia===periodo?.fim))botao.dataset.ponta="";
    botao.addEventListener("click",()=>{
      if(!rascunho){rascunho=dia;aoIniciar(dia);}
      else {
        const [inicio,fim]=[rascunho,dia].sort();
        periodo={inicio,fim};rascunho="";mudou(periodo);
      }
      desenhar(dia);
    });
    if(foco===dia)ref=botao;
    grade.append(botao);
  }
  ref?.focus({preventScroll:true});
}
function mudarMes(delta) {
  const primeiro=jsData(mes+"-01");
  primeiro.setUTCMonth(primeiro.getUTCMonth()+delta);
  mes=primeiro.toISOString().slice(0,7);
  desenhar();
}
    q("#fu-cal-anterior").addEventListener("click",()=>mudarMes(-1));
    q("#fu-cal-proximo").addEventListener("click",()=>mudarMes(1));
    function abrir(valor=null){
      periodo=valor;rascunho="";mes=(periodo?.inicio||hoje()).slice(0,7);
      raiz.open=false;desenhar();
    }
    abrir();
    function confirmar() {
      if (!rascunho) return;
      periodo = {inicio: rascunho, fim: rascunho};
      rascunho = "";
      mudou(periodo);
      desenhar();
    }
    return {abrir, valor:()=>periodo, pendente:()=>Boolean(rascunho), confirmar, limpar:()=>{abrir();mudou(null);}};
  }
  return {privilegios,hoje,noDia,norm,ordenar,periodo,filtro,calendario};
})();
