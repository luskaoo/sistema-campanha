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
        assert app.salvar_usuario("Publicador Mural QA","","1234","publicador",1)
        server=make_server("127.0.0.1",0,app.app)
        base=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="msedge",headless=True)
                for largura,dpr in ((390,3),(320,1),(1024,1)):
                    ctx=browser.new_context(viewport={"width":largura,"height":800},device_scale_factor=dpr,accept_downloads=True)
                    ctx.add_init_script("""Object.defineProperty(navigator,'share',{value:async v=>{if(window.simularCancelar)throw new DOMException("Cancelado","AbortError");window.compartilhado={nome:v.files[0].name,tamanho:v.files[0].size};}}); Object.defineProperty(navigator,'canShare',{value:()=>true});""")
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
                    assert page.evaluate("""async nome=> (await fetch('/api/entrar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nome,senha:'1234'})})).ok""", "Publicador Mural QA" if largura==320 else "Master Mural QA")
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
                    # Passive impression: the media must be loaded and shown, without click or reaction.
                    post.locator(".mural-preview").first.scroll_into_view_if_needed()
                    expect(post.locator(".mural-vistas span").first).not_to_have_text("0",timeout=8000)
                    if largura==320:
                        # Master already saw it; this second account must add a unique view without clicking.
                        expect(post.locator(".mural-vistas span").first).to_have_text("2",timeout=8000)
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
                    # Same post-level reaction and comments from the full-screen viewer.
                    dialog=page.locator("#mural-viewer")
                    assert dialog.evaluate("""d=>[...d.querySelectorAll('.mural-visual-btn')].every(b=>getComputedStyle(b).borderWidth==='0px'&&getComputedStyle(b).boxShadow==='none')""")
                    assert dialog.evaluate("d=>d.scrollWidth<=innerWidth")
                    assert dialog.locator("#mural-compartilhar").get_attribute("aria-label")=="Compartilhar"
                    assert dialog.locator("#mural-baixar svg").count()==1
                    total=page.locator("#mural-viewer-reagir span")
                    reacao=dialog.locator("#mural-viewer-reagir")
                    # A tap toggles the heart; a sustained press does not post anything.
                    if reacao.get_attribute("data-reacao"):
                        reacao.click();expect(reacao).to_have_attribute("data-reacao","")
                    antes=int(total.inner_text())
                    reacao.click();expect(reacao).to_have_attribute("data-reacao","coracao")
                    expect(total).to_have_text(str(antes+1))
                    menu=dialog.locator("#mural-viewer-reacoes")
                    expect(menu).not_to_be_visible()
                    reacao.click(delay=600);expect(menu).to_be_visible()
                    expect(total).to_have_text(str(antes+1))
                    assert menu.evaluate("d=>d.scrollWidth<=d.clientWidth && d.getBoundingClientRect().left>=0 && d.getBoundingClientRect().right<=innerWidth")
                    emoji=menu.locator("[data-reacao=palmas]")
                    emoji.click();expect(total).to_have_text(str(antes+1));expect(menu).not_to_be_visible()
                    expect(post.locator(".mural-grupo-reacoes > button:first-child")).to_have_attribute("data-reacao","palmas")
                    reacao.click(delay=600);expect(emoji).to_have_attribute("aria-pressed","true")
                    page.keyboard.press("Escape");expect(dialog).to_be_visible();expect(menu).not_to_be_visible()
                    reacao.click();expect(total).to_have_text(str(antes));expect(reacao).to_have_attribute("data-reacao","")
                    comentarios=dialog.locator("#mural-viewer-comentar span")
                    antes_comentarios=int(comentarios.inner_text())
                    dialog.locator("#mural-viewer-comentar").click()
                    conversa=page.locator("#mural-conversa")
                    expect(conversa).to_be_visible()
                    assert conversa.locator("[data-mural-fechar]").evaluate("b=>getComputedStyle(b).borderWidth")== "0px"
                    comentario="Comentário QA "+str(largura)
                    conversa.locator("#mural-texto").fill(comentario)
                    conversa.get_by_role("button",name="Comentar",exact=True).click()
                    expect(conversa).not_to_be_visible()
                    expect(dialog).to_be_visible()
                    dialog.locator("#mural-viewer-comentar").click()
                    expect(conversa.locator("#mural-comentarios")).to_contain_text(comentario)
                    conversa.get_by_role("button",name="Fechar comentários").click()
                    expect(dialog).to_be_visible()
                    expect(comentarios).to_have_text(str(antes_comentarios+1))
                    assert post.locator(".mural-grupo-comentarios .mural-expandir span").inner_text()==str(antes_comentarios+1)
                    # Cancelled share is not a completed share; no outside link ever generated.
                    compartilhamentos=post.locator(".mural-acoes-feed > button:not(.mural-vistas) [data-mural-numero]")
                    valor=compartilhamentos.inner_text()
                    page.evaluate("window.simularCancelar=true")
                    dialog.locator("#mural-compartilhar").click()
                    expect(compartilhamentos).to_have_text(valor)
                    page.evaluate("window.simularCancelar=false")
                    old=viewer.get_attribute("src")
                    page.get_by_role("button",name="Próxima foto",exact=True).click()
                    expect(page.locator("#mural-compartilhar")).to_be_enabled(timeout=15000)
                    page.wait_for_function("()=>document.querySelector('#mural-viewer-midia img')?.naturalWidth>0")
                    assert viewer.get_attribute("src")!=old
                    assert len([x for x in downloads[before:] if x[1]=="2"])<=2
                    with page.expect_download() as evento:
                        page.locator("#mural-baixar").click()
                    assert evento.value.suggested_filename.endswith("-foto-2.jpg")
                    # Simulate iOS's share sheet; saving/cancelling must never navigate away.
                    if largura==390:
                        page.evaluate("Object.defineProperty(navigator,'userAgent',{configurable:true,value:'Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)'})")
                        antes_url=page.url
                        page.evaluate("window.compartilhado=null")
                        page.locator("#mural-baixar").click()
                        assert page.evaluate("window.compartilhado.nome").endswith("-foto-2.jpg")
                        assert page.url==antes_url
                        expect(dialog).to_be_visible()
                        page.evaluate("window.simularCancelar=true")
                        page.locator("#mural-baixar").click()
                        expect(dialog).to_be_visible()
                        assert page.url==antes_url
                        page.evaluate("window.simularCancelar=false")
                    page.get_by_role("button",name="Fechar mídia").click()
                    expect(page.locator("#mural-viewer")).not_to_be_visible()
                    # Feed touch (real mobile events via CDP) and desktop hold share the same logic.
                    feedbtn=post.locator(".mural-grupo-reacoes > button:first-child")
                    feedmenu=post.locator(".mural-reacoes-flutuante")
                    feedbtn.scroll_into_view_if_needed()
                    if largura<=390:
                        cdp=ctx.new_cdp_session(page)
                        cdp.send("Emulation.setTouchEmulationEnabled",{"enabled":True,"maxTouchPoints":1})
                        def toque(ms):
                            box=feedbtn.bounding_box();pos={"x":box["x"]+box["width"]/2,"y":box["y"]+box["height"]/2}
                            cdp.send("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[pos]})
                            page.wait_for_timeout(ms)
                            cdp.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
                        toque(80)
                    else:feedbtn.click()
                    expect(feedbtn).to_have_attribute("data-reacao","coracao")
                    expect(feedmenu).not_to_be_visible()
                    if largura<=390:toque(650)
                    else:feedbtn.click(delay=650)
                    expect(feedmenu).to_be_visible();expect(feedbtn).to_have_attribute("data-reacao","coracao")
                    assert feedmenu.evaluate("d=>d.getBoundingClientRect().left>=0 && d.getBoundingClientRect().right<=innerWidth")
                    feedmenu.locator("[data-reacao=joinha]").click();expect(feedbtn).to_have_attribute("data-reacao","joinha");expect(feedmenu).not_to_be_visible()
                    feedbtn.click();expect(feedbtn).to_have_attribute("data-reacao","")
                    # Feed comment success closes. Failed POST leaves the text and dialog intact.
                    post.get_by_role("button",name="Escrever comentário").click()
                    expect(conversa).to_be_visible();conversa.locator("#mural-texto").fill("Tentativa QA")
                    page.route("**/api/mural/*/comentarios",lambda r:r.fulfill(status=400,json={"ok":False,"erro":"Falha simulada"}) if r.request.method=="POST" else r.continue_())
                    conversa.get_by_role("button",name="Comentar",exact=True).click()
                    expect(conversa.locator("#mural-conversa-status")).to_have_text("Falha simulada")
                    expect(conversa.locator("#mural-texto")).to_have_value("Tentativa QA")
                    page.unroute("**/api/mural/*/comentarios")
                    conversa.get_by_role("button",name="Comentar",exact=True).click();expect(conversa).not_to_be_visible()
                    expect(post.locator(".mural-grupo-comentarios .mural-expandir span")).to_have_text(str(antes_comentarios+2))

                    assert page.evaluate("document.documentElement.scrollWidth===innerWidth")
                    assert not errors,errors
                    ctx.close()
                browser.close()
        finally:
            server.shutdown()
    print("MURAL_QUALIDADE_UI_320_390_1024_OK")

if __name__=="__main__":
    run()
