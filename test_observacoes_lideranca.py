"""Observações de visitas: visibilidade da liderança e edição sem perder dados anteriores."""
import os
from tempfile import TemporaryDirectory
from pathlib import Path
from contextlib import closing
from threading import Thread

def run():
    with TemporaryDirectory(prefix="obs-lideranca-") as t:
        os.environ["DB_PATH"]=str(Path(t)/"isolada.db")
        import app
        with closing(app.db()) as c,c:
            cid=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES ('Outra QA','outra qa',0)").lastrowid
        def conta(n,p,cong=1):
            assert app.salvar_usuario(n,"","9876",p,cong)
            cl=app.app.test_client()
            assert cl.post("/api/entrar",json={"nome":n,"senha":"9876"}).status_code==200
            return cl
        master=conta("Master Obs QA","master")
        dirigente=conta("Dirigente Obs QA","dirigente")
        admin=conta("Admin Obs QA","admin")
        autor=conta("Autor Obs QA","publicador")
        outro=conta("Outro Obs QA","publicador")
        estrangeiro=conta("Dirigente Outra QA","dirigente",cid)
        texto="Observação sintética da revisita"
        v={"data":app.hoje_pt(),"hora":"09:00","endereco":"Rua Ficticia Obs","numero":"101","territorio":"4","resultado":"re","obs":texto}
        r=autor.post("/api/visitas",json=v);assert r.status_code==201,r.json
        vid=r.json["id"];rota=f"/api/visitas/{vid}"
        with closing(app.db()) as c:
            row=c.execute("SELECT obs,acomp_id FROM visitas WHERE id=?",(vid,)).fetchone()
            assert row["obs"]==texto and row["acomp_id"]
            aid=row["acomp_id"]
        retorno=autor.post(f"/api/acompanhamentos/{aid}/retorno-campanha",json={"chave":"qa-obs-retorno-1","resultado":"remarcar","obs":"Observação do retorno"})
        assert retorno.status_code==201,retorno.json
        rid=retorno.json["id"]
        def tentativa(c,meu=False,id=vid):
            a=c.get("/api/visitas?agrupar=1&unificado=1&periodo=campanha"+("&aparelho=qa" if meu else ""))
            assert a.status_code==200
            return next(t for x in a.json for t in x["tentativas"] if t["id"]==id)
        assert tentativa(autor,True)["obs"]==texto
        for c in (master,dirigente,admin):
            assert tentativa(c)["obs"]==texto
            r=tentativa(c,id=rid)
            assert r["obs"]=="Observação do retorno" and r["retorno_opcao"]=="remarcar"
            assert c.get(f"/api/acompanhamentos/{aid}").status_code==404  # não ganhou acesso à ficha pessoal
            assert next(t for t in c.get("/api/visitas").json if t["id"]==vid)["obs"]==texto
        assert outro.get("/api/visitas?agrupar=1").status_code==403
        assert not outro.get("/api/visitas?agrupar=1&aparelho=qa").json
        assert not estrangeiro.get("/api/visitas?agrupar=1").json
        assert master.post("/api/congregacao/selecionar",json={"id":cid}).status_code==200
        assert not master.get("/api/visitas?agrupar=1").json
        assert master.post("/api/congregacao/selecionar",json={"id":1}).status_code==200
        edit={**v,"so_tentativa":True,"confirmar":True}
        for c in (outro,estrangeiro,admin):
            assert c.put(rota,json={**edit,"obs":"não permitido","obs_anterior":texto}).status_code==404
        # Cliente antigo com campo vazio não consegue perder o texto real mesmo se confirmar.
        r=master.put(rota,json={**edit,"obs":""})
        assert r.status_code==409 and r.json["recarregar"] and tentativa(master)["obs"]==texto
        # Se o campo não vier no pedido, preserva-o.
        sem_obs=dict(edit);sem_obs.pop("obs")
        assert master.put(rota,json=sem_obs).status_code==200 and tentativa(master)["obs"]==texto
        # Concorrência: o autor pode alterar o próprio texto, mas editor desatualizado não o sobrescreve.
        assert autor.put(rota,json={**edit,"obs_anterior":texto,"obs":"Alteração pelo publicador"}).status_code==200
        r=dirigente.put(rota,json={**edit,"obs_anterior":texto,"obs":""})
        assert r.status_code==409 and r.json["recarregar"]
        assert tentativa(master)["obs"]=="Alteração pelo publicador"
        # Editor atualizado pode corrigir ou remover intencionalmente.
        assert dirigente.put(rota,json={**edit,"obs_anterior":"Alteração pelo publicador","obs":"Revisão dirigente"}).status_code==200
        assert tentativa(autor,True)["obs"]=="Revisão dirigente"
        assert master.put(rota,json={**edit,"obs_anterior":"Revisão dirigente","obs":""}).status_code==200
        assert tentativa(master)["obs"]==""
        # UI: publicador abre o próprio histórico, altera observações, liderança vê após a atualização.
        from playwright.sync_api import sync_playwright,expect
        from werkzeug.serving import make_server
        srv=make_server("127.0.0.1",0,app.app,threaded=True)
        Thread(target=srv.serve_forever,daemon=True).start()
        url=f"http://127.0.0.1:{srv.server_port}"
        try:
            with sync_playwright() as pw:
                b=pw.chromium.launch(channel="msedge",headless=True)
                for nome in ("Autor Obs QA","Master Obs QA","Dirigente Obs QA","Admin Obs QA"):
                    ctx=b.new_context(viewport={"width":390,"height":820},is_mobile=True,has_touch=True)
                    page=ctx.new_page();page.set_default_timeout(12000);errors=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    assert page.request.post(url+"/api/entrar",data={"nome":nome,"senha":"9876"}).ok
                    page.goto(url,wait_until="domcontentloaded")
                    if nome.startswith("Autor"):
                        page.locator("#tabs button[data-p=meus]").click()
                    else:
                        page.locator("#tabs button[data-p=registros]").click()
                        page.locator("#lista details.dia > summary").first.click()
                    card=page.locator("article").filter(has_text="Rua Ficticia Obs").first
                    expect(card).to_be_visible()
                    card.locator(".v2-history summary").click()
                    expect(card).to_contain_text("Observação do retorno")
                    if nome.startswith("Autor"):
                        evento=card.locator(".v2-history li").filter(has_text="Observação do retorno").first
                        evento.get_by_role("button",name="Editar tentativa").first.click()
                        modal=page.locator("#ficha")
                        expect(modal.locator("#v2-ed-obs")).to_have_value("Observação do retorno")
                        modal.locator("#v2-ed-obs").fill("Observação do retorno editada no celular")
                        modal.get_by_role("button",name="Salvar correção",exact=True).click()
                        expect(modal).to_be_hidden()
                        expect(card).to_contain_text("Observação do retorno editada no celular")
                    else:
                        expect(card).to_contain_text("Observação do retorno editada no celular")
                    assert not errors,errors
                    ctx.close()
                b.close()
        finally:srv.shutdown()
    print("OBS_LIDERANCA_PUBLICADOR_CONCORRENCIA_UI_OK")
if __name__=="__main__":run()
