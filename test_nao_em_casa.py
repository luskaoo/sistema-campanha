"""Exercises the new queue with independent congregations and fictitious addresses."""
import os, tempfile, time
from pathlib import Path
from contextlib import closing
from datetime import datetime,timezone,timedelta

tmp=tempfile.TemporaryDirectory()
os.environ["DB_PATH"]=str(Path(tmp.name)/"nc.sqlite")
import app

def login(nome,tipo="publicador",cong=None):
    u=app.salvar_usuario(nome,"","senha123",tipo,cong)
    cli=app.app.test_client()
    assert cli.post("/api/entrar",json={"nome":nome,"senha":"senha123"}).status_code==200
    return cli,u["id"]

m,_=login("Master NC","master")
a,alice=login("Ana Piloto")
b,beto=login("Beto Piloto")
with closing(app.db()) as c,c:
    beta=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES('Beta','beta',0)").lastrowid
d,outra=login("Pessoa Beta",cong=beta)

def ins(u,n,res="nc",terr=1,cong=1,horas=3):
    t=datetime.now(timezone(timedelta(hours=-3)))-timedelta(hours=horas)
    with closing(app.db()) as c,c:
        return c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
          VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(t.date().isoformat(),t.strftime("%H:%M"),"Fictício","Rua Piloto",str(n),
          res,int(res!="nc"),str(terr),1,u,cong)).lastrowid
for uid,n,ter in [(alice,10,1),(alice,12,1),(beto,14,2),(beto,16,2),(alice,17,3)]:
    ins(uid,n,terr=ter)
ins(alice,18)
ins(beto,18,"conversa",horas=2)
ins(alice,20,"nao_visitar",horas=3)
ins(alice,20,"nc",horas=1)
ins(outra,999,cong=beta)

x="/api/nao-em-casa"
def post(cli,rota,**dados):
    return cli.post(x+rota,json=dados)
def gerar(users,lim=2,territorio=None):
    req=dict(usuarios=users,limite=lim,territorio=territorio,horas=4)
    p=post(m,"/gerar",**req)
    assert p.status_code==200,p.json
    return req,p.json["listas"]
def confirmar(req,p):
    return post(m,"/gerar",**req,listas={str(l["usuario"]):[{"local":a["local"],"origem":a["origem"]} for a in l["casas"]] for l in p})

assert a.get(x+"/gestao").status_code==403
assert post(m,"/gerar",usuarios=[outra],limite=2,horas=4).status_code==400
g=m.get(x+"/gestao").json
assert g["territorios"]=={"1":2,"2":2,"3":1}
assert g["total"]==5 and g["disponiveis"]==5
# Seleção unitária, múltipla e Todos; rejeição de escopo alargado na confirmação.
for filtro,esperados in [(1,{1}),([2],{2}),([3,1],{1,3}),(None,{1,2,3}),([999],set())]:
    req_terr,pre=gerar([alice,beto],10,filtro)
    casas=[c for l in pre for c in l["casas"]]
    assert {c["territorio"] for c in casas}==esperados
    assert len({c["local"] for c in casas})==len(casas)
    assert all(c["numero"]!="999" for c in casas)
for invalido in ([],[0],[1000],[True],[1,"2"],[{}],{},True):
    assert post(m,"/gerar",usuarios=[alice],limite=10,territorio=invalido,horas=4).status_code==400
req_terr,pre=gerar([alice,beto],10,[1,3])
_,fora_filtro=gerar([alice,beto],10,2)
assert confirmar(req_terr,fora_filtro).status_code==409
assert not m.get(x+"/gestao").json["listas"]
req,p=gerar([alice,beto])
assert [set(c["numero"] for c in z["casas"]) for z in p]==[{"10","12"},{"14","16"}]
ret=confirmar(req,p)
assert ret.status_code==201,ret.json
assert confirmar(req,p).status_code==409
la,lb=ret.json["listas"]
assert a.get(x+"/minhas").json=={"listas":[]}
assert post(m,f"/listas/{la}",acao="excluir",confirmar=True).status_code==409
assert post(m,f"/listas/{la}",acao="anotar").status_code==200
assert len(a.get(x+"/minhas").json["listas"])==1
assert d.get(x+"/minhas").json=={"listas":[]}
cas=a.get(x+"/minhas").json["listas"][0]["casas"]
q=dict(casa=cas[0]["id"],resultado="nc",quando=int(time.time()*1000))
assert post(b,f"/minhas/{la}",**q).status_code==404
assert post(a,f"/minhas/{la}",**q).json["estado"]=="enviado"
assert post(a,f"/minhas/{la}",**q).status_code==200
g=m.get(x+"/gestao").json
assert g["territorios"]=={"3":1}
assert g["territorios_total"]=={"1":2,"2":2,"3":1}
assert g["total"]==5 and g["disponiveis"]==1
for filtro,nt,nd in [("1",2,0),("2,3",3,1),("999",0,0),("3,1,1",3,1)]:
    for grupo,n in [("total",nt),("disponiveis",nd)]:
        r=m.get(x+"/gestao/detalhes",query_string=dict(grupo=grupo,territorios=filtro))
        assert r.status_code==200 and r.json["total"]==n
        assert set(a["territorio"] for a in r.json["casas"])<=set(map(int,filtro.split(",")))
for filtro in ("","0","1000","1,,2","1 OR 1=1","1,-2","1,"):
    assert m.get(x+"/gestao/detalhes",query_string=dict(grupo="total",territorios=filtro)).status_code==400
assert m.get(x+"/piloto").json["territorios_total"]==g["territorios_total"]
detalhes=x+"/gestao/detalhes?grupo="
r=m.get(detalhes+"total")
assert r.status_code==200 and "no-store" in r.headers["Cache-Control"]
assert r.json["total"]==5 and r.json["proximo"] is None
assert {c["numero"]:c["disponivel"] for c in r.json["casas"]}=={
    "10":False,"12":False,"14":False,"16":False,"17":True}
assert set(r.json["casas"][0])=={"rua","numero","unidade","territorio","disponivel"}
assert m.get(detalhes+"disponiveis").json["casas"]==[{
    "rua":"Rua Piloto","numero":"17","territorio":3,"unidade":"","disponivel":True}]
