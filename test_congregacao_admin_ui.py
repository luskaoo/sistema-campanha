"""Master congregation selector belongs to Admin; use only a synthetic database."""
import os
from tempfile import TemporaryDirectory
from pathlib import Path
from contextlib import closing
from threading import Thread
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

with TemporaryDirectory(prefix="anotar-cong-admin-") as tmp:
    os.environ["DB_PATH"]=str(Path(tmp)/"fake.db")
    import app
    with closing(app.db()) as c,c:
        beta=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES('Congregacao Beta Qa','congregacao beta qa',0)").lastrowid
    for name,role,cid in (("Master Admin Qa","master",1),("Local Qa","publicador",1),("Beta Qa","publicador",beta),("Admin Local Qa","admin",1),("Dirigente Local Qa","dirigente",1)):
        assert app.salvar_usuario(name,"","9876",role,cid)
    with closing(app.db()) as c,c:
        for cid,nome,rua in ((1,"Local Qa","Rua Local Ficticia"),(beta,"Beta Qa","Rua Beta Ficticia")):
            uid=c.execute("SELECT id FROM usuarios WHERE nome=?",(nome,)).fetchone()[0]
            c.execute("INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id) VALUES(?, '09:00', ?, ?, '10', 'nc', 0, 1, 1, ?, ?)",(app.hoje_pt(),nome,rua,uid,cid))
    srv=make_server("127.0.0.1",0,app.app,threaded=True)
    Thread(target=srv.serve_forever,daemon=True).start()
    url=f"http://127.0.0.1:{srv.server_port}"
    def login(ctx,nome):
        assert ctx.request.post(url+"/api/entrar",data={"nome":nome,"senha":"9876"}).ok
    def team(ctx):
        return {p["nome"] for p in ctx.request.get(url+"/api/equipe").json()["contas"]}
    def conferir_escopo(ctx,atual,outra,rua,rua_outra):
        assert atual in team(ctx) and outra not in team(ctx)
        for tipo in ("designacao","nc"):
            nomes={x["nome"] for x in ctx.request.get(url+"/api/saidas/"+tipo).json()["pessoas"]}
            assert atual in nomes and outra not in nomes
        resposta=ctx.request.get(url+"/api/visitas")
        assert resposta.ok
        assert rua.lower() in resposta.text().lower() and rua_outra.lower() not in resposta.text().lower()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel="msedge",headless=True)
            for width in (320,390,1024):
                ctx=browser.new_context(viewport={"width":width,"height":844},service_workers="block")
                login(ctx,"Master Admin Qa")
                pg=ctx.new_page(); errors=[]; pg.on("pageerror",lambda e:errors.append(str(e)))
                pg.goto(url+"/#/registro")
                expect(pg.locator("#conta-nome")).to_have_text("Master Admin Qa")
                expect(pg.locator("header #cong-sel, #conta #cong-sel")).to_have_count(0)
                expect(pg.locator("#cong-sel")).to_be_hidden()
                pg.locator("#tab-mais").click()
                pg.locator('#mais-abas [data-p="admin"]').click()
                sel=pg.locator("#admin #cong-sel")
                expect(sel).to_be_visible()
                expect(sel).to_have_value("1")
                assert sel.evaluate("e=>e.getBoundingClientRect().right<=innerWidth&&e.getBoundingClientRect().left>=0")
                conferir_escopo(ctx,"Local Qa","Beta Qa","Rua Local Ficticia","Rua Beta Ficticia")
                with pg.expect_navigation():
                    sel.select_option(str(beta))
                expect(sel).to_have_value(str(beta));expect(sel).to_be_visible()
                expect(pg.locator("#cong-nome")).to_have_text("Congregacao Beta Qa")
                assert ctx.request.get(url+"/api/eu").json()["congregacao"]["id"]==beta
                conferir_escopo(ctx,"Beta Qa","Local Qa","Rua Beta Ficticia","Rua Local Ficticia")
                pg.locator("#tab-mais").click()
                pg.locator('#mais-abas [data-p="usuarios"]').click()
                expect(pg.locator("#usuarios-lista")).to_contain_text("Beta Qa")
                expect(pg.locator("#usuarios-lista")).not_to_contain_text("Local Qa")
                expect(sel).to_be_hidden()
                expect(pg.locator("#cong-nome")).to_have_text("Congregacao Beta Qa")
                pg.locator("#tab-mais").click()
                pg.locator('#mais-abas [data-p="admin"]').click()
                with pg.expect_navigation():
                    sel.select_option("1")
                expect(sel).to_have_value("1")
                conferir_escopo(ctx,"Local Qa","Beta Qa","Rua Local Ficticia","Rua Beta Ficticia")
                assert not errors,errors
                ctx.close()
            for name in ("Admin Local Qa","Dirigente Local Qa","Local Qa"):
                ctx=browser.new_context(viewport={"width":390,"height":844},service_workers="block")
                login(ctx,name)
                pg=ctx.new_page();pg.goto(url+"/#/admin")
                expect(pg.locator("#conta-nome")).to_have_text(name)
                expect(pg.locator("#cong-sel")).to_be_hidden()
                assert ctx.request.post(url+"/api/congregacao/selecionar",data={"id":beta}).status==403
                assert ctx.request.get(url+"/api/eu").json()["congregacao"]["id"]==1
                ctx.close()
            browser.close()
    finally:
        srv.shutdown()
print("CONGREGACAO_ADMIN_UI_OK: 320, 390, 1024; Master session scope, all other roles unchanged")
