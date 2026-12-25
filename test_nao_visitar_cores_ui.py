"""Cores de Não visitar em registros atuais, antigos, agenda e RR; banco isolado."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

RED = "rgb(253, 236, 234)"
GREEN = "rgb(229, 244, 232)"
INK = "rgb(179, 38, 30)"
BLUE = "rgb(230, 240, 251)"
with TemporaryDirectory(prefix="anotar-cores-") as tmp:
    os.environ["DB_PATH"] = str(Path(tmp) / "teste.db")
    import app
    dia=app.hoje_pt()
    if not app.CAMPANHA_INICIO <= dia <= app.CAMPANHA_FIM:
        dia="2026-12-25"; app.hoje_pt=lambda:dia
    assert app.salvar_usuario("Master Cores QA","","9876","master",1)
    m=app.app.test_client()
    assert m.post("/api/entrar",json={"nome":"Master Cores QA","senha":"9876"}).status_code==200
    base=dict(data=dia,endereco="Rua Ficticia Cores",territorio="4")
    for n,r,h in [("123","conversa","09:00"),("123","nao_visitar","10:00"),("124","conversa","11:00")]:
        res=m.post("/api/visitas",json={**base,"numero":n,"resultado":r,"hora":h,"obs":"teste" if r=="nao_visitar" else ""})
        assert res.status_code==201,res.json
    cards=m.get("/api/visitas?agrupar=1").json
    bloqueado=next(x for x in cards if x["numero"]=="123")
    assert bloqueado["nao_visitar"]
    srv=make_server("127.0.0.1",0,app.app,threaded=True)
    Thread(target=srv.serve_forever,daemon=True).start()
    url=f"http://127.0.0.1:{srv.server_port}"
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(channel="msedge",headless=True)
            for width in (320,390,1024):
                ctx=browser.new_context(viewport={"width":width,"height":844},is_mobile=width<500,has_touch=width<500,service_workers="block")
                assert ctx.request.post(url+"/api/entrar",data={"nome":"Master Cores QA","senha":"9876"}).ok
                page=ctx.new_page();page.goto(url);page.wait_for_selector("#tab-mais",state="visible")
                page.evaluate("""v=>{const host=document.createElement('div');host.id='qa-cores';document.body.append(host);
                const old=regVisao;regVisao='piloto';host.append(cartao({...v,resultado:'conversa',falou:true},0,false));regVisao=old;
                host.querySelector('details').open=true;
                const newer=window.AnRegistroV2.cartao({...v,resultado:'conversa',fichaEstado:['conversa','Atendeu'],falou:true},false);
                newer.querySelector('details').open=true;host.append(newer);
                host.append(cartaoAgenda({...v,estado:'nao_visitar',aceito_dia:v.data,contato:''}));
                }""",bloqueado)
                legacy=page.locator("#qa-cores > article").first
                expect(legacy.locator(".lado .pill")).to_have_text("Não visitar")
                expect(legacy.locator(".t-det .resultado-nao-visitar")).to_have_text("Não visitar")
                expect(legacy.locator(".t-det").first).to_contain_text("Atendeu")
                for e in legacy.locator(".resultado-nao-visitar").all():
                    assert e.evaluate("el=>[getComputedStyle(el).backgroundColor,getComputedStyle(el).color]")==[RED,INK]
                newer=page.locator("#qa-cores .v2-card-registro")
                expect(newer.locator(".v2-situacao .v2-selo")).to_have_text("Não visitar")
                assert newer.locator(".v2-situacao .v2-selo").evaluate("e=>getComputedStyle(e).backgroundColor")==RED
                expect(newer.locator('.v2-history [data-resultado="conversa"]')).to_have_count(1)
                assert newer.locator('.v2-history [data-resultado="conversa"]').evaluate("e=>getComputedStyle(e).backgroundColor")==BLUE
                expect(newer.locator('.v2-history [data-resultado="nao_visitar"]')).to_have_text("Não visitar")
                assert newer.locator('.v2-history [data-resultado="nao_visitar"]').evaluate("e=>getComputedStyle(e).backgroundColor")==RED
                agenda=page.locator("#qa-cores > article").last.locator(".resultado-nao-visitar")
                assert agenda.evaluate("e=>[getComputedStyle(e).backgroundColor,getComputedStyle(e).color]")==[RED,INK]
                assert page.locator("#nao-visitar").evaluate("e=>getComputedStyle(e).backgroundColor")==RED
                # A paleta de estudo, retorno e dashboard permanece distinta.
                page.evaluate("""()=>{const host=document.querySelector('#qa-cores');
                const box=document.createElement('div');box.className='nc-modal';box.innerHTML='<div class="nc-opcoes"><button data-res="eb">Estudo</button><button data-res="nao_visitar">Não visitar</button></div>';host.append(box);
                const dash=document.createElement('div');dash.className='dash-grupo';dash.innerHTML='<button data-tom="estudo">Estudo</button><button data-tom="nao-visitar">Não visitar</button>';host.append(dash);
                }""")
                assert page.locator('#qa-cores .nc-opcoes [data-res="eb"]').evaluate("e=>getComputedStyle(e).backgroundColor")==GREEN
                assert page.locator('#qa-cores .nc-opcoes [data-res="nao_visitar"]').evaluate("e=>getComputedStyle(e).backgroundColor")==RED
                assert page.locator('#qa-cores .dash-grupo [data-tom="estudo"]').evaluate("e=>getComputedStyle(e).backgroundColor")==GREEN
                assert page.locator('#qa-cores .dash-grupo [data-tom="nao-visitar"]').evaluate("e=>getComputedStyle(e).backgroundColor")==RED
                rr=ctx.new_page();rr.goto(url+"/registro-rapido")
                rr.evaluate("""()=>{const row=document.createElement('div');row.className='numero resultado-marcado';const b=document.createElement('button');b.className='discreto';b.dataset.res='nao_visitar';b.setAttribute('aria-pressed','true');b.textContent='Não visitar';row.append(b);document.querySelector('main').append(row)}""")
                assert rr.locator('main .numero button.discreto').evaluate("e=>[getComputedStyle(e).backgroundColor,getComputedStyle(e).color]")==[RED,INK]
                ctx.close()
            browser.close()
    finally:
        srv.shutdown()
print("NAO_VISITAR_VERMELHO_ESTUDO_VERDE_ATUAL_LEGADO_AGENDA_RR_OK")