assert m.get(detalhes+"total&offset=50").json==dict(casas=[],total=5,proximo=None)
assert m.get(detalhes+"total&offset=-1").status_code==400
assert m.get(detalhes+"outro").status_code==400
assert a.get(detalhes+"total").status_code==403
assert app.app.test_client().get(detalhes+"total").status_code==401
admin,_=login("Admin Beta","admin",beta)
assert [v["numero"] for v in admin.get(detalhes+"total").json["casas"]]==["999"]
assert post(m,f"/listas/{la}",acao="encerrar").status_code==200
assert a.get(x+"/minhas").json=={"listas":[]}
assert m.get(x+"/gestao").json["territorios"]=={"1":2,"3":1}
assert next(l for l in m.get(x+"/gestao").json["listas"] if l["id"]==la)["pode_excluir"]
assert post(a,f"/listas/{la}",acao="excluir",confirmar=True).status_code==403
assert post(m,f"/listas/{la}",acao="excluir").status_code==400
assert post(m,f"/listas/{la}",acao="excluir",confirmar=True).status_code==200
assert post(m,f"/listas/{la}",acao="excluir",confirmar=True).status_code==200
assert la not in {l["id"] for l in m.get(x+"/gestao").json["listas"]}
assert m.get(x+"/gestao").json["territorios"]=={"1":2,"3":1}
with closing(app.db()) as c:
    assert c.execute("SELECT id FROM nc_listas WHERE id=?",(la,)).fetchone()
    rv=c.execute("SELECT visita FROM nc_retornos WHERE casa=?",(cas[0]["id"],)).fetchone()
    assert rv and c.execute("SELECT id FROM visitas WHERE id=?",(rv["visita"],)).fetchone()
link=post(m,f"/listas/{lb}",acao="link").json["link"].split("#nc-")[1]
guest=app.app.test_client()
v=post(guest,"/externo",token=link).json
assert v["congregacao"]==app.SARANDI
externa=v["listas"][0]
assert "usuario" not in externa and "local" not in externa["casas"][0]
assert {v["numero"] for v in externa["casas"]}=={"14","16"}
antes=int(time.time()*1000)
assert post(guest,"/externo",token=link,**q).status_code==404
one,two=(v["id"] for v in externa["casas"])
assert post(guest,"/externo",token=link,casa=one,resultado="atendeu",quando=antes).json["estado"]=="revisar"
assert post(m,f"/listas/{lb}",acao="encerrar").status_code==200
assert post(m,f"/listas/{lb}",acao="excluir",confirmar=True).status_code==409
assert post(guest,"/externo",token=link).status_code==410
assert post(guest,"/externo",token=link,casa=two,resultado="atendeu",quando=antes).json["estado"]=="revisar"
assert post(m,f"/revisar/{one}",acao="confirmar").status_code==200
assert post(m,f"/revisar/{two}",acao="confirmar").status_code==200
assert m.get(x+"/gestao").json["territorios"]=={"1":2,"3":1}
ins(beto,14,"nc",terr=2,horas=0)
assert m.get(x+"/gestao").json["territorios"]=={"1":2,"2":1,"3":1}

# A stale offline return stays in review and cannot overwrite a newer ordinary record.
req,p=gerar([beto],1,2)
ret=confirmar(req,p)
lid=ret.json["listas"][0]
link=post(m,f"/listas/{lid}",acao="link").json["link"].split("#nc-")[1]
rid=post(guest,"/externo",token=link).json["listas"][0]["casas"][0]["id"]
antes=int(time.time()*1000)
assert post(m,f"/listas/{lid}",acao="encerrar").status_code==200
assert post(m,f"/listas/{lid}",acao="excluir",confirmar=True).status_code==200
assert lid not in {l["id"] for l in m.get(x+"/gestao").json["listas"]}
ins(alice,14,"conversa",terr=2,horas=0)
assert post(guest,"/externo",token=link,casa=rid,resultado="nc",quando=antes).json["estado"]=="revisar"
assert not next(l for l in m.get(x+"/gestao").json["listas"] if l["id"]==lid)["pode_excluir"]
assert post(m,f"/revisar/{rid}",acao="confirmar").status_code==409
assert post(m,f"/revisar/{rid}",acao="arquivar").status_code==200
assert lid not in {l["id"] for l in m.get(x+"/gestao").json["listas"]}

assert m.post("/api/congregacao/selecionar",json={"id":beta}).status_code==200
assert m.get(x+"/gestao").json["territorios"]=={"1":1}
with closing(app.db()) as c,c:
    pendente=app.inserir_usuario(c,"Pessoa Pendente","","","publicador","",beta)["id"]
req,p=gerar([pendente],1)
pl=confirmar(req,p).json["listas"][0]
assert post(m,f"/listas/{pl}",acao="anotar").status_code==409
assert post(m,f"/listas/{pl}",acao="link").status_code==201
assert not next(l for l in m.get(x+"/gestao").json["listas"] if l["id"]==pl)["pode_anotar"]
assert post(m,f"/listas/{lb}",acao="link").status_code==404
assert post(m,f"/listas/{lb}",acao="excluir",confirmar=True).status_code==404
assert post(m,f"/revisar/{one}",acao="arquivar").status_code==404
print("NAO_EM_CASA_BACKEND_OK")

