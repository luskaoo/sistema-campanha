"""Mural: só baixa fotos visíveis e mantém toda a resolução ao abrir."""
import os,sys,time
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from threading import Thread
from PIL import Image
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

def run(baseline=False):
    with TemporaryDirectory(prefix="mural-velocidade-") as tmp:
        os.environ["DB_PATH"]=str(Path(tmp)/"teste.db")
        import app,mural
        mural.somente_leitura=lambda:False
        assert app.salvar_usuario("Master Mural Velocidade","","1234","master",1)
        pasta=Path(tmp)/"mural-privado"/"1";pasta.mkdir(parents=True)
        foto=Image.effect_noise((1920,1440),30).convert("RGB")
        grande=pasta/"modelo.jpg";pequena=pasta/"modelo.mini.jpg"
        foto.save(grande,"JPEG",quality=76);foto.thumbnail((480,480));foto.save(pequena,"JPEG",quality=77)
        with closing(app.db()) as c,c:
            uid=c.execute("SELECT id FROM usuarios WHERE nome=?",("Master Mural Velocidade",)).fetchone()[0]
            for i in range(12):
                nome="qa"+str(i)
                pid=c.execute("INSERT INTO mural_posts(congregacao_id,usuario_id,criado,tipo,arquivo,estado,bytes) VALUES(1,?,?, 'foto',?,'pronto',0)",(uid,time.time(),nome)).lastrowid
                if i==11:c.execute("INSERT INTO mural_albuns VALUES(?,5)",(pid,))
                for j in range(1,6 if i==11 else 2):
                    chave=nome if j==1 else nome+"-"+str(j)
                    (pasta/(chave+".jpg")).write_bytes(grande.read_bytes())
                    (pasta/(chave+".mini.jpg")).write_bytes(pequena.read_bytes())
        server=make_server("127.0.0.1",0,app.app,threaded=True)
        base=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="msedge",headless=True)
                ctx=browser.new_context(viewport={"width":390,"height":844},device_scale_factor=3)
                page=ctx.new_page(); requests=[]
                page.on("request",lambda r:requests.append(r.url) if "/api/mural/" in r.url and ("/midia" in r.url or "/miniatura" in r.url) else None)
                page.goto(base,wait_until="domcontentloaded")
                assert page.evaluate("""async()=> (await fetch('/api/entrar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nome:'Master Mural Velocidade',senha:'1234'})})).ok""")
                page.goto(base+"?mural=velocidade",wait_until="domcontentloaded")
                page.locator("#tab-mais").click();page.locator("button[data-p=mural]").click()
                cards=page.locator(".mural-card");expect(cards).to_have_count(12)
                page.wait_for_timeout(1300)
                full=[u for u in requests if "/midia" in u]
                small=[u for u in requests if "/miniatura" in u]
                print("FEED_INICIAL",len(full),"completas",len(small),"miniaturas",flush=True)
                if not baseline:
                    assert 1<=len(full)<=3,full
                    assert not any("foto=" in u for u in requests),requests
                    assert not any("/api/mural/1/" in u for u in requests),requests
                    first=cards.first.locator(".mural-preview").first
                    page.wait_for_function("()=>document.querySelector('.mural-preview img')?.naturalWidth===1920")
                    cards.first.get_by_role("button",name="Próxima foto no carrossel").click()
                    page.wait_for_function("()=>Array.from(document.querySelectorAll('.mural-album-faixa img')).some(i=>i.src.includes('foto=2')&&i.naturalWidth===1920)")
                    assert any("foto=2" in u and "/midia" in u for u in requests)
                    assert not any("foto=5" in u for u in requests)
                    cards.last.scroll_into_view_if_needed()
                    page.wait_for_function("()=>Array.from(document.querySelectorAll('.mural-card:last-child img')).some(i=>i.naturalWidth===1920)")
                    assert any("/api/mural/1/midia" in u for u in requests)
                ctx.close();browser.close()
        finally:server.shutdown()
    print("MURAL_VELOCIDADE_OK")
if __name__=="__main__":run("--baseline" in sys.argv)
