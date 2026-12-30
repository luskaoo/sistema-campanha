"""A2 compatibility with the real Designação and NC APIs, synthetic records only."""
import os,tempfile
from pathlib import Path
from contextlib import closing
from datetime import datetime,timedelta,timezone
tmp=tempfile.TemporaryDirectory()
os.environ["DB_PATH"]=str(Path(tmp.name)/"a2.db")
import app,designacao
def conta(nome,perfil="publicador",vinculo=""):
    u=app.salvar_usuario(nome,"","1234",perfil,1);uid=u["id"]
    with closing(app.db()) as c,c:
        c.execute("UPDATE usuarios SET vinculo=? WHERE id=?",(vinculo,uid))
        designacao.salvar(c,"saida_classificacao:"+str(uid),{"grupo":"H","faixa":"Adulto"})
    cl=app.app.test_client()
    assert cl.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200
    return cl,uid
m,mid=conta("Master A2","master","sarandi")
d,did=conta("Dirigente A2","dirigente","sarandi")
a,aid=conta("Voluntario A2",vinculo="sarandi")
b,bid=conta("Segundo Voluntario A2",vinculo="sarandi")
p,pid=conta("Publicador A2",vinculo="publicador")
f,fid=conta("Convidado A2",vinculo="fora")
f2,fid2=conta("Segundo Convidado A2",vinculo="fora")
u,uid=conta("Nao informado A2")
assert "A2 Aprovada" in app.VINCULOS["sarandi"] and "sem A2" in app.VINCULOS["publicador"]
assert d.post("/api/saidas/designacao",json={"acao":"novo","nome":"Novo Aprovado","vinculo":"sarandi"}).status_code==403
assert d.post("/api/saidas/designacao",json={"acao":"novo","nome":"Novo Sem A2","vinculo":"publicador"}).status_code==200
assert m.put(f"/api/usuarios/{pid}",json={"nome":"Publicador A2","tipo":"publicador","vinculo":"publicador"}).status_code==200
assert d.put(f"/api/usuarios/{pid}",json={"nome":"Publicador A2","tipo":"publicador","vinculo":"sarandi"}).status_code==403
def post(acao,tipo="designacao",status=200,**j):
    rota="/api/saidas/"+tipo; st=m.get(rota).json
    r=m.post(rota,json={"acao":acao,"id":st["id"],"rev":st["rev"],"confirmar_edicao":True,**j})
    assert r.status_code==status,(acao,r.status_code,r.json)
    return r.json
def gps(*ids):return [{"ids":list(g),"quadras":[]} for g in ids]
post("iniciar")
for i in (aid,bid,pid,fid,uid):post("presenca",usuario=i,presente=True)
post("previa",grupos=gps((aid,bid),(pid,fid),(uid,)),config={},status=400)
post("previa",grupos=gps((fid,)),config={},pendentes_a2=True,status=400)
post("previa",grupos=gps((pid,)),config={},pendentes_a2=True)
post("previa",grupos=gps((aid,pid),(bid,fid)),config={},pendentes_a2=True)
post("enviar",usuarios=[aid,bid,pid,fid],somente_pares=True)
assert p.get("/api/saidas/designacao").json["recebida"]["ids"]==[aid,pid]
assert u.get("/api/saidas/designacao").json["recebida"] is None
st=m.get("/api/saidas/designacao").json["turno"]
post("trocar_dupla",participante=aid,com=fid,grupo_a=[aid,pid],grupo_b=[bid,fid],confirmar_publicadas=True,status=400)
assert m.get("/api/saidas/designacao").json["turno"]["grupos"]==st["grupos"]
post("encerrar")
# Two visitors of the same group can be paired and receive the designation.
post("iniciar")
for i in (fid,fid2):post("presenca",usuario=i,presente=True)
post("previa",grupos=gps((fid,fid2)),config={})
post("enviar",usuarios=[fid,fid2],somente_pares=True)
assert f.get("/api/saidas/designacao").json["recebida"]["ids"]==[fid,fid2]
assert f2.get("/api/saidas/designacao").json["recebida"]["ids"]==[fid,fid2]
post("encerrar")
with closing(app.db()) as c,c:
    hoje=datetime.now(timezone(timedelta(hours=-3)))
    for n in range(10):
        c.execute("INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id) VALUES(?,?,'Teste','Rua Ficticia',?,'nc',0,1,1,?,1)",(hoje.date().isoformat(),"09:00",str(100+n),aid))
