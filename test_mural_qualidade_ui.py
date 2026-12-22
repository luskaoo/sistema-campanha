"""Mural JPEG: feed adaptativo, upload único e compartilhamento sem fetch duplicado."""
import os
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import urlsplit, parse_qs

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server


def imagem(cor):
    buf=BytesIO()
    im=Image.new("RGB",(2400,1600),cor)
    d=ImageDraw.Draw(im)
    for i in range(100):
        d.line((i*22,0,2399-i*12,1599),fill="white",width=2)
    im.save(buf,"JPEG",quality=94)
    return buf.getvalue()


def run():
    with TemporaryDirectory(prefix="mural-qualidade-") as tmp:
        os.environ["DB_PATH"]=str(Path(tmp)/"teste.db")
        import app, mural
        mural.somente_leitura=lambda:False
        recebidos=[]
        compactar_original=mural.compactar
        def capturar(origem,*args):
            recebidos.append(origem.read_bytes())
            return compactar_original(origem,*args)
        mural.compactar=capturar
        assert app.salvar_usuario("Master Mural QA","","1234","master",1)
        server=make_server("127.0.0.1",0,app.app)
        base=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="msedge",headless=True)
                for largura,dpr in ((390,3),(320,1),(1024,1)):
                    ctx=browser.new_context(viewport={"width":largura,"height":800},device_scale_factor=dpr,accept_downloads=True)
                    ctx.add_init_script("""Object.defineProperty(navigator,'share',{value:async v=>{window.compartilhado={nome:v.files[0].name,tamanho:v.files[0].size};}}); Object.defineProperty(navigator,'canShare',{value:()=>true});""")
                    page=ctx.new_page()
                    errors=[]; downloads=[]; uploads=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    def req(r):
                        u=urlsplit(r.url)
                        if r.method=="POST" and u.path=="/api/mural": uploads.append(r.post_data_buffer)
                        if r.method=="GET" and u.path.startswith("/api/mural/") and u.path.endswith("/midia"):
                            downloads.append((u.path,parse_qs(u.query).get("foto",["1"])[0]))
                    page.on("request",req)
                    page.goto(base,wait_until="domcontentloaded",timeout=30000)
                    assert page.evaluate("""async()=> (await fetch('/api/entrar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nome:'Master Mural QA',senha:'1234'})})).ok""")
                    page.goto(base+"?mural=qa",wait_until="domcontentloaded",timeout=30000)
                    page.locator("#tab-mais").click()
                    page.locator("button[data-p=mural]").click()
                    if largura==390:
                        page.get_by_role("button",name="Publicar",exact=True).click()
                        a,b=imagem("red"),imagem("blue")
                        page.locator("#mural-arquivo").set_input_files([{"name":"a.jpg","mimeType":"image/jpeg","buffer":a},{"name":"b.jpg","mimeType":"image/jpeg","buffer":b}])
                        page.locator("#mural-enviar").click()
                        expect(page.locator(".mural-album").first).to_be_visible(timeout=25000)
                        assert recebidos==[a,b], "originais elegíveis devem seguir intactos"
                    post=page.locator(".mural-card").first
                    expect(post.locator(".mural-preview").first).to_be_visible(timeout=15000)
                    pre=post.locator(".mural-preview img").first
                    page.wait_for_function("(alvo)=>document.querySelector('.mural-preview img')?.naturalWidth===alvo",arg=480 if largura==320 else 1920)
                    src=pre.get_attribute("src")
                    if largura==320:
                        assert "/miniatura" in src and pre.evaluate("(i)=>i.naturalWidth")==480
                    else:
                        assert "/midia" in src and pre.evaluate("(i)=>i.naturalWidth")==1920
                    before=len(downloads)
                    post.get_by_role("button",name="Abrir foto 1 de 2").click()
                    expect(page.locator("#mural-compartilhar")).to_be_enabled(timeout=15000)
                    viewer=page.locator("#mural-viewer-midia img")
                    page.wait_for_function("()=>document.querySelector('#mural-viewer-midia img')?.naturalWidth>0")
                    assert viewer.get_attribute("src").startswith("blob:")
                    # One authenticated request supplies both the viewer and the share file.
                    assert len([x for x in downloads[before:] if x[1]=="1"])==1,downloads[before:]
                    page.locator("#mural-compartilhar").click()
                    assert page.evaluate("window.compartilhado.nome").endswith(".jpg")
                    assert 0<page.evaluate("window.compartilhado.tamanho")<=500*1024
                    old=viewer.get_attribute("src")
                    page.get_by_role("button",name="Próxima foto",exact=True).click()
                    expect(page.locator("#mural-compartilhar")).to_be_enabled(timeout=15000)
                    page.wait_for_function("()=>document.querySelector('#mural-viewer-midia img')?.naturalWidth>0")
                    assert viewer.get_attribute("src")!=old
                    assert len([x for x in downloads[before:] if x[1]=="2"])<=2
                    with page.expect_download() as evento:
                        page.locator("#mural-baixar").click()
                    assert evento.value.suggested_filename.endswith("-foto-2.jpg")
                    page.get_by_role("button",name="Fechar mídia").click()
                    expect(page.locator("#mural-viewer")).not_to_be_visible()
                    assert page.evaluate("document.documentElement.scrollWidth===innerWidth")
                    assert not errors,errors
                    ctx.close()
                browser.close()
        finally:
            server.shutdown()
    print("MURAL_QUALIDADE_UI_320_390_1024_OK")

if __name__=="__main__":
    run()
