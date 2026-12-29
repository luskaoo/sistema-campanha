"""Master-only pilot: real logic, temporary fictitious database; never writes real lists."""
import os,re,time,json
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from datetime import datetime,timedelta,timezone
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from werkzeug.serving import make_server

with TemporaryDirectory(prefix="nc-piloto-") as tmp:
    os.environ["DB_PATH"]=str(Path(tmp)/"teste.db")
    import app,designacao
    def conta(nome,tipo="publicador"):
        u=app.salvar_usuario(nome,"","1234",tipo,1)
        with closing(app.db()) as db,db:db.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?",(u["id"],))
        c=app.app.test_client()
        assert c.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200
        return c,u["id"]
    master,mid=conta("Master Piloto NC","master")
    lider,lid=conta("Dirigente Piloto NC","dirigente")
    pessoas=[conta("Pessoa "+n+" NC") for n in ["Ana","Bia","Clara","Dora","Eva","Flora"]]
    outsider,_=conta("Outro Piloto NC")
    with closing(app.db()) as c,c:
        for _,i in pessoas:
            designacao.salvar(c,"saida_classificacao:"+str(i),{"grupo":"M","faixa":"Adulto"})
        dia=datetime.now(timezone(timedelta(hours=-3)))-timedelta(hours=1)
        for n in range(1,31):
            c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
                VALUES(?,?,'Teste','Rua Ficticia',?,'nc',0,?,1,?,1)""",(dia.date().isoformat(),dia.strftime("%H:%M"),str(100+n),1 if n<=20 else 2,pessoas[n%6][1]))
    def snapshot():
        with closing(app.db()) as c:
            return {t:[tuple(x) for x in c.execute("SELECT * FROM "+t+" ORDER BY rowid")] for t in ("visitas","marcos","nc_listas","nc_casas","nc_retornos","nc_voltas","nc_links","auditoria")}
    before=snapshot()
    rota="/api/nao-em-casa/piloto"
    assert lider.get(rota).status_code==403 and outsider.post(rota,json={}).status_code==403
    d=master.get(rota).json
    assert d["simulacao"] and d["disponiveis"]==30,d
    ids=[-u for _,u in pessoas]
    req={"modo":"duplas","grupos":[{"ids":ids[:2]},{"ids":ids[2:4]}],"limite":2,"territorios":[1],"excluir":[]}
    r=master.post(rota,json=req)
    assert r.status_code==200,r.json
    assert all(len(l["casas"])==2 for l in r.json["listas"])
    assert all(a["territorio"]==1 for l in r.json["listas"] for a in l["casas"])
    cs=[a["chave"] for l in r.json["listas"] for a in l["casas"]]
    r2=master.post(rota,json={**req,"grupos":[{"ids":ids[4:]}],"excluir":cs})
    assert r2.status_code==200 and not any(a["chave"] in cs for l in r2.json["listas"] for a in l["casas"])
    assert master.post(rota,json={**req,"listas":[[cs[0]],[cs[0]]]}).status_code==409
    assert master.post(rota,json={**req,"grupos":[{"ids":[ids[0],ids[0]]}]}).status_code==400
    individual=master.post(rota,json={**req,"modo":"individual","grupos":[{"ids":[ids[0]]},{"ids":[ids[1]]}]}).json
    assert individual["simulacao"] and all(len(l["ids"])==1 and len(l["casas"])==2 for l in individual["listas"])
    assert snapshot()==before
    server=make_server("127.0.0.1",0,app.app,threaded=True);Thread(target=server.serve_forever,daemon=True).start();base=f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as pw:
            br=pw.chromium.launch(channel="msedge",headless=True)
            for w in (320,390,1024):
                ctx=br.new_context(viewport={"width":w,"height":850},service_workers="block",is_mobile=w<400,has_touch=w<400)
                pg=ctx.new_page();pg.set_default_timeout(12000);errs=[];writes=[]
                pg.on("pageerror",lambda e:errs.append(str(e)))
                pg.on("request",lambda r:writes.append(r.url) if r.method in ("POST","PUT","DELETE") and "/api/" in r.url and not r.url.endswith(rota) and not r.url.endswith("/api/entrar") else None)
                assert ctx.request.post(base+"/api/entrar",data={"nome":"Master Piloto NC","senha":"1234"}).ok
                pg.goto(base+"/#/nc-piloto")
                expect(pg.locator("#ncp-app .ncp-presentes")).to_be_visible()
                for n in ["Ana","Bia","Clara","Dora"]:
                    pg.get_by_role("checkbox",name=re.compile("Pessoa "+n,re.I)).check()
                pg.get_by_role("button",name="Continuar").click()
                expect(pg.locator(".ncp-config")).to_be_visible()
                assert pg.evaluate("""()=>{let c=[...document.querySelectorAll('.ncp-config .ncp-campo')];let r=c.map(x=>x.lastElementChild.getBoundingClientRect());let modos=[...document.querySelectorAll('.ncp-modos button')].map(x=>x.getBoundingClientRect());let p=document.querySelector('.ncp-acoes .nc-primario');return c.length===2&&Math.max(...r.map(x=>x.right))-Math.min(...r.map(x=>x.right))<2&&r[0].width<=105&&r.every(x=>x.height>=43)&&modos[1].top>=modos[0].bottom&&Math.abs(modos[0].left-modos[1].left)<2&&getComputedStyle(p).backgroundColor!=='rgba(0, 0, 0, 0)'&&p.getBoundingClientRect().width>document.querySelector('.ncp-acoes .ghost').getBoundingClientRect().width&&document.documentElement.scrollWidth<=innerWidth+1}""")
                pg.screenshot(path=f".qa-venv/ncp-organizar-{w}.png")
                pg.locator("#ncp-app input[type=number]").fill("2")
                pg.locator("#ncp-app button").filter(has_text=re.compile("^Todos$")).click()
                modal=pg.locator("dialog.ncp-modal[open]")
                modal.get_by_role("button",name="Território 1",exact=True).click()
                modal.get_by_role("button",name="Aplicar").click()
                pg.get_by_role("button",name="Gerar listas",exact=True).click()
                expect(pg.locator(".ncp-lista-head")).to_have_count(2)
                cards=pg.locator(".ncp-lista-head")
                a=cards.first.inner_text();b=cards.last.inner_text()
                pg.get_by_role("button",name="Trocar participante").first.click()
                sels=modal.locator("select")
                sels.nth(1).select_option(index=1)
                modal.get_by_role("button",name="Aplicar troca").click()
                assert cards.first.inner_text()!=a and cards.last.inner_text()!=b
                nomesAntes=[x.inner_text() for x in cards.all()]
                pg.get_by_role("button",name="Simular envio").click()
                modal.get_by_role("button",name="Confirmar teste").click()
                expect(pg.get_by_text("Saída em andamento",exact=True)).to_be_visible()
                assert len(cards.all())==2
                # Actual publicador rendering, no POST to production routes; one click records locally.
                pg.get_by_role("button",name="Ver como publicador",exact=True).last.click()
                modal.locator("select").select_option(value=str(ids[4]))
                marcar=modal.get_by_role("button",name="Marcar presença",exact=True)
                expect(marcar).to_be_visible()
                assert marcar.evaluate("b=>getComputedStyle(b).backgroundColor==='rgb(33, 107, 67)'&&!!b.querySelector('svg')")
                modal.locator("select").select_option(value=str(ids[0]))
                expect(modal.get_by_text("Lista recebida (piloto)",exact=True)).to_be_visible()
                modal.get_by_role("button",name="Não em casa",exact=True).first.click()
                expect(modal.get_by_text("1 trabalhadas · 1 pendentes",exact=True)).to_be_visible()
                modal.get_by_role("button",name="Fechar").click()
                pg.locator("#ncp-app [data-pres-toggle]:visible").click()
                for n in ["Eva","Flora"]:pg.get_by_role("checkbox",name=re.compile("Pessoa "+n,re.I)).check()
                expect(pg.locator("#ncp-app [data-card-presentes]")).to_contain_text("2 presentes sem lista")
                pg.get_by_role("button",name="Gerar listas para 2 presentes").click()
                expect(pg.locator("#ncp-app .saida-quatro-etapas [aria-current=step]")).to_contain_text("Organizar")
                pg.get_by_role("button",name="Gerar listas",exact=True).click()
                expect(cards).to_have_count(1)
                pg.get_by_role("button",name="Simular envio").click();modal.get_by_role("button",name="Confirmar teste").click()
                expect(cards).to_have_count(3)
                assert [x.inner_text() for x in cards.all()][:2]==nomesAntes
                assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                # Refresh clears simulated state and doesn't change the existing real NC screen.
                expect(pg.locator("#ncp-presenca-topo")).to_have_text("Encerrar lista")
                pg.locator("#ncp-presenca-topo").click()
                modal.get_by_role("button",name="Encerrar",exact=True).click()
                expect(pg.get_by_text("Presença fechada",exact=True)).to_be_visible()
                expect(pg.locator("#ncp-presenca-topo")).to_have_text("Iniciar")
                pg.locator("#ncp-presenca-topo").click()
                expect(pg.locator("#ncp-app .ncp-presentes")).to_be_visible()
                pg.reload();expect(pg.locator("#ncp-app .ncp-presentes")).to_be_visible()
                expect(pg.locator("#ncp-app input:checked")).to_have_count(0)
                (pg.locator('#tabs [data-p="nao-em-casa"]').click() if pg.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (pg.locator("#tab-mais").click(),pg.locator('#mais-abas [data-p="nao-em-casa"]').click()))
                expect(pg.get_by_text("Presença fechada",exact=True)).to_be_visible()
                assert not writes,writes
                assert not errs,errs
                ctx.close()
            ctx=br.new_context(viewport={"width":390,"height":850},service_workers="block")
            pg=ctx.new_page();assert ctx.request.post(base+"/api/entrar",data={"nome":"Pessoa Ana NC","senha":"1234"}).ok
            pg.goto(base+"/#/nc-piloto");expect(pg.locator("#nc-piloto")).not_to_be_visible();pg.locator("#tab-mais").click();expect(pg.locator('[data-p="nc-piloto"]')).not_to_be_visible()
            ctx.close();br.close()
    finally:server.shutdown()
    assert snapshot()==before
    print("NC_PILOTO_MASTER_320_390_1024_SEM_GRAVACAO_OK",flush=True)