post("iniciar","nc")
for i in (aid,bid,pid,fid,fid2,uid):post("presenca","nc",usuario=i,presente=True)
def gerar(grupos,modo="duplas"):
    st=m.get("/api/saidas/nc").json
    return m.post("/api/nao-em-casa/gerar",json={"usuarios":[g[0] for g in grupos],"limite":2,"territorio":[1],"saida_id":st["id"],"saida_rev":st["rev"],"grupos_novos":[{"ids":g} for g in grupos],"modo_nc":modo})
assert gerar([[pid,fid]]).status_code==409
assert gerar([[fid,fid2]]).status_code==200
assert gerar([[aid,fid,fid2]]).status_code==200
assert gerar([[pid,fid,fid2]]).status_code==409
assert gerar([[uid]]).status_code==409
assert gerar([[pid]],"duplas").status_code==200
assert gerar([[aid,pid,fid]]).status_code==409
assert gerar([[aid,bid,fid]]).status_code==200
assert gerar([[aid,pid],[bid,fid]]).status_code==200
assert gerar([[pid]],"individual").status_code==200 # individual lists are not pair assignments
# Both pilots apply the same server validation (negative IDs only, no real writes).
r=m.post("/api/nao-em-casa/piloto",json={"modo":"duplas","grupos":[{"ids":[-pid,-fid]}],"limite":2,"territorios":[1]})
assert r.status_code==400 and "A2" in r.json["erro"]
r=m.post("/api/nao-em-casa/piloto",json={"modo":"duplas","grupos":[{"ids":[-fid,-fid2]}],"limite":2,"territorios":[1]})
assert r.status_code==200,r.json
assert not m.get("/api/nao-em-casa/gestao").json["listas"]
matrix={1:{"vinculo":"sarandi","grupo":"H","faixa":"Adulto"},
        2:{"vinculo":"publicador","grupo":"H","faixa":"Adulto"},
        3:{"vinculo":"fora","grupo":"H","faixa":"Adulto"},
        4:{"vinculo":"publicador","grupo":"H","faixa":"Adulto"},
        5:{"vinculo":"sarandi","grupo":"H","faixa":"Adulto"},
        6:{"vinculo":"fora","grupo":"H","faixa":"Adulto"}}
for ids in ((1,5),(1,3),(3,6),(2,4),(1,2),(1,5,3),(1,3,6),(2,4,1)):
    designacao.validar_grupos([{"ids":list(ids)}],ids,matrix)
for ids in ((2,3),(1,2,3),(2,3,6),(3,)):
    try:designacao.validar_grupos([{"ids":list(ids)}],ids,matrix)
    except ValueError:pass
    else:raise AssertionError(ids)
# Dashboard keeps local participants (with and without A2) distinct from guests
# and unknown links, without counting repeat visits as new people.
dash_day=app.hoje_pt()
with closing(app.db()) as c,c:
    for n,(person,name) in enumerate(((aid,"Volunteer"),(pid,"Local"),(fid,"Guest"),(uid,"Unknown"),(pid,"Local"))):
        c.execute("INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id) VALUES(?,?,?,'Rua Dashboard QA',?,'nc',0,2,1,?,1)",(dash_day,"09:00",name,str(100+n),person))
query={"de":dash_day,"ate":dash_day,"cong":1,"territorio":2}
expected=dict(participantes=4,tentativas=5,voluntarios=2,convidados=1,sem_vinculo=1)
dash=m.get("/api/dashboard",query_string=query).json
for item in (dash["resumo"],dash["dias"][0]):
    assert {k:item[k] for k in expected}==expected,item
for bucket, names in (("voluntarios",{"Volunteer","Local"}),("convidados",{"Guest"}),("sem_vinculo",{"Unknown"})):
    detail=m.get("/api/dashboard",query_string={**query,"detalhe":bucket}).json
    assert detail["total"]==len(names) and {x["titulo"] for x in detail["itens"]}==names,detail
    if bucket=="voluntarios":
        assert {x["vinculo"] for x in detail["itens"]}=={"Publicador local"}
        assert next(x["quantidade"] for x in detail["itens"] if x["titulo"]=="Local")==2
