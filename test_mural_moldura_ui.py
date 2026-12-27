"""Teste móvel isolado: moldura sob demanda, duas orientações e vídeo original."""
import os,tempfile,threading
from pathlib import Path
from io import BytesIO
from PIL import Image, ImageDraw
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
root=Path(tempfile.mkdtemp());os.environ["DB_PATH"]=str(root/"teste.db")
import app,mural
mural.somente_leitura=lambda:False
app.salvar_usuario("Master Moldura QA","","1234","master",1)
def foto(w,h):
 im=Image.new("RGB",(w,h),"#c6d9bb");d=ImageDraw.Draw(im)
 d.rectangle((0,0,w//2,h//2),fill="#86b6d3");d.rectangle((w//2,0,w,h//2),fill="#c294ae")
 d.ellipse((w*.3,h*.3,w*.7,h*.7),fill="#dfaf68")
 out=BytesIO();im.save(out,"JPEG",quality=94);return out.getvalue()
a,b=foto(1536,864),foto(864,1536)
server=make_server("127.0.0.1",0,app.app,threaded=True);threading.Thread(target=server.serve_forever,daemon=True).start();url=f"http://127.0.0.1:{server.server_port}"
try:
 with sync_playwright() as p:
  browser=p.chromium.launch(channel="msedge",headless=True)
  for width in (320,390):
   c=browser.new_context(viewport={"width":width,"height":844},is_mobile=True,has_touch=True,service_workers="block")
   pg=c.new_page();errs=[];recebidos=[];mods=[]
   pg.on("pageerror",lambda e:errs.append(str(e)))
   pg.on("request",lambda r:mods.append(r.url) if 'mural-moldura.js' in r.url else None)
   def rota(r):
    if r.request.method=="GET":
     response=r.fetch()
     dados=response.json();dados["video"]=True
     r.fulfill(response=response,json=dados)
    elif r.request.method=="POST":
     recebidos.append((r.request.headers,r.request.post_data_buffer))
     r.fulfill(status=201,json={"ok":True})
    else:r.continue_()
   pg.route("**/api/mural?*",rota);pg.route("**/api/mural",rota)
   assert c.request.post(url+"/api/entrar",data={"nome":"Master Moldura QA","senha":"1234"}).ok
   pg.goto(url);pg.wait_for_selector("#tab-mais",state="visible");pg.locator("#tab-mais").tap();pg.locator("[data-p=mural]").tap()
   pg.locator("#mural-publicar").tap()
   dlg=pg.locator("#mural-envio");flag=pg.locator("#mural-moldura")
   assert not flag.is_checked()
   assert dlg.evaluate("d=>d.scrollWidth<=innerWidth+1")
   pg.screenshot(path=f".qa-venv/mural-upload-{width}.png")
   pg.locator("#mural-arquivo").set_input_files({"name":"original.jpg","mimeType":"image/jpeg","buffer":a})
   assert pg.locator(".mural-envio-previa img").count()==1
   pg.locator("#mural-enviar").tap();expect(dlg).not_to_be_visible(timeout=20000)
   assert recebidos[-1][1]==a and not mods,"normal deve enviar bytes originais sem carregar a moldura"
   pg.locator("#mural-publicar").tap()
   pg.locator("#mural-arquivo").set_input_files([{"name":"horizontal.jpg","mimeType":"image/jpeg","buffer":a},{"name":"vertical.jpg","mimeType":"image/jpeg","buffer":b}])
   pg.locator("#mural-moldura-opcao").tap();assert flag.is_checked()
   pg.screenshot(path=f".qa-venv/mural-upload-selecionado-{width}.png")
   pg.locator("#mural-enviar").tap()
   expect(dlg).not_to_be_visible(timeout=45000)
   heads,body=recebidos[-1];sizes=list(map(int,heads["x-mural-fotos"].split(",")))
   assert len(sizes)==2 and sum(sizes)==len(body)
   h=Image.open(BytesIO(body[:sizes[0]]));v=Image.open(BytesIO(body[sizes[0]:]))
   assert h.size==(1760,1300),h.size
   assert v.size==(1078,1920),v.size
   h.save(f".qa-venv/moldura-horizontal-{width}.png");v.save(f".qa-venv/moldura-vertical-{width}.png")
   assert len(mods)==1,mods
   pg.locator("#mural-publicar").tap();assert not flag.is_checked()
   jw=pg.locator("#mural-moldura-jw");assert not jw.is_checked()
   pg.locator("#mural-arquivo").set_input_files([{"name":"horizontal.jpg","mimeType":"image/jpeg","buffer":a},{"name":"vertical.jpg","mimeType":"image/jpeg","buffer":b}])
   flag.check();jw.check();assert jw.is_checked() and not flag.is_checked()
   flag.check();assert flag.is_checked() and not jw.is_checked()
   jw.check();pg.screenshot(path=f".qa-venv/mural-moldura-jw-opcao-{width}.png")
   pg.locator("#mural-enviar").tap();expect(dlg).not_to_be_visible(timeout=45000)
   heads,body=recebidos[-1];sizes=list(map(int,heads["x-mural-fotos"].split(",")))
   assert len(sizes)==2 and sum(sizes)==len(body)
   h=Image.open(BytesIO(body[:sizes[0]]));v=Image.open(BytesIO(body[sizes[0]:]))
   assert h.size==(1920,1280),h.size
   assert v.size==(1080,1920),v.size
   h.save(f".qa-venv/moldura-jw-horizontal-{width}.png");v.save(f".qa-venv/moldura-jw-vertical-{width}.png")
   pg.locator("#mural-publicar").tap();assert not flag.is_checked() and not jw.is_checked()
   jw.check();pg.locator("#mural-arquivo").set_input_files({"name":"video.mp4","mimeType":"video/mp4","buffer":b"video-ficticio"})
   assert flag.is_disabled() and not flag.is_checked() and jw.is_disabled() and not jw.is_checked()
   pg.locator("#mural-enviar").tap();expect(dlg).not_to_be_visible(timeout=15000)
   assert recebidos[-1][0]["x-mural-tipo"]=="video" and recebidos[-1][1]==b"video-ficticio"
   assert not errs,errs
   pg.unroute_all(behavior="wait")
   c.close()
  browser.close()
finally:server.shutdown()
print("MOLDURA_UI_OK",flush=True)
