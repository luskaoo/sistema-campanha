"""Territory edit regression: synthetic addresses and an isolated SQLite database."""
import os
import time
from datetime import datetime, timezone, timedelta
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

def run(browser=False):
    with TemporaryDirectory(prefix="anotar-terr-card-") as tmp:
        os.environ["DB_PATH"] = str(Path(tmp)/"isolado.db")
        import app
        def conta(nome,tipo,cid=1):
            u=app.salvar_usuario(nome,"","senha123",tipo,cid)
            c=app.app.test_client()
            assert c.post("/api/entrar",json={"nome":nome,"senha":"senha123"}).status_code==200
            return c,u["id"]
        def ok(r,status=200):
            assert r.status_code==status,(r.status_code,r.json)
            return r.json
        m,mid=conta("Master Territorio QA","master")
        a,aid=conta("Autor Territorio QA","publicador")
        b,bid=conta("Colega Territorio QA","publicador")
        l,_=conta("Lider Territorio QA","dirigente")
        adm,_=conta("Admin Territorio QA","admin")
        with closing(app.db()) as c,c:
            outra=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES('Outra QA','outra qa',0)").lastrowid
        d,did=conta("Distante Territorio QA","publicador",outra)
        agora_local=datetime.now(timezone(timedelta(hours=-3)))
        antes_local=agora_local-timedelta(minutes=5)
        primeira_local=antes_local-timedelta(minutes=1)
        data=agora_local.date().isoformat()
        base={"data":primeira_local.date().isoformat(),"hora":primeira_local.strftime("%H:%M"),"endereco":"Rua Territorio QA","numero":"923","territorio":"4","resultado":"nc","numero_livre":True}
        i1=ok(a.post("/api/visitas",json={**base,"chave":"qa-territorio-1"}),201)["id"]
        i2=ok(b.post("/api/visitas",json={**base,"data":antes_local.date().isoformat(),"hora":antes_local.strftime("%H:%M"),"territorio":"5","chave":"qa-territorio-2"}),201)["id"]
        outro_id=ok(d.post("/api/visitas",json={**base,"chave":"qa-territorio-outro"}),201)["id"]
        def card(cli=m):
            return next(x for x in ok(cli.get("/api/visitas?agrupar=1&unificado=1&"+("aparelho=qa&" if cli is a else "")+"q=Rua+Territorio+QA")) if x["numero"]=="923")
        original=card()
        assert original["territorio"]=="5"
        campos=("endereco","numero","complemento","bloco","apto")
        def pedido(v,terr):
            return {"chave":v["chave"],"referencia":v["id"],"anterior":{k:v[k] for k in (*campos,"territorio")},
                    **{k:v[k] for k in campos},"territorio":terr}
        rota="/api/cards/endereco"
        for cl in (a,b,l,adm,d):
            ok(cl.put(rota,json=pedido(original,"7")),403)
        ok(m.put(rota,json=pedido(original,"31")),400)
        ok(m.put(rota,json=pedido(original,"0")),400)
        ok(m.put(rota,json=pedido(original,7)),400)
        # Lista ainda ativa, vinculada à última tentativa: não se perde nem se redistribui.
        agora=time.time()
        with closing(app.db()) as c,c:
            lid=c.execute("INSERT INTO nc_listas(cong,usuario,nome,criada,expira,no_app,limite) VALUES(1,?,?,?,?,1,5)",
                          (aid,"Autor Territorio QA",agora-10,agora+3600)).lastrowid
            casa=c.execute("INSERT INTO nc_casas(lista,local,origem,rua,numero,unidade,territorio,designada) VALUES(?,?,?,?,?,?,?,?)",
                           (lid,original["chave"],i2,base["endereco"],base["numero"],"",5,agora-10)).lastrowid
            antes=[tuple(r) for r in c.execute("SELECT id,data,hora,nome,resultado,visita,usuario_id,card,acomp_id FROM visitas WHERE id IN (?,?) ORDER BY id",(i1,i2))]
        if browser:
            web(app, "7")
        else:
            ok(m.put(rota,json=pedido(original,"7")))
        atual=card()
        assert atual["chave"]==original["chave"] and atual["territorio"]=="7"
        assert [t["territorio"] for t in atual["tentativas"]]==["7","7"]
        assert [t["correcoes"][-1]["texto"] for t in atual["tentativas"]]==["Território: 4 → 7","Território: 5 → 7"]
        assert ok(m.get("/api/visitas?agrupar=1&unificado=1&territorio=4&q=Rua+Territorio+QA"))==[]
        assert len(ok(m.get("/api/visitas?agrupar=1&unificado=1&territorio=7&q=Rua+Territorio+QA")))==1
        ok(m.put(rota,json=pedido(original,"8")),409)
        with closing(app.db()) as c:
            assert [tuple(r) for r in c.execute("SELECT id,data,hora,nome,resultado,visita,usuario_id,card,acomp_id FROM visitas WHERE id IN (?,?) ORDER BY id",(i1,i2))]==antes
            assert c.execute("SELECT territorio FROM visitas WHERE id=?",(outro_id,)).fetchone()[0]=="4"
            assert c.execute("SELECT territorio FROM nc_casas WHERE id=?",(casa,)).fetchone()[0]==7
        ret=ok(a.post(f"/api/nao-em-casa/minhas/{lid}",json={"casa":casa,"resultado":"nc","quando":int(time.time()*1000)}),201)
        assert ret["estado"]=="enviado"
        assert card()["tentativas"][-1]["territorio"]=="7"
        # Revisita, compromisso, responsável e acompanhamento permanecem.
        re=ok(a.post("/api/visitas",json={**base,"numero":"924","chave":"qa-territorio-re","resultado":"re","proximo_dia":data}),201)["id"]
        ficha=next(x for x in ok(a.get("/api/agenda"))["minhas"] if x["numero"]=="924")
        revisita=next(x for x in ok(m.get("/api/visitas?agrupar=1")) if x["id"]==re)
        ok(m.put(rota,json=pedido(revisita,"8")))
        depois=next(x for x in ok(a.get("/api/agenda"))["minhas"] if x["numero"]=="924")
        assert all(depois[k]==ficha[k] for k in ("id","dia","hora","estado","responsavel_id") if k in ficha)
        assert depois["territorio"]=="8"
        # Editar endereço e território juntos continua possível.
        atual=card()
        ok(m.put(rota,json={**pedido(atual,"9"),"endereco":"Rua Territorio Corrigida QA"}),409)  # lista ativa impede mover endereço
        assert card()["territorio"]=="7"
        ok(m.post(f"/api/nao-em-casa/listas/{lid}",json={"acao":"encerrar"}))
        ok(m.put(rota,json={**pedido(atual,"9"),"endereco":"Rua Territorio Corrigida QA"}))
        movido=next(x for x in ok(m.get("/api/visitas?agrupar=1")) if x["numero"]=="923")
        assert movido["territorio"]=="9" and movido["endereco"]==app.rua_limpa("Rua Territorio Corrigida QA"),movido
        assert {t["territorio"] for t in movido["tentativas"]}=={"9"}
        # Link externo já enviado e aguardando revisão quando o Master corrige.
        pendente=ok(a.post("/api/visitas",json={**base,"numero":"925","territorio":"3","chave":"qa-terr-pendente"}),201)["id"]
        card_p=next(x for x in ok(m.get("/api/visitas?agrupar=1")) if x["id"]==pendente)
        with closing(app.db()) as c,c:
            lid2=c.execute("INSERT INTO nc_listas(cong,usuario,nome,criada,expira,limite) VALUES(1,?,?,?,?,5)",
                           (aid,"Autor Territorio QA",agora-10,agora+3600)).lastrowid
            casa2=c.execute("INSERT INTO nc_casas(lista,local,origem,rua,numero,unidade,territorio,designada) VALUES(?,?,?,?,?,?,?,?)",
                            (lid2,card_p["chave"],pendente,base["endereco"],"925","",3,agora-10)).lastrowid
        token=ok(m.post(f"/api/nao-em-casa/listas/{lid2}",json={"acao":"link"}),201)["link"].split("#nc-")[1]
        cli=app.app.test_client()
        payload={"token":token,"casa":casa2,"resultado":"atendeu","quando":int(time.time()*1000)}
        assert ok(cli.post("/api/nao-em-casa/externo",json=payload),201)["estado"]=="revisar"
        ok(m.put(rota,json=pedido(card_p,"4")))
        ok(cli.post("/api/nao-em-casa/externo",json=payload))
        ok(m.post(f"/api/nao-em-casa/revisar/{casa2}",json={"acao":"confirmar"}))
        final=next(x for x in ok(m.get("/api/visitas?agrupar=1")) if x["numero"]=="925")
        assert final["territorio"]=="4" and len(final["tentativas"])==2
        assert [(t["territorio"],t["resultado"]) for t in final["tentativas"]]==[("4","nc"),("4","conversa")]
        assert ok(m.get("/api/territorios/situacao"))["recentes"]==[4]
    print("CORRIGIR_TERRITORIO_CARD_OK")

