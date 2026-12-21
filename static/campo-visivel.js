(() => {
  let cancelar;
  function vigiar(campo, focar) {
    if (!campo) return;
    cancelar?.();
    const viewport = window.visualViewport;
    const layout = document.documentElement;
    let agendado=0, atrasado=0, alturaBase=Math.max(viewport?.height || 0, window.innerHeight);
    let refs=0;
    const emV2=()=>layout.classList.contains("anotar-telas-v2");
    const ajustar = () => {
      agendado=0;
      if (document.activeElement !== campo || !campo.getClientRects().length) return;
      if (viewport && Math.abs(viewport.scale - 1) > .02) return; // preserva o zoom que a pessoa quis fazer
      const limite = viewport?.offsetTop || 0;
      const altura = viewport?.height || window.innerHeight;
      const janela = window.innerHeight;
      alturaBase=Math.max(alturaBase,altura,janela);
      if(emV2()){
        const oclusao=Math.max(0,Math.min(550,alturaBase - altura));
        const novo=oclusao > 105 ? Math.round(oclusao) : 0;
        if(novo!==refs){layout.style.setProperty("--anotar-teclado",novo+"px");refs=novo;}
      }
      const r = campo.getBoundingClientRect();
      const rodape=emV2()?96:64;
      if (r.top < limite + 12 || r.bottom > limite + altura - rodape) {
        const destino = limite + Math.max(12, (altura - r.height) * .27);
        window.scrollBy({left:0,top:r.top-destino,behavior:"instant"});
      }
    };
    const agendar=()=>{if(!agendado)agendado=requestAnimationFrame(ajustar);};
    const cancelarAgora=()=>{
      viewport?.removeEventListener("resize",agendar);
      window.removeEventListener("resize",agendar);
      campo.removeEventListener("blur",cancelarAgora);
      clearTimeout(atrasado);if(agendado)cancelAnimationFrame(agendado);
      if(refs)layout.style.removeProperty("--anotar-teclado");
      if(cancelar===cancelarAgora)cancelar=null;
    };
    cancelar=cancelarAgora;
    if(focar)campo.focus({preventScroll:true});
    campo.addEventListener("blur",cancelarAgora,{once:true});
    viewport?.addEventListener("resize",agendar);
    window.addEventListener("resize",agendar);
    agendar();atrasado=setTimeout(agendar,750);
  }
  window.focarCampoAnotar=campo=>vigiar(campo,true);
  document.addEventListener("focusin",e=>{
    if(!document.documentElement.classList.contains("anotar-telas-v2"))return;
    if(!e.target.matches("#v2-rua,#v2-numero,#busca,#ficha input:not([type=checkbox]),#ficha textarea"))return;
    // Foco manual também precisa ficar à vista quando o sistema abre o teclado.
    if(e.target===document.activeElement)queueMicrotask(()=>{if(document.activeElement===e.target)vigiar(e.target,false);});
  });
})();
