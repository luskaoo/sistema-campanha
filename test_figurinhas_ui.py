import os,tempfile,threading,io,time
from pathlib import Path
from PIL import Image,ImageDraw
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
root=Path(tempfile.mkdtemp(prefix="figurinhas-ui-"));os.environ["DB_PATH"]=str(root/"teste.db")
import app,figurinhas as fig
app.salvar_usuario("Master Fig UI","","1234","master",1)
app.salvar_usuario("Publicador Fig A","","1234","publicador",1)
app.salvar_usuario("Publicador Fig B","","1234","publicador",1)
out=io.BytesIO();im=Image.new("RGBA",(1024,1024));ImageDraw.Draw(im).ellipse((120,120,900,900),fill="#f48e23");im.save(out,"PNG")
foto=io.BytesIO();Image.new("RGB",(864,1536),"#a9c3eb").save(foto,"JPEG")
anim=io.BytesIO();frames=[]
for x in (100,150,200,150):
 frame=Image.new("RGBA",(512,512));draw=ImageDraw.Draw(frame)
 draw.ellipse((185,70,325,210),fill="#f48e23");draw.rectangle((230,210,280,410),fill="#187295")
 draw.ellipse((x,220,x+60,280),fill="#f48e23");frames.append(frame)
frames[0].save(anim,"GIF",save_all=True,append_images=frames[1:],duration=200,loop=0,disposal=2)
chamadas_mascotes=[]
fig.gerar_openai=lambda *args,**kw:(chamadas_mascotes.append(kw.get("mascotes",())) or (anim.getvalue() if args[-2]=="animada" else out.getvalue(),20,30,1060))
fig.testar_openai=lambda *args:(True,"Conexão OK.")
server=make_server("127.0.0.1",0,app.app,threaded=True);threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_port}"
try:
 with sync_playwright() as p:
  b=p.chromium.launch(channel="msedge",headless=True)
  def abrir(nome,w=390,mob=True):
   ctx=b.new_context(viewport={"width":w,"height":844},is_mobile=mob,has_touch=mob,service_workers="block")
   assert ctx.request.post(base+"/api/entrar",data={"nome":nome,"senha":"1234"}).ok
   pg=ctx.new_page();errs=[];pg.on("pageerror",lambda e:errs.append(str(e)));pg.goto(base);pg.wait_for_selector("#tab-mais",state="visible");return ctx,pg,errs
  def ir(pg,p):
   pg.locator("#tab-mais").click();pg.locator(f"#mais-abas [data-p={p}]").click()
  # Uma versao em memoria avisa ao retomar, sem apagar ou recarregar uma anotacao.
  vctx=b.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,service_workers="block")
  import re
  versao=int(re.search(r'const NOME = "anotar-publico-v(\d+)"',(Path(__file__).parent/"static"/"offline.js").read_text(encoding="utf-8")).group(1))
  vctx.route("**/offline.js?verificar=1",lambda route:route.fulfill(status=200,content_type="application/javascript",body=f'const NOME = "anotar-publico-v{versao+1}";'))
  assert vctx.request.post(base+"/api/entrar",data={"nome":"Master Fig UI","senha":"1234"}).ok
  vp=vctx.new_page();vp.goto(base+f"/?v={versao}#/admin")
  expect(vp.locator("#app-atualizacao")).to_be_visible()
  assert "?v=" not in vp.url
  vp.wait_for_selector("#tab-mais",state="visible");ir(vp,"admin");url_atual=vp.url
  vp.locator("#app-atualizar").click();expect(vp.locator("#excluir")).to_be_visible()
  vp.locator("#excluir-voltar").click();expect(vp.locator("#excluir")).not_to_be_visible();expect(vp.locator("#app-atualizacao")).to_be_visible()
  assert vp.url==url_atual and "?v=" not in vp.url
  for ident in ("congregacoes","fig-admin","wa-admin","mural-admin","auditoria-bloco","lixeira"):
   expect(vp.locator("#"+ident+" > summary")).to_be_visible()
   assert vp.locator("#"+ident+" > summary svg").count()==2
  vp.locator("#mural-admin > summary").click()
  expect(vp.locator("#mural-limite-master")).to_have_value("50")
  expect(vp.locator("#mural-limite-usuario")).to_have_value("12")
  vp.locator("#mural-limite-master").fill("0")
  vp.locator("#mural-limite-usuario").fill("18")
  vp.locator("#mural-admin-salvar").click()
  expect(vp.locator("#mural-admin-status")).to_have_text("Limites salvos.")
  vp.reload();expect(vp.locator("#mural-admin")).to_be_visible()
  vp.locator("#mural-admin > summary").click()
  expect(vp.locator("#mural-limite-master")).to_have_value("0")
  expect(vp.locator("#mural-limite-usuario")).to_have_value("18")
  vp.locator("#mural-admin > summary").click()
  assert vp.locator("#wa-admin").evaluate("e=>!e.open")
  expect(vp.locator("#wa-admin > summary")).to_contain_text("FGC Tecnologia")
  vp.locator("#wa-admin > summary").click();expect(vp.locator("#wa-admin-form")).to_be_visible()
  assert vp.locator("#wa-numero").input_value()=="+15559562395" and vp.locator("#wa-modo").input_value()=="off"
  expect(vp.locator("#wa-teste-envio")).to_be_disabled()
  for ident in ("wa-token","wa-app-secret","wa-verify"):
   expect(vp.locator("#"+ident+"-selo")).to_have_text("Não cadastrado")
  vp.locator("#wa-token").fill("TOKEN-FICTICIO-123456789")
  vp.locator("#wa-app-secret").fill("SECRET-FICTICIO-123456789")
  vp.locator("#wa-verify").fill("VERIFY-FICTICIO-123456789")
  vp.locator("#wa-admin-salvar").click()
  expect(vp.locator("#wa-admin-status")).to_contain_text("Configuração salva")
  for ident in ("wa-token","wa-app-secret","wa-verify"):
   expect(vp.locator("#"+ident+"-selo")).to_have_text("Cadastrado")
   expect(vp.locator("#"+ident+"-selo")).to_have_class("api-selo cadastrado")
   expect(vp.locator("#"+ident)).to_have_value("")
  vp.locator("#wa-app-secret").scroll_into_view_if_needed();vp.screenshot(path=".qa-venv/admin-selos-390.png")
  vp.locator("#wa-admin > summary").click()
  vp.locator("#admin h2").first.scroll_into_view_if_needed()
  vp.screenshot(path=".qa-venv/admin-secoes-390.png",full_page=True)
  vctx.close()
  c,pg,errs=abrir("Master Fig UI",1280,False);ir(pg,"admin");expect(pg.locator("#fig-admin")).to_be_visible()
  pg.locator("#fig-admin summary").click()
  expect(pg.locator("#fig-admin-chave-selo")).to_have_text("Não cadastrado")
  pg.locator("#fig-admin-chave").fill("sk-proj-TESTE-NAO-E-CHAVE-REAL-123456789")
  pg.locator("#fig-admin-teste").click();expect(pg.locator("#fig-admin-status")).to_contain_text("Conexão OK")
  pg.locator("#fig-admin-acesso").select_option("todos")
  pg.locator("#fig-admin-usuario").fill("25");pg.locator("#fig-admin-total").fill("1500")
  pg.locator("#fig-admin-ativo").check();pg.locator("#fig-admin-salvar").click()
  expect(pg.locator("#fig-admin-status")).to_contain_text("Configuração salva.")
  assert pg.locator("#fig-admin-chave").input_value()==""
  expect(pg.locator("#fig-admin-chave-selo")).to_have_text("Cadastrado")
  assert pg.locator("#fig-admin-usuario").input_value()=="25"
  assert pg.locator("#fig-admin-total").input_value()=="1500"
  pg.locator("#fig-admin").scroll_into_view_if_needed();pg.screenshot(path=".qa-venv/fig-admin-pc.png",full_page=True)
  assert not errs,errs
  c.close()
  # Mock exclusivo da interface: posição atualizada após reabrir a tela sem novo POST.
  qc,qp,qe=abrir("Publicador Fig A",390)
  pos=[3]
  qc.route("**/api/figurinhas/config",lambda route:route.fulfill(json={"ativo":True,"configurado":True,"restantes":5,"master":False,"rascunho":{"id":999,"estado":"processando","em_fila":pos[0]>0,"posicao_fila":pos[0],"tipo":"animada","erro":""}}))
  ir(qp,"figurinhas")
  expect(qp.locator("#fig-resultado-status")).to_contain_text("Posição: 3")
  expect(qp.locator("#fig-resultado-progresso")).to_be_visible()
  expect(qp.locator("#fig-resultado-progresso")).to_have_attribute("data-etapa","fila")
  assert qp.locator("#fig-resultado-progresso").get_attribute("aria-valuenow") is None
  expect(qp.locator("#fig-salvar")).not_to_be_visible()
  expect(qp.locator("#fig-cancelar")).to_be_visible()
  pos[0]=1
  qp.reload();expect(qp.locator("#fig-resultado-status")).to_contain_text("Posição: 1",timeout=15000)
  pos[0]=0
  expect(qp.locator("#fig-resultado-progresso")).to_have_attribute("data-etapa","gerando",timeout=10000)
  assert qp.locator("#fig-resultado-progresso").get_attribute("aria-valuenow") is None
  assert not qe,qe
  qc.close()
  c,pg,errs=abrir("Publicador Fig A",390);ir(pg,"figurinhas");expect(pg.locator("#fig-form")).to_be_visible()
  assert not pg.locator("#fig-escopo").is_visible()
  expect(pg.locator("#fig-galeria-filtro")).not_to_be_visible()
  expect(pg.locator("#fig-galeria-total")).to_have_text("Total: 0 figurinhas")
  assert pg.locator("#fig-local").count()==0
  pg.locator("#fig-foto").set_input_files({"name":"foto.jpg","mimeType":"image/jpeg","buffer":foto.getvalue()})
  pg.locator('label:has(input[value=animada])').click()
  pg.locator("#fig-expressao").fill("pulando")
  pg.locator("[data-fig-estilo=caricatura]").click()
  pg.locator('[name="fig-mascotes"][value="chiminha"]').check()
  pg.locator('[name="fig-mascotes"][value="berguinha"]').check()
  pg.locator("#fig-consentimento").check()
  pg.screenshot(path=".qa-venv/fig-upload-390.png")
  pg.locator("#fig-gerar").click()
  expect(pg.locator("#fig-salvar")).to_be_visible(timeout=45000)
  expect(pg.locator("#fig-resultado-progresso")).to_have_attribute("aria-valuenow","100")
  pg.wait_for_function("document.querySelector('#fig-resultado-img').naturalWidth>0")
  src=pg.locator("#fig-resultado-img").get_attribute("src")
  assert pg.locator(".fig-galeria .fig-item").count()==0
  # A foto precisa sobreviver a recarregar a aba: sem novo seletor de arquivos.
  assert pg.evaluate("sessionStorage.getItem('anotar-figurinha-rascunho-v1')")
  pg.reload();expect(pg.locator("#figurinhas")).to_be_visible()
  assert pg.url.endswith("#/figurinhas")
  expect(pg.locator("#fig-foto-titulo")).to_have_text("Foto da geração anterior")
  expect(pg.locator("#fig-consentimento")).to_be_checked()
  expect(pg.locator('input[value=animada]')).to_be_checked()
  expect(pg.locator("#fig-expressao")).to_have_value("pulando")
  expect(pg.locator("#fig-estilo")).to_have_value("caricatura")
  expect(pg.locator('[name="fig-mascotes"][value="chiminha"]')).to_be_checked()
  expect(pg.locator('[name="fig-mascotes"][value="berguinha"]')).to_be_checked()
  assert ("chiminha","berguinha") in chamadas_mascotes
  expect(pg.locator("[data-fig-estilo=caricatura]")).to_have_attribute("aria-pressed","true")
  assert pg.locator("#fig-foto").evaluate("e=>e.files.length")==0
  pg.on("filechooser",lambda _:errs.append("Seletor de arquivo inesperado"))
  pg.locator("#fig-expressao").fill("feliz")
  pg.locator("#fig-novamente").click()
  pg.wait_for_function("(src)=>!document.querySelector('#fig-resultado-img').hidden && document.querySelector('#fig-resultado-img').getAttribute('src')!==src",arg=src,timeout=45000)
  pg.wait_for_function("document.querySelector('#fig-resultado-img').naturalWidth>0")
  pg.screenshot(path=".qa-venv/fig-previa-390.png")
  pg.locator("#fig-salvar").click()
  expect(pg.locator(".fig-item")).to_have_count(1)
  expect(pg.locator("#fig-galeria-total")).to_have_text("Total: 1 figurinha")
  assert pg.get_by_role("button",name="Enviar pelo WhatsApp").is_visible()
  assert pg.locator(".fig-item .fig-acoes button").count()==4
  assert not pg.locator(".fig-acao-baixar").count()
  assert pg.get_by_role("button",name="Publicar no Mural").is_visible()
  assert all(e["width"]>=43 and e["height"]>=43 for e in pg.locator(".fig-item .fig-acoes button").evaluate_all("xs=>xs.map(x=>x.getBoundingClientRect().toJSON())"))
  c.route("**/api/figurinhas/whatsapp/perfil",lambda route:route.fulfill(json={"disponivel":True,"telefone":"5551999999999","bloqueado":True}))
  pg.get_by_role("button",name="Enviar pelo WhatsApp").click();expect(pg.locator("#fig-exportar")).to_be_visible()
  expect(pg.locator("#fig-whatsapp-numero")).to_have_value("+5551999999999")
  assert pg.locator("#fig-exportar-opcoes a[download],#fig-exportar-opcoes a[href*=formato]").count()==0
  expect(pg.get_by_role("button",name="Receber figurinha",exact=True)).to_be_visible()
  pg.locator("#fig-exportar-x").click()
  pg.get_by_role("button",name="Publicar no Mural").click();expect(pg.locator("#excluir")).to_be_visible()
  pg.locator("#excluir-ok").click();expect(pg.locator("#fig-galeria-status")).to_contain_text("enviada para o Mural")
  for _ in range(100):
   posts=c.request.get(base+"/api/mural").json()["posts"]
   if posts and posts[0]["estado"] not in ("fila","processando"):break
   time.sleep(.1)
  assert posts[0]["estado"]=="pronto" and posts[0]["tipo"]=="figurinha"
  midia=c.request.get(base+posts[0]["midia"]);assert midia.ok and midia.headers["content-type"].startswith("image/webp")
  im=Image.open(io.BytesIO(midia.body()));assert im.n_frames>1 and im.convert("RGBA").getpixel((0,0))[3]==0
  from mural_midia import _ffmpeg
  if _ffmpeg():
   copia=c.request.get(base+posts[0]["midia"]+"?compartilhar=1");assert copia.ok and copia.headers["content-type"].startswith("video/mp4") and copia.body()[4:8]==b"ftyp"
  expect(pg.locator(".fig-acao-status")).to_contain_text("enviada para o Mural")
  pg.get_by_role("button",name="Compartilhar figurinha").click()
  expect(pg.locator("#fig-exportar")).to_be_visible()
  expect(pg.get_by_role("button",name="Compartilhar com todos",exact=True)).to_be_visible()
  pg.get_by_role("button",name="Compartilhar com todos",exact=True).click()
  expect(pg.locator(".fig-share-list input[type=checkbox]:checked")).not_to_have_count(0)
  pg.get_by_role("button",name="Desmarcar todos",exact=True).click()
  pg.get_by_role("searchbox",name="Buscar usuário para compartilhar").fill("Fig B")
  pg.locator(".fig-share-person input[type=checkbox]").check()
  pg.locator(".fig-share-consent input").check()
  pg.get_by_role("button",name="Salvar compartilhamento",exact=True).click()
  expect(pg.locator("#fig-exportar")).not_to_be_visible()
  expect(pg.locator(".fig-compartilhada-meta")).to_have_text("Compartilhada com 1 pessoa")
  pg.locator(".fig-item").scroll_into_view_if_needed();pg.screenshot(path=".qa-venv/fig-acoes-galeria-390.png")

  assert not pg.evaluate("sessionStorage.getItem('anotar-figurinha-rascunho-v1')")
  pg.locator("#fig-foto").set_input_files({"name":"foto.jpg","mimeType":"image/jpeg","buffer":foto.getvalue()})
  pg.locator("#fig-consentimento").check();pg.locator("#fig-gerar").click();expect(pg.locator("#fig-salvar")).to_be_visible(timeout=45000)
  pg.locator("#fig-cancelar").click();expect(pg.locator("#fig-resultado")).not_to_be_visible();expect(pg.locator("#fig-resultado-progresso")).not_to_be_visible()
  expect(pg.locator(".fig-item")).to_have_count(1)
  assert not pg.evaluate("sessionStorage.getItem('anotar-figurinha-rascunho-v1')")
  assert not errs,errs
  c.close()
  c,pg,errs=abrir("Publicador Fig B",320);ir(pg,"figurinhas");expect(pg.locator("#fig-form")).to_be_visible()
  expect(pg.locator("[data-fig-aba=compartilhadas]")).to_be_visible()
  expect(pg.locator(".fig-item")).to_have_count(0)
  pg.locator("[data-fig-aba=compartilhadas]").click()
  expect(pg.locator(".fig-item")).to_have_count(1)
  expect(pg.locator(".fig-item p")).to_contain_text("Compartilhada por Publicador Fig A")
  expect(pg.get_by_role("button",name="Enviar pelo WhatsApp")).to_be_visible()
  assert pg.get_by_role("button",name="Excluir figurinha").count()==0 and pg.get_by_role("button",name="Compartilhar figurinha").count()==0
  assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
  pg.locator("[data-fig-aba=minhas]").click()
  expect(pg.locator(".fig-item")).to_have_count(0)
  assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
  c.close()
  for w in (320,390,430):
   c,pg,errs=abrir("Master Fig UI",w);ir(pg,"admin");expect(pg.locator("#fig-admin")).to_be_visible()
   pg.locator("#fig-admin summary").click()
   expect(pg.locator("#fig-admin-usuario")).to_have_value("25")
   assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
   pg.locator("#fig-admin-gasto").fill("10.00")
   pg.locator("#fig-admin-total").fill("1500")
   pg.locator("#fig-admin-salvar").click();expect(pg.locator("#fig-admin-status")).to_contain_text("Configura")
   expect(pg.locator("#fig-admin-gasto")).to_have_value("10.00")
   assert pg.locator("#fig-admin-chave").input_value()==""
   assert not errs,errs
   c.close()
  c,pg,errs=abrir("Master Fig UI",390);ir(pg,"admin");expect(pg.locator("#fig-admin")).to_be_visible()
  ir(pg,"figurinhas")
  expect(pg.locator("#fig-escopo")).to_have_value("todas")
  expect(pg.locator(".fig-galeria-head h3")).to_have_text("Todas as figurinhas")
  expect(pg.locator("#fig-usuario")).to_have_value("")
  expect(pg.locator(".fig-item")).to_have_count(1)
  assert "Publicador Fig A" in pg.locator(".fig-item").inner_text()
  expect(pg.locator("#fig-galeria-total")).to_have_text("Total: 1 figurinha")
  expect(pg.locator("#fig-galeria-filtro")).to_be_visible()
  pg.locator("#fig-usuario").select_option(label="Publicador Fig A (1)")
  expect(pg.locator("#fig-galeria-total")).to_have_text("Total: 1 figurinha de 1")
  expect(pg.locator(".fig-item")).to_have_count(1)
  assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
  pg.get_by_role("button",name="Transferir figurinha").click();expect(pg.locator("#fig-exportar")).to_be_visible()
  expect(pg.locator("#fig-transferir-destino")).to_be_visible()
  pg.get_by_role("searchbox",name="Buscar destinatário").fill("Fig B")
  pg.locator("#fig-transferir-destino").select_option(label="Publicador Fig B")
  pg.locator("#fig-exportar input[type=checkbox]").check()
  pg.get_by_role("button",name="Transferir",exact=True).click()
  expect(pg.locator("#fig-exportar")).not_to_be_visible()
  expect(pg.locator(".fig-item")).to_have_count(0)
  expect(pg.locator("#fig-galeria-total")).to_have_text("Total: 0 figurinhas de 1")
  expect(pg.locator("#fig-galeria-status")).to_contain_text("transferida")
  pg.locator("#fig-usuario").select_option(label="Publicador Fig B (1)")
  expect(pg.locator(".fig-item")).to_contain_text("Publicador Fig B")
  expect(pg.locator("#fig-galeria-total")).to_have_text("Total: 1 figurinha de 1")
  pg.locator("#fig-usuario").select_option("")
  expect(pg.locator("#fig-galeria-total")).to_have_text("Total: 1 figurinha")
  pg.locator("[data-fig-aba=minhas]").click()
  expect(pg.locator("#fig-galeria-filtro")).not_to_be_visible()
  expect(pg.locator("#fig-galeria-total")).to_have_text("Total: 0 figurinhas")
  ir(pg,"admin");ir(pg,"figurinhas")
  expect(pg.locator("#fig-escopo")).to_have_value("todas")
  expect(pg.locator("#fig-usuario")).to_have_value("")
  expect(pg.locator("#fig-galeria-total")).to_have_text("Total: 1 figurinha")
  assert not errs,errs
  c.close()
  bc,bp,be=abrir("Publicador Fig B",320);ir(bp,"figurinhas");expect(bp.locator(".fig-item")).to_have_count(1)
  expect(bp.locator("#fig-galeria-total")).to_have_text("Total: 1 figurinha")
  expect(bp.locator("#fig-galeria-filtro")).not_to_be_visible()
  assert bp.get_by_role("button",name="Transferir figurinha").count()==0
  bp.locator("[data-fig-aba=compartilhadas]").click()
  expect(bp.locator("#fig-galeria-total")).to_have_text("Total: 0 figurinhas")
  bp.locator("[data-fig-aba=minhas]").click()
  expect(bp.locator(".fig-item")).to_have_count(1)
  assert bp.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
  assert not be,be
  bc.close()
  ac,ap,ae=abrir("Publicador Fig A",390);ir(ap,"figurinhas");expect(ap.locator(".fig-item")).to_have_count(0)
  assert not ae,ae
  ac.close()
  # Master-only pilot must hide menus and reject deep links even for signed-in users.
  c,pg,errs=abrir("Master Fig UI",390);ir(pg,"admin");expect(pg.locator("#fig-admin")).to_be_visible();pg.locator("#fig-admin summary").click()
  pg.locator("#fig-admin-acesso").select_option("master");pg.locator("#fig-admin-salvar").click();expect(pg.locator("#fig-admin-status")).to_contain_text("Configura")
  c.close()
  c,pg,errs=abrir("Publicador Fig B",390);pg.locator("#tab-mais").click();expect(pg.locator('#mais-abas [data-p=figurinhas]')).not_to_be_visible()
  assert c.request.get(base+"/api/figurinhas").status==403
  pg.goto(base+"/#/figurinhas");expect(pg.locator("#figurinhas")).not_to_be_visible()
  c.close();b.close()
finally:server.shutdown()
print("FIGURINHAS_UI_MASTER_PC_MOBILE_GALERIAS_OK",flush=True)
