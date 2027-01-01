(() => {
  "use strict";
  const api = window.AnRegistroV2 = {pendentes:false};
  const raiz = $("#v2-registrar");
  const rotulos = {nc:"Não em casa",conversa:"Atendeu",re:"Revisita",eb:"Estudo",nao_visitar:"Não visitar"};
  const nomeDaAnotacao=v=>v.nome_papel || (v.em_nome ? opcoesPublicadorPapel().find(([id])=>id===v.em_nome)?.[1] || "Publicador selecionado" : eu?.nome || "Minha conta");
  const selo = (r,txt) => el("span","pill v2-selo v2-"+r,txt || rotulos[r]);
  const coresResultado = new Set(["nc","conversa","re","eb","nao_visitar"]);
  function corResultado(no,r){
    no.classList.toggle("v2-cor-resultado",coresResultado.has(r));
    if(coresResultado.has(r))no.dataset.resultado=r;
    else delete no.dataset.resultado;
    return no;
  }
  const seloRegistro=(r,txt)=>corResultado(selo(r,txt),r);
  const status = el("p","msg"); status.id="v2-status"; status.setAttribute("role","status");
  const progresso=el("p","v2-progresso"), envioStatus=el("p","v2-envio-status"), topoRascunho=el("div","v2-rascunho-topo"), acoesRascunho=$("#v2-rascunho-menu");
  topoRascunho.append(progresso);
  progresso.id="v2-progresso";progresso.setAttribute("role","status");progresso.hidden=true;
  envioStatus.id="v2-envio-status";envioStatus.setAttribute("role","status");envioStatus.hidden=true;
  const rows = el("div","v2-ruas"), resultados = el("div","resultados v2-resultados");
  const acoes = el("div","v2-acoes"), linhaAcoes=el("div","v2-linha-acoes"), voltas = el("div","v2-bloco v2-voltas");
  const instrucao=el("p","v2-coleta-instrucao"), linha = el("strong","","Informe o número e resultado"), nota = el("small","v2-compact","O campo aceita números, letras");
  instrucao.append(linha,nota);
  const entrada=el("div","v2-bloco fields"), coleta=el("div","v2-bloco"), atualRua=el("div","v2-anotadas"), papel=el("div","par");
  const ruaCampo=el("div","v2-seletor-rua"), rota=el("div","v2-rua-campo");
  const terrBloco=el("div","v2-territorio"), terrTopo=el("div","v2-terr-topo"), terrRotulo=el("strong","","Território");
  const grade=el("div","v2-grade");grade.id="v2-terr-opcoes";grade.setAttribute("role","group");grade.setAttribute("aria-label","Selecionar território");
  const avisoContato=el("p","v2-alerta");avisoContato.hidden=true;avisoContato.setAttribute("role","status");
  const ruaInput=el("input"), numInput=el("input");
  ruaInput.id="v2-rua";ruaInput.placeholder="Digite ou use o pin";ruaInput.maxLength=160;ruaInput.autocomplete="off";
  numInput.id="v2-numero";numInput.placeholder="Número";numInput.maxLength=60;numInput.autocomplete="off";numInput.setAttribute("aria-label","Número");
  numInput.autocapitalize="off";numInput.setAttribute("aria-describedby","v2-coleta-dica");nota.id="v2-coleta-dica";
  let ruaFixa="", territorio="", mostraTerr=false, origemPin=false, gpsVez=0, consultaVez=0, tempoAviso;
  function botaoMapaTerr(rua,numero,usar,avisar){
    const b=botao("","v2-icone-livre v2-mapa-territorio",()=>{
      const r=String(rua()||"").trim(),n=String(numero()||"").trim();
      if(!r||!n){avisar?.("Informe rua e número para abrir o mapa.");return;}
      if(!window.abrirMapaEndereco){avisar?.("Mapa indisponível. Escolha o território manualmente.");return;}
      window.abrirMapaEndereco(r,n,usar);
    });
    b.title="Conferir território no mapa";b.setAttribute("aria-label","Conferir território no mapa");
    b.innerHTML='<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3V6ZM9 3v15M15 6v15"/></svg>';
    return b;
  }
  const autoArea=el("div","v2-territorio-auto"), autoMsg=el("p"),autoSel=el("select");
  autoMsg.setAttribute("role","status");
  autoSel.id="v2-territorio-endereco";autoSel.setAttribute("aria-label","Território deste endereço");
  autoSel.append(new Option("A confirmar",""),...TERRITORIOS.map(n=>new Option("Território "+n,n)));
  const autoDisponivel=()=>{territorioInativo("");return situacaoTerr.chave===chaveSituacaoTerr()&&situacaoTerr.automatico===true;};
  let chaveAuto="",vezAuto=0,timerAuto,autoManual=false,gpsCasa=null;
  const chaveEnderecoAuto=()=>JSON.stringify([contexto(),ruaFixa,numInput.value.trim()]);
  function msgAuto(texto,encontrado=false){autoMsg.textContent=texto;autoMsg.dataset.encontrado=encontrado?"1":"0";}
  function aplicarAuto(r,chave,vez){
    if(vez!==vezAuto||chave!==chaveEnderecoAuto()||territorio!=="auto"||raiz.hidden)return;
    if(!r.ok){msgAuto(numInput.value.trim()?"Território a confirmar. Confira no mapa.":"Informe o número para localizar o território.");return;}
    if(!numInput.value.trim()){
      const candidatos=r.candidatos||[];
      msgAuto(candidatos.length===1?"Possível território "+candidatos[0]+". Informe o número.":candidatos.length?"Possíveis territórios: "+candidatos.join(", ")+". Informe o número.":"Informe o número para localizar o território.");
      return;
    }
    const t=String(r.territorio||"");
    if(TERRITORIOS.includes(t)&&!territorioInativo(t)){
      autoSel.value=t;if(r.fonte==="GPS")autoManual=true;msgAuto("Território "+t+(r.confirmado?" · confirmado":r.fonte==="GPS"?" · identificado pelo GPS":" · sugerido"),true);
    }else if(r.motivo==="gps_limite"||r.motivo==="gps_conflito"||r.motivo==="gps_rua_diferente"){
      msgAuto("Localização incerta. Confira o território no mapa.");
    }else if(r.candidatos?.length){
      msgAuto("A confirmar · possível T"+r.candidatos.join(", T"));
    }else if(r.motivo==="gps_impreciso"){
      msgAuto("GPS impreciso. Escolha o território ou tente novamente ao ar livre.");
    }else{
      msgAuto(r.motivo==="endereco_nao_encontrado"?"Número sem localização exata. Confira no mapa.":"Território a confirmar. Confira no mapa.");
    }
  }
  function sincronizarAuto(){
    autoArea.hidden=territorio!=="auto"||!ruaFixa||modoVolta;
    mapaAuto.hidden=autoArea.hidden||!numInput.value.trim();gpsAuto.hidden=mapaAuto.hidden||!navigator.geolocation||!navigator.onLine||emNome();
    for(const opt of autoSel.options)if(opt.value)opt.disabled=territorioInativo(opt.value);
    if(autoSel.value&&territorioInativo(autoSel.value))autoSel.value="";
    if(autoArea.hidden){++vezAuto;clearTimeout(timerAuto);chaveAuto="";autoSel.value="";return;}
    const chave=chaveEnderecoAuto();
    if(chave===chaveAuto)return;
    chaveAuto=chave;autoSel.value="";autoManual=false;autoSel.hidden=true;clearTimeout(timerAuto);const vez=++vezAuto;
    if(!navigator.onLine){msgAuto("A confirmar ao sincronizar.");return;}
    msgAuto(numInput.value.trim()?"Buscando o território...":"Consultando territórios da rua...");
    const rua=ruaFixa,numero=numInput.value.trim();
    timerAuto=setTimeout(async()=>{
      const gps=numero&&!emNome()&&gpsCasa?.ref===contexto()&&gpsCasa.rua===rua&&Date.now()-gpsCasa.quando<60000?gpsCasa.coords:null;
      const r=await chamar("POST","/api/territorios/sugerir",{rua,numero,...(gps?{gps,gps_visita:true}:{})}).catch(()=>({ok:false}));
      aplicarAuto(r,chave,vez);
    },350);
  }
  autoSel.hidden=true;
  autoSel.onchange=()=>{autoManual=true;++vezAuto;clearTimeout(timerAuto);msgAuto(autoSel.value?"Território "+autoSel.value+" · corrigido":"Território a confirmar",!!autoSel.value);autoSel.hidden=true;};
  const lapisAuto=botao("","v2-icone-livre",()=>{autoSel.hidden=!autoSel.hidden;if(!autoSel.hidden)autoSel.focus();});
  lapisAuto.setAttribute("aria-label","Corrigir território deste endereço");lapisAuto.title="Corrigir território deste endereço";lapisAuto.innerHTML='<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="m4 16-1 5 5-1L20 8l-4-4L4 16Zm10-10 4 4"/></svg>';
  const mapaAuto=botaoMapaTerr(()=>ruaFixa,()=>numInput.value,(n,confirmado)=>{
    if(!TERRITORIOS.includes(n)||territorioInativo(n))return;
    ++vezAuto;clearTimeout(timerAuto);autoSel.value=n;autoManual=!confirmado;autoSel.hidden=true;
    msgAuto("Território "+n+(confirmado?" · confirmado":" · corrigido"),true);
  },txt=>msgAuto(txt));
  const gpsAuto=botao("","v2-icone-livre",()=>{
    if(!navigator.geolocation||!numInput.value.trim()||emNome()||territorio!=="auto")return;
    const chave=chaveEnderecoAuto(),vez=++vezAuto,ref=contexto(),rua=ruaFixa,numero=numInput.value.trim();clearTimeout(timerAuto);gpsAuto.disabled=true;msgAuto("Identificando território pelo GPS...");
    navigator.geolocation.getCurrentPosition(async({coords})=>{
      window.anotarInstalacao?.localizacaoConcedida?.();
      gpsAuto.disabled=false;if(vez!==vezAuto||chave!==chaveEnderecoAuto()||ref!==contexto()||raiz.hidden)return;
      const gps={latitude:coords.latitude,longitude:coords.longitude,precisao:coords.accuracy};gpsCasa={ref,rua,quando:Date.now(),coords:gps};
      const r=await chamar("POST","/api/territorios/sugerir",{rua,numero,gps,gps_visita:true}).catch(()=>({ok:false}));aplicarAuto(r,chave,vez);
    },()=>{gpsAuto.disabled=false;if(vez===vezAuto)msgAuto("Não consegui identificar pelo GPS. Confira no mapa.");},{enableHighAccuracy:true,timeout:10000,maximumAge:0});
  });
  gpsAuto.classList.add("v2-mapa-territorio");gpsAuto.setAttribute("aria-label","Identificar território pela localização atual");gpsAuto.title="Usar GPS no local da visita";gpsAuto.innerHTML='<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M20 10c0 5-8 10-8 10S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.6"/></svg>';gpsAuto.hidden=true;
  mapaAuto.hidden=true;
  autoArea.append(autoMsg,gpsAuto,mapaAuto,lapisAuto,autoSel);autoArea.hidden=true;

  const confirmarRua=botao("Confirmar rua","v2-primario",()=>{
    const r=ruaInput.value.trim();
    if(!territorio||!r){status.textContent="Escolha o território e informe a rua.";ruaInput.focus();return;}
    if(!confereRascunho())return;
    ruaFixa=r; origemPin=false;gpsCasa=null; limparSugestoesRegistro(); opcoesRua.replaceChildren(); salvarFluxo(); pintar(); window.focarCampoAnotar(numInput);
  });
  let k="", estadoLido="", fluxoLido="", itens=[], modoVolta=false, volta=1, feito=new Set(), ocupado=false, falhaFluxo=false;
  let envioVez=0;
  function contexto(){return "anotar-registro-v2:"+eu?.id+":"+eu?.congregacao?.id;}
  const chaveFluxo=()=>k+":fluxo", chaveDescartado=()=>k+":descartado";
  const prazoDescartado=24*60*60*1000;
  let menuRascunhoEstado="", timerDescartado;
  function lerDescartado(){
    if(!eu||k!==contexto())return null;
    const bruto=ler(chaveDescartado());
    if(!bruto)return null;
    try{
      const a=JSON.parse(bruto);
      if(a.contexto!==k||!Array.isArray(a.itens)||!a.itens.every(minha)||!a.fluxo||!Number.isFinite(a.expira))return null;
      if(a.expira<=Date.now()){
        if(ler(chaveDescartado())===bruto)try{localStorage.removeItem(chaveDescartado());}catch{}
        return null;
      }
      return {...a,bruto};
    }catch{return null;}
  }
  const temRascunho=()=>!!(itens.length||ruaFixa||ruaInput.value.trim()||numInput.value.trim());
  const emFila=lista=>{const ids=new Set(lista.map(v=>v.chave));return lerFila().some(v=>ids.has(v.chave));};
  const textoQuantidade=lista=>{
    const n=new Set(lista.map(primeiro)).size;
    return n+(n===1?" casa":" casas")+" e "+lista.length+(lista.length===1?" tentativa":" tentativas");
  };
  // Salva a cópia antes de alterar qualquer parte do turno. A fila oficial nunca é tocada.
  // Se uma escrita falhar, a cópia permanece disponível e o rascunho não é descartado.
  function trocarEstadoLocal(novos,fluxo){
    const novoFluxo=JSON.stringify(fluxo), novoEstado=JSON.stringify(novos);
    if(!guardar(chaveFluxo(),novoFluxo))return false;
    if(!guardar(k,novoEstado)){
      guardar(chaveFluxo(),fluxoLido);
      return false;
    }
    estadoLido=novoEstado;fluxoLido=novoFluxo;
    ++gpsVez;++consultaVez;clearTimeout(tempoAviso);
    limparSugestoesRegistro();lerRascunho();
    try{if(territorio)sessionStorage.setItem(chaveTerr(),territorio);else sessionStorage.removeItem(chaveTerr());}catch{}
    return true;
  }
  function descartarTurno(){
    if(ocupado||k!==contexto()||!confereRascunho()||(!temRascunho()&&!territorio))return;
    if(emFila(itens)){status.textContent="Há visitas na fila de envio. Aguarde a conclusão antes de descartar.";return;}
    const conta=k, estado=estadoLido, fluxo=fluxoLido, anterior=lerDescartado(), rua=ruaInput.value, numero=numInput.value;
    const guardarCopia=temRascunho();
    const texto=(itens.length?"Descartar "+textoQuantidade(itens)+" deste turno, sem enviar?":"Descartar o endereço selecionado e reiniciar?")+
      (guardarCopia?" A cópia fica neste aparelho por 24 horas.":"")+
      (guardarCopia&&anterior?" Isso substitui o último rascunho descartado.":"")+
      (emNome()&&numero.trim()?" O número sem resultado lançado em nome de outro usuário não será recuperado.":"");
    confirmar({titulo:"Descartar anotações?",texto,rotulo:"Descartar",acao:(_,d)=>{
      if(ocupado||conta!==contexto()||k!==conta||!confereRascunho()||estado!==estadoLido||fluxo!==fluxoLido||rua!==ruaInput.value||numero!==numInput.value||lerDescartado()?.bruto!==anterior?.bruto||emFila(itens)){
        d.msg("O rascunho mudou. Feche e confira antes de descartar.");return false;
      }
      if(guardarCopia){
        const copia={contexto:k,expira:Date.now()+prazoDescartado,itens,
          fluxo:{ref:refFluxo(),territorio,ruaFixa,ruaDigitada:rua,numero:emNome()?"":numero,origemPin,modoVolta,volta,feito:[...feito]}};
        const bruto=JSON.stringify(copia);
        if(!guardar(chaveDescartado(),bruto)||ler(chaveDescartado())!==bruto){d.msg("Não consegui guardar a cópia. Nada foi descartado.");return false;}
      }
      if(!trocarEstadoLocal([],{ref:"",territorio:"",ruaFixa:"",ruaDigitada:"",numero:"",origemPin:false,modoVolta:false,volta:1,feito:[]})){
        d.msg("Não consegui reiniciar. O rascunho e a cópia continuam neste aparelho.");return false;
      }
      fecharMenu();pintar();status.textContent=guardarCopia?"Anotações descartadas. Podes recuperar por 24 horas.":"Registro reiniciado.";
      return true;
    }});
  }
  function recuperarTurno(){
    if(ocupado||k!==contexto()||!confereRascunho())return;
    const a=lerDescartado();
    if(!a){pintar();return;}
    if(temRascunho()){dialogo("Recuperar rascunho",(c)=>c.append(el("p","data","Conclua o turno atual antes de recuperar outro. Nada foi alterado.")));return;}
    if(emFila(a.itens)){status.textContent="Há visitas desta cópia na fila de envio. Não vou duplicá-las.";return;}
    const conta=k,estado=estadoLido,fluxo=fluxoLido;
    confirmar({titulo:"Recuperar rascunho?",texto: (a.itens.length?"Recuperar "+textoQuantidade(a.itens):"Recuperar o endereço selecionado")+" e continuar de onde parou? Nada será enviado agora.",rotulo:"Recuperar",acao:(_,d)=>{
      if(ocupado||k!==conta||contexto()!==conta||!confereRascunho()||estado!==estadoLido||fluxo!==fluxoLido||temRascunho()||lerDescartado()?.bruto!==a.bruto||emFila(a.itens)){
        d.msg("A cópia ou o turno atual mudou. Feche e confira novamente.");return false;
      }
      if(!trocarEstadoLocal(a.itens,a.fluxo)){d.msg("Não consegui recuperar neste aparelho. A cópia continua guardada.");return false;}
      try{if(ler(chaveDescartado())===a.bruto)localStorage.removeItem(chaveDescartado());}catch{}
      fecharMenu();pintar();status.textContent="Rascunho recuperado.";return true;
    }});
  }
  function atualizarMenuRascunho(){
    const a=lerDescartado(), podeDescartar=!!(temRascunho()||territorio), podeRecuperar=!!a;
    clearTimeout(timerDescartado);
    if(a)timerDescartado=setTimeout(()=>{if(!raiz.hidden)pintar();else lerDescartado();},Math.max(0,a.expira-Date.now()+50));
    const assinatura=String(podeDescartar)+":"+String(podeRecuperar)+":"+String(ocupado);
    if(assinatura!==menuRascunhoEstado){
      if(acoesRascunho.contains(menuV2?.grupo))fecharMenu();
      menuRascunhoEstado=assinatura;
      const op=[];
      if(podeDescartar&&!ocupado)op.push(["Descartar anotações","lixeira",descartarTurno,true]);
      if(podeRecuperar&&!ocupado)op.push(["Recuperar rascunho","arquivar",recuperarTurno,false]);
      acoesRascunho.replaceChildren(...(op.length?[menuVisual(op,"Opções do rascunho")]:[]));
    }
    acoesRascunho.hidden=!usarRegistroV2()||formularioV1||!acoesRascunho.childElementCount;
    topoRascunho.hidden=progresso.hidden;
  }
  const refFluxo=()=>itens.at(-1)?.chave||"";
  function salvarFluxo(ajustes={}, aposGravar=false){
    if(!eu||k!==contexto())return false;
    if(!aposGravar&&!confereRascunho())return false;
    const salvo=JSON.stringify({ref:refFluxo(),territorio,ruaFixa,ruaDigitada:ruaInput.value,
      numero:emNome()?"":numInput.value,origemPin,modoVolta,volta,feito:[...feito],...ajustes});
    falhaFluxo=!guardar(chaveFluxo(),salvo);
    if(!falhaFluxo)fluxoLido=salvo;
    return !falhaFluxo;
  }
  function confirmarEstado(novos, ajustes={}) {
    if (!confereRascunho()) return false;
    const serializado=JSON.stringify(novos);
    if (!guardar(k,serializado)) {
      status.textContent="O aparelho não conseguiu guardar este rascunho. Não feche a tela.";
      return false;
    }
    estadoLido=serializado; itens=novos; salvarFluxo(ajustes,true); return true;
  }
  function lerRascunho(){
    estadoLido=ler(k)||"";
    itens=[];
    try { const l=JSON.parse(estadoLido||"[]"); if(Array.isArray(l)) itens=l.filter(minha); } catch {}
    fluxoLido=ler(chaveFluxo())||"";let f={};
    try{f=JSON.parse(fluxoLido)||{};}catch{}
    const atual=itens.at(-1), valido=f.ref===refFluxo();
    const ultimaVolta=Math.max(1,...itens.map(v=>Number(v.volta_turno)||1));
    volta=(!itens.length&&!valido)?1:Math.max(ultimaVolta,Number.isInteger(f.volta)&&f.volta>=1?f.volta:1);
    feito=new Set([...(Array.isArray(f.feito)&&f.volta===volta?f.feito:[]),...itens.filter(v=>v.volta_turno===volta&&volta>1).map(primeiro)]);
    modoVolta=!!(itens.length&&(valido&&f.modoVolta||!valido&&atual?.volta_turno>1));
    let guardado="";
    try{guardado=sessionStorage.getItem(chaveTerr())||"";}catch{}
    territorio=valido?(f.territorio||""):(atual?.territorio||guardado);
    if(autoDisponivel()&&!itens.length&&!f.numero)territorio="auto";
    if(territorio!=="auto"&&!TERRITORIOS.includes(territorio))territorio=atual?.territorio||"";
    ruaFixa=valido?String(f.ruaFixa||"").slice(0,160):(atual?.endereco||"");
    origemPin=valido&&!!f.origemPin;mostraTerr=false;
    ruaInput.value=ruaFixa||(valido?String(f.ruaDigitada||"").slice(0,160):"");
    numInput.value=valido?String(f.numero||"").slice(0,60):"";
    falhaFluxo=false;
    avisoContato.hidden=true;opcoesRua.replaceChildren();
  }
  function confereRascunho(){
    if ((ler(k)||"")===estadoLido&&(ler(chaveFluxo())||"")===fluxoLido)return true;
    lerRascunho();pintar();
    status.textContent="O rascunho mudou em outra aba. Confira a lista e tente de novo.";
    return false;
  }
  function atualizarContexto(){
    if (k===contexto()) return;
    k=contexto(); itens=[]; feito=new Set(); modoVolta=false;volta=1;
    lerRascunho();
    status.textContent="";
  }
  const primeiro=(v)=>v.casa || v.chave;
  const dados=(v)=>[v.endereco,v.numero,v.bloco,v.apto,v.complemento].filter(Boolean).join(", ");
  function resumo(v) {
    const d=el("div","v2-linha v2-rascunho");
    d.append(el("span","",v.numero + (v.complemento ? " · "+v.complemento : "")),seloRegistro(v.resultado));
    d.classList.toggle("v2-rascunho-longo",v.numero.length>10||!!v.complemento||!!v.em_nome);
    if(!ocupado){
      const a=el("div","v2-rascunho-icones");
      a.append(iconeLivre("lapis","Corrigir anotação no rascunho",()=>editar(v)),
        iconeLivre("lixeira","Excluir anotação no rascunho",()=>excluirRascunho(v)));
      d.append(a);
    }
    if(territorio==="auto"||v.territorio_auto) d.firstElementChild.append(el("small","v2-compact",v.territorio?" · T"+v.territorio:" · A confirmar"));
    if(v.em_nome) d.firstElementChild.append(el("small","v2-compact"," · "+nomeDaAnotacao(v)));
    return d;
  }
  // Ao retirar uma tentativa, as próximas continuam ligadas apenas a uma
  // tentativa ainda existente desta mesma casa; nenhuma outra anotação é apagada.
  function reencadearRascunho(novos,id,ignorar=""){
    let raizCasa="", anterior=null;
    return novos.map(v=>{
      if(v.chave===ignorar||primeiro(v)!==id)return v;
      const x={...v};delete x.casa;delete x.continua_chave;
      if(!raizCasa)raizCasa=x.chave;
      else {x.casa=raizCasa;if(anterior.resultado==="nc")x.continua_chave=anterior.chave;}
      anterior=x;return x;
    });
  }
  function guardarEdicaoRascunho(novos){
    const novaVolta=novos.length?volta:1, novoModo=!!novos.length&&modoVolta;
    const feitos=new Set(novos.filter(v=>novaVolta>1&&v.volta_turno===novaVolta).map(primeiro));
    if(!confirmarEstado(novos,{volta:novaVolta,modoVolta:novoModo,feito:[...feitos]}))return false;
    volta=novaVolta;modoVolta=novoModo;feito=feitos;return true;
  }
  function excluirRascunho(v){
    if(ocupado||k!==contexto()||!confereRascunho())return;
    confirmar({titulo:"Excluir anotação?",texto:dados(v)+" · "+rotulos[v.resultado]+". Só esta anotação será retirada antes do envio.",
      rotulo:"Excluir anotação",acao:(_,d)=>{
        if(ocupado||k!==contexto()||!confereRascunho()||!itens.some(x=>x.chave===v.chave)){
          d.msg("O rascunho mudou. Feche e confira novamente.");return false;
        }
        if(!guardarEdicaoRascunho(reencadearRascunho(itens.filter(x=>x.chave!==v.chave),primeiro(v)))){
          d.msg(status.textContent);return false;
        }
        status.textContent="Anotação excluída do rascunho.";pintar();return true;
      }});
  }
  function pintar() {
    const escolhida=!!territorio;
    entrada.hidden=modoVolta;
    ruaCampo.hidden=!escolhida;
    terrBloco.hidden=territorio==="auto";
    terrRotulo.textContent=territorio==="auto"?"Território por endereço":escolhida?"Território "+territorio+(territorioInativo(territorio)?" · Inativo":""):"Território";
    grade.hidden=escolhida&&!mostraTerr;
    autoBtn.hidden=!(autoDisponivel()&&(mostraTerr||!escolhida));autoBtn.setAttribute("aria-pressed",String(territorio==="auto"));
    trocarTerr.hidden=!escolhida;
    trocarTerr.setAttribute("aria-expanded",String(!grade.hidden));
    for(const b of grade.children){decorarTerritorio(b);b.setAttribute("aria-pressed",String(!b.disabled&&b.dataset.terr===territorio));}
    pin.hidden=!!ruaFixa||!eu?.localizar_rua||!navigator.geolocation||!navigator.onLine;
    pin.disabled=!!ruaFixa;
    corrigirRuaAtual.hidden=!ruaFixa;
    confirmarRua.hidden=!escolhida||!!ruaFixa;
    opcoesRua.hidden=!!ruaFixa||!opcoesRua.childElementCount;
    ruaInput.readOnly=!!ruaFixa;
    if(ruaFixa)ruaInput.value=ruaFixa;
    ruaInput.classList.toggle("v2-rua-do-pin",!!ruaFixa&&origemPin);
    coleta.hidden=!ruaFixa||!escolhida||modoVolta;
    sincronizarAuto();
    papel.hidden=!emNome()||coleta.hidden;
    const ruas=new Map(), abertos=new Set([...rows.querySelectorAll("details[open]")].map(d=>d.dataset.ruaGrupo));
    itens.forEach(v=>{const chave=JSON.stringify([v.territorio,v.endereco]);if(!ruas.has(chave))ruas.set(chave,[]);ruas.get(chave).push(v);});
    rows.replaceChildren(); atualRua.replaceChildren();
    for (const [chave, lista] of ruas) {
      const [terr,r]=JSON.parse(chave);
      if(r===ruaFixa&&(terr===territorio||territorio==="auto")&&!modoVolta){atualRua.append(...lista.map(resumo));continue;}
      const d=el("details","v2-bloco v2-rua");d.dataset.ruaGrupo=chave;d.open=abertos.has(chave);
      d.append(el("summary","",r+" · "+(terr?"Terr. "+terr:"A confirmar")+" · "+lista.length),...lista.map(resumo));
      rows.append(d);
    }
    const casas=new Map();
    for (const v of itens) casas.set(primeiro(v),[v,(casas.get(primeiro(v))?.[1]||0)+1]);
    const ausentes=[...casas].filter(([id,[v,n]])=>v.resultado==="nc"&&n<4);
    progresso.hidden=!itens.length&&!falhaFluxo;
    const faltam=ausentes.filter(([id])=>!feito.has(id)).length;
    progresso.textContent=itens.length?casas.size+(casas.size===1?" casa":" casas")+" · "+itens.length+(itens.length===1?" tentativa":" tentativas")+" · "+volta+"ª volta"+(modoVolta?" · "+faltam+" faltam nesta volta":"")+" · guardado no celular":"";
    if(falhaFluxo)progresso.textContent+=(itens.length?" · ":"")+"Não consegui guardar a etapa atual.";
    if(!itens.length&&!falhaFluxo&&lerDescartado()){progresso.hidden=false;progresso.textContent="Rascunho disponível para recuperar";}
    atualizarMenuRascunho();
    api.situacaoEnvios();
    btnVolta.hidden=!ausentes.length;
    voltas.replaceChildren(); voltas.hidden=!modoVolta;
    resultados.hidden=extra.hidden=modoVolta;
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
          const preparar=r=>({...v,casa:primeiro(v),continua_chave:v.chave,chave:novaChave(),data:hoje(),hora:agora(),resultado:r,volta_turno:volta,
            contato:"",contato_tel:"",consentiu:false,proximo_dia:"",proximo_hora:"",obs:"",estudo_aceito:false});
          row.append(el("span","",v.numero+" · "+(n+1)+"ª tentativa"),
            ...["nc","conversa"].map(r=>botao(rotulos[r],"v2-botao v2-"+r,()=>{
              if(confirmarEstado([...itens,preparar(r)],{feito:[...feito,primeiro(v)],numero:""})){feito.add(primeiro(v));pintar();}
            })));
          const x=el("div","v2-extra-repetir"), y=el("div","v2-resultados v2-secundarios");
          y.hidden=true;
          const b=botao("Outros resultados","v2-botao v2-line-end",()=>{y.hidden=!y.hidden;b.setAttribute("aria-expanded",String(!y.hidden));});
          b.setAttribute("aria-expanded","false");
          y.append(...["re","eb","nao_visitar"].map(r=>botao(rotulos[r],"v2-botao v2-"+r,()=>complementar(preparar(r),false,primeiro(v)))));
          x.append(b,y);voltas.append(row,x);
        }
      }
      if (!grupos.size) voltas.append(el("p","data","Volta concluída."));
    }
    const pendentesDaVolta=ausentes.some(([id])=>!feito.has(id));
    btnVolta.disabled=modoVolta&&pendentesDaVolta;
    btnVolta.textContent=modoVolta?"Outra volta":volta>1&&pendentesDaVolta?"Continuar volta":"Tentar de novo";
    btnNova.textContent=modoVolta?"Voltar às ruas":"Nova rua";
    btnEnviar.disabled=ocupado||!itens.length;
    btnEnviar.hidden=!itens.length;
    btnNova.hidden=!ruaFixa&&!modoVolta;
    acoes.hidden=btnEnviar.hidden&&btnNova.hidden&&btnVolta.hidden;
  }
  function campoV(id, tipo, value="", max){
    const x=el(tipo==="textarea"?"textarea":"input"); x.id="v2-"+id;
    if(tipo!=="textarea")x.type=tipo; x.value=value; if(max)x.maxLength=max; return x;
  }
  function dialogo(titulo, montar) {
    const dlg=$("#ficha"), c=$("#ficha-corpo"), t=el("h3","",titulo);
    t.id="ficha-t"; c.oninput=null; c.replaceChildren(t);
    const fechar=()=>{if(dlg.open)dlg.close();};
    const x=botaoFecharModal(dlg,fechar);
    c.replaceChildren(topoModalX(t,x));
    montar(c,fechar);
    if(!dlg.open)dlg.showModal();
    x.focus({preventScroll:true});
  }
  function base(res) {
    if(ocupado)return null;
    const endereco=ruaFixa, numero=/^s\/?n$/i.test(numInput.value.trim())?"S/N":numInput.value.trim();
    if(!territorio){status.textContent="Escolha o território.";(grade.querySelector("button")||trocarTerr).focus();return null;}
    const territorioReal=territorio==="auto"?autoSel.value:territorio;
    if(territorioReal&&!TERRITORIOS.includes(territorioReal)){status.textContent="Confira o território deste endereço.";return null;}
    if(territorioInativo(territorioReal)){status.textContent="Este território está inativo. Escolha outro para novas anotações.";return null;}
    if(!endereco){status.textContent="Informe a rua.";ruaInput.focus();return null;}
    if(numero.length>60 || !numero || !/[\p{L}\p{N}]/u.test(numero)){status.textContent="Digite o número. Se não houver número, use S/N.";numInput.focus();return null;}
    const quem=emNome()?$("#quem").value:"";
    if(emNome()&&!quem){status.textContent="Escolha quem fez a visita.";$("#quem").focus();return null;}
    return {chave:novaChave(),usuario:eu.id,cong:eu.congregacao.id,aparelho,territorio:territorioReal,territorio_auto:territorio==="auto",territorio_manual:territorio==="auto"&&autoManual,endereco,numero,
      nome_papel:quem ? $("#quem").selectedOptions[0]?.textContent : "",
      resultado:res,volta_turno:volta,numero_livre:true,data:emNome()?$("#v2-data-papel").value:hoje(),hora:emNome()?$("#v2-hora-papel").value:agora(),em_nome:quem,
      bloco:"",apto:"",complemento:"",obs:""};
  }
  function registrar(v, ajustar, voltaCasa="") {
    if(!v.data){status.textContent="Informe a data da visita.";return false;}
    if(!ajustar&&!v.continua_chave&&v.numero!=="S/N"&&itens.some(t=>t.territorio===v.territorio&&norm(t.endereco)===norm(v.endereco)&&norm(t.numero)===norm(v.numero)&&t.complemento===v.complemento)){
      status.textContent="Essa casa já foi anotada. Usa Tentar de novo para registrar outra tentativa.";
      return false;
    }
    if(ajustar){
      const antes=itens.find(x=>x.chave===v.chave);
      if(!antes)return false;
      const mudouCasa=["endereco","numero","bloco","apto","complemento"].some(k=>antes[k]!==v[k]);
      let novos=itens.map(x=>x.chave===v.chave?v:x);
      if(mudouCasa)novos=reencadearRascunho(novos,primeiro(antes),v.chave);
      else if(antes.resultado!==v.resultado)novos=reencadearRascunho(novos,primeiro(antes));
      if(!guardarEdicaoRascunho(novos))return false;
    }else if(!confirmarEstado([...itens,v],{numero:"",feito:voltaCasa?[...feito,voltaCasa]:[...feito]}))return false;
    if(voltaCasa)feito.add(voltaCasa);
    status.textContent=rotulos[v.resultado]+" · "+v.numero+" guardado no celular.";
    if(!ajustar){gpsCasa=null;numInput.value="";numInput.disabled=false;avisoContato.hidden=true;}
    pintar(); if(!ajustar && !$("#ficha").open)window.focarCampoAnotar(numInput);
    return true;
  }
  function complementar(v, ajustando=false, voltaCasa=""){
    dialogo(ajustando?"Editar anotação":rotulos[v.resultado],(c,fechar)=>{
      const endereco=campoV("edit-rua","text",v.endereco,160), numero=campoV("edit-numInput","text",v.numero,60);
      let terrEditado=String(v.territorio||"");
      const res=escolha("v2-edit-res",Object.entries(rotulos));res.value=v.resultado;
      const bloco=campoV("edit-bloco","text",v.bloco,30),apto=campoV("edit-apto","text",v.apto,30),comp=campoV("edit-comp","text",v.complemento,60);
      const nome=campoV("edit-nome","text",v.contato,80),tel=campoV("edit-tel","tel",v.contato_tel,20);
      const dia=campoV("edit-dia","date",v.proximo_dia), hora=campoV("edit-hora","time",v.proximo_hora);
      dia.min=hojePT();dia.max="2027-01-31";
      const obs=campoV("edit-obs","textarea",v.obs,1000),cons=campoV("edit-cons","checkbox");cons.checked=v.consentiu===true;
      const msg=el("p","msg");msg.setAttribute("role","alert");
      const detalhe=el("div"),ident=el("div"), ag=el("div");
      const concordancia=el("label","anotar-consentimento");
      concordancia.append(cons,el("span","","A pessoa concordou em guardar o contato"));
      ident.append(campo("Nome do morador (opcional)",nome),campo("WhatsApp (opcional)",tel),concordancia);
      ag.append(campo("Próxima visita (opcional)",dia),campo("Hora (opcional)",hora));
      const atual=()=>{ident.hidden=!["re","eb"].includes(res.value); ag.hidden=res.value!=="re";};
      res.onchange=atual;atual();
      detalhe.append(campo("Torre/Bloco",bloco),campo("Apartamento",apto),campo("Complemento",comp));
      if(ajustando){
        const lista=el("div","v2-editor-sugestoes");lista.id="v2-rascunho-ruas";lista.hidden=true;
        endereco.placeholder="Buscar rua";
        const cancelar=ligarSugestoesEditor(endereco,lista);
        $("#ficha").addEventListener("close",cancelar,{once:true});
        const terrCampo=el("div","field"), rotuloTerr=el("span","v2-campo-rotulo","Território");
        const opcoes=el("div","v2-editor-territorios");opcoes.id="v2-rascunho-territorios";opcoes.hidden=true;
        opcoes.setAttribute("role","group");opcoes.setAttribute("aria-label","Selecionar território");
        const trocar=botao(terrEditado?"Território "+terrEditado:"Selecionar território","v2-editor-terr-abrir",()=>{
          opcoes.hidden=!opcoes.hidden;trocar.setAttribute("aria-expanded",String(!opcoes.hidden));
        });
        trocar.setAttribute("aria-expanded","false");trocar.setAttribute("aria-controls",opcoes.id);
        for(const n of TERRITORIOS){
          const b=botao(n,"",()=>{
            if(territorioInativo(n))return;
            terrEditado=n;trocar.textContent="Território "+n;
            for(const x of opcoes.children)x.setAttribute("aria-pressed",String(x.dataset.terr===n));
            opcoes.hidden=true;trocar.setAttribute("aria-expanded","false");trocar.focus({preventScroll:true});
          });
          b.dataset.terr=n;decorarTerritorio(b);b.setAttribute("aria-pressed",String(n===terrEditado));opcoes.append(b);
        }
        const verMapa=botaoMapaTerr(()=>endereco.value,()=>numero.value,(n,confirmado)=>{
          terrEditado=n;trocar.textContent="Território "+n+(confirmado?" · confirmado":"");opcoes.hidden=true;
          for(const x of opcoes.children)x.setAttribute("aria-pressed",String(x.dataset.terr===n));
        },txt=>{msg.textContent=txt;});
        const linhaTerr=el("div","v2-rota-territorio");linhaTerr.append(trocar,verMapa);
        terrCampo.append(rotuloTerr,linhaTerr,opcoes);
        c.append(terrCampo,campo("Rua",endereco),lista,campo("Número",numero),campo("Resultado",res),secao("Unidade e complemento",detalhe));
      } else c.append(el("p","data",dados(v)));
      function limparAviso(){
        msg.textContent="";
        cons.removeAttribute("aria-invalid");
      }
      for(const campo of [nome,tel,cons,res,dia,hora,numero,endereco])campo.addEventListener("input",limparAviso);
      cons.addEventListener("change",limparAviso);
      const confirmar=botao("Confirmar","send",()=>{
        limparAviso();
        if(!numero.value.trim()||!endereco.value.trim()){msg.textContent="Confira rua e número.";return;}
        if(!ident.hidden&&(nome.value.trim()||tel.value.trim())&&!cons.checked){
          msg.textContent="Confirme que a pessoa concordou em guardar o contato.";
          cons.setAttribute("aria-invalid","true");cons.focus({preventScroll:true});return;
        }
        if(!ident.hidden && !/^[0-9 ()+-]{0,20}$/.test(tel.value.trim())){msg.textContent="Confira o WhatsApp.";return;}
        if(!ag.hidden && ((hora.value&&!dia.value)||(dia.value&&!dia.checkValidity()))){msg.textContent="Confira o dia da próxima visita.";return;}
        const mudou=endereco.value.trim()!==v.endereco||numero.value.trim()!==v.numero||bloco.value.trim()!==v.bloco||apto.value.trim()!==v.apto||comp.value.trim()!==v.complemento;
        if(ajustando&&((terrEditado&&!TERRITORIOS.includes(terrEditado))||terrEditado!==v.territorio&&territorioInativo(terrEditado))){msg.textContent="Escolha um território ativo.";return;}
        const correcaoTerr=terrEditado!==String(v.territorio||"");
        const x={...v,territorio:(!correcaoTerr&&v.territorio_auto&&mudou)?"":terrEditado,territorio_manual:correcaoTerr||(!mudou&&v.territorio_manual===true),endereco:endereco.value.trim(),numero:numero.value.trim(),bloco:bloco.value.trim(),apto:apto.value.trim(),complemento:comp.value.trim(),resultado:res.value,
          contato:ident.hidden?"":nome.value.trim(),contato_tel:ident.hidden?"":tel.value.trim(),consentiu:!ident.hidden&&cons.checked,
          proximo_dia:ag.hidden?"":dia.value,proximo_hora:ag.hidden?"":hora.value,estudo_aceito:res.value==="eb",obs:obs.value.trim()};
        if(mudou){delete x.casa;delete x.continua_chave;}
        if(registrar(x,ajustando,voltaCasa)){fechar(); if(voltaCasa)pintar();else if(!ajustando)window.focarCampoAnotar(numInput);}
        else msg.textContent=status.textContent;
      });
      confirmar.addEventListener("pointerdown",e=>{
        // No iOS, a mudança de altura do teclado pode engolir o toque de confirmação.
        if(e.pointerType==="touch"&&c.contains(document.activeElement)&&document.activeElement.matches("input:not([type=checkbox]),textarea"))e.preventDefault();
      });
      c.append(ident,ag,campo("Observações (opcional)",obs),msg,confirmar);
    });
  }
  function editar(v){complementar(v,true);}
  function marcar(r) {
    const v=base(r); if(!v)return;
    if(["re","eb","nao_visitar"].includes(r))complementar(v); else registrar(v);
  }
  async function mandar() {
    if(ocupado||!itens.length)return false;
    if(numInput.value.trim() ){status.textContent="Marque o resultado do número atual ou limpe o campo antes de enviar.";return false;}
    if(!confereRascunho())return false;
    const lote=[...itens], chaves=new Set(lote.map(x=>x.chave));
    if (!gravarFila([...lerFila().filter(x=>!chaves.has(x.chave)),...lote])){
      status.textContent="Não consegui guardar o envio no aparelho. Nada foi descartado.";return false;
    }
    ocupado=true;
    try{
      // A fila oficial envia na ordem e conserva cada chave para recuperação sem duplicar.
      if (!confirmarEstado([],{ruaFixa:"",ruaDigitada:"",numero:"",origemPin:false,modoVolta:false,volta:1,feito:[]})) {status.textContent="As visitas estão na fila. O rascunho ainda aparece neste aparelho."; return true;}
      // A fila já é durável; limpar o endereço sem mexer no território escolhido.
      modoVolta=false;volta=1; feito.clear(); limparEnderecoRegistro(); if(autoDisponivel()){territorio="auto";salvarFluxo();} pintar(); mostrarFila();
      const c=contexto(), vez=++envioVez;
      status.textContent=navigator.onLine?"Enviando visitas.":"Guardado neste aparelho. Envia quando a internet voltar.";
      const mensagem=status.textContent;
      const atualizar=()=>{
        if(vez!==envioVez||contexto()!==c||status.textContent!==mensagem)return;
        if(!lerFila().some(x=>chaves.has(x.chave))){
          status.textContent="Enviado!";
          if(!raiz.hidden)carregarSituacaoTerritorios();
          if(!raiz.hidden&&!itens.length&&!ruaInput.value)celebrarRegistro(lote.some(x=>x.estudo_aceito)?"Parabéns, tchê!":"Tri bom!",lote.some(x=>x.estudo_aceito));
        }else status.textContent=navigator.onLine?"Acompanhe as visitas na fila de envio.":"Guardado neste aparelho. Envia quando a internet voltar.";
      };
      // Fecha a confirmação assim que a fila foi guardada. A rede não segura a tela.
      void enviarFila().then(atualizar,atualizar);
      return true;
    } finally { ocupado=false; pintar(); }
  }
  function limparEnderecoRegistro(){
    ++gpsVez;++consultaVez;clearTimeout(tempoAviso);
    ruaFixa="";origemPin=false;gpsCasa=null;ruaInput.readOnly=false;ruaInput.value="";numInput.value="";
    avisoContato.hidden=true;opcoesRua.replaceChildren();limparSugestoesRegistro();
  }
  const btnNova=botao("Nova rua","ghost",()=>{
    if(!confereRascunho())return;
    if(modoVolta){modoVolta=false;salvarFluxo();pintar();return;}
    if(numInput.value.trim()){status.textContent="Marque o resultado do número atual ou limpe o campo.";return;}
    limparEnderecoRegistro();salvarFluxo();pintar();window.focarCampoAnotar(ruaInput);
  });
  const btnVolta=botao("Tentar novamente","ghost",()=>{
    if(numInput.value.trim()){status.textContent="Marque o resultado do número atual ou limpe o campo.";return;}
    if(btnVolta.disabled||!confereRascunho())return;
    const ultimas=new Map();for(const v of itens)ultimas.set(primeiro(v),[v,(ultimas.get(primeiro(v))?.[1]||0)+1]);
    const retomar=!modoVolta&&volta>1&&[...ultimas].some(([id,[v,n]])=>v.resultado==="nc"&&n<4&&!feito.has(id));
    if(!retomar){volta++;feito=new Set();}
    numInput.blur();modoVolta=true;salvarFluxo();pintar();
    voltas.scrollIntoView({block:"nearest",behavior:"instant"});
  });
  const btnEnviar=botao("Enviar e encerrar","send",()=>{
    if(numInput.value.trim()){status.textContent="Marque o resultado do número atual ou limpe o campo antes de enviar."; return;}
    const creditos=new Map();
    for(const v of itens){const nome=nomeDaAnotacao(v);creditos.set(nome,(creditos.get(nome)||0)+1);}
    const nCasas=new Set(itens.map(primeiro)).size;
    const texto=nCasas+(nCasas===1?" casa":" casas")+" · "+itens.length+(itens.length===1?" tentativa. ":" tentativas. ")+[...creditos].map(([nome,n])=>nome+": "+n+(n===1?" anotação":" anotações")).join(" · ");
    confirmar({titulo:"Enviar e encerrar?",texto,rotulo:"Enviar",acao:mandar});
  });
  const extra=el("div","v2-outros");
  const outrosBtn=botao("Outros resultados","v2-botao v2-line-end",()=>{
    if(!base("re"))return;
    dialogo("Outros resultados",(c,fechar)=>{
      const a=el("div","v2-secundarios");
      for(const r of ["re","eb","nao_visitar"])a.append(botao(rotulos[r],"v2-botao v2-"+r,()=>{fechar();marcar(r);}));
      c.append(a);
    });
  });
  extra.append(outrosBtn);
  ["nc","conversa"].forEach(r=>resultados.append(botao(rotulos[r],"res-grande v2-botao v2-"+r,()=>marcar(r))));
  const pd=campoV("data-papel","date",hoje()), ph=campoV("hora-papel","time");
  papel.append(campo("Data",pd),campo("Hora (opcional)",ph));
  const simples=botao("Voltar ao registro simplificado","ghost mini",()=>{formularioV1=false;mostrarVersaoRegistrar();api.abrir();});
  simples.id="v2-voltar-simples"; form.prepend(simples);
  const trocarTerr=botao("Trocar","v2-botao",()=>{
    mostraTerr=!mostraTerr; pintar();
    if(mostraTerr){grade.querySelector('[aria-pressed="true"]')?.focus();carregarSituacaoTerritorios();}
  });
  trocarTerr.id="v2-terr-trocar";trocarTerr.setAttribute("aria-controls",grade.id);
  const autoBtn=botao("Localizar pelo endereço","v2-botao",()=>{
    if(!confereRascunho())return;
    territorio="auto";mostraTerr=false;chaveAuto="";
    try{sessionStorage.setItem(chaveTerr(),"auto");}catch{}
    salvarFluxo();pintar();
  });
  autoBtn.id="v2-terr-auto";autoBtn.hidden=true;
  terrTopo.append(terrRotulo,trocarTerr);terrBloco.append(terrTopo,autoBtn,grade);
  for(const n of TERRITORIOS){
    const b=botao(n,"",()=>{
      if(!confereRascunho())return;
      territorio=n;mostraTerr=false;
      try{sessionStorage.setItem(chaveTerr(),n);}catch{}
      salvarFluxo();pintar();
    });
    b.setAttribute("aria-label","Território "+n);b.dataset.terr=n;grade.append(b);
  }
  const pin=botao("","v2-pin",()=>{
    const vez=++gpsVez, c=contexto();
    limparSugestoesRegistro();pin.disabled=true;status.textContent="Buscando a tua localização.";
    const valido=()=>vez===gpsVez&&c===contexto()&&!raiz.hidden&&!ruaFixa;
    navigator.geolocation.getCurrentPosition(async ({coords})=>{
      window.anotarInstalacao?.localizacaoConcedida?.();
      if(!valido())return;
      const r=await chamar("POST","/api/ruas/localizar",{latitude:coords.latitude,longitude:coords.longitude,precisao:coords.accuracy});
      if(!valido())return;
      pin.disabled=false;
      if(!r.ok||!r.ruas?.length){status.textContent=r.erro||"Não encontrei a rua. Digita o nome.";return;}
      status.textContent="Confere qual é a rua.";
      opcoesRua.replaceChildren(...r.ruas.map(n=>botao(n,"v2-botao v2-found",()=>{
        if(!valido()||!confereRascunho())return;
        ruaInput.value=ruaFixa=n;origemPin=true;if(!emNome())gpsCasa={ref:c,rua:n,quando:Date.now(),coords:{latitude:coords.latitude,longitude:coords.longitude,precisao:coords.accuracy}};limparSugestoesRegistro();salvarFluxo();
        status.textContent="";pintar();window.focarCampoAnotar(numInput);
      })));
      pintar();
    },()=>{
      if(!valido())return;
      pin.disabled=false;status.textContent="Não consegui localizar. Digita a rua normalmente.";
    },{enableHighAccuracy:true,timeout:10000,maximumAge:0});
  });
  pin.setAttribute("aria-label","Localizar minha rua");pin.title="Localizar minha rua";
  pin.innerHTML='<svg width="24" height="24" viewBox="0 0 24 28" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M21 10c0 7-9 15-9 15S3 17 3 10a9 9 0 0 1 18 0Z"/><circle cx="12" cy="10" r="3"/></svg>';
  const corrigirRuaAtual=botaoIcone("lapis","Alterar rua atual",()=>{
    if(ocupado||!confereRascunho())return;
    // Não descarta os números já registrados nem o número ainda digitado.
    ++gpsVez;++consultaVez;clearTimeout(tempoAviso);
    ruaFixa="";origemPin=false;gpsCasa=null;ruaInput.readOnly=false;opcoesRua.replaceChildren();
    avisoContato.hidden=true;limparSugestoesRegistro();salvarFluxo();pintar();
    window.focarCampoAnotar(ruaInput);
  },"v2-icone-livre v2-corrigir-rua");
  corrigirRuaAtual.hidden=true;
  const opcoesRua=el("div","v2-linha-acoes");opcoesRua.setAttribute("aria-label","Sugestões de rua");opcoesRua.hidden=true;
  const label=el("label","","Rua");label.htmlFor=ruaInput.id;rota.append(ruaInput,pin,corrigirRuaAtual);
  const sugestoesRegistro=el("div","v2-editor-sugestoes");sugestoesRegistro.id="v2-ruas-digitadas";sugestoesRegistro.hidden=true;
  confirmarRua.id="v2-confirmar-rua";ruaCampo.append(label,rota,sugestoesRegistro,opcoesRua,confirmarRua);
  entrada.append(terrBloco,rows,ruaCampo);resultados.prepend(numInput);
  linhaAcoes.append(btnNova,btnVolta);acoes.append(linhaAcoes,btnEnviar);
  coleta.append(instrucao,atualRua,papel,resultados,autoArea,extra,avisoContato);raiz.append(topoRascunho,envioStatus,entrada,coleta,voltas,acoes,status);
  api.situacaoEnvios=()=>{
    const fila=eu?lerFila().filter(minha):[], pendentes=fila.filter(v=>!v.erro&&!v.duvida).length, conferir=fila.length-pendentes;
    envioStatus.hidden=!fila.length;
    envioStatus.textContent=[pendentes?pendentes+(pendentes===1?" visita guardada, falta enviar":" visitas guardadas, falta enviar"):"",conferir?conferir+(conferir===1?" visita precisa de conferência":" visitas precisam de conferência"):""].filter(Boolean).join(" · ");
  };
  api.layout=ativa=>{simples.hidden=!usarRegistroV2()||ativa;acoesRascunho.hidden=!ativa||!acoesRascunho.childElementCount;if(!ativa&&acoesRascunho.contains(menuV2?.grupo))fecharMenu();};
  const limparSugestoesRegistro=ligarSugestoesEditor(ruaInput,sugestoesRegistro,{
    ativo:()=>!raiz.hidden&&!ruaFixa,
    escolher:()=>confirmarRua.click()
  });
  ruaInput.addEventListener("input",()=>{
    ++gpsVez;opcoesRua.replaceChildren();opcoesRua.hidden=true;status.textContent="";salvarFluxo();
  });
  ruaInput.addEventListener("keydown",e=>{if(e.key==="Enter"){e.preventDefault();if(!confirmarRua.hidden)confirmarRua.click();}});
  // Uma consulta por vez, sem compartilhar os elementos do formulário antigo.
  numInput.addEventListener("input",()=>{
    clearTimeout(tempoAviso);const vez=++consultaVez;
    avisoContato.hidden=true;salvarFluxo();sincronizarAuto();
    const numero=numInput.value.trim(), endereco=ruaFixa, c=contexto();
    if(!numero||!endereco||!navigator.onLine)return;
    tempoAviso=setTimeout(async()=>{
      const r=await chamar("POST","/api/ultima",{endereco,numero});
      if(vez!==consultaVez||c!==contexto()||numInput.value.trim()!==numero||ruaFixa!==endereco)return;
      const d=r.dias_desde_contato;
      const msg=r.nao_visitar?"Pediu para não receber visitas.":r.estudo_aceito?"Já existe um estudo neste endereço.":
        r.acompanhado?"Já existe um acompanhamento neste endereço.":
        Number.isInteger(d)?(d===0?"Já houve um contato neste endereço hoje.":"Já houve um contato neste endereço há "+d+(d===1?" dia.":" dias.")):"";
      avisoContato.textContent=msg;avisoContato.hidden=!msg;
    },500);
  });
  $("#em-nome").addEventListener("change",()=>{if(!raiz.hidden)pintar();});
  api.abrir=()=>{
    if(!usarRegistroV2()||formularioV1)return;
    const novo=k!==contexto();atualizarContexto();
    if(novo){
      ++gpsVez;++consultaVez;
      avisoContato.hidden=true;opcoesRua.replaceChildren();
    }
    api.situacaoTerritorios();
  };
  api.situacaoTerritorios=()=>{
    if(raiz.hidden)return;
    if(!ruaFixa&&territorioInativo(territorio)){territorio="";mostraTerr=true;salvarFluxo();}
    if(!itens.length&&!ruaFixa&&territorio!=="auto"&&autoDisponivel()&&confereRascunho()){territorio="auto";salvarFluxo();}
    pintar();
  };
  window.addEventListener("online",()=>{if(!raiz.hidden){if(!autoSel.value)chaveAuto="";pintar();}});
  window.addEventListener("offline",()=>{if(!raiz.hidden)pintar();});
  window.addEventListener("storage",e=>{if(e.key===chaveDescartado()&&!raiz.hidden&&k===contexto())pintar();});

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
  const desenhoV2={
    lapis:'<path d="m4 16-1 5 5-1L20 8l-4-4L4 16Zm10-10 4 4"/>',
    mais:'<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    transferir:'<path d="M4 8h15m-4-4 4 4-4 4M20 16H5m4-4-4 4 4 4"/>',
    pessoa:'<circle cx="9" cy="7" r="3"/><path d="M3 20v-2a6 6 0 0 1 12 0v2m4-12v6m-3-3h6"/>',
    unir:'<path d="M4 5v3a4 4 0 0 0 4 4h12m-4-4 4 4-4 4M4 19v-3a4 4 0 0 1 4-4"/>',
    arquivar:'<path d="M4 8h16v12H4zM3 4h18v4H3zM10 12h4"/>',
    lixeira:'<path d="M3 6h18M8 6V4h8v2m3 0-1 14H6L5 6m5 4v6m4-6v6"/>',
    calendario:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18m-12 4h2m2 0h2"/>'
  };
  function desenho(tipo,n=20){
    return '<svg width="'+n+'" height="'+n+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+desenhoV2[tipo]+'</svg>';
  }
  function iconeLivre(tipo,rotulo,acao){
    const b=botao("","v2-icone-livre",acao);b.innerHTML=desenho(tipo);b.title=rotulo;b.setAttribute("aria-label",rotulo);return b;
  }
  let menuV2=null;
  function fecharMenu(focar=false){
    if(!menuV2)return;
    const {painel,gatilho}=menuV2;menuV2=null;painel.hidden=true;gatilho.setAttribute("aria-expanded","false");
    if(focar)gatilho.focus({preventScroll:true});
  }
  document.addEventListener("click",e=>{if(menuV2&&!menuV2.grupo.contains(e.target))fecharMenu();});
  document.addEventListener("focusin",e=>{if(menuV2&&!menuV2.grupo.contains(e.target))fecharMenu();});
  document.addEventListener("keydown",e=>{if(e.key==="Escape"&&menuV2){e.preventDefault();fecharMenu(true);}});
  function alinharMenu(){
    if(!menuV2)return;
    const {painel,gatilho}=menuV2;
    const v=window.visualViewport, x=v?.offsetLeft||0,y=v?.offsetTop||0, margem=8;
    const direita=x+(v?.width||document.documentElement.clientWidth)-margem;
    const limite=Math.min(y+(v?.height||innerHeight),$("#tabs").getBoundingClientRect().top||innerHeight)-margem;
    const a=gatilho.getBoundingClientRect();
    if(!gatilho.isConnected||a.bottom<=y||a.top>=limite){fecharMenu();return;}
    const embaixo=Math.max(0,limite-a.bottom-margem), encima=Math.max(0,a.top-y-2*margem);
    const sobe=embaixo<Math.min(painel.scrollHeight,166)&&encima>embaixo;
    painel.style.maxWidth=Math.max(0,direita-x-margem)+"px";
    painel.style.maxHeight=Math.max(0,sobe?encima:embaixo)+"px";
    const r=painel.getBoundingClientRect();
    painel.style.left=Math.max(x+margem,Math.min(a.right-r.width,direita-r.width))+"px";
    painel.style.top=Math.max(y+margem,Math.min(sobe?a.top-r.height-4:a.bottom+4,limite-r.height))+"px";
    painel.style.right="auto";
  }
  let frameMenu=0;
  document.addEventListener("scroll",e=>{
    if(!menuV2||menuV2.painel.contains(e.target)||frameMenu)return;
    frameMenu=requestAnimationFrame(()=>{frameMenu=0;alinharMenu();});
  },true);
  window.addEventListener("resize",()=>fecharMenu());
  function menuVisual(opcoes,rotulo="Mais ações deste endereço"){
    const grupo=el("div","v2-menu-card"),painel=el("div","v2-popup-card");painel.hidden=true;
    const gatilho=iconeLivre("mais",rotulo,()=>{
      if(menuV2?.painel===painel)return fecharMenu(true);
      fecharMenu();painel.hidden=false;gatilho.setAttribute("aria-expanded","true");
      menuV2={grupo,painel,gatilho};
      alinharMenu();
    });
    gatilho.setAttribute("aria-expanded","false");
    for(const [titulo,tipo,acao,perigo] of opcoes){
      const b=botao("",perigo?"perigo":"",()=>{fecharMenu(true);acao();});
      b.innerHTML=desenho(tipo,16);b.append(el("span","",titulo));painel.append(b);
    }
    grupo.append(gatilho,painel);return grupo;
  }
  function seloFicha(f) {
    return f.estado==="nao_visitar"?["nao_visitar","Não visitar"]:f.aceito_dia?["eb","Estudo"]:f.estado==="encerrado"?["sem_interesse","Encerrado"]:["re","Revisita"];
  }
  function statusDoCard(v) {
    if(v.nao_visitar||v.resultado==="nao_visitar")return ["nao_visitar","Não visitar"];
    if(v.fichaEstado)return v.fichaEstado;
    if(v.estudo_aceito)return ["eb","Estudo"];
    const r=v.ultima_compartilhada?.resultado||v.resultado||(v.falou?"conversa":"nc");
    return [r,r==="eb"?"Estudo":r==="sem_interesse"?"Sem interesse":rotulos[r]];
  }
  api.resultadoFiltro=v=>{
    const fs=vinculos(v), f=fs.find(x=>x.aceito_dia)||fs.find(ativas)||fs[0];
    return f&&!v.nao_visitar&&v.resultado!=="nao_visitar"?seloFicha(f)[0]:statusDoCard(v)[0];
  };
  let agendaIndexada=null, indiceFichas=new Map();
  function vinculos(v) {
    if(!agenda||!v.fichas?.length)return [];
    if(agenda!==agendaIndexada){
      agendaIndexada=agenda;indiceFichas=new Map([...agenda.compartilhadas,...agenda.minhas].map(f=>[f.id,f]));
    }
    return v.fichas.map(id=>indiceFichas.get(id)).filter(Boolean);
  }
  function ligarSugestoesEditor(inp,lista,ops={}) {
    let espera,vez=0;
    const limpar=()=>{++vez;clearTimeout(espera);lista.replaceChildren();lista.hidden=true;inp.setAttribute("aria-expanded","false");};
    inp.setAttribute("aria-controls",lista.id);inp.setAttribute("aria-expanded","false");inp.autocomplete="off";
    inp.addEventListener("input",()=>{
      limpar();
      const q=inp.value.trim(), seq=vez;
      if(q.length<3||!navigator.onLine)return;
      espera=setTimeout(async()=>{
        const ruas=await ruasDoMaps(q);
        const ativo=ops.ativo?.()??inp.closest("dialog")?.open;
        if(vez!==seq||!inp.isConnected||!ativo||q!==inp.value.trim())return;
        lista.replaceChildren(...ruas.map(nome=>botao(nome,"v2-sugestao",()=>{
          inp.value=nome;limpar();inp.dispatchEvent(new Event("change",{bubbles:true}));
          if(ops.escolher){ops.escolher();return;}
          inp.closest("#ficha-corpo")?.querySelector("#ed-numero,#v2-edit-numInput")?.focus({preventScroll:true});
        })));
        lista.hidden=!ruas.length;inp.setAttribute("aria-expanded",String(!!ruas.length));
      },250);
    });
    inp.addEventListener("keydown",ev=>{if(ev.key==="Escape"&&!lista.hidden){ev.stopPropagation();ev.preventDefault();limpar();}});
    return limpar;
  }
  async function sugerirCorrecaoTurno(t,terr){
    if(!["master","dirigente"].includes(eu?.tipo)||!t.id||!terr)return;
    const url="/api/visitas/"+t.id+"/territorio-turno",r=await chamar("GET",url);
    if(!r.ok||!r.disponivel||(!r.quantidade&&!r.conflitos)||String(r.territorio)!==String(terr))return;
    // The edited address is already saved. Never apply a whole turn from a single confirmation.
    if(!r.quantidade||!Array.isArray(r.aptos))return;
    const dia=String(r.data).split("-").reverse().join("/"),turno=r.turno==="manha"?"manhã":"tarde";
    await new Promise(resolve=>{
      const dlg=$("#ficha");let ocupado=false;
      dialogo("Conferir outros endereços",(c,fechar)=>{
        c.append(el("p","nc-nota","O endereço escolhido já foi corrigido. "+r.nome+" · "+dia+" · "+turno+"."));
        c.append(el("p","","Marca somente os endereços que confirmas pertencerem ao território "+terr+". Os demais ficam como estão."));
        const lista=el("div","v2-turno-selecao"),selecionados=new Set(),msg=el("p","msg");
        const nao=botao("Somente este endereço","ghost",()=>{if(!ocupado)fechar();});
        const sim=botao("Corrigir selecionados (0)","send",async()=>{
          if(ocupado||!selecionados.size)return;ocupado=true;sim.disabled=nao.disabled=true;msg.textContent="";
          try{
            const x=await chamar("PUT",url,{revisao:r.revisao,confirmar:true,ids:[...selecionados]});
            if(!x.ok){msg.textContent=x.erro||"Não foi possível corrigir os selecionados.";return;}
            aviso(x.corrigidos+" registros corrigidos; "+x.memorias+" endereços guardados.");fechar();
          }finally{ocupado=false;sim.disabled=!selecionados.size;nao.disabled=false;}
        });
        sim.disabled=true;
        for(const a of r.aptos){
          const l=el("label","v2-turno-row"),ck=el("input");ck.type="checkbox";ck.checked=false;
          l.append(ck,el("span","",a.endereco+", "+a.numero+" · "+a.hora));ck.onchange=()=>{
            if(ck.checked)selecionados.add(a.id);else selecionados.delete(a.id);
            sim.disabled=!selecionados.size;sim.textContent="Corrigir selecionados ("+selecionados.size+")";
          };lista.append(l);
        }
        const conflitos=(r.detalhes_conflitos||[]).filter(x=>!String(x.motivo).startsWith("Território já informado"));
        c.append(lista);
        if(r.conflitos)c.append(el("p","nc-nota",r.conflitos+" outros registros foram preservados. Endereços com território informado não serão alterados."));
        if(conflitos.length)c.append(el("p","nc-nota",conflitos.slice(0,5).map(x=>x.endereco+", "+x.numero+" ("+x.motivo+")").join("; ")));
        const acoes=el("div","v2-editar-rodape");acoes.append(nao,sim);c.append(msg,acoes);
      });
      dlg.addEventListener("close",()=>resolve(),{once:true});
    });
  }
  api.editarTentativa=(t, enderecoCard=false,card=null)=>{
    const posicao=capturarRegistroEditado(card);
    const atualizarSemPular=()=>atualizarRegistroEditado(posicao);
    const tituloEdicao=enderecoCard?"Editar endereço":"Editar tentativa";
    const dlg=$("#ficha"), c=$("#ficha-corpo");
    const topo=el("div","v2-editar-topo"), titulo=el("h3","",tituloEdicao);titulo.id="ficha-t";
    const conteudo=el("div","v2-editar-corpo"), rodape=el("div","v2-editar-rodape");
    const fechar=botaoFecharModal(dlg,()=>reseta());fechar.setAttribute("autofocus","");
    const rua=campoV("ed-rua","text",t.endereco||"",160), numero=campoV("ed-numero","text",t.numero||"",60);
    numero.id="ed-numero"; rua.placeholder="Buscar rua";rua.autocomplete="off";
    const comp=campoV("ed-comp","text",t.complemento||"",60), bloco=campoV("ed-bloco","text",t.bloco||"",30), apto=campoV("ed-apto","text",t.apto||"",30);
    const obs=campoV("ed-obs","textarea",t.obs||"",1000);
    const original=t.resultado||(t.falou?"conversa":"nc");
    const res=escolha("v2-ed-res",Object.keys(rotulos).filter(x=>Object.hasOwn(RESULTADOS,x)).concat(Object.hasOwn(rotulos,original)?[]:[original]).map(x=>[x,rotulos[x]||RESULTADOS[x]||x]));
    res.value=original;
    const sugestoes=el("div","v2-editor-sugestoes");sugestoes.id="v2-editor-ruas";sugestoes.hidden=true;
    const cancelaBusca=enderecoCard?ligarSugestoesEditor(rua,sugestoes):()=>{};
    const extra=el("div","fields");extra.append(campo("Torre/Bloco",bloco),campo("Apartamento/Unidade",apto),campo("Complemento",comp));
    const unidade=secao("Complemento e unidade",extra);
    const msg=el("p","msg");msg.setAttribute("role","alert");
    let confirmar=false, enviando=false, novoTerritorio=null;
    const reseta=()=>{if(!enviando&&dlg.open)dlg.close();};
    const textoSalvar=enderecoCard?"Salvar endereço":"Salvar correção";
    const salvar=botao(textoSalvar,"send",async()=>{
      if(enviando)return;
      if(enderecoCard&&(!rua.value.trim()||!numero.value.trim())){msg.textContent="Confira a rua e o número.";return;}
      const corpo={data:t.data,hora:t.hora||"",territorio:t.territorio||"",endereco:rua.value.trim(),numero:numero.value.trim().replace(/^s\/?n$/i,"S/N"),
        bloco:bloco.value.trim(),apto:apto.value.trim(),complemento:comp.value.trim(),resultado:res.value,obs:obs.value.trim(),numero_livre:true,confirmar};
      let rota="/api/visitas/"+t.id;
      let dados={...corpo,obs_anterior:t.obs||"",resultado_anterior:original,so_tentativa:true};
      if(enderecoCard){
        rota="/api/cards/endereco";
        const campos=["endereco","numero","complemento","bloco","apto"];
        dados={chave:t.chave,referencia:t.id,anterior:Object.fromEntries(campos.map(k=>[k,t[k]||""])),
          ...Object.fromEntries(campos.map(k=>[k,corpo[k]]))};
        if(["master","dirigente","publicador"].includes(eu?.tipo)&&novoTerritorio!==null){
          dados.territorio=novoTerritorio;dados.anterior.territorio=t.territorio||"";
        }
      }
      enviando=true;salvar.disabled=fechar.disabled=true;
      const r=await chamar("PUT",rota,dados);
      enviando=false;salvar.disabled=fechar.disabled=false;
      if(!enderecoCard&&r.status===409&&r.recarregar){msg.textContent=r.erro;salvar.disabled=true;recarregar();return;}
      if(!enderecoCard&&r.status===409){confirmar=true;msg.textContent=r.erro;salvar.textContent="Confirmar correção";return;}
      if(!r.ok){msg.textContent=r.rede?"Sem conexão. Tenta de novo quando voltar.":r.erro;return;}
      reseta();aviso(enderecoCard?"Endereço corrigido.":"Tentativa corrigida.");if(enderecoCard&&novoTerritorio!==null)await sugerirCorrecaoTurno(t,novoTerritorio);atualizarSemPular();
    });
    const resetConfirm=()=>{confirmar=false;msg.textContent="";salvar.textContent=textoSalvar;};
    conteudo.addEventListener("input",resetConfirm);conteudo.addEventListener("change",resetConfirm);
    // No iOS, perder o foco no pressionar fecha o teclado e pode cancelar o clique.
    for(const acao of [fechar,salvar])acao.addEventListener("pointerdown",e=>{
      if(document.activeElement?.matches("#ficha .v2-editar-corpo input,#ficha .v2-editar-corpo textarea"))e.preventDefault();
    });
    topo.append(titulo,fechar);
    // O seletor nativo do iPhone podia escapar do modal. As poucas opções ficam no fluxo interno.
    const resultado=el("div","field"), rot=el("span","v2-campo-rotulo","Resultado"), op=el("details","v2-editor-resultados");
    const sum=el("summary","",res.selectedOptions[0]?.textContent||"Escolher"), lista=el("div","v2-editor-sugestoes");
    const atualizaSelecao=()=>{
      corResultado(sum,res.value);
      sum.setAttribute("aria-label","Resultado: "+sum.textContent);
      for(const b of lista.querySelectorAll("button"))b.setAttribute("aria-pressed",String(b.value===res.value));
    };
    for(const item of res.options){
      const b=botao(item.textContent,"v2-sugestao",()=>{
        res.value=item.value;sum.textContent=item.textContent;atualizaSelecao();
        op.open=false;resetConfirm();sum.focus({preventScroll:true});
      });
      b.value=item.value;lista.append(corResultado(b,item.value));
    }
    atualizaSelecao();
    op.append(sum,lista);resultado.append(rot,op);
    if(enderecoCard){
      if(["master","dirigente","publicador"].includes(eu?.tipo)){
        const terrCampo=el("div","field"), rotulo=el("span","v2-campo-rotulo","Território");
        const opcoes=el("div","v2-editor-territorios");opcoes.id="v2-ed-territorios";opcoes.hidden=true;
        opcoes.setAttribute("role","group");opcoes.setAttribute("aria-label","Selecionar território");
        const escolher=botao(t.territorio?"Território "+t.territorio:"Selecionar território","v2-editor-terr-abrir",()=>{
          opcoes.hidden=!opcoes.hidden;escolher.setAttribute("aria-expanded",String(!opcoes.hidden));
        });
        escolher.setAttribute("aria-controls",opcoes.id);escolher.setAttribute("aria-expanded","false");
        for(const n of TERRITORIOS){
          const b=botao(n,"",()=>{
            if(territorioInativo(n))return;
            novoTerritorio=n;escolher.textContent="Território "+n;
            for(const x of opcoes.children)x.setAttribute("aria-pressed",String(x.dataset.terr===n));
            opcoes.hidden=true;escolher.setAttribute("aria-expanded","false");resetConfirm();escolher.focus({preventScroll:true});
          });
          b.dataset.terr=n;decorarTerritorio(b);b.setAttribute("aria-label","Território "+n);
          b.setAttribute("aria-pressed",String(n===String(t.territorio||"")));
          opcoes.append(b);
        }
        const verMapa=botaoMapaTerr(()=>rua.value,()=>numero.value,(n,confirmado)=>{
          novoTerritorio=n;escolher.textContent="Território "+n+(confirmado?" · confirmado":"");opcoes.hidden=true;
          for(const x of opcoes.children)x.setAttribute("aria-pressed",String(x.dataset.terr===n));
          resetConfirm();if(confirmado)msg.textContent="Confirmação guardada. Salve o endereço para atualizar o registro.";
        },txt=>{msg.textContent=txt;});
        const linhaTerr=el("div","v2-rota-territorio");linhaTerr.append(escolher,verMapa);
        terrCampo.append(rotulo,linhaTerr,opcoes);conteudo.append(terrCampo);
      }
      conteudo.append(campo("Rua",rua),sugestoes,campo("Número",numero),unidade);
    }
    else {
      conteudo.append(el("p","v2-compact",lugar(t)),resultado,campo("Observações",obs));
      if(t.pode_corrigir){
        const seletor=el("select"),msgTerr=el("p","msg");seletor.id="v2-ed-tentativa-territorio";
        seletor.append(new Option("A confirmar",""),...TERRITORIOS.filter(n=>!territorioInativo(n)).map(n=>new Option("Território "+n,n)));
        seletor.value=t.territorio||"";
        const aplicar=botao("Salvar território","ghost",async()=>{
          if(!seletor.value||enviando)return;
          enviando=true;aplicar.disabled=salvar.disabled=fechar.disabled=true;
          const r=await chamar("PUT","/api/visitas/"+t.id+"/territorio",{territorio:seletor.value,anterior:t.territorio||""});
          enviando=false;aplicar.disabled=salvar.disabled=fechar.disabled=false;
          if(!r.ok){msgTerr.textContent=r.erro||"Não foi possível corrigir.";return;}
          reseta();aviso(r.confirmado?"Território corrigido e guardado para a próxima visita.":"Território corrigido.");await sugerirCorrecaoTurno(t,seletor.value);atualizarSemPular();
        });
        const verMapa=botaoMapaTerr(()=>t.endereco,()=>t.numero,(n,confirmado)=>{
          seletor.value=n;msgTerr.textContent=confirmado?"Confirmação guardada. Salve para corrigir esta tentativa.":"Território selecionado. Salve para corrigir.";
        },txt=>{msgTerr.textContent=txt;});
        const linhaTerr=el("div","v2-rota-territorio");linhaTerr.append(campo("Território",seletor),verMapa);
        const conjunto=el("div","fields");conjunto.append(linhaTerr,aplicar,msgTerr);
        conteudo.append(secao("Corrigir território",conjunto));
      }
    }
    if(!enderecoCard&&eu?.tipo==="master"&&typeof t.credito==="string"){
      const parte=el("div","fields"), atualizar=el("p","msg");
      atualizar.setAttribute("role","status");
      const atual=(t.nomes||[]).filter(Boolean).join(", ")||"Não informado";
      const pessoa=escolha("v2-ed-publicador",[["","Escolher publicador"]]);
      const aplicar=botao("Salvar publicador","ghost",async()=>{
        if(!pessoa.value||enviando)return;
        enviando=true;aplicar.disabled=salvar.disabled=fechar.disabled=true;
        const r=await chamar("PUT","/api/visitas/"+t.id+"/publicador",{publicador:pessoa.value,anterior:t.credito,cong:eu.congregacao.id});
        enviando=false;aplicar.disabled=salvar.disabled=fechar.disabled=false;
        if(!r.ok){atualizar.textContent=r.rede?"Sem conexão. Tente novamente.":r.erro;return;}
        reseta();aviso("Publicador corrigido.");atualizarSemPular();
      });
      parte.append(el("p","v2-compact","Atual: "+atual),campo("Quem fez a visita?",pessoa),atualizar,aplicar);
      const credito=secao("Corrigir publicador",parte);
      conteudo.append(credito);
      void carregarEquipe().then(()=>{
        if(!pessoa.isConnected)return;
        pessoa.append(...opcoesPublicadorPapel(true).map(([id,nome])=>new Option(nome,id)));
      });
    }
    rodape.append(msg,salvar);c.oninput=null;c.replaceChildren(topo,conteudo,rodape);
    dlg.classList.add("v2-editar");
    const naoFechar=e=>{if(enviando)e.preventDefault();};
    dlg.addEventListener("cancel",naoFechar);
    dlg.addEventListener("close",()=>{cancelaBusca();dlg.classList.remove("v2-editar");dlg.removeEventListener("cancel",naoFechar);},{once:true});
    if(!dlg.open)dlg.showModal();fechar.focus({preventScroll:true});
  };
  function dataCard(data,hora,territorio){
    const longo=br(data,hora), texto=el("span","v2-compact v2-data-card");
    const sufixo=territorio?" · Terr. "+territorio:territorio===undefined||territorio===null?"":" · Território a confirmar";
    texto.append(el("span","v2-data-longa",longo+sufixo),
      el("span","v2-data-curta",longo.replace(/(\d{2}\/\d{2})\/\d{4}/,"$1").replace(" - "," · ")+sufixo));
    texto.title=longo+sufixo;
    return texto;
  }
  function acrescentarCompromisso(c,f) {
    if(f.aceito_dia||f.estado!=="ativo"||(!ativas(f)&&!f.dia))return;
    const rotulo="Próxima visita: "+(f.dia?br(f.dia,f.hora):"a combinar");
    if(f.dono&&ativas(f)){
      const b=botao("","v2-compromisso",()=>abrirRemarcacao(f));b.innerHTML=desenho("calendario",18);b.append(el("span","",rotulo));c.append(b);
    }else c.append(el("p","v2-compact",rotulo));
  }
  function nomeContato(c,f) {
    if(!f?.contato&&!f?.telefone)return;
    const linha=el("p","v2-compact v2-contato",f.contato||"");
    if(f.telefone){
      const t=f.telefone.replace(/\D/g,""), a=el("a","",f.telefone);
      if(t.length>=10){a.href="https://wa.me/"+(t.length<=11?"55":"")+t;a.target="_blank";a.rel="noopener noreferrer";}
      linha.append(document.createTextNode(f.contato?" · ":""),a);
    }
    c.append(linha);
  }
  function mostrarMoradorLideranca(c,m){
    if(!m)return;
    if(m.ambiguo){c.append(el("p","v2-compact v2-contato","Mais de uma ficha vinculada a este endereço."));return;}
    if(m.indisponivel){c.append(el("p","v2-compact v2-contato","Ficha do morador indisponível."));return;}
    const linha=el("p","v2-compact v2-contato","Morador: "+(m.contato||"Não informado"));
    const tel=el("p","v2-compact v2-contato","WhatsApp: ");
    if(m.telefone){
      const digitos=m.telefone.replace(/\D/g,""),a=el("a","",m.telefone);
      if(digitos.length>=10){a.href="https://wa.me/"+(digitos.length<=11?"55":"")+digitos;a.target="_blank";a.rel="noopener noreferrer";}
      tel.append(a);
    }else tel.append("Não informado");
    c.append(linha,tel);
  }
  function avisoTransferencia(c,f){
    if(!f.dono)return;
    if(f.pendente_para){
      const a=el("p","v2-transferencia-pendente","Transferência aguardando aceite de "+f.pendente_para);
      a.setAttribute("role","status");c.append(a);return;
    }
    if(!f.recusada_por)return;
    const a=el("div","v2-transferencia-recusada");
    a.setAttribute("role","status");
    a.append(el("strong","","Transferência recusada"),
             el("span","",f.recusada_por+" recusou. O acompanhamento continua contigo."));
    c.append(a);
  }
  function acoesAcompanhamento(c,f){
    if(!f.dono||(!ativas(f)&&!f.aceito_dia))return;
    const a=el("div","v2-acoes-acomp");
    if(ativas(f))a.append(botao("Registrar retorno","v2-primario v2-retorno",()=>abrirRetornoCampanha(f)));
    a.append(botao("Transferir","v2-botao",()=>transferir(f)));
    c.append(a);
  }
  function tentarNcPessoal(v){
    const ctx=contexto(), token=novaChave();
    dialogo("Nova tentativa",(c,fechar)=>{
      c.append(el("strong","",lugar(v)),el("p","v2-compact","A tentativa anterior permanece no histórico."));
      let resultado="";
      const res=el("div","retorno-opcoes v2-nc-pessoal-opcoes");
      res.id="v2-nc-pessoal-resultado";res.setAttribute("role","group");res.setAttribute("aria-label","Resultado");
      const botoes=Object.entries(rotulos).map(([valor,rotulo])=>{
        const b=corResultado(botao(rotulo,"v2-botao",()=>{
          resultado=valor;botoes.forEach(x=>x.setAttribute("aria-pressed",String(x===b)));troca();
        }),valor);
        b.setAttribute("aria-pressed","false");return b;
      });
      res.append(...botoes);
      const obs=campoV("nc-pessoal-obs","textarea","",1000);
      const nome=campoV("nc-pessoal-nome","text","",80),tel=campoV("nc-pessoal-tel","tel","",20),cons=campoV("nc-pessoal-consentiu","checkbox");
      const contatos=el("div","fields"),consLinha=el("label","");consLinha.append(cons," A pessoa concordou em guardar o contato.");
      contatos.append(campo("Nome (opcional)",nome),campo("WhatsApp (opcional)",tel),consLinha);contatos.hidden=true;
      const msg=el("p","msg");msg.setAttribute("role","status");
      let enviando=false,corpo=null;
      const dlg=$("#ficha"),x=c.querySelector("button.modal-fechar-x");
      const troca=()=>{contatos.hidden=!["re","eb"].includes(resultado);if(contatos.hidden){nome.value=tel.value="";cons.checked=false;}msg.textContent="";};

      const salvar=botao("Registrar tentativa","send",async()=>{
        if(enviando||ctx!==contexto())return;
        if(!corpo){
          if(!resultado){msg.textContent="Escolha o resultado da tentativa.";return;}
          if(!contatos.hidden&&(nome.value.trim()||tel.value.trim())&&!cons.checked){msg.textContent="Confirme a autorização para guardar o contato.";return;}
          if(!contatos.hidden&&!/^[0-9 ()+-]{0,20}$/.test(tel.value.trim())){msg.textContent="Confira o WhatsApp.";return;}
          corpo={chave:token,usuario:eu.id,cong:eu.congregacao.id,aparelho,continua:v.id,tentar_nc_pessoal:true,numero_livre:true,
            endereco:v.endereco,numero:v.numero,bloco:v.bloco||"",apto:v.apto||"",complemento:v.complemento||"",
            ...(v.territorio?{territorio:v.territorio}:{}),data:hoje(),hora:agora(),resultado:resultado,obs:obs.value.trim(),
            contato:nome.value.trim(),contato_tel:tel.value.trim(),consentiu:cons.checked,estudo_aceito:resultado==="eb"};
        }
        enviando=true;salvar.disabled=true;if(x)x.disabled=true;
        for(const i of [...botoes,obs,nome,tel,cons])i.disabled=true;
        const r=await chamar("POST","/api/visitas",corpo);
        enviando=false;salvar.disabled=false;if(x)x.disabled=false;
        if(!c.isConnected||ctx!==contexto())return;
        if(!r.ok){
          msg.textContent=r.rede?"Sem conexão ou resposta. Toque em registrar novamente para conferir o mesmo envio.":r.erro||"Não foi possível registrar.";
          if(r.status===409){salvar.disabled=true;recarregar();}
          else if(!r.rede){corpo=null;for(const i of [...botoes,obs,nome,tel,cons])i.disabled=false;}
          return;
        }
        fechar();aviso("Nova tentativa registrada.");recarregar();
      });
      const impedir=e=>{if(enviando)e.preventDefault();};
      dlg.addEventListener("cancel",impedir);dlg.addEventListener("close",()=>dlg.removeEventListener("cancel",impedir),{once:true});
      c.append(el("strong","v2-campo-rotulo","Resultado"),res,contatos,campo("Observações (opcional)",obs),msg,salvar);
    });
  }
  api.cartao=(v,meus)=>{
    const c=el("article","v2-bloco v2-card-registro"),cab=el("div","v2-card-head"),icons=el("div","v2-grupo-icones");
    c.dataset.registroChave=String(v.chave||v.id);
    const fs=meus?vinculos(v):[];
    const f=fs.find(x=>x.aceito_dia)||fs.find(ativas)||fs[0];
    const extraAcoes=[];
    if(v.pode_excluir)extraAcoes.push(["Unir endereços","unir",()=>unirCard(v)]);
    if(f&&(f.dono||eu.tipo==="master")&&f.estado!=="nao_visitar")extraAcoes.push(["Arquivar acompanhamento","arquivar",()=>confirmarLixeiraAgenda(f),true]);
    if(v.pode_excluir&&!v.nao_visitar)extraAcoes.push(["Excluir card","lixeira",()=>excluirCard(v),true]);
    if(!v.nao_visitar&&v.resultado!=="nao_visitar"&&v.endereco&&v.numero&&window.AnotarMaps)icons.append(window.AnotarMaps.link(v.endereco,v.numero,/sarandi/i.test(eu?.congregacao?.nome||"")?window.AnotarMaps.cidadeSarandi:""));
    if(v.pode_editar_endereco)icons.append(iconeLivre("lapis","Editar endereço",()=>api.editarTentativa(v,true,c)));
    if(f?.dono&&(ativas(f)||f.aceito_dia))icons.append(iconeLivre("pessoa","Acompanhar",()=>acompanharFicha(f)));
    if(extraAcoes.length)icons.append(menuVisual(extraAcoes));
    cab.append(el("strong","",v.endereco+", "+v.numero),icons);
    const situacao=el("div","v2-situacao");
    const data=v.data?dataCard(v.data,v.hora,v.tentativas.at(-1)?.territorio??v.territorio):null;
    if(f) {
      const meta=el("div","v2-responsavel-meta");
      meta.append(el("p","v2-compact","Responsável: "+(f.responsavel||eu.nome||"Não informado")),
        el("span",f.dono?"v2-vinculo-ficha propria":"v2-vinculo-ficha compartilhada",f.dono?"Minha ficha":"Acompanhando"));
      situacao.append(meta);
    }
    else situacao.append(data||el("span",""));
    const resultado=f&&!v.nao_visitar&&v.resultado!=="nao_visitar"?seloFicha(f):statusDoCard(v);
    situacao.append(seloRegistro(...resultado));c.append(cab,situacao);
    if(f&&data)c.append(data);
    if(v.unidade)c.append(el("p","v2-compact",v.unidade));
    const ultimoAutor=v.ultima_compartilhada?.nomes||v.tentativas.at(-1)?.nomes||v.nomes;
    if(ultimoAutor?.length&&(!f||ultimoAutor.join(", ")!==f.responsavel)){
      const u=v.ultima_compartilhada;
      c.append(el("p","v2-compact","Última tentativa: "+ultimoAutor.join(", ")+(u?" · "+br(u.data,u.hora):"")));
    }
    if(v.tentativas.some(t=>t.registro_rapido))c.append(el("p","v2-compact","Registro rápido"));
    if(!meus&&["master","admin","dirigente"].includes(eu?.tipo))mostrarMoradorLideranca(c,v.morador);
    if(f){
      if(f.transferido_por)c.append(el("p","v2-compact","Recebido de: "+f.transferido_por));
      if(f.registrado_por)c.append(el("p","v2-compact","Primeira anotação: "+f.registrado_por));
      if(f.observacao_transferencia)c.append(el("p","v2-compact","Observação da transferência: "+f.observacao_transferencia));
      avisoTransferencia(c,f);nomeContato(c,f);acrescentarCompromisso(c,f);
      acoesAcompanhamento(c,f);
    }
    if(meus&&v.pode_tentar_nc_pessoal&&!f){
      const a=el("div","v2-acoes-acomp");
      a.append(botao("Tentar novamente","v2-botao v2-tentar-nc",()=>tentarNcPessoal(v)));
      c.append(a);
    }
    const historico=[...v.tentativas,...(v.tentativas_compartilhadas||[])];
    c.append(linhaDoTempo(historico,fs,v.chave,t=>{
      const li=el("li"), row=el("div","v2-evento");
      row.append(dataCard(t.data,t.hora,t.territorio),seloRegistro(...seloDaTentativa(t)));
      const acoesTentativa=el("div","v2-grupo-icones");
      if(t.pode_corrigir)acoesTentativa.append(iconeLivre("lapis","Editar tentativa",()=>api.editarTentativa(t,false,c)));
      if(t.pode_excluir&&!v.nao_visitar)acoesTentativa.append(iconeLivre("lixeira","Excluir esta tentativa",()=>excluirTentativa(t)));
      if(acoesTentativa.childElementCount)row.append(acoesTentativa);
      li.append(row);
      const autores=(t.nomes||[]).filter(Boolean);
      if(autores.length)li.append(el("p","v2-compact","Publicador: "+autores.join(", ")));
      else if(eu?.tipo!=="publicador")li.append(el("p","v2-compact","Publicador não informado"));
      if(t.digitado_por)li.append(el("p","v2-compact","Digitado por "+t.digitado_por));
      if(!t.compartilhada&&(t.unidade!==v.unidade||t.endereco!==v.endereco||t.numero!==v.numero))li.append(el("p","v2-compact","Anotado como: "+t.endereco+", "+t.numero+(t.unidade?" · "+t.unidade:"")));
      if(t.obs)li.append(el("p","v2-compact",t.obs));
      for(const x of t.correcoes||[])li.append(el("p","v2-compact","Correção de "+x.autor+": "+x.texto));
      return li;
    }));
    return c;
  };
  function seloDaTentativa(t){
    const r=t.resultado||(t.falou?"conversa":"nc");
    if(r==="nao_visitar"||t.retorno_opcao==="nao_visitar")return ["nao_visitar","Não visitar"];
    if(t.retorno_opcao==="remarcar"||t.retorno_opcao==="combinar")return ["re","Remarcar"];
    if(t.retorno_opcao==="aceitou")return ["eb","Aceitou estudo"];
    return [r,r==="eb"?"Estudo":rotulos[r]||(t.falou?"Atendeu":"Não em casa")];
  }
  const dataEvento = new Intl.DateTimeFormat("sv-SE", {
    timeZone:"America/Sao_Paulo",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"
  });
  function linhaDoTempo(tentativas, fichas, chave, renderTentativa){
    const hist=el("details","v2-history"), lista=el("ol");
    const total=tentativas.length;
    hist.append(el("summary","",total?"Histórico · "+total+(total===1?" tentativa":" tentativas"):"Histórico"),lista);
    hist.open=chave!=null&&abertos.has(chave);
    const eventos=new Map(tentativas.map(t=>["v"+t.id,{data:t.data,hora:t.hora,ordem:t.id,no:()=>renderTentativa(t)}]));
    function pintar(){
      const ordenados=[...eventos.values()].sort((a,b)=>b.data.localeCompare(a.data)||b.hora.localeCompare(a.hora)||b.ordem-a.ordem);
      lista.replaceChildren(...ordenados.map(e=>e.no()));
    }
    let carregados=new Set(), pendente=false, status;
    async function montar(){
      pintar();
      const alvos=fichas.filter(f=>!carregados.has(f.id));
      if(!alvos.length||pendente)return;
      pendente=true;
      status=el("p","v2-compact","Carregando eventos…");status.setAttribute("role","status");hist.append(status);
      try{
        await Promise.all(alvos.map(async f=>{
          const a=await chamar("GET","/api/acompanhamentos/"+f.id+"?linha=1");
          if(!a.ok)return;
          carregados.add(f.id);
          for(const t of a.retornos||[]){
            const k="v"+t.id;
            if(eventos.has(k))continue;
            eventos.set(k,{data:t.data,hora:t.hora,ordem:t.id,no:()=>{
              const li=el("li"), row=el("div","v2-evento");
              row.append(dataCard(t.data,t.hora),seloRegistro(...seloDaTentativa(t)));li.append(row);
              if(t.nome)li.append(el("p","v2-compact",t.nome));
              if(t.obs)li.append(el("p","v2-compact",t.obs));
              return li;
            }});
          }
          for(const [i,h] of (a.historico||[]).entries()){
            const [data,hora]=dataEvento.format(h.quando*1000).replace(",","").split(" ");
            eventos.set("h"+f.id+":"+i,{data,hora,ordem:-i,visita:h.visita_id,no:()=>{
              const li=el("li");
              li.append(dataCard(data,hora),el("p","v2-compact",h.autor+" · "+h.texto));
              return li;
            }});
          }
        }));
        for(const [k,e] of eventos)if(e.visita&&eventos.has("v"+e.visita))eventos.delete(k);
        pintar();
      }finally{
        pendente=false;status.remove();
        if(carregados.size<fichas.length&&hist.isConnected){
          status=botao("Tentar carregar os eventos","ghost mini",()=>{status.remove();montar();});
          hist.append(status);
        }
      }
    }
    hist.ontoggle=()=>{
      if(hist.open){if(chave!=null)abertos.add(chave);if(!pendente)hist.querySelector(".ghost.mini")?.remove();montar();}
      else if(chave!=null)abertos.delete(chave);
    };
    if(hist.open)montar();
    return hist;
  }
  function dentroPeriodo(data){
    if(regPeriodo==="campanha"||!regPeriodo)return true;
    if(!data)return false;
    if(regPeriodo==="personalizado"){
      const p=regCalendario.valor();
      return !p||(data>=p.inicio&&data<=p.fim);
    }
    const hoje=hojePT();
    if(regPeriodo==="hoje")return data===hoje;
    const d=new Date(hoje+"T12:00:00Z");d.setUTCDate(d.getUTCDate()-(regPeriodo==="semana"?6:1));
    const inicio=d.toISOString().slice(0,10);
    return regPeriodo==="ontem"?data===inicio:data>=inicio&&data<=hoje;
  }
  api.completarRegistros=lista=>{
    if(!agenda)return lista;
    const fichas=Array.from(new Map([...agenda.compartilhadas,...agenda.minhas].map(f=>[f.id,f])).values());
    const resultado=lista.map(v=>({...v,fichas:[]}));
    for(const f of fichas){
      const i=lista.findIndex(v=>f.chave_registro&&f.chave_registro===v.chave);
      const j=i>=0?i:lista.findIndex(v=>(v.fichas||[]).includes(f.id));
      if(j>=0)resultado[j].fichas.push(f.id);
    }
    const ids=new Set(resultado.flatMap(v=>v.fichas));
    const porChave=new Map(resultado.map(v=>[v.chave,v]));
    for(const f of fichas){
      if(ids.has(f.id)||(!api.pendentes&&!dentroPeriodo(f.registro_data)))continue;
      const k=f.chave_registro||"ficha-"+f.id, existente=porChave.get(k);
      if(existente){existente.fichas.push(f.id);continue;}
      const selo=seloFicha(f),v={chave:k,endereco:f.endereco,numero:f.numero,unidade:f.unidade,
        data:f.registro_data||"",hora:f.registro_hora||"",territorio:f.territorio,
        fichas:[f.id],tentativas:[],nomes:[],resultado:selo[0],fichaEstado:selo};
      resultado.push(v);porChave.set(k,v);
    }
    if(api.pendentes){
      const proxima=v=>vinculos(v).filter(ativas).map(f=>(f.dia||"9999-12-31")+" "+(f.hora||"")).sort()[0]||"9999-12-31";
      return resultado.sort((a,b)=>proxima(a).localeCompare(proxima(b))||a.endereco.localeCompare(b.endereco)||a.numero.localeCompare(b.numero));
    }
    return resultado.sort((a,b)=>b.data.localeCompare(a.data)||(regOrdem.value==="antigos"?a.hora.localeCompare(b.hora):b.hora.localeCompare(a.hora)));
  };
  api.filtroPendente=v=>vinculos(v).some(ativas);
  api.totalPendentes=()=>new Set([...(agenda?.minhas||[]),...(agenda?.compartilhadas||[])].filter(ativas).map(f=>f.chave_registro||"ficha-"+f.id)).size;
  api.painel=(area)=>{
    area.replaceChildren();
    area.hidden=!agenda?.pedidos.length;
    if(area.hidden)return;
    area.append(el("h3","grupo","Pedidos de transferência"),...agenda.pedidos.map(cartaoPedido));
  };
  api.gestao=(area,itens)=>{
    const lista=itens.filter(f=>(regResp.value==="todos"||regResp.value==="id:"+f.responsavel_id)
      &&dentroPeriodo(f.registro_data)&&(!regBusca.value.trim()||buscaCasa(f,regBusca.value))
      &&(!regTerr.value||(regTerr.value==="pendente"?!f.territorio:String(f.territorio)===regTerr.value))
      &&(!regRes.value||seloFicha(f)[0]===regRes.value));
    $("#resumo").textContent=lista.length?locais(lista.length):"";
    area.classList.add("v2-cards-lista");area.replaceChildren();
    if(!lista.length){area.append(el("p","vazio","Nenhuma revisita ou estudo encontrado."));return;}
    lista.sort((a,b)=>(b.registro_data||"").localeCompare(a.registro_data||"")|| (regOrdem.value==="antigos"?(a.registro_hora||"").localeCompare(b.registro_hora||""):(b.registro_hora||"").localeCompare(a.registro_hora||"")));
    for(const f of lista){
      const a=el("article","v2-bloco v2-card-registro v2-ficha"),cab=el("div","v2-card-head"),icones=el("div","v2-grupo-icones");
      if(eu.tipo==="master")icones.append(menuVisual([["Mover ficha para a lixeira","arquivar",()=>confirmarLixeiraAgenda(f),true]],"Mais ações da transferência"));
      cab.append(el("strong","",lugar(f)),icones);
      const linha=el("div","v2-situacao");
      linha.append(el("p","v2-compact","Responsável: "+(f.responsavel||"Não informado")),seloRegistro(...seloFicha(f)));
      a.append(cab,linha);
      if(f.registro_data)a.append(dataCard(f.registro_data,f.registro_hora,f.territorio));
      if(f.proximo)a.append(el("p","v2-compact","Aguardando aceite de "+f.proximo));
      if(f.estado!=="encerrado"){
        const acoes=el("div","v2-acoes-acomp");
        acoes.append(botao(f.proximo?"Gerenciar transferência":"Indicar responsável","v2-botao",()=>fichaTransferencia(f)));
        a.append(acoes);
      }
      area.append(a);
    }
  };
  $("#v2-pendentes").addEventListener("change",e=>{
    api.pendentes=e.target.checked;
    abrirFiltrosRegistros(false);
    marcarFiltrosRegistros();
    if(regPronta)desenharRegistros();else carregarRegistros();
  });
  if(eu&&!$("#registrar").hidden)api.abrir();
})();