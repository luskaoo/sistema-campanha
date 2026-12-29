"""Official NC wizard, add-only safety and isolated Master test switch."""
import os, sys, time, re
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from datetime import datetime,timedelta,timezone
from threading import Thread
from unittest.mock import patch
from werkzeug.serving import make_server
with TemporaryDirectory(prefix="anotar-nc-oficial-") as tmp:
    os.environ["DB_PATH"]=str(Path(tmp)/"teste.db")
    import app,designacao
    def conta(nome,tipo="publicador"):
        u=app.salvar_usuario(nome,"","1234",tipo,1)
        with closing(app.db()) as db,db:db.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?",(u["id"],))
        c=app.app.test_client()
        assert c.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200
        return c,u["id"]
    master,mid=conta("Master Oficial NC","master")
    lider,lid=conta("Dirigente Oficial NC","dirigente")
    pessoas=[conta("Pessoa "+n+" NC") for n in ["Ana","Bia","Clara","Dora","Eva","Flora","Gabi","Helena"]]
    ids=[u for _,u in pessoas]
    with closing(app.db()) as c,c:
        for i in ids:designacao.salvar(c,"saida_classificacao:"+str(i),{"grupo":"M","faixa":"Adulto"})
        dia=datetime.now(timezone(timedelta(hours=-3)))-timedelta(hours=1)
        for n in range(1,41):
            c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
                VALUES(?,?,'Teste','Rua Ficticia',?,'nc',0,?,1,?,1)""",(dia.date().isoformat(),dia.strftime("%H:%M"),str(100+n),1 if n<=20 else 2,ids[n%len(ids)]))
    saida="/api/saidas/nc"; rota="/api/nao-em-casa"
    def estado():return master.get(saida).json
    def agir(**kw):
        d=estado();r=master.post(saida,json={"id":d["id"],"rev":d["rev"],**kw});assert r.status_code==200,r.json;return r.json
    def req(grupos,modo="duplas"):
        d=estado()
        return dict(usuarios=[g[0] for g in grupos],limite=2,territorio=[1,2],saida_id=d["id"],saida_rev=d["rev"],grupos_novos=[{"ids":g} for g in grupos],modo_nc=modo)
    def gerar(r):
        v=master.post(rota+"/gerar",json=r);assert v.status_code==200,v.json;return v.json
    def salvar(r,v):
        return master.post(rota+"/gerar",json={**r,"listas":{str(l["usuario"]):[{"local":a["local"],"origem":a["origem"]} for a in l["casas"]] for l in v["listas"]}})
    st=agir(acao="iniciar")
    assert st["encerramento_manual"] and st["expira"]==designacao.SEM_PRAZO
    for i in ids[:4]:agir(acao="presenca",usuario=i,presente=True)
    r=req([ids[:2]]); v=gerar(r); assert not master.get(rota+"/gestao").json["listas"]
    assert salvar(r,v).status_code==201
    a=master.get(rota+"/gestao").json["listas"][0]
    assert a["dupla"]==ids[:2]
    assert master.post(rota+"/gerar",json=req([[ids[1],ids[2]]])).status_code==409
    r=req([ids[2:4]]);v=gerar(r);assert salvar(r,v).status_code==201
    ls=master.get(rota+"/gestao").json["listas"]
    assert len(ls)==2 and next(l for l in ls if l["id"]==a["id"])==a
    assert len({c["local"] for l in ls for c in l["casas"]})==4
    for i in ids[4:6]:agir(acao="presenca",usuario=i,presente=True)
    r=req([[ids[4]],[ids[5]]],"individual");v=gerar(r);assert salvar(r,v).status_code==201
    assert salvar(r,v).status_code==409
    ls=master.get(rota+"/gestao").json["listas"]
    assert len(ls)==4 and next(l for l in ls if l["id"]==a["id"])==a
    assert master.post(rota+"/listas/enviar-anotar",json={"listas":[a["id"]],"confirmar":True}).status_code==200
    for cl,_ in pessoas[:2]:
        assert cl.get(rota+"/minhas").json["listas"][0]["id"]==a["id"]
    # Lists persist beyond the previous shift limit; the external invitation is independently bounded.
    lista_id=a["id"]; ext=app.app.test_client()
    link=master.post(rota+f"/listas/{lista_id}",json={"acao":"link"})
    assert link.status_code==201,link.json
    token=link.json["link"].split("#nc-")[1]
    assert time.time()<link.json["expira"]<=time.time()+designacao.VALIDADE_LINK
    externo=ext.post(rota+"/externo",json={"token":token})
    assert externo.status_code==200 and not externo.json["listas"][0]["encerramento_manual"]
    assert abs(externo.json["listas"][0]["expira"]-link.json["expira"])<.1
    casa=externo.json["listas"][0]["casas"][0]["id"]
    futuro=time.time()+24*3600
    with patch("time.time",return_value=futuro):
        assert estado()["ativa"] and estado()["encerramento_manual"]
        assert next(l for l in pessoas[0][0].get(rota+"/minhas").json["listas"] if l["id"]==lista_id)["encerramento_manual"]
        assert next(l for l in master.get(rota+"/gestao").json["listas"] if l["id"]==lista_id)["ativa"]
        assert ext.post(rota+"/externo",json={"token":token}).status_code==410
        assert ext.post(rota+"/externo",json={"token":token,"casa":casa,"resultado":"nc","quando":futuro*1000}).status_code==410
        novo=master.post(rota+f"/listas/{lista_id}",json={"acao":"link"})
        assert novo.status_code==201
        assert ext.post(rota+"/externo",json={"token":novo.json["link"].split("#nc-")[1]}).status_code==200
    agir(acao="encerrar")
    assert not estado()["ativa"] and not pessoas[0][0].get(rota+"/minhas").json["listas"]
    assert ext.post(rota+"/externo",json={"token":token}).status_code==410
    print("NC_TURNO_MANUAL_LINK_TEMPORARIO_OK")
    print("NC_OFICIAL_ADITIVO_INDIVIDUAL_DUPLAS_PRESERVA_LISTAS_OK")
    if "--ui" in sys.argv:
        from playwright.sync_api import sync_playwright,expect
        server=make_server("127.0.0.1",0,app.app,threaded=True)
        Thread(target=server.serve_forever,daemon=True).start();base=f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as pw:
                br=pw.chromium.launch(channel="msedge",headless=True)
                for w in (320,390,1024):
                    cx=br.new_context(viewport={"width":w,"height":850},service_workers="block",is_mobile=w<400,has_touch=w<400)
                    pg=cx.new_page();pg.set_default_timeout(12000);errs=[];pg.on("pageerror",lambda e:errs.append(str(e)))
                    assert cx.request.post(base+"/api/entrar",data={"nome":"Master Oficial NC","senha":"1234"}).ok
                    pg.goto(base);(pg.locator('#tabs [data-p="nao-em-casa"]').click() if pg.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (pg.locator("#tab-mais").click(),pg.locator('#mais-abas [data-p="nao-em-casa"]').click()))
                    expect(pg.get_by_text("Presença fechada",exact=True)).to_be_visible()
                    expect(pg.locator("#nc-teste-abrir")).to_be_visible()
                    expect(pg.locator("#nc-reiniciar")).to_be_disabled()
                    expect(pg.locator("#nc-encerrar")).to_have_count(0)
                    turno_btn=pg.locator("#nc-abrir-presenca")
                    expect(turno_btn).to_have_text("Iniciar")
                    assert turno_btn.evaluate("b=>getComputedStyle(b).backgroundColor==='rgb(33, 107, 67)'&&b.previousElementSibling.classList.contains('des-cabecalho')&&b.getBoundingClientRect().height>=44")
                    expect(pg.locator("#nao-em-casa .des-topo-acoes button:visible")).to_have_count(2)
                    expect(pg.locator(".nc-fluxo .saida-etapas")).to_be_hidden()
                    turno_btn.click()
                    expect(turno_btn).to_have_text("Encerrar lista")
                    assert turno_btn.evaluate("b=>getComputedStyle(b).backgroundColor==='rgb(161, 34, 44)'")
                    expect(pg.get_by_text("Quem está presente?",exact=True).first).to_be_visible()
                    expect(pg.locator(".nc-lista-presentes input[type=checkbox]:visible").first).to_be_visible()
                    expect(pg.get_by_text("Ações da saída",exact=True)).to_have_count(0)
                    pg.locator("#nao-em-casa .des-cabecalho").screenshot(path=f".qa-venv/v189-nc-cabecalho-{w}.png")
                    # The master-only action shares the heading row; no floating orphan controls.
                    pg.evaluate("document.fonts.ready")
                    assert pg.evaluate("""() => {
                        const r=s=>document.querySelector(s).getBoundingClientRect();
                        const h=r('#nc-titulo'), t=r('#nc-teste-abrir'), x=r('.nc-cabecalho');
                        const steps=[...document.querySelectorAll('#nc-app .ncp-etapas button')].map(b=>b.getBoundingClientRect());
                        const actions=[...document.querySelectorAll('#nc-app .ncp-acoes>button')].map(b=>b.getBoundingClientRect());
                        const card=r('#nc-app .nc-fluxo-palco>.nc-card'), f=r('.nc-listas-ferramentas');
                        const search=r('.nc-listas-ferramentas input'), view=r('.nc-listas-ferramentas button');
                        const ck=r('.nc-lista-presentes input[type=checkbox]');
                        return Math.abs((h.top+h.bottom)-(t.top+t.bottom))<3 && t.right<=x.right+1 &&
                            steps.length===3 && steps.every(b=>b.width>=44&&b.height>=44&&Math.abs(b.top-steps[0].top)<1) &&
                            actions.length===2 && actions[0].right+6<=actions[1].left &&
                            Math.abs(actions[0].top-actions[1].top)<1 && Math.abs(actions[0].left-card.left)<2 &&
                            Math.abs(actions[1].right-card.right)<2 && Math.abs(f.left-card.left)<2 &&
                            (innerWidth<600 ? view.top>=search.bottom+6&&Math.abs(view.right-search.right)<2 : view.left>=search.right+6) &&
                            ck.width<=25&&ck.height<=25 && document.documentElement.scrollWidth<=innerWidth+1;
                    }""")
                    pg.screenshot(path=f".qa-venv/nc-presenca-{w}.png",full_page=True)
                    pg.locator("#tab-mais").click()
                    expect(pg.locator('[data-p="nc-piloto"]')).not_to_be_visible()
                    expect(pg.locator('[data-p="designacao-piloto"]')).not_to_be_visible()
                    pg.locator("#tab-mais").click()
                    pg.locator(".nc-lista-presentes label").filter(has_text="Pessoa Ana NC").locator("input").check()
                    expect(pg.get_by_text("1 presente sem lista",exact=True)).to_be_visible()
                    pg.get_by_role("button",name="Atualizar",exact=True).click()
                    expect(pg.get_by_text("Listas atualizadas.",exact=True)).to_be_visible()
                    expect(pg.locator(".nc-lista-presentes label").filter(has_text="Pessoa Ana NC").locator("input")).to_be_checked()
                    pg.locator(".nc-lista-presentes label").filter(has_text="Pessoa Bia NC").locator("input").check()
                    alternar=pg.locator("#nc-app [data-pres-toggle]:visible")
                    alternar.click()
                    expect(alternar).to_have_attribute("aria-expanded","false")
                    expect(pg.locator("#nc-app .saida-presenca-corpo:visible")).to_have_count(0)
                    expect(pg.get_by_label("Validade da presença")).to_have_count(0)
                    alternar.click()
                    expect(pg.locator("#nc-app [data-pres-id]:checked")).to_have_count(2)
                    expect(turno_btn).to_have_text("Encerrar lista")
                    assert set(estado()["turno"]["presentes"])==set(ids[:2])
                    assert estado()["encerramento_manual"] and estado()["turno"]["expira"]==designacao.SEM_PRAZO
                    assert not master.get("/api/saidas/designacao").json["ativa"]
                    alternar=pg.locator("#nc-app [data-pres-toggle]:visible")
                    alternar.click()
                    expect(alternar).to_have_attribute("aria-expanded","false")
                    pg.get_by_role("button",name="Atualizar",exact=True).click()
                    expect(alternar).to_have_attribute("aria-expanded","false")
                    alternar.click()
                    expect(alternar).to_have_attribute("aria-expanded","true")
                    expect(pg.locator("#nc-app [data-pres-id]:checked")).to_have_count(2)
                    prox=pg.get_by_role("button",name="Continuar",exact=True)
                    assert prox.evaluate("b=>{const c=getComputedStyle(b);return c.backgroundColor==='rgb(255, 128, 0)'&&c.borderTopStyle==='solid'&&b.getBoundingClientRect().height>=44}")
                    prox.click()
                    expect(pg.get_by_text("Como vamos trabalhar?",exact=True)).to_be_visible()
                    expect(pg.locator("#nc-fluxo-horas")).to_have_count(0)
                    pg.locator("#nc-fluxo-limite").fill("2")
                    assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                    pg.screenshot(path=f".qa-venv/nc-oficial-{w}.png")
                    prox=pg.get_by_role("button",name="Gerar listas",exact=True)
                    assert prox.evaluate("b=>{const c=getComputedStyle(b);return c.backgroundColor==='rgb(255, 128, 0)'&&c.borderTopStyle==='solid'&&b.getBoundingClientRect().height>=44}")
                    prox.click()
                    expect(pg.get_by_text("Prévia das listas",exact=True)).to_be_visible()
                    expect(pg.locator(".nc-previa-pessoa")).to_have_count(1)
                    assert "pessoa ana nc" in pg.locator(".nc-previa-pessoa").inner_text().lower()
                    prox=pg.get_by_role("button",name="Salvar listas",exact=True)
                    expect(pg.locator("#nc-app .saida-proximos").get_by_role("button",name="Salvar listas")).to_be_visible()
                    assert prox.evaluate("b=>{const c=getComputedStyle(b);return c.backgroundColor==='rgb(255, 128, 0)'&&c.borderTopStyle==='solid'&&b.getBoundingClientRect().height>=44}")
                    prox.click()
                    expect(pg.get_by_text("Saída em andamento",exact=True)).to_be_visible()
                    expect(pg.locator("#nc-app [data-pres-toggle]:visible")).to_have_attribute("aria-expanded","false")
                    atual=[l for l in master.get(rota+"/gestao").json["listas"] if l["ativa"]]
                    assert len(atual)==1 and len(atual[0]["casas"])==2,atual
                    pg.get_by_role("button",name="Minhas listas",exact=True).click()
                    marcar=pg.get_by_role("button",name="Marcar presença",exact=True)
                    expect(marcar).to_be_visible()
                    assert marcar.evaluate("b=>getComputedStyle(b).backgroundColor==='rgb(33, 107, 67)'&&!!b.querySelector('svg')")
                    pg.get_by_role("button",name="Gerenciar listas",exact=True).click()
                    expect(pg.locator("#nc-abrir-presenca")).to_have_text("Encerrar lista")
                    pg.locator("#nc-abrir-presenca").click()
                    pg.locator("dialog[open]").get_by_role("button",name="Fechar").click()
                    assert [l for l in master.get(rota+"/gestao").json["listas"] if l["ativa"]]==atual
                    pg.locator("#nc-reiniciar").click()
                    pg.locator("dialog[open]").get_by_role("button",name="Reiniciar",exact=True).click()
                    expect(pg.get_by_text("Quem está presente?",exact=True).first).to_be_visible()
                    assert [l for l in master.get(rota+"/gestao").json["listas"] if l["ativa"]]==atual
                    pg.locator("#nc-teste-abrir").click()
                    expect(pg.locator("#ncp-app .ncp-presentes")).to_be_visible()
                    expect(pg.locator("#ncp-reiniciar")).to_be_visible()
                    expect(pg.locator("#ncp-presenca-topo")).to_have_text("Encerrar lista")
                    expect(pg.get_by_role("link",name="Sair do teste")).to_be_visible()
                    pg.locator("#ncp-app input[type=checkbox]").first.check()
                    pg.locator("#ncp-reiniciar").click()
                    pg.locator("dialog[open]").get_by_role("button",name="Reiniciar",exact=True).click()
                    expect(pg.locator("#ncp-app .ncp-presentes")).to_be_visible()
                    expect(pg.locator("#ncp-app input[type=checkbox]").first).not_to_be_checked()
                    pg.get_by_role("link",name="Sair do teste").click()
                    expect(pg.get_by_text("Saída em andamento",exact=True)).to_be_visible()
                    assert [l for l in master.get(rota+"/gestao").json["listas"] if l["ativa"]]==atual
                    pg.locator('#tabs [data-p="designacao"]').click()
                    expect(pg.locator("#des-teste-alternar")).to_have_attribute("aria-label","Modo de teste")
                    expect(pg.locator("#des-iniciar")).to_have_text("Iniciar")
                    pg.locator("#des-iniciar").click()
                    expect(pg.locator("#des-iniciar")).to_have_text("Encerrar designação")
                    assert estado()["ativa"]
                    pg.locator("#des-iniciar").click()
                    pg.get_by_role("button",name="Encerrar",exact=True).click()
                    expect(pg.locator("#des-iniciar")).to_have_text("Iniciar")
                    pg.locator("#des-teste-alternar").click()
                    expect(pg.locator("#des-titulo")).to_have_text("Designações (piloto)")
                    expect(pg.locator("#des-teste-alternar")).to_have_attribute("aria-label","Sair do teste")
                    pg.get_by_role("link",name="Sair do teste").click()
                    expect(pg.locator("#des-titulo")).to_have_text("Designação")
                    assert [l for l in master.get(rota+"/gestao").json["listas"] if l["ativa"]]==atual
                    assert not errs,errs
                    (pg.locator('#tabs [data-p="nao-em-casa"]').click() if pg.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (pg.locator("#tab-mais").click(),pg.locator('#mais-abas [data-p="nao-em-casa"]').click()))
                    expect(pg.locator("#nc-abrir-presenca")).to_have_text("Encerrar lista")
                    pg.locator("#nc-abrir-presenca").click()
                    pg.locator("dialog[open]").get_by_role("button",name="Encerrar",exact=True).click()
                    expect(pg.locator("dialog[open]")).to_have_count(0)
                    expect(pg.locator("#nc-abrir-presenca")).to_have_text("Iniciar")
                    assert not [l for l in master.get(rota+"/gestao").json["listas"] if l["ativa"]]
                    cx.close()
                cx=br.new_context(viewport={"width":390,"height":850},service_workers="block")
                pg=cx.new_page();assert cx.request.post(base+"/api/entrar",data={"nome":"Dirigente Oficial NC","senha":"1234"}).ok
                pg.goto(base);(pg.locator('#tabs [data-p="nao-em-casa"]').click() if pg.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (pg.locator("#tab-mais").click(),pg.locator('#mais-abas [data-p="nao-em-casa"]').click()));expect(pg.locator("#nc-teste-abrir")).not_to_be_visible()
                pg.get_by_role("button",name="Gerenciar listas",exact=True).click()
                expect(pg.get_by_text("Presença fechada",exact=True)).to_be_visible()
                expect(pg.locator("#nc-reiniciar")).to_be_disabled()
                expect(pg.locator("#nc-abrir-presenca")).to_have_text("Iniciar")
                expect(pg.locator("#nao-em-casa .des-topo-acoes button:visible")).to_have_count(1)
                pg.get_by_role("button",name="Minhas listas",exact=True).click()
                expect(pg.locator("#nc-abrir-presenca")).to_be_hidden()
                expect(pg.locator("#nc-reiniciar")).to_be_hidden()
                expect(pg.locator("#nc-encerrar")).to_have_count(0)
                pg.locator('#tabs [data-p="designacao"]').click();expect(pg.locator("#des-teste-alternar")).not_to_be_visible()
                cx.close();br.close()
            print("NC_OFICIAL_UI_320_390_1024_TESTE_MASTER_OK")
        finally:server.shutdown()