# Liberação de gestão para as duas lideranças, sem atravessar congregações.
for perfil in ("admin", "dirigente"):
    local, local_id=login("Liderança "+perfil, perfil, 1)
    remota, remota_id=login("Beta "+perfil, perfil, beta)
    for cli, outro in ((local, remota_id),(remota, local_id)):
        assert cli.get(x+"/gestao").status_code==200
        assert outro not in {u["id"] for u in cli.get(x+"/gestao").json["usuarios"]}
        assert post(cli,"/gerar",usuarios=[outro],limite=1,horas=2).status_code==400
        assert cli.post("/api/congregacao/selecionar",json={"id":beta}).status_code==403
    with closing(app.db()) as c,c:
        agora=time.time()
        for cong, membro in ((1,local_id),(beta,remota_id)):
            lid=c.execute("INSERT INTO nc_listas(cong,usuario,nome,criada,expira,limite) VALUES(?,?,?,?,?,?)",
                          (cong,membro,"Fictício",agora,agora+7200,2)).lastrowid
            cid=c.execute("INSERT INTO nc_casas(lista,local,origem,rua,numero,unidade,territorio,designada) VALUES(?,?,?,?,?,?,?,?)",
                          (lid,"teste|12|||",1,"Fictícia","12","",1,agora)).lastrowid
            c.execute("INSERT INTO nc_retornos VALUES(?,?,?,?,?,?,?)",(cid,"atendeu",agora,agora,1,"revisar",None))
            if cong==1:
                local_lid,local_cid=lid,cid
            else:
                remoto_lid,remoto_cid=lid,cid
    assert local_lid in {v["id"] for v in local.get(x+"/gestao").json["listas"]}
    assert remoto_lid not in {v["id"] for v in local.get(x+"/gestao").json["listas"]}
    assert post(local,f"/listas/{remoto_lid}",acao="link").status_code==404
    assert post(local,f"/listas/{remoto_lid}",acao="encerrar").status_code==404
    assert post(local,f"/revisar/{remoto_cid}",acao="arquivar").status_code==404
    assert post(local,f"/listas/{local_lid}",acao="link").status_code==201
    assert post(local,f"/revisar/{local_cid}",acao="arquivar").status_code==200
    assert post(local,f"/listas/{local_lid}",acao="encerrar").status_code==200
    assert post(local,f"/listas/{local_lid}",acao="excluir",confirmar=True).status_code==403
    assert post(a,f"/listas/{local_lid}",acao="link").status_code==403
    assert post(a,f"/revisar/{local_cid}",acao="arquivar").status_code==403
print("NAO_EM_CASA_GESTAO_CONGREGACOES_OK")

# Authenticated extra results use the assigned address and its existing card.
assert m.post("/api/congregacao/selecionar",json={"id":1}).status_code==200
for number in (891,892,893):
    ins(alice,number,terr=3)
req,planned=gerar([alice],20,3)
j=dict(req,listas={str(alice):[home for home in planned[0]["casas"] if home["numero"] in ("891","892","893")]})
made=post(m,"/gerar",**j)
assert made.status_code==201,made.json
extra_lista=made.json["listas"][0]
assert post(m,f"/listas/{extra_lista}",acao="anotar").status_code==200
homes={h["numero"]:h["id"] for l in a.get(x+"/minhas").json["listas"] if l["id"]==extra_lista for h in l["casas"]}
def extra(cli,num,res,**dados):
    return post(cli,f"/minhas/{extra_lista}",casa=homes[num],resultado=res,quando=time.time()*1000,**dados)
assert extra(b,"891","re").status_code==404
assert extra(a,"891","re",contato="Pessoa ficticia").status_code==400
assert extra(a,"891","re",proximo_hora="10:00").status_code==400
assert extra(a,"891","re",contato="Pessoa ficticia",consentiu=True).status_code==201
assert extra(a,"892","eb").status_code==201
assert extra(a,"893","nao_visitar",obs="Solicitado").status_code==201
with closing(app.db()) as c:
    rows=c.execute("""SELECT v.numero,v.resultado,v.obs,f.estado,f.contato
        FROM nc_retornos r JOIN visitas v ON v.id=r.visita JOIN acompanhamentos f ON f.id=v.acomp_id
        JOIN nc_casas nc ON nc.id=r.casa WHERE nc.lista=? ORDER BY v.numero""",(extra_lista,)).fetchall()
assert [tuple(row) for row in rows]==[("891","re","","ativo","Pessoa ficticia"),("892","eb","","aceito",""),("893","nao_visitar","Solicitado","nao_visitar","")], [tuple(row) for row in rows]
print("NAO_EM_CASA_OUTROS_RESULTADOS_OK")

# A redistribuicao aceita o mesmo numero alfanumerico que o cadastro.
ins(alice,924,terr=3,horas=1)
ins(alice,"925 ac 3. 25",terr=3,horas=1)
ins(alice,926,terr=3,horas=1)
for uid in (alice,beto):
    req,prior=gerar([uid],20,3)
    vizinhos=[v["numero"] for v in prior[0]["casas"] if v["numero"] in ("924","925 ac 3. 25","926")]
    assert vizinhos == ["924","925 ac 3. 25","926"],vizinhos
req,prior=gerar([beto],20,3)
rotas=confirmar(req,prior)
assert rotas.status_code==201,rotas.json
redistribuida=rotas.json["listas"][0]
assert post(m,f"/listas/{redistribuida}",acao="anotar").status_code==200
houses=next(l["casas"] for l in b.get(x+"/minhas").json["listas"] if l["id"]==redistribuida)
assert "925 ac 3. 25" in {h["numero"] for h in houses}
print("NAO_EM_CASA_NUMERO_ALFANUMERICO_OK")

# Reenvios não duplicam; cada volta conserva sua própria tentativa.
interno=next(h for h in houses if h["numero"]=="925 ac 3. 25")
for tentativa in range(1,5):
    dados=dict(casa=interno["id"],tentativa=tentativa,resultado="nc",quando=time.time()*1000)
    assert post(b,f"/minhas/{redistribuida}",**dados).status_code==201
    assert post(b,f"/minhas/{redistribuida}",**dados).status_code==200
assert post(b,f"/minhas/{redistribuida}",**dict(dados,tentativa=5)).status_code==400
externo=next(h for h in houses if h["numero"]=="926")
chave=post(m,f"/listas/{redistribuida}",acao="link").json["link"].split("#nc-")[1]
for tentativa,resultado in ((1,"nc"),(2,"atendeu")):
    dados=dict(token=chave,casa=externo["id"],tentativa=tentativa,resultado=resultado,quando=time.time()*1000)
    assert post(guest,"/externo",**dados).status_code==201
    assert post(guest,"/externo",**dados).status_code==200
