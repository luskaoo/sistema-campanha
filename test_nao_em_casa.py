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
assert g["total"]==5 and g["disponiveis"]==1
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
            page.locator('#tabs [data-p="nao-em-casa"]').click()
            card=page.locator("#nc-app .nc-card").filter(has_text="9874")
            expect(card.get_by_text("0 de 2 endereços anotados")).to_be_visible()
            page.route("**/api/nao-em-casa/**",lambda route:route.abort())
            casa=lambda n:card.locator(".nc-casa").filter(has_text=str(n))
            casa(9874).locator(".nc-ausente").click()
            casa(9875).get_by_role("button",name="Atendeu",exact=True).click()
            expect(card.get_by_text("2 de 2 endereços anotados")).to_be_visible()
            expect(card.get_by_text("Anotações feitas (2)")).to_be_visible()
            expect(casa(9874)).to_be_hidden()
            card.get_by_role("button",name="Tentar novamente (1)").click()
            page.reload()
            page.locator('#tabs [data-p="nao-em-casa"]').click()
            expect(casa(9875)).to_be_hidden()
            casa(9874).get_by_role("button",name="Atendeu",exact=True).click()
            page.unroute("**/api/nao-em-casa/**")
            page.locator("#nc-app").get_by_role("button",name="Sincronizar anotações").click()
            expect(page.locator("#nc-app").get_by_role("button",name="Sincronizar anotações")).to_have_count(0)
            casas=next(l["casas"] for l in cli.get(x+"/minhas").json["listas"] if l["id"]==lid)
            assert [(h["numero"],h["tentativas"],h["resultado"]) for h in casas]==[("9874",2,"atendeu"),("9875",1,"atendeu")]
            ctx.close();browser.close()
    finally:
        srv.shutdown()
    print("NAO_EM_CASA_INTERFACE_OFFLINE_OK")


if __name__=="__main__":
    import sys
    if "--browser" in sys.argv:
        testar_interface_voltas()
