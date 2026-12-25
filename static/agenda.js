/* Acompanhamentos (agenda e ficha), lançamento de visita em papel e início do app.
   Carregado depois do script do index.html: usa $, el, chamar, aviso, eu etc. */
const RESULTADOS = { nc: "NC · Não em casa", conversa: "Atendeu", re: "RE · Revisitar", eb: "EB · Interesse em estudo bíblico", sem_interesse: "Sem interesse no momento", nao_visitar: "Pediu para não receber visitas" };
const TIPOS_FICHA = { re: "RE · Revisitar", eb: "EB · Interesse em estudo", estudo: "Estudo em andamento" };
const compromisso = (f) => (f.dia ? br(f.dia, f.hora) : "A combinar");
const lugar = (f) => `${f.endereco}, ${f.numero}${f.unidade ? " · " + f.unidade : ""}`;

/* ---------- campos extras do formulário ---------- */
let acompFicha = null, acompMeu = null; // acompanhamento ligado à visita que está sendo digitada
let continua = null; // "Nova tentativa": o card em que a visita digitada vai entrar
let cardAlvo = null, distinta = false, ultimaInfo = {}; // endereço parecido: a pessoa confirmou "é este" (card) ou "é outra unidade"
let equipe = { contas: [], sem_acesso: [] };
try { equipe = JSON.parse(ler("equipe")) || equipe; } catch {}
const emNome = () => !$("#em-nome-campo").hidden && $("#em-nome").checked;
function segueFicha() { // mostra "próximo retorno" e contato?
  const r = $("#resultado").value;
  return r === "re" || r === "eb" || (!!(acompFicha || acompMeu) && r === "conversa");
}

function ajustarForm() {
  const pode = !!eu && eu.tipo !== "publicador";
  $("#em-nome-campo").hidden = !pode;
  if (!pode) $("#em-nome").checked = false;
  $("#quem-bloco").hidden = !emNome();
  $("#em-nome-btn")?.setAttribute("aria-expanded", String(emNome()));
  mostrarQuemAtivo();
  $("#hora-rotulo").textContent = emNome() ? "Hora (se anotada)" : "Hora";
  $("#seguimento").hidden = !segueFicha();
  $("#resp-campo").hidden = !emNome();
  $("#aviso-nao").hidden = $("#resultado").value !== "nao_visitar";
}

function mostrarQuemAtivo() {
  const p = $("#quem-ativo"); if (!p) return;
  const s = $("#quem");
  const nome = emNome() && s.value ? s.selectedOptions[0]?.textContent : "";
  p.textContent = nome ? "Registrando por: " + nome : "";
  p.hidden = !nome;
}
function opcoesPublicadorPapel(incluirEu=false) {
  return [
    ...(equipe.contas_papel || equipe.contas).filter(u=>incluirEu||u.id!==eu?.id).map(u=>["id:"+u.id,u.nome]),
    ...equipe.sem_acesso.map(p=>["pub:"+p.id,p.nome+" (sem acesso)"]),
  ];
}
function opcoesQuem() {
  const s = $("#quem"), atual = s.value, q = norm($("#quem-busca").value.trim());
  const lista = opcoesPublicadorPapel().filter(([v, n]) => v === atual || norm(n).includes(q));
  s.replaceChildren(new Option(lista.length ? "Escolha quem fez" : "Ninguém com esse nome", ""), ...lista.map(([v, n]) => new Option(n, v)));
  s.value = atual;
  if (!s.value && q && lista.length === 1) s.value = lista[0][0];
  mostrarQuemAtivo();
}

// quem responde: por padrão quem fez a visita, se usa o app; senão quem está lançando
function sugerirResponsavel() {
  const [tipo, id] = $("#quem").value.split(":");
  $("#resp").value = String(tipo === "id" ? id : eu?.id);
}

async function carregarEquipe() {
  try {
    const r = await fetch("/api/equipe");
    if (!r.ok) return;
    equipe = await r.json();
    guardar("equipe", JSON.stringify(equipe)); // o lançamento em papel funciona sem sinal
  } catch { return; }
  opcoesQuem();
  const resp = $("#resp"), antes = resp.value;
  resp.replaceChildren(...equipe.contas.map((u) => new Option(u.nome, u.id)));
  resp.value = antes;
  if (!resp.value) sugerirResponsavel();
}

function extras() {
  const r = $("#resultado").value, d = { resultado: r, falou: r ? r !== "nc" : null };
  if (emNome()) d.em_nome = $("#quem").value;
  const ficha = acompFicha || acompMeu;
  if (ficha) d.acomp = ficha;
  if (continua && !emNome()) d.continua = continua;
  if (cardAlvo) d.card = cardAlvo;
  if (distinta) d.distinta = true;
  if (segueFicha()) {
    Object.assign(d, { proximo_dia: $("#p-dia").value, proximo_hora: $("#p-hora").value, contato: $("#contato").value.trim(), contato_tel: $("#contato-tel").value.trim(), consentiu: $("#consentiu").checked });
    if (emNome() && $("#resp").value) d.responsavel = +$("#resp").value;
  }
  return d;
}

function limparExtras() {
  ["#resultado", "#p-dia", "#p-hora", "#contato", "#contato-tel"].forEach((s) => ($(s).value = ""));
  $("#consentiu").checked = false;
  acompFicha = acompMeu = continua = cardAlvo = null; distinta = false;
  if (emNome()) $("#data").value = ""; // ficha de papel: a data é a anotada, não a de hoje
  ajustarForm();
}