assert post(guest,"/externo",**dict(dados,tentativa=3)).status_code==409
assert post(m,f"/revisar/{externo['id']}",acao="confirmar").status_code==200
with closing(app.db()) as c:
    for casa,n in ((interno,4),(externo,2)):
        tentativas=c.execute("SELECT visita FROM nc_voltas WHERE casa=? UNION ALL SELECT visita FROM nc_retornos WHERE casa=?",
                             (casa["id"],casa["id"])).fetchall()
        assert len(tentativas)==n and len({r[0] for r in tentativas if r[0]})==n
print("NAO_EM_CASA_VOLTAS_E_IDEMPOTENCIA_OK")


def testar_interface_voltas():
    from playwright.sync_api import sync_playwright, expect
    from werkzeug.serving import make_server
    from threading import Thread
    cli,uid=login("Pessoa Voltas")
    for numero in (9874,9875):
        ins(uid,numero,terr=29)
    req,planos=gerar([uid],2,29)
    lid=confirmar(req,planos).json["listas"][0]
    assert post(m,f"/listas/{lid}",acao="anotar").status_code==200
    srv=make_server("127.0.0.1",0,app.app,threaded=True)
    Thread(target=srv.serve_forever,daemon=True).start()
    url=f"http://127.0.0.1:{srv.server_port}"
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel="msedge",headless=True)
            ctx=browser.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,service_workers="block")
            page=ctx.new_page()
            page.set_default_timeout(8000)
            assert page.request.post(url+"/api/entrar",data={"nome":"Pessoa Voltas","senha":"senha123"}).ok
            page.goto(url)
            (page.locator('#tabs [data-p="nao-em-casa"]').click() if page.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (page.locator("#tab-mais").click(),page.locator('#mais-abas [data-p="nao-em-casa"]').click()))
            card=page.locator("#nc-app .nc-card").filter(has_text="9874")
            expect(card.get_by_text("0 de 2 endereços anotados")).to_be_visible()
            # A mesma grade deve servir para numero normal, com barra ou complemento.
            # Clones de DOM isolados; nenhuma anotacao ou registro real e criado.
            page.evaluate('''() => {
              const r=document.querySelector("#nc-app .nc-casa");
              for(const numero of ["160/156","172 casa 5","186/200","202 casa 100 bloco B"]){
                const c=r.cloneNode(true);c.dataset.testeAlinhamento="1";
                c.classList.add("nc-casa-longa");c.firstElementChild.textContent=numero;
                r.parentElement.append(c);
              }
            }''')
            for largura in (320,375,390,430):
                page.set_viewport_size({"width":largura,"height":844})
                page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
                assert page.evaluate('''() => {
                  const rows=[...document.querySelectorAll("#nc-app .nc-casa:has(>button)")];
                  const measure=r=>[...r.querySelectorAll(":scope > button")].map(b=>b.getBoundingClientRect());
                  const first=measure(rows[0]);
                  return rows.length===6 && rows.every(r=>{
                    const buttons=measure(r);const label=r.firstElementChild.getBoundingClientRect();
                    return buttons.length===3 && buttons.every((b,i)=>Math.abs(b.left-first[i].left)<1 &&
                      Math.abs(b.width-first[i].width)<1 && b.height>=44 && b.top<label.bottom &&
                      b.bottom>label.top && b.right<=r.getBoundingClientRect().right+1 &&
                      r.querySelectorAll(":scope > button")[i].scrollWidth<=r.querySelectorAll(":scope > button")[i].clientWidth+1)
                  }) && document.documentElement.scrollWidth<=innerWidth;
                }'''),largura
            page.evaluate('''() => document.querySelectorAll("[data-teste-alinhamento]").forEach(r=>r.remove())''')
            page.set_viewport_size({"width":390,"height":844})

            page.route("**/api/nao-em-casa/**",lambda route:route.abort())
            casa=lambda n:card.locator(".nc-casa").filter(has_text=str(n))
            casa(9874).locator(".nc-ausente").click()
            page.locator("dialog.nc-modal[open]").get_by_role("button",name="Confirmar",exact=True).click()
            casa(9875).get_by_role("button",name="Atendeu",exact=True).click()
            page.locator("dialog.nc-modal[open]").get_by_role("button",name="Confirmar",exact=True).click()
            expect(card.get_by_text("2 de 2 endereços anotados")).to_be_visible()
            expect(card.get_by_text("Anotações feitas (2)")).to_be_visible()
            expect(casa(9874)).to_be_hidden()
            card.get_by_role("button",name="Tentar novamente (1)").click()
            page.reload()
            (page.locator('#tabs [data-p="nao-em-casa"]').click() if page.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (page.locator("#tab-mais").click(),page.locator('#mais-abas [data-p="nao-em-casa"]').click()))
            expect(casa(9875)).to_be_hidden()
            casa(9874).get_by_role("button",name="Atendeu",exact=True).click()
            page.locator("dialog.nc-modal[open]").get_by_role("button",name="Confirmar",exact=True).click()
            page.unroute("**/api/nao-em-casa/**")
            page.locator("#nc-app").get_by_role("button",name="Sincronizar anotações").click()
            expect(page.locator("#nc-app").get_by_role("button",name="Sincronizar anotações")).to_have_count(0)
            casas=next(l["casas"] for l in cli.get(x+"/minhas").json["listas"] if l["id"]==lid)
            assert [(h["numero"],h["tentativas"],h["resultado"]) for h in casas]==[("9874",2,"atendeu"),("9875",1,"atendeu")]
            ctx.close();browser.close()
    finally:
        srv.shutdown()
    print("NAO_EM_CASA_INTERFACE_OFFLINE_OK")


# Publicador comum e link externo: o último resultado é corrigido sem nova tentativa.
for numero in (9881,9882):
    ins(alice,numero,terr=27)
