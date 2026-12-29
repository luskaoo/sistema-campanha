"""Real wizard and read-only publicador vision, isolated synthetic accounts."""
import os,tempfile,threading
from contextlib import closing
from pathlib import Path
from PIL import Image
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
root=Path(tempfile.mkdtemp(prefix="anotar-v174-ui-"))
os.environ["DB_PATH"]=str(root/"teste.db")
import app
users={}
for nome,tipo in [("Lider Teste","dirigente"),("Master Teste","master")]+[(f"Pessoa Teste {i}","publicador") for i in range(1,7)]:
    users[nome]=app.salvar_usuario(nome,"","1234",tipo,1)["id"]
with closing(app.db()) as c,c:c.execute("UPDATE usuarios SET vinculo='sarandi'")
p=Path(app.pasta_mapas(1));p.mkdir(parents=True,exist_ok=True)
Image.new("RGB",(100,100),"white").save(p/"1.img",format="PNG")
server=make_server("127.0.0.1",0,app.app,threaded=True)
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_port}"
def login(ctx,nome):
    assert ctx.request.post(base+"/api/entrar",data={"nome":nome,"senha":"1234"}).ok
def acao(ctx,acao,**dados):
    st=ctx.request.get(base+"/api/saidas/designacao").json()
    r=ctx.request.post(base+"/api/saidas/designacao",data={"acao":acao,"id":st["id"],"rev":st["rev"],"confirmar_edicao":True,**dados})
    assert r.ok,(acao,r.status,r.text())
    return r.json()
def poly(x):return {"type":"Polygon","coordinates":[[[x,10],[x+20,10],[x+20,80],[x,80],[x,10]]]}
geo={"bbox":[0,0,100,100],"ruas":{},"territorios":[{"numero":1,"bbox":[10,10,80,80],"rota":[-30,-51],"geometria":poly(10),"quadras_geo":[poly(10),poly(35),poly(60)]}]}
def mapas(ctx):
    ctx.route("**/api/territorios",lambda r:r.fulfill(json={"congregacao":1,"numeros":[1],"inativos":[],"dinamico":True,"quadras":{"1":3}}))
    ctx.route("**/api/territorios/dinamico",lambda r:r.fulfill(json=geo))