function mostrarUltima(u) {
  const p = $("#ultima"), txt = [];
  ultimaInfo = u; acompMeu = u.meu || null;
  p.replaceChildren();
  if (u.nao_visitar) txt.push("Este endereço pediu para não receber visitas.");
  else {
    if (u.existe) txt.push("Este endereço já está cadastrado.");
    if (u.data) txt.push(`Última tentativa: ${br(u.data, u.hora)} · ${u.falou ? "Atendeu" : "Não em casa"}`);
    if (u.estudo_aceito) txt.push("Este endereço já tem um estudo.");
    else if (u.acompanhado) txt.push(u.meu ? (usarRegistroV2()?"Revisita em Meus registros":"Está na sua agenda") : "Já tem acompanhamento");
  }
  if (txt.length) p.append(el("p", "", txt.join(" · ")));
  const acoes = el("div", "acoes");
  if (u.existe && !u.nao_visitar) {
    if (eu.tipo !== "publicador" || u.existe.meu) acoes.append(botao("Abrir registro", "ghost", abrirRegistro)); // publicador só abre os próprios
    if (u.existe.pode_tentar && (!usarRegistroV2() || formularioV1)) {
      const marcado = "✓ Nova tentativa neste card";
      acoes.append(botao(continua === u.existe.id ? marcado : "Nova tentativa", "ghost", (b) => {
        continua = u.existe.id; acompFicha = u.meu || null; b.textContent = marcado; ajustarForm();
        aviso("A tentativa entra no mesmo card, com o próximo número.");
      }));
    }
  }
  if (u.parecidos && !u.nao_visitar) {
    p.append(el("p", "", cardAlvo ? "Confirmado: é o endereço já cadastrado." : distinta ? "Confirmado: é outra unidade, em card separado." : "Pode ser um endereço já cadastrado, digitado de outro jeito. Confira antes de enviar."));
    if (u.dica && !cardAlvo && !distinta) p.append(el("p", "", u.dica));
    acoes.append(botao("Ver possíveis correspondências", "ghost", () => abrirDuvida(u, aplicarEscolha)));
  }
  if (acoes.children.length) p.append(acoes);
  p.hidden = !p.children.length;
  p.classList.toggle("alerta", !!u.nao_visitar || !!(u.parecidos && !cardAlvo && !distinta));
  ajustarForm();
}
function aplicarEscolha(e) { cardAlvo = e.card || null; distinta = !!e.distinta; mostrarUltima(ultimaInfo); }
function abrirRegistro() {
  const pub = eu.tipo === "publicador", busca = (fim.value.trim() + " " + (sem.checked ? "" : num.value.trim())).trim();
  if (typeof escolherVisaoRegistros !== "function") { // página antiga que ainda estava aberta
    $(pub ? "#meus-busca" : "#busca").value = busca;
    return ir(pub ? "meus" : "registros", true);
  }
  escolherVisaoRegistros(pub ? "meus" : "congregacao");
  limparFiltrosRegistros(); marcarPeriodoRegistros("campanha");
  $("#busca").value = busca;
  ir(pub && typeof exibirRegistros === "function" ? "meus" : "registros", true);
}
/* endereço parecido já cadastrado: "é este" liga ao card; "é outra unidade" cria separado. Nunca une sozinho */
function abrirDuvida(info, aplicar, sobre) {
  const c = $("#ficha-corpo"), lista = el("ul", "escolhas"), t = el("h3", "", "Este endereço já está cadastrado?");
  c.oninput = null; t.id = "ficha-t";
  for (const x of info.parecidos) {
    const li = el("li");
    li.append(el("strong", "", `${x.endereco}, ${x.numero === "S/N" ? "sem número" : x.numero}`), el("span", "", x.unidade), el("small", "", x.data ? `${nTentativas(x.tentativas)} · última em ${br(x.data)}` : "Endereço já cadastrado"),
      botao("É este endereço", "ghost", () => { fecharAnimado($("#ficha")); aplicar({ card: x.chave }); }));
    lista.append(li);
  }
  const dlg = $("#ficha"), x = botaoFecharModal(dlg);
  c.replaceChildren(topoModalX(t, x), ...(sobre ? [el("p", "comp", sobre)] : []), el("p", "", "Achamos endereço parecido. Se for o mesmo lugar, a tentativa entra no mesmo card e recebe o próximo número."),
    ...(info.dica ? [el("p", "ultima alerta", info.dica)] : []), lista,
    botao("É outra unidade: cadastrar separado", "send", () => { fecharAnimado(dlg); aplicar({ distinta: true }); }));
  if (!dlg.open) dlg.showModal();
  x.focus({preventScroll:true});
}

$("#em-nome-btn")?.addEventListener("click", () => {
  if ($("#em-nome-campo").hidden) return;
  const op = $("#em-nome");
  if (!op.checked) {
    op.checked = true;
    op.dispatchEvent(new Event("change", { bubbles: true }));
  }
  $("#quem-busca").focus();
});
$("#em-nome-parar")?.addEventListener("click", () => {
  const op = $("#em-nome");
  op.checked = false;
  op.dispatchEvent(new Event("change", { bubbles: true }));
  $("#em-nome-btn").focus();
});
$("#em-nome").addEventListener("change", () => {
  $("#data").value = emNome() ? "" : hoje(); $("#hora").value = emNome() ? "" : agora();
  if (emNome()) carregarEquipe();
  ajustarForm(); sugerirResponsavel();
});
$("#quem-busca").addEventListener("input", () => { opcoesQuem(); sugerirResponsavel(); });
$("#quem").addEventListener("change", () => { sugerirResponsavel(); mostrarQuemAtivo(); });
$("#resultado").addEventListener("change", ajustarForm);
[fim, num, $("#bloco"), $("#apto"), $("#complemento"), sem].forEach((x) => x.addEventListener("input", () => { acompFicha = continua = cardAlvo = null; distinta = false; ajustarForm(); }));
$("#novo-pub").addEventListener("click", async () => {
  const nome = $("#quem-busca").value.trim(), m = $("#m-quem");
  if (nome.length < 2) { m.textContent = "Digite o nome na busca e toque de novo."; return; }
  const res = await chamar("POST", "/api/publicadores", { nome });
  if (!res.ok) { m.textContent = res.rede ? SEM_REDE : res.erro; return; }
  m.textContent = ""; $("#quem-busca").value = "";
  await carregarEquipe();
  $("#quem").value = `pub:${res.id}`; sugerirResponsavel(); mostrarQuemAtivo();
  aviso(`${res.nome} cadastrado sem acesso.`);
});

/* ---------- minha agenda ---------- */
let agenda = null, fichaAberta = null, agendaVez = 0, agendaGestaoAberta = false;

