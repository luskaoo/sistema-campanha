/* Acompanhamentos (agenda e ficha), lançamento de visita em papel e início do app.
   Carregado depois do script do index.html: usa $, el, chamar, aviso, eu etc. */
const RESULTADOS = { nc: "NC · Não em casa", conversa: "Conversou", re: "RE · Revisitar", eb: "EB · Interesse em estudo bíblico", sem_interesse: "Sem interesse no momento", nao_visitar: "Pediu para não receber visitas" };
const TIPOS_FICHA = { re: "RE · Revisitar", eb: "EB · Interesse em estudo", estudo: "Estudo em andamento" };
const compromisso = (f) => (f.dia ? br(f.dia, f.hora) : "A combinar");
const lugar = (f) => `${f.endereco}, ${f.numero}${f.complemento ? " · " + f.complemento : ""}`;

/* ---------- campos extras do formulário ---------- */
let acompFicha = null, acompMeu = null; // acompanhamento ligado à visita que está sendo digitada
let equipe = { contas: [], sem_acesso: [] };
try { equipe = JSON.parse(ler("equipe")) || equipe; } catch {}
const emNome = () => !$("#em-nome-campo").hidden && $("#em-nome").checked;
function segueFicha() { // mostra "próximo retorno" e contato?
  const r = $("#resultado").value;
  return r === "re" || r === "eb" || (!!(acompFicha || acompMeu) && (r === "nc" || r === "conversa"));
}

function ajustarForm() {
  const pode = !!eu && eu.tipo !== "publicador";
  $("#em-nome-campo").hidden = !pode;
  if (!pode) $("#em-nome").checked = false;
  $("#quem-bloco").hidden = !emNome();
  $("#hora-rotulo").textContent = emNome() ? "Hora (se anotada)" : "Hora";
  $("#seguimento").hidden = !segueFicha();
  $("#resp-campo").hidden = !emNome();
  $("#aviso-nao").hidden = $("#resultado").value !== "nao_visitar";
}

function opcoesQuem() {
  const s = $("#quem"), atual = s.value, q = norm($("#quem-busca").value.trim());
  const lista = [
    ...equipe.contas.filter((u) => u.id !== eu?.id).map((u) => [`id:${u.id}`, u.nome]),
    ...equipe.sem_acesso.map((p) => [`pub:${p.id}`, `${p.nome} (sem acesso)`]),
  ].filter(([v, n]) => v === atual || norm(n).includes(q));
  s.replaceChildren(new Option(lista.length ? "Escolha quem fez" : "Ninguém com esse nome", ""), ...lista.map(([v, n]) => new Option(n, v)));
  s.value = atual;
  if (!s.value && q && lista.length === 1) s.value = lista[0][0];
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
  if (segueFicha()) {
    Object.assign(d, { proximo_dia: $("#p-dia").value, proximo_hora: $("#p-hora").value, contato: $("#contato").value.trim(), contato_tel: $("#contato-tel").value.trim(), consentiu: $("#consentiu").checked });
    if (emNome() && $("#resp").value) d.responsavel = +$("#resp").value;
  }
  return d;
}

function limparExtras() {
  ["#resultado", "#p-dia", "#p-hora", "#contato", "#contato-tel"].forEach((s) => ($(s).value = ""));
  $("#consentiu").checked = false;
  acompFicha = acompMeu = null;
  if (emNome()) $("#data").value = ""; // ficha de papel: a data é a anotada, não a de hoje
  ajustarForm();
}

function mostrarUltima(u) {
  const p = $("#ultima"), txt = [];
  acompMeu = u.meu || null;
  if (u.nao_visitar) txt.push("Este endereço pediu para não receber visitas.");
  else {
    if (u.data) txt.push(`Última tentativa aqui: ${br(u.data, u.hora)} · ${u.falou ? "Atendido" : "Não atendido"}`);
    if (u.acompanhado) txt.push(u.meu ? "Está na sua agenda" : "Já tem acompanhamento");
  }
  p.textContent = txt.join(" · ");
  p.hidden = !txt.length;
  p.classList.toggle("alerta", !!u.nao_visitar);
  ajustarForm();
}

