"""Production v2 regression on an isolated database, never on live records."""
import os
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import date, timedelta
from unittest.mock import patch
from threading import Thread

def run(browser=False, transfer_ui=False, turno_ui=False):
    with TemporaryDirectory(prefix="anotar-v2-") as tmp:
        os.environ["DB_PATH"] = str(Path(tmp)/"isolado.db")
        import app
        import mural
        date0 = app.hoje_pt()
        day = (date.fromisoformat(date0)+timedelta(days=1)).isoformat()
        if not app.CAMPANHA_INICIO <= date0 < app.CAMPANHA_FIM:
            day = "2027-01-03"
            app.hoje_pt = lambda: "2027-01-02"
            date0 = app.hoje_pt()
        with closing(app.db()) as c,c:
            outra = c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES ('Outra V2','outra v2',0)").lastrowid
        def conta(nome, papel, cid=1):
            assert app.salvar_usuario(nome,"","9876",papel,cid)
            cl=app.app.test_client()
            ok(cl.post("/api/entrar",json={"nome":nome,"senha":"9876"}))
            return cl
        def ok(r,status=200):
            assert r.status_code==status,(r.request.path,r.status_code,r.json)
            return r.json
        master=conta("Master Vdois","master")
        lider=conta("Lider Vdois","dirigente")
        admin=conta("Admin Vdois","admin")
        a=conta("Autor Vdois","publicador")
        b=conta("Colega Vdois","publicador")
        d=conta("Distante Vdois","publicador",outra)
        uid=ok(b.get("/api/eu"))["id"]
        velho={"data":date0,"hora":"09:00","endereco":"Rua Ficticia","numero":"901","territorio":"4","resultado":"re","proximo_dia":day,"proximo_hora":"10:45","contato":"Morador de teste","consentiu":True}
        salvo=ok(a.post("/api/visitas",json=velho),201)["id"]
        f=ok(a.get("/api/agenda"))["minhas"][0]
        assert f["dia"]==day and f["hora"]=="10:45"
        ep="/api/acompanhamentos/"+str(f["id"])
        ok(a.post(ep+"/acesso",json={"usuario":uid,"pode":True}))
        ok(a.post(ep+"/transferir",json={"para":uid,"campanha":True}))
        assert ok(b.get("/api/agenda"))["pedidos"]
        assert ok(b.get("/api/agenda"))["compartilhadas"][0]["id"]==f["id"]
        ok(b.post(ep+"/agendar",json={"dia":day}),404)
        ok(d.get(ep),404)
        assert ok(a.get("/api/visitas?agrupar=1&aparelho=test"))[0]["fichas"]==[f["id"]]
        ok(a.get("/api/visitas"),403)
        assert ok(lider.get("/api/visitas?agrupar=1"))[0]["id"]==salvo
        assert ok(d.get("/api/visitas?agrupar=1&aparelho=test"))==[]
        novo={**velho,"numero":"925 ac 3. 25","numero_livre":True,"contato":"","proximo_dia":"","proximo_hora":"","resultado":"nc","chave":"anotar-v2-925-1"}
        assert ok(a.post("/api/visitas",json=novo),201)["visita"]==1
        tent={**novo,"chave":"anotar-v2-925-2","continua_chave":novo["chave"],"resultado":"conversa"}
        assert ok(a.post("/api/visitas",json=tent),201)["visita"]==2
        assert ok(a.post("/api/visitas",json=tent))["visita"]==2
        assert "dias_desde_contato" in ok(a.post("/api/ultima",json=novo))
        estudo={**novo,"numero":"925 ac 3. 26","chave":"anotar-v2-925-3","resultado":"eb","estudo_aceito":True}
        ok(a.post("/api/visitas",json=estudo),201)
        fa=next(x for x in ok(a.get("/api/agenda"))["minhas"] if x["numero"]==estudo["numero"])
        assert fa["estado"]=="aceito" and not fa["dia"]
        estudo_ep="/api/acompanhamentos/"+str(fa["id"])
        ok(a.post(estudo_ep+"/acesso",json={"usuario":uid,"pode":True}))
        assert any(x["id"]==fa["id"] and x["estado"]=="aceito" for x in ok(b.get("/api/agenda"))["compartilhadas"])
        ok(b.post(estudo_ep+"/acesso",json={"usuario":uid,"pode":True}),404)
        ok(a.post(estudo_ep+"/agendar",json={"dia":day}),409)
        ok(a.post(estudo_ep+"/acesso",json={"usuario":uid,"pode":False}))
        assert ok(a.post("/api/ultima",json=estudo))["estudo_aceito"]
        ok(a.post("/api/visitas",json={**novo,"numero":"9991","chave":"anotar-v2-sem-visita",
                                      "resultado":"nao_visitar"}),201)
        assert len([v for v in ok(a.get("/api/visitas?agrupar=1&aparelho=test")) if v["numero"].startswith("925")])==2
        rr=ok(a.post(ep+"/retorno-campanha",json={"chave":"retorno-v2-teste-0","resultado":"ocupada","obs":"A combinar"}),201)
        assert next(x for x in ok(a.get("/api/agenda"))["minhas"] if x["id"]==f["id"])["dia"]==day
        assert any(t["id"]==rr["id"] and t["obs"]=="A combinar" for x in ok(a.get("/api/visitas?agrupar=1&aparelho=test")) for t in x["tentativas"])
        assert any(x["id"]==f["id"] and x["dia"]==day for x in ok(a.get("/api/agenda"))["minhas"])
        for idx,numero in enumerate(("1021","1022","1023")):
            ok(a.post("/api/visitas",json={**velho,"numero":numero,"proximo_dia":"","proximo_hora":""}),201)
            ficha=next(x for x in ok(a.get("/api/agenda"))["minhas"] if x["numero"]==numero)
            caminho="/api/acompanhamentos/"+str(ficha["id"])
            evento={"chave":f"retorno-novo-fluxo-{idx}","resultado":("remarcar","aceitou","nao_visitar")[idx]}
            if idx == 0:
                ok(a.post(caminho+"/retorno-campanha",json={**evento,"hora":"14:30"}),400)
                primeira=ok(a.post(caminho+"/retorno-campanha",json={**evento,"chave":"retorno-sem-data-teste","obs":"A combinar"}),201)
                assert not ok(a.get(caminho))["dia"]
                evento.update(dia=day,hora="14:30",obs="Morador pediu à tarde")
            if idx == 2:
                ok(a.post(caminho+"/retorno-campanha",json={**evento,"obs":"  "}),400)
                evento["obs"]="Morador solicitou não receber visitas"
            ok(b.post(caminho+"/retorno-campanha",json=evento),404)
            salvo_evento=ok(a.post(caminho+"/retorno-campanha",json=evento),201)["id"]
            assert ok(a.post(caminho+"/retorno-campanha",json=evento))["id"]==salvo_evento
            acesso=ok(a.get(caminho+"?linha=1"))
            assert acesso["estado"]==("ativo","aceito","nao_visitar")[idx]
            assert acesso["dia"]==(day if idx==0 else "") and acesso["hora"]==("14:30" if idx==0 else "")
            assert any(h["visita_id"]==salvo_evento for h in acesso["historico"])
            assert next(t for t in acesso["retornos"] if t["id"]==salvo_evento)["obs"]==evento.get("obs","")
            ok(b.get(caminho+"?linha=1"),404)
            ok(a.post(caminho+"/acesso",json={"usuario":uid,"pode":True})) if idx==0 else None
            if idx==0:
                assert ok(b.get(caminho+"?linha=1"))["retornos"][0]["obs"]=="Morador pediu à tarde"
                assert any(t["id"]==primeira["id"] for t in acesso["retornos"])
            ok(d.get(caminho+"?linha=1"),404)
            card=next(x for x in ok(a.get("/api/visitas?agrupar=1&aparelho=test")) if x["numero"]==numero)
            assert next(t for t in card["tentativas"] if t["id"]==salvo_evento)["retorno_opcao"]==evento["resultado"]
        # O Master corrige o endereço inteiro inclusive fora do filtro; não regrava o resultado.
        alvo=next(x for x in ok(master.get("/api/visitas?agrupar=1")) if x["numero"]==novo["numero"])
        campos=("endereco","numero","complemento","bloco","apto")
        pedido={"chave":alvo["chave"],"referencia":alvo["id"],"anterior":{k:alvo[k] for k in campos},
                **{k:alvo[k] for k in campos},"endereco":"Rua Ajustada Sintetica","numero":"X-925 #3"}
        ok(lider.put("/api/cards/endereco",json=pedido),403)
        ok(d.put("/api/cards/endereco",json=pedido),404)
        ok(master.put("/api/cards/endereco",json={**pedido,"endereco":velho["endereco"],"numero":estudo["numero"]}),409)
        ok(master.put("/api/cards/endereco",json=pedido))
        ok(master.put("/api/cards/endereco",json=pedido),404)
        corrigido=next(x for x in ok(master.get("/api/visitas?agrupar=1")) if x["numero"]==pedido["numero"])
        assert [(t["id"],t["resultado"],t["data"],t["hora"]) for t in corrigido["tentativas"]]==[
            (t["id"],t["resultado"],t["data"],t["hora"]) for t in alvo["tentativas"]]
        tt=corrigido["tentativas"][0]
        ok(master.put("/api/visitas/"+str(tt["id"]),json={**tt,"endereco":"Rua Incorreta","numero":"77",
            "so_tentativa":True,"obs":"Uma tentativa só"}))
        atual=next(x for x in ok(master.get("/api/visitas?agrupar=1")) if x["chave"]==corrigido["chave"])
        assert atual["tentativas"][0]["obs"]=="Uma tentativa só" and atual["tentativas"][1]["obs"]!="Uma tentativa só"
        assert atual["endereco"]==pedido["endereco"] and len(atual["tentativas"])==2
        with patch.object(mural,"somente_leitura",return_value=False):
            from io import BytesIO
            from PIL import Image
            import time
            ar=BytesIO();Image.new("RGB",(64,64),"red").save(ar,format="JPEG")
            pid=ok(a.post("/api/mural",data=ar.getvalue(),content_type="application/octet-stream",headers={"X-Mural-Tipo":"foto"}),201)["id"]
            for _ in range(120):
                # Envios em processamento são visíveis apenas para o autor e o Master.
                post=ok(a.get("/api/mural"))["posts"][0]
                if post["estado"]!="processando":break
                time.sleep(.05)
            assert post["estado"]=="pronto",post
            assert ok(b.get("/api/mural"))["posts"][0]["id"]==pid
            url=f"/api/mural/{pid}"
            assert ok(d.get("/api/mural"))["posts"]==[]
            assert d.get(url+"/midia").status_code==404
            assert app.app.test_client().get(url+"/midia").status_code==401
            assert a.get(url+"/midia").status_code==200
            ok(b.post(url+"/reacao",json={"reacao":"coracao"}))
            ok(b.post(url+"/comentarios",json={"texto":"Teste"}),201)
            for cl in (a,b,admin,lider):
                ok(cl.post(url+"/moderacao",json={"oculto":True}),403)
            ok(master.post(url+"/moderacao",json={"oculto":True}))
            for cl in (a,b,admin,lider):
                assert ok(cl.get("/api/mural?modo=moderacao"))["posts"]==[]
                assert cl.get(url+"/midia?modo=moderacao").status_code==404
                ok(cl.get(url+"/comentarios?modo=moderacao"),404)
            assert master.get(url+"/midia?modo=moderacao").status_code==200
        # Crédito de papel: convite pendente também é elegível; só o Master corrige crédito.
        eu_master=ok(master.get("/api/eu"))["id"]
        ficha_papel={**novo,"endereco":"Rua Credito Vdois","numero":"1280","chave":"qa-creditado-1","distinta":True}
        p1=ok(master.post("/api/visitas",json=ficha_papel),201)["id"]
        p2=ok(master.post("/api/visitas",json={**ficha_papel,"chave":"qa-creditado-2","continua_chave":"qa-creditado-1",
                                              "resultado":"conversa","em_nome":f"id:{uid}"}),201)["id"]
        url=f"/api/visitas/{p1}/publicador"
        dados={"cong":1,"publicador":f"id:{uid}","anterior":f"id:{eu_master}"}
        ok(b.put(url,json=dados),403)
        ok(lider.put(url,json=dados),403)
        ok(master.put(url,json={**dados,"cong":outra}),409)
        distante=ok(d.get("/api/eu"))["id"]
        ok(master.put(url,json={**dados,"publicador":f"id:{distante}"}),400)
        ok(master.put(url,json=dados))
        ok(master.put(url,json=dados),409)
        with closing(app.db()) as conn:
            assert [tuple(r) for r in conn.execute("SELECT usuario_id,digitado_por,resultado FROM visitas WHERE id IN (?,?) ORDER BY id",(p1,p2))] == [
                (uid,eu_master,"nc"),(uid,eu_master,"conversa")]
        cards=ok(master.get("/api/visitas?agrupar=1&unificado=1&resultado=conversa&q=Rua+Credito+Vdois"))
        assert len(cards)==1 and [t["id"] for t in cards[0]["tentativas"]]==[p1,p2]
        assert all("Colega Vdois" in t["nomes"] for t in cards[0]["tentativas"])
        assert cards[0]["tentativas"][0]["digitado_por"]=="Master Vdois"
        assert cards[0]["tentativas"][0]["correcoes"] and not cards[0]["tentativas"][1]["correcoes"]
        assert ok(master.get("/api/visitas?agrupar=1&unificado=1&resultado=nc&q=Rua+Credito+Vdois"))==[]
        # A revisita sem retorno é o controle positivo do filtro RE. As outras
        # fichas receberam retornos com a hora real, que podem mudar o último resultado.
        controle_re=ok(a.post("/api/visitas",json={**velho,"numero":"1024","proximo_dia":"","proximo_hora":""}),201)["id"]
        for resultado in ("re","eb","nao_visitar"):
            achados=ok(master.get("/api/visitas?agrupar=1&unificado=1&resultado="+resultado))
            assert achados,resultado
            if resultado=="re":
                assert any(x["id"]==controle_re for x in achados)
        assert "credito" not in ok(b.get("/api/visitas?agrupar=1&aparelho=teste"))[0]["tentativas"][0]
        if turno_ui:
            web_turno(app)
        if transfer_ui:
            web_transferencias(app)
        if browser:
            import time
            agora=time.time()
            with closing(app.db()) as c,c:
                c.execute("INSERT INTO nc_listas(cong,usuario,nome,criada,expira,fechada,limite) VALUES(1,?,'Lista fictícia para excluir',?,?,?,3)",
                          (uid,agora-3600,agora+3600,agora-10))
            web(app,day)
    print("REGISTROS_V2_BASE_E_MURAL_OK")