function cartaoAgenda(f) {
  const it = el("article", "item pessoa"), quem = el("div");
  quem.append(el("p", "endereco", lugar(f)));
  const ativa = f.estado === "ativo" && agenda?.campanha_aberta;
  const naoVisitar=f.estado==="nao_visitar";
  const situacao = naoVisitar ? "Pediu para não receber visitas" : f.aceito_dia ? "Aceito em " + br(f.aceito_dia) : ativa ? compromisso(f)
    : f.estado === "ativo" ? "Não concluído na campanha" : "Encerrado";
  quem.append(el("p", naoVisitar ? "data resultado-nao-visitar" : "data", situacao));
  if (f.contato) quem.append(el("p", "comp", f.contato));
  it.append(quem);
  if (ativa && !agenda.compartilhadas.some(x => x.id === f.id)) it.append(
    botao("Registrar retorno", "send", () => abrirRetornoCampanha(f)),
    botao("Remarcar", "ghost", () => abrirRemarcacao(f)),
    botao("Mais opções", "ghost", () => abrirFicha(f.id)));
  else it.append(botao("Abrir ficha", "ghost", () => abrirFicha(f.id)));
  return it;
}

function cartaoPedido(p) {
  const it = el("article", "item pessoa"), acoes = el("div", "pessoa-acoes");
  it.append(el("p", "endereco", lugar(p)), el("p", "data", `${p.de} quer transferir para você · ${compromisso(p)}`));
  for (const [txt, decisao] of [["Aceitar", "aceitar"], ["Recusar", "recusar"]]) {
    const b = el("button", "ghost", txt);
    b.type = "button";
    b.onclick = async () => {
      b.disabled = true;
      const res = await chamar("POST", `/api/transferencias/${p.pedido}/${decisao}`, {});
      aviso(res.ok ? (decisao === "aceitar" ? "Agora é com você." : "Pedido recusado.") : res.rede ? SEM_REDE : res.erro);
      carregarAgenda();
    };
    acoes.append(b);
  }
  it.append(acoes);
  return it;
}

function desenharAgenda() {
  const lista = $("#agenda-lista"); lista.replaceChildren();
  if (!agenda) return;
  const grupo = (titulo, itens, recolhido = false, cartaoDe = cartaoAgenda) => {
    if (!itens.length) return;
    const caixa = el("div", "dia-cards");
    caixa.append(...itens.map(cartaoDe));
    if (recolhido) {
      const d = el("details", "historico-fechado");
      d.append(el("summary", "", titulo + " (" + itens.length + ")"), caixa); lista.append(d);
    } else lista.append(el("h3", "grupo", titulo + " (" + itens.length + ")"), caixa);
  };
  const ativas = agenda.campanha_aberta ? agenda.minhas.filter(f => f.estado === "ativo") : [];
  grupo("Pedidos de transferência", agenda.pedidos, false, cartaoPedido);
  if (ativas.length) grupo("A revisitar", [...ativas].sort((a,b) => (a.dia || "9999").localeCompare(b.dia || "9999")));
  else lista.append(el("p", "vazio", agenda.campanha_aberta ? "Nenhuma revisita pendente." : "Campanha encerrada. As transferências continuam disponíveis."));
  grupo("Estudos aceitos", agenda.minhas.filter(f => f.aceito_dia), true);
  grupo("Histórico da campanha", agenda.minhas.filter(f => !f.aceito_dia && !ativas.includes(f)), true);
  grupo("Compartilhadas comigo", agenda.compartilhadas, true);
  if (eu && eu.tipo !== "publicador") {
    const painel = secao("Responsáveis e transferências");
    painel.id = "agenda-gestao";
    painel.open = agendaGestaoAberta;
    const itens = el("div", "dia-cards");
    painel.append(itens); lista.append(painel);
    painel.querySelector("summary").addEventListener("click", () => { agendaGestaoAberta = !painel.open; });
    const carregarGestao = async () => {
      if (!painel.open || !painel.isConnected) return;
      const r = await chamar("GET", "/api/agenda/responsaveis");
      if (!painel.isConnected) return;
      itens.replaceChildren();
      if (!r.ok) { itens.append(el("p", "erro", r.rede ? SEM_REDE : r.erro)); return; }
      if (!r.itens.length) itens.append(el("p", "resumo", "Nenhuma ficha para acompanhar."));
      for (const f of r.itens) {
        const card = el("article", "item pessoa");
        card.append(el("strong", "", lugar(f)),
          el("p", "data", (f.aceito_dia ? "Estudo aceito · " : "") + "Responsável: " + (f.responsavel || "Não informado")),
          ...(f.proximo ? [el("p", "data", "Aguardando aceite de " + f.proximo)] : []),
          ...(f.estado !== "encerrado" ? [botao(f.proximo ? "Gerenciar transferência" : "Indicar próximo responsável", "ghost", () => fichaTransferencia(f))] : []));
        if (eu.tipo === "master") card.append(botao("Enviar para a lixeira", "ghost perigo", () => confirmarLixeiraAgenda(f)));
        itens.append(card);
      }
    };
    painel.addEventListener("toggle", carregarGestao);
  }
}

async function carregarAgenda(modo) {
  const vez = ++agendaVez, conta = eu?.id, cong = eu?.congregacao?.id;
  if (!conta) return;
  const atual = () => vez === agendaVez && conta === eu?.id && cong === eu?.congregacao?.id;
  try {
    const r = await fetch("/api/agenda");
    if (!atual()) return;
    if (r.status === 401) return deslogar();
    if (!r.ok) throw Error();
    const dados = await r.json();
    if (!atual()) return;
    if (modo==="atualizar" && JSON.stringify(agenda)===JSON.stringify(dados)) return;
    agenda = dados;
  } catch {
    if (atual() && !agenda) $("#agenda-lista").replaceChildren(el("div", "vazio", "Sem conexão: a agenda aparece quando o sinal voltar."));
    return;
  }
  const n = agenda.pedidos.length;
  $("#agenda-rotulo").textContent = n ? "Agenda (" + n + ")" : "Agenda";
  if (!usarRegistroV2()) desenharAgenda();
  else if (!$("#meus").hidden && regPronta) desenharRegistros();
}

function limparAgenda() {
  agendaVez++; agendaGestaoAberta = false; agenda = null; fichaAberta = null; acompFicha = acompMeu = continua = null;
  $("#agenda-lista").replaceChildren(); $("#agenda-rotulo").textContent = "Agenda";
  $("#ficha-corpo").replaceChildren(); $("#ficha").close();
}

