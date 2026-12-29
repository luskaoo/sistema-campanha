"""Master-only coverage pilot + shared layout regressions; temporary database."""
import os,tempfile,threading
from contextlib import closing
from pathlib import Path
from PIL import Image
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect

root=Path(tempfile.mkdtemp(prefix="anotar-cobertura-"))
os.environ["DB_PATH"]=str(root/"teste.db")
import app

names=["Master Cobertura"]+[f"Pessoa Teste {i}" for i in range(1,9)]
ids={n:app.salvar_usuario(n,"","1234","master" if i==0 else "publicador",1)["id"] for i,n in enumerate(names)}
with closing(app.db()) as c,c:c.execute("UPDATE usuarios SET vinculo='sarandi'")
p=Path(app.pasta_mapas(1));p.mkdir(parents=True,exist_ok=True)
for n in (17,18):Image.new("RGB",(300,200),"white").save(p/f"{n}.img",format="PNG")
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
def poly(x,y):
    return {"type":"Polygon","coordinates":[[[x,y],[x+10,y],[x+10,y+30],[x,y+30],[x,y]]]}
geo={"bbox":[0,0,140,100],"ruas":{},"territorios":[{"numero":17,"bbox":[0,0,80,40],"rota":[-30,-51],"geometria":poly(0,0),"quadras_geo":[poly(i*11,0) for i in range(7)]},{"numero":18,"bbox":[90,0,120,40],"rota":[-30,-51],"geometria":poly(90,0),"quadras_geo":[poly(90+i*11,0) for i in range(2)]}]}
def rotas(ctx):
    ctx.route("**/api/territorios/dinamico",lambda r:r.fulfill(json=geo))
def alinhamento(pg):
    assert pg.locator("#tabs").evaluate("el=>el.getBoundingClientRect().width<=Math.min(innerWidth,512)+2"),pg.locator("#tabs").bounding_box()
    assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+2")
def escolhe_turno(pg):
    acao=pg.get_by_role("button",name="Continuar",exact=True)
    assert acao.evaluate("b=>{const c=getComputedStyle(b);return c.backgroundColor==='rgb(255, 128, 0)'&&c.borderTopStyle==='solid'&&b.getBoundingClientRect().height>=44}")
    acao.click()
    pg.get_by_role("button",name="Duplas com território").click()