def web_turno(app):
    from playwright.sync_api import sync_playwright, expect
    from werkzeug.serving import make_server
    srv=make_server("127.0.0.1",0,app.app,threaded=True)
    Thread(target=srv.serve_forever,daemon=True).start()
    url=f"http://127.0.0.1:{srv.server_port}"
    try:
        with sync_playwright() as pw:
            b=pw.chromium.launch(channel="msedge",headless=True)
            ctx=b.new_context(viewport={"width":320,"height":850},is_mobile=True,has_touch=True)
            p=ctx.new_page();p.set_default_timeout(9000)
            assert p.request.post(url+"/api/entrar",data={"nome":"Autor Vdois","senha":"9876"}).ok
            p.goto(url)
            p.locator("#v2-terr-opcoes [data-terr='4']").click()
            p.locator("#v2-rua").fill("Rua Turno Ficticio A")
            p.get_by_role("button",name="Confirmar rua",exact=True).click()
            num=p.locator("#v2-numero")
            for n,resultado in [("101","Não em casa"),("102","Não em casa"),("103","Atendeu")]:
                num.fill(n)
                p.locator("#v2-registrar .v2-resultados").get_by_role("button",name=resultado,exact=True).click()
            expect(p.locator("#v2-progresso")).to_contain_text("3 casas · 3 tentativas · 1ª volta")
            p.get_by_role("button",name="Nova rua",exact=True).click()
            p.locator("#v2-rua").fill("Rua Turno Ficticio B")
            p.get_by_role("button",name="Confirmar rua",exact=True).click()
            num.fill("21 ac 3")
            p.reload()
            expect(p.locator("#v2-rua")).to_have_value("Rua Turno Ficticio B")
            expect(num).to_have_value("21 ac 3")
            p.locator("#v2-registrar .v2-resultados").get_by_role("button",name="Não em casa",exact=True).click()
            p.get_by_role("button",name="Tentar de novo",exact=True).click()
            pend=p.locator(".v2-repetir")
            expect(pend).to_have_count(3)
            pend.first.get_by_role("button",name="Não em casa",exact=True).click()
            expect(pend).to_have_count(2)
            p.reload()
            expect(p.locator("#v2-progresso")).to_contain_text("2ª volta")
            expect(pend).to_have_count(2)
            expect(pend.first).to_contain_text("102")
            p.get_by_role("button",name="Voltar às ruas",exact=True).click()
            expect(p.locator("#v2-rua")).to_have_value("Rua Turno Ficticio B")
            p.get_by_role("button",name="Continuar volta",exact=True).click()
            expect(pend).to_have_count(2)
            pend.first.get_by_role("button",name="Atendeu",exact=True).click()
            pend.first.get_by_role("button",name="Atendeu",exact=True).click()
            p.get_by_role("button",name="Outra volta",exact=True).click()
            expect(pend).to_have_count(1)
            expect(pend.first).to_contain_text("101")
            expect(p.locator("#v2-progresso")).to_contain_text("3ª volta")
            ctx.set_offline(True)
            pend.first.get_by_role("button",name="Atendeu",exact=True).click()
            p.get_by_text("Enviar e encerrar",exact=True).click()
            p.locator("#excluir-ok").click()
            expect(p.locator("#v2-envio-status")).to_contain_text("8 visitas guardadas, falta enviar")
            expect(p.locator("#v2-status")).not_to_have_text("Enviado!")
            expect(p.locator("#v2-rua")).to_have_value("")
            ctx.set_offline(False)
            expect(p.locator("#v2-envio-status")).to_be_hidden(timeout=25000)
            # The server records all attempts, including the three visits to number 101.
            v=p.request.get(url+"/api/visitas?agrupar=1&unificado=1&periodo=campanha&aparelho=teste").json()
            visitas=[x for x in v if x["endereco"].startswith("Rua Turno Ficticio")]
            assert len(visitas)==4 and sum(len(x["tentativas"]) for x in visitas)==8
            p.locator('#tabs [data-p="meus"]').click()
            atalho=p.locator("#v2-revisitas-atalho")
            expect(atalho).to_be_visible()
            atalho.click()
            expect(atalho).to_have_attribute("aria-pressed","true")
            expect(p.locator("#reg-filtros-contador")).to_have_text("1")
            expect(p.locator("#lista .v2-selo").first).to_have_text("Revisita")
            assert all(x=="Revisita" for x in p.locator("#lista .v2-selo").all_text_contents())
            expect(p.locator("#lista .v2-transferencia-pendente").filter(has_text="Colega Vdois")).to_be_visible()
            atalho.click()
            expect(p.locator("#reg-filtros-contador")).to_be_hidden()
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            ctx.close();b.close()
        print("TURNO_RETOMADO_OFFLINE_E_ATALHOS_OK")
    finally:
        srv.shutdown()


