"""UI do Mural: opções de mascotes, prévia obrigatória, moldura e publicação manual."""
import io,os,time,tempfile,threading,json,base64
from pathlib import Path
from PIL import Image,ImageDraw
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
os.environ["DB_PATH"]=str(Path(tempfile.mkdtemp(prefix="mural-mascotes-ui-"))/"teste.db")
import app,mural,figurinhas as fig
mural.somente_leitura=lambda:False
app.salvar_usuario("Master Mural Mascote UI","","1234","master",1)
app.salvar_usuario("Publicador Mural Mascote UI","","1234","publicador",1)
master=app.app.test_client();assert master.post("/api/entrar",json={"nome":"Master Mural Mascote UI","senha":"1234"}).status_code==200
cfg=dict(ativo=True,acesso="todos",modelo="gpt-image-2.6-flare",qualidade="medium",prompt=fig.PROMPT,limite_usuario=0,limite_total=0,api_key="sk-proj-TESTE-NAO-E-CHAVE-REAL-123456789",remover_chave=False)
assert master.post("/api/figurinhas/admin",json=cfg).status_code==200
foto=io.BytesIO();im=Image.new("RGB",(800,600),"lightblue");ImageDraw.Draw(im).rectangle((350,90,600,350),fill="green");im.save(foto,"JPEG")
chamadas=[]
def mock(req,timeout):
 j=json.loads(req.data);chamadas.append(j);time.sleep(.15)
 permitidas=j["text"]["format"]["schema"]["properties"]["planos"]["items"]["properties"]["itens"]["items"]["properties"]["arte"]["enum"]
 pos={"arte":"dupla" if "dupla" in permitidas else permitidas[0],"x":60,"y":440,"altura":490,"espelhar":False,"inclinacao":0,"sombra":True}
 plano={"rostos":[],"planos":[{"itens":[pos]}]}
 return io.BytesIO(json.dumps({"status":"completed","output":[{"type":"message","content":[{"type":"output_text","text":json.dumps(plano)}]}],"usage":{"input_tokens":50,"output_tokens":80}}).encode())
fig.abrir_openai=mock
server=make_server("127.0.0.1",0,app.app,threaded=True);threading.Thread(target=server.serve_forever,daemon=True).start();base=f"http://127.0.0.1:{server.server_port}"
try:
 with sync_playwright() as pw:
  b=pw.chromium.launch(channel="msedge",headless=True)
  for w in (320,390,1024):
   cx=b.new_context(viewport={"width":w,"height":844},service_workers="block");assert cx.request.post(base+"/api/entrar",data={"nome":"Publicador Mural Mascote UI","senha":"1234"}).ok
   pg=cx.new_page();erros=[];publicacoes=[];pg.on("pageerror",lambda e:erros.append(str(e)));pg.on("request",lambda r:publicacoes.append(r.url) if r.method=="POST" and r.url.endswith("/api/mural") else None)
   pg.goto(base);pg.locator("#tab-mais").click();pg.locator("button[data-p=mural]").click();pg.get_by_role("button",name="Publicar",exact=True).click()
   pg.locator("#mural-arquivo").set_input_files({"name":"foto.jpg","mimeType":"image/jpeg","buffer":foto.getvalue()})
   expect(pg.locator("#mural-mascotes")).to_be_visible()
   a=pg.locator('[name="mural-mascotes"][value="chiminha"]');z=pg.locator('[name="mural-mascotes"][value="berguinha"]')
   if w!=1024:a.check()
   if w!=320:z.check()
   expect(pg.locator("#mural-enviar")).to_be_disabled();expect(pg.locator("#mural-mascotes-gerar")).to_be_disabled()
   pg.locator("#mural-mascotes-consent").check();pg.locator("#mural-mascotes-gerar").click()
   expect(pg.locator("#mural-mascotes-previa")).to_be_visible(timeout=20000)
   expect(pg.locator("#mural-enviar")).to_be_enabled();assert not publicacoes
   assert len(chamadas[-1]["text"]["format"]["schema"]["properties"]["planos"]["items"]["properties"]["itens"]["items"]["properties"]["arte"]["enum"])==(3 if w==390 else 1)
   assert pg.locator("#mural-envio").evaluate("el=>el.scrollWidth<=el.clientWidth+2")
   if w==390:
    pg.locator("#mural-moldura").check();pg.locator("#mural-enviar").click();expect(pg.locator("#mural-envio")).not_to_be_visible(timeout=20000);assert len(publicacoes)==1
    expect(pg.locator(".mural-card").first).to_be_visible(timeout=20000)
   else:
    if w==320:a.uncheck()
    else:z.uncheck()
    expect(pg.locator("#mural-mascotes-previa")).not_to_be_visible();expect(pg.locator("#mural-enviar")).to_be_enabled();assert not publicacoes
    pg.get_by_role("button",name="Fechar nova publicação").click();expect(pg.locator("#mural-envio")).not_to_be_visible()
   assert not erros,erros
   cx.close()
  b.close()
finally:server.shutdown()
print("MURAL_MASCOTES_UI: 320/390/1024, escolha, consentimento, prévia, moldura, envio explícito e descarte OK")
