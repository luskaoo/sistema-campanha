(() => {
  "use strict";
  const el = id => document.getElementById(id);
  const painel = el("ag-card"), tv = el("ag-tv"), confirma = el("ag-confirma");
  const usuarios = el("usuarios"), form = el("ag-form"), cong = el("ag-cong-atual");
  const datas = el("ag-datas"), previa = el("ag-previa"), status = el("ag-status");
  const calendario = disponibilidade.calendario(datas, invalidarPrevia, {
    prefixo:"ag-cal", umDiaAoConfirmar:true, textoConfirmar:"Conferir participantes", aoIniciar:invalidarPrevia
  });
  const prever = el("ag-prever"), gerar = el("ag-gerar"), grupos = el("ag-grupos");
  const pedidos = el("ag-pedidos"), liberar = el("ag-liberar"), atualizar = el("ag-atualizar");
  const projetar = el("ag-projetar"), encerrar = el("ag-encerrar"), confirmar = el("ag-conf-encerrar");
  const filtroNome=el("ag-filtro-nome"), filtroOrigem=el("ag-filtro-origem"), filtroPriv=el("ag-filtro-priv"), filtroResumo=el("ag-filtro-resumo");
  const participantes=el("ag-participantes"), soPendentes=el("ag-so-pendentes"), filtroVinculo=el("ag-filtro-vinculo");
  let todosPedidos = [];
  filtroPriv.append(...Object.entries(disponibilidade.privilegios).map(([k,n])=>new Option(n,k)));
  const rota = "/api/ativacao-grupo";
  const dataBR = iso => /^\d{4}-\d{2}-\d{2}$/.test(iso || "") ? iso.split("-").reverse().join("/") : "";
  const horaBR = s => new Intl.DateTimeFormat("pt-BR", {hour:"2-digit", minute:"2-digit", timeZone:"America/Sao_Paulo"}).format(s * 1000);
  let conta = null, ativo = null, gruposAtuais = [], selecao = new Set(), assinatura = "", preview = null;
  let ocupado = false, timer = 0, versao = 0, lendo = false;
  const vigentes = () => conta && painel.open && !usuarios.hidden;
  const cacheNome = () => "anotar-ativacao-tv:" + conta?.id;
  function cache() {
    try { return JSON.parse(sessionStorage.getItem(cacheNome())) || {}; } catch { return {}; }
  }
  function guardar(links) { try { sessionStorage.setItem(cacheNome(), JSON.stringify(links)); } catch {} }
  const linksMemoria = new Map();
  function salvarLink(id, link, expira) {
    try {
      const url = new URL(link, location.origin);
      if (url.origin !== location.origin || url.pathname !== "/ativacao" || url.search || !/^#grupo=[\w-]{24,100}$/.test(url.hash)) return;
      const links = cache(), item = {link:url.href, expira};
      linksMemoria.set(id,item); links[id] = item;
      for (const k in links) if (links[k].expira * 1000 <= Date.now()) delete links[k];
      guardar(links);
    } catch {}
  }
  function apagarLink(id) {
    const links = cache();
    delete links[id]; linksMemoria.delete(id); guardar(links);
  }
  function linkAtivo(id) {
    const item = linksMemoria.get(id) || cache()[id];
    return item && item.expira * 1000 > Date.now() ? item.link : "";
  }
  function mensagem(t, erro=false) {
    status.textContent = t;
    status.classList.toggle("msg", erro);
    status.classList.toggle("resumo", !erro);
  }
  async function api(metodo, caminho="", dados) {
    const r = await chamar(metodo, rota+caminho, dados);
    if (!r.ok) throw Object.assign(new Error(r.rede ? "Sem conexão. Tente de novo." : r.erro), {status:r.status});
    return r;
  }
  function dadosFormulario() {
    const dia = disponibilidade.hoje();
    const {inicio,fim} = calendario.valor() || {inicio:dia,fim:dia};
    return {congregacao_id:conta?.congregacao?.id, inicio, fim, nome:filtroNome.value.trim(), origem:filtroOrigem.value.trim(), privilegio:filtroPriv.value, vinculo:filtroVinculo.value};
  }
  function atualizarAcoes() {
    prever.disabled = ocupado;
    gerar.disabled = ocupado || calendario.pendente() || !preview?.total || preview.chave !== JSON.stringify(dadosFormulario());
    liberar.disabled = ocupado || !ativo || selecao.size === 0;
    liberar.textContent = selecao.size ? "Liberar selecionados (" + selecao.size + ")" : "Liberar selecionados";
    atualizar.disabled = ocupado;
    encerrar.disabled = ocupado || !ativo;
    confirmar.disabled = ocupado || !ativo;
    grupos.disabled = ocupado;
    projetar.hidden = !ativo || !linkAtivo(ativo.id);
    projetar.disabled = ocupado;
  }
  function invalidarPrevia() {
    preview = null; previa.textContent = ""; participantes.replaceChildren(); participantes.hidden=true;
    const n=[filtroNome.value.trim(),filtroOrigem.value.trim(),filtroPriv.value,filtroVinculo.value==="todos"?"":filtroVinculo.value].filter(Boolean).length;
    filtroResumo.textContent=n ? "Filtros ("+n+")" : "Filtros";
    atualizarAcoes();
  }
  function linha(txt, tag="span") { const n = document.createElement(tag); n.textContent = txt; return n; }
  function mostrarPedidos(lista) {
    todosPedidos = lista;
    const visiveis = lista.filter(p => ["aguardando","liberado","concluido"].includes(p.estado) && (!soPendentes.checked || p.estado !== "concluido"));
    const selecionaveis = new Set(visiveis.filter(p => p.estado === "aguardando").map(p => p.id));
    for (const id of selecao) if (!selecionaveis.has(id)) selecao.delete(id);
    const sig = JSON.stringify([soPendentes.checked, lista.length, visiveis.map(p => [p.id,p.nome,p.codigo,p.estado])]);
    if (sig === assinatura) { atualizarAcoes(); return; }
    assinatura = sig;
    const foco = pedidos.contains(document.activeElement) && document.activeElement?.dataset.pedido;
    const linhas = visiveis.map(p => {
      const item = document.createElement("li"), topo = document.createElement("div");
      topo.className = "ag-pedido-linha";
      const nome = linha(p.nome,"strong"), codigo = linha(String(p.codigo).padStart(6,"0"));
      codigo.className = "ag-codigo"; codigo.setAttribute("aria-label","Código " + String(p.codigo).padStart(6,"0"));
      topo.append(nome,codigo); item.append(topo);
      if (p.estado === "aguardando") {
        const label = document.createElement("label"), c = document.createElement("input");
        label.className = "ag-conferido";
        c.type = "checkbox"; c.dataset.pedido = String(p.id); c.checked = selecao.has(p.id);
        c.setAttribute("aria-label","Conferi o código de " + p.nome + ", " + codigo.textContent);
        c.addEventListener("change", () => { if (c.checked) selecao.add(p.id); else selecao.delete(p.id); atualizarAcoes(); });
        label.append(c, linha("Conferi o código")); item.append(label);
      } else item.append(linha(p.estado === "liberado" ? "Liberado para criar senha" : "Cadastro ativado"));
      return item;
    });
    if (!linhas.length) linhas.push(linha(soPendentes.checked && lista.some(p=>p.estado==="concluido") ? "Nenhum pedido pendente." : "Nenhum pedido por enquanto.","li"));
    pedidos.replaceChildren(...linhas);
    if (foco) Array.from(pedidos.querySelectorAll("input[data-pedido]")).find(c=>c.dataset.pedido===foco)?.focus({preventScroll:true});
    atualizarAcoes();
  }
  soPendentes.addEventListener("change",()=>mostrarPedidos(todosPedidos));
  function atualizarGrupos(lista, id) {
    gruposAtuais = Array.isArray(lista) ? lista : [];
    const antes = grupos.value;
    grupos.replaceChildren(...gruposAtuais.map(g=>new Option(
      g.congregacao + " · " + dataBR(g.inicio) + (g.fim && g.fim!==g.inicio ? " a " + dataBR(g.fim) : ""),
      String(g.id)
    )));
    grupos.value = String(id || antes);
    if (!grupos.value && gruposAtuais.length) grupos.selectedIndex = 0;
    el("ag-sessoes").hidden = !gruposAtuais.length;
  }
  function marcarAtivo(g) {
    if (ativo?.id !== g?.id) { selecao.clear(); assinatura = ""; todosPedidos = []; pedidos.replaceChildren(); }
    ativo = g;
    el("ag-fila").hidden = !g;
    if (!g) pedidos.replaceChildren();
    atualizarAcoes();
  }
  async function listar(id, minVersao=versao) {
    const r = await api("GET","?escopo=atual");
    if (!vigentes() || minVersao !== versao) return;
    atualizarGrupos(r.grupos,id);
    const grupo = gruposAtuais.find(g=>String(g.id)===grupos.value);
    marcarAtivo(grupo || null);
    if (grupo) await lerPedidos();
  }
  async function lerPedidos() {
    if (!vigentes() || !ativo || lendo) return;
    const id = ativo.id, etapa = versao;
    lendo = true;
    try {
      const r = await api("GET","/"+id);
      if (!vigentes() || etapa !== versao || ativo?.id !== id) return;
      mostrarPedidos(Array.isArray(r.pedidos) ? r.pedidos : []);
    } catch (e) {
      if (!vigentes() || etapa !== versao || ativo?.id !== id) return;
      mensagem(e.message,true);
      if ([404,410].includes(e.status)) {
        apagarLink(id);
        if (tv.open) tv.close();
        atualizarGrupos(gruposAtuais.filter(g=>g.id!==id));
        marcarAtivo(gruposAtuais.find(g=>String(g.id)===grupos.value) || null);
        if (ativo) mostrarPedidos([]);
      }
    } finally { lendo = false; }
  }
  async function mutar(acao) {
    if (!vigentes() || ocupado) return;
    const etapa = versao;
    ocupado = true; atualizarAcoes(); mensagem("");
    try { await acao(() => vigentes() && etapa === versao); }
    catch (e) { if (vigentes() && etapa === versao) mensagem(e.message,true); }
    finally { if (etapa === versao) { ocupado = false; atualizarAcoes(); } }
  }
  function atualizarConta(u) {
    const permitida = u?.tipo === "master" && navigator.onLine;
    painel.hidden = !permitida;
    if (!permitida || (conta && (conta.id !== u.id || conta.congregacao?.id !== u.congregacao?.id))) {
      if ((!u || conta?.id !== u.id) && conta) {
        try { sessionStorage.removeItem(cacheNome()); } catch {}
        linksMemoria.clear();
      }
      if (tv.open) tv.close();
      if (confirma.open) confirma.close();
      painel.open = false;
    }
    conta = permitida ? u : null;
  }
  window.anotarAtivacaoGrupo = {definirConta:atualizarConta,recolher:()=>{painel.open=false;}};
  painel.addEventListener("toggle", async () => {
    if (!vigentes()) { limparPainel(); return; }
    const etapa = ++versao;
    cong.textContent = conta.congregacao?.nome || "";
    filtroNome.value=filtroOrigem.value=filtroPriv.value=""; filtroVinculo.value="fora"; el("ag-filtros").open=false; soPendentes.checked=true;
    const dia = disponibilidade.hoje(); calendario.abrir({inicio:dia,fim:dia}); invalidarPrevia();
    atualizarGrupos([]); marcarAtivo(null); mensagem("Buscando ativações abertas…");
    try { await listar(null,etapa); if (vigentes() && etapa === versao && status.textContent === "Buscando ativações abertas…") mensagem(""); }
    catch (e) { if (vigentes() && etapa === versao) mensagem(e.message,true); }
    if (!vigentes() || etapa !== versao) return;
    clearInterval(timer);
    timer = setInterval(() => { if (!ocupado && !document.hidden) lerPedidos(); },4500);
  });
  function limparPainel(){
    ++versao; clearInterval(timer); ocupado = false; timer = 0;
    if (tv.open) tv.close();
    if (confirma.open) confirma.close();
    atualizarGrupos([]); marcarAtivo(null); assinatura = ""; preview = null; mensagem("");
  }
  for(const campo of [filtroNome,filtroOrigem,filtroPriv,filtroVinculo])campo.addEventListener("input",invalidarPrevia);
  form.addEventListener("submit",e=>{
    e.preventDefault();
    if (!form.reportValidity()) return;
    calendario.confirmar(); datas.open = false;
    const dados = dadosFormulario(), chave = JSON.stringify(dados);
    mutar(async atual=>{
      const r = await api("POST","/prever",dados);
      if (!atual() || calendario.pendente() || chave !== JSON.stringify(dadosFormulario())) return;
      const total = Number(r.total) || 0;
      const lista=Array.isArray(r.participantes)?r.participantes:[];
      preview = {total:lista.length,chave,ids:lista.map(p=>p.id)};
      participantes.replaceChildren(...lista.map(p=>linha(p.nome,"li")));
      participantes.hidden=!lista.length;
      previa.textContent = total === 1 ? "1 publicador com cadastro pendente neste período." :
        total ? total + " publicadores com cadastro pendente neste período." : "Nenhum publicador com cadastro pendente neste período.";
    });
  });
  gerar.addEventListener("click",()=>{
    if (gerar.disabled || !form.reportValidity()) return;
    const dados = dadosFormulario();
    mutar(async atual=>{
      let g;
      try{g=await api("POST","",{...dados,conferidos:preview.ids});}
      catch(e){if(atual()&&e.status===409)invalidarPrevia();throw e;}
      if (!atual()) return;
      salvarLink(g.id,g.link,g.expira);
      atualizarGrupos([g,...gruposAtuais.filter(x=>x.id!==g.id)],g.id);
      marcarAtivo(g); mostrarPedidos([]);
      mensagem("QR pronto. Para exibir na TV, toque em Projetar QR na TV.");
    });
  });
  grupos.addEventListener("change",()=>{
    marcarAtivo(gruposAtuais.find(g=>String(g.id)===grupos.value) || null);
    if (ativo) { mostrarPedidos([]); lerPedidos(); }
  });
  atualizar.addEventListener("click",()=>lerPedidos());
  liberar.addEventListener("click",()=>{
    if (!ativo || !selecao.size) return;
    const id = ativo.id, ids = Array.from(selecao);
    mutar(async atual=>{
      const r = await api("POST","/"+id+"/liberar",{pedidos:ids});
      if (!atual()) return;
      selecao.clear(); assinatura = ""; mensagem(r.total === 1 ? "1 pessoa liberada." : r.total + " pessoas liberadas.");
      await lerPedidos();
    });
  });
  projetar.addEventListener("click",()=>{
    if (!ativo || tv.open) return;
    const link = linkAtivo(ativo.id);
    if (!link) return mensagem("Este QR venceu ou não está disponível neste navegador.",true);
    try {
      desenharQrLocal(el("ag-tv-qr"),link);
      el("ag-tv-cong").textContent = ativo.congregacao;
      el("ag-tv-expira").textContent = "Disponível até " + horaBR(ativo.expira) + ".";
      tv.showModal();
    } catch { mensagem("Não consegui desenhar o QR. Atualize o Anotar e tente novamente.",true); }
  });
  el("ag-tv-fechar").addEventListener("click",()=>tv.close());
  tv.addEventListener("close",()=>{ el("ag-tv-qr").replaceChildren(); if (vigentes() && !projetar.hidden) projetar.focus(); });
  encerrar.addEventListener("click",()=>{if (ativo && !confirma.open) confirma.showModal();});
  el("ag-conf-voltar").addEventListener("click",()=>confirma.close());
  confirmar.addEventListener("click",()=>{
    if (!ativo) return;
    const id = ativo.id;
    mutar(async atual=>{
      await api("POST","/"+id+"/encerrar",{});
      if (!atual()) return;
      if (confirma.open) confirma.close();
      if (tv.open) tv.close();
      apagarLink(id); atualizarGrupos(gruposAtuais.filter(g=>g.id!==id));
      marcarAtivo(gruposAtuais.find(g=>String(g.id)===grupos.value) || null);
      if (ativo) { mostrarPedidos([]); await lerPedidos(); }
      mensagem("Ativação encerrada. O QR não funciona mais.");
    });
  });
})();