def web(app, alvo):
    from playwright.sync_api import sync_playwright, expect
    from werkzeug.serving import make_server
    srv=make_server("127.0.0.1",0,app.app,threaded=True)
    Thread(target=srv.serve_forever,daemon=True).start()
    url=f"http://127.0.0.1:{srv.server_port}"
    try:
        with sync_playwright() as pw:
            b=pw.chromium.launch(channel="msedge",headless=True)
            for w, nome in [(320,"Master Territorio QA"),(390,"Master Territorio QA")]:
                ctx=b.new_context(viewport={"width":w,"height":568},is_mobile=True,has_touch=True)
                p=ctx.new_page()
                assert p.request.post(url+"/api/entrar",data={"nome":nome,"senha":"senha123"}).ok
                p.goto(url,wait_until="domcontentloaded")
                p.locator('#tabs [data-p="registros"]').click()
                p.locator('#periodos [data-periodo="campanha"],#registros [data-periodo="campanha"]').first.click()
                p.locator('#registros details.dia > summary').first.click()
                card=p.locator("#registros .v2-card-registro").filter(has_text="Rua Territorio QA, 923")
                card.get_by_role("button",name="Editar endereço").click()
                editor=p.locator("#ficha.v2-editar")
                expect(editor.get_by_role("button",name="Fechar",exact=True)).to_be_in_viewport()
                editor.locator(".v2-editor-terr-abrir").click()
                grade=editor.locator("#v2-ed-territorios")
                expect(grade).to_be_visible()
                expect(grade.locator("button")).to_have_count(30)
                assert grade.evaluate("e=>e.scrollWidth<=e.clientWidth+1&&document.documentElement.scrollWidth<=innerWidth")
                grade.get_by_role("button",name="Território "+alvo,exact=True).click()
                expect(grade).to_be_hidden()
                expect(editor.locator(".v2-editor-terr-abrir")).to_have_text("Território "+alvo)
                if w==320:
                    editor.get_by_role("button",name="Fechar",exact=True).click()
                    expect(editor).to_be_hidden()
                else:
                    with p.expect_response(lambda r:r.request.method=="PUT" and r.url.endswith("/api/cards/endereco")) as salvo:
                        editor.get_by_role("button",name="Salvar endereço").click()
                    assert salvo.value.ok,salvo.value.text()
                    expect(editor).to_be_hidden()
                ctx.close()
            b.close()
    finally:
        srv.shutdown()

if __name__=="__main__":
    import sys
    run("--browser" in sys.argv)
