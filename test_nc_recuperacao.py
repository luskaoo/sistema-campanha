"""Recuperação da fila NC em interface móvel; usa somente banco fictício."""
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from threading import Thread
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

def run():
    with TemporaryDirectory(prefix="nc-recuperar-") as tmp:
        os.environ["DB_PATH"]=str(Path(tmp)/"isolado.sqlite")
        import app
        base="/api/nao-em-casa"
        def conta(nome,perfil):
            uid=app.salvar_usuario(nome,"","1234",perfil,1)["id"]
            cl=app.app.test_client()
            assert cl.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200
            return cl,uid
        master,_=conta("Master Recuperação QA","master")
        pub,uid=conta("Autor Recuperação QA","publicador")
        outro,oid=conta("Outro Recuperação QA","publicador")
        with closing(app.db()) as c,c:
            for n in ("101","102"):
                c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
                    VALUES(?,'08:00','QA','Rua Fictícia Recuperar',?,'nc',0,'4',1,?,1)""",(app.hoje_pt(),n,uid))
        req={"usuarios":[uid],"limite":2,"territorio":4,"horas":4}
        p=master.post(base+"/gerar",json=req).json
        dados={str(uid):[{k:a[k] for k in ("local","origem")} for a in p["listas"][0]["casas"]]}
        lid=master.post(base+"/gerar",json=dict(req,listas=dados)).json["listas"][0]
        assert master.post(base+f"/listas/{lid}",json={"acao":"anotar"}).status_code==200
        casas={a["numero"]:a["id"] for a in pub.get(base+"/minhas").json["listas"][0]["casas"]}
        srv=make_server("127.0.0.1",0,app.app,threaded=True)
        Thread(target=srv.serve_forever,daemon=True).start()
        url=f"http://127.0.0.1:{srv.server_port}"
        try:
            with sync_playwright() as pw:
                b=pw.chromium.launch(channel="msedge",headless=True)
                ctx=b.new_context(viewport={"width":320,"height":850},is_mobile=True,has_touch=True,service_workers="block")
                page=ctx.new_page()
                page.set_default_timeout(8000)
                def entrar(nome):
                    assert page.request.post(url+"/api/entrar",data={"nome":nome,"senha":"1234"}).ok
                    page.goto(url)
                    (page.locator('#tabs [data-p="nao-em-casa"]').click() if page.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (page.locator("#tab-mais").click(),page.locator('#mais-abas [data-p="nao-em-casa"]').click()))
                entrar("Autor Recuperação QA")
                expect(page.locator("#nc-app .nc-casa").filter(has_text="101")).to_be_visible()
                key=f"anotar-nc:conta:1:{uid}:fila"
                def rejeitar(route):
                    route.fulfill(status=409,json={"erro":"Já existe outro resultado."})
                page.route("**/api/nao-em-casa/minhas/*",rejeitar)
                page.locator("#nc-app .nc-casa").filter(has_text="101").locator(".nc-ausente").click()
                page.locator("dialog.nc-modal[open]").get_by_role("button",name="Confirmar",exact=True).click()
                rec=page.locator(".nc-recuperacao")
                expect(rec).to_contain_text("Rua Fictícia Recuperar, 101")
                expect(rec).to_contain_text("Não enviado: Já existe outro resultado.")
                assert page.evaluate("(k)=>JSON.parse(localStorage.getItem(k)).length",key)==1
                # Preserve the failed item even if the list is gone from the server, then reload.
                page.route("**/api/nao-em-casa/minhas",lambda route:route.fulfill(status=200,json={"listas":[]}))
                page.reload();(page.locator('#tabs [data-p="nao-em-casa"]').click() if page.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (page.locator("#tab-mais").click(),page.locator('#mais-abas [data-p="nao-em-casa"]').click()))
                expect(rec).to_contain_text("Rua Fictícia Recuperar, 101")
                expect(rec).to_contain_text("Tentativa 1")
                rec.get_by_role("button",name="Ver relatório").click()
                dlg=page.locator("dialog.nc-modal[open]")
                report=dlg.get_by_role("textbox").input_value()
                assert "Rua Fictícia Recuperar, 101" in report and "Já existe outro resultado" in report
                assert "token" not in report
                dlg.get_by_role("button",name="Fechar").click()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                # User can consciously remove after review, but dismissing confirmation does not lose data.
                rec.get_by_role("button",name="Remover após conferência").click()
                expect(dlg).to_contain_text("Isso não altera registros no servidor")
                dlg.get_by_role("button",name="Fechar").click()
                assert page.evaluate("(k)=>JSON.parse(localStorage.getItem(k)).length",key)==1
                # Another account in the same browser must never see the previous account's queue.
                page.unroute("**/api/nao-em-casa/minhas")
                entrar("Outro Recuperação QA")
                expect(page.get_by_text("Nenhuma lista ativa.")).to_be_visible()
                expect(rec).to_have_count(0)
                entrar("Autor Recuperação QA")
                expect(rec).to_contain_text("Rua Fictícia Recuperar, 101")
                # Manual retry sends exactly once; the prior simulated rejection did not touch the server.
                page.unroute("**/api/nao-em-casa/minhas/*")
                rec.get_by_role("button",name="Sincronizar anotações").click()
                expect(rec).to_have_count(0)
                with closing(app.db()) as c:
                    assert c.execute("SELECT COUNT(*) FROM nc_retornos WHERE casa=?",(casas["101"],)).fetchone()[0]==1
                # Legacy queued rows with no address are enriched from the cached list before it is cleared.
                antigo={"lista":lid,"casa":casas["102"],"tentativa":1,"resultado":"atendeu","quando":int(time.time()*1000)}
                page.evaluate("([k,v])=>localStorage.setItem(k,JSON.stringify([v]))",[key,antigo])
                page.route("**/api/nao-em-casa/minhas/*",lambda route:route.fulfill(status=410,json={"erro":"Lista encerrada."}))
                page.route("**/api/nao-em-casa/minhas",lambda route:route.fulfill(status=200,json={"listas":[]}))
                page.reload();(page.locator('#tabs [data-p="nao-em-casa"]').click() if page.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (page.locator("#tab-mais").click(),page.locator('#mais-abas [data-p="nao-em-casa"]').click()))
                expect(rec).to_contain_text("Rua Fictícia Recuperar, 102")
                expect(rec).to_contain_text("Lista encerrada.")
                rec.get_by_role("button",name="Remover após conferência").click()
                dlg.get_by_role("button",name="Remover anotação",exact=True).click()
                expect(rec).to_have_count(0)
                with closing(app.db()) as c:
                    assert c.execute("SELECT COUNT(*) FROM nc_retornos WHERE casa=?",(casas["102"],)).fetchone()[0]==0
                ctx.close();b.close()
        finally:srv.shutdown()
    print("NC_RECUPERACAO_FILA_LEGADO_REJEICAO_CONTA_MOBILE_OK")

if __name__=="__main__":run()
