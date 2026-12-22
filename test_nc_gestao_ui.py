"""Gestão e recebimento de listas: base isolada, sem dados reais."""
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from threading import Thread
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server


def run():
    with TemporaryDirectory(prefix="anotar-nc-gestao-") as tmp:
        os.environ["DB_PATH"]=str(Path(tmp)/"teste.sqlite")
        import app
        base="/api/nao-em-casa"
        with closing(app.db()) as c,c:
            beta=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES ('Beta NC','beta nc',0)").lastrowid
        def conta(nome,perfil,cid=1):
            u=app.salvar_usuario(nome,"","senha123",perfil,cid)
            cl=app.app.test_client()
            assert cl.post("/api/entrar",json={"nome":nome,"senha":"senha123"}).status_code==200
            return cl,u["id"]
        master,_=conta("Master NC Gestão","master")
        lider,uid_lider=conta("Dirigente Nome Bem Comprido Para Testar","dirigente")
        pub,uid_pub=conta("Ana NC","publicador")
        admin,uid_admin=conta("Admin NC","admin")
        fora,uid_fora=conta("Outro NC","dirigente",beta)
        with closing(app.db()) as c,c:
            pendente=app.inserir_usuario(c,"Convidado Pendente NC","","","publicador","",1)["id"]
            for ix,uid in enumerate([uid_lider,uid_pub,uid_admin,uid_lider,uid_pub,uid_admin,uid_pub,uid_pub],1):
                c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
                    VALUES(?,'08:00','Fictício','Rua Teste',?,'nc',0,'1',1,?,1)""",(app.hoje_pt(),str(100+ix),uid))
            estrangeira=c.execute("INSERT INTO nc_listas(cong,usuario,nome,criada,expira,limite) VALUES(?,?,?,?,?,?)",(beta,uid_fora,"Outra",time.time(),time.time()+7200,1)).lastrowid
        def enviar(cl,ids,conf=True):
            return cl.post(base+"/listas/enviar-anotar",json={"listas":ids,"confirmar":conf})
        req={"usuarios":[uid_lider,uid_pub,pendente],"limite":1,"territorio":1,"horas":4}
        previa=master.post(base+"/gerar",json=req).json["listas"]
        listas={str(l["usuario"]):[{"local":a["local"],"origem":a["origem"]} for a in l["casas"]] for l in previa}
        r=master.post(base+"/gerar",json=dict(req,listas=listas))
        assert r.status_code==201,r.json
        ids=r.json["listas"]
        assert len(ids)==3
        ids_por_usuario=dict(zip(req["usuarios"],ids))
        assert lider.get(base+"/minhas").json=={"listas":[]}
        assert pub.get(base+"/minhas").json=={"listas":[]}
        assert enviar(pub,ids).status_code==403
        assert enviar(master,ids,False).status_code==400
        assert enviar(lider,ids+[estrangeira]).status_code==404
        assert enviar(fora,ids).status_code==404
        assert lider.get(base+"/minhas").json=={"listas":[]}
        assert pub.get(base+"/minhas").json=={"listas":[]}

        server=make_server("127.0.0.1",0,app.app,threaded=True)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        url=f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="msedge",headless=True)
                for w in (320,390,1024):
                    ctx=browser.new_context(viewport={"width":w,"height":850},is_mobile=w<400,has_touch=w<400,service_workers="block")
                    p=ctx.new_page();p.set_default_timeout(8000)
                    assert p.request.post(url+"/api/entrar",data={"nome":"Master NC Gestão","senha":"senha123"}).ok
                    p.goto(url); p.locator('#tabs [data-p="nao-em-casa"]').click()
                    cards=p.locator("#nc-app .nc-card").filter(has=p.locator(".nc-top"))
                    expect(cards).to_have_count(3)
                    expect(p.get_by_role("button",name="Enviar todas pelo Anotar")).to_be_enabled()
                    assert p.evaluate("""() => {
                        const cards=[...document.querySelectorAll('#nc-app .nc-card')].filter(c=>c.querySelector('.nc-top'));
                        return cards.every(c=>{
                          const h=c.querySelector('.nc-top h4').getBoundingClientRect(), a=c.querySelector('.nc-icones').getBoundingClientRect(), b=c.querySelector('.nc-top').getBoundingClientRect();
                          return a.top>=h.bottom && Math.abs(a.right-b.right)<2 && c.querySelectorAll('.nc-icones button').length===3;
                        }) && document.documentElement.scrollWidth<=innerWidth;
                    }""")
                    p.locator(".nc-lista-presentes label").filter(has_text="Ana NC").locator("input").check()
                    p.locator(".nc-lista-presentes label").filter(has_text="Dirigente Nome").locator("input").check()
                    p.get_by_role("button",name="Gerar prévia").click()
                    pessoas=p.locator(".nc-previa-pessoa")
                    expect(pessoas).to_have_count(2)
                    assert pessoas.evaluate_all("ns=>ns.every(e=>!e.open)")
                    assert pessoas.evaluate_all("""ns=>ns.every(e=>{
                        const a=e.querySelector('.nc-previa-nome').getBoundingClientRect(), b=e.querySelector('.nc-previa-quantidade').getBoundingClientRect(), c=e.querySelector('summary').getBoundingClientRect();
                        return a.right<=b.left+1 && Math.abs(b.right-c.right)<2;
                    })""")
                    pessoas.first.locator("summary").click()
                    expect(pessoas.first).to_have_js_property("open",True)
                    expect(pessoas.last).to_have_js_property("open",False)
                    if w==1024:
                        p.get_by_role("button",name="Enviar todas pelo Anotar").click()
                        dlg=p.locator("dialog.nc-modal[open]")
                        expect(dlg).to_contain_text("2 lista(s)")
                        expect(dlg).to_contain_text("1 sem acesso ativo")
                        dlg.get_by_role("button",name="Enviar",exact=True).click()
                        expect(dlg).to_be_hidden()
                        expect(cards.locator(".nc-app-enviado")).to_have_count(2)
                        expect(p.get_by_role("button",name="Enviar todas pelo Anotar")).to_be_disabled()
                    ctx.close()

                # O dirigente recebe no modo pessoal e alterna sem misturar a gestão.
                ctx=browser.new_context(viewport={"width":390,"height":850},is_mobile=True,has_touch=True,service_workers="block")
                p=ctx.new_page();p.set_default_timeout(8000)
                assert p.request.post(url+"/api/entrar",data={"nome":"Dirigente Nome Bem Comprido Para Testar","senha":"senha123"}).ok
                p.goto(url);p.locator('#tabs [data-p="nao-em-casa"]').click()
                expect(p.get_by_role("button",name="Minhas listas",exact=True)).to_have_attribute("aria-pressed","true")
                expect(p.get_by_role("heading",name="Minha lista",exact=True)).to_be_visible()
                expect(p.get_by_role("heading",name="Listas do turno")).to_have_count(0)
                p.get_by_role("button",name="Gerenciar listas").click()
                expect(p.get_by_role("heading",name="Listas do turno")).to_be_visible()
                expect(p.get_by_role("heading",name="Minha lista",exact=True)).to_have_count(0)
                p.get_by_role("button",name="Minhas listas",exact=True).click()
                expect(p.get_by_role("heading",name="Minha lista",exact=True)).to_be_visible()
                ctx.close();browser.close()
        finally:
            server.shutdown();thread.join(timeout=5)

        assert [l["id"] for l in lider.get(base+"/minhas").json["listas"]]==[ids_por_usuario[uid_lider]]
        assert [l["id"] for l in pub.get(base+"/minhas").json["listas"]]==[ids_por_usuario[uid_pub]]
        assert fora.get(base+"/minhas").json=={"listas":[]}
        r=enviar(admin,ids)
        assert r.status_code==200 and r.json==dict(ok=True,enviadas=0,ja_enviadas=2,sem_acesso=1,encerradas=0),r.json
        assert master.post(base+f"/listas/{ids[0]}",json={"acao":"encerrar"}).status_code==200
        assert enviar(admin,ids).json["encerradas"]==1
        assert lider.get(base+"/minhas").json=={"listas":[]}
        print("GESTAO_NC_LOTE_E_VISOES_320_390_1024_OK")

if __name__=="__main__":
    run()
