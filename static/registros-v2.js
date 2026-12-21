(() => {
  "use strict";
  const api = window.AnRegistroV2 = {pendentes:false};
  const raiz = $("#v2-registrar");
  const rotulos = {nc:"Não em casa",conversa:"Atendeu",re:"Revisita",eb:"Estudo",nao_visitar:"Não visitar"};
  const selo = (r,txt) => el("span","pill v2-selo v2-"+r,txt || rotulos[r]);
  const status = el("p","msg"); status.setAttribute("role","status");
  const rows = el("div","v2-ruas"), resultados = el("div","resultados v2-resultados");
  const acoes = el("div","v2-acoes"), voltas = el("div","v2-voltas");
  const linha = el("strong","","Informe o número e resultado"), nota = el("p","data","O campo aceita números, letras e complementos.");
  let k="", estadoLido="", itens=[], modoVolta=false, feito=new Set(), ocupado=false;
  function contexto(){return "anotar-registro-v2:"+eu?.id+":"+eu?.congregacao?.id;}
  function confirmarEstado(novos) {
    if (!confereRascunho()) return false;
    const serializado=JSON.stringify(novos);
    if (!guardar(k,serializado)) {
      status.textContent="O aparelho não conseguiu guardar este rascunho. Não feche a tela.";
      return false;
    }
    estadoLido=serializado; itens=novos; return true;
  }
  function lerRascunho(){
    estadoLido=ler(k)||"";
    itens=[];
    try { const l=JSON.parse(estadoLido||"[]"); if(Array.isArray(l)) itens=l.filter(minha); } catch {}
  }
  function confereRascunho(){
    if ((ler(k)||"")===estadoLido)return true;
    lerRascunho();pintar();
    status.textContent="O rascunho mudou em outra aba. Confira a lista e tente de novo.";
    return false;
  }
  function atualizarContexto(){
    if (k===contexto()) return;
    k=contexto(); itens=[]; feito=new Set(); modoVolta=false;
    lerRascunho();
    status.textContent="";
  }
  const primeiro=(v)=>v.casa || v.chave;
  const dados=(v)=>[v.endereco,v.numero,v.bloco,v.apto,v.complemento].filter(Boolean).join(", ");
  function resumo(v, n) {
    const d=el("div","v2-linha");
    d.append(el("span","",v.numero + (v.complemento ? " · "+v.complemento : "")),selo(v.resultado));
    const b=botaoIcone("lapis","Corrigir anotação no rascunho",()=>editar(v));
    if(!ocupado) d.append(b);
    return d;
  }
  function pintar() {
    const ruas=new Map();
    itens.forEach(v=>{if(!ruas.has(v.endereco))ruas.set(v.endereco,[]);ruas.get(v.endereco).push(v);});
    rows.replaceChildren();
    for (const [r, lista] of ruas) {
      const d=el("details","v2-rua"); d.open=r===fim.value.trim() && !modoVolta;
      d.append(el("summary","",r+" · "+lista.length),...lista.map(resumo));
      rows.append(d);
    }
    const casas=new Map();
    for (const v of itens) casas.set(primeiro(v),[v,(casas.get(primeiro(v))?.[1]||0)+1]);
    const ausentes=[...casas].filter(([id,[v,n]])=>v.resultado==="nc"&&n<4);
    btnVolta.hidden=!ausentes.length;
    voltas.replaceChildren(); voltas.hidden=!modoVolta;
    resultados.hidden=extra.hidden=linha.hidden=nota.hidden=modoVolta;
    if (modoVolta) {
      voltas.append(el("h3","","Tentar novamente"));
      const grupos=new Map();
      for (const [id,[v,n]] of ausentes) {
        if(feito.has(id))continue;
        if(!grupos.has(v.endereco))grupos.set(v.endereco,[]);
        grupos.get(v.endereco).push([v,n]);
      }
      for(const [rua, lista] of grupos){
        voltas.append(el("strong","",rua));
        for(const [v,n] of lista){
          const row=el("div","v2-linha v2-repetir");
          row.append(el("span","",v.numero+" · "+(n+1)+"ª tentativa"),
            ...["nc","conversa"].map(r=>botao(rotulos[r],"v2-botao v2-"+r,()=>{
              const nova={...v,casa:primeiro(v),continua_chave:v.chave,chave:novaChave(),data:hoje(),hora:agora(),resultado:r};
              if(confirmarEstado([...itens,nova])){feito.add(primeiro(v));pintar();}
            })));
          voltas.append(row);
        }
      }
      if (!grupos.size) voltas.append(el("p","data","Volta concluída."));
    }
    btnVolta.textContent=modoVolta?"Outra volta":"Tentar novamente";
    btnNova.textContent=modoVolta?"Voltar às ruas":"Nova rua";
    btnEnviar.disabled=ocupado||!itens.length;
  }
  function campoV(id, tipo, value="", max){
    const x=el(tipo==="textarea"?"textarea":"input"); x.id="v2-"+id;
    if(tipo!=="textarea")x.type=tipo; x.value=value; if(max)x.maxLength=max; return x;
  }
  function dialogo(titulo, montar) {
    const dlg=$("#ficha"), c=$("#ficha-corpo"), t=el("h3","",titulo);
    t.id="ficha-t"; c.oninput=null; c.replaceChildren(t);
    const fechar=()=>{if(dlg.open)dlg.close();};
    montar(c,fechar);
    c.append(botao("Voltar","ghost",fechar));
    if(!dlg.open)dlg.showModal();
  }
  function base(res) {
    if(ocupado)return null;
    const endereco=fim.value.trim(), numero=sem.checked?"S/N":num.value.trim(), territorio=terr.value;
    if(!territorio){status.textContent="Escolha o território.";$("#terr-trocar").focus();return null;}
    if(!endereco){status.textContent="Informe a rua.";fim.focus();return null;}
    if(numero.length>60 || !numero || !/[\p{L}\p{N}]/u.test(numero)){status.textContent="Informe o número ou marque Sem número.";num.focus();return null;}
    const quem=emNome()?$("#quem").value:"";
    if(emNome()&&!quem){status.textContent="Escolha quem fez a visita.";$("#quem").focus();return null;}
    return {chave:novaChave(),usuario:eu.id,cong:eu.congregacao.id,aparelho,territorio,endereco,numero,
      resultado:res,numero_livre:true,data:emNome()?$("#v2-data-papel").value:hoje(),hora:emNome()?$("#v2-hora-papel").value:agora(),em_nome:quem,
      bloco:"",apto:"",complemento:"",obs:""};
  }
  function registrar(v, ajustar) {
    if(!v.data){status.textContent="Informe a data da visita.";return false;}
    if(!confirmarEstado(ajustar?itens.map(x=>x.chave===v.chave?v:x):[...itens,v]))return false;
    status.textContent=rotulos[v.resultado]+" · "+v.numero+" anotado.";
    if(!ajustar){num.value="";sem.checked=false;num.disabled=false;extra.open=false;}
    pintar(); if(!ajustar && !$("#ficha").open)window.focarCampoAnotar(num);
    return true;
  }
  function complementar(v, ajustando=false){
    dialogo(ajustando?"Editar anotação":rotulos[v.resultado],(c,fechar)=>{
      const endereco=campoV("edit-rua","text",v.endereco,160), numero=campoV("edit-num","text",v.numero,60);
      const res=escolha("v2-edit-res",Object.entries(rotulos));res.value=v.resultado;
      const bloco=campoV("edit-bloco","text",v.bloco,30),apto=campoV("edit-apto","text",v.apto,30),comp=campoV("edit-comp","text",v.complemento,60);
      const nome=campoV("edit-nome","text",v.contato,80),tel=campoV("edit-tel","tel",v.contato_tel,20);
      const dia=campoV("edit-dia","date",v.proximo_dia), hora=campoV("edit-hora","time",v.proximo_hora);
      dia.min=hojePT();dia.max="2027-01-31";
      const obs=campoV("edit-obs","textarea",v.obs,1000),cons=campoV("edit-cons","checkbox");cons.checked=v.consentiu===true;
      const msg=el("p","msg");msg.setAttribute("role","alert");
      const detalhe=el("div"),ident=el("div"), ag=el("div");
      ident.append(campo("Nome do morador (opcional)",nome),campo("WhatsApp (opcional)",tel),campo("A pessoa concordou em guardar o contato",cons));
      ag.append(campo("Próxima visita (opcional)",dia),campo("Hora (opcional)",hora));
      const atual=()=>{ident.hidden=!["re","eb"].includes(res.value); ag.hidden=res.value!=="re";};
      res.onchange=atual;atual();
      detalhe.append(campo("Torre/Bloco",bloco),campo("Apartamento",apto),campo("Complemento",comp));
      if(ajustando)c.append(campo("Rua",endereco),campo("Número",numero),campo("Resultado",res),secao("Unidade e complemento",detalhe));
      else c.append(el("p","data",dados(v)));
      c.append(ident,ag,campo("Observações (opcional)",obs),msg,botao("Confirmar","send",()=>{
        if(!numero.value.trim()||!endereco.value.trim()){msg.textContent="Confira rua e número.";return;}
        if(!ident.hidden&&(nome.value.trim()||tel.value.trim())&&!cons.checked){msg.textContent="Confirme que a pessoa concordou em guardar o contato.";return;}
        if(!ident.hidden && !/^[0-9 ()+-]{0,20}$/.test(tel.value.trim())){msg.textContent="Confira o WhatsApp.";return;}
        if(!ag.hidden && ((hora.value&&!dia.value)||(dia.value&&!dia.checkValidity()))){msg.textContent="Confira o dia da próxima visita.";return;}
        const mudou=endereco.value.trim()!==v.endereco||numero.value.trim()!==v.numero||bloco.value.trim()!==v.bloco||apto.value.trim()!==v.apto||comp.value.trim()!==v.complemento;
        const x={...v,endereco:endereco.value.trim(),numero:numero.value.trim(),bloco:bloco.value.trim(),apto:apto.value.trim(),complemento:comp.value.trim(),resultado:res.value,
          contato:ident.hidden?"":nome.value.trim(),contato_tel:ident.hidden?"":tel.value.trim(),consentiu:!ident.hidden&&cons.checked,
          proximo_dia:ag.hidden?"":dia.value,proximo_hora:ag.hidden?"":hora.value,estudo_aceito:res.value==="eb",obs:obs.value.trim()};
        if(mudou){delete x.casa;delete x.continua_chave;}
        if(registrar(x,ajustando)){fechar(); if(!ajustando)window.focarCampoAnotar(num);}
      }));
    });
  }
  function editar(v){complementar(v,true);}
  function marcar(r) {
    const v=base(r); if(!v)return;
    if(["re","eb","nao_visitar"].includes(r))complementar(v); else registrar(v);
  }
  async function mandar() {
    if(ocupado||!itens.length)return false;
    if(num.value.trim() || (sem.checked&&!modoVolta)){status.textContent="Marque o resultado do número atual ou limpe o campo antes de enviar.";return false;}
    if(!confereRascunho())return false;
    const lote=[...itens], chaves=new Set(lote.map(x=>x.chave));
    if (!gravarFila([...lerFila().filter(x=>!chaves.has(x.chave)),...lote])){
      status.textContent="Não consegui guardar o envio no aparelho. Nada foi descartado.";return false;
    }
    ocupado=true;
    try{
      // A fila oficial envia na ordem e conserva cada chave para recuperação sem duplicar.
      if (!confirmarEstado([])) {status.textContent="As visitas estão na fila. O rascunho ainda aparece neste aparelho."; return true;}
      modoVolta=false; feito.clear(); pintar(); mostrarFila();
      await enviarFila();
      if(!lerFila().some(x=>chaves.has(x.chave))){
        status.textContent="Enviado!"; celebrarRegistro(lote.some(x=>x.estudo_aceito)?"Parabéns, tchê!":"Tri bom!",lote.some(x=>x.estudo_aceito));
      }else status.textContent=navigator.onLine?"Acompanhe as visitas na fila de envio.":"Guardado neste aparelho. Envia quando a internet voltar.";
      return true;
    } finally { ocupado=false; pintar(); }
  }
  const btnNova=botao("Nova rua","ghost",()=>{
    if(modoVolta){modoVolta=false;pintar();return;}
    if(num.value.trim()||sem.checked){status.textContent="Marque o resultado do número atual ou limpe o campo.";return;}
    fim.value=""; num.value=""; fim.dispatchEvent(new Event("input",{bubbles:true})); pintar(); fim.focus();
  });
  const btnVolta=botao("Tentar novamente","ghost",()=>{
    if(num.value.trim()||sem.checked){status.textContent="Marque o resultado do número atual ou limpe o campo.";return;}
    modoVolta=true;feito=new Set();pintar();
  });
  const btnEnviar=botao("Enviar e encerrar","send",()=>{
    if(num.value.trim()||sem.checked){status.textContent="Marque o resultado do número atual ou limpe o campo antes de enviar."; return;}
    confirmar({titulo:"Enviar e encerrar?",texto:itens.length+" anotações serão enviadas para Meus registros.",rotulo:"Enviar",acao:mandar});
  });
  const extra=secao("Outros resultados");
  const secundarios=el("div","resultados v2-resultados");
  ["re","eb","nao_visitar"].forEach(r=>secundarios.append(botao(rotulos[r],"v2-botao v2-"+r,()=>marcar(r))));
  extra.append(secundarios);
  ["nc","conversa"].forEach(r=>resultados.append(botao(rotulos[r],"res-grande v2-botao v2-"+r,()=>marcar(r))));
  const papel=el("div","par"), pd=campoV("data-papel","date",hoje()), ph=campoV("hora-papel","time");
  papel.append(campo("Data",pd),campo("Hora (opcional)",ph));
  const completo=botao("Mais campos da visita","ghost mini",()=>{formularioV1=true;mostrarVersaoRegistrar();});
  const simples=botao("Voltar ao registro simplificado","ghost mini",()=>{formularioV1=false;mostrarVersaoRegistrar();api.abrir();});
  simples.id="v2-voltar-simples"; form.prepend(simples);
  acoes.append(btnNova,btnVolta,btnEnviar); raiz.append(linha,nota,papel,resultados,extra,status,rows,voltas,acoes,completo);
  $("#em-nome").addEventListener("change",()=>{papel.hidden=!emNome();});
  fim.addEventListener("change",()=>{if(usarRegistroV2())pintar();});
  $(".num-linha").before(linha,nota);
  linha.classList.add("v2-somente"); nota.classList.add("v2-somente");
  api.abrir=()=>{
    simples.hidden=!usarRegistroV2()||!formularioV1;
    if(!usarRegistroV2()||formularioV1)return;
    atualizarContexto();papel.hidden=!emNome();if(!fim.value&&itens.length && !modoVolta)fim.value=itens.at(-1).endereco;
    pintar();
  };

  const ativas = f => f.estado==="ativo" && !f.aceito_dia && !!agenda?.campanha_aberta;
  function acompanharFicha(f){
    dialogo("Acompanhar",(c,fechar)=>{
      const recado=el("p","data","Escolha quem pode acompanhar, sem trocar o responsável.");
      const msg=el("p","msg","Carregando…");c.append(recado,msg);
      Promise.all([chamar("GET","/api/acompanhamentos/"+f.id),carregarEquipe()]).then(([a])=>{
        if(!msg.isConnected)return;
        if(!a.ok){msg.textContent=a.erro||SEM_REDE; return;}
        msg.textContent="";
        const atuais=new Set(a.acessos.map(x=>x.id));
        const select=escolha("v2-acomp-pessoa",[["","Escolher pessoa"],...equipe.contas.filter(x=>x.id!==eu.id&&!atuais.has(x.id)).map(x=>[x.id,x.nome])]);
        const trocar=async(uid,pode,b)=>{
          if(!uid){msg.textContent="Escolha a pessoa.";return;}
          b.disabled=true;
          const r=await chamar("POST","/api/acompanhamentos/"+f.id+"/acesso",{usuario:uid,pode});
          b.disabled=false;
          if(!r.ok){msg.textContent=r.erro||SEM_REDE;return;}
          aviso(pode?"Acompanhante incluído.":"Acesso retirado.");fechar();carregarAgenda();
        };
        msg.before(campo("Acompanhante",select),botao("Adicionar","send",b=>trocar(+select.value,true,b)));
        for(const x of a.acessos)msg.before(botao("Retirar "+x.nome,"ghost",b=>trocar(x.id,false,b)));
      });
    });
  }
  async function transferir(f){
    const a=await chamar("GET","/api/acompanhamentos/"+f.id);
    if(!a.ok)return aviso(a.erro||SEM_REDE);
    fichaTransferencia(a);
  }
  function miolo(f, independente){
    const bloco=el("div","v2-ficha");
    if(independente)bloco.append(el("strong","endereco",lugar(f)));
    const cab=el("div","v2-linha");
    const estudo=!!f.aceito_dia;
    cab.append(selo(estudo?"eb":"re",estudo?"Estudo aceito":f.estado==="encerrado"?"Encerrado":f.estado==="nao_visitar"?"Não visitar":"Revisita"));
    if(f.dono && ativas(f))cab.append(botaoIcone("dirigente","Acompanhar",()=>acompanharFicha(f)));
    if(f.dono && (ativas(f)||estudo))cab.append(botao("Transferir","ghost mini",()=>transferir(f)));
    if((f.dono||eu.tipo==="master")&&f.estado!=="nao_visitar")cab.append(menu("Mais ações do acompanhamento",[["Mover ficha para a lixeira",()=>confirmarLixeiraAgenda(f),"perigo"]]));
    bloco.append(cab);
    if(f.contato||f.telefone){
      const contato=el("p","data",f.contato||"");
      if(f.telefone){
        const tel=f.telefone.replace(/\D/g,"");const a=el("a","",f.telefone);
        if(tel.length>=10){a.href="https://wa.me/"+(tel.length<=11?"55":"")+tel;a.target="_blank";a.rel="noopener noreferrer";}
        contato.append(document.createTextNode(f.contato?" · ":""),a);
      }
      bloco.append(contato);
    }
    if(ativas(f)||f.dia){
      const txt="📅 Próxima visita: "+(f.dia?br(f.dia,f.hora):"a combinar");
      bloco.append(f.dono&&ativas(f)?botao(txt,"ghost mini v2-calendario",()=>abrirRemarcacao(f)):el("p","data",txt));
    }
    if(!f.dono){bloco.append(el("p","data","Acompanhando · responsável: "+(f.responsavel||"consulte a ficha")));}
    if(f.dono&&ativas(f))bloco.append(botao("Registrar retorno","send v2-retorno",()=>abrirRetornoCampanha(f)));
    bloco.append(botao("Ver histórico da ficha","ghost mini",()=>abrirFicha(f.id)));
    return bloco;
  }
  api.fichasNoCard=(it,v)=>{
    if(!agenda||!v.fichas?.length)return;
    for(const f of [...agenda.minhas,...agenda.compartilhadas].filter(f=>v.fichas.includes(f.id)))it.append(miolo(f,false));
  };
  let abertaGestao=false;
  api.painel=(area)=>{
    const pend=botao("Revisitas pendentes","chip",b=>{api.pendentes=!api.pendentes;desenharRegistros();});
    pend.setAttribute("aria-pressed",String(api.pendentes)); area.replaceChildren(pend);
    if(!agenda)return;
    if(agenda.pedidos.length){area.append(el("h3","grupo","Pedidos de transferência"),...agenda.pedidos.map(cartaoPedido));}
    const minhas=[...agenda.minhas,...agenda.compartilhadas];
    if(api.pendentes){
      const busca=regBusca.value.trim(), pendentes=minhas.filter(f=>ativas(f)&&(!busca||buscaCasa(f,busca))).sort((a,b)=>(a.dia||"9999").localeCompare(b.dia||"9999")||a.hora.localeCompare(b.hora));
      area.append(...(pendentes.length?pendentes.map(f=>miolo(f,true)):[el("p","vazio","Nenhuma revisita pendente.")]));
      return;
    }
    const semCard=minhas.filter(f=>!regBrutos.some(v=>v.fichas?.includes(f.id)));
    if(semCard.length){
      const d=secao("Outros acompanhamentos ("+semCard.length+")");
      d.addEventListener("toggle",()=>{if(d.open&&d.children.length===1)d.append(...semCard.map(f=>miolo(f,true)));});
      area.append(d);
    }
    if(eu?.tipo!=="publicador"){
      const d=secao("Responsáveis e transferências"), lista=el("div","dia-cards");
      d.append(lista);area.append(d);
      const atualizar=async()=>{
        const r=await chamar("GET","/api/agenda/responsaveis");
        if(!d.isConnected||!d.open)return;
        if(!r.ok){lista.replaceChildren(el("p","msg",r.erro||SEM_REDE));return;}
        lista.replaceChildren(...r.itens.map(f=>{
          const a=el("article","item");
          a.append(el("strong","",lugar(f)),el("p","data","Responsável: "+(f.responsavel||"Não informado")));
          if(f.estado!=="encerrado")a.append(botao(f.proximo?"Gerenciar transferência":"Indicar responsável","ghost",()=>fichaTransferencia(f)));
          if(eu.tipo==="master")a.append(menu("Mais ações",[["Mover ficha para a lixeira",()=>confirmarLixeiraAgenda(f),"perigo"]]));
          return a;
        }));
      };
      d.ontoggle=()=>{abertaGestao=d.open;if(d.open)atualizar();};d.open=abertaGestao;
    }
  };
  if(eu&&!$("#registrar").hidden)api.abrir();
})();