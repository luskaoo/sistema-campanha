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
  return {privilegios,hoje,noDia,norm,ordenar,periodo,filtro};
})();
