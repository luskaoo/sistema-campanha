"""The full numbered tile opens assigned groups even if the geographic map is incomplete."""
import os
from pathlib import Path
from contextlib import closing
from PIL import Image
from tempfile import TemporaryDirectory
from threading import Thread

from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright, expect

with TemporaryDirectory(prefix="anotar-consulta-quadras-") as td:
    os.environ["DB_PATH"] = str(Path(td) / "qa.sqlite")
    import app
    master = app.salvar_usuario("Master QA", "", "1234", "master", 1)["id"]
    ids = [app.salvar_usuario("Pessoa Oficial "+str(i),"","1234","publicador",1)["id"] for i in range(1,3)]
    import designacao
    with closing(app.db()) as c,c:
        for i in ids:
            c.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?",(i,))
            designacao.salvar(c,"saida_classificacao:"+str(i),{"grupo":"H","faixa":"Adulto"})
    mapas = Path(app.pasta_mapas(1));mapas.mkdir(parents=True,exist_ok=True)
    Image.new("RGB",(120,100),"white").save(mapas/"14.img",format="PNG")
    srv = make_server("127.0.0.1", 0, app.app, threaded=True)
    Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    pessoas = [
        dict(id=-i, nome="Pessoa QA "+str(i), tipo="publicador", vinculo="sarandi", grupo="H",
             faixa="Adulto", entra=True, conjuge=None) for i in range(1, 5)
    ]
    def poly(x, y, w, h):
        return {"type": "Polygon", "coordinates": [[[x,y],[x+w,y],[x+w,y+h],[x,y+h],[x,y]]]}
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            for width in (320, 390, 1024):
                for parcial in (True, False):
                    ctx = browser.new_context(viewport={"width":width,"height":844},service_workers="block")
                    assert ctx.request.post(url+"/api/entrar",data={"nome":"Master QA","senha":"1234"}).ok
                    ctx.route("**/api/saidas/designacao/simulacao",
                              lambda r:r.fulfill(json={"congregacao":1,"territorios":{"14":10},"pessoas":pessoas}))
                    geo=dict(bbox=[0,0,120,100],ruas={},territorios=[dict(numero=14,bbox=[0,0,120,100],
                           geometria=poly(0,0,120,100),quadras_geo=[poly(2+(i%5)*23,2+(i//5)*49,20,45)
                           for i in range(8 if parcial else 10)],rota=[-30,-51])])
                    ctx.route("**/api/territorios/dinamico",lambda r:r.fulfill(json=geo))
                    pg=ctx.new_page();pg.set_default_timeout(15000);errors=[]
                    pg.on("pageerror",lambda e:errors.append(str(e)))
                    pg.goto(url+"/#/designacao-piloto")
                    for i in range(1,5):
                        pg.locator(f'[data-pres-id="{-i}"]').check()
                        expect(pg.locator(f'[data-pres-id="{-i}"]')).to_be_checked()
                    pg.get_by_role("button",name="Continuar",exact=True).click()
                    pg.locator("#des-territorio").click()
                    d=pg.locator("dialog[open].nc-territorio-modal")
                    d.locator('[data-des-selecionar="14"]').click()
                    d.locator("[data-des-aplicar]").click()
                    pg.locator("#des-limite").fill("1")
                    pg.get_by_role("button",name="Gerar designação",exact=True).click()
                    pg.get_by_role("button",name="Enviar designações",exact=True).click()
                    pg.locator("dialog[open]").get_by_role("button",name="Enviar",exact=True).click()
                    expect(pg.locator(".saida-etapas [aria-current=step]")).to_have_text("Em andamento")
                    mapa=pg.locator('[data-des-mapa="14"]')
                    expect(mapa.locator(".des-q-leitura")).to_have_count(10)
                    tile=mapa.get_by_role("button",name="Ver grupos T14 Q1",exact=True)
                    expect(tile.get_by_text("Q1",exact=True)).to_be_visible()
                    expect(tile).to_contain_text("1/1")
                    tile.get_by_text("Q1",exact=True).click()
                    modal=pg.get_by_role("dialog",name="Território 14 · Quadra 1")
                    expect(modal).to_be_visible()
                    expect(modal.locator(".des-cap-grupo")).to_have_count(1)
                    expect(modal.locator(".des-cap-grupo")).to_contain_text("Pessoa QA")
                    modal.get_by_role("button",name="Fechar",exact=True).click()
                    if parcial:
                        expect(mapa.locator("path[data-des-capacidade]")).to_have_count(0)
                        expect(mapa).to_contain_text("O mapa fica sem números")
                        mapa.get_by_text("Ver cartão original",exact=True).click()
                        expect(mapa.get_by_alt_text("Cartão original do território")).to_be_visible()
                        mapa.get_by_role("button",name="Ver grupos T14 Q10",exact=True).click()
                        expect(pg.get_by_role("dialog",name="Território 14 · Quadra 10")).to_contain_text("Nenhum grupo atribuído")
                    else:
                        expect(mapa.locator("path[data-des-capacidade]")).to_have_count(10)
                        mapa.locator('path[data-des-capacidade="14:1"]').click()
                        expect(modal.locator(".des-cap-grupo")).to_have_count(1)
                    assert not errors,errors
                    ctx.close()
            # Same view in the official Master flow, without modifying any real records.
            ctx=browser.new_context(viewport={"width":390,"height":844},service_workers="block")
            assert ctx.request.post(url+"/api/entrar",data={"nome":"Master QA","senha":"1234"}).ok
            q=ctx.request.get(url+"/api/territorios/1/14/quadras").json()["quantidade"]
            if q!=10:assert ctx.request.put(url+"/api/territorios/1/14/quadras",data={"quantidade":10,"anterior":q}).ok
            def acao(**j):
                st=ctx.request.get(url+"/api/saidas/designacao").json()
                r=ctx.request.post(url+"/api/saidas/designacao",data={"id":st["id"],"rev":st["rev"],**j})
                assert r.ok,r.text()
            acao(acao="iniciar")
            for uid in ids:acao(acao="presenca",usuario=uid,presente=True)
            acao(acao="previa",grupos=[{"ids":ids,"quadras":["14:1"]}],config={"14":{"limite":2,"quadras":list(range(1,11))}})
            acao(acao="enviar",usuarios=ids)
            geo["territorios"][0]["quadras_geo"]=geo["territorios"][0]["quadras_geo"][:8]
            ctx.route("**/api/territorios",lambda r:r.fulfill(json={"congregacao":1,"numeros":[14],"inativos":[],"dinamico":True,"quadras":{"14":10}}))
            ctx.route("**/api/territorios/dinamico",lambda r:r.fulfill(json=geo))
            pg=ctx.new_page();pg.goto(url+"/#/designacao")
            pg.locator("#des-gerenciar").click()
            mapa=pg.locator('[data-des-mapa="14"]')
            expect(mapa.locator(".des-q-leitura")).to_have_count(10)
            mapa.get_by_role("button",name="Ver grupos T14 Q1",exact=True).get_by_text("Q1",exact=True).click()
            expect(pg.get_by_role("dialog",name="Território 14 · Quadra 1")).to_contain_text("Pessoa Oficial")
            ctx.close()
            browser.close()
    finally:
        srv.shutdown()
print("CAMPO_CONSULTA_QUADRAS_NUMERICAS_MAPA_PARCIAL_E_COMPLETO_OK")
