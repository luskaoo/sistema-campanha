"""Registration with optional pairing classification and optional invite; fake data only."""
import os, sys, tempfile
from pathlib import Path
from contextlib import closing

tmp=tempfile.TemporaryDirectory()
os.environ["DB_PATH"]=str(Path(tmp.name)/"fake.db")
import app
def conta(nome,tipo,cid=1):
    u=app.salvar_usuario(nome,"","9876",tipo,cid)
    c=app.app.test_client()
    assert c.post("/api/entrar",json=dict(nome=nome,senha="9876")).status_code==200
    return c,u["id"]
m,mid=conta("Master Cadastro Qa","master")
d,did=conta("Dirigente Cadastro Qa","dirigente")
a,aid=conta("Admin Cadastro Qa","admin")
p,pid=conta("Publicador Cadastro Qa","publicador")
base=dict(tipo="publicador",vinculo="sarandi",classificacao=dict(grupo="M",faixa="Adulto"),gerar_link=False)
r=m.post("/api/convites",json=dict(base,nome="Sem Link Qa"))
assert r.status_code==201 and r.json["convite_gerado"] is False and "token" not in r.json
uid=r.json["id"]
with closing(app.db()) as c:
    assert c.execute("SELECT senha,ativo,vinculo FROM usuarios WHERE id=?",(uid,)).fetchone()[:]==("",1,"sarandi")
    assert c.execute("SELECT count(*) FROM convites WHERE usuario_id=?",(uid,)).fetchone()[0]==0
u=next(x for x in m.get("/api/usuarios?escopo=atual").json if x["id"]==uid)
assert u["situacao"]=="pendente" and u["convite_ate"] is None and u["classificacao"]==dict(grupo="M",faixa="Adulto",completa=True)
for tipo in ("designacao","nc"):
    pessoa=next(x for x in m.get("/api/saidas/"+tipo).json["pessoas"] if x["id"]==uid)
    assert pessoa["grupo"]=="M" and pessoa["faixa"]=="Adulto" and not pessoa["entra"]
assert app.app.test_client().post("/api/entrar",json=dict(nome="Sem Link Qa",senha="9876")).status_code!=200
assert m.post("/api/convites",json=dict(base,nome="Sem Link Qa")).status_code==409
for n,extra in enumerate((dict(classificacao=dict(grupo="M",faixa="")),dict(classificacao=dict(grupo="X",faixa="Adulto")),dict(gerar_link="false"),dict(classificacao=None))):
    assert m.post("/api/convites",json=dict(base,**extra,nome=f"Invalido {n}")).status_code==400
    with closing(app.db()) as c:
        assert c.execute("SELECT count(*) FROM usuarios WHERE nome=?",(f"Invalido {n}",)).fetchone()[0]==0
assert d.post("/api/convites",json=dict(base,nome="A2 Nao Autorizada")).status_code==400
assert p.post("/api/convites",json=dict(base,nome="Acesso Indevido")).status_code==403
for cli,nome in ((a,"Registro Admin"),(d,"Registro Dirigente")):
    r=cli.post("/api/convites",json=dict(nome=nome,tipo="publicador",gerar_link=False,classificacao=dict(grupo="H",faixa="Jovem adulto")))
    assert r.status_code==201 and "token" not in r.json
    with closing(app.db()) as c:
        assert c.execute("SELECT vinculo FROM usuarios WHERE id=?",(r.json["id"],)).fetchone()[0]==""
# Both pending users can be assigned as a valid group; no invitation required.
guest=m.post("/api/convites",json=dict(base,nome="Convidada Sem Link",vinculo="fora"))
assert guest.status_code==201 and "token" not in guest.json
gid=guest.json["id"]
def saida(acao,**j):
    st=m.get("/api/saidas/designacao").json
    result=m.post("/api/saidas/designacao",json=dict(acao=acao,id=st["id"],rev=st["rev"],**j))
    assert result.status_code==200,(acao,result.status_code,result.json)
    return result.json
saida("iniciar")
for person in (uid,gid):saida("presenca",usuario=person,presente=True)
saida("previa",grupos=[dict(ids=[uid,gid],quadras=[])],config={})
saida("enviar",usuarios=[uid,gid],somente_pares=True)
assert m.get("/api/saidas/designacao").json["turno"]["grupos"][0]["ids"]==[uid,gid]
saida("encerrar")
# A user without access can have a visit recorded and filtered by leadership.
v=d.post("/api/visitas",json=dict(data="2026-12-29",hora="09:15",endereco="Rua QA Cadastro",numero="12",territorio="1",resultado="nc",em_nome=f"id:{uid}"))
assert v.status_code==201,(v.status_code,v.json)
vid=v.json["id"]
for cli in (m,d,a):
    assert f"id:{uid}" in {x["valor"] for x in cli.get("/api/publicadores").json}
    assert [x["id"] for x in cli.get("/api/visitas",query_string=dict(publicador=f"id:{uid}")).json]==[vid]