def web_transferencias(app):
    from playwright.sync_api import sync_playwright, expect
    from werkzeug.serving import make_server
    srv=make_server("127.0.0.1",0,app.app,threaded=True)
    Thread(target=srv.serve_forever,daemon=True).start()
    url=f"http://127.0.0.1:{srv.server_port}"
    try:
        with sync_playwright() as pw:
            b=pw.chromium.launch(channel="msedge",headless=True)
            for w,nome in [(320,"Master Vdois"),(390,"Master Vdois"),(1024,"Master Vdois"),(390,"Lider Vdois"),(390,"Admin Vdois")]:
                ctx=b.new_context(viewport={"width":w,"height":850},is_mobile=w<400,has_touch=w<400)
                p=ctx.new_page();p.set_default_timeout(8000)
                assert p.request.post(url+"/api/entrar",data={"nome":nome,"senha":"9876"}).ok
                p.goto(url)
                p.locator('#tabs [data-p="registros"]').click()
                p.locator('[data-periodo="campanha"]').click()
                p.locator("#abrir-filtros").click()
                resp=p.locator("#f-responsavel")
                expect(resp).to_be_visible()
                resp.select_option("todos")
                card=p.locator("#lista article").first
                expect(card.locator(".v2-card-head strong")).to_be_visible()
                expect(card).to_contain_text("Responsável:")
                menu=card.get_by_role("button",name="Mais ações da transferência")
                if nome=="Master Vdois":
                    expect(menu).to_be_visible()
                    assert card.evaluate("""c=>{
                        const head=c.querySelector('.v2-card-head').getBoundingClientRect(), title=c.querySelector('strong').getBoundingClientRect(), menu=c.querySelector('.v2-menu-card button').getBoundingClientRect();
                        return menu.right<=head.right+1&&menu.left>=title.right-1&&Math.abs(menu.top-head.top)<=2&&document.documentElement.scrollWidth<=innerWidth;
                    }""")
                    menu.click()
                    expect(card.get_by_role("button",name="Mover ficha para a lixeira")).to_be_visible()
                    p.keyboard.press("Escape")
                    expect(card.get_by_role("button",name="Mover ficha para a lixeira")).to_be_hidden()
                else:
                    expect(menu).to_have_count(0)
                p.locator("#f-result").select_option("eb")
                expect(p.locator("#lista .v2-selo").first).to_have_text("Estudo")
                assert all(s=="Estudo" for s in p.locator("#lista .v2-selo").all_text_contents())
                resp.select_option(label="Autor Vdois")
                expect(p.locator("#lista .v2-selo").first).to_have_text("Estudo")
                assert all("Autor Vdois" in s for s in p.locator("#lista .v2-situacao p").all_text_contents())
                ctx.close()
            ctx=b.new_context(viewport={"width":320,"height":850},is_mobile=True,has_touch=True)
            p=ctx.new_page();p.set_default_timeout(8000)
            assert p.request.post(url+"/api/entrar",data={"nome":"Colega Vdois","senha":"9876"}).ok
            p.goto(url)
            p.locator('#tabs [data-p="meus"]').click()
            colega=p.locator("#lista .v2-card-registro").filter(has_text="Rua Ficticia, 901")
            expect(colega).to_have_count(1)
            expect(colega).to_contain_text("Responsável: Autor Vdois")
            expect(colega.get_by_role("button",name="Registrar retorno")).to_have_count(0)
            expect(p.get_by_text("Outros acompanhamentos",exact=False)).to_have_count(0)
            expect(p.get_by_text("Responsáveis e transferências",exact=True)).to_have_count(0)
            p.locator("#abrir-filtros").click()
            expect(p.locator("#f-responsavel")).to_be_hidden()
            p.locator("#f-result").select_option("eb")
            expect(colega).to_have_count(0)
            p.locator("#f-result").select_option("re")
            expect(colega).to_have_count(1)
            p.locator("#busca").fill("Rua inventada inexistente")
            expect(colega).to_have_count(0)
            p.locator("#busca").fill("Rua Ficticia 901")
            expect(colega).to_have_count(1)
            colega.locator(".v2-history summary").click()
            expect(colega.locator(".v2-history li").first).to_be_visible()
            ag=p.request.get(url+"/api/agenda").json()
            pedido=next(x for x in ag["pedidos"] if x["numero"]=="901")
            assert p.request.post(url+f"/api/transferencias/{pedido['pedido']}/aceitar",data={}).ok
            p.reload()
            p.locator('#tabs [data-p="meus"]').click()
            expect(colega).to_have_count(1)
            expect(colega).to_contain_text("Responsável: Colega Vdois")
            expect(colega.get_by_role("button",name="Registrar retorno")).to_be_visible()
            expect(colega.get_by_role("button",name="Transferir",exact=True)).to_be_visible()
            p.locator('[data-periodo="ontem"]').click()
            expect(colega).to_have_count(0)
            p.locator('[data-periodo="campanha"]').click()
            expect(colega).to_have_count(1)
            ctx.close()
            b.close()
        print("CARDS_UNIFICADOS_E_GESTAO_320_390_1024_OK")
    finally:
        srv.shutdown()