$("#em-nome").addEventListener("change", () => {
  $("#data").value = emNome() ? "" : hoje(); $("#hora").value = "";
  if (emNome()) carregarEquipe();
  ajustarForm(); sugerirResponsavel();
});
$("#quem-busca").addEventListener("input", () => { opcoesQuem(); sugerirResponsavel(); });
$("#quem").addEventListener("change", sugerirResponsavel);
$("#resultado").addEventListener("change", ajustarForm);
[fim, num, $("#complemento"), sem].forEach((x) => x.addEventListener("input", () => { acompFicha = null; ajustarForm(); }));
$("#novo-pub").addEventListener("click", async () => {
  const nome = $("#quem-busca").value.trim(), m = $("#m-quem");
  if (nome.length < 2) { m.textContent = "Digite o nome na busca e toque de novo."; return; }
  const res = await chamar("POST", "/api/publicadores", { nome });
  if (!res.ok) { m.textContent = res.rede ? SEM_REDE : res.erro; return; }
  m.textContent = ""; $("#quem-busca").value = "";
  await carregarEquipe();
  $("#quem").value = `pub:${res.id}`; sugerirResponsavel();
  aviso(`${res.nome} cadastrado sem acesso.`);
});

/* ---------- minha agenda ---------- */
let agenda = null, filtroAgenda = "todos", fichaAberta = null;

function cartaoAgenda(f) {
  const it = el("article", "item pessoa"), topo = el("div", "item-topo"), quem = el("div");
  quem.append(el("p", "endereco", `${f.endereco}, ${f.numero}`));
  if (f.complemento) quem.append(el("p", "comp", f.complemento));
  quem.append(el("p", "data", f.estado === "encerrado" ? "Encerrado" : f.estado === "nao_visitar" ? "Não visitar" : compromisso(f)));
  if (f.contato) quem.append(el("p", "comp", f.contato));
  topo.append(quem, el("span", "pill " + (f.tipo === "re" ? "nao" : "sim"), f.tipo === "re" ? "RE" : "EB"));
  const b = el("button", "ghost", "Abrir ficha");
  b.type = "button"; b.onclick = () => abrirFicha(f.id);
  it.append(topo, b);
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
  const passa = (f) => filtroAgenda === "todos" || (filtroAgenda === "re" ? f.tipo === "re" : f.tipo !== "re");
  const grupo = (titulo, itens, cartaoDe = cartaoAgenda) => {
    if (!itens.length) return;
    const caixa = el("div", "dia-cards");
    caixa.append(...itens.map(cartaoDe));
    lista.append(el("h3", "grupo", `${titulo} (${itens.length})`), caixa);
  };
  const ativas = agenda.minhas.filter((f) => f.estado === "ativo" && passa(f)), h = hoje();
  grupo("Pedidos de transferência", agenda.pedidos, cartaoPedido);
  grupo("Hoje", ativas.filter((f) => f.dia === h));
  grupo("Atrasados", ativas.filter((f) => f.dia && f.dia < h));
  grupo("Próximos", ativas.filter((f) => f.dia > h));
  grupo("A combinar", ativas.filter((f) => !f.dia));
  grupo("Compartilhados comigo", agenda.compartilhadas.filter(passa));
  const fechadas = agenda.minhas.filter((f) => f.estado !== "ativo" && passa(f));
  if (fechadas.length) {
    const d = el("details", "historico-fechado"), caixa = el("div", "dia-cards");
    caixa.append(...fechadas.map(cartaoAgenda));
    d.append(el("summary", "", `Encerrados (${fechadas.length})`), caixa);
    lista.append(d);
  }
  if (!lista.children.length) lista.append(el("div", "vazio", "Nenhum acompanhamento aqui. Marque RE ou EB ao registrar uma visita."));
}

async function carregarAgenda() {
  try {
    const r = await fetch("/api/agenda");
    if (r.status === 401) return deslogar();
    if (!r.ok) throw 0;
    agenda = await r.json();
  } catch {
    if (!agenda) $("#agenda-lista").replaceChildren(el("div", "vazio", "Sem conexão: a agenda aparece quando o sinal voltar."));
    return;
  }
  const n = agenda.pedidos.length;
  $("#agenda-rotulo").textContent = n ? `Agenda (${n})` : "Agenda";
  desenharAgenda();
}

function limparAgenda() {
  agenda = null; fichaAberta = null; acompFicha = acompMeu = null;
  $("#agenda-lista").replaceChildren(); $("#agenda-rotulo").textContent = "Agenda";
  $("#ficha-corpo").replaceChildren(); $("#ficha").close();
}

document.querySelectorAll("#agenda .chip").forEach((c) => c.addEventListener("click", () => {
  filtroAgenda = c.dataset.a;
  document.querySelectorAll("#agenda .chip").forEach((x) => x.setAttribute("aria-pressed", x === c));
  desenharAgenda();
}));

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

