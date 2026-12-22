"""Territory activity and shared filter on a synthetic database."""
import os
import time
from contextlib import closing
from datetime import date, timedelta
from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server


def run():
    with TemporaryDirectory(prefix="anotar-territorios-") as tmp:
        os.environ["DB_PATH"] = str(Path(tmp)/"isolado.db")
        import app
        hoje = date.fromisoformat(app.hoje_pt())
        with closing(app.db()) as c,c:
            outra = c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES ('Outra', 'outra', 0)").lastrowid
        assert app.salvar_usuario("Master Terr QA","","9876","master",1)
        assert app.salvar_usuario("Local Terr QA","","9876","publicador",1)
        assert app.salvar_usuario("Outro Terr QA","","9876","publicador",outra)
        def entrar(nome):
            cl=app.app.test_client()
            assert cl.post("/api/entrar",json={"nome":nome,"senha":"9876"}).status_code==200
            return cl
        local=entrar("Local Terr QA"); outro=entrar("Outro Terr QA"); master=entrar("Master Terr QA")
        uid=local.get("/api/eu").json["id"]
        assert app.app.test_client().get("/api/territorios/situacao").status_code==401
        with closing(app.db()) as c,c:
            for terr,idade,cid,excluido,res,retorno,acomp in [
                    (1,0,1,None,"conversa",0,None),(2,14,1,None,"conversa",0,None),
                    (3,15,1,None,"conversa",0,None),(4,-1,1,None,"conversa",0,None),
                    (5,0,1,time.time(),"conversa",0,None),(6,0,outra,None,"conversa",0,None),
                    (7,0,1,None,"conversa",0,None),(9,0,1,None,"nc",0,None),
                    (10,0,1,None,"re",0,None),(11,0,1,None,"eb",0,None),
                    (12,0,1,None,"nao_visitar",0,None),(13,0,1,None,"conversa",1,None),
                    (14,0,1,None,"conversa",0,100)]:
                c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,congregacao_id,territorio,usuario_id,excluido,retorno_campanha,acomp_id)
                      VALUES(?,'09:00','Local Terr QA',?,?,?,?,?,?,?,?,?,?)""",
                      ((hoje-timedelta(days=idade)).isoformat(),"Rua Teste "+str(terr),str(terr),res,int(res!="nc"),cid,str(terr),uid,excluido,retorno,acomp))
            lid=c.execute("INSERT INTO rapido_links(chave,congregacao_id,autor_id,criado,expira) VALUES ('teste',1,?,?,?)",(uid,time.time(),time.time()+3600)).lastrowid
            c.execute("INSERT INTO rapido_territorios VALUES (?,8)",(lid,))
            c.execute("INSERT INTO rapido_lotes VALUES (?, 'lote','Teste','Rua Oito','rua oito','turno',?)",(lid,time.time()))
            c.execute("INSERT INTO rapido_linhas VALUES (?, 'lote', 0, '8', 'atendeu', ?, 1)",(lid,time.time()))
            lid_nc=c.execute("INSERT INTO rapido_links(chave,congregacao_id,autor_id,criado,expira) VALUES ('teste-nc',1,?,?,?)",(uid,time.time(),time.time()+3600)).lastrowid
            c.execute("INSERT INTO rapido_territorios VALUES (?,15)",(lid_nc,))
            c.execute("INSERT INTO rapido_lotes VALUES (?, 'lote','Teste','Rua Quinze','rua quinze','turno',?)",(lid_nc,time.time()))
            c.execute("INSERT INTO rapido_linhas VALUES (?, 'lote', 0, '15', 'nc', ?, 1)",(lid_nc,time.time()))
        mapa=Path(app.pasta_mapas(1)); mapa.mkdir(parents=True,exist_ok=True)
        (mapa/"7.inativo").touch()
        expected={"congregacao":1,"inativos":[7],"recentes":[1,2,7,8],"dia":hoje.isoformat()}
        assert local.get("/api/territorios/situacao").json==expected
        assert master.get("/api/territorios/situacao").json==expected
        assert outro.get("/api/territorios/situacao").json["recentes"]==[6]
        with closing(app.db()) as c,c:
            c.execute("INSERT INTO rapido_exclusoes VALUES (?, 'lote',0,?,?)",(lid,uid,time.time()))
        assert local.get("/api/territorios/situacao").json["recentes"]==[1,2,7]
        server=make_server("127.0.0.1",0,app.app,threaded=True)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        url=f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="msedge",headless=True)
                for w,nome,aba in [(320,"Local Terr QA","meus"),(390,"Master Terr QA","registros"),(1024,"Master Terr QA","registros")]:
                    ctx=browser.new_context(viewport={"width":w,"height":850},is_mobile=w<400,has_touch=w<400)
                    p=ctx.new_page();p.set_default_timeout(6500)
                    assert p.request.post(url+"/api/entrar",data={"nome":nome,"senha":"9876"}).ok
                    p.goto(url)
                    grade=p.locator("#v2-terr-opcoes")
                    expect(grade.locator("button.terr-recente")).to_have_count(2)
                    expect(grade.locator("[data-terr='1']")).to_have_css("background-color","rgb(232, 244, 234)")
                    expect(grade.locator("[data-terr='3']")).to_have_css("background-color","rgb(255, 255, 255)")
                    expect(grade.locator("[data-terr='7']")).to_be_disabled()
                    assert not grade.locator("[data-terr='7']").evaluate("e=>e.classList.contains('terr-recente')")
                    p.locator(f'#tabs [data-p="{aba}"]').click()
                    p.locator("#abrir-filtros").click()
                    assert p.evaluate("Math.abs(document.querySelector('#f-terr-abrir').getBoundingClientRect().height-document.querySelector('#f-ordem').getBoundingClientRect().height)<2")
                    p.locator("#f-terr-abrir").click()
                    grade=p.locator("#f-terr-grade")
                    expect(grade.locator("button")).to_have_count(31)
                    expect(grade.locator("[data-terr='7']")).to_be_enabled()
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    grade.locator("[data-terr='2']").click()
                    expect(grade).to_be_hidden()
                    expect(p.locator("#f-terr")).to_have_value("2")
                    expect(p.locator("#f-terr-abrir span")).to_have_text("2")
                    p.locator("#f-terr-abrir").click()
                    expect(grade.locator("[data-terr='2']")).to_have_attribute("aria-pressed","true")
                    grade.locator("[data-terr='']").click()
                    expect(p.locator("#f-terr")).to_have_value("")
                    expect(p.locator("#f-terr-abrir span")).to_have_text("Todos")
                    ctx.close()
                browser.close()
        finally:
            server.shutdown();thread.join(timeout=5)
        print("TERRITORIOS_RECENTES_E_FILTROS_320_390_1024_OK")


if __name__=="__main__":
    run()
