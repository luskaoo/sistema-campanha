"""Retomada da prévia, concorrência e presença exclusivamente com dados sintéticos."""
import os,sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from werkzeug.serving import make_server

with TemporaryDirectory(prefix="anotar-saida-protegida-") as tmp:
    os.environ["DB_PATH"]=str(Path(tmp)/"teste.sqlite")
    import app,designacao
    def conta(nome,papel):
        u=app.salvar_usuario(nome,"","1234",papel,1)
        with closing(app.db()) as c,c:
            c.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?",(u["id"],))
            designacao.salvar(c,"saida_classificacao:"+str(u["id"]),dict(grupo="H",faixa="Adulto"))
        cli=app.app.test_client()
        assert cli.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200
        return cli,u["id"]
    master,mid=conta("Master Proteção QA","master")
    lider,lid=conta("Dirigente Proteção QA","dirigente")
    lucas,uid=conta("Lucas Fictício QA","publicador")
    late,lateid=conta("Atrasado Fictício QA","publicador")
    campo,campoid=conta("Campo Fictício QA","publicador")
    ncp="/api/saidas/nc";des="/api/saidas/designacao";nc="/api/nao-em-casa"
    def state(cli=master,rota=ncp):return cli.get(rota).json
    def agir(cli,rota,acao,status=200,**j):
        d=state(cli,rota)
        r=cli.post(rota,json={"acao":acao,"id":d["id"],"rev":d["rev"],**j})
        assert r.status_code==status,(acao,r.status_code,r.json)
        return r.json
    s=agir(master,ncp,"iniciar")
    agir(lider,ncp,"iniciar",403)
    agir(master,ncp,"iniciar",409)
    agir(lucas,ncp,"presenca",presente=True)
    rev=state()["rev"]
    agir(lucas,ncp,"presenca",presente=True)
    assert state()["rev"]==rev
    agir(master,ncp,"reiniciar",409,confirmar_reinicio=True)
    # Same authenticated user gets two different screens; silent switching is prohibited.
    agir(lider,des,"iniciar")
    agir(campo,des,"presenca",presente=True)
    agir(lucas,des,"presenca",409,presente=True)
    assert state(lucas)["presente"] and not state(lucas,des)["presente"]
    assert state(lucas,des)["presente_outra_saida"]
    when=datetime.now(timezone(timedelta(hours=-3)))-timedelta(hours=1)
    with closing(app.db()) as c,c:
        for n in range(10):
            c.execute("INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id) VALUES(?,?,?,?,?,'nc',0,6,1,?,1)",(when.date().isoformat(),when.strftime("%H:%M"),"QA","Rua Fictícia",str(100+n),uid))
    d=state()
    req=dict(usuarios=[uid],limite=3,territorio=[6],saida_id=d["id"],saida_rev=d["rev"],grupos_novos=[{"ids":[uid]}],modo_nc="individual",persistir_previa=True)
    r=master.post(nc+"/gerar",json=req);assert r.status_code==200,r.json
    p=r.json["previa"]
    assert len(p["dados"]["listas"][0]["casas"])==3
    assert state()["turno"]["previa_nc"]==p
    assert "turno" not in state(lucas) and "turno" not in state(lider)
    assert master.post(nc+"/gerar",json=req).status_code==409
    assert lider.post(nc+"/previa",json={"acao":"cancelar","saida_id":s["id"],"token_previa":p["token"],"confirmar":True}).status_code==403
    assert master.post(nc+"/previa",json={"acao":"cancelar","saida_id":s["id"],"token_previa":p["token"]}).status_code==409
    # Save one manual edit, then opening elsewhere must show the exact edited selection.
    refs={str(uid):[{k:a[k] for k in ("local","origem")} for a in p["dados"]["listas"][0]["casas"][:2]]}
    edit=master.post(nc+"/previa",json={"acao":"editar","saida_id":s["id"],"token_previa":p["token"],"listas":refs})
    assert edit.status_code==200,edit.json
    p2=edit.json["previa"]
    assert p2["token"]!=p["token"] and len(p2["originais"])==3 and len(p2["dados"]["listas"][0]["casas"])==2
    assert master.post(nc+"/previa",json={"acao":"editar","saida_id":s["id"],"token_previa":p["token"],"listas":refs}).status_code==409
    agir(late,ncp,"presenca",presente=True)
    assert state()["turno"]["previa_nc"]==p2
    if "--ui" in sys.argv:
        from playwright.sync_api import sync_playwright, expect
        srv=make_server("127.0.0.1",0,app.app,threaded=True)
        Thread(target=srv.serve_forever,daemon=True).start()
        base=f"http://127.0.0.1:{srv.server_port}"
        try:
            with sync_playwright() as pw:
                br=pw.chromium.launch(channel="msedge",headless=True)
                for w in (390,1024):
                    ctx=br.new_context(viewport={"width":w,"height":850}, service_workers="block",is_mobile=w<400,has_touch=w<400)
                    assert ctx.request.post(base+"/api/entrar",data={"nome":"Master Proteção QA","senha":"1234"}).ok
                    pg=ctx.new_page();pg.set_default_timeout(12000);errors=[];pg.on("pageerror",lambda e:errors.append(str(e)))
                    def abrir_nc():
                        if pg.locator('#tabs [data-p="nao-em-casa"]').is_visible():pg.locator('#tabs [data-p="nao-em-casa"]').click()
                        else:pg.locator("#tab-mais").click();pg.locator('#mais-abas [data-p="nao-em-casa"]').click()
                    pg.goto(base);abrir_nc()
                    expect(pg.get_by_role("button",name="Salvar listas",exact=True)).to_be_visible()
                    expect(pg.locator(".nc-previa-quantidade")).to_contain_text("2")
                    expect(pg.locator("#nc-reiniciar")).to_be_disabled()
                    pg.get_by_role("button",name="Voltar",exact=True).click()
                    pg.locator(".ncp-etapas button").nth(2).click()
                    expect(pg.locator(".nc-previa-quantidade")).to_contain_text("2")
                    pg.locator('#tabs [data-p="registrar"]').click();abrir_nc()
                    expect(pg.locator(".nc-previa-quantidade")).to_contain_text("2")
                    pg.reload()
                    expect(pg.locator(".nc-previa-quantidade")).to_contain_text("2")
                    assert state()["turno"]["previa_nc"]==p2
                    assert not errors,errors
                    ctx.close()
                ctx=br.new_context(viewport={"width":390,"height":850},service_workers="block")
                assert ctx.request.post(base+"/api/entrar",data={"nome":"Lucas Fictício QA","senha":"1234"}).ok
                pg=ctx.new_page();pg.goto(base)
                expect(pg.locator("#des-atalho-registro")).to_be_hidden()
                pg.locator('#tabs [data-p="designacao"]').click()
                expect(pg.locator("#des-presenca")).to_have_count(0)
                expect(pg.get_by_text("Já estás presente em Não em Casa.",exact=False)).to_be_visible()
                abrir_nc()
                expect(pg.get_by_text("Presença confirmada",exact=True)).to_be_visible()
                ctx.close();br.close()
        finally:srv.shutdown()
    # Stale global revision is safe when a valid preview token and all refs are revalidated.
    r=master.post(nc+"/gerar",json={**p2["req"],"listas":refs});assert r.status_code==201,r.json
    assert not state()["turno"].get("previa_nc")
    assert master.post(nc+"/gerar",json={**p2["req"],"listas":refs}).status_code==409
    assert len(master.get(nc+"/gestao").json["listas"])==1
    assert state(lucas)["presente"] and state(late)["presente"]
    agir(master,ncp,"encerrar")
    assert not state()["ativa"]
    assert state(lider,des)["ativa"]
    print("PREVIA_PERSISTENTE_NAVEGACAO_RELOAD_EDICAO_CONCORRENCIA_PRESENCA_OK")