function abrirRetornoCampanha(f) {
  const dlg = $("#ficha"), c = $("#ficha-corpo"), t = el("h3", "", "Como foi o retorno?");
  t.id = "ficha-t"; c.oninput = null;
  const opcoes = [["remarcar", "Remarcar", "re"], ["aceitou", "Aceitou estudo", "eb"], ["nao_visitar", "Não visitar", "nao_visitar"]];
  const lista = el("div", "dia-cards retorno-opcoes"), rodape = el("div"), dia = el("input"), hora = el("input"), msg = el("p", "erro");
  dia.type = "date"; dia.id = "retorno-dia"; dia.min = hojePT(); dia.max = agenda?.campanha_fim || "2027-01-31";
  hora.type = "time"; hora.id = "retorno-hora"; hora.disabled = true;
  dia.oninput = () => { hora.disabled = !dia.value; if (!dia.value) hora.value = ""; };
  msg.setAttribute("role", "alert");
  let selecionado = "", chaveRetorno = novaChave();
  const observacao = el("textarea"); observacao.id = "retorno-obs"; observacao.maxLength = 1000;
  const campoObs = campo("Observações (opcional)", observacao);
  const compromisso = el("div", "retorno-compromisso");
  compromisso.append(campo("Próxima visita (opcional)", dia), campo("Hora (opcional)", hora));
  const salvar = botao("Salvar retorno", "send retorno-salvar", async b => {
    if (!selecionado || b.disabled) return;
    msg.textContent = "";
    if (!compromisso.hidden && !dia.reportValidity()) return;
    if (observacao.required && !observacao.value.trim()) {
      msg.textContent = "Informe o motivo em Observações.";
      observacao.focus(); return;
    }
    const resultado = selecionado;
    b.disabled = fechar.disabled = true;
    lista.querySelectorAll("button").forEach(x => { x.disabled = true; });
    const r = await chamar("POST", "/api/acompanhamentos/" + f.id + "/retorno-campanha", {
      resultado, dia: compromisso.hidden ? "" : dia.value, hora: compromisso.hidden ? "" : hora.value,
      chave: chaveRetorno, obs: campoObs.hidden ? "" : observacao.value.trim()
    });
    if (r.ok) recarregar();
    if (!dlg.open || !t.isConnected) return;
    b.disabled = fechar.disabled = false;
    lista.querySelectorAll("button").forEach(x => { x.disabled = false; });
    if (!r.ok) { msg.textContent = r.rede ? SEM_REDE : r.erro; return; }
    dlg.close();
    if (resultado === "aceitou") {
      celebrarRegistro("Parabéns, tchê!", true);
      aviso("Estudo aceito. Parabéns, tchê!");
    } else aviso("Retorno registrado.");
  });
  compromisso.hidden = rodape.hidden = true;
  rodape.append(compromisso, campoObs, msg, salvar);
  for (const [id, texto, cor] of opcoes) {
    const opcao = botao(texto, "chip v2-cor-resultado", b => {
      if (selecionado !== id) chaveRetorno = novaChave();
      selecionado = id;
      lista.querySelectorAll("button").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
      compromisso.hidden = id !== "remarcar";
      campoObs.hidden = id === "aceitou";
      observacao.required = id === "nao_visitar";
      campoObs.querySelector("label").textContent = observacao.required ? "Observações: motivo" : "Observações (opcional)";
      rodape.hidden = false;
      msg.textContent = "";
    });
    opcao.dataset.resultado = cor;
    opcao.setAttribute("aria-pressed", "false");
    lista.append(opcao);
  }
  const fechar = botaoFecharModal(dlg);
  c.replaceChildren(topoModalX(t, fechar), el("p", "data", lugar(f)), lista, rodape);
  if (!dlg.open) dlg.showModal();
  fechar.focus({preventScroll:true});
}
async function fichaTransferencia(f) {
  const dlg = $("#ficha"), c = $("#ficha-corpo"), t = el("h3", "", "Transferir acompanhamento");
  t.id = "ficha-t"; c.oninput = null;
  const x = telaComModalX() ? botaoFecharModal(dlg) : null;
  c.replaceChildren(x ? topoModalX(t, x) : t, el("p", "data", lugar(f)));
  if (!dlg.open) dlg.showModal();
  x?.focus({preventScroll:true});
  const obs=el("textarea");obs.id="transferencia-observacao";obs.maxLength=1000;obs.placeholder="O que conversaram, assunto para retomar, melhor horário...";
  const trocar = async (para, b) => {
    b.disabled = true; if(x)x.disabled = true;
    const r = await chamar("POST", "/api/acompanhamentos/" + f.id + "/transferir", { para, campanha: true, observacao:para?obs.value.trim():"" });
    b.disabled = false; if(x)x.disabled = false;
    if (!r.ok) return aviso(r.rede ? SEM_REDE : r.erro);
    dlg.close(); aviso(para ? "Pedido enviado. A responsabilidade só muda quando a pessoa aceitar." : "Pedido cancelado.");
    carregarAgenda();
    if(typeof modoResponsaveis==="function"&&modoResponsaveis())carregarRegistros();
  };
  const proximo = f.proximo || f.transferindo_para;
  if (proximo) {
    c.append(el("p", "data", "Aguardando aceite de " + proximo), botao("Cancelar pedido", "ghost", b => trocar(null, b)));
  } else {
    await carregarEquipe();
    if (!dlg.open || !t.isConnected) return;
    const excluir = f.responsavel_id || eu?.id;
    const para = escolha("camp-para", [["", "Escolha a pessoa"], ...equipe.contas.filter(u => u.tipo !== "master" && u.id !== excluir).map(u => [u.id, u.nome])]);
    c.append(campo("Próximo responsável", para),el("p","data","Se possível, deixe informações úteis para quem vai continuar a visita."),campo("Observações (opcional)",obs), botao("Pedir transferência", "send", b => {
      if (!para.value) return aviso("Escolha a pessoa.");
      trocar(+para.value, b);
    }));
  }
  if(!x)c.append(botao("Fechar", "ghost", () => fecharAnimado(dlg)));
}

