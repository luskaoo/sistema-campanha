"""Browser tests for the real design and NC screens; no production data."""
import os,tempfile,threading
from contextlib import closing
from datetime import datetime,timezone,timedelta
from pathlib import Path
from PIL import Image
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
root=Path(tempfile.mkdtemp(prefix="designacao-real-ui-"))
os.environ["DB_PATH"]=str(root/"teste.db")
import app
users={}
for nome,tipo in [("Master Designacao Teste","master"),("Dirigente Designacao Teste","dirigente"),("André Teste","publicador"),("Bruno Teste","publicador"),("Caio Teste","publicador"),("Daniel Teste","publicador")]:
 users[nome]=app.salvar_usuario(nome,"","1234",tipo,1)["id"]
for i in range(18):app.salvar_usuario(f"Z Pessoa {i:02}","", "1234","publicador",1)
p=Path(app.pasta_mapas(1));p.mkdir(parents=True,exist_ok=True)
Image.new("RGB",(100,100),"white").save(p/"1.img",format="PNG")
server=make_server("127.0.0.1",0,app.app,threaded=True)
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_port}"
def login(ctx,nome):
 assert ctx.request.post(base+"/api/entrar",data={"nome":nome,"senha":"1234"}).ok
def acao(ctx,tipo,acao,**dados):
 st=ctx.request.get(base+"/api/saidas/"+tipo).json()
 r=ctx.request.post(base+"/api/saidas/"+tipo,data={"acao":acao,"id":st["id"],"rev":st["rev"],**dados})
 assert r.ok,(acao,r.status,r.text())
 return r.json()