req,pre=gerar([alice],2,27)
lc=confirmar(req,pre).json["listas"][0]
assert post(m,f"/listas/{lc}",acao="anotar").status_code==200
hc=lambda:next(l["casas"] for l in a.get(x+"/minhas").json["listas"] if l["id"]==lc)
c1,c2=(h["id"] for h in hc())
assert post(a,f"/minhas/{lc}",casa=c1,resultado="atendeu",quando=time.time()*1000).status_code==201
h=hc()[0]
corr=dict(acao="corrigir",casa=c1,tentativa=1,resultado="nc",resultado_anterior="atendeu",quando=h["quando"],versao=h["versao"],editado=time.time()*1000)
assert post(b,f"/minhas/{lc}",**corr).status_code==404
assert post(a,f"/minhas/{lc}",**corr).status_code==200
assert post(a,f"/minhas/{lc}",**corr).status_code==200
assert hc()[0]["tentativas"]==1 and hc()[0]["resultado"]=="nc"
token=post(m,f"/listas/{lc}",acao="link").json["link"].split("#nc-")[1]
assert post(guest,"/externo",token=token,casa=c2,resultado="nc",quando=time.time()*1000).status_code==201
h=next(h for h in post(guest,"/externo",token=token).json["listas"][0]["casas"] if h["id"]==c2)
corr=dict(acao="corrigir",casa=c2,tentativa=1,resultado="atendeu",resultado_anterior="nc",quando=h["quando"],versao=h["versao"],editado=time.time()*1000)
assert post(guest,"/externo",token=token,**corr).status_code==200
assert post(m,f"/revisar/{c2}",acao="confirmar").status_code==200
assert post(guest,"/externo",token=token,**corr).status_code==409
assert hc()[1]["tentativas"]==1 and hc()[1]["resultado"]=="atendeu"
print("NAO_EM_CASA_CORRECAO_PUBLICADOR_LINK_OK")


def testar_proximidade():
    import sqlite3, math
    from nao_em_casa import GeoNC,plano_proximo,resumo_proximidade
    with tempfile.TemporaryDirectory() as d:
        base=Path(d)/"ruas-poa.sqlite3";ref=base.with_name("enderecos-poa-nc.sqlite3")
        with closing(sqlite3.connect(base)) as c,c:
            c.executescript("""CREATE TABLE ruas(id INTEGER PRIMARY KEY,nome TEXT);
            CREATE TABLE pontos(id INTEGER PRIMARY KEY,rua INTEGER,ax REAL,ay REAL,bx REAL,by REAL);
            CREATE TABLE trechos(id INTEGER PRIMARY KEY,xmin REAL,xmax REAL,ymin REAL,ymax REAL);""")
            for i,nome in enumerate(("Avenida Fictícia","Rua Próxima","Rua Isolada","Rua Retorno"),1):
                c.execute("INSERT INTO ruas VALUES(?,?)",(i,nome))
            trechos=[(1,x,0,x+100,0) for x in range(0,1200,100)]
            trechos += [(2,100,0,100,100),(2,100,100,100,200),(3,100,300,100,400)]
            # Rua com percurso longo, dois extremos geograficamente próximos.
            trechos += [(4,500,100,500,200),(4,500,200,500,400),(4,500,400,700,400),(4,700,400,700,100)]
            for i,(ru,ax,ay,bx,by) in enumerate(trechos,1):
                c.execute("INSERT INTO pontos VALUES(?,?,?,?,?,?)",(i,ru,ax,ay,bx,by))
                c.execute("INSERT INTO trechos VALUES(?,?,?,?,?)",(i,min(ax,bx),max(ax,bx),min(ay,by),max(ay,by)))
        with closing(sqlite3.connect(ref)) as c,c:
            c.execute("CREATE TABLE pontos_endereco(rua TEXT,curta TEXT,numero INT,mod TEXT,lat REAL,lon REAL)")
            pts=[("avenida ficticia","ficticia",5,"",0,5),("avenida ficticia","ficticia",20,"",0,20),
                 ("avenida ficticia","ficticia",30,"",0,30),("avenida ficticia","ficticia",980,"",0,980),
                 ("avenida ficticia","ficticia",1000,"",0,1000),("avenida ficticia","ficticia",1010,"",0,1010),
                 ("rua proxima","proxima",50,"",50,100),("rua isolada","isolada",20,"",350,100),
                 ("rua retorno","retorno",1,"",100,500),("rua retorno","retorno",2,"",100,700),
                 ("avenida ficticia","ficticia",400,"",0,400),("avenida ficticia","ficticia",800,"",0,800)]
            c.executemany("INSERT INTO pontos_endereco VALUES(?,?,?,?,?,?)",pts)
        def r(k,rua,num,terr=1,uid=0):
            return dict(local=k,rua=rua,numero=str(num),unidade="",territorio=terr,usuario=uid)
        fila={a["local"]:a for a in [r("a","Avenida Fictícia",5,1,1),r("b","Avenida Fictícia",20,2),r("c","Avenida Fictícia",30,3),
            r("d","Avenida Fictícia",980,1),r("e","Avenida Fictícia",1000,1,1),r("f","Avenida Fictícia",1010,2),r("g","Rua Próxima",50,9)]}
        with GeoNC(str(base),lambda lat,lon:(lon,lat)) as geo:
            pos={k:geo.posicao(v) for k,v in fila.items()}
            assert all(p is not None for p in pos.values())
            aloc=plano_proximo(fila,[1,2],4,geo,pos)
            grupos=[{a["local"] for a in l} for l in aloc.values()]
            assert {"a","b","c","g"} in grupos and {"d","e","f"} in grupos,grupos
            assert all(resumo_proximidade(l,geo,pos)["distancia_m"]<=500 for l in aloc.values())
            assert resumo_proximidade([fila["a"],fila["e"]],geo,pos) is None
            isolada=r("i","Rua Isolada",20);pos["i"]=geo.posicao(isolada)
            assert pos["i"] is not None and resumo_proximidade([fila["g"],isolada],geo,pos) is None
            xx,yy=r("x","Rua Retorno",1),r("y","Rua Retorno",2)
            pos.update(x=geo.posicao(xx),y=geo.posicao(yy))
            assert geo.distancia(pos["x"],pos["y"])>500
            zz,ww=r("z","Avenida Fictícia",400),r("w","Avenida Fictícia",800)
            pos.update(z=geo.posicao(zz),w=geo.posicao(ww))
            assert resumo_proximidade([fila["a"],zz],geo,pos) is not None
            assert resumo_proximidade([zz,ww],geo,pos) is not None
            assert resumo_proximidade([fila["a"],zz,ww],geo,pos) is None
            desconhecido=r("h","Rua Sem Dados",5);pos["h"]=None
            assert resumo_proximidade([fila["a"],desconhecido],geo,pos) is None
            outro=r("j","Rua Sem Dados",30);pos["j"]=None
            assert resumo_proximidade([desconhecido,outro],geo,pos)=={"distancia_m":None,"distancia_conferida":False}
    print("NAO_EM_CASA_PROXIMIDADE_500M_OK")


