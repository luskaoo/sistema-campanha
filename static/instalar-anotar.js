// Lembrete de instalação: uma vez por entrada autenticada, sem bloqueio diário.
(() => {
  "use strict";
  const dlg = document.getElementById("instalar");
  if (!dlg) return;
  const texto = document.getElementById("inst-txt");
  const principal = document.getElementById("inst-ok");
  const titulo = document.getElementById("inst-t");
  const anterior = document.getElementById("inst-fechar");
  const ua = navigator.userAgent || "";
  const ios = /iphone|ipad|ipod/i.test(ua) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const android = /android/i.test(ua);
  // Evita ensinar um menu que não existe em navegadores incorporados a outros apps.
  const incorporado = /FBAN|FBAV|Instagram|WhatsApp|\bwv\b/i.test(ua);
  const movel = (ios || android) && !incorporado;
  let evento = null, logado = false, mostrado = false, instaladoNestaEntrada = false;
  let timer = null;
  const standalone = matchMedia("(display-mode: standalone)");
  const instalado = () => instaladoNestaEntrada || standalone.matches ||
    navigator.standalone === true || matchMedia("(display-mode: fullscreen)").matches ||
    matchMedia("(display-mode: minimal-ui)").matches;
  const fechar = () => { if (dlg.open) fecharAnimado(dlg); };
  // Reaproveita o X e a animação padronizados do sistema.
  const x = botaoFecharModal(dlg, fechar);
  x.id = "inst-fechar";
  anterior.remove();
  const topo = topoModalX(titulo, x);
  dlg.querySelector(".conf-corpo").prepend(topo);

  function pintar() {
    if (ios) {
      texto.textContent = "No Safari, toque em Compartilhar e depois em “Adicionar à Tela de Início”. Confirme em Adicionar.";
      principal.textContent = "Entendi";
    } else if (evento) {
      texto.textContent = "Tenha o Anotar no celular, a um toque de distância.";
      principal.textContent = "Adicionar à tela inicial";
    } else {
      texto.textContent = "Abra o menu do navegador e escolha “Instalar app” ou “Adicionar à tela inicial”.";
      principal.textContent = "Entendi";
    }
    principal.hidden = false;
  }

  function bloqueado() {
    const foco = document.activeElement;
    return [...document.querySelectorAll("dialog[open]")].some(d => d !== dlg) ||
      (foco?.matches?.("input, textarea, [contenteditable=true]") && foco.getClientRects().length > 0);
  }

  // Safari pode não compartilhar o armazenamento local com o app adicionado à
  // tela inicial. Nunca induzimos essa troca se houver trabalho por recuperar.
  function trabalhoLocalPendente() {
    const parse = chave => {
      try { return JSON.parse(localStorage.getItem(chave) || "null"); }
      catch { return null; }
    };
    const itens = valor => Array.isArray(valor) && valor.length > 0;
    const fluxoPreenchido = f => !!f && [f.ruaFixa, f.ruaDigitada, f.numero]
      .some(v => typeof v === "string" && v.trim());
    try {
      if (itens(parse("fila"))) return true;
      for (let i = 0; i < localStorage.length; i++) {
        const chave = localStorage.key(i);
        if (!chave) continue;
        if (chave.startsWith("anotar-nc:") && chave.endsWith(":fila")) {
          if (itens(parse(chave))) return true;
        } else if (/^anotar-registro-v2:[^:]+:[^:]+$/.test(chave)) {
          if (itens(parse(chave))) return true;
        } else if (/^anotar-registro-v2:[^:]+:[^:]+:fluxo$/.test(chave)) {
          // Com rascunho vazio, o fluxo atual deve ter referência vazia.
          const f = parse(chave);
          const atual = parse(chave.slice(0, -":fluxo".length));
          const ref = Array.isArray(atual) && atual.length ? atual.at(-1)?.chave || "" : "";
          if (f && f.ref === ref && fluxoPreenchido(f)) return true;
        } else if (/^anotar-registro-v2:[^:]+:[^:]+:descartado$/.test(chave)) {
          const a = parse(chave);
          if (a?.contexto === chave.slice(0, -":descartado".length) &&
              Number.isFinite(a.expira) && a.expira > Date.now() &&
              (itens(a.itens) || fluxoPreenchido(a.fluxo))) return true;
        }
      }
      return false;
    } catch {
      // Se não conseguimos verificar o armazenamento, não arriscamos trocar de contexto.
      return true;
    }
  }

  function tentar() {
    clearTimeout(timer);
    timer = null;
    if (!movel || !logado || mostrado || instalado() || !navigator.onLine ||
        document.visibilityState !== "visible" || bloqueado()) return;
    if (trabalhoLocalPendente()) {
      // Adia para a próxima entrada, mesmo que a fila seja concluída nesta tela.
      mostrado = true;
      return;
    }
    pintar();
    if (!dlg.open) {
      dlg.showModal();
      mostrado = true;
    }
  }

  function agendar(delay = 600) {
    clearTimeout(timer);
    timer = null;
    if (movel && logado && !mostrado && !instalado()) {
      timer = setTimeout(tentar, delay);
    }
  }

  window.anotarInstalacao = {
    atualizar(autenticado) {
      const nova = !!autenticado;
      if (!nova) {
        logado = false;
        mostrado = false;
        clearTimeout(timer);
        timer = null;
        fechar();
      } else {
        // Uma mudança de aba interna, atualização ou carregamento de dados não é nova entrada.
        const primeira = !logado;
        logado = true;
        if (primeira || !mostrado) agendar();
      }
    }
  };

  if (movel && !ios) {
    window.addEventListener("beforeinstallprompt", e => {
      e.preventDefault();
      if (instalado()) return;
      evento = e;
      if (dlg.open) pintar();
      else agendar();
    });
  }
  window.addEventListener("appinstalled", () => {
    instaladoNestaEntrada = true;
    evento = null;
    clearTimeout(timer);
    fechar();
  });
  standalone.addEventListener?.("change", () => {
    if (instalado()) fechar();
    else agendar();
  });
  window.addEventListener("storage", () => {
    if (dlg.open && trabalhoLocalPendente()) fechar();
  });
  window.addEventListener("online", () => agendar());
  document.addEventListener("visibilitychange", () => agendar());
  // close não borbulha, mas chega à fase de captura. Aguarda o modal atual fechar.
  document.addEventListener("close", () => agendar(), true);
  document.addEventListener("focusout", () => agendar(), true);
  window.addEventListener("pageshow", e => {
    if (e.persisted) {
      mostrado = dlg.open;
      agendar();
    }
  });
  dlg.addEventListener("cancel", e => { e.preventDefault(); fechar(); });
  dlg.addEventListener("click", e => { if (e.target === dlg) fechar(); });
  principal.addEventListener("click", () => {
    // Outra aba pode ter recebido novas anotações após a abertura deste convite.
    if (trabalhoLocalPendente()) { fechar(); return; }
    if (!ios && evento) {
      const e = evento;
      evento = null;
      // prompt() precisa permanecer no gesto explícito do usuário.
      try { Promise.resolve(e.prompt()).catch(() => {}); }
      catch { /* navegador indisponível; o lembrete retorna numa próxima entrada */ }
    }
    fechar();
  });
})();
