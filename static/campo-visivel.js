(() => {
  let cancelar;
  window.focarCampoAnotar = campo => {
    if (!campo) return;
    cancelar?.();
    const viewport = window.visualViewport;
    const ajustar = () => {
      if (document.activeElement !== campo || !campo.getClientRects().length) return;
      const limite = viewport?.offsetTop || 0;
      const altura = viewport?.height || window.innerHeight;
      const rect = campo.getBoundingClientRect();
      if (rect.top < limite + 12 || rect.bottom > limite + altura - 64) {
        const destino = limite + Math.max(12, (altura - rect.height) * .28);
        window.scrollBy({top: rect.top - destino, behavior: "instant"});
      }
    };
    const cancelarAgora = () => {
      viewport?.removeEventListener("resize", ajustar);
      campo.removeEventListener("blur", cancelarAgora);
      clearTimeout(prazo);
      if (cancelar === cancelarAgora) cancelar = null;
    };
    const prazo = setTimeout(() => { ajustar(); cancelarAgora(); }, 650);
    cancelar = cancelarAgora;
    campo.focus({preventScroll: true});
    campo.addEventListener("blur", cancelarAgora, {once: true});
    viewport?.addEventListener("resize", ajustar);
    requestAnimationFrame(ajustar);
  };
})();