try:
    with sync_playwright() as w:
        b=w.chromium.launch(channel="msedge",headless=True)
        for width in (320,390,1440):
            ctx=b.new_context(viewport={"width":width,"height":844},service_workers="block")
            login(ctx,names[0])
            for n,q in ((17,7),(18,2)):
                antiga=ctx.request.get(base+f"/api/territorios/1/{n}/quadras").json()["quantidade"]
                if antiga!=q:assert ctx.request.put(base+f"/api/territorios/1/{n}/quadras",data={"quantidade":q,"anterior":antiga}).ok
            if ctx.request.get(base+"/api/saidas/designacao").json()["ativa"]:acao(ctx,"encerrar")
            for n in names[1:]:acao(ctx,"classificar",usuario=ids[n],grupo="H",faixa="Adulto")
            acao(ctx,"iniciar",horas=8)
            real=ctx.request.get(base+"/api/saidas/designacao").json()
            rotas(ctx);pg=ctx.new_page();errors=[];pg.on("pageerror",lambda e:errors.append(str(e)))
            pg.goto(base)
            expect(pg.locator("#des-atalho-registro")).to_have_text("Marcar presença")
            assert pg.locator("#des-atalho-registro").evaluate("el=>{const a=el.getBoundingClientRect(),h=document.querySelector('#registrar .visita-topo').getBoundingClientRect();return a.top>=h.bottom&&Math.abs(a.left-h.left)<2&&Math.abs(a.right-h.right)<2}")
            assert pg.locator("#tabs .tab:visible").evaluate_all("xs=>xs.map(x=>x.dataset.p||'mais')")==["registrar","registros","designacao","nao-em-casa","mais"]
            assert pg.locator("#des-atalho-registro").evaluate("b=>getComputedStyle(b).backgroundColor==='rgb(33, 107, 67)'&&!!b.querySelector('svg')")
            alinhamento(pg)
            pg.locator('#tabs [data-p="registros"]').click()
            expect(pg.locator("#registros")).to_be_visible()
            alinhamento(pg)
            (pg.locator('#tabs [data-p="nao-em-casa"]').click() if pg.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (pg.locator("#tab-mais").click(),pg.locator('#mais-abas [data-p="nao-em-casa"]').click()))
            alinhamento(pg)
            pg.locator('#tabs [data-p="designacao"]').click()
            alinhamento(pg)
            def conferir_topo(roles):
                a=pg.locator("#designacao .des-topo-acoes button:visible")
                expect(a).to_have_count(len(roles))
                assert a.evaluate_all("bs=>bs.map(b=>b.id)")==roles
                pg.evaluate("document.fonts.ready")
                pg.wait_for_function("""()=>[...document.querySelectorAll('#designacao .des-topo-acoes button')].filter(b=>b.offsetWidth).every(b=>{const h=document.querySelector('#des-titulo').getBoundingClientRect(),r=b.getBoundingClientRect();return r.width>=43.9&&r.height>=43.9&&Math.abs((r.top+r.bottom-h.top-h.bottom)/2)<2&&!!b.getAttribute('aria-label')&&!!b.querySelector('svg')})""")
                expect(pg.get_by_text("Ações da saída",exact=True)).to_have_count(0)
            conferir_topo(["des-teste-alternar","des-reiniciar"])
            expect(pg.locator("#des-iniciar")).to_have_text("Encerrar designação")
            pg.locator("#designacao .des-cabecalho").screenshot(path=f".qa-venv/v189-cabecalho-{width}.png")
            expect(pg.locator("#des-iniciar")).to_have_text("Encerrar designação")
            alternar=pg.locator("#des-presenca-lista [data-pres-toggle]")
            expect(alternar).to_have_attribute("aria-expanded","true")
            alternar.click()
            expect(alternar).to_have_attribute("aria-expanded","false")
            expect(pg.locator("#des-presenca-lista [data-pres-busca]")).to_have_count(0)
            alternar.click()
            expect(alternar).to_have_attribute("aria-expanded","true")
            pg.locator("#des-reiniciar").click()
            pg.locator("#excluir-x:visible, #excluir-voltar:visible").click()
            assert ctx.request.get(base+"/api/saidas/designacao").json()["rev"]==real["rev"]
            pg.locator("#des-iniciar").click()
            pg.locator("#excluir-x:visible, #excluir-voltar:visible").click()
            assert ctx.request.get(base+"/api/saidas/designacao").json()["rev"]==real["rev"]
            pg.locator("#des-teste-alternar").click()
            expect(pg.locator("#des-titulo")).to_have_text("Designações (piloto)")
            conferir_topo(["des-teste-alternar","des-reiniciar"])
            expect(pg.locator("#des-iniciar")).to_have_text("Encerrar designação")
            expect(pg.locator("#des-presenca-lista")).to_contain_text("0 presentes")
            simids={p["nome"]:p["id"] for p in ctx.request.get(base+"/api/saidas/designacao/simulacao").json()["pessoas"]}
            if not pg.locator("[data-pres-id]").first.is_visible():pg.locator("[data-pres-toggle]").click()
            for n in names[1:]:pg.locator(f'[data-pres-id="{simids[n]}"]').check()
            escolhe_turno(pg)
            pg.locator("#des-territorio").click()
            dlg=pg.locator("dialog[open].nc-territorio-modal")
            dlg.locator('[data-des-selecionar="17"]').click()
            dlg.locator("[data-des-aplicar]").click()
            pg.locator("#des-limite").fill("1");pg.locator("#des-limite").press("Tab")
            pg.get_by_role("button",name="Gerar designação",exact=True).click()
            grupos=pg.locator(".des-active-card:visible h4")
            expect(grupos).to_have_count(4)
            nomes=sorted(grupos.all_inner_texts())
            q1=pg.locator('button[data-des-capacidade="17:1"]:visible').first
            expect(q1).to_contain_text("1/1")
            def mudar_limite(n):
                q1.click()
                pg.locator("#des-capacidade-valor").fill(str(n))
                pg.locator("#des-capacidade-aplicar").click()
                expect(pg.locator("#des-distribuir")).to_be_visible()
                expect(pg.locator("#des-distribuir")).to_have_text("Atualizar distribuição")
                pg.locator("#des-distribuir").click()
            mudar_limite(2)
            pg.locator("dialog[open]").get_by_role("button",name="Atualizar distribuição",exact=True).click()
            expect(pg.locator("#des-distribuir")).to_be_enabled()
            expect(pg.locator("#des-msg")).to_contain_text("Prévia gerada.")
            expect(q1).to_contain_text("2/2")
            assert sorted(grupos.all_inner_texts())==nomes
            mudar_limite(1)
            pg.locator("dialog[open]").get_by_role("button",name="Atualizar distribuição",exact=True).click()
            expect(pg.locator("#des-distribuir")).to_be_enabled()
            expect(pg.locator("#des-msg")).to_contain_text("Prévia gerada.")
            expect(q1).to_contain_text("1/1")
            assert sorted(grupos.all_inner_texts())==nomes
            pg.get_by_role("button",name="Enviar designações",exact=True).click()
            pg.get_by_role("button",name="Enviar",exact=True).click()
            expect(pg.locator(".des-piloto-resumo")).to_contain_text("8 designados")
            expect(pg.locator("#des-presenca-lista [data-pres-toggle]")).to_have_attribute("aria-expanded","false")
            pg.locator("#des-presenca-lista [data-pres-toggle]").click()
            expect(pg.locator("#des-presenca-lista [data-pres-toggle]")).to_have_attribute("aria-expanded","true")
            expect(pg.locator("#des-presenca-lista [data-pres-id]:checked")).to_have_count(8)
            pg.locator("#des-modo-edicao").click()
            mudar_limite(2)
            expect(pg.locator("#des-distribuir")).to_be_enabled()
            expect(pg.locator("#des-msg")).to_contain_text("Prévia gerada.")
            expect(q1).to_contain_text("1/2")
            expect(pg.locator(".des-piloto-resumo")).to_contain_text("8 designados")
            mudar_limite(1)
            expect(pg.locator("#des-distribuir")).to_be_enabled()
            expect(pg.locator("#des-msg")).to_contain_text("Prévia gerada.")
            expect(q1).to_contain_text("1/1")
            pg.locator("#des-modo-edicao").click()
            expect(pg.locator(".des-piloto-resumo")).to_contain_text("8 designados")
            # Registro fake, com endereço não identificado e divergente, nunca no endpoint real.
            pg.get_by_role("button",name="Ver como publicador",exact=True).click()
            vis=pg.locator("dialog[open].des-visualizar-publicador")
            vis.locator("[data-des-visualizar]").select_option(str(simids[names[1]]))
            expect(vis.locator(".cov-registro")).to_be_visible()
            expect(vis.locator(".des-publicador-card")).to_contain_text("Até o dirigente encerrar")
            expect(vis.locator("[data-cov-contexto]")).to_contain_text("Designação")
            vis.locator("[data-cov-registrar]").click()
            vis.locator("[data-cov-ref]").select_option("18")
            expect(vis.locator("[data-cov-contexto]")).to_contain_text("Divergência")
            vis.locator("[data-cov-registrar]").click()
            vis.get_by_role("button",name="Fechar").click()
            expect(pg.get_by_text("Ações da saída",exact=True)).to_have_count(0)
            expect(pg.get_by_role("button",name="Simular fim da validade")).to_have_count(0)
            expect(pg.locator("#des-prazo")).to_have_count(0)
            pg.locator("#des-iniciar").click()
            fechar=pg.locator("dialog[open].cov-fechar")
            expect(fechar.locator("[data-cov-q]")).to_have_count(4)
            expect(fechar.locator("[data-cov-confirmar]")).to_be_disabled()
            fechar.locator("[data-cov-todas]").click()
            fechar.locator('[data-cov-q="17:2"]').select_option("parcial")
            fechar.locator('[data-cov-q="17:4"]').select_option("pendente")
            assert fechar.evaluate("el=>el.scrollWidth<=el.clientWidth+2")
            pg.screenshot(path=str(root/f"fechamento-{width}.png"))
            fechar.locator("[data-cov-confirmar]").click()
            expect(pg.locator(".cov-resumo")).to_contain_text("2 de 7 quadras concluídas")
            pg.screenshot(path=str(root/f"resumo-{width}.png"))
            expect(pg.locator(".cov-registros")).to_contain_text("Divergência")
            expect(pg.locator(".cov-resumo")).to_contain_text("Ainda não concluído")
            expect(pg.locator("[data-cov-retomar]")).to_have_text("Retomar 5 quadra(s) pendente(s)")
            pg.locator("[data-cov-retomar]").click()
            escolhe_turno(pg)
            expect(pg.locator("#des-territorio")).to_have_text("T17")
            assert pg.locator('[data-des-quadra="1"]').is_checked() is False
            assert pg.locator('[data-des-quadra="3"]').is_checked() is False
            assert pg.locator('[data-des-quadra="2"]').is_checked() is True
            assert pg.locator('[data-des-quadra="7"]').is_checked() is True
            assert ctx.request.get(base+"/api/saidas/designacao").json()["rev"]==real["rev"]
            assert not errors,errors
            ctx.close()
        for role,label in [("dirigente","registros"),("admin","registros"),("publicador","meus")]:
            nome="Perfil Navegacao "+role
            u=app.salvar_usuario(nome,"","1234",role,1)
            with closing(app.db()) as c,c:c.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?",(u["id"],))
            ctx=b.new_context(viewport={"width":390,"height":844},service_workers="block")
            login(ctx,nome);pg=ctx.new_page();pg.goto(base)
            expect(pg.locator("#tab-mais")).to_be_visible()
            assert pg.locator("#tabs .tab:visible").evaluate_all("xs=>xs.map(x=>x.dataset.p||'mais')")==["registrar",label,"designacao","nao-em-casa","mais"]
            pg.locator("#tab-mais").click()
            expect(pg.locator('#mais-abas [data-p="nao-em-casa"]')).to_be_hidden()
            expect(pg.locator('#mais-abas [data-p="designacao"]')).to_be_hidden()
            pg.locator('#tabs [data-p="nao-em-casa"]').click()
            expect(pg.locator("#nao-em-casa")).to_be_visible()
            pg.locator('#tabs [data-p="designacao"]').click()
            expect(pg.locator("#designacao")).to_be_visible()
            expect(pg.locator('#tabs [data-p="designacao"]')).to_have_attribute("aria-current","page")
            expect(pg.locator("#des-teste-alternar")).to_be_hidden()
            if role=="publicador":
                expect(pg.locator("#des-iniciar")).to_be_hidden()
                expect(pg.locator("#des-reiniciar")).to_be_hidden()
                expect(pg.locator("#des-encerrar")).to_have_count(0)
                bpres=pg.get_by_role("button",name="Marcar presença",exact=True)
                expect(bpres).to_be_visible()
                expect(bpres).to_have_css("background-color","rgb(33, 107, 67)")
                expect(bpres.locator("svg")).to_have_count(1)
                pg.locator('#tabs [data-p="registrar"]').click()
                ctx.set_offline(True)
                expect(pg.locator('#tabs [data-p="nao-em-casa"]')).to_be_visible()
                expect(pg.locator('#tabs [data-p="designacao"]')).to_be_hidden()
                ctx.set_offline(False)
                expect(pg.locator('#tabs [data-p="designacao"]')).to_be_visible()
                expect(pg.locator('#tabs [data-p="nao-em-casa"]')).to_be_visible()
            else:
                expect(pg.locator("#des-reiniciar")).to_be_visible()
                expect(pg.locator("#des-iniciar")).to_have_text("Encerrar designação")
                assert pg.locator("#designacao .des-topo-acoes button:visible").count()==1
                pg.locator("#des-minha").click()
                expect(pg.locator("#des-iniciar")).to_be_hidden()
                expect(pg.locator("#des-reiniciar")).to_be_hidden()
                expect(pg.locator("#des-encerrar")).to_have_count(0)
            ctx.close()
        b.close()
    print("Cobertura em 320/390/1440px, conflito, retomada, rodapé e atalho: OK")
finally:
    server.shutdown()