testar_proximidade()


def testar_reorganizacao():
    # Reproduz listas antigas com endereços intercalados, sem geocodificação.
    for numero in (5,10,15,1000,1010,1020):
        t=datetime.now(timezone(timedelta(hours=-3)))-timedelta(hours=3)
        with closing(app.db()) as c,c:
            c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
              VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(t.date().isoformat(),t.strftime("%H:%M"),"Fictício","Rua Reorganizar",str(numero),"nc",0,"26",1,alice,1))
    from flask import g
    master_id=m.get("/api/eu").json["id"]
    with app.app.test_request_context(),closing(app.db()) as c,c:
        g.cong=1;g.eu={"id":master_id,"tipo":"master"}
        refs={r["numero"]:r for r in app.casas_nao_em_casa(c).values() if r["rua"]=="Rua Reorganizar"}
        assert len(refs)==6
        lids=[];agora=time.time()
        for uid,nome,nums in ((alice,"Ana Piloto",("5","1000")),(beto,"Beto Piloto",("1010","10"))):
            lid=c.execute("INSERT INTO nc_listas(cong,usuario,nome,criada,expira,no_app,limite) VALUES(?,?,?,?,?,1,3)",(1,uid,nome,agora,agora+3600)).lastrowid
            lids.append(lid)
            for num in nums:
                r=refs[num]
                c.execute("INSERT INTO nc_casas(lista,local,origem,rua,numero,unidade,territorio,designada) VALUES(?,?,?,?,?,?,?,?)",
                    (lid,r["local"],r["origem"],r["rua"],num,r["unidade"],r["territorio"],agora))
    l1,l2=lids
    def casas(cli,lid):return {r["numero"]:r for l in cli.get(x+"/minhas").json["listas"] if l["id"]==lid for r in l["casas"]}
    a5=casas(a,l1)["5"]["id"];a1000=casas(a,l1)["1000"]["id"];b1010=casas(b,l2)["1010"]["id"]
    pre=post(m,"/reorganizar",listas=lids)
    assert pre.status_code==200,pre.json
    assert post(a,"/reorganizar",listas=lids).status_code==403
    assert post(admin,"/reorganizar",listas=lids).status_code==404
    assert post(m,"/reorganizar",listas=lids,confirmar=True,versao=pre.json["versao"]).status_code==400
    assert post(a,f"/minhas/{l1}",casa=a5,resultado="atendeu",quando=time.time()*1000).status_code==201
    assert post(b,f"/minhas/{l2}",casa=b1010,resultado="atendeu",quando=time.time()*1000).status_code==201
    assert post(m,"/reorganizar",listas=lids,confirmar=True,versao=pre.json["versao"],sincronizado=True).status_code==409
    antes=time.time()*1000
    pre=post(m,"/reorganizar",listas=lids)
    assert pre.status_code==200,pre.json
    assert pre.json["retirados"]==2 and pre.json["novos"]==4
    assert {r["numero"] for r in pre.json["listas"][0]["casas"]}=={"10","15"}
    assert {r["numero"] for r in pre.json["listas"][1]["casas"]}=={"1000","1020"}
    assert post(m,"/reorganizar",listas=lids,confirmar=True,versao=pre.json["versao"],sincronizado=True).status_code==200
    assert set(casas(a,l1))=={"5","10","15"} and set(casas(b,l2))=={"1000","1010","1020"}
    assert casas(a,l1)["5"]["id"]==a5 and casas(a,l1)["5"]["resultado"]=="atendeu"
    assert casas(b,l2)["1010"]["id"]==b1010 and casas(b,l2)["1010"]["resultado"]=="atendeu"
    # Nenhuma tentativa registrada é removida. Uma anotação offline anterior
    # à retirada chega à conferência, sem criar visita duplicada.
    late=post(a,f"/minhas/{l1}",casa=a1000,resultado="nc",quando=antes)
    assert late.status_code==201 and late.json["estado"]=="revisar",late.json
    assert post(m,f"/revisar/{a1000}",acao="confirmar").status_code==409
    with closing(app.db()) as c:
        assert c.execute("SELECT COUNT(*) FROM nc_retornos WHERE casa IN (?,?) AND estado='enviado'",(a5,b1010)).fetchone()[0]==2
        assert c.execute("SELECT COUNT(*) FROM nc_retornos WHERE casa=? AND estado='revisar'",(a1000,)).fetchone()[0]==1
    print("NAO_EM_CASA_REORGANIZAR_OFFLINE_SEGURANCA_OK")


testar_reorganizacao()


