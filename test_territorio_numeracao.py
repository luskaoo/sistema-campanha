"""Numerar manualmente duas quadras em uma só geometria; confirmar persistência e Campo."""
import os, json, sqlite3, shutil
from contextlib import closing
from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Thread
from PIL import Image
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright, expect

with TemporaryDirectory(prefix="anotar-num-") as td:
    os.environ["DB_PATH"]=str(Path(td)/"dados.db")
    import app, designacao
    app.salvar_usuario("Master Num QA","","1234","master",1)
    app.salvar_usuario("Publicador Num QA","","1234","publicador",1)
    ids=[app.salvar_usuario("Pessoa Teste "+str(i),"","1234","publicador",1)["id"] for i in range(2)]
    with closing(app.db()) as c,c:
        for i in ids:
            c.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?",(i,))
            designacao.salvar(c,"saida_classificacao:"+str(i),{"grupo":"H","faixa":"Adulto"})
    x,y=app.projetar_poa(-30.0276,-51.2287)
    poly={"type":"Polygon","coordinates":[[[x-40,y-40],[x+40,y-40],[x+40,y+40],[x-40,y+40],[x-40,y-40]]]}
    folder=Path(app.pasta_mapas(1));folder.mkdir(parents=True,exist_ok=True)
    Image.new("RGB",(200,200),"white").save(folder/"18.img",format="PNG")
    bbox=[x-40,y-40,x+40,y+40]
    t={"numero":18,"geometria":poly,"bbox":bbox,"rotulo":[x,y],"revisar":True}
    rasc={"versao":1,"congregacao":1,"status":"rascunho_nao_homologado","bbox":bbox,"territorios":[t],"conflitos_sem_atribuicao":{"type":"GeometryCollection","geometries":[]},"contorno_indicativo":poly}
    (folder/"rascunho-dinamico.json").write_text(json.dumps(rasc),encoding="utf-8")
    with sqlite3.connect(app.base_ruas_poa()) as c:
        c.executescript("CREATE TABLE ruas(id INTEGER PRIMARY KEY,nome TEXT); CREATE TABLE pontos(id INTEGER PRIMARY KEY,rua INTEGER,ax,ay,bx,by); CREATE VIRTUAL TABLE trechos USING rtree(id,xmin,xmax,ymin,ymax);")
    server=make_server("127.0.0.1",0,app.app,threaded=True);Thread(target=server.serve_forever,daemon=True).start()
    url=f"http://127.0.0.1:{server.server_port}"
    api=url+"/api/territorios/1/18/numeracao"
    try:
        with sync_playwright() as p:
            b=p.chromium.launch(**({"executable_path":os.environ.get("ANOTAR_CHROMIUM")} if os.environ.get("ANOTAR_CHROMIUM") else {"channel":"msedge"}),headless=True)
            for w in (320,390,1024):
                ctx=b.new_context(viewport={"width":w,"height":844},is_mobile=w<600,has_touch=w<600,service_workers="block")
                assert ctx.request.post(url+"/api/entrar",data={"nome":"Master Num QA","senha":"1234"}).ok
                q=ctx.request.get(url+"/api/territorios/1/18/quadras").json()["quantidade"]
                if q!=2:assert ctx.request.put(url+"/api/territorios/1/18/quadras",data={"quantidade":2,"anterior":q}).ok
                old=ctx.request.get(api).json()
                assert ctx.request.put(api,data={"revisao":old["revisao"],"marcas":[[x,y],[x,y]]}).status==400
                assert ctx.request.put(api,data={"revisao":old["revisao"],"marcas":[[x,y],[x+80,y]]}).status==400
                pg=ctx.new_page();pg.set_default_timeout(10000);errors=[];pg.on("pageerror",lambda e:errors.append(str(e)))
                pg.goto(url);pg.locator("#tab-mais").click();pg.locator('#mais-abas [data-p=territorios]').click();pg.locator('#mapas-lista [data-numero="18"]').click()
                pg.locator("#geo-numerar").click();ed=pg.locator("#geo-num-editor");expect(ed).to_be_visible()
                svg=ed.locator("#geo-num-svg")
                def pos(p):
                    return svg.evaluate("(el,p)=>{const a=new DOMPoint(p[0],-p[1]).matrixTransform(el.getScreenCTM());const r=el.getBoundingClientRect();return {x:a.x-r.left,y:a.y-r.top}}",p)
                # Tap selects, then tap a point. Second marker uses desktop drag or touch tap.
                ed.locator('#geo-num-palette [data-numero="1"]').click()
                svg.click(position=pos([x-16,y+(15 if w==320 else 5 if w==390 else -5)]))
                ed.locator('#geo-num-palette [data-numero="2"]').click()
                if w<600:svg.tap(position=pos([x+16,y-10]))
                else:
                    btn=ed.locator('#geo-num-palette [data-numero="2"]').bounding_box();s=svg.bounding_box();pt=pos([x+16,y-10])
                    pg.mouse.move(btn["x"]+btn["width"]/2,btn["y"]+btn["height"]/2);pg.mouse.down();pg.mouse.move(s["x"]+pt["x"],s["y"]+pt["y"],steps=10);pg.mouse.up()
                expect(svg.locator('g[data-numero]')).to_have_count(2)
                expect(ed.locator("#geo-num-save")).to_be_enabled()
                assert ed.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
                ed.locator("#geo-num-save").click();pg.locator("#excluir-ok").click();expect(ed).not_to_be_visible()
                expect(pg.locator("[data-geo-quadra-num]")).to_have_count(2)
                saved=ctx.request.get(api).json()
                assert len(saved["marcas"])==2 and saved["marcas"][0][0]<saved["marcas"][1][0],saved
                assert ctx.request.put(api,data={"revisao":old["revisao"],"marcas":[[x,y],[x+2,y]]}).status==409
                geo=ctx.request.get(url+"/api/territorios/dinamico").json()
                assert geo["territorios"][0]["quadras_marcas"]==saved["marcas"]
                assert app.mapa_designacao_publica(1,[18])["territorios"][0]["quadras_marcas"]==saved["marcas"]
                assert ctx.request.get(url+"/api/territorios/1/18/quadras").json()["quantidade"]==2
                assert not errors,errors
                ctx.close()
            # Official Campo: start a real synthetic outing and check clicks on manual labels.
            ctx=b.new_context(viewport={"width":390,"height":844},service_workers="block")
            assert ctx.request.post(url+"/api/entrar",data={"nome":"Master Num QA","senha":"1234"}).ok
            def acao(**j):
                st=ctx.request.get(url+"/api/saidas/designacao").json()
                r=ctx.request.post(url+"/api/saidas/designacao",data={"id":st["id"],"rev":st["rev"],**j});assert r.ok,r.text()
            acao(acao="iniciar")
            for uid in ids:acao(acao="presenca",usuario=uid,presente=True)
            acao(acao="previa",grupos=[{"ids":ids,"quadras":["18:1"]}],config={"18":{"limite":2,"quadras":[1,2]}})
            acao(acao="enviar",usuarios=ids)
            saved=ctx.request.get(api).json();assert saved["ocupado"]
            assert ctx.request.put(api,data={"revisao":saved["revisao"],"marcas":saved["marcas"]}).status==409
            pg=ctx.new_page();pg.goto(url+"/#/designacao");pg.locator("#des-gerenciar").click()
            mapa=pg.locator('[data-des-mapa="18"]')
            expect(mapa.locator('g[data-des-capacidade]')).to_have_count(2)
            expect(mapa.locator('path[data-des-capacidade]')).to_have_count(0)
            mapa.locator('g[data-des-capacidade="18:1"]').click()
            expect(pg.get_by_role("dialog",name="Território 18 · Quadra 1")).to_contain_text("Pessoa Teste")
            ctx.close();b.close()
    finally:server.shutdown()
print("NUMERACAO_MANUAL_TERRITORIOS_CAMPO_OK")
