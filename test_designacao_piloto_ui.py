import os,tempfile,threading,json
from PIL import Image
from pathlib import Path
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
root=Path(tempfile.mkdtemp(prefix="designacao-piloto-"))
os.environ["DB_PATH"]=str(root/"teste.db")
import app
app.salvar_usuario("Master Designacao Demo","","1234","master",1)
app.salvar_usuario("Publicador Designacao Demo","","1234","publicador",1)
app.salvar_usuario("Dirigente Designacao Demo","","1234","dirigente",1)
app.salvar_usuario("Admin Designacao Demo","","1234","admin",1)
server=make_server("127.0.0.1",0,app.app,threaded=True)
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_port}"
geo={"territorios":[{"numero":1,"bbox":[10,10,90,90],"geometria":{"type":"MultiPolygon","coordinates":[[[[10,10],[40,10],[40,40],[10,40],[10,10]]],[[[50,10],[90,10],[90,40],[50,40],[50,10]]],[[[10,50],[40,50],[40,90],[10,90],[10,50]]],[[[50,50],[90,50],[90,90],[50,90],[50,50]]]]},"rota":[-29.99,-51.10]}],"ruas":{"Demo":[[0,30,100,30],[30,0,30,100]]}}
geo.update(congregacao=1,bbox=[0,0,100,100],conflitos={"type":"GeometryCollection","geometries":[]},contorno_indicativo=geo["territorios"][0]["geometria"])
geo["territorios"][0].update(rotulo=[30,30],revisar=False)
folder=Path(app.pasta_mapas(1));folder.mkdir(parents=True,exist_ok=True)
for n in (1,2,3): Image.new("RGB",(100,100),"white").save(folder/f"{n}.img",format="PNG")
(folder/"3.inativo").touch()
(folder/"rascunho-dinamico.json").write_text(json.dumps({"versao":1,"congregacao":1,"status":"rascunho_nao_homologado","bbox":geo["bbox"],"territorios":geo["territorios"],"conflitos_sem_atribuicao":geo["conflitos"],"contorno_indicativo":geo["contorno_indicativo"]}),encoding="utf-8")
try:
 with sync_playwright() as p:
  b=p.chromium.launch(channel="msedge",headless=True)
  for width in (320,390,1024):
   ctx=b.new_context(viewport={"width":width,"height":844},is_mobile=width<500,has_touch=width<500,service_workers="block")
   assert ctx.request.post(base+"/api/entrar",data={"nome":"Master Designacao Demo","senha":"1234"}).ok

   ctx.route("**/api/territorios/dinamico",lambda route:route.fulfill(json=geo))
   pg=ctx.new_page();errors=[];mut=[];pg.on("pageerror",lambda e:errors.append(str(e)))
   pg.goto(base);pg.wait_for_selector("#tab-mais",state="visible");pg.locator("#tab-mais").click();pg.locator("#mais-abas [data-p=territorios]").click()
   pg.locator('#mapas-lista [data-numero="1"]').click()
   expect(pg.locator("#geo-quadras-config .des-config-editar")).to_be_visible()
   pg.locator("#geo-quadras-config .des-config-editar").click()
   pg.locator("#geo-quadras-config input").fill("4")
   pg.locator("#geo-quadras-config .des-config-salvar").click()
   expect(pg.locator("#geo-quadras-config")).to_contain_text("4 quadras cadastradas")
   assert ctx.request.get(base+"/api/territorios").json()["quadras"]=={"1":4}
   pg.locator("#geo-original").click()
   expect(pg.locator("#mapa-quadras-config")).to_contain_text("4 quadras cadastradas")
   pg.locator("#mapa-dialogo .mapa-barra button").click()
   pg.locator("#tab-mais").click();pg.locator("#mais-abas [data-p=designacao]").click();expect(pg.locator("#designacao")).to_be_visible()
   pg.wait_for_function("document.querySelector('#des-territorio option[value=\"1\"]') !== null")
   pg.on("request",lambda req:mut.append(req.url) if req.method in ("POST","PUT","PATCH","DELETE") else None)
   pg.locator("#des-minha").click()
   expect(pg.locator('#des-pessoa option[value="1"]')).to_contain_text("Master")
   expect(pg.locator('#des-pessoa option[value="4"]')).to_contain_text("Dirigente")
   pg.locator("#des-pessoa").select_option("4")
   pg.locator("#des-ausente").click()
   pg.locator("#des-presenca").click()
   expect(pg.locator("#des-conteudo")).to_contain_text("Aguardando designação")
   pg.locator("#des-pessoa").select_option("9")
   pg.locator("#des-presenca").click()
   expect(pg.locator("#des-conteudo")).to_contain_text("Aguardando designação")
   pg.locator("#des-ausente").click()
   expect(pg.locator("#des-conteudo")).to_contain_text("Nenhuma designação")
   pg.locator("#des-gerenciar").click()
   pg.locator("#des-sortear").click()
   expect(pg.locator("#des-conteudo")).to_contain_text("Trio")
   pg.locator("#des-territorio").select_option("2")
   expect(pg.locator("#des-conteudo")).to_contain_text("Quantidade não cadastrada")
   assert pg.locator("[data-quadra]").count()==0
   pg.locator("#des-territorio").select_option("1")
   expect(pg.locator("#des-conteudo")).to_contain_text("4 quadra(s) cadastrada(s)")
   assert pg.locator("[data-quadra]").count()==4
   assert pg.locator("[data-regiao]").count()==4
   assert pg.locator("#des-quantidade").count()==0
   expect(pg.locator(".des-mapa-svg")).to_be_visible()
   expect(pg.locator(".des-map-head a")).to_have_attribute("href","https://www.google.com/maps/dir/?api=1&destination=-29.99%2C-51.1")
   pg.locator("#des-distribuir").click()
   assert pg.locator("[data-atribuicao]:checked").count()==4
   pg.locator("#des-limite").fill("4");pg.locator("#des-limite").dispatch_event("change")
   assert pg.locator("[data-atribuicao]:checked").count()==4
   pg.locator('[data-envio="2"]').click()
   pg.locator("#des-minha").click()
   pg.locator("#des-pessoa").select_option("2")
   expect(pg.locator("#des-conteudo")).to_contain_text("DESIGNAÇÃO SIMULADA")
   pg.locator("#des-pessoa").select_option("3")
   expect(pg.locator("#des-conteudo")).to_contain_text("Aguardando designação")
   pg.locator("#des-gerenciar").click()
   pg.locator("#des-enviar").click()
   expect(pg.locator("#des-conteudo")).to_contain_text("DESIGNAÇÃO SIMULADA")
   expect(pg.locator(".des-mapa-svg")).to_be_visible()
   assert pg.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
   pg.locator("#des-pessoa").select_option("6")
   expect(pg.locator("#des-conteudo")).to_contain_text("Fernanda Demo")
   dupla=pg.locator("#des-conteudo h3").inner_text()
   parceiro=next(i for i,n in [(5,"Elisa Demo"),(7,"Gabriela Demo"),(8,"Helena Demo"),(10,"Julia Demo")] if n in dupla)
   pg.locator("#des-ausente").click()
   expect(pg.locator("#des-conteudo")).to_contain_text("Presença retirada")
   pg.locator("#des-pessoa").select_option(str(parceiro))
   expect(pg.locator("#des-conteudo")).to_contain_text("Aguardando revisão do dirigente")
   expect(pg.locator(".des-mapa-svg")).not_to_be_visible()
   pg.locator("#des-pessoa").select_option("2")
   expect(pg.locator(".des-mapa-svg")).to_be_visible()
   pg.locator("#des-gerenciar").click()
   expect(pg.locator(".des-banner").last).to_contain_text("Fernanda Demo retirou a presença")
   pg.locator("#des-sortear").click();pg.locator("#des-distribuir").click()
   pg.locator("#des-minha").click();pg.locator("#des-pessoa").select_option(str(parceiro))
   expect(pg.locator("#des-conteudo")).to_contain_text("Aguardando revisão do dirigente")
   pg.locator("#des-gerenciar").click();pg.locator("#des-enviar").click()
   pg.locator("#des-pessoa").select_option(str(parceiro))
   expect(pg.locator(".des-mapa-svg")).to_be_visible()
   pg.locator("#des-gerenciar").click();pg.locator("#des-add").click()
   pg.locator("#des-novo-nome").fill("Pessoa Fictícia")
   pg.locator("#des-grupo").select_option("M");pg.locator("#des-faixa").select_option("Criança")
   pg.locator("#des-add-confirmar").click();expect(pg.locator("#des-conteudo")).to_contain_text("Convite pendente (simulado)")
   pg.locator("#des-reset").click();expect(pg.locator("#des-conteudo")).not_to_contain_text("Pessoa Fictícia")
   pg.reload();pg.wait_for_selector("#tab-mais",state="visible");
   if pg.locator("#designacao").is_hidden(): pg.locator("#tab-mais").click();pg.locator("#mais-abas [data-p=designacao]").click()
   expect(pg.locator("#designacao")).to_be_visible();expect(pg.locator("#des-conteudo")).not_to_contain_text("Pessoa Fictícia")
   assert not mut,mut
   assert not errors,errors
   ctx.close()
  ctx=b.new_context(service_workers="block")
  assert ctx.request.post(base+"/api/entrar",data={"nome":"Publicador Designacao Demo","senha":"1234"}).ok
  pg=ctx.new_page();pg.goto(base+"/#/designacao");pg.wait_for_selector("#registrar",state="visible")
  expect(pg.locator("#designacao")).not_to_be_visible()
  expect(pg.locator('#mais-abas [data-p="designacao"]')).not_to_be_visible()
  for nome in ("Publicador Designacao Demo","Dirigente Designacao Demo","Admin Designacao Demo"):
   c=b.new_context(service_workers="block");assert c.request.post(base+"/api/entrar",data={"nome":nome,"senha":"1234"}).ok
   assert c.request.get(base+"/api/territorios/1/1/quadras").status==403
   assert c.request.put(base+"/api/territorios/1/1/quadras",data={"quantidade":5,"anterior":4}).status==403
   assert "quadras" not in c.request.get(base+"/api/territorios").json()
   c.close()
  master=b.new_context();assert master.request.post(base+"/api/entrar",data={"nome":"Master Designacao Demo","senha":"1234"}).ok
  assert master.request.get(base+"/api/territorios/2/1/quadras").status==404
  assert master.request.put(base+"/api/territorios/1/1/quadras",data={"quantidade":True,"anterior":4}).status==400
  assert master.request.put(base+"/api/territorios/1/1/quadras",data={"quantidade":5,"anterior":None}).status==409
  assert master.request.get(base+"/api/territorios/1/1/quadras").json()["quantidade"]==4
  b.close()
 with app.closing(app.db()) as c:
  assert c.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]==4
 print("Designação: interface 320/390/1024, rota, prévia, inclusão fictícia, reset, bloqueio não Master e nenhuma escrita de designação aprovados.")
finally:
 server.shutdown()