/* ---------- ficha do acompanhamento ---------- */
function botao(txt, classe, fn) {
  const b = el("button", classe, txt);
  b.type = "button"; b.onclick = () => fn(b);
  return b;
}
function campo(rotulo, controle) {
  const d = el("div", "field"), l = el("label", "", rotulo);
  l.htmlFor = controle.id; d.append(l, controle);
  return d;
}
function secao(titulo, ...filhos) {
  const d = el("details", "secao");
  d.append(el("summary", "", titulo), ...filhos);
  return d;
}
function escolha(id, opcoes) {
  const s = el("select"); s.id = id;
  s.append(...opcoes.map(([v, t]) => new Option(t, v)));
  return s;
}

async function acaoFicha(nome, corpo, feito) {
  const id = fichaAberta;
  const res = await chamar("POST", `/api/acompanhamentos/${id}/${nome}`, corpo);
  if (!res.ok) return aviso(res.rede ? SEM_REDE : res.erro);
  aviso(feito);
  carregarAgenda(); abrirFicha(id);
}

/* preenche o formulário com o local; o resultado quem escolhe é a pessoa */
function abrirTentativa(local) {
  if (!versaoUm()) { aviso("Use Meus registros para registrar o retorno ou Não em Casa para uma nova tentativa."); return false; }
  formularioV1 = true;
  ir("registrar", true);
  limparCampos(); $("#em-nome").checked = false;
  fim.value = local.endereco; guardar("endereco", local.endereco);
  sem.checked = local.numero === "S/N"; num.disabled = sem.checked; num.value = sem.checked ? "" : local.numero;
  $("#complemento").value = local.complemento; $("#bloco").value = local.bloco || ""; $("#apto").value = local.apto || "";
  $("#data").value = hoje(); $("#hora").value = agora();
  chave = null;
  ajustarForm(); verUltima();
  return true;
}
function registrarTentativa(f) {
  $("#ficha").close();
  if (!abrirTentativa(f)) return;
  acompFicha = f.id;
  ajustarForm();
  aviso("Preencha a tentativa. Se quiser, marque o próximo retorno.");
}
function novaTentativa(card) {
  if (!abrirTentativa(card)) return;
  continua = card.id; acompFicha = card.acomp;
  ajustarForm();
  aviso("Endereço preenchido. Escolha o resultado.");
}

function corrigirRegistro(t) {
  if (usarRegistroV2() && regVisao !== "piloto" && window.AnRegistroV2?.editarTentativa) return window.AnRegistroV2.editarTentativa(t);
  const c = $("#ficha-corpo");
  const titulo = el("h3", "", `Corrigir ${t.visita ? ordinal(t.visita) : "tentativa"}`); titulo.id = "ficha-t";
  const entrada = (id, tipo, valor) => { const i = el(tipo === "textarea" ? "textarea" : "input"); i.id = id; if (tipo !== "textarea") i.type = tipo; i.value = valor; return i; };
  const campos = {
    data: entrada("co-data", "date", t.data), hora: entrada("co-hora", "time", t.hora),
    // registro antigo pode ter número fora da lista: ele continua como opção, para a correção não apagar
    territorio: escolha("co-territorio", [["", "Sem território"], ...[...new Set([...TERRITORIOS, t.territorio].filter(Boolean))].map((n) => [n, n])]),
    endereco: entrada("co-endereco", "text", t.endereco), numero: entrada("co-numero", "text", t.numero),
    bloco: entrada("co-bloco", "text", t.bloco), apto: entrada("co-apto", "text", t.apto), complemento: entrada("co-comp", "text", t.complemento),
    resultado: escolha("co-resultado", Object.entries(RESULTADOS)),
    obs: entrada("co-obs", "textarea", t.obs),
  };
  campos.resultado.value = t.resultado;
  campos.territorio.value = t.territorio;
  const msg = el("p", "msg"); msg.setAttribute("role", "alert");
  let confirmar = false;
  const salvar = botao("Salvar correção", "send", async (b) => {
    const corpo = Object.fromEntries(Object.entries(campos).map(([k, x]) => [k, x.value.trim()]));
    if (/^s\/?n$/i.test(corpo.numero)) corpo.numero = "S/N";
    b.disabled = true;
    const res = await chamar("PUT", `/api/visitas/${t.id}`, { ...corpo, obs_anterior: t.obs || "", resultado_anterior: t.resultado || (t.falou?"conversa":"nc"), confirmar, numero_livre: usarRegistroV2() });
    b.disabled = false;
    if (res.status === 409 && res.recarregar) { msg.textContent = res.erro; b.disabled = true; recarregar(); return; }
    if (res.status === 409) { confirmar = true; msg.textContent = res.erro; b.textContent = "Confirmar correção"; return; }
    if (!res.ok) { msg.textContent = res.rede ? "Sem conexão: a correção precisa de sinal." : res.erro; return; }
    fecharAnimado($("#ficha"));
    aviso("Tentativa corrigida.");
    recarregar();
  });
  const x = botaoFecharModal($("#ficha"));
  c.replaceChildren(topoModalX(titulo, x), campo("Data", campos.data), campo("Hora", campos.hora), campo("Número do território", campos.territorio), campo("Endereço", campos.endereco), campo("Número (ou S/N)", campos.numero), campo("Torre/Bloco", campos.bloco), campo("Apartamento/Unidade", campos.apto), campo("Complemento", campos.complemento),
    campo("Resultado", campos.resultado), campo("Observações", campos.obs), msg, salvar);
  c.oninput = () => { confirmar = false; salvar.textContent = "Salvar correção"; msg.textContent = ""; }; // mudou algo: avisa de novo
  $("#ficha").showModal();
}

function recarregar() {
  if (typeof carregarRegistros === "function") {
    if (typeof paginaRegistrosAberta === "function" ? paginaRegistrosAberta() : !$("#registros").hidden) carregarRegistros();
  } else {
    if (!$("#registros").hidden) carregar();
    if (!$("#meus").hidden) carregarMeus();
  }
  carregarAgenda();
}