def testar_correcao_e_master():
    from playwright.sync_api import sync_playwright, expect
    from werkzeug.serving import make_server
    from threading import Thread
    master_id=m.get("/api/eu").json["id"]
    assert m.post("/api/congregacao/selecionar",json={"id":1}).status_code==200
    for numero in (9901,9902,9903):
        ins(master_id,numero,terr=28)
    assert master_id in {u["id"] for u in m.get(x+"/gestao").json["usuarios"]}
    assert master_id not in {u["id"] for u in admin.get(x+"/gestao").json["usuarios"]}
    req,prev=gerar([master_id],3,28)
    lid=confirmar(req,prev).json["listas"][0]
    assert post(m,f"/listas/{lid}",acao="anotar").status_code==200
    assert not a.get(x+"/minhas").json["listas"] or lid not in {l["id"] for l in a.get(x+"/minhas").json["listas"]}
    casas=lambda:next(l["casas"] for l in m.get(x+"/minhas").json["listas"] if l["id"]==lid)
    ids={h["numero"]:h["id"] for h in casas()}
    srv=make_server("127.0.0.1",0,app.app,threaded=True);Thread(target=srv.serve_forever,daemon=True).start()
    url=f"http://127.0.0.1:{srv.server_port}"
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel="msedge",headless=True)
            ctx=browser.new_context(viewport={"width":320,"height":850},is_mobile=True,has_touch=True,service_workers="block")
            page=ctx.new_page();page.set_default_timeout(8000)
            assert page.request.post(url+"/api/entrar",data={"nome":"Master NC","senha":"senha123"}).ok
            page.goto(url);(page.locator('#tabs [data-p="nao-em-casa"]').click() if page.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (page.locator("#tab-mais").click(),page.locator('#mais-abas [data-p="nao-em-casa"]').click()))
            page.locator("#nc-abrir-presenca").click()
            expect(page.locator("#nc-abrir-presenca")).to_have_text("Encerrar lista")
            expect(page.locator(".nc-lista-presentes label").filter(has_text="Master NC")).to_be_visible()
            expect(page.locator(".nc-lista-presentes label").filter(has_text="Master NC").locator("input")).to_be_disabled()
            page.get_by_role("button",name="Minhas listas",exact=True).click()
            row=lambda num:page.locator("#nc-app .nc-casa").filter(has_text=num)
            dlg=page.locator("dialog.nc-modal[open]")
            def confirm():dlg.get_by_role("button",name="Confirmar",exact=True).click()
            row("9901").locator(".nc-ausente").click()
            expect(dlg).to_contain_text("Confirmar resultado?")
            dlg.get_by_role("button",name="Fechar").click()
            assert next(h for h in casas() if h["id"]==ids["9901"])["tentativas"]==0
            row("9901").locator(".nc-ausente").click();confirm()
            expect(page.get_by_text("Anotações feitas (1)")).to_be_visible()
            page.get_by_text("Anotações feitas (1)").click()
            expect(row("9901").locator(".nc-editar-resultado")).to_be_enabled()
            with closing(app.db()) as c:
                anterior=dict(c.execute("SELECT * FROM nc_retornos WHERE casa=?",(ids["9901"],)).fetchone())
                v=dict(c.execute("SELECT * FROM visitas WHERE id=?",(anterior["visita"],)).fetchone())
            row("9901").locator(".nc-editar-resultado").click()
            expect(dlg).to_contain_text("De Não em casa para:")
            confirm()
            expect(row("9901").locator(".nc-selo")).to_have_text("Atendeu")
            expect(row("9901").locator(".nc-editar-resultado")).to_be_enabled()
            with closing(app.db()) as c:
                apos=dict(c.execute("SELECT * FROM nc_retornos WHERE casa=?",(ids["9901"],)).fetchone())
                visita=dict(c.execute("SELECT * FROM visitas WHERE id=?",(apos["visita"],)).fetchone())
                assert apos["visita"]==anterior["visita"] and apos["quando"]==anterior["quando"]
                assert visita["resultado"]=="conversa" and visita["falou"]==1
                assert all(visita[k]==v[k] for k in ("id","usuario_id","data","hora","visita","territorio","digitado_por"))
                assert c.execute("SELECT COUNT(*) FROM correcoes WHERE visita_id=?",(v["id"],)).fetchone()[0]==1
            # Voltar Atendeu -> NC, sem repetir a tentativa.
            row("9901").locator(".nc-editar-resultado").click();confirm()
            expect(row("9901").locator(".nc-selo")).to_have_text("Não em casa")
            expect(row("9901").locator(".nc-editar-resultado")).to_be_enabled()
            # Offline: cancelar a escolha, registrar Atendeu e corrigi-lo antes do primeiro envio.
            page.route("**/api/nao-em-casa/**",lambda route:route.abort())
            row("9902").locator(".nc-atendeu").click();confirm()
            expect(row("9902").locator(".nc-editar-resultado")).to_be_enabled()
            row("9902").locator(".nc-editar-resultado").click();confirm()
            expect(row("9902").locator(".nc-selo")).to_have_text("Não em casa")
            with closing(app.db()) as c:
                assert c.execute("SELECT COUNT(*) FROM nc_retornos WHERE casa=?",(ids["9902"],)).fetchone()[0]==0
            page.unroute("**/api/nao-em-casa/**")
            page.get_by_role("button",name="Sincronizar anotações").click()
            expect(page.get_by_role("button",name="Sincronizar anotações")).to_have_count(0)
            h=next(h for h in casas() if h["id"]==ids["9902"])
            assert h["tentativas"]==1 and h["resultado"]=="nc"
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            ctx.close();browser.close()
    finally:srv.shutdown()
    h=next(h for h in casas() if h["id"]==ids["9901"])
    payload={"acao":"corrigir","casa":h["id"],"tentativa":1,"resultado":"atendeu","resultado_anterior":"nc","quando":h["quando"],"versao":h["versao"],"editado":time.time()*1000}
    assert post(a,f"/minhas/{lid}",**payload).status_code==404
    assert post(m,f"/minhas/{lid}",**dict(payload,versao=anterior["recebido"])).status_code==409
    # Uma visita posterior nunca é sobrescrita pelo lápis da lista.
    ins(alice,9901,"conversa",terr=28,horas=0)
    # Se a visita nova tiver o mesmo minuto, o ID mais alto desempata.
    assert post(m,f"/minhas/{lid}",**payload).status_code==409
    assert m.post("/api/congregacao/selecionar",json={"id":beta}).status_code==200
    assert lid not in {l["id"] for l in m.get(x+"/minhas").json["listas"]}
    assert post(m,f"/minhas/{lid}",**payload).status_code==404
    assert m.post("/api/congregacao/selecionar",json={"id":1}).status_code==200
    print("NAO_EM_CASA_CORRECAO_MASTER_OK")


if __name__=="__main__":
    import sys
    if "--browser" in sys.argv:
        testar_interface_voltas()
        testar_correcao_e_master()