function registrarTentativa(f) {
  $("#ficha").close();
  ir("registrar", true);
  limparCampos(); $("#em-nome").checked = false;
  fim.value = f.endereco; guardar("endereco", f.endereco);
  sem.checked = f.numero === "S/N"; num.disabled = sem.checked; num.value = sem.checked ? "" : f.numero;
  $("#complemento").value = f.complemento;
  $("#data").value = hoje();
  acompFicha = f.id;
  ajustarForm(); verUltima();
  aviso("Preencha a tentativa. Se quiser, marque o próximo retorno.");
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
  const titulo = el("h3", "", lugar(f)); titulo.id = "ficha-t";
  const situacao = f.estado === "nao_visitar" ? "Pediu para não receber visitas" : f.estado === "encerrado" ? "Encerrado" : `${TIPOS_FICHA[f.tipo]} · ${compromisso(f)}`;
  c.replaceChildren(titulo, el("p", "", situacao), el("p", "data", `Responsável: ${f.responsavel}`));
  if (f.contato || f.telefone) c.append(el("p", "comp", [f.contato, f.telefone].filter(Boolean).join(" · ")));
  if (f.dono && ativo) {
    c.append(botao("Registrar tentativa", "send", () => registrarTentativa(f)));

    const dia = el("input"), hora = el("input");
    dia.type = "date"; dia.id = "fi-dia"; dia.value = f.dia; hora.type = "time"; hora.id = "fi-hora"; hora.value = f.hora;
    const par = el("div", "par");
    par.append(campo("Dia", dia), campo("Hora (opcional)", hora));
    const reagendar = secao("Reagendar", par, botao("Salvar compromisso", "ghost", () => {
      if (hora.value && !dia.value) return aviso("Para marcar hora, escolha o dia.");
      acaoFicha("agendar", { dia: dia.value, hora: hora.value }, "Agenda atualizada.");
    }));
    if (f.dia) reagendar.append(botao("Cancelar só o compromisso", "ghost", () => acaoFicha("agendar", {}, "Compromisso cancelado. A ficha continua.")));
    c.append(reagendar);

    if (f.tipo !== "estudo") c.append(secao("Estudo começou", botao("Marcar estudo em andamento", "ghost", () => acaoFicha("estudo", {}, "Estudo em andamento."))));

    const motivo = escolha("fi-motivo", [["sem_interesse", "Sem interesse no momento"], ["outro", "Outro motivo"], ["nao_visitar", "Pediu para não receber visitas"]]);
    c.append(secao("Encerrar", campo("Motivo", motivo), botao("Encerrar acompanhamento", "ghost perigo", () => acaoFicha("encerrar", { motivo: motivo.value }, "Acompanhamento encerrado."))));

    await carregarEquipe();
    const outros = equipe.contas.filter((u) => u.id !== eu.id);
    if (f.transferindo_para) {
      c.append(secao("Transferir", el("p", "data", `Esperando ${f.transferindo_para} responder. Até lá continua com você.`), botao("Cancelar pedido", "ghost", () => acaoFicha("transferir", { para: null }, "Pedido cancelado."))));
    } else {
      const para = escolha("fi-para", [["", "Escolha a pessoa"], ...outros.filter((u) => u.tipo !== "master").map((u) => [u.id, u.nome])]);
      c.append(secao("Transferir", campo("Para quem", para), botao("Pedir transferência", "ghost", () => (para.value ? acaoFicha("transferir", { para: +para.value }, "Pedido enviado.") : aviso("Escolha a pessoa.")))));
    }

    const quem = escolha("fi-acesso", [["", "Escolha a pessoa"], ...outros.map((u) => [u.id, u.nome])]);
    const liberados = f.acessos.map((u) => botao(`Retirar acesso de ${u.nome}`, "ghost", () => acaoFicha("acesso", { usuario: u.id, pode: false }, "Acesso retirado.")));
    c.append(secao("Quem pode ver", el("p", "data", "Só você. Libere quem precisar ler esta ficha."), campo("Liberar para", quem),
      botao("Liberar acesso", "ghost", () => (quem.value ? acaoFicha("acesso", { usuario: +quem.value, pode: true }, "Acesso liberado.") : aviso("Escolha a pessoa."))), ...liberados));
  }
  const hist = el("ul", "historico");
  for (const h of f.historico) {
    const li = el("li");
    li.append(el("small", "", `${new Date(h.quando * 1000).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })} · ${h.autor}`), el("span", "", h.texto));
    hist.append(li);
  }
  c.append(el("h4", "grupo", "Histórico"), hist, botao("Fechar", "ghost", () => fecharAnimado($("#ficha"))));
  if (!$("#ficha").open) $("#ficha").showModal();
}
$("#ficha").addEventListener("cancel", (e) => { e.preventDefault(); fecharAnimado($("#ficha")); });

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
aplicarConta(paginaDoHash());
if (convite) abrirConvite();
enviarFila();
chamar("GET", "/api/eu").then((res) => { if (res.ok && (res.id !== eu?.id || res.nome !== eu.nome || res.tipo !== eu.tipo)) entrou(res); });