/* confirmação genérica (exclusões, união, contas). acao(motivo, {pintar, msg}) devolve true para fechar */
function confirmar({ titulo, texto, itens = [], rotulo, motivo = false, extra = null, cabecalho, acao }) {
  const dlg = $("#excluir"), corpo = $("#excluir-quem"), info = el("div"), okb = $("#excluir-ok"), m = $("#m-excluir");
  const x = $("#excluir-x"), voltar = $("#excluir-voltar");
  x.hidden = !telaComModalX(); voltar.hidden = !x.hidden;
  x.disabled = false;
  const pintar = (txt, lista = [], cab = "Ficam como estão (revise à parte, se precisar):") => {
    info.replaceChildren(el("p", "", txt));
    if (lista.length) { const ul = el("ul", "vinc"); ul.append(...lista.map((x) => { const li = el("li"); li.append(x); return li; })); info.append(el("p", "", cab), ul); }
  };
  pintar(texto, itens, cabecalho);
  const campoMotivo = motivo ? el("textarea") : null;
  corpo.replaceChildren(info);
  if (extra) corpo.append(extra);
  if (campoMotivo) { campoMotivo.id = "ex-motivo"; campoMotivo.maxLength = 300; campoMotivo.required = true; corpo.append(campo("Motivo (vai para a auditoria)", campoMotivo)); }
  $("#excluir-t").textContent = titulo; okb.textContent = rotulo; okb.hidden = false; m.textContent = "";
  okb.onclick = async () => {
    const mv = campoMotivo ? campoMotivo.value.trim() : "";
    if (campoMotivo && mv.length < 3) { m.textContent = "Escreva o motivo."; return campoMotivo.focus(); }
    okb.disabled = x.disabled = true;
    let fim;
    try { fim = await acao(mv, { pintar, msg: (t) => (m.textContent = t) }); }
    finally { okb.disabled = x.disabled = false; }
    if (fim) fecharAnimado(dlg);
  };
  if (!dlg.open) dlg.showModal();
  if(!x.hidden)x.focus({preventScroll:true});
}

async function excluirTentativa(t) {
  const url = `/api/visitas/${t.id}/excluir`, p = await chamar("POST", url, { previa: true });
  if (!p.ok) return aviso(p.rede ? SEM_REDE : p.erro);
  confirmar({
    titulo: "Excluir esta tentativa?", rotulo: "Excluir tentativa", motivo: true, itens: p.vinculos,
    texto: `${p.alvo}. ${p.restam ? `O card continua com ${nTentativas(p.restam)} e passa a mostrar a mais recente.` : "É a única tentativa: o card sai da lista."} O número não é reutilizado.`,
    acao: async (motivo, d) => {
      const r = await chamar("POST", url, { motivo });
      if (!r.ok) { d.msg(r.rede ? SEM_REDE : r.erro); return false; }
      aviso("Tentativa excluída."); recarregar(); return true;
    },
  });
}

async function excluirCard(v) {
  const p = await chamar("POST", "/api/cards/excluir", { chave: v.chave, previa: true });
  if (!p.ok) return aviso(p.rede ? SEM_REDE : p.erro);
  let prev = p;
  const texto = () => `${prev.alvo}: ${nTentativas(prev.n)} serão excluídas, incluindo as que não aparecem no filtro.`;
  const extra = el("div", "field"), modo = escolha("ex-destino-agenda", [["manter", "Manter acompanhamentos"], ["lixeira", "Enviar fichas à lixeira"]]);
  const lista = el("ul", "vinc");
  extra.append(campo("O que fazer com as fichas vinculadas?", modo), lista);
  const pintarAgenda = () => {
    modo.value = "manter";
    extra.hidden = !prev.fichas_agenda?.length;
    lista.replaceChildren(...(prev.fichas_agenda || []).map(f => el("li", "", `${f.situacao} · ${f.responsavel}${f.situacao === "Revisita" ? " · " + f.compromisso : ""}`)));
  };
  pintarAgenda();
  const cabecalho = "Vínculos atuais (pedidos para não receber visitas são preservados):";
  confirmar({
    titulo: "Excluir o card de Registros?", rotulo: "Excluir card", motivo: true, itens: p.vinculos, texto: texto(), extra, cabecalho,
    acao: async (motivo, d) => {
      const fichas_lixeira = modo.value === "lixeira" ? prev.fichas_agenda.map(f => f.id) : [];
      const r = await chamar("POST", "/api/cards/excluir", { chave: v.chave, n: prev.n, motivo, fichas_lixeira });
      if (r.status === 409 && typeof r.n === "number") { prev = r; pintarAgenda(); d.pintar(texto(), r.vinculos, cabecalho); d.msg(r.erro); return false; }
      if (!r.ok) { d.msg(r.rede ? SEM_REDE : r.erro); return false; }
      aviso(r.fichas_enviadas ? "Card excluído. Acompanhamentos enviados à lixeira." : "Card excluído. Os acompanhamentos foram mantidos."); recarregar(); return true;
    },
  });
}

async function unirCard(v) { // Master: compara e une explicitamente
  let j;
  try { const r = await fetch("/api/cards/parecidos?" + new URLSearchParams({ chave: v.chave })); j = await r.json(); if (!r.ok) return aviso(j.erro || "Não foi possível."); }
  catch { return aviso(SEM_REDE); }
  const resumo = (x) => {
    const li = el("li"), ts = el("ol", "vinc");
    ts.append(...x.tentativas.map((t) => el("li", "", t)));
    li.append(el("strong", "", `${x.endereco}, ${x.numero}`), el("span", "", x.unidade), ts, el("small", "", x.vinculos.length ? "Vínculos: " + x.vinculos.join("; ") : "Sem agenda nem bloqueio"));
    return li;
  };
  const este = el("ul", "escolhas"), outros = el("ul", "escolhas");
  este.append(resumo(j.este));
  for (const o of j.outros) {
    const li = resumo(o);
    li.append(botao("Unir a este card", "ghost", () => confirmar({
      titulo: "Unir os cards?", rotulo: "Unir cards",
      texto: `As ${nTentativas(j.este.tentativas.length)} de “${j.este.unidade}” passam para o card “${o.unidade}”. Datas, horários, autores, números, histórico, agenda e bloqueio ficam como estão; nada é encerrado nem transferido.`,
      acao: async (_, d) => {
        const r = await chamar("POST", "/api/cards/unir", { de: j.este.chave, para: o.chave });
        if (!r.ok) { d.msg(r.rede ? SEM_REDE : r.erro); return false; }
        fecharAnimado($("#ficha")); aviso("Cards unidos."); recarregar(); return true;
      },
    })));
    outros.append(li);
  }
  const c = $("#ficha-corpo"), t = el("h3", "", "Unir com outro card");
  t.id = "ficha-t"; c.oninput = null;
  const dlg = $("#ficha"), x = botaoFecharModal(dlg);
  c.replaceChildren(topoModalX(t, x), el("p", "data", "Compare unidade, tentativas e vínculos antes de unir."), el("h4", "grupo", "Este card"), este,
    el("h4", "grupo", "Outros cards neste endereço"), j.outros.length ? outros : el("p", "", "Nenhum outro card nesta rua e número."));
  if (!dlg.open) dlg.showModal();
  x.focus({preventScroll:true});
}