# Navegação e fila pessoal: atribuir a outra pessoa, encerrar, redistribuir.
app.DB=str(Path(tempfile.mkdtemp())/"navegacao.sqlite")
m,_=login("Master Navegacao","master")
a,alice=login("Ana Navegacao")
b,beto=login("Beto Navegacao")
def meus(cl):
    j=cl.get("/api/visitas?agrupar=1&unificado=1&aparelho=qa")
    assert j.status_code==200,j.json
    return {v["numero"]:v for v in j.json}
ins(alice,10,horas=5)
ins(alice,10,horas=4)
ins(alice,12,horas=3)
ins(alice,14,"conversa",horas=5)
ins(alice,14,"nc",horas=3)
ins(alice,17,"re",horas=2)
assert set(meus(a))=={"10","12","14","17"}
assert not meus(b)
# Base de coordenadas sintética: apenas números exatos já presentes na lista.
from nao_em_casa import normalizar_rua,rua_curta
pasta=Path(app.pasta_mapas(1));pasta.mkdir(parents=True)
(pasta/"rascunho-dinamico.json").write_text(app.json.dumps({"versao":1,"congregacao":1,"status":"rascunho_nao_homologado","bbox":[1,1,100,100],"territorios":[{"numero":1,"revisar":True}]}),encoding="utf8")
with closing(app.sqlite3.connect(Path(app.DB).parent/"enderecos-poa-territorios.sqlite3")) as c,c:
    c.execute("CREATE TABLE pontos_endereco(rua TEXT,curta TEXT,numero INT,mod TEXT,lat REAL,lon REAL)")
    nome=normalizar_rua("Rua Piloto")
    for num,lat in [(10,-30.0000),(12,-30.0020)]:
        c.execute("INSERT INTO pontos_endereco VALUES (?,?,?,?,?,?)",(nome,rua_curta(nome),num,"",lat,-51.140))
req,prev=gerar([beto],3,1)
assert set(meus(a))=={"10","12","14","17"} # só a prévia não oculta
ret=confirmar(req,prev);assert ret.status_code==201,ret.json
lid=ret.json["listas"][0]
assert set(meus(a))=={"14","17"}
assert meus(a)["14"]["resultado"]=="conversa"
assert not meus(b)
assert post(m,f"/listas/{lid}",acao="anotar").status_code==200
l=b.get(x+"/minhas").json["listas"][0]
assert len(l["pontos_navegacao"])==2
assert l["cidade_navegacao"]=="Porto Alegre, RS, Brasil"
assert {c["numero"] for c in l["casas"] if str(c["id"]) in l["pontos_navegacao"]}=={"10","12"}
assert post(m,f"/listas/{lid}",acao="encerrar").status_code==200
assert set(meus(a))=={"14","17"} and not meus(b)
assert m.get(x+"/gestao").json["disponiveis"]==3
req,prev=gerar([beto],3,1)
lid=confirmar(req,prev).json["listas"][0]
assert post(m,f"/listas/{lid}",acao="anotar").status_code==200
casa=b.get(x+"/minhas").json["listas"][0]["casas"][0]
retorno=post(b,f"/minhas/{lid}",casa=casa["id"],resultado="nc",quando=int(time.time()*1000))
assert retorno.status_code==201 and retorno.json["estado"]=="enviado",retorno.json
assert not meus(b) # NC anotado através da lista não reaparece na fila pessoal
assert post(m,f"/listas/{lid}",acao="encerrar").status_code==200
assert set(meus(a))=={"14","17"}
assert post(m,f"/listas/{lid}",acao="excluir",confirmar=True).status_code==200
assert set(meus(a))=={"14","17"}
ins(alice,12,horas=-1) # nova anotação manual posterior pode ser trabalhada
assert "12" in meus(a)
assert m.get("/api/visitas?agrupar=1&unificado=1").status_code==200
with closing(app.db()) as c:
    assert c.execute("SELECT COUNT(*) FROM visitas WHERE numero='10'").fetchone()[0]>=2
print("NC_TRANSFERENCIA_VISUAL_E_NAVEGACAO_OK")

# Nova tentativa pessoal revalida último resultado, autoria e designação na hora de gravar.
id91=ins(alice,91)
id92=ins(alice,92,terr=29)
id93=ins(alice,93)
id94=ins(alice,94)
ins(beto,94,"conversa",horas=1)
assert meus(a)["91"]["pode_tentar_nc_pessoal"]
assert not meus(a)["94"]["pode_tentar_nc_pessoal"]
agora=datetime.now(timezone(timedelta(hours=-3)))
def tentativa_pessoal(cli,n,vid,resultado="nc",cod=None,**extra):
    return cli.post("/api/visitas",json=dict(chave=cod or "pessoal-"+str(n)+"-"+str(vid),
        continua=vid,tentar_nc_pessoal=True,numero_livre=True,endereco="Rua Piloto",numero=str(n),
        territorio="29" if n==92 else "1",data=agora.date().isoformat(),hora=agora.strftime("%H:%M"),resultado=resultado,**extra))
assert tentativa_pessoal(b,91,id91).status_code==409
r=tentativa_pessoal(a,91,id91,cod="pessoal-91-1")
assert r.status_code==201,r.json
id2=r.json["id"]
assert tentativa_pessoal(a,91,id91,cod="pessoal-91-1").json["id"]==id2
assert tentativa_pessoal(a,91,id91,cod="novo-antigo").status_code==409
assert meus(a)["91"]["pode_tentar_nc_pessoal"] and len(meus(a)["91"]["tentativas"])==2
r=tentativa_pessoal(a,91,id2,"conversa")
assert r.status_code==201,r.json
assert not meus(a)["91"]["pode_tentar_nc_pessoal"] and len(meus(a)["91"]["tentativas"])==3
assert tentativa_pessoal(a,94,id94).status_code==409
req,prev=gerar([beto],2,29)
assert {c["numero"] for l in prev for c in l["casas"]}=={"92"}
lid=confirmar(req,prev).json["listas"][0]
assert "92" not in meus(a)
assert tentativa_pessoal(a,92,id92).status_code==409
assert post(m,f"/listas/{lid}",acao="encerrar").status_code==200
assert tentativa_pessoal(a,92,id92,cod="pessoal-lista-encerrada").status_code==409
print("NC_NOVA_TENTATIVA_PESSOAL_OK")
