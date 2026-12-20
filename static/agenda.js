/* Acompanhamentos (agenda e ficha), lançamento de visita em papel e início do app.
   Carregado depois do script do index.html: usa $, el, chamar, aviso, eu etc. */
const RESULTADOS = { nc: "NC · Não em casa", conversa: "Conversou", re: "RE · Revisitar", eb: "EB · Interesse em estudo bíblico", sem_interesse: "Sem interesse no momento", nao_visitar: "Pediu para não receber visitas" };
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
  return r === "re" || r === "eb" || (!!(acompFicha || acompMeu) && (r === "nc" || r === "conversa"));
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
function opcoesQuem() {
  const s = $("#quem"), atual = s.value, q = norm($("#quem-busca").value.trim());
  const lista = [
    ...equipe.contas.filter((u) => u.id !== eu?.id).map((u) => [`id:${u.id}`, u.nome]),
    ...equipe.sem_acesso.map((p) => [`pub:${p.id}`, `${p.nome} (sem acesso)`]),
  ].filter(([v, n]) => v === atual || norm(n).includes(q));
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
    if (u.data) txt.push(`Última tentativa: ${br(u.data, u.hora)} · ${u.falou ? "Atendido" : "Não atendido"}`);
    if (u.acompanhado) txt.push(u.meu ? "Está na sua agenda" : "Já tem acompanhamento");
  }
  if (txt.length) p.append(el("p", "", txt.join(" · ")));
  const acoes = el("div", "acoes");
  if (u.existe && !u.nao_visitar) {
    if (eu.tipo !== "publicador" || u.existe.meu) acoes.append(botao("Abrir registro", "ghost", abrirRegistro)); // publicador só abre os próprios
    if (u.existe.pode_tentar) {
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
  c.replaceChildren(t, ...(sobre ? [el("p", "comp", sobre)] : []), el("p", "", "Achamos endereço parecido. Se for o mesmo lugar, a tentativa entra no mesmo card e recebe o próximo número."),
    ...(info.dica ? [el("p", "ultima alerta", info.dica)] : []), lista,
    botao("É outra unidade: cadastrar separado", "send", () => { fecharAnimado($("#ficha")); aplicar({ distinta: true }); }),
    botao("Voltar e corrigir", "ghost", () => fecharAnimado($("#ficha"))));
  if (!$("#ficha").open) $("#ficha").showModal();
}

$("#em-nome-btn")?.addEventListener("click", () => {
  if ($("#em-nome-campo").hidden) return;
  const op = $("#em-nome");
  op.checked = !op.checked;
  op.dispatchEvent(new Event("change", { bubbles: true }));
  if (op.checked) $("#quem-busca").focus();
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
  agenda = null; fichaAberta = null; acompFicha = acompMeu = continua = null;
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

/* preenche o formulário com o local; o resultado quem escolhe é a pessoa */
function abrirTentativa(local) {
  ir("registrar", true);
  limparCampos(); $("#em-nome").checked = false;
  fim.value = local.endereco; guardar("endereco", local.endereco);
  sem.checked = local.numero === "S/N"; num.disabled = sem.checked; num.value = sem.checked ? "" : local.numero;
  $("#complemento").value = local.complemento; $("#bloco").value = local.bloco || ""; $("#apto").value = local.apto || "";
  $("#data").value = hoje(); $("#hora").value = agora();
  chave = null;
  ajustarForm(); verUltima();
}
function registrarTentativa(f) {
  $("#ficha").close();
  abrirTentativa(f);
  acompFicha = f.id;
  ajustarForm();
  aviso("Preencha a tentativa. Se quiser, marque o próximo retorno.");
}
function novaTentativa(card) {
  abrirTentativa(card);
  continua = card.id; acompFicha = card.acomp;
  ajustarForm();
  aviso("Endereço preenchido. Escolha o resultado.");
}

function corrigirRegistro(t) {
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
    const res = await chamar("PUT", `/api/visitas/${t.id}`, { ...corpo, confirmar });
    b.disabled = false;
    if (res.status === 409) { confirmar = true; msg.textContent = res.erro; b.textContent = "Confirmar correção"; return; }
    if (!res.ok) { msg.textContent = res.rede ? "Sem conexão: a correção precisa de sinal." : res.erro; return; }
    fecharAnimado($("#ficha"));
    aviso("Tentativa corrigida.");
    recarregar();
  });
  c.replaceChildren(titulo, campo("Data", campos.data), campo("Hora", campos.hora), campo("Número do território", campos.territorio), campo("Endereço", campos.endereco), campo("Número (ou S/N)", campos.numero), campo("Torre/Bloco", campos.bloco), campo("Apartamento/Unidade", campos.apto), campo("Complemento", campos.complemento),
    campo("Resultado", campos.resultado), campo("Observações", campos.obs), msg, salvar, botao("Voltar", "ghost", () => fecharAnimado($("#ficha"))));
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
function confirmar({ titulo, texto, itens = [], rotulo, motivo = false, acao }) {
  const dlg = $("#excluir"), corpo = $("#excluir-quem"), info = el("div"), okb = $("#excluir-ok"), m = $("#m-excluir");
  const pintar = (txt, lista = [], cab = "Ficam como estão (revise à parte, se precisar):") => {
    info.replaceChildren(el("p", "", txt));
    if (lista.length) { const ul = el("ul", "vinc"); ul.append(...lista.map((x) => { const li = el("li"); li.append(x); return li; })); info.append(el("p", "", cab), ul); }
  };
  pintar(texto, itens);
  const campoMotivo = motivo ? el("textarea") : null;
  corpo.replaceChildren(info);
  if (campoMotivo) { campoMotivo.id = "ex-motivo"; campoMotivo.maxLength = 300; campoMotivo.required = true; corpo.append(campo("Motivo (vai para a auditoria)", campoMotivo)); }
  $("#excluir-t").textContent = titulo; okb.textContent = rotulo; okb.hidden = false; m.textContent = "";
  okb.onclick = async () => {
    const mv = campoMotivo ? campoMotivo.value.trim() : "";
    if (campoMotivo && mv.length < 3) { m.textContent = "Escreva o motivo."; return campoMotivo.focus(); }
    okb.disabled = true;
    const fim = await acao(mv, { pintar, msg: (t) => (m.textContent = t) });
    okb.disabled = false;
    if (fim) fecharAnimado(dlg);
  };
  if (!dlg.open) dlg.showModal();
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
  let n = p.n;
  const texto = (k) => `${p.alvo}: ${nTentativas(k)} serão excluídas — o card inteiro, mesmo com filtro na lista.`;
  confirmar({
    titulo: "Excluir todas as tentativas?", rotulo: "Excluir todas", motivo: true, itens: p.vinculos, texto: texto(n),
    acao: async (motivo, d) => {
      const r = await chamar("POST", "/api/cards/excluir", { chave: v.chave, n, motivo });
      if (r.status === 409 && typeof r.n === "number") { n = r.n; d.pintar(texto(n), r.vinculos); d.msg(r.erro); return false; } // o conjunto mudou: nova contagem, nova confirmação
      if (!r.ok) { d.msg(r.rede ? SEM_REDE : r.erro); return false; }
      aviso("Tentativas excluídas."); recarregar(); return true;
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
  c.replaceChildren(t, el("p", "data", "Compare unidade, tentativas e vínculos antes de unir."), el("h4", "grupo", "Este card"), este,
    el("h4", "grupo", "Outros cards neste endereço"), j.outros.length ? outros : el("p", "", "Nenhum outro card nesta rua e número."), botao("Fechar", "ghost", () => fecharAnimado($("#ficha"))));
  if (!$("#ficha").open) $("#ficha").showModal();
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
    const diaEstudo = el("input"), hojeIso = new Date(Date.now() - 3 * 3600e3).toISOString().slice(0, 10); // hoje em Porto Alegre
    diaEstudo.type = "date"; diaEstudo.id = "fi-estudo-dia"; diaEstudo.value = hojeIso; diaEstudo.max = hojeIso;
    c.append(secao("Estudo realizado", campo("Dia do estudo", diaEstudo), botao("Marcar estudo como realizado", "ghost", () => (diaEstudo.value ? acaoFicha("estudo_realizado", { dia: diaEstudo.value }, "Estudo registrado.") : aviso("Escolha o dia.")))));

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
  if (f.dono) c.append(secao("Lixeira", el("p", "data", "Tira a ficha da agenda. O endereço e as outras visitas continuam. Só o Master restaura ou exclui de vez."),
    botao("Enviar para a lixeira", "ghost perigo", () => confirmar({
      titulo: "Enviar para a lixeira?", rotulo: "Enviar para a lixeira",
      texto: `${lugar(f)} sai da sua agenda. O endereço, as outras visitas e o histórico não são apagados.`,
      acao: async (_, d) => {
        const r = await chamar("POST", `/api/acompanhamentos/${f.id}/lixeira`, {});
        if (!r.ok) { d.msg(r.rede ? SEM_REDE : r.erro); return false; }
        fecharAnimado($("#ficha")); aviso("Ficha enviada para a lixeira."); carregarAgenda(); return true;
      },
    }))));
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

/* ---------- lixeira da agenda (Admin, só master) ---------- */
async function carregarLixeira() {
  const q = new URLSearchParams();
  for (const [k, id] of [["congregacao", "#lx-cong"], ["autor", "#lx-autor"], ["de", "#lx-de"], ["ate", "#lx-ate"]]) if ($(id).value) q.set(k, $(id).value);
  const r = await chamar("GET", "/api/lixeira?" + q);
  if (!r.ok) { $("#lx-resumo").textContent = r.rede ? SEM_REDE : r.erro; return; }
  const cg = $("#lx-cong"), cgAtual = cg.value, sa = $("#lx-autor"), saAtual = sa.value;
  cg.replaceChildren(new Option("Todas as congregações", ""), ...(eu.congregacoes || []).map((c) => new Option(c.nome, c.id))); cg.value = cgAtual;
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
["#lx-cong", "#lx-autor", "#lx-de", "#lx-ate"].forEach((x) => $(x).addEventListener("change", carregarLixeira));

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
else if (redefinicao) abrirRedefinicao();
enviarFila();
function atualizarPerfilRede() {
  return chamar("GET", "/api/eu").then((res) => {
    if (res.ok && (res.id !== eu?.id || res.nome !== eu.nome || res.tipo !== eu.tipo || res.congregacao?.id !== eu.congregacao?.id || res.localizar_rua !== eu.localizar_rua)) entrou(res);
  });
}
window.addEventListener("offline", () => { if (eu && !convite && !redefinicao) aplicarConta("registrar"); });
window.addEventListener("online", () => {
  if (eu && !convite && !redefinicao) { aplicarConta(paginaDoHash()); atualizarPerfilRede(); }
});
atualizarPerfilRede();
if ("serviceWorker" in navigator && !convite && !redefinicao && !location.search && navigator.onLine) {
  const prepararOffline = () => navigator.serviceWorker.register("/offline.js").catch(() => {});
  if (document.readyState === "complete") prepararOffline();
  else window.addEventListener("load", prepararOffline, {once:true});
}