function abrirRemarcacao(f) {
  const dlg = $("#ficha"), c = $("#ficha-corpo"), titulo = el("h3", "", "Remarcar revisita");
  titulo.id = "ficha-t"; c.oninput = null;
  const dia = el("input"), hora = el("input"), msg = el("p", "erro");
  dia.type = "date"; dia.id = "fi-dia"; dia.value = f.dia; dia.min = hojePT(); dia.max = agenda?.campanha_fim || "2027-01-31";
  hora.type = "time"; hora.id = "fi-hora"; hora.value = f.hora;
  msg.setAttribute("role", "alert");
  let ocupada = false;
  const salvar = async (semDia) => {
    if (ocupada) return;
    if (!semDia && (!dia.value || !dia.checkValidity())) { msg.textContent = "Escolha uma data da campanha ou deixe a combinar."; return dia.focus(); }
    ocupada = true; botaoSalvar.disabled = combinar.disabled = x.disabled = true;
    const r = await chamar("POST", `/api/acompanhamentos/${f.id}/agendar`, {dia: semDia ? "" : dia.value, hora: semDia ? "" : hora.value, campanha: true});
    ocupada = false; botaoSalvar.disabled = combinar.disabled = x.disabled = false;
    if (!r.ok) { msg.textContent = r.rede ? SEM_REDE : r.erro; return; }
    if (dlg.open && titulo.isConnected) dlg.close();
    aviso(semDia ? "Revisita ficou a combinar." : "Revisita remarcada."); carregarAgenda();
  };
  const botaoSalvar = botao("Salvar nova data", "send", () => salvar(false));
  const combinar = botao("Deixar a combinar", "ghost", () => salvar(true));
  const x = botaoFecharModal(dlg);
  c.replaceChildren(topoModalX(titulo, x), el("p", "data", lugar(f)), campo("Nova data", dia), campo("Hora (opcional)", hora), msg, botaoSalvar, combinar);
  if (!dlg.open) dlg.showModal();
  x.focus({preventScroll:true});
}

function confirmarLixeiraAgenda(f) {
  confirmar({
    titulo: "Enviar ficha para a lixeira?", rotulo: "Enviar para a lixeira",
    texto: `${lugar(f)} será arquivado. As visitas registradas continuam, e o Master pode restaurar o acompanhamento.`,
    acao: async (_, d) => {
      const r = await chamar("POST", `/api/acompanhamentos/${f.id}/lixeira`, {});
      if (!r.ok) { d.msg(r.rede ? SEM_REDE : r.erro); return false; }
      fecharAnimado($("#ficha")); aviso("Acompanhamento enviado para a lixeira."); carregarAgenda();
      if(typeof modoResponsaveis==="function"&&modoResponsaveis())carregarRegistros();
      return true;
    },
  });
}

async function abrirFicha(id) {
  let f;
  try {
    const r = await fetch(`/api/acompanhamentos/${id}`);
    if (r.status === 401) return deslogar();
    if (!r.ok) { aviso("Você não tem mais acesso a essa ficha."); $("#ficha").close(); return carregarAgenda(); }
    f = await r.json();
  } catch { return aviso(SEM_REDE); }
  fichaAberta = id;
  const c = $("#ficha-corpo"), ativo = f.estado === "ativo";
  c.oninput = null;
  const titulo = el("h3", "", lugar(f)); titulo.id = "ficha-t";
  const naoVisitar=f.estado==="nao_visitar";
  const situacao = naoVisitar ? "Pediu para não receber visitas" : f.aceito_dia ? "Estudo aceito em " + br(f.aceito_dia) : f.estado === "encerrado" ? "Encerrado" : f.campanha_aberta ? "A revisitar · " + compromisso(f) : "Não concluído na campanha";
  c.replaceChildren(titulo, el("p", naoVisitar ? "resultado-nao-visitar" : "", situacao), el("p", "data", `Responsável: ${f.responsavel}`));
  if (f.contato || f.telefone) c.append(el("p", "comp", [f.contato, f.telefone].filter(Boolean).join(" · ")));
  if (f.dono && (ativo || f.aceito_dia) && !usarRegistroV2()) {
    if (ativo && f.campanha_aberta) {
      c.append(botao("Registrar retorno", "send", () => abrirRetornoCampanha(f)));
      c.append(botao("Remarcar", "ghost", () => abrirRemarcacao(f)));
    }
    c.append(botao("Transferir acompanhamento", "ghost", () => fichaTransferencia(f)));
    if (ativo && f.campanha_aberta) {
      const compartilhar = secao("Quem pode ver");
      compartilhar.addEventListener("toggle", async () => {
        if (!compartilhar.open || compartilhar.children.length > 1) return;
        await carregarEquipe();
        if (!compartilhar.isConnected) return;
        const quem = escolha("fi-acesso", [["", "Escolha a pessoa"], ...equipe.contas.filter(u => u.id !== eu.id).map(u => [u.id, u.nome])]);
        const liberados = f.acessos.map(u => botao("Retirar acesso de " + u.nome, "ghost", () => acaoFicha("acesso", { usuario: u.id, pode: false }, "Acesso retirado.")));
        compartilhar.append(campo("Liberar para", quem), botao("Liberar acesso", "ghost", () => quem.value ? acaoFicha("acesso", { usuario: +quem.value, pode: true }, "Acesso liberado.") : aviso("Escolha a pessoa.")), ...liberados);
      });
      c.append(compartilhar);
    }
  }
  if (!usarRegistroV2() && (f.dono || eu.tipo === "master") && f.estado !== "nao_visitar") c.append(secao("Lixeira",
    botao("Enviar para a lixeira", "ghost perigo", () => confirmarLixeiraAgenda(f))));
  const hist = el("ul", "historico");
  for (const h of f.historico) {
    const li = el("li");
    li.append(el("small", "", `${new Date(h.quando * 1000).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })} · ${h.autor}`), el("span", "", h.texto));
    hist.append(li);
  }
  c.append(secao("Histórico", hist), botao("Fechar", "ghost", () => fecharAnimado($("#ficha"))));
  if (!$("#ficha").open) $("#ficha").showModal();
}
$("#ficha").addEventListener("cancel", (e) => {
  e.preventDefault(); if (!$("#ficha .modal-fechar-x:disabled")) fecharAnimado($("#ficha"));
});

