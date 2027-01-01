"""Regressao do foco/zoom das legendas em viewport de iPhone, sem bloquear pinch."""
import os, io
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from PIL import Image
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright, expect

def run():
    with TemporaryDirectory(prefix="mural-zoom-qa-") as td:
        os.environ["DB_PATH"]=str(Path(td)/"test.db")
        import app,mural
        mural.somente_leitura=lambda:False
        app.salvar_usuario("Zoom QA","", "1234","master",1)
        im=io.BytesIO();Image.new("RGB",(1200,800),"orange").save(im,"JPEG");raw=im.getvalue()
        server=make_server("127.0.0.1",0,app.app,threaded=True)
        Thread(target=server.serve_forever,daemon=True).start();base=f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="msedge",headless=True)
                for standalone,width in ((False,390),(True,320),(True,390)):
                    device=dict(pw.devices["iPhone 13"]);device.pop("default_browser_type",None)
                    device["viewport"]={"width":width,"height":780}
                    ctx=browser.new_context(**device,service_workers="block")
                    if standalone:ctx.add_init_script("Object.defineProperty(navigator,'standalone',{value:true})")
                    ctx.add_init_script("localStorage.setItem('anotar-localizacao-orientada-v1','1')")
                    pg=ctx.new_page();errors=[];pg.on("pageerror",lambda e:errors.append(str(e)))
                    pg.route("**/*",lambda route:route.continue_() if route.request.url.startswith(base) else route.abort())
                    pg.goto(base,wait_until="domcontentloaded")
                    assert pg.evaluate("async()=> (await fetch('/api/entrar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nome:'Zoom QA',senha:'1234'})})).ok")
                    pg.goto(base+"?qa=zoom",wait_until="domcontentloaded")
                    if not standalone:
                        expect(pg.locator("#instalar")).to_be_visible(timeout=8000)
                        pg.locator("#inst-fechar").click();expect(pg.locator("#instalar")).to_be_hidden()
                    pg.locator("#tab-mais").click();pg.locator("button[data-p=mural]").click()
                    expect(pg.locator("#mural-publicar")).to_be_visible()
                    assert pg.evaluate("document.documentElement.classList.contains('anotar-ios-app')")==standalone
                    meta=pg.locator('meta[name=viewport]').get_attribute("content").lower()
                    assert "maximum-scale" not in meta and "user-scalable" not in meta
                    scale=pg.evaluate("visualViewport.scale")
                    pg.locator("#mural-publicar").click();pg.locator("#mural-arquivo").set_input_files([{"name":"qa.jpg","mimeType":"image/jpeg","buffer":raw}])
                    campo=pg.locator("#mural-legenda-nova")
                    font=campo.evaluate("e=>parseFloat(getComputedStyle(e).fontSize)")
                    assert font>=16,font
                    label=f"Publicacao QA {standalone} {width}"
                    campo.fill(label);campo.focus();pg.locator("#mural-enviar").evaluate("e=>e.form.requestSubmit()")
                    expect(pg.locator("#mural-status")).to_have_text("Publica\u00e7\u00e3o conclu\u00edda com sucesso.",timeout=20000)
                    expect(pg.locator("#mural-envio")).to_be_hidden()
                    assert pg.evaluate("document.activeElement?.id")!="mural-legenda-nova"
                    assert abs(pg.evaluate("visualViewport.scale")-scale)<.02
                    assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),width
                    post=pg.locator(".mural-card").filter(has_text=label)
                    post.get_by_role("button",name="Editar legenda").click()
                    edit=pg.locator("#mural-legenda-texto")
                    assert edit.evaluate("e=>parseFloat(getComputedStyle(e).fontSize)")>=16
                    edit.fill(label+" corrigida");edit.focus();pg.locator("#mural-legenda-salvar").evaluate("e=>e.form.requestSubmit()")
                    expect(post.locator(".mural-legenda")).to_have_text(label+" corrigida")
                    expect(pg.locator("#mural-legenda-editar")).to_be_hidden()
                    assert pg.evaluate("document.activeElement?.id")!="mural-legenda-texto"
                    assert abs(pg.evaluate("visualViewport.scale")-scale)<.02
                    assert not errors,errors
                    print(f"MURAL_ZOOM_OK {width}px standalone={standalone} font={font}px scale={scale}",flush=True)
                    ctx.close()
                browser.close()
        finally:server.shutdown()
if __name__=="__main__":run()