assert f"id:{uid}" not in {x["valor"] for x in p.get("/api/publicadores").json}
link=m.post(f"/api/usuarios/{uid}/convite",json={})
assert link.status_code==201 and link.json["token"]
assert app.app.test_client().post("/api/convite/aceitar",json=dict(token=link.json["token"],senha="9876",confirmacao="9876")).status_code==201
# Access activation preserves ID and all previously recorded visits.
assert f"id:{uid}" in {x["valor"] for x in d.get("/api/publicadores").json}
assert [x["id"] for x in d.get("/api/visitas",query_string=dict(publicador=f"id:{uid}")).json]==[vid]
with closing(app.db()) as c:
    assert c.execute("SELECT usuario_id FROM visitas WHERE id=?",(vid,)).fetchone()[0]==uid
# Legacy clients and the ordinary create-with-link path remain compatible.
r=m.post("/api/convites",json=dict(nome="Com Link Qa",tipo="publicador"))
assert r.status_code==201 and r.json["token"]
with closing(app.db()) as c:
    assert c.execute("SELECT count(*) FROM convites WHERE usuario_id=?",(r.json["id"],)).fetchone()[0]==1
print("CADASTRO_SEM_LINK_API_OK: no token, same user, later invite, classification, role guards")

if "--ui" in sys.argv:
    from threading import Thread
    from werkzeug.serving import make_server
    from playwright.sync_api import sync_playwright,expect
    srv=make_server("127.0.0.1",0,app.app,threaded=True)
    Thread(target=srv.serve_forever,daemon=True).start()
    url=f"http://127.0.0.1:{srv.server_port}"
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel="msedge",headless=True)
            for w in (320,390,1024):
                ctx=browser.new_context(viewport={"width":w,"height":844},service_workers="block")
                assert ctx.request.post(url+"/api/entrar",data={"nome":"Master Cadastro Qa","senha":"9876"}).ok
                pg=ctx.new_page();errors=[];pg.on("pageerror",lambda e:errors.append(str(e)))
                pg.goto(url+"/#/registro")
                pg.locator("#tab-mais").click()
                pg.locator('#mais-abas [data-p="usuarios"]').click()
                expect(pg.locator("#usuarios-lista")).to_be_visible()
                pg.locator("#novo-card > summary").click()
                nome=f"Cadastro Sem Link {w}"
                pg.locator("#u-nome").fill(nome)
                pg.locator("#u-vinculo").select_option("sarandi")
                pg.locator("#u-grupo").select_option("H")
                pg.locator("#u-faixa").select_option("Adulto")
                expect(pg.locator("#u-gerar-link")).to_be_checked()
                pg.locator("#u-gerar-link").uncheck()
                expect(pg.locator("#u-salvar")).to_have_text("Cadastrar sem link")
                assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                pg.locator("#u-salvar").click()
                expect(pg.locator("#usuarios-lista")).to_contain_text(nome)
                expect(pg.locator("#convite-pronto")).to_be_hidden()
                expect(pg.locator("#convite-link")).to_have_value("")
                row=pg.locator("#usuarios-lista tr").filter(has_text=nome)
                expect(row).to_contain_text("Homem")
                expect(row).to_contain_text("Adulto")
                expect(row).to_contain_text("Sem acesso")
                u=next(x for x in m.get("/api/usuarios?escopo=atual").json if x["nome"]==nome)
                assert u["convite_ate"] is None
                row.get_by_role("button",name=f"Abrir convite de {nome}").click()
                pg.locator("#ficha").get_by_role("button",name="Gerar convite",exact=True).click()
                expect(pg.locator("#u-convite-link")).to_be_visible()
                pg.locator("#ficha").get_by_role("button",name="Fechar").click()
                pg.locator("#novo-card > summary").click()
                expect(pg.locator("#u-gerar-link")).to_be_checked()
                pg.locator("#u-nome").fill(f"Cadastro Com Link {w}")
                pg.locator("#u-vinculo").select_option("publicador")
                pg.locator("#u-grupo").select_option("M")
                pg.locator("#u-faixa").select_option("Adolescente")
                pg.locator("#u-salvar").click()
                expect(pg.locator("#convite-pronto")).to_be_visible()
                assert "#convite=" in pg.locator("#convite-link").input_value()
                expect(pg.locator("#usuarios-lista")).to_contain_text(f"Cadastro Com Link {w}")
                assert not errors,errors
                ctx.close()
            browser.close()
    finally:
        srv.shutdown()
    print("CADASTRO_SEM_LINK_UI_OK: 320, 390, 1024; create without or with link, generate later")