try:
    with sync_playwright() as w:
        b=w.chromium.launch(channel="msedge",headless=True)
        for width in (320,390,1024):
            ctx=b.new_context(viewport={"width":width,"height":844},service_workers="block")
            login(ctx,"Lider Teste")
            q=ctx.request.get(base+"/api/territorios/1/1/quadras").json()["quantidade"]
            if q!=3:assert ctx.request.put(base+"/api/territorios/1/1/quadras",data={"quantidade":3,"anterior":q}).ok
            if ctx.request.get(base+"/api/saidas/designacao").json()["ativa"]:acao(ctx,"encerrar")
            for i in range(1,7):acao(ctx,"classificar",usuario=users[f"Pessoa Teste {i}"],grupo="H",faixa="Adulto")
            mapas(ctx);pg=ctx.new_page();errors=[];pg.on("pageerror",lambda e:errors.append(str(e)));pg.goto(base+"/#/designacao")
            pg.locator("#des-gerenciar").click();expect(pg.locator("#des-iniciar")).to_be_visible();pg.locator("#des-iniciar").click()
            expect(pg.locator(".des-piloto-etapas")).to_be_visible()
            if not pg.locator("[data-pres-id]").first.is_visible():pg.locator("[data-pres-toggle]").click()
            for i in range(1,7):
                pg.locator(f'[data-pres-id="{users[f"Pessoa Teste {i}"]}"]').check()
                expect(pg.locator("#des-presenca-lista")).to_contain_text(f"{i} presente" if i==1 else f"{i} presentes")
            pg.get_by_role("button",name="Continuar",exact=True).click()
            pg.get_by_role("button",name="Duplas com território").click()
            pg.locator("#des-territorio").click();d=pg.locator("dialog[open].nc-territorio-modal");d.locator('[data-des-selecionar="1"]').click();d.locator("[data-des-aplicar]").click()
            pg.locator("#des-limite").fill("2");pg.locator("#des-limite").press("Tab")
            pg.get_by_role("button",name="Gerar designação",exact=True).click()
            expect(pg.locator(".des-piloto-resumo")).to_contain_text("Conferir designação")
            st=ctx.request.get(base+"/api/saidas/designacao").json();gs=st["turno"]["grupos"]
            assert [g["quadras"] for g in gs]==[["1:1"],["1:1"],["1:2"]],gs
            assert not st["turno"]["recebidas"]
            pg.get_by_role("button",name="Enviar designações",exact=True).click();pg.get_by_role("button",name="Enviar",exact=True).click()
            expect(pg.locator(".des-piloto-resumo")).to_contain_text("6 designados")
            st=ctx.request.get(base+"/api/saidas/designacao").json();uid=gs[0]["ids"][0];nome=next(k for k,v in users.items() if v==uid)
            pg.get_by_role("button",name="Ver como publicador",exact=True).click()
            modal=pg.locator("dialog[open].des-visualizar-publicador")
            modal.locator("select").select_option(str(uid));expect(modal).to_contain_text("Território 1 · Quadra 1")
            expect(modal.locator("#des-presenca")).to_have_count(0)
            modal.locator('button[data-des-consulta="1:2"]').click();qdlg=pg.locator("dialog[open].des-consulta-quadra")
            expect(qdlg).to_contain_text("Quadra 2");expect(qdlg.locator(".des-consulta-nomes")).to_have_count(1)
            qdlg.get_by_role("button",name="Fechar").click();modal.get_by_role("button",name="Fechar").click()
            assert ctx.request.get(base+"/api/saidas/designacao").json()["rev"]==st["rev"]
            pub=b.new_context(viewport={"width":width,"height":844},service_workers="block")
            login(pub,nome);mapas(pub)
            assert pub.request.get(base+"/api/saidas/designacao/visualizar-publicador/"+str(uid)).status==403
            own=pub.request.get(base+"/api/saidas/designacao").json()
            assert not own["gerencia"] and "turno" not in own and "pessoas" not in own
            assert set(own["recebida"]["grupos_territorio"])=={"1:1","1:2"}
            pp=pub.new_page();pp.on("pageerror",lambda e:errors.append(str(e)));pp.goto(base)
            expect(pp.locator("#des-atalho-registro")).to_have_text("Ver minha designação")
            pp.locator("#des-atalho-registro").click()
            expect(pp.locator(".des-publicador-quadra")).to_contain_text("Quadra 1")
            pp.locator('svg [data-des-consulta="1:2"]').click()
            qdlg=pp.locator("dialog[open].des-consulta-quadra");expect(qdlg.locator(".des-consulta-nomes")).to_have_count(1);qdlg.get_by_role("button",name="Fechar").click()
            pp.locator('button[data-des-consulta="1:3"]').click();expect(qdlg).to_contain_text("Nenhum grupo");qdlg.get_by_role("button",name="Fechar").click()
            expect(pp.locator("#des-presenca")).to_have_text("Retirar presença")
            pp.locator("#des-ir-registro").click();expect(pp.locator("#registrar")).to_be_visible()
            assert not errors,errors
            assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
            pub.close();ctx.close()
        # Master pilot still separated from real state entirely.
        cx=b.new_context(viewport={"width":390,"height":844},service_workers="block");login(cx,"Master Teste");mapas(cx)
        before=cx.request.get(base+"/api/saidas/designacao").json()["rev"]
        p=cx.new_page();p.goto(base+"/#/designacao-piloto");expect(p.locator("#des-titulo")).to_have_text("Designações (piloto)")
        expect(p.locator("#des-presenca-lista")).to_contain_text("0 presentes")
        assert cx.request.get(base+"/api/saidas/designacao").json()["rev"]==before
        cx.close();b.close()
    print("DESIGNACAO V174 REAL: 3 larguras, limite, consulta, sem edição e piloto OK")
finally:server.shutdown()
