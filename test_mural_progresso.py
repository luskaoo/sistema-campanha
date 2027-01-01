"""Local video upload progress and acknowledgement; exclusively synthetic data."""
import os, subprocess, time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright, expect

def run():
    with TemporaryDirectory(prefix="anotar-mural-progress-") as td:
        os.environ["DB_PATH"]=str(Path(td)/"test.db")
        import app,mural
        from mural_midia import _ffmpeg
        ff=_ffmpeg();assert ff,"ffmpeg indisponivel"
        mural.somente_leitura=lambda:False
        app.salvar_usuario("Video QA","", "1234","master",1)
        clip=Path(td)/"qa.mp4"
        subprocess.run([ff,"-hide_banner","-loglevel","error","-f","lavfi","-i","testsrc2=size=640x480:rate=24:duration=3","-c:v","libx264","-crf","16","-threads","1",str(clip)],check=True,timeout=25)
        assert clip.stat().st_size>100000,clip.stat().st_size
        server=make_server("127.0.0.1",0,app.app,threaded=True)
        Thread(target=server.serve_forever,daemon=True).start();base=f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="msedge",headless=True)
                for width in (390,320):
                    ctx=browser.new_context(viewport={"width":width,"height":800},service_workers="block")
                    pg=ctx.new_page();errors=[];pg.on("pageerror",lambda e:errors.append(str(e)))
                    pg.route("**/*",lambda route:route.continue_() if route.request.url.startswith(base) else route.abort())
                    pg.goto(base,wait_until="domcontentloaded")
                    assert pg.evaluate("async()=> (await fetch('/api/entrar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nome:'Video QA',senha:'1234'})})).ok")
                    pg.goto(base+"?qa=upload",wait_until="domcontentloaded");pg.locator("#tab-mais").click();pg.locator("button[data-p=mural]").click()
                    expect(pg.locator("#mural-publicar")).to_be_visible()
                    pg.locator("#mural-publicar").click();pg.locator("#mural-arquivo").set_input_files(str(clip))
                    pg.locator("#mural-legenda-nova").fill("Video QA "+str(width))
                    cdp=ctx.new_cdp_session(pg)
                    cdp.send("Network.enable")
                    cdp.send("Network.emulateNetworkConditions",{"offline":False,"latency":100,"downloadThroughput":1000000,"uploadThroughput":65536})
                    # Observe actual browser-reported progress (no synthetic timer).
                    pg.locator("#mural-enviar").click()
                    expect(pg.locator("#mural-envio-progresso")).to_be_visible()
                    pg.wait_for_function("()=>{const e=document.querySelector('#mural-envio-barra');return e.value>0&&e.value<100}",timeout=25000)
                    pct=pg.locator("#mural-envio-barra").evaluate("e=>e.value")
                    assert 0<pct<100,pct
                    assert pg.locator("#mural-envio-percentual").inner_text().endswith("%")
                    expect(pg.locator("#mural-envio [data-mural-fechar]")).to_be_disabled()
                    expect(pg.locator("#mural-enviar")).to_be_disabled()
                    pg.keyboard.press("Escape");expect(pg.locator("#mural-envio")).to_be_visible()
                    assert pg.locator("#mural-envio-progresso").evaluate("e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1}")
                    expect(pg.locator("#mural-status")).to_have_text("V\u00eddeo publicado com sucesso.",timeout=60000)
                    expect(pg.locator(".mural-legenda").filter(has_text="Video QA "+str(width))).to_be_visible()
                    cdp.send("Network.emulateNetworkConditions",{"offline":False,"latency":0,"downloadThroughput":-1,"uploadThroughput":-1})
                    # A server refusal must not imply success. Retain the file and unlock retry.
                    def reject(route):
                        if route.request.method=="POST":route.fulfill(status=413,content_type="application/json",body='{"erro":"Arquivo recusado no teste."}')
                        else:route.continue_()
                    pg.route(base+"/api/mural",reject)
                    pg.locator("#mural-publicar").click();pg.locator("#mural-arquivo").set_input_files(str(clip));pg.locator("#mural-enviar").click()
                    expect(pg.locator("#mural-envio-status")).to_have_text("Arquivo recusado no teste.",timeout=10000)
                    expect(pg.locator("#mural-envio")).to_be_visible();expect(pg.locator("#mural-envio-progresso")).to_be_hidden();expect(pg.locator("#mural-enviar")).to_be_enabled()
                    assert pg.locator("#mural-arquivo").evaluate("e=>e.files.length")==1
                    pg.locator("#mural-envio [data-mural-fechar]").click();expect(pg.locator("#mural-envio")).to_be_hidden()
                    assert not errors,errors
                    print(f"MURAL_UPLOAD_PROGRESS_OK {width}px real={pct}% / confirmado / erro sem duplicar",flush=True)
                    ctx.close()
                browser.close()
        finally:server.shutdown()
if __name__=="__main__":run()