print("A2_DASHBOARD_OK: 4 people, 5 attempts, 2 locals, 1 guest, 1 unknown")
print("A2_API_OK: classification, role permissions, partial preview, send, swaps, NC and pilot")

if "--ui" in __import__("sys").argv:
    from threading import Thread
    from werkzeug.serving import make_server
    from playwright.sync_api import sync_playwright,expect
    post("encerrar","nc")
    server=make_server("127.0.0.1",0,app.app,threaded=True)
    Thread(target=server.serve_forever,daemon=True).start()
    url=f"http://127.0.0.1:{server.server_port}"
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",headless=True)
        for w in (320,390,1024):
            ctx=browser.new_context(viewport={"width":w,"height":844},service_workers="block")
            assert ctx.request.post(url+"/api/entrar",data={"nome":"Master A2","senha":"1234"}).ok
            post("iniciar")
            for i in (aid,pid,fid,uid):post("presenca",usuario=i,presente=True)
            pg=ctx.new_page();errors=[];pg.on("pageerror",lambda e:errors.append(str(e)))
            pg.goto(url+"/#/designacao")
            pg.locator("#des-gerenciar").click()
            if not pg.locator("[data-pres-id]").first.is_visible():pg.locator("[data-pres-toggle]").click()
            expect(pg.locator("#des-presenca-lista")).to_contain_text("Voluntário (A2 Aprovada)")
            expect(pg.locator("#des-presenca-lista")).to_contain_text("Publicador (sem A2)")
            pg.get_by_role("button",name="Continuar",exact=True).click()
            pg.get_by_role("button",name="Somente duplas").click()
            pg.get_by_role("button",name="Gerar designação",exact=True).click()
            expect(pg.locator(".des-piloto-resumo")).to_contain_text("Conferir designação")
            expect(pg.locator(".des-piloto-alerta")).to_contain_text("presente(s) sem dupla")
            st=m.get("/api/saidas/designacao").json["turno"]
            assert {frozenset(g["ids"]) for g in st["grupos"]}=={frozenset((aid,fid)),frozenset((pid,))}
            assert not st["recebidas"] and len(st["presentes"])==4
            assert not errors,errors
            assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            post("encerrar")
            post("iniciar","nc")
            for i in (aid,pid,fid,uid):post("presenca","nc",usuario=i,presente=True)
            pg.goto(url+"/#/nao-em-casa")
            pg.get_by_role("button",name="Gerenciar listas").click()
            pg.get_by_role("button",name="Continuar",exact=True).click()
            pg.get_by_role("button",name="Gerar listas",exact=True).click()
            expect(pg.get_by_text("presente(s) sem dupla compatível",exact=False)).to_be_visible()
            assert not errors,errors
            assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            post("encerrar","nc")
            pg.goto(url+"/#/dashboard")
            pg.locator("#d-hoje").click()
            pg.locator("#d-terr").select_option("2")
            expect(pg.locator('[data-indicador="participantes"] b')).to_have_text("4")
            expect(pg.locator('[data-indicador="voluntarios"]')).to_contain_text("Publicadores locais")
            for k,n in expected.items():
                expect(pg.locator(f'[data-indicador="{k}"] b')).to_have_text(str(n))
            expect(pg.locator("#g-part + .dash-legenda")).to_contain_text("Publicadores locais")
            expect(pg.locator("#g-part .b1")).to_have_attribute("title",__import__("re").compile(r": 2$"))
            expect(pg.locator("#g-part .b2")).to_have_attribute("title",__import__("re").compile(r": 1$"))
            expect(pg.locator("#d-tabela tfoot [data-rot='Publicadores locais']")).to_have_text("2")
            pg.locator('[data-indicador="voluntarios"]').click()
            expect(pg.locator("#d-detalhe .dash-detalhe-lista li")).to_have_count(2)
            expect(pg.locator("#d-detalhe .dash-detalhe-lista")).to_contain_text("Local")
            pg.locator("#d-detalhe").get_by_role("button",name="Fechar").click()
            assert not errors,errors
            ctx.close()
        browser.close()
    server.shutdown()
    print("A2_UI_OK: 320, 390 and 1024px, real workflows and pending warning")
