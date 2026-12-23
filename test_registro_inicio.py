"""Entrada lenta, cache e retomada offline; sem dados reais."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server


def run():
    with TemporaryDirectory(prefix="anotar-inicio-") as tmp:
        os.environ["DB_PATH"]=str(Path(tmp)/"teste.sqlite")
        import app
        u=app.salvar_usuario("QA Registro Inicio","","1234","publicador",1)
        srv=make_server("127.0.0.1",0,app.app,threaded=True)
        Thread(target=srv.serve_forever,daemon=True).start()
        url=f"http://127.0.0.1:{srv.server_port}"
        try:
            with sync_playwright() as pw:
                b=pw.chromium.launch(channel="msedge",headless=True)
                for w in (320,390,1024):
                    ctx=b.new_context(viewport={"width":w,"height":850},service_workers="block")
                    p=ctx.new_page();p.set_default_timeout(8000)
                    assert p.request.post(url+"/api/entrar",data={"nome":"QA Registro Inicio","senha":"1234"}).ok
                    p.goto(url)
                    expect(p.locator("#v2-registrar")).to_be_visible()
                    expect(p.locator("#passo-territorio")).to_be_hidden()
                    p.evaluate("(id)=>localStorage.setItem('anotar-versao:'+id,'1')",u["id"])
                    # An interruption in either dependency must not expose the previous form.
                    for script in ("agenda.js","registros-v2.js"):
                        pattern="**/"+script+"?*"
                        p.route(pattern,lambda route:route.abort())
                        p.goto(url)
                        expect(p.locator("#app-recarregar")).to_be_visible()
                        expect(p.locator("#registrar")).to_be_hidden()
                        expect(p.locator("#passo-territorio")).to_be_hidden()
                        p.unroute(pattern)
                        p.locator("#app-recarregar").click()
                        expect(p.locator("#v2-registrar")).to_be_visible()
                        expect(p.locator("#passo-territorio")).to_be_hidden()
                    p.locator('#tabs [data-p="meus"]').click()
                    expect(p.locator("#meus")).to_be_visible()
                    p.locator('#tabs [data-p="registrar"]').click()
                    expect(p.locator("#v2-registrar")).to_be_visible()
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    ctx.close()
                ctx=b.new_context(viewport={"width":390,"height":850})
                p=ctx.new_page();p.set_default_timeout(15000)
                assert p.request.post(url+"/api/entrar",data={"nome":"QA Registro Inicio","senha":"1234"}).ok
                p.goto(url)
                expect(p.locator("#v2-registrar")).to_be_visible()
                p.wait_for_function("navigator.serviceWorker.controller!==null")
                # A versão esperada é a publicada no service worker, não qualquer cache
                # antigo que por acaso consiga reabrir a página. Os arquivos exigidos
                # são os referenciados no HTML desta versão, inclusive o query string.
                import re
                sw=p.request.get(url+"/offline.js")
                assert sw.ok
                m=re.search(r'const NOME\s*=\s*"([^"]+)"',sw.text())
                assert m and m.group(1).startswith("anotar-publico-")
                assets=p.evaluate("""() => [...document.querySelectorAll('script[src], link[rel=stylesheet][href]')]
                    .map(e=>new URL(e.src||e.href)).map(u=>u.pathname+u.search)""")
                essenciais={}
                for nome in ("/agenda.js","/registros-v2.js","/registros-v2.css","/nao-em-casa.js","/instalar-anotar.js"):
                    versoes=[asset for asset in assets if asset.split("?")[0]==nome]
                    assert len(versoes)==1, (nome,versoes)
                    essenciais[nome]=versoes[0]
                assert p.evaluate("""async ({nome,arquivos})=>{
                    if (!(await caches.keys()).includes(nome)) return false;
                    const cache=await caches.open(nome);
                    for (const url of ['/',...arquivos]) {
                        const r=await cache.match(url);
                        if (!r || !r.ok) return false;
                    }
                    return true;
                }""",{"nome":m.group(1),"arquivos":list(essenciais.values())}), (m.group(1),essenciais)
                p.locator("#v2-terr-opcoes [data-terr='1']").click()
                p.locator("#v2-rua").fill("Rua Teste")
                p.locator("#v2-confirmar-rua").click()
                p.locator("#v2-numero").fill("925 AC 3.25")
                ctx.set_offline(True)
                p.reload(wait_until="domcontentloaded")
                expect(p.locator("#v2-registrar")).to_be_visible()
                expect(p.locator("#v2-numero")).to_have_value("925 AC 3.25")
                expect(p.locator("#passo-territorio")).to_be_hidden()
                ctx.set_offline(False)
                expect(p.locator("#v2-numero")).to_have_value("925 AC 3.25")
                ctx.close();b.close()
        finally:srv.shutdown()
    print("REGISTRO_INICIO_CACHE_OFFLINE_320_390_1024_OK")


if __name__=="__main__":
    run()
