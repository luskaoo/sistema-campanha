(() => {
  "use strict";
  const el = id => document.getElementById(id);
  const status = el("at-status"), nomeForm = el("at-nome-form"), senhaForm = el("at-senha-form");
  const etapas = ["nome","espera","senha","fim"], prefixo = "/api/ativacao-grupo";
  const token = location.hash.match(/^#grupo=([A-Za-z0-9_-]{24,100})$/)?.[1] || "";
  const chave = "anotar:ativacao-grupo";
  const valido = p => typeof p === "string" && /^[A-Za-z0-9_-]{24,100}$/.test(p);
  let pedido = "", codigo = "", etapa = "", lendo = false, ocupado = false, timer = 0, versao = 0;
  function limparGuardado() { try { sessionStorage.removeItem(chave); } catch {} }
  function guardar() {
    try { sessionStorage.setItem(chave,JSON.stringify({token,pedido,codigo})); } catch {}
  }
  function recuperar() {
    try {
      const x=JSON.parse(sessionStorage.getItem(chave));
      if (x?.token!==token || !valido(x.pedido) || !/^\d{6}$/.test(x.codigo)) return false;
      pedido=x.pedido; codigo=x.codigo; return true;
    } catch { return false; }
  }
  function mensagem(texto) { status.textContent = texto; }
  function mostrar(nome, direcionar=true) {
    if (etapa === nome) return;
    etapa=nome;
    for (const id of etapas) el("at-"+id+"-etapa").hidden=id!==nome;
    const titulo = el("at-"+nome+"-titulo");
    if (direcionar && titulo) titulo.focus({preventScroll:true});
  }
  function encerrar(texto) {
    ++versao; clearTimeout(timer); limparGuardado();
    pedido = ""; codigo = ""; nomeForm.reset(); senhaForm.reset();
    mostrar("", false); mensagem(texto);
    el("at-codigo").textContent = "";
    el("at-encerrada").hidden = false;
  }
  async function enviar(rota,dados){
    const controle = new AbortController();
    const atraso = setTimeout(()=>controle.abort(),10000);
    try {
      const r = await fetch(prefixo+rota,{
        method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(dados),
        cache:"no-store",credentials:"same-origin",referrerPolicy:"no-referrer",signal:controle.signal
      });
      const j = await r.json().catch(()=>({}));
      return {ok:r.ok,status:r.status,j};
    } catch { return {rede:true,j:{}}; }
    finally { clearTimeout(atraso); }
  }
  function emEspera(){
    el("at-codigo").textContent = codigo;
    mostrar("espera");
    clearTimeout(timer);
    consultar();
  }
  async function consultar(){
    if (!pedido || etapa !== "espera" || lendo) return;
    if (document.hidden) return;
    const primeira = pedido, vez = versao;
    lendo=true;
    try {
      const r=await enviar("/estado",{token,pedido});
      if (versao!==vez || pedido!==primeira || etapa!=="espera") return;
      if (r.status===410 || r.j.estado==="encerrado") {
        encerrar("Este QR de ativação não está mais disponível.");
      } else if (r.ok && r.j.estado==="liberado") {
        mensagem(""); mostrar("senha");
      } else if (r.ok) {
        mensagem("");
      } else if (r.rede) {
        mensagem("Sem conexão no momento. Vou tentar novamente.");
      }
    } finally {
      lendo=false;
      if (etapa==="espera" && pedido) {
        clearTimeout(timer);
        timer=setTimeout(consultar,3500);
      }
    }
  }
  function cancelarPedido() {
    ++versao; clearTimeout(timer); pedido=""; codigo=""; limparGuardado(); nomeForm.reset(); senhaForm.reset();
    el("at-codigo").textContent=""; mensagem(""); mostrar("nome",false); el("at-nome").focus();
  }
  el("at-corrigir").addEventListener("click",cancelarPedido);
  document.addEventListener("visibilitychange",()=>{ if (!document.hidden && etapa==="espera") consultar(); });
  window.addEventListener("online",()=>{ if (etapa==="espera") consultar(); });
  window.addEventListener("hashchange",()=>location.reload());
  nomeForm.addEventListener("submit",async e=>{
    e.preventDefault();
    if (ocupado || etapa!=="nome") return;
    const nome=el("at-nome").value.trim(), b=nomeForm.querySelector("button");
    if (!nome) return mensagem("Digite teu nome completo.");
    ocupado=true; b.disabled=true; mensagem("");
    const r=await enviar("/solicitar",{token,nome});
    ocupado=false; b.disabled=false;
    if (r.status===410) return encerrar("Este QR de ativação não está mais disponível.");
    const novoCodigo=r.j.codigo;
    if (!r.ok || !valido(r.j.pedido) || !/^\d{6}$/.test(novoCodigo)) {
      mensagem(r.rede ? "Sem conexão. Confira a internet e tente novamente." : r.j.erro || "Não consegui enviar o pedido. Tente novamente.");
      return;
    }
    ++versao;
    pedido=r.j.pedido; codigo=novoCodigo;
    nomeForm.reset(); guardar(); emEspera();
  });
  senhaForm.addEventListener("submit",async e=>{
    e.preventDefault();
    if (ocupado || etapa!=="senha") return;
    const senha=el("at-senha").value, confirmacao=el("at-conf").value, b=senhaForm.querySelector("button");
    if (!/^\d{4}$/.test(senha)) return mensagem("A senha precisa ter 4 números.");
    if (senha!==confirmacao) { el("at-conf").focus(); return mensagem("As duas senhas precisam ser iguais."); }
    ocupado=true; b.disabled=true; mensagem("");
    const r=await enviar("/finalizar",{token,pedido,senha,confirmacao});
    ocupado=false; b.disabled=false;
    if (r.status===410) return encerrar("Esta autorização não pode mais ser usada.");
    if (!r.ok) return mensagem(r.rede ? "Sem conexão. Confira a internet e tente novamente." : r.j.erro || "Não consegui criar a senha. Tente novamente.");
    ++versao; clearTimeout(timer); limparGuardado();
    pedido=""; codigo=""; nomeForm.reset(); senhaForm.reset();
    history.replaceState(null,"",location.pathname);
    mostrar("fim");
  });
  if (!token) encerrar("Abra o QR do treinamento para começar.");
  else if (recuperar()) emEspera();
  else { limparGuardado(); mostrar("nome",false); }
})();