/* ---------- lixeira (Admin, só master) ---------- */
const lxPeriodo = $("#lx-periodo");
let lxVez = 0;
const lxCalendario = disponibilidade.calendario(lxPeriodo, () => {
  lxPeriodo.open = false;
  $("#lx-cal-resumo").focus({preventScroll:true});
  carregarLixeira();
}, {prefixo:"lx-cal"});
$("#lx-cal-limpar").addEventListener("click", () => lxCalendario.limpar());
async function carregarLixeira() {
  const vez=++lxVez, q = new URLSearchParams({escopo:"atual"});
  const periodo=lxCalendario.valor(), autor=$("#lx-autor").value;
  if (autor) q.set("autor",autor);
  if (periodo) { q.set("de",periodo.inicio); q.set("ate",periodo.fim); }
  const r = await chamar("GET", "/api/lixeira?" + q);
  if (vez!==lxVez) return;
  if (!r.ok) { $("#lx-resumo").textContent = r.rede ? SEM_REDE : r.erro; return; }
  const sa = $("#lx-autor"), saAtual = sa.value;
  sa.replaceChildren(new Option("Todos os autores", ""), ...r.autores.map((a) => new Option(a.nome, a.id))); sa.value = saAtual;
  $("#lx-resumo").textContent = r.itens.length ? `${r.itens.length} ${r.itens.length === 1 ? "ficha" : "fichas"} na lixeira` : "A lixeira está vazia para este filtro.";
  $("#lixeira-lista").replaceChildren(...r.itens.map((i) => {
    const it = el("article", "item pessoa"), acoes = el("div", "pessoa-acoes");
    const dia = new Date(i.lixeira * 1000).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
    acoes.append(
      botao("Restaurar", "ghost", async () => {
        const res = await chamar("POST", `/api/lixeira/${i.id}/restaurar`, {});
        aviso(res.ok ? "Ficha restaurada." : res.rede ? SEM_REDE : res.erro); carregarLixeira();
      }),
      botao("Excluir de vez", "ghost perigo", () => confirmar({
        titulo: "Excluir de vez?", rotulo: "Excluir definitivamente",
        texto: `${lugar(i)} (${i.congregacao}) sai para sempre, com o histórico da ficha. As tentativas de visita continuam registradas. Não dá para desfazer.`,
        acao: async (_, d) => {
          const res = await chamar("POST", `/api/lixeira/${i.id}/excluir`, { confirmar: true });
          if (!res.ok) { d.msg(res.rede ? SEM_REDE : res.erro); return false; }
          aviso("Ficha excluída definitivamente."); carregarLixeira(); return true;
        },
      })),
    );
    it.append(el("p", "endereco", lugar(i)), el("p", "data", `${i.congregacao} · ${TIPOS_FICHA[i.tipo]} · enviada por ${i.por} em ${dia}`), acoes);
    return it;
  }));
}
$("#lx-autor").addEventListener("change", carregarLixeira);

/* ---------- publicadores sem acesso (Admin, só master) ---------- */
async function carregarSemAcesso() {
  await carregarEquipe();
  const lista = $("#sem-acesso-lista");
  $("#sem-acesso").hidden = !equipe.sem_acesso.length;
  lista.replaceChildren(...equipe.sem_acesso.map((p) => {
    const it = el("article", "item pessoa"), acoes = el("div", "pessoa-acoes");
    const s = escolha(`v-${p.id}`, [["", "Conta desta pessoa"], ...equipe.contas.map((u) => [u.id, u.nome])]);
    s.setAttribute("aria-label", "Conta de " + p.nome);
    acoes.append(s, botao("Vincular", "ghost", async () => {
      if (!s.value) return aviso("Escolha a conta.");
      const res = await chamar("POST", `/api/publicadores/${p.id}/vincular`, { usuario: +s.value });
      aviso(res.ok ? `${p.nome} vinculado.` : res.rede ? SEM_REDE : res.erro);
      carregarSemAcesso();
    }));
    it.append(el("p", "endereco", p.nome), acoes);
    return it;
  }));
}

/* ---------- início (depois de tudo definido) ---------- */
function iniciarAnotar() {
  aplicarConta(paginaDoHash());
  if (convite) abrirConvite();
  else if (redefinicao) abrirRedefinicao();
  enviarFila();
  atualizarPerfilRede();
  if ("serviceWorker" in navigator && !convite && !redefinicao && !location.search && navigator.onLine) {
    const prepararOffline = () => navigator.serviceWorker.register("/offline.js",{updateViaCache:"none"}).catch(() => {});
    if (document.readyState === "complete") prepararOffline();
    else window.addEventListener("load", prepararOffline, {once:true});
  }
}
function atualizarPerfilRede() {
  return chamar("GET", "/api/eu").then((res) => {
    if (res.ok && (res.id !== eu?.id || res.nome !== eu.nome || res.tipo !== eu.tipo || res.congregacao?.id !== eu.congregacao?.id || res.localizar_rua !== eu.localizar_rua)) entrou(res);
  });
}
window.addEventListener("offline", () => { if (eu && !convite && !redefinicao) aplicarConta("registrar"); });
window.addEventListener("online", () => {
  if (eu && !convite && !redefinicao) { aplicarConta(paginaDoHash()); atualizarPerfilRede(); }
});