def web(app,day):
    from playwright.sync_api import sync_playwright, expect
    from werkzeug.serving import make_server
    srv=make_server("127.0.0.1",0,app.app,threaded=True)
    Thread(target=srv.serve_forever,daemon=True).start()
    url=f"http://127.0.0.1:{srv.server_port}"
    def teclado(p, alvo):
        i=p.locator(alvo)
        assert i.evaluate("e=>Number.parseFloat(getComputedStyle(e).fontSize)")>=16
        p.evaluate("""() => {
          const v=window.visualViewport;
          window.qaAltura=innerHeight;
          Object.defineProperty(v,"height",{configurable:true,get:()=>window.qaAltura});
        }""")
        i.focus()
        # A abertura simulada é atrasada; a tela do sistema não encolhe, o visualViewport sim.
        p.evaluate("""() => {
          window.qaAltura=innerHeight-360;
          visualViewport.dispatchEvent(new Event("resize"));
        }""")
        p.wait_for_function("""id => {
          const r=document.querySelector(id).getBoundingClientRect(),v=window.visualViewport;
          return r.top>=v.offsetTop+2&&r.bottom<=v.offsetTop+v.height-64;
        }""",arg=alvo)
        assert p.evaluate("scrollX===0")
        i.blur()
        p.evaluate("""() => {
          delete visualViewport.height;
          visualViewport.dispatchEvent(new Event("resize"));
        }""")
        assert p.evaluate("!document.documentElement.style.getPropertyValue('--anotar-teclado')")
    def deslize(p,ctx):
        if os.getenv("ANOTAR_WEBKIT"):return
        try: can=ctx.new_cdp_session(p)
        except Exception: return
        try:
            can.send("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[{"x":230,"y":430}]})
            for x in (205,185,162,142):
                can.send("Input.dispatchTouchEvent",{"type":"touchMove","touchPoints":[{"x":x,"y":432}]})
            can.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
            assert p.evaluate("scrollX===0&&document.documentElement.scrollWidth<=innerWidth")
        finally:can.detach()
    with sync_playwright() as pw:
        b=pw.webkit.launch(headless=True,executable_path=os.getenv("ANOTAR_WEBKIT_EXECUTABLE")) if os.getenv("ANOTAR_WEBKIT") else pw.chromium.launch(channel="msedge",headless=True)
        for w,nome in [(320,"Autor Vdois"),(390,"Master Vdois"),(600,"Admin Vdois"),(768,"Lider Vdois")]:
            ctx=b.new_context(viewport={"width":w,"height":850},is_mobile=w<400,has_touch=w<400)
            p=ctx.new_page();p.set_default_timeout(6000)
            erros=[];p.on("pageerror",lambda e:erros.append(str(e)))
            assert p.request.post(url+"/api/entrar",data={"nome":nome,"senha":"9876"}).ok
            p.goto(url)
            expect(p.locator("#v2-registrar")).to_be_visible()
            principal="meus" if w==320 else "registros"
            assert p.locator("#tabs .tab:visible").evaluate_all("n=>n.map(e=>e.dataset.p||'mais')")==["registrar",principal,"designacao","nao-em-casa","mais"]
            if w==320:expect(p.locator('#tabs [data-p="registros"]')).to_be_hidden()
            else:expect(p.locator('#tabs [data-p="meus"]')).to_be_hidden()
            expect(p.locator("#v2-data-papel")).to_be_hidden()
            expect(p.locator("#v2-hora-papel")).to_be_hidden()
            expect(p.locator("#v2-terr-opcoes")).to_be_visible()
            expect(p.locator("#v2-terr-opcoes button")).to_have_count(30)
            expect(p.get_by_text("Mais campos da visita",exact=True)).to_have_count(0)
            expect(p.locator("#v2-rua")).to_be_hidden()
            if w<400: deslize(p,ctx)
            p.locator("#v2-terr-opcoes [data-terr='4']").click()
            expect(p.locator("#v2-rua")).to_be_visible()
            if w<400: teclado(p,"#v2-rua")
            p.locator("#v2-rua").fill("Rua Tela "+str(w))
            p.get_by_role("button",name="Confirmar rua",exact=True).click()
            expect(p.locator("#v2-registrar .v2-resultados #v2-numero")).to_be_visible()
            if w<400: teclado(p,"#v2-numero")
            expect(p.locator("#v2-data-papel")).to_be_hidden()
            assert p.evaluate("""() => {
              const a=document.querySelector("#v2-numero").getBoundingClientRect(), b=document.querySelector(".v2-resultados button.v2-nc").getBoundingClientRect();
              return Math.abs((a.top+a.bottom)-(b.top+b.bottom))<2 && a.right<=b.left;
            }""")
            assert p.locator(".v2-resultados button.v2-conversa").evaluate("e=>getComputedStyle(e).backgroundColor")=="rgb(230, 240, 251)"
            if os.getenv("ANOTAR_CAPTURAS") and w==320:p.screenshot(path="local-v2-registrar.png",full_page=True)
            p.locator("#v2-numero").fill("925 ac 3. 25")
            expect(p.locator("#v2-numero")).to_have_value("925 ac 3. 25")
            if w==320:
                p.locator("#v2-registrar .v2-outros").get_by_role("button",name="Outros resultados").click()
                m=p.locator("#ficha")
                expect(m.get_by_role("heading",name="Outros resultados")).to_be_visible()
                assert m.get_by_role("button",name="Não visitar",exact=True).evaluate("e=>getComputedStyle(e).backgroundColor")=="rgb(229, 244, 232)"
                assert m.get_by_role("button",name="Estudo",exact=True).evaluate("e=>getComputedStyle(e).backgroundColor")=="rgb(229, 244, 232)"
                m.get_by_role("button",name="Fechar",exact=True).click()
                expect(m).to_be_hidden()
            p.locator("#v2-registrar .v2-resultados button.v2-nc").click()
            p.locator("#v2-numero").fill("927")
            p.locator("#v2-registrar .v2-resultados button.v2-nc").click()
            if w==320:
                p.reload()
                expect(p.locator("#v2-rua")).to_have_value("Rua Tela 320")
                expect(p.locator("#v2-registrar")).to_contain_text("Não em casa")
            p.locator("#v2-registrar .v2-acoes").get_by_text("Tentar de novo").click()
            espera=p.locator(".v2-repetir").get_by_text("Atendeu")
            expect(espera).to_have_count(2)
            espera.first.click()
            expect(p.get_by_role("button",name="Outra volta")).to_be_disabled()
            espera.first.click()
            p.locator("#v2-registrar .v2-acoes").get_by_text("Enviar e encerrar").click()
            if w==320:
                p.evaluate("""() => {
                  const original=window.fetch.bind(window);
                  window.concluirVisitas=[];
                  window.fetch=(url,opts)=>url==="/api/visitas"&&opts?.method==="POST"
                    ?new Promise(resolve=>window.concluirVisitas.push(()=>resolve(original(url,opts))))
                    :original(url,opts);
                }""")
            p.locator("#excluir-ok").click()
            if w==320:
                expect(p.locator("#excluir")).to_be_hidden()
                expect(p.locator("#v2-rua")).to_have_value("")
                expect(p.locator("#v2-status")).not_to_have_text("Enviado!")
                p.evaluate("""() => {
                  const original=window.fetch;
                  const fila=window.concluirVisitas;
                  const t=setInterval(()=>{for(const enviar of fila.splice(0))enviar();},50);
                  setTimeout(()=>clearInterval(t),4000);
                }""")
            expect(p.locator("#v2-status")).to_have_text("Enviado!")
            expect(p.locator("#v2-rua")).to_have_value("")
            expect(p.locator("#v2-numero")).to_be_hidden()
            expect(p.locator("#v2-registrar .v2-acoes")).to_be_hidden()
            if w==320:p.locator('#tabs [data-p="meus"]').click()
            else:
                p.locator("#tab-mais").click()
                p.locator('#mais-abas [data-p="meus"]').click()
            expect(p.locator('[data-periodo="campanha"]')).to_have_attribute("aria-pressed","true")
            if w==390:expect(p.locator("#v2-lixeira-meus")).to_be_visible()
            else:expect(p.locator("#v2-lixeira-meus")).to_be_hidden()
            if w<400:
                teclado(p,"#busca")
                deslize(p,ctx)
            card=p.locator("#lista .v2-card-registro").filter(has_text="Rua Tela "+str(w)+", 925 ac 3. 25")
            expect(card).to_be_visible()
            assert not card.locator("details.v2-history").evaluate("e=>e.open")
            if w==390:
                p.evaluate("""() => {
                  const v=visualViewport;
                  window.qaAltura=innerHeight;
                  window.qaRolar=[];
                  const orig=window.scrollBy.bind(window);
                  window.scrollBy=a=>{window.qaRolar.push(a);orig(a);};
                  Object.defineProperty(v,"height",{configurable:true,get:()=>window.qaAltura});
                }""")
                p.locator("#busca").focus()
                p.evaluate("""() => {window.qaAltura=innerHeight-68;visualViewport.dispatchEvent(new Event("resize"));}""")
                p.wait_for_timeout(220)
                assert p.evaluate("window.qaRolar.length===0")
                p.locator("#busca").blur()
                p.evaluate("delete visualViewport.height")
            if w==390:
                bmenu=card.get_by_role("button",name="Mais ações deste endereço")
                assert bmenu.evaluate("e=>getComputedStyle(e).borderTopWidth")=="0px"
                expect(card.get_by_role("button",name="Editar endereço")).to_be_visible()
                expect(card.get_by_role("button",name="Editar tentativa")).to_have_count(0)
                bmenu.click()
                expect(card.get_by_role("button",name="Unir endereços")).to_be_visible()
                assert card.locator(".v2-popup-card").evaluate("""el=>{
                  const r=el.getBoundingClientRect(),v=visualViewport, nav=document.querySelector("#tabs").getBoundingClientRect();
                  return r.left>=v.offsetLeft&&r.right<=v.offsetLeft+v.width&&r.top>=v.offsetTop&&r.bottom<=Math.min(nav.top,v.height+v.offsetTop);
                }""")
                expect(card.locator(".v2-popup-card svg")).to_have_count(2)
                p.keyboard.press("Escape")
                card.locator("details.v2-history summary").click()
                for linha in card.locator(".v2-evento").all():
                    assert linha.evaluate("""e=>{
                      const icons=[...e.querySelectorAll('button')].map(x=>x.getBoundingClientRect());
                      return icons.length===2&&Math.abs(icons[0].top-icons[1].top)<1&&icons[1].right<=e.getBoundingClientRect().right+1;
                    }""")
                card.get_by_role("button",name="Editar tentativa").first.click()
                editor=p.locator("#ficha.v2-editar")
                expect(editor.get_by_role("button",name="Fechar",exact=True)).to_be_in_viewport()
                expect(editor.locator('input[type="date"],input[type="time"]')).to_have_count(0)
                expect(editor.get_by_role("combobox")).to_have_count(0)
                editor.locator(".v2-editor-resultados summary").click()
                expect(editor.get_by_role("button",name="Revisita",exact=True)).to_be_visible()
                assert editor.get_by_role("button",name="Estudo",exact=True).evaluate("e=>getComputedStyle(e).backgroundColor")=="rgb(229, 244, 232)"
                assert editor.get_by_role("button",name="Não visitar",exact=True).evaluate("e=>getComputedStyle(e).backgroundColor")=="rgb(229, 244, 232)"
                editor.get_by_role("button",name="Atendeu",exact=True).click()
                assert editor.locator(".v2-editor-resultados summary").evaluate("e=>getComputedStyle(e).backgroundColor")=="rgb(230, 240, 251)"
                expect(editor.locator(".v2-editor-resultados")).to_have_js_property("open",False)
                expect(editor.get_by_role("textbox",name="Rua",exact=True)).to_have_count(0)
                editor.get_by_role("button",name="Fechar",exact=True).click()
                corrigir=card.get_by_role("button",name="Editar endereço")
                corrigir.click()
                expect(editor.locator(".v2-editor-resultados")).to_have_count(0)
                p.evaluate("""() => {
                  window.qaAltura=innerHeight;
                  Object.defineProperty(visualViewport,"height",{configurable:true,get:()=>window.qaAltura});
                }""")
                editor.get_by_role("textbox",name="Rua",exact=True).focus()
                p.evaluate("""() => {window.qaAltura=innerHeight-360;visualViewport.dispatchEvent(new Event("resize"));}""")
                p.wait_for_function("""() => {
                  const b=document.querySelector(".v2-editar-topo button").getBoundingClientRect();
                  return !!document.documentElement.style.getPropertyValue("--anotar-teclado") && b.top>=0 && b.bottom<=visualViewport.height;
                }""")
                editor.get_by_role("textbox",name="Rua",exact=True).blur()
                p.evaluate("delete visualViewport.height")

                p.evaluate("""() => {
                  const original=window.fetch.bind(window);
                  window.fetch=(url,...args)=>String(url).startsWith("https://photon.komoot.io/")
                    ? Promise.resolve(new Response(JSON.stringify({features:[{properties:{name:"Rua Sugestao QA",city:"Porto Alegre"}}]}),{headers:{"content-type":"application/json"}}))
                    : original(url,...args);
                }""")
                editor.get_by_role("textbox",name="Rua",exact=True).fill("Rua Sug")
                editor.get_by_role("button",name="Rua Sugestao QA").click()
                expect(editor.get_by_role("textbox",name="Rua",exact=True)).to_have_value("Rua Sugestao QA")
                editor.get_by_role("button",name="Fechar",exact=True).click()
                expect(editor).to_be_hidden()
                corrigir.click()
                expect(editor.get_by_role("textbox",name="Rua",exact=True)).to_have_value("Rua Tela 390")
                editor.get_by_role("textbox",name="Rua",exact=True).fill("Rua Corrigida QA")
                expect(editor.get_by_role("button",name="Rua Sugestao QA")).to_be_visible()
                with p.expect_response(lambda r:r.request.method=="PUT" and "/api/cards/endereco" in r.url,timeout=6000) as salvo:
                    editor.get_by_role("button",name="Salvar endereço").click()
                assert salvo.value.ok, (salvo.value.status, salvo.value.text())
                expect(editor).to_be_hidden()
                expect(p.locator("#lista").get_by_text("Rua Corrigida QA, 925 ac 3. 25")).to_be_visible()
                p.locator("#abrir-filtros").click()
                expect(p.locator("#f-resultado, #f-result").locator("option[value='eb']")).to_have_count(1)
                assert p.evaluate("""() => {
                  const a=document.querySelector("#v2-pendentes").getBoundingClientRect(), b=document.querySelector("#f-nc").getBoundingClientRect();
                  return Math.abs(a.left-b.left)<2;
                }""")
                p.locator("#abrir-filtros").click()
            if w==320:
                real=p.locator("#lista .v2-card-registro").filter(has_text="Rua Ficticia, 901")
                expect(real.get_by_role("button",name="Acompanhar")).to_be_visible()
                expect(real.locator(".v2-acoes-acomp").get_by_role("button",name="Transferir")).to_be_visible()
                expect(real.locator(".v2-situacao").get_by_role("button",name="Transferir")).to_have_count(0)
                expect(real.locator(".v2-history li")).to_have_count(0)
                real.locator(".v2-history summary").click()
                expect(real.locator(".v2-history li")).not_to_have_count(0)
                expect(real.locator(".v2-history")).to_contain_text("A combinar")
                expect(real.locator(".v2-history")).to_contain_text("Acompanhamento aberto")
                expect(real.get_by_role("button",name="Histórico do acompanhamento")).to_have_count(0)
                real.locator(".v2-history summary").click()
                retorno=real.get_by_role("button",name="Registrar retorno")
                expect(retorno).to_be_visible()
                retorno.click()
                modal=p.locator("#ficha")
                assert modal.locator(".retorno-opcoes button").all_text_contents()==["Remarcar","Aceitou estudo","Não visitar"]
                assert modal.get_by_role("button",name="Aceitou estudo").evaluate("e=>getComputedStyle(e).backgroundColor")=="rgb(229, 244, 232)"
                modal.get_by_role("button",name="Remarcar").click()
                expect(modal.locator("#retorno-dia")).to_be_visible()
                expect(modal.locator("#retorno-hora")).to_be_disabled()
                modal.locator("#retorno-dia").fill(day)
                expect(modal.locator("#retorno-hora")).to_be_enabled()
                modal.locator("#retorno-obs").focus()
                p.wait_for_function("getComputedStyle(document.querySelector('#retorno-obs')).borderTopColor==='rgb(169, 85, 18)'")
                x=modal.get_by_role("button",name="Fechar",exact=True)
                expect(x).to_be_in_viewport()
                assert x.evaluate("e=>getComputedStyle(e).borderTopWidth==='0px'&&!!e.querySelector('svg')")
                expect(modal.get_by_role("button",name="Cancelar",exact=True)).to_have_count(0)
                assert modal.get_by_role("button",name="Não visitar",exact=True).evaluate("e=>getComputedStyle(e).backgroundColor")=="rgb(229, 244, 232)"
                modal.get_by_role("button",name="Não visitar",exact=True).click()
                expect(modal.locator("#retorno-dia")).to_be_hidden()
                modal.get_by_role("button",name="Salvar retorno").click()
                expect(modal.get_by_role("alert")).to_have_text("Informe o motivo em Observações.")
                modal.get_by_role("button",name="Aceitou estudo").click()
                expect(modal.locator("#retorno-obs")).to_be_hidden()
                modal.get_by_role("button",name="Fechar",exact=True).click()
                expect(modal).to_be_hidden()
                retorno.click()
                modal.get_by_role("button",name="Remarcar").click()
                modal.locator("#retorno-dia").fill(day)
                modal.locator("#retorno-hora").fill("14:45")
                modal.locator("#retorno-obs").fill("Voltar depois do almoço.")
                with p.expect_response(lambda r:r.request.method=="POST" and r.url.endswith("/retorno-campanha")) as salvo:
                    modal.get_by_role("button",name="Salvar retorno").click()
                assert salvo.value.status==201
                expect(modal).to_be_hidden()
                expect(real).to_contain_text("14:45")
                real.locator(".v2-history summary").click()
                expect(real.locator(".v2-history")).to_contain_text("Voltar depois do almoço.")
                expect(real.locator(".v2-history").get_by_text("Remarcar",exact=True)).to_have_count(1)
                real.locator(".v2-history summary").click()
                expect(real.locator(".v2-card-head .v2-selo")).to_have_count(0)
                expect(real.locator(".v2-situacao .v2-selo")).to_have_count(1)
                expect(real.locator(".v2-ficha")).to_have_count(0)
                if os.getenv("ANOTAR_CAPTURAS"):p.screenshot(path="local-v2-meus.png",full_page=True)
            if w==320:
                p.locator("#abrir-filtros").click()
                p.locator("#v2-pendentes").check()
                expect(p.locator("#lista")).to_contain_text("Rua Ficticia")
                outro=p.locator("#lista .v2-card-registro").filter(has_text="Rua Ficticia, 901")
                expect(outro.locator(".v2-card-head").get_by_role("button",name="Acompanhar")).to_be_visible()
                menu_acomp=outro.locator(".v2-card-head").get_by_role("button",name="Mais ações deste endereço")
                expect(menu_acomp).to_be_visible()
                transferir=outro.locator(".v2-acoes-acomp").get_by_role("button",name="Transferir")
                expect(transferir).to_be_visible()
                assert transferir.evaluate("""b=>{
                  const r=b.getBoundingClientRect(),c=b.closest(".v2-card-registro").getBoundingClientRect();
                  return r.left>=c.left&&r.right<=c.right&&b.scrollWidth<=b.clientWidth;
                }""")
                menu_acomp.scroll_into_view_if_needed()
                p.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
                menu_acomp.click()
                expect(outro.get_by_role("button",name="Arquivar acompanhamento")).to_be_visible()
                p.keyboard.press("Escape")
                outro.get_by_text("Próxima visita:").click()
                expect(p.locator("#fi-dia")).to_have_value(day)
                p.locator("#ficha").get_by_role("button",name="Fechar",exact=True).click()
            p.locator('#tabs [data-p="registrar"]').click()
            expect(p.locator("#v2-rua")).to_be_visible()
            expect(p.locator("#v2-rua")).to_have_value("")
            p.locator("#v2-rua").fill("Rua Inicio outro lote")
            p.get_by_role("button",name="Confirmar rua",exact=True).click()
            p.locator("#v2-registrar .v2-acoes").get_by_text("Nova rua",exact=True).click()
            expect(p.locator("#v2-rua")).to_be_visible()
            expect(p.locator("#v2-rua")).to_have_value("")
            p.locator("#tab-mais").click()
            expect(p.locator('#mais-abas [data-p="mural"]')).to_be_visible()
            expect(p.locator('#mais-abas [data-p="agenda"]')).to_be_hidden()
            expect(p.locator('#mais-abas [data-p="registros"]')).to_be_hidden()
            if w==320:expect(p.locator('#mais-abas [data-p="meus"]')).to_be_hidden()
            else:expect(p.locator('#mais-abas [data-p="meus"]')).to_be_visible()
            p.locator('#mais-abas [data-p="mural"]').click()
            expect(p.locator("#mural")).to_be_visible()
            if w==390:
                expect(p.locator("#mural-modo")).to_be_visible()
            else:
                expect(p.locator("#mural-modo")).to_be_hidden()
            p.locator("#tab-mais").click()
            for atalho in ("#piloto-registro-abrir",'#mais-abas [data-p="piloto-registros"]',
                           '#mais-abas [data-p="treinamento"]',"#tut-abrir","#versao1-anotar"):
                expect(p.locator(atalho)).to_be_hidden()
            if w==390:
                p.locator('#mais-abas [data-p="admin"]').click()
                expect(p.locator("#tut-admin")).to_be_hidden()
                assert p.request.get(url+"/piloto-registro").ok
                p.goto(url+"/#piloto-registros")
                expect(p.locator("#piloto-registros")).to_be_visible()
                p.goto(url+"/#treinamento")
                expect(p.locator("#treino-videos")).to_be_visible()
                uid=p.request.get(url+"/api/eu").json()["id"]
                p.evaluate("id => localStorage.setItem('anotar-versao:'+id, '1')",uid)
                p.goto(url)
                expect(p.locator("#v2-registrar")).to_be_visible()
                p.locator("#tab-mais").click()
                expect(p.locator('#mais-abas [data-p="agenda"]')).to_be_hidden()
            else:
                assert not p.request.get(url+"/piloto-registro").ok
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"), w
            assert not erros,erros
            if w==390 and os.getenv("ANOTAR_CAPTURAS"):
                antigo=ctx.new_page()
                antigo.goto(url+"/piloto-registro")
                expect(antigo.locator("#terr-opcoes button")).to_have_count(30)
                antigo.locator("#terr-opcoes button").filter(has_text="4").first.click()
                antigo.locator("#rua").fill("Rua Tela 390")
                antigo.locator("#confirmar-rua").click()
                expect(antigo.locator("#coleta")).to_be_visible()
                antigo.screenshot(path="local-piloto-lado.png",full_page=True)
            ctx.close()
        def abrir_grupos(p):
            dias=p.locator("#registros details.dia")
            expect(dias.first).to_be_visible()
            for dia in dias.all():
                if not dia.evaluate("e=>e.open"):dia.locator(":scope > summary").click()
                for turno in dia.locator("details.reg-turno").all():
                    if not turno.evaluate("e=>e.open"):turno.locator(":scope > summary").click()
        for w in (320,390):
            ctx=b.new_context(viewport={"width":w,"height":850},is_mobile=True,has_touch=True)
            p=ctx.new_page()
            assert p.request.post(url+"/api/entrar",data={"nome":"Master Vdois","senha":"9876"}).ok
            p.goto(url)
            p.locator('#tabs [data-p="registros"]').click()
            p.locator('#periodos [data-periodo="campanha"], #registros [data-periodo="campanha"]').first.click()
            abrir_grupos(p)
            estudo=p.locator("#registros .v2-card-registro").filter(has_text="925 ac 3. 26")
            expect(estudo.locator(".v2-situacao .v2-selo")).to_have_text("Estudo")
            estudo.locator(".v2-history summary").click()
            expect(estudo.locator(".v2-evento .v2-selo")).to_have_text("Estudo")
            cores=estudo.locator(".v2-selo").evaluate_all("(els)=>els.map(e=>getComputedStyle(e).backgroundColor)")
            assert cores==["rgb(229, 244, 232)"]*2,cores
            for numero,resultado,cor in [("9991","nao_visitar","rgb(229, 244, 232)"),
                ("X-925 #3","conversa","rgb(230, 240, 251)")]:
                card=p.locator("#registros .v2-card-registro").filter(has_text=numero)
                card.locator(".v2-history summary").click()
                expect(card.locator(f'.v2-selo[data-resultado="{resultado}"]')).to_have_count(2)
                cores=card.locator(f'.v2-selo[data-resultado="{resultado}"]').evaluate_all(
                    "(els)=>els.map(e=>getComputedStyle(e).backgroundColor)")
                assert cores==[cor]*2,cores
            nc=p.locator("#registros .v2-card-registro").filter(has_text="X-925 #3").locator('.v2-history [data-resultado="nc"]')
            assert nc.evaluate("e=>getComputedStyle(e).backgroundColor===getComputedStyle(document.body).getPropertyValue('--soft').trim() || getComputedStyle(e).color==='rgb(138, 69, 0)'")
            assert estudo.evaluate("""card=>{
                const row=card.querySelector('.v2-evento'), rect=row.getBoundingClientRect();
                const [editar,lixeira]=[...row.querySelectorAll('button')].map(x=>x.getBoundingClientRect());
                const data=row.querySelector('.v2-data-card'), selo=row.querySelector('.v2-selo');
                return Math.abs(editar.top-lixeira.top)<1&&lixeira.right<=rect.right+1&&
                  (data.getBoundingClientRect().right<=selo.getBoundingClientRect().left+1||data.getBoundingClientRect().bottom<=selo.getBoundingClientRect().top+1)&&data.scrollWidth<=data.clientWidth+1&&
                  selo.scrollWidth<=selo.clientWidth+1&&document.documentElement.scrollWidth<=innerWidth;
            }"""),w
            expect(estudo.locator(".v2-card-head").get_by_role("button",name="Editar endereço")).to_be_visible()
            if w == 390:
                p.locator("#abrir-filtros").click()
                filtro=p.locator("#f-result")
                expect(filtro.locator("option[value='eb']")).to_have_count(1)
                with p.expect_response(lambda r:"/api/visitas?" in r.url and "resultado=eb" in r.url):
                    filtro.select_option("eb")
                # Reabrir o primeiro grupo após trocar o filtro.
                abrir_grupos(p)
                expect(estudo).to_be_visible()
                expect(p.locator("#registros .v2-card-registro").filter(has_text="Rua Credito Vdois")).to_have_count(0)
                with p.expect_response(lambda r:"/api/visitas?" in r.url and "resultado=" in r.url):
                    filtro.select_option("")
                abrir_grupos(p)
                corrigir=p.locator("#registros .v2-card-registro").filter(has_text="Rua Credito Vdois")
                corrigir.locator(".v2-history summary").click()
                expect(corrigir.locator(".v2-history")).to_contain_text("Publicador: Colega Vdois")
                corrigir.get_by_role("button",name="Editar tentativa").first.click()
                editor=p.locator("#ficha")
                editor.get_by_text("Corrigir publicador",exact=True).click()
                campo=editor.get_by_label("Quem fez a visita?")
                campo.select_option(label="Autor Vdois")
                with p.expect_response(lambda r:r.request.method=="PUT" and r.url.endswith("/publicador")) as trocou:
                    editor.get_by_role("button",name="Salvar publicador").click()
                assert trocou.value.ok,trocou.value.text()
                expect(editor).to_be_hidden()
            ctx.close()
        ctx=b.new_context(viewport={"width":320,"height":568},is_mobile=True,has_touch=True)
        p=ctx.new_page()
        p.set_default_timeout(6500)
        assert p.request.post(url+"/api/entrar",data={"nome":"Master Vdois","senha":"9876"}).ok
        p.goto(url)
        p.locator("#tab-mais").click()
        p.locator('#mais-abas [data-p="usuarios"]').click()
        filtros=p.locator("#u-abrir-filtros")
        expect(filtros).to_have_attribute("aria-label","Filtros de usuários")
        filtros.click()
        mod=p.locator("#u-modal-filtros")
        voltar=mod.get_by_role("button",name="Fechar",exact=True)
        assert filtros.evaluate("e=>e.matches('.funil.solo') && !!e.querySelector('svg')")
        assert voltar.evaluate("e=>getComputedStyle(e).borderTopWidth==='0px' && !!e.querySelector('svg')")
        expect(voltar).to_be_in_viewport()
        mod.locator("#fu-tipo").select_option("publicador")
        mod.locator("#u-datas summary").click()
        mod.locator("#fu-cal-grade button").first.click()
        assert mod.evaluate("e=>{e.scrollTop=e.scrollHeight;return e.scrollTop>0}")
        assert voltar.evaluate("e=>{const r=e.getBoundingClientRect();return r.y>=0&&r.bottom<=visualViewport.height}")
        voltar.click()
        expect(mod).to_be_hidden()
        expect(filtros).to_be_focused()
        expect(filtros).to_have_attribute("aria-label","Filtros de usuários")
        filtros.click()
        expect(mod.locator("#fu-tipo")).to_have_value("")
        expect(mod.locator("#fu-cal-resumo")).to_have_text("Selecionar período")
        mod.locator("#fu-tipo").select_option("publicador")
        p.keyboard.press("Escape")
        expect(mod).to_be_hidden()
        filtros.click()
        expect(mod.locator("#fu-tipo")).to_have_value("")
        mod.locator("#fu-tipo").select_option("publicador")
        mod.get_by_role("button",name="Ver resultados").click()
        expect(mod).to_be_hidden()
        expect(filtros).to_have_attribute("aria-label","Filtros de usuários (1 ativo)")
        assert filtros.evaluate("e=>e.classList.contains('ativo') && !!e.querySelector('svg') && !e.textContent.trim()")
        filtros.click()
        mod.get_by_role("button",name="Limpar").click()
        mod.get_by_role("button",name="Ver resultados").click()
        expect(filtros).to_have_attribute("aria-label","Filtros de usuários")
        p.get_by_role("button",name="Editar Autor Vdois",exact=True).click()
        ficha=p.locator("#ficha")
        expect(ficha.get_by_role("button",name="Fechar",exact=True)).to_be_in_viewport()
        p.add_style_tag(content="#ficha.saindo{animation:none!important}")
        ficha.get_by_role("button",name="Fechar",exact=True).click()
        expect(ficha).to_be_hidden()
        p.get_by_role("button",name="Histórico de login de Autor Vdois",exact=True).click()
        expect(ficha.get_by_role("button",name="Fechar",exact=True)).to_be_in_viewport()
        ficha.get_by_role("button",name="Fechar",exact=True).click()
        expect(ficha).to_be_hidden()
        p.get_by_role("button",name="Trocar minha senha",exact=True).click()
        senha=p.locator("#senha")
        expect(senha.get_by_role("button",name="Fechar",exact=True)).to_be_in_viewport()
        senha.get_by_role("button",name="Fechar",exact=True).click()
        expect(senha).to_be_hidden()
        (p.locator('#tabs [data-p="nao-em-casa"]').click() if p.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (p.locator("#tab-mais").click(),p.locator('#mais-abas [data-p="nao-em-casa"]').click()))
        p.locator(".nc-encerradas > summary").click()
        lista=p.locator(".nc-encerradas .nc-card").filter(has_text="Lista fictícia para excluir")
        lista.get_by_role("button",name="Excluir lista encerrada").click()
        dialogo=p.locator("dialog.nc-modal[open]")
        x=dialogo.get_by_role("button",name="Fechar",exact=True)
        expect(x).to_be_in_viewport()
        assert x.evaluate("e=>getComputedStyle(e).borderTopWidth==='0px'&&getComputedStyle(e).backgroundColor==='rgba(0, 0, 0, 0)'&&!!e.querySelector('svg')")
        p.keyboard.press("Escape")
        expect(dialogo).to_be_hidden()
        expect(lista).to_be_visible()
        lista.get_by_role("button",name="Excluir lista encerrada").click()
        with p.expect_response(lambda r:"/api/nao-em-casa/listas/" in r.url and r.request.method=="POST") as resp:
            dialogo.get_by_role("button",name="Excluir lista",exact=True).click()
        assert resp.value.ok
        expect(lista).to_have_count(0)
        expect(p.locator(".nc-encerradas")).to_have_js_property("open",True)
        ctx.close()
        ctx=b.new_context(viewport={"width":320,"height":650},is_mobile=True,has_touch=True)
        p=ctx.new_page();p.set_default_timeout(6500)
        assert p.request.post(url+"/api/entrar",data={"nome":"Autor Vdois","senha":"9876"}).ok
        p.goto(url)
        p.locator("#v2-terr-opcoes [data-terr='4']").click()
        p.locator("#v2-rua").fill("Rua Estudo Fictício QA")
        p.get_by_role("button",name="Confirmar rua",exact=True).click()
        p.locator("#v2-numero").fill("1351")
        p.locator("#v2-registrar .v2-outros").get_by_role("button",name="Outros resultados").click()
        p.locator("#ficha").get_by_role("button",name="Estudo",exact=True).click()
        modal=p.locator("#ficha")
        expect(modal.get_by_role("heading",name="Estudo",exact=True)).to_be_visible()
        modal.locator("#v2-edit-nome").fill("Moradora fictícia")
        confirmar=modal.get_by_role("button",name="Confirmar",exact=True)
        confirmar.tap()
        expect(modal.get_by_role("alert")).to_have_text("Confirme que a pessoa concordou em guardar o contato.")
        expect(modal.locator("#v2-edit-cons")).to_be_focused()
        modal.locator("#v2-edit-cons").check()
        expect(modal.locator("p[role=alert]")).to_be_empty()
        expect(modal.locator("#v2-edit-cons")).not_to_have_attribute("aria-invalid","true")
        modal.locator("#v2-edit-obs").fill("Estudo confirmado no teste")
        confirmar.tap()
        expect(modal).to_be_hidden()
        p.locator("#v2-registrar .v2-acoes").get_by_text("Enviar e encerrar").click()
        with p.expect_response(lambda r:r.request.method=="POST" and r.url.endswith("/api/visitas")) as enviado:
            p.locator("#excluir-ok").click()
        assert enviado.value.status==201
        fichas=p.request.get(url+"/api/agenda").json()["minhas"]
        ficha=next(f for f in fichas if f["numero"]=="1351")
        assert ficha["estado"]=="aceito" and ficha["contato"]=="Moradora fictícia" and not ficha["telefone"]
        ctx.close()
        b.close()
    srv.shutdown()
    print("INTERFACE_V2_320_390_768_OK")

if __name__ == "__main__":
    import sys
    run("--browser" in sys.argv, "--transfer-ui" in sys.argv, "--turno-ui" in sys.argv)