try:
 with sync_playwright() as w:
  b=w.chromium.launch(channel="msedge",headless=True)
  for width in (320,390,1024):
   ctx=b.new_context(viewport={"width":width,"height":844},is_mobile=width<500,has_touch=width<500,service_workers="block")
   login(ctx,"Dirigente Designacao Teste")
   q=ctx.request.get(base+"/api/territorios/1/1/quadras").json()["quantidade"]
   if q is None:assert ctx.request.put(base+"/api/territorios/1/1/quadras",data={"quantidade":1,"anterior":None}).ok
   for n in ("André Teste","Bruno Teste","Caio Teste","Daniel Teste"):
    acao(ctx,"designacao","classificar",usuario=users[n],grupo="H",faixa="Adulto")
   pg=ctx.new_page();errors=[];pg.on("pageerror",lambda e:errors.append(str(e)))
   pg.goto(base);pg.wait_for_selector("#tab-mais",state="visible");pg.locator("#tab-mais").click();pg.locator('#mais-abas [data-p="designacao"]').click()
   expect(pg.locator("#designacao")).to_be_visible()
   expect(pg.locator("#des-iniciar")).to_be_visible()
   pg.locator("#des-iniciar").click()
   expect(pg.locator("#des-limite")).to_be_visible()
   expect(pg.locator("#des-presenca-lista")).to_contain_text("0 presentes")
   pg.locator("[data-pres-toggle]").click()
   # Fix the reported jumping list when selecting people at the end.
   final=pg.locator(".saida-lista-presentes input").last
   final.scroll_into_view_if_needed()
   top=pg.locator(".saida-lista-presentes").evaluate("el=>el.scrollTop")
   assert top>0
   final.check();expect(pg.locator("#des-presenca-lista")).to_contain_text("1 presentes")
   assert abs(pg.locator(".saida-lista-presentes").evaluate("el=>el.scrollTop")-top)<=3
   final.uncheck();expect(pg.locator("#des-presenca-lista")).to_contain_text("0 presentes")
   expect(pg.locator("#des-conteudo")).not_to_contain_text("Presenças alteradas:")
   for i,n in enumerate(("André Teste","Bruno Teste","Caio Teste","Daniel Teste"),1):
    pg.locator(f'[data-pres-id="{users[n]}"]').check()
    expect(pg.locator("#des-presenca-lista")).to_contain_text(f"{i} presentes")
    if i==1:
     pg.locator("#des-sortear").click()
     expect(pg.locator("#des-pares article")).to_have_count(1)
     expect(pg.locator("#des-pares article")).to_contain_text("Individual")
   expect(pg.locator("#des-presenca-lista")).to_contain_text("4 presentes")
   pg.locator("#des-territorio").select_option("1")
   pg.locator("#des-limite").fill("1");pg.locator("#des-limite").dispatch_event("change")
   pg.locator("#des-sortear").click()
   expect(pg.locator("#des-pares article")).to_have_count(2)
   expect(pg.locator("#des-pares")).to_contain_text(" | ")
   for cartao in pg.locator("#des-pares .saida-previa-grupo").all():
    topo=cartao.locator(".saida-previa-topo")
    lapis=topo.locator("[data-par-editar]").bounding_box()
    selo=topo.locator(".nc-contagem-lista").bounding_box()
    area=cartao.bounding_box()
    assert lapis["x"]>=selo["x"]+selo["width"]-1
    assert abs(lapis["y"]+lapis["height"]/2-selo["y"]-selo["height"]/2)<=2
    assert lapis["x"]+lapis["width"]<=area["x"]+area["width"]+1
    expect(cartao.locator(".nc-rodape-lista")).to_have_count(0)

   pg.locator("#des-distribuir").click()
   expect(pg.locator("#des-conteudo")).to_contain_text("Sem quadras: 1")
   zero=pg.locator("#des-conteudo article.nc-card-gestao").filter(has_text="0 quadras")
   zero.locator("summary").click()
   zero.locator("input[data-des-atribuicao]").click()
   pg.get_by_role("button",name="Incluir dupla",exact=True).click()
   expect(pg.locator("#des-conteudo")).to_contain_text("Exceção manual autorizada")
   assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
   pg.locator("#des-enviar").click()
   pg.get_by_role("button",name="Enviar",exact=True).click()
   expect(pg.locator("#des-msg")).to_have_text("Atualizado.")
   ctx2=b.new_context(viewport={"width":width,"height":844},service_workers="block")
   login(ctx2,"André Teste")
   ctx2.route("**/api/territorios",lambda r:r.fulfill(json={"congregacao":1,"numeros":[1,2],"inativos":[],"dinamico":True}))
   geo={"bbox":[0,0,100,100],"ruas":{},"territorios":[{"numero":n,"bbox":[x,10,x+35,75],"rota":[-30,-51],"geometria":{"type":"Polygon","coordinates":[[[x,10],[x+35,10],[x+35,75],[x,75],[x,10]]]}} for n,x in [(1,10),(2,55)]]}
   ctx2.route("**/api/territorios/dinamico",lambda r:r.fulfill(json=geo))
   mine=ctx2.new_page();mine.goto(base+"/#/designacao");expect(mine.locator("#designacao")).to_be_visible()
   expect(mine.locator("#des-conteudo")).to_contain_text("André Teste")
   expect(mine.locator("#des-conteudo")).to_contain_text(" | ")
   expect(mine.locator("#des-gerenciar")).not_to_be_visible()
   assert mine.locator("[data-pres-id]").count()==0
   mine.locator("#tab-mais").click()
   expect(mine.locator('#mais-abas [data-p="territorios"]')).not_to_be_visible()
   mine.locator("#tab-mais").click()
   mine.get_by_role("button",name="Abrir mapa geral").click()
   expect(mine.locator('[data-territorio-geral="1"]')).to_have_attribute("fill","#ff8a00")
   expect(mine.locator('[data-territorio-geral="2"]')).to_have_attribute("fill","#dedfe1")
   expect(mine.locator(".saida-mapa-geral a.nc-rota-gestao")).to_have_attribute("href","https://www.google.com/maps/dir/?api=1&destination=-30%2C-51")
   mine.locator('[data-ampliar-territorio="1"]').click()
   expect(mine.locator(".saida-mapa-geral")).to_contain_text("Quadras designadas: 1")
   expect(mine.locator('.saida-mapa-geral .des-mapa-svg path').first).to_have_attribute("fill","#ff8a00")
   mine.locator(".saida-mapa-geral .modal-fechar-x").click()

   mine.close();ctx2.close()
   # Check NC uses the same top and presence controls; transfer is real and exclusive.
   pg.locator('#tabs [data-p="nao-em-casa"]').click()
   pg.get_by_role("button",name="Gerenciar listas",exact=True).click()
   pg.get_by_role("button",name="Iniciar saída com duplas",exact=True).click()
   expect(pg.locator("#nc-app [data-pres-toggle]")).to_contain_text("0 presentes")
   pg.locator("#nc-app [data-pres-toggle]").click()
   for i,n in enumerate(("André Teste","Bruno Teste"),1):
    pg.locator(f'#nc-app [data-pres-id="{users[n]}"]').check()
    expect(pg.locator("#nc-app [data-pres-toggle]")).to_contain_text(f"{i} presentes")
    if i==1:
     pg.get_by_role("button",name="Sugerir duplas",exact=True).click()
     expect(pg.locator("#nc-app .nc-card-gestao").filter(has_text="Individual")).to_have_count(1)
   expect(pg.locator("#nc-app [data-pres-toggle]")).to_contain_text("2 presentes")
   pg.get_by_role("button",name="Sugerir duplas",exact=True).click()
   expect(pg.locator("#nc-app .nc-card-gestao h4").first).to_contain_text(" | ")
   cartao=pg.locator("#nc-app .saida-previa-grupo").first
   expect(cartao.locator(".saida-previa-topo [data-par-editar]")).to_be_visible()
   expect(cartao.locator(".nc-rodape-lista")).to_have_count(0)
   nc_dupla=pg.locator("#nc-app .nc-card-gestao h4").first.text_content()
   assert {n.strip() for n in nc_dupla.split("|")}=={"André Teste","Bruno Teste"},repr(nc_dupla)
   # A lista real é criada uma vez por dupla e não publicada antes do envio.
   t=datetime.now(timezone(timedelta(hours=-3)))-timedelta(hours=1)
   with closing(app.db()) as db,db:
    db.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
                  VALUES(?,?,?,?,?,'nc',0,1,1,?,1)""",(t.date().isoformat(),t.strftime("%H:%M"),"TESTE","Rua Exemplo",str(width),users["André Teste"]))
   pg.get_by_role("button",name="Gerar prévia",exact=True).click()
   expect(pg.locator("#nc-app")).to_contain_text("Prévia das listas")
   pg.get_by_role("button",name="Salvar listas",exact=True).click()
   expect(pg.locator("#nc-app")).to_contain_text("Listas salvas.")
   assert len([x for x in ctx.request.get(base+"/api/nao-em-casa/gestao").json()["listas"] if x["ativa"]])==1

   st=ctx.request.get(base+"/api/saidas/designacao").json()
   assert users["André Teste"] not in st["turno"]["presentes"]
   assert not errors,errors
   acao(ctx,"nc","encerrar");acao(ctx,"designacao","encerrar")
   ctx.close()
  # A versão atual não deve continuar pedindo atualização após recarregar.
  import re
  v=int(re.search(r'const NOME = "anotar-publico-v(\d+)"',(Path(__file__).parent/"static"/"offline.js").read_text(encoding="utf-8")).group(1))
  ctx=b.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,service_workers="block")
  login(ctx,"Master Designacao Teste")
  anunciado=[v+1]
  ctx.route("**/offline.js?verificar=1",lambda route:route.fulfill(status=200,content_type="application/javascript",body=f'const NOME = "anotar-publico-v{anunciado[0]}";'))
  pg=ctx.new_page();pg.goto(base);expect(pg.locator("#app-atualizacao")).to_be_visible()
  pg.locator("#app-atualizar").click()
  expect(pg.locator("#excluir")).to_be_visible()
  anunciado[0]=v
  pg.get_by_role("button",name="Atualizar",exact=True).last.click()
  expect(pg.locator("#app-atualizacao")).not_to_be_visible()
  pg.reload();expect(pg.locator("#app-atualizacao")).not_to_be_visible()
  assert "?v=" not in pg.url
  ctx.close()
  b.close()
 print("SAIDAS_REAIS_UI: 320/390/1024, rolagem, dupla, exceção manual, login individual, NC e permissões OK")
finally:
 server.shutdown()
