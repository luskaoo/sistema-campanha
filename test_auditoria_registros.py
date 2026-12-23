"""Regressões da auditoria; banco isolado, sem dados reais."""
import os,time
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from werkzeug.serving import make_server

def run():
    with TemporaryDirectory(prefix="anotar-auditoria-") as tmp:
        os.environ["DB_PATH"]=str(Path(tmp)/"qa.sqlite")
        import app
        def conta(nome,tipo,cong=1):
            uid=app.salvar_usuario(nome,"","1234",tipo,cong)["id"]
            cl=app.app.test_client()
            assert cl.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200
            return cl,uid
        m,_=conta("Master Auditoria","master")
        a,aid=conta("Autor Auditoria","publicador")
        b,bid=conta("Colega Auditoria","publicador")
        with closing(app.db()) as c,c:
            outra=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES('Outro QA','outro qa',0)").lastrowid
        d,_=conta("Dirigente Fora","dirigente",outra)
        base="/api/visitas?agrupar=1&unificado=1&periodo=campanha"
        def visita(cl,n,r,h="08:00",**more):
            j=dict(data=app.hoje_pt(),hora=h,endereco="Rua Ficticia Auditoria",numero=str(n),territorio="4",resultado=r,**more)
            resp=cl.post("/api/visitas",json=j)
            assert resp.status_code==201,resp.json
            return resp.json["id"]
        def corrigir(cl,vid,anterior,res,obs="",obs_anterior="",conf=True):
            return cl.put("/api/visitas/"+str(vid),json=dict(resultado=res,resultado_anterior=anterior,obs=obs,obs_anterior=obs_anterior,so_tentativa=True,numero_livre=True,confirmar=conf))
        for n,res in ((201,"conversa"),(202,"re")):
            vid=visita(a,n,res,**({"contato":"Morador ficticio","contato_tel":"51987654321","consentiu":True} if res=="re" else {}))
            assert corrigir(m,vid,res,"eb",conf=False).status_code==409
            assert corrigir(m,vid,res,"eb").status_code==200
            f=next(x for x in a.get("/api/agenda").json["minhas"] if x["numero"]==str(n))
            assert f["estado"]=="aceito" and f["aceito_dia"]==app.hoje_pt() and f["dono"]
            assert not f["dia"] and not f["hora"]
            if n==202: assert f["contato"]=="Morador ficticio"
        vid=visita(a,203,"nc")
        resumo=m.get(base+"&resumo_dias=1").json
        assert corrigir(m,vid,"nc","conversa").status_code==200
        r=corrigir(a,vid,"nc","nc","Observação nova")
        assert r.status_code==409 and r.json["recarregar"]
        assert corrigir(a,vid,"conversa","conversa","Observação nova").status_code==200
        resumo2=m.get(base+"&resumo_dias=1").json
        assert resumo2["dias"]==resumo["dias"] and resumo2["revisao"]!=resumo["revisao"]
        assert "Observação nova" not in str(resumo2)
        visita(a,301,"nc")
        visita(a,302,"nc")
        visita(d,301,"conversa","10:00",obs="Secreto outra congregação")
        x="/api/nao-em-casa"
        req=dict(usuarios=[bid],limite=10,territorio=[4],horas=4)
        previa=m.post(x+"/gerar",json=req).json
        dados={str(bid):[{"local":c["local"],"origem":c["origem"]} for l in previa["listas"] for c in l["casas"] if c["numero"]=="301"]}
        lid=m.post(x+"/gerar",json=dict(req,listas=dados)).json["listas"][0]
        assert m.post(x+f"/listas/{lid}",json={"acao":"anotar"}).status_code==200
        casa=b.get(x+"/minhas").json["listas"][0]["casas"][0]["id"]
        assert b.post(x+f"/minhas/{lid}",json=dict(casa=casa,resultado="atendeu",quando=time.time()*1000)).status_code==201
        meu=next(c for c in a.get(base+"&aparelho=test").json if c["numero"]=="301")
        assert len(meu["tentativas"])==1
        assert meu["ultima_compartilhada"]["resultado"]=="conversa" and meu["ultima_compartilhada"]["nomes"]==["Colega Auditoria"]
        assert len(meu["tentativas_compartilhadas"])==1
        assert set(meu["ultima_compartilhada"])=={"id","data","hora","resultado","falou","nomes","compartilhada"}
        assert "Secreto outra congregação" not in str(meu)
        # Novo link externo com duas tentativas, ambas marcadas como originadas pelo link.
        previa=m.post(x+"/gerar",json=req).json
        dados={str(bid):[{"local":c["local"],"origem":c["origem"]} for l in previa["listas"] for c in l["casas"] if c["numero"]=="302"]}
        lid=m.post(x+"/gerar",json=dict(req,listas=dados)).json["listas"][0]
        token=m.post(x+f"/listas/{lid}",json={"acao":"link"}).json["link"].split("#nc-")[1]
        pub=app.app.test_client()
        cid=pub.post(x+"/externo",json={"token":token}).json["listas"][0]["casas"][0]["id"]
        for t,res in enumerate(("nc","atendeu"),1):
            assert pub.post(x+"/externo",json=dict(token=token,casa=cid,tentativa=t,resultado=res,quando=time.time()*1000)).status_code==201
        assert m.post(x+f"/revisar/{cid}",json={"acao":"confirmar"}).status_code==200
        card=next(c for c in m.get(base).json if c["numero"]=="302")
        assert [t.get("registro_rapido",False) for t in card["tentativas"]]==[False,True,True]
        # Interface real: atualiza card de NC com histórico de ambas as pessoas, mantendo total próprio.
        srv=make_server("127.0.0.1",0,app.app,threaded=True)
        Thread(target=srv.serve_forever,daemon=True).start()
        url=f"http://127.0.0.1:{srv.server_port}"
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="msedge",headless=True)
                context=browser.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,service_workers="block")
                page=context.new_page()
                assert page.request.post(url+"/api/entrar",data={"nome":"Autor Auditoria","senha":"1234"}).ok
                page.goto(url);page.locator('#tabs [data-p="meus"]').click()
                card=page.locator(".v2-card-registro").filter(has_text="Rua Ficticia Auditoria, 301")
                expect(card.locator(".v2-situacao .v2-selo")).to_have_text("Atendeu")
                expect(card).to_contain_text("Colega Auditoria")
                card.locator("summary").first.click()
                expect(card.locator(".v2-history li")).to_have_count(2)
                expect(card.locator(".v2-history")).to_contain_text("Autor Auditoria")
                assert card.locator(".v2-history li").filter(has_text="Colega Auditoria").locator("button").count()==0
                context.close()
                # Mesmo número de cards: atualização do resumo invalida o detalhe aberto.
                context=browser.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,service_workers="block")
                page=context.new_page()
                assert page.request.post(url+"/api/entrar",data={"nome":"Master Auditoria","senha":"1234"}).ok
                page.goto(url);page.locator('#tabs [data-p="registros"]').click()
                page.locator("#lista details.dia > summary").first.click()
                turno=page.locator("#lista details.reg-turno[data-turno=manha]")
                expect(turno).to_be_visible()
                if not turno.evaluate("e=>e.open"):turno.locator("summary").first.click()
                card=page.locator(".v2-card-registro").filter(has_text="Rua Ficticia Auditoria, 203")
                expect(card).to_be_visible()
                card.locator("summary").first.click()
                expect(card).to_contain_text("Observação nova")
                assert corrigir(m,vid,"conversa","conversa","Observação atualizada","Observação nova").status_code==200
                page.evaluate("carregarRegistros('atualizar')")
                expect(card).to_contain_text("Observação atualizada")
                context.close();browser.close()
        finally:srv.shutdown()
    print("AUDITORIA_ESTUDO_CONCORRENCIA_HISTORICO_REVISAO_ORIGEM_OK")

if __name__=="__main__":run()
