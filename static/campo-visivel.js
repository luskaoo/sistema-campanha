(() => {
  const vv=window.visualViewport, root=document.documentElement;
  let atual, alturaCheia=vv?.height||innerHeight, emGesto=false;
  const altura=()=>vv?.height||innerHeight;
  const escalaNormal=()=>!vv||Math.abs(vv.scale-1)<.02;
  const v2=()=>root.classList.contains("anotar-telas-v2");
  const mede=()=>{if(!atual&&escalaNormal())alturaCheia=altura();};
  function ajustar(campo, dialogo) {
    if(document.activeElement!==campo||!campo.getClientRects().length||!escalaNormal()||emGesto)return;
    const topo=vv?.offsetTop||0, alto=altura(), r=campo.getBoundingClientRect();
    const area=!dialogo&&root.classList.contains("anotar-ios-app")&&document.getElementById("anotar-area-rolagem");
    const margem=dialogo?20:area?12:v2()?94:64;
    const fim=area?Math.min(topo+alto,area.getBoundingClientRect().bottom):topo+alto;
    if(r.top>=topo+12&&r.bottom<=fim-margem)return;
    const dest=topo+Math.max(12,(fim-topo-r.height)*.25);
    if(dialogo) {
      // Não move a página atrás do editor. Rola apenas o painel.
      const painel=campo.closest(".v2-editar-corpo")||dialogo;
      const p=painel.getBoundingClientRect(), acima=Math.max(p.top,topo)+12, abaixo=Math.min(p.bottom,topo+alto)-12;
      const delta=r.top<acima?r.top-acima:r.bottom>abaixo?r.bottom-abaixo:0;
      if(delta)painel.scrollBy({top:delta,behavior:"instant"});
    } else {
      if(area)area.scrollBy({left:0,top:r.top-dest,behavior:"instant"});
      else window.scrollBy({left:0,top:r.top-dest,behavior:"instant"});
    }
  }
  function observar(campo, forcar=false) {
    if(atual?.campo===campo){if(forcar&&!atual.aberto)ajustar(campo,campo.closest("dialog"));return;}
    const base=Math.max(alturaCheia,altura());
    atual?.limpar(true);
    const dlg=campo.closest("dialog");let atraso=0, frame=0, reserva=Number.parseInt(root.style.getPropertyValue("--anotar-teclado"))||0, aberto=false;
    if(reserva&&base-altura()<100){root.style.removeProperty("--anotar-teclado");reserva=0;}
    const redimensionou=()=>{
      clearTimeout(atraso);
      atraso=setTimeout(()=>{
        if(atual?.campo!==campo||document.activeElement!==campo||!escalaNormal())return;
        const oc=Math.min(550,Math.max(0,base-altura()));
        // A barra do Safari varia menos que isso. Não siga cada frame do resize.
        if(!aberto&&oc>=145&&!emGesto){
          aberto=true;atual.aberto=true;
          if(v2()){reserva=Math.round(oc);root.style.setProperty("--anotar-teclado",reserva+"px");}
          frame=requestAnimationFrame(()=>ajustar(campo,dlg));
        }else if(aberto&&oc<100){
          aberto=false;atual.aberto=false;reserva=0;root.style.removeProperty("--anotar-teclado");
        }
      },120);
    };
    const limpar=(troca=false)=>{
      clearTimeout(atraso);cancelAnimationFrame(frame);
      vv?.removeEventListener("resize",redimensionou);window.removeEventListener("resize",redimensionou);
      campo.removeEventListener("blur",saiu);
      if(reserva&&!troca)root.style.removeProperty("--anotar-teclado");
      if(atual?.campo===campo)atual=null;
    };
    const saiu=()=>queueMicrotask(()=>{if(atual?.campo===campo&&document.activeElement!==campo)limpar();});
    atual={campo,limpar,aberto:false,medir:redimensionou};
    campo.addEventListener("blur",saiu,{once:true});
    vv?.addEventListener("resize",redimensionou);window.addEventListener("resize",redimensionou);
    if(forcar)campo.focus({preventScroll:true});
    if(base-altura()>=145)redimensionou();
    else if(forcar)frame=requestAnimationFrame(()=>ajustar(campo,dlg));
  }
  window.focarCampoAnotar=campo=>{if(campo)observar(campo,true);};
  document.addEventListener("focusin",e=>{
    if(v2()&&e.target.matches("#v2-rua,#v2-numero,#busca,#ficha input:not([type=checkbox]),#ficha textarea"))observar(e.target);
  });
  document.addEventListener("touchmove",()=>{emGesto=true;},{passive:true});
  let soltar;
  const fim=()=>{clearTimeout(soltar);soltar=setTimeout(()=>{emGesto=false;atual?.medir();},280);};
  document.addEventListener("touchend",fim,{passive:true});
  document.addEventListener("touchcancel",fim,{passive:true});
  window.addEventListener("resize",mede);vv?.addEventListener("resize",mede);
})();
