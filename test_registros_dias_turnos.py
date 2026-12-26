"""Resumo de dias/turnos e contatos de fichas da própria congregação, em base fictícia."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from datetime import date,timedelta
from threading import Thread

def run():
    with TemporaryDirectory(prefix="registros-turnos-") as t:
        os.environ["DB_PATH"]=str(Path(t)/"isolada.db")
        import app
        hoje=date.fromisoformat(app.hoje_pt());ontem=(hoje-timedelta(days=1)).isoformat();anterior=(hoje-timedelta(days=2)).isoformat();hoje=hoje.isoformat()
        with closing(app.db()) as c,c:
            outra=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES ('Outra QA','outra qa',0)").lastrowid
        def conta(nome,papel,cong=1):
            uid=app.salvar_usuario(nome,"","1234",papel,cong)["id"]
            cl=app.app.test_client()
            assert cl.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200
            return cl,uid
        master,_=conta("Master Turnos QA","master")
        admin,_=conta("Admin Turnos QA","admin")
        dirigente,_=conta("Dirigente Turnos QA","dirigente")
        autor,uid=conta("Autor Turnos QA","publicador")
        colega,_=conta("Colega Turnos QA","publicador")
        outro,oid=conta("Outro Dirigente QA","dirigente",outra)
        with closing(app.db()) as c,c:
            def linha(d,h,n,cong=1,pub=uid,territorio="4"):
                return c.execute("INSERT INTO visitas(data,hora,nome,endereco,numero,falou,obs,visita,usuario_id,congregacao_id,territorio,resultado) VALUES(?,?,?,?,?,0,'',1,?,?,?,'nc')",(d,h,"Autor Turnos QA","Rua Ficticia Turnos",str(n),pub,cong,territorio)).lastrowid
            for n in range(1,66):linha(hoje,"09:00",n)
            for n in range(101,111):linha(ontem,"08:00",n)
            for n in range(201,204):linha(anterior,"",n,territorio="8")
            linha(ontem,"08:00",1)  # mesmo endereço; história preservada em um único card
            linha(ontem,"08:00",901,outra,oid)
        def visita(n,r,data,h,**kwargs):
            body={"data":data,"hora":h,"endereco":"Rua Ficticia Turnos","numero":str(n),"territorio":"4","resultado":r,**kwargs}
            res=autor.post("/api/visitas",json=body)
            assert res.status_code==201,res.json
            return res.json["id"]
        visita(300,"eb",hoje,"13:00",estudo_aceito=True,contato="Morador Ficticio QA",contato_tel="51987654321",consentiu=True)
        visita(301,"re",ontem,"14:00")
        visita(302,"re",ontem,"14:30",contato="Remover Ficticio",contato_tel="51987654322",consentiu=True)
        visita(302,"nao_visitar",hoje,"09:00",obs="Pedido fictício")
        base="/api/visitas?agrupar=1&unificado=1&periodo=campanha"
        def jsonok(cl,s):
            r=cl.get(s);assert r.status_code==200,r.json;return r.json
        res=jsonok(master,base+"&resumo_dias=1")
        assert res["total"]==81 and res["tentativas"]==83,res
        assert [d["dia"] for d in res["dias"]]==[hoje,ontem,anterior],res
        assert [(t["turno"],t["locais"]) for t in res["dias"][0]["turnos"]]==[("manha",66),("tarde",1)],res
        assert [(t["turno"],t["locais"]) for t in res["dias"][1]["turnos"]]==[("manha",10),("tarde",1)],res
        assert res["dias"][2]["turnos"][0]["turno"]=="sem_hora"
        assert len(jsonok(master,base+"&resumo_dias=1&territorio=8")["dias"])==1
        assert len(jsonok(master,"/api/visitas?agrupar=1&unificado=1&periodo=hoje&resumo_dias=1")["dias"])==1
        assert master.get(base+"&dia_grupo=inv&turno_grupo=manha").status_code==400
        assert master.get(base+"&turno_grupo=manha").status_code==400
        q=base+"&dia_grupo="+hoje+"&turno_grupo=manha"
        r=master.get(q);assert len(r.json)==50 and r.headers["X-Mais"]=="1"
        last=r.json[-1]
        p2=jsonok(master,q+"&antes="+last["data"]+"|"+last["hora"]+"|"+str(last["id"]))
        assert len(p2)==16 and len({v["chave"] for v in r.json+p2})==66
        assert len(next(v for v in r.json+p2 if v["numero"]=="1")["tentativas"])==2
        for cl in (master,admin,dirigente):
            a=jsonok(cl,base+"&dia_grupo="+hoje+"&turno_grupo=tarde")[0]
            assert a["morador"]=={"contato":"Morador Ficticio QA","telefone":"51987654321"}
            vazio=jsonok(cl,base+"&dia_grupo="+ontem+"&turno_grupo=tarde")[0]
            assert vazio["morador"]=={"contato":"","telefone":""}
            assert "morador" not in next(v for v in jsonok(cl,q+"&limite=100") if v["numero"]=="302")
            assert "Morador Ficticio QA" not in str(jsonok(cl,base+"&resumo_dias=1"))
        assert colega.get(base+"&resumo_dias=1").status_code==403
        assert not jsonok(colega,base+"&aparelho=qa")
        assert "morador" not in str(jsonok(autor,base+"&aparelho=qa"))
        assert jsonok(outro,base+"&resumo_dias=1")["total"]==1
        assert not jsonok(outro,base+"&dia_grupo="+hoje+"&turno_grupo=tarde")
        assert "morador" not in str(jsonok(master,"/api/piloto-registros?unificado=1"))
        from playwright.sync_api import sync_playwright,expect
        from werkzeug.serving import make_server
        srv=make_server("127.0.0.1",0,app.app,threaded=True)
        Thread(target=srv.serve_forever,daemon=True).start();url=f"http://127.0.0.1:{srv.server_port}"
        try:
            with sync_playwright() as pw:
                b=pw.chromium.launch(channel="msedge",headless=True)
                for w,nome in ((320,"Master Turnos QA"),(390,"Admin Turnos QA"),(390,"Dirigente Turnos QA")):
                    ctx=b.new_context(viewport={"width":w,"height":820},is_mobile=True,has_touch=True)
                    page=ctx.new_page();errors=[];reqs=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    page.on("request",lambda r:reqs.append(r.url) if "/api/visitas?" in r.url else None)
                    assert page.request.post(url+"/api/entrar",data={"nome":nome,"senha":"1234"}).ok
                    page.goto(url,wait_until="domcontentloaded")
                    page.locator("#tabs button[data-p=registros]").click()
                    page.get_by_role("button",name="Todos",exact=True).click()
                    grupos=page.locator("#lista > details.dia");expect(grupos).to_have_count(3)
                    expect(page.locator("#resumo")).to_have_text("81 locais · 83 tentativas")
                    assert page.locator("#lista article").count()==0
                    assert not any("dia_grupo" in x for x in reqs)
                    d=page.locator(f"#lista > details[data-dia='{ontem}']")
                    d.locator(":scope > summary").click()
                    turnos=d.locator(".reg-turno");expect(turnos).to_have_count(2)
                    turno=d.locator("[data-turno=tarde]")
                    turno.locator("summary").click()
                    expect(turno.locator("article")).to_have_count(1)
                    expect(turno).to_contain_text("Morador: Não informado")
                    expect(turno).to_contain_text("WhatsApp: Não informado")
                    d=page.locator(f"#lista > details[data-dia='{hoje}']")
                    d.locator(":scope > summary").click()
                    tarde=d.locator("[data-turno=tarde]")
                    tarde.locator("summary").click()
                    expect(tarde.locator("article")).to_have_count(1)
                    expect(tarde).to_contain_text("Morador: Morador Ficticio QA")
                    expect(tarde.locator("a[href^='https://wa.me/']")).to_have_attribute("href","https://wa.me/5551987654321")
                    expect(tarde.locator(".anotar-maps-icon")).to_have_attribute("href",__import__("re").compile(r"https://www\.google\.com/maps/dir/.*destination=.*300"))
                    manha=d.locator("[data-turno=manha]")
                    manha.locator("summary").click()
                    expect(manha.locator("article")).to_have_count(50)
                    mapa=manha.locator(".v2-card-registro").filter(has=page.get_by_text("Rua Ficticia Turnos, 65",exact=True)).first
                    expect(mapa.locator(".anotar-maps-icon")).to_be_visible()
                    mapa.locator(".v2-history summary").click()
                    linha=mapa.locator(".v2-evento").first
                    assert linha.evaluate("""e=>{
                      const items=[...e.children],rect=e.getBoundingClientRect();
                      const rs=items.map(x=>x.getBoundingClientRect());
                      const naoSobrepoe=(a,b)=>a.right<=b.left+1||b.right<=a.left+1||a.bottom<=b.top+1||b.bottom<=a.top+1;
                      return rs.every(a=>a.left>=rect.left-1&&a.right<=rect.right+1)&&rs.every((a,i)=>rs.slice(i+1).every(b=>naoSobrepoe(a,b)))&&items.every(x=>x.scrollWidth<=x.clientWidth+1)
                    }"""),w
                    expect(linha.locator(".v2-data-card")).to_contain_text("Terr. 4")
                    assert not manha.locator(".v2-card-registro").filter(has=page.get_by_text("Rua Ficticia Turnos, 302",exact=True)).locator(".anotar-maps-icon").count()

                    manha.get_by_role("button",name="Mostrar mais deste turno").click()
                    expect(manha.locator("article")).to_have_count(66)
                    if nome=="Master Turnos QA":
                        alvo=manha.locator(".v2-card-registro").filter(has=page.get_by_text("Rua Ficticia Turnos, 8",exact=True)).first
                        alvo.evaluate("e=>e.scrollIntoView({block:'center'})")
                        top=alvo.evaluate("e=>e.getBoundingClientRect().top")
                        alvo.get_by_role("button",name="Editar endereço").click()
                        dlg=page.locator("#ficha");dlg.locator(".v2-editor-terr-abrir").click();dlg.locator('#v2-ed-territorios button').filter(has_text=__import__('re').compile('^6$')).click()
                        dlg.get_by_role("button",name="Salvar endereço",exact=True).click()
                        expect(dlg).not_to_be_visible();expect(alvo).to_contain_text("Terr. 6");expect(manha.locator("article")).to_have_count(66)
                        page.wait_for_timeout(250);assert abs(alvo.evaluate("e=>e.getBoundingClientRect().top")-top)<8
                    assert page.locator("#lista").evaluate("d=>d.scrollWidth<=d.clientWidth+1")
                    page.get_by_role("button",name="Ontem",exact=True).click()
                    expect(grupos).to_have_count(1)
                    expect(page.locator("#resumo")).to_contain_text("13 locais")
                    assert not errors,errors
                    ctx.close()
                b.close()
        finally:srv.shutdown()
    print("REGISTROS_DIAS_TURNOS_CONTATOS_PERMISSOES_UI_OK")
if __name__=="__main__":run()
