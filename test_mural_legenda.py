"""Legenda opcional em mídia atual/antiga; banco e navegador sintéticos."""
import base64
import os
import time
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from PIL import Image

BASE="/api/mural"

def check(r,status):
    assert r.status_code==status,(r.status_code,r.get_json(silent=True))
    return r.get_json()

def run():
    with TemporaryDirectory(prefix="mural-legenda-qa-") as tmp:
        os.environ["DB_PATH"]=str(Path(tmp)/"test.db")
        import app,mural
        mural.somente_leitura=lambda:False
        def login(nome,tipo):
            app.salvar_usuario(nome,"","1234",tipo,1)
            c=app.app.test_client();check(c.post("/api/entrar",json={"nome":nome,"senha":"1234"}),200);return c
        owner=login("Autor Legenda QA","publicador")
        master=login("Master Legenda QA","master")
        other=login("Outro Legenda QA","publicador")
        im=BytesIO();Image.new("RGB",(80,80),"blue").save(im,"JPEG");raw=im.getvalue()
        def upload(c,legenda=None,album=False):
            h={"X-Mural-Tipo":"foto"}
            if legenda is not None:h["X-Mural-Legenda"]=base64.b64encode(legenda.encode()).decode()
            if album:h["X-Mural-Fotos"]=f"{len(raw)},{len(raw)}"
            return c.post(BASE,data=raw*2 if album else raw,headers=h,content_type="application/octet-stream")
        def ready(c,pid):
            for _ in range(100):
                posts=check(c.get(BASE),200)["posts"]
                p=next((p for p in posts if p["id"]==pid),None)
                if p and p["estado"]=="pronto":return p
                time.sleep(.08)
            raise AssertionError("Mídia não preparada")
        def save(c,pid,leg,anterior="",status=200):return check(c.put(f"{BASE}/{pid}/legenda",json={"legenda":leg,"anterior":anterior}),status)
        old=check(upload(owner),201)["id"];p=ready(owner,old);assert p["legenda"]=="" and p["pode_editar_legenda"]
        original=owner.get(p["midia"]).data
        caption="Uma manhã especial 😊\n& <b>literal</b>"
        assert save(owner,old,caption)["legenda"]==caption
        assert ready(master,old)["legenda"]==caption and not ready(master,old)["pode_editar_legenda"]
        save(master,old,"Não autorizado",caption,404);save(other,old,"Não autorizado",caption,404)
        save(owner,old,"Desatualizada","",409);save(owner,old,"a"*501,caption,400)
        assert ready(owner,old)["legenda"]==caption and owner.get(p["midia"]).data==original
        assert save(owner,old,"   ",caption)["legenda"]==""
        newer=check(upload(owner,"Fotos da campanha 🙌",True),201)["id"];p=ready(owner,newer);assert p["legenda"]=="Fotos da campanha 🙌" and p["fotos"]==2
        check(upload(owner,"a"*501),400)
        check(owner.post(BASE,data=raw,headers={"X-Mural-Tipo":"foto","X-Mural-Legenda":"not/base64!"},content_type="application/octet-stream"),400)
        # A real short silent synthetic MP4 exercises the same streaming header contract.
        from mural_midia import _ffmpeg
        import subprocess
        ff=_ffmpeg()
        if ff:
            clip=Path(tmp)/"legenda.mp4"
            subprocess.run([ff,"-hide_banner","-loglevel","error","-f","lavfi","-i","color=c=blue:s=320x240:d=1","-c:v","libx264","-threads","1",str(clip)],check=True,timeout=12)
            label="Vídeo novo 🎬"
            mid=check(owner.post(BASE,data=clip.read_bytes(),headers={"X-Mural-Tipo":"video","X-Mural-Legenda":base64.b64encode(label.encode()).decode()},content_type="application/octet-stream"),201)["id"]
            assert ready(owner,mid)["legenda"]==label and ready(owner,mid)["tipo"]=="video"
            print("MURAL_LEGENDA_VIDEO_OK")
        # Existing video is editable without changing its media or type.
        with closing(app.db()) as c,c:
            uid=c.execute("SELECT usuario_id FROM mural_posts WHERE id=?",(old,)).fetchone()[0]
            vid=c.execute("INSERT INTO mural_posts(congregacao_id,usuario_id,criado,tipo,arquivo,estado) VALUES(1,?,?, 'video','qa_video_caption','pronto')",(uid,time.time())).lastrowid
            outra=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES('Outra Legenda QA','outra legenda qa',0)").lastrowid
        save(owner,vid,"Vídeo 🎥");assert ready(owner,vid)["tipo"]=="video"
        check(master.post("/api/congregacao/selecionar",json={"id":outra}),200)
        save(master,old,"Outra congregação","",404)
        check(master.post("/api/congregacao/selecionar",json={"id":1}),200)
        check(master.post(f"{BASE}/{old}/moderacao",json={"oculto":True}),200);save(owner,old,"Oculta","",404)
        check(master.post(f"{BASE}/{old}/moderacao",json={"oculto":False}),200)
        with patch.object(mural,"somente_leitura",return_value=True):
            assert not ready(owner,old)["pode_editar_legenda"];save(owner,old,"Campanha encerrada","",409)
        print("MURAL_LEGENDA_API_OK: emoji, album, video legado, dono, conflito, ocultacao, validade, sem alterar midia")
        if "--ui" not in __import__("sys").argv:return
        from werkzeug.serving import make_server
        from playwright.sync_api import sync_playwright,expect
        server=make_server("127.0.0.1",0,app.app);Thread(target=server.serve_forever,daemon=True).start();base=f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="msedge",headless=True)
                for width in (320,390,1024):
                    ctx=browser.new_context(viewport={"width":width,"height":800});pg=ctx.new_page();errors=[];pg.on("pageerror",lambda e:errors.append(str(e)))
                    pg.route("**/*",lambda route:route.continue_() if route.request.url.startswith(base) else route.abort())
                    pg.goto(base,wait_until="domcontentloaded");assert pg.evaluate("async()=> (await fetch('/api/entrar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nome:'Autor Legenda QA',senha:'1234'})})).ok")
                    pg.goto(base+"?qa=legenda",wait_until="domcontentloaded");pg.locator("#tab-mais").click();pg.locator("button[data-p=mural]").click()
                    texto="Nova legenda 😊 <b>texto</b>" if width==1024 else "Fotos da campanha 🙌"
                    post=pg.locator(".mural-card").filter(has_text=texto);expect(post.locator(".mural-legenda")).to_have_text(texto)
                    assert post.locator(".mural-legenda").evaluate("e=>e.previousElementSibling.classList.contains('mural-album')")
                    if width==390:
                        post.get_by_role("button",name="Editar legenda").click();pg.locator("#mural-legenda-texto").fill("Nova legenda 😊 <b>texto</b>");pg.locator("#mural-legenda-salvar").click();expect(pg.locator(".mural-legenda").filter(has_text="Nova legenda 😊 <b>texto</b>")).to_be_visible();assert pg.locator(".mural-legenda b").count()==0
                        pg.get_by_role("button",name="Publicar",exact=True).click();pg.locator("#mural-arquivo").set_input_files([{"name":"qa.jpg","mimeType":"image/jpeg","buffer":raw}]);pg.locator("#mural-legenda-nova").fill("Imagem nova 🌟");pg.locator("#mural-enviar").click();expect(pg.locator(".mural-legenda").filter(has_text="Imagem nova 🌟")).to_be_visible(timeout=20000)
                    assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth+1"),width
                    assert not errors,errors
                    ctx.close()
                browser.close()
        finally:server.shutdown()
        print("MURAL_LEGENDA_UI_OK: 320/390/1024, upload e edicao de legenda, texto literal seguro")

if __name__=="__main__":run()
