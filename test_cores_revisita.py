"""Cores de Atendeu e Revisita nas quatro telas, em base fictícia."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright, expect

def run():
    with TemporaryDirectory(prefix="anotar-cores-") as tmp:
        os.environ["DB_PATH"]=str(Path(tmp)/"qa.db")
        import app
        uid=app.salvar_usuario("Autor Cores QA","","1234","publicador",1)["id"]
        app.salvar_usuario("Master Cores QA","","1234","master",1)
        cl=app.app.test_client()
        assert cl.post("/api/entrar",json={"nome":"Autor Cores QA","senha":"1234"}).status_code==200
        for n,res in [(101,"conversa"),(102,"re"),(103,"nc")]:
            assert cl.post("/api/visitas",json=dict(data=app.hoje_pt(),hora="08:00",endereco="Rua Teste Cores",numero=str(n),territorio="4",resultado=res)).status_code==201
        m=app.app.test_client()
        assert m.post("/api/entrar",json={"nome":"Master Cores QA","senha":"1234"}).status_code==200
        x="/api/nao-em-casa";req=dict(usuarios=[uid],limite=5,territorio=4,horas=4)
        pre=m.post(x+"/gerar",json=req).json
        dados={str(uid):[{"local":c["local"],"origem":c["origem"]} for l in pre["listas"] for c in l["casas"]]}
        lid=m.post(x+"/gerar",json=dict(req,listas=dados)).json["listas"][0]
        assert m.post(x+f"/listas/{lid}",json={"acao":"anotar"}).status_code==200
        srv=make_server("127.0.0.1",0,app.app,threaded=True)
        Thread(target=srv.serve_forever,daemon=True).start()
        url=f"http://127.0.0.1:{srv.server_port}"
        def cor(l,c):
            expect(l).to_be_visible()
            expect(l).to_have_css("background-color",c)
        claro="rgb(230, 240, 251)";escuro="rgb(234, 220, 248)"
        try:
            with sync_playwright() as pw:
                b=pw.chromium.launch(channel="msedge",headless=True)
                for w in (320,390):
                    ctx=b.new_context(viewport={"width":w,"height":850},is_mobile=True,has_touch=True,service_workers="block")
                    p=ctx.new_page();p.set_default_timeout(7000)
                    assert p.request.post(url+"/api/entrar",data={"nome":"Autor Cores QA","senha":"1234"}).ok
                    p.goto(url)
                    p.locator("#v2-terr-opcoes [data-terr='4']").click()
                    p.locator("#v2-rua").fill("Rua Ficticia");p.locator("#v2-confirmar-rua").click()
                    cor(p.locator(".v2-resultados button.v2-conversa"),claro)
                    p.locator("#v2-numero").fill("400")
                    p.get_by_role("button",name="Outros resultados",exact=True).click()
                    cor(p.locator("#ficha").get_by_role("button",name="Revisita",exact=True),escuro)
                    p.locator("#ficha").get_by_role("button",name="Fechar").click()
                    p.locator('#tabs [data-p="meus"]').click()
                    for n,c in [(101,claro),(102,escuro)]:
                        card=p.locator(".v2-card-registro").filter(has_text=f"Rua Teste Cores, {n}")
                        cor(card.locator(".v2-situacao .v2-selo"),c)
                        card.locator(".v2-history summary").click()
                        cor(card.locator(".v2-evento .v2-selo").first,c)
                    card=p.locator(".v2-card-registro").filter(has_text="Rua Teste Cores, 102")
                    card.get_by_role("button",name="Registrar retorno").click()
                    cor(p.locator("#ficha").get_by_role("button",name="Remarcar",exact=True),escuro)
                    p.locator("#ficha").get_by_role("button",name="Fechar").click()
                    (p.locator('#tabs [data-p="nao-em-casa"]').click() if p.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (p.locator("#tab-mais").click(),p.locator('#mais-abas [data-p="nao-em-casa"]').click()))
                    card=p.locator(".nc-casa").filter(has_text="103")
                    card.locator(".nc-outro").click()
                    cor(p.locator("dialog.nc-modal[open]").get_by_role("button",name="Revisita",exact=True),escuro)
                    p.locator("dialog.nc-modal[open]").get_by_role("button",name="Fechar").click()
                    ctx.close()
                    ctx=b.new_context(viewport={"width":w,"height":850},is_mobile=True,has_touch=True,service_workers="block")
                    p=ctx.new_page();p.set_default_timeout(7000)
                    assert p.request.post(url+"/api/entrar",data={"nome":"Master Cores QA","senha":"1234"}).ok
                    p.goto(url);p.locator('#tabs [data-p="registros"]').click()
                    p.locator("#lista details.dia > summary").first.click()
                    for n,c in [(101,claro),(102,escuro)]:
                        card=p.locator(".v2-card-registro").filter(has_text=f"Rua Teste Cores, {n}")
                        cor(card.locator(".v2-situacao .v2-selo"),c)
                    card=p.locator(".v2-card-registro").filter(has_text="Rua Teste Cores, 102")
                    card.locator(".v2-history summary").click()
                    cor(card.locator(".v2-evento .v2-selo").first,escuro)
                    card.get_by_role("button",name="Editar tentativa").click()
                    p.locator("#ficha .v2-editor-resultados summary").click()
                    # O resultado atual realça a seleção com o roxo do texto.
                    cor(p.locator("#ficha").get_by_role("button",name="Revisita",exact=True),"rgb(86, 49, 130)")
                    cor(p.locator("#ficha").get_by_role("button",name="Atendeu",exact=True),claro)
                    p.locator("#ficha").get_by_role("button",name="Atendeu",exact=True).click()
                    p.locator("#ficha .v2-editor-resultados summary").click()
                    cor(p.locator("#ficha").get_by_role("button",name="Revisita",exact=True),escuro)
                    ctx.close()
                b.close()
        finally:srv.shutdown()
    print("CORES_REVISITA_ATENDEU_320_390_OK")

if __name__=="__main__":run()
