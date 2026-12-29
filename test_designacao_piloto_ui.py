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
with closing(app.db()) as c,c:c.execute("UPDATE usuarios SET vinculo='sarandi'")
p=Path(app.pasta_mapas(1));p.mkdir(parents=True,exist_ok=True)
Image.new("RGB",(100,100),"white").save(p/"1.img",format="PNG")
Image.new("RGB",(100,100),"white").save(p/"2.img",format="PNG")
server=make_server("127.0.0.1",0,app.app,threaded=True)
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{server.server_port}"
def login(ctx,nome):
 assert ctx.request.post(base+"/api/entrar",data={"nome":nome,"senha":"1234"}).ok
def acao(ctx,tipo,acao,**dados):
 st=ctx.request.get(base+"/api/saidas/"+tipo).json()
 r=ctx.request.post(base+"/api/saidas/"+tipo,data={"acao":acao,"id":st["id"],"rev":st["rev"],"confirmar_edicao":True,**dados})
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
   # Simulate one mapped block for the leader, no real addresses.
   geo_lider={"bbox":[0,0,100,100],"ruas":{},"territorios":[{"numero":1,"bbox":[10,10,45,75],"rota":[-30,-51],"geometria":{"type":"Polygon","coordinates":[[[10,10],[45,10],[45,75],[10,75],[10,10]]]}}]}
   ctx.route("**/api/territorios",lambda r:r.fulfill(json={"congregacao":1,"numeros":[1],"inativos":[],"dinamico":True,"quadras":{"1":1}}))
   ctx.route("**/api/territorios/dinamico",lambda r:r.fulfill(json=geo_lider))
   pg=ctx.new_page();errors=[];pg.on("pageerror",lambda e:errors.append(str(e)))
   pg.goto(base);pg.wait_for_selector("#tab-mais",state="visible");pg.locator('#tabs [data-p="designacao"]').click()
   expect(pg.locator("#designacao")).to_be_visible()
   expect(pg.locator("#des-simulacao")).not_to_be_visible()
   assert ctx.request.get(base+"/api/saidas/designacao/simulacao").status==403
   pg.locator("#tab-mais").click();pg.locator('#mais-abas [data-p="usuarios"]').click()
   expect(pg.locator("#usuarios-lista tr").filter(has_text="André Teste").locator(".u-classificacao")).to_have_text("Homem · Adulto")
   expect(pg.locator("#usuarios-lista tr").filter(has_text="Z Pessoa 00").locator(".u-classificacao")).to_have_text("Não classificado")
   if width>=761:
    for desktop in (761,1024):
     pg.set_viewport_size({"width":desktop,"height":844})
     assert pg.locator(".u-barra-busca").evaluate("""el=>{const b=el.querySelector('#u-classificar-lote'),s=el.querySelector('.busca'),f=el.querySelector('#u-abrir-filtros'),r=b.getBoundingClientRect(),a=s.getBoundingClientRect(),g=f.getBoundingClientRect(),w=el.getBoundingClientRect(),range=document.createRange();range.selectNodeContents(b);const t=range.getBoundingClientRect();const cy=z=>(z.top+z.bottom)/2;return Math.abs(cy(r)-cy(a))<=1 && Math.abs(cy(r)-cy(g))<=1 && Math.abs(cy(r)-cy(t))<=2 && Math.abs(r.height-a.height)<=1 && r.right<=w.right+1 && a.right<=g.left+1 && g.right<=r.left+1}""")
    pg.set_viewport_size({"width":width,"height":844})
    pg.locator("#u-classificar-lote").click()
    expect(pg.locator("#u-classificacao-lote")).to_be_visible()
    pg.get_by_label("Grupo de Z Pessoa 00").select_option("H")
    pg.get_by_label("Faixa etária de Z Pessoa 00").select_option("Adulto")
    pg.get_by_label("Grupo de Z Pessoa 01").select_option("M")
    pg.get_by_label("Faixa etária de Z Pessoa 01").select_option("Jovem adulto")
    pg.get_by_role("button",name="Salvar classificações").click()
    expect(pg.locator("#usuarios-lista tr").filter(has_text="Z Pessoa 01").locator(".u-classificacao")).to_have_text("Mulher · Jovem adulto")
   else:
    expect(pg.locator("#u-classificar-lote")).not_to_be_visible()

   pg.locator("#u-abrir-filtros").click()
   pg.locator("#fu-classificacao").select_option("completa")
   pg.locator("#u-ver-filtrados").click()
   expect(pg.locator("#usuarios-lista .u-classificacao:not(.ok)")).to_have_count(0)
   pg.locator("#u-abrir-filtros").click()
   pg.locator("#fu-classificacao").select_option("")
   pg.locator("#u-ver-filtrados").click()
   pg.locator('#tabs [data-p="designacao"]').click()

   expect(pg.locator("#des-iniciar")).to_be_visible()
   expect(pg.locator("#des-minha")).to_be_visible()
   expect(pg.locator("#des-gerenciar")).to_have_attribute("aria-pressed","true")
   pg.locator("#des-minha").click()
   expect(pg.locator("#des-minha")).to_have_attribute("aria-pressed","true")
   pg.locator("#des-gerenciar").click()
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
   final.check();expect(pg.locator("#des-presenca-lista")).to_contain_text("1 presente")
   assert abs(pg.locator(".saida-lista-presentes").evaluate("el=>el.scrollTop")-top)<=3
   final.uncheck();expect(pg.locator("#des-presenca-lista")).to_contain_text("0 presentes")
   expect(pg.locator("#des-conteudo")).not_to_contain_text("Presenças alteradas:")
   for i,n in enumerate(("André Teste","Bruno Teste","Caio Teste","Daniel Teste"),1):
    pg.locator(f'[data-pres-id="{users[n]}"]').check()
    expect(pg.locator("#des-presenca-lista")).to_contain_text(f"{i} presente" if i==1 else f"{i} presentes")
    if i==1:
     pg.locator("#des-sortear").click()
     expect(pg.locator("#des-pares article")).to_have_count(1)
     expect(pg.locator("#des-pares article")).to_contain_text("Individual")
   expect(pg.locator("#des-presenca-lista")).to_contain_text("4 presentes")
   expect(pg.locator("#des-sortear-aviso")).to_contain_text("3 presente(s) sem dupla")
   expect(pg.locator("#des-pendencias")).to_contain_text("Presentes sem dupla (3)")
   pg.locator("#des-enviar").click()
   expect(pg.locator("#excluir")).to_contain_text("Enviar duplas sem quadras?")
   pg.locator("#excluir-x:visible, #excluir-voltar:visible").click()
   assert not ctx.request.get(base+"/api/saidas/designacao").json()["turno"]["recebidas"]
   expect(pg.locator("#excluir")).not_to_be_visible()
   pg.locator("#des-busca-dupla").click()
   pg.locator("#des-busca-dupla").press_sequentially("andre")
   expect(pg.locator("#des-busca-resumo")).to_contain_text("1 grupo(s)")
   pg.locator("#des-busca-dupla").fill("inexistente")
   expect(pg.locator(".des-active-card:visible")).to_have_count(0)
   pg.locator("#des-busca-dupla").fill("")
   pg.locator(f'[data-des-incluir="{users["Bruno Teste"]}"]').click()
   modal=pg.locator("dialog[open].des-pend-modal")
   expect(modal).to_be_visible()
   expect(modal.locator("#des-pend-resultado")).to_contain_text("Bruno Teste")
   assert modal.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
   modal.locator("#des-pend-salvar").click()
   expect(modal).to_have_count(0)
   expect(pg.locator("#des-pendencias")).to_contain_text("Presentes sem dupla (2)")
   expect(pg.locator("#des-pares article")).to_contain_text("Bruno Teste")
   expect(pg.locator("#des-pares article")).to_contain_text("André Teste")
   pg.locator("#des-territorio").click()
   dlg=pg.locator("dialog[open].nc-territorio-modal")
   dlg.locator('[data-des-selecionar="1"]').click()
   dlg.locator('[data-des-selecionar="2"]').click()
   if ctx.request.get(base+"/api/territorios/1/2/quadras").json()["quantidade"] is None:
    dlg.get_by_role("button",name="Editar quantidade de quadras").click()
    dlg.get_by_label("Quantidade de quadras",exact=True).fill("2")
    dlg.get_by_role("button",name="Salvar",exact=True).click()
   expect(dlg.locator('[data-des-selecionar="2"]')).to_have_attribute("aria-pressed","true")
   expect(dlg.locator('[data-des-selecionar="1"]')).to_have_attribute("aria-pressed","true")
   dlg.locator("[data-des-aplicar]").click()
   expect(pg.locator("#des-territorio")).to_have_text("2 territ.")
   # Presence-related refreshes must not discard the unsaved selection.
   pg.locator("#des-atualizar").click()
   expect(pg.locator("#des-territorio")).to_have_text("2 territ.")
   pg.locator('[data-des-foco="1"]').click()
   pg.locator("#des-limite").fill("1");pg.locator("#des-limite").dispatch_event("change")
   pg.locator('[data-des-foco="2"]').click()
   expect(pg.locator("#des-limite")).to_have_value("2")
   with pg.expect_response(lambda r:r.url.endswith("/api/saidas/designacao") and r.request.method=="POST" and r.request.post_data_json.get("acao")=="previa") as resp:
    pg.locator("#des-sortear").click()
    pg.get_by_role("button",name="Gerar novamente",exact=True).click()
   assert resp.value.ok
   expect(pg.locator("#des-pares article")).to_have_count(2)
   # Explicitly send only pairs while no block has been assigned.
   pg.locator("#des-enviar").click()
   expect(pg.locator("#excluir")).to_contain_text("Enviar duplas sem quadras?")
   pg.locator("#excluir-x:visible, #excluir-voltar:visible").click()
   expect(pg.locator("#excluir")).not_to_be_visible()
   assert not ctx.request.get(base+"/api/saidas/designacao").json()["turno"]["recebidas"]
   pg.locator("#des-apenas-pares").click()
   expect(pg.locator("#excluir")).to_contain_text("Designar somente pares?")
   pg.get_by_role("button",name="Enviar duplas",exact=True).click()
   expect(pg.locator("#des-envio-aviso")).to_contain_text("4 de 4 participantes receberam")
   paironly=ctx.request.get(base+"/api/saidas/designacao").json()["turno"]["recebidas"]
   assert len(paironly)==4 and all(not x["quadras"] for x in paironly.values())
   pc=b.new_context(viewport={"width":width,"height":844},service_workers="block");login(pc,"André Teste")
   pm=pc.new_page();pm.goto(base+"/#/designacao")
   expect(pm.locator("#des-conteudo")).to_contain_text("Quadras a definir pelo dirigente.")
   expect(pm.locator("#des-mapa-geral")).to_have_count(0);pc.close()
   expect(pg.locator("#des-modo-edicao")).to_have_text("Alterar designação")
   expect(pg.locator("#des-limite")).to_be_disabled()
   expect(pg.locator("#des-distribuir")).not_to_be_visible()
   pg.locator("#des-modo-edicao").click()
   expect(pg.locator("#des-limite")).to_be_enabled()
   pg.locator("#des-distribuir").click()
   expect(pg.locator("#des-conteudo")).to_contain_text("Sem quadras: 0")
   expect(pg.locator("#des-envio-aviso")).to_contain_text("0 de 4 participantes receberam")
   st=ctx.request.get(base+"/api/saidas/designacao").json()
   assert st["turno"]["config"]=={"1":{"limite":1,"quadras":[1]},"2":{"limite":2,"quadras":[1,2]}},st["turno"]["config"]
   assert all(g["quadras"] for g in st["turno"]["grupos"])
   antes=st["turno"]["grupos"]
   expect(pg.locator("#des-sortear")).not_to_be_visible()
   assert ctx.request.get(base+"/api/saidas/designacao").json()["turno"]["grupos"]==antes
   pg.locator("#des-pares [data-par-editar]").first.click()
   pg.locator("[data-par-antigo]").select_option(str(antes[0]["ids"][1]))
   pg.locator("[data-par-novo]").select_option(str(antes[1]["ids"][0]))
   expect(pg.locator("[data-par-aviso]")).to_contain_text("As duplas ficarão assim:")
   pg.get_by_role("button",name="Trocar os dois",exact=True).click()
   expect(pg.locator("#excluir")).to_be_visible()
   pg.locator("#excluir-x:visible, #excluir-voltar:visible").click()
   assert ctx.request.get(base+"/api/saidas/designacao").json()["turno"]["grupos"]==antes
   pg.get_by_role("button",name="Trocar os dois",exact=True).click()
   with pg.expect_response(lambda r:r.url.endswith("/api/saidas/designacao") and r.request.method=="POST" and r.request.post_data_json.get("acao")=="trocar_dupla") as resp:
    pg.get_by_role("button",name="Trocar",exact=True).click()
   assert resp.value.ok
   depois=resp.value.json()["turno"]["grupos"]
   assert depois==[{**antes[0],"ids":[antes[1]["ids"][0],antes[0]["ids"][1]]},{**antes[1],"ids":[antes[0]["ids"][0],antes[1]["ids"][1]]}]
   expect(pg.locator("[data-par-novo]")).to_have_count(0)
   # Retain the existing single-capacity/manual-exception test below.
   pg.locator('[data-des-retirar="2"]').click()
   expect(pg.locator("#des-territorio")).to_have_text("T1")
   with pg.expect_response(lambda r:r.url.endswith("/api/saidas/designacao") and r.request.method=="POST" and r.request.post_data_json.get("acao")=="previa") as resp:
    pg.locator("#des-distribuir").click()
   assert resp.value.ok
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
   pg.locator("#des-enviar").click()
   expect(pg.locator("#excluir")).to_contain_text("1 dupla(s) ainda não têm quadra")
   pg.locator("#excluir-x:visible, #excluir-voltar:visible").click()
   expect(pg.locator("#excluir")).not_to_be_visible()
   assert not ctx.request.get(base+"/api/saidas/designacao").json()["turno"]["recebidas"]
   active=pg.locator("#des-conteudo .des-active-card").filter(has=pg.locator(".des-atribuicao"))
   expect(active).to_have_count(1)
   expect(active.locator(".nc-contagem-lista")).to_have_text("1 quadra")
   expect(active.locator(".des-atribuicao")).to_contain_text("T01")
   expect(active.locator(".des-atribuicao")).to_contain_text("Q1")
   pin=active.locator(".des-atribuicao a.nc-rota-gestao")
   expect(pin).to_have_attribute("href","https://www.google.com/maps/dir/?api=1&destination=-30%2C-51")
   expect(active.locator(".des-envios button")).to_have_count(2)
   assert active.evaluate("""el=>{const c=el.getBoundingClientRect(), p=el.querySelector('.des-atribuicao span').getBoundingClientRect(), m=el.querySelector('.des-atribuicao a').getBoundingClientRect();return c.height<300 && Math.abs((p.top+p.bottom-m.top-m.bottom)/2)<2 && [...el.querySelectorAll('button,a')].filter(n=>n.getBoundingClientRect().width).every(n=>{const r=n.getBoundingClientRect();return r.left>=c.left-1 && r.right<=c.right+1 && r.height>=43})}"""), active.bounding_box()
   # Long names still fit and buttons remain usable without horizontal scrolling.
   assert active.evaluate("""el=>{const h=el.querySelector('h4'), bs=[...el.querySelectorAll('.des-envios button')], nodes=[h,...bs], old=nodes.map(n=>n.textContent);h.textContent='Lucas Teste de Carvalho Publicador | Fabricio Teste de Carvalho Publicador';bs[0].textContent='Enviar a Lucas Teste de Carvalho Publicador';bs[1].textContent='Enviar a Fabricio Teste de Carvalho Publicador';const c=el.getBoundingClientRect();const ok=c.height<335 && nodes.every(n=>{const r=n.getBoundingClientRect();return r.right<=c.right+1 && n.scrollWidth<=n.clientWidth+1});nodes.forEach((n,i)=>n.textContent=old[i]);return ok}""")
   zero=pg.locator("#des-conteudo article.nc-card-gestao").filter(has_text="0 quadras")
   pg.locator("[data-des-sem]").click()
   expect(pg.locator('[data-des-mapa="1"]')).not_to_be_visible()
   zero.locator("summary").click()
   zero.locator("input[data-des-atribuicao]").click()
   pg.get_by_role("button",name="Incluir dupla",exact=True).click()
   expect(pg.locator("#des-conteudo")).to_contain_text("Exceção manual autorizada")
   # Guest link and QR do not require sign-in; exact pair, map and no other names.
   card=pg.locator("#des-conteudo .des-active-card").first
   names=card.locator("h4").text_content()
   card.locator("[data-des-link]").click()
   expect(pg.locator("dialog[open] input[readonly]")).to_be_visible()
   link=pg.locator("dialog[open] input[readonly]").input_value()
   pg.locator("dialog[open] .modal-fechar-x").click()
   card.locator("[data-des-qr]").click()
   expect(pg.locator("dialog[open] img.nc-qr")).to_be_visible()
   assert pg.locator("dialog[open] input[readonly]").input_value()==link
   pg.locator("dialog[open] .modal-fechar-x").click()
   guestctx=b.new_context(viewport={"width":width,"height":844},service_workers="block")
   guest=guestctx.new_page();guest.goto(link)
   expect(guest.locator("#des-publico")).to_contain_text(names)
   expect(guest.locator("#des-publico")).to_contain_text("Quadra 1")
   expect(guest.locator('#des-publico img[data-mapa-publico]')).to_have_attribute("src",__import__("re").compile("^blob:"))
   assert guest.evaluate("document.documentElement.scrollWidth<=innerWidth+1")

   assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
   pg.locator("#des-enviar").click()
   pg.get_by_role("button",name="Enviar",exact=True).click()
   expect(pg.locator("#des-msg")).to_have_text("Atualizado.")
   expect(pg.locator("#des-envio-aviso")).to_contain_text("4 de 4 participantes receberam")
   # Tapping the actual map shows both assigned groups and their dispatch status.
   pg.locator('[data-des-mapa="1"] path[data-des-capacidade="1:1"]').click()
   modal=pg.locator("dialog[open].des-capacidade-modal")
   expect(modal.locator(".des-cap-grupo")).to_have_count(2)
   expect(modal.locator(".des-cap-enviada")).to_have_count(2)
   expect(modal.locator("#des-capacidade-valor")).to_have_count(0)
   expect(pg.locator("#des-modo-edicao")).to_have_text("Alterar designação")
   for n in ("André Teste","Bruno Teste","Caio Teste","Daniel Teste"):
    expect(modal.locator(".des-cap-lista")).to_contain_text(n)
   assert modal.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
   modal.get_by_role("button",name="Fechar",exact=True).click()
   expect(modal).to_have_count(0)
   antes_edicao=ctx.request.get(base+"/api/saidas/designacao").json()
   pg.locator("#des-modo-edicao").click()
   pg.locator('[data-des-mapa="1"] path[data-des-capacidade="1:1"]').click()
   expect(pg.locator("#des-capacidade-valor")).to_be_visible()
   pg.locator("dialog[open] .modal-fechar-x").click()
   pg.locator("#des-modo-edicao").click()
   expect(pg.locator("#des-modo-edicao")).to_have_text("Alterar designação")
   assert ctx.request.get(base+"/api/saidas/designacao").json()==antes_edicao
   atrasados=[p["id"] for p in antes_edicao["pessoas"] if p["nome"] in ("Z Pessoa 02","Z Pessoa 03")]
   for uid in atrasados:
    acao(ctx,"designacao","classificar",usuario=uid,grupo="H",faixa="Adulto")
    acao(ctx,"designacao","presenca",usuario=uid,presente=True)
   pg.locator("#des-atualizar").click()
   expect(pg.locator("#des-pendencias")).to_contain_text("Presentes sem dupla (2)")
   expect(pg.locator("#des-sortear")).not_to_be_visible()
   pg.locator("#des-sortear-pendentes").click()
   modal=pg.locator("dialog[open].des-pend-modal")
   expect(modal.locator(".des-pend-grupo")).to_have_count(1)
   expect(modal.locator(".des-pend-grupo")).to_contain_text("Z Pessoa 02")
   expect(modal.locator(".des-pend-grupo")).to_contain_text("Z Pessoa 03")
   modal.locator(".modal-fechar-x").click()
   assert ctx.request.get(base+"/api/saidas/designacao").json()["turno"]["grupos"]==antes_edicao["turno"]["grupos"]
   pg.locator("#des-sortear-pendentes").click()
   modal.locator("#des-sugerir-pendentes-confirmar").click()
   expect(modal).to_have_count(0)
   nova=ctx.request.get(base+"/api/saidas/designacao").json()["turno"]
   assert nova["grupos"][:-1]==antes_edicao["turno"]["grupos"]
   assert set(nova["grupos"][-1]["ids"])==set(atrasados) and not nova["grupos"][-1]["quadras"]
   assert nova["recebidas"]==antes_edicao["turno"]["recebidas"]
   pg.locator("#des-enviar-pendentes").click()
   pg.get_by_role("button",name="Enviar duplas",exact=True).click()
   expect(pg.locator("#excluir")).not_to_be_visible()
   expect(pg.locator("#des-sortear-pendentes")).to_have_count(0)
   atual=ctx.request.get(base+"/api/saidas/designacao").json()["turno"]
   assert all(atual["recebidas"][k]==r for k,r in antes_edicao["turno"]["recebidas"].items())
   ctx2=b.new_context(viewport={"width":width,"height":844},service_workers="block")
   login(ctx2,"André Teste")
   ctx2.route("**/api/territorios",lambda r:r.fulfill(json={"congregacao":1,"numeros":[1,2],"inativos":[],"dinamico":True}))
   geo={"bbox":[0,0,100,100],"ruas":{},"territorios":[{"numero":n,"bbox":[x,10,x+35,75],"rota":[-30,-51],"geometria":{"type":"Polygon","coordinates":[[[x,10],[x+35,10],[x+35,75],[x,75],[x,10]]]}} for n,x in [(1,10),(2,55)]]}
   ctx2.route("**/api/territorios/dinamico",lambda r:r.fulfill(json=geo))
   mine=ctx2.new_page();mine.goto(base+"/#/designacao");expect(mine.locator("#designacao")).to_be_visible()
   expect(mine.locator("#des-conteudo")).to_contain_text("André Teste")
   expect(mine.locator("#des-conteudo")).to_contain_text(" | ")
   own=ctx2.request.get(base+"/api/saidas/designacao").json()["recebida"]
   expect(mine.locator(".des-companhias")).to_contain_text("Na mesma quadra")
   expect(mine.locator(".des-companhias")).to_contain_text(" | ".join(own["companhias_quadra"][0]["nomes"]))
   assert len(own["companhias_quadra"])==1 and own["companhias_quadra"][0]["quadras"]==["1:1"]

   expect(mine.locator("#des-gerenciar")).not_to_be_visible()
   expect(mine.locator("#des-minha")).not_to_be_visible()
   expect(mine.locator(".des-tabs")).not_to_be_visible()
   expect(mine.locator("#des-msg")).not_to_be_visible()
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
   expect(mine.locator('.saida-mapa-geral .des-mapa-svg .des-quadra-area').first).to_have_attribute("fill","#ff8a00")
   mine.locator(".saida-mapa-geral .modal-fechar-x").click()

   mine.locator("#des-presenca").click()
   expect(mine.locator("dialog[open] textarea")).to_be_visible()
   mine.locator("dialog[open] .modal-fechar-x").click()
   expect(mine.locator("#des-presenca")).to_contain_text("Retirar")
   mine.locator("#des-presenca").click()
   mine.locator("dialog[open] textarea").fill("Rua ficticia, numero 100")
   mine.get_by_role("button",name="Confirmar retirada").click()
   expect(mine.locator("#des-conteudo")).to_contain_text("Rua ficticia, numero 100")
   expect(mine.locator("#des-presenca")).to_have_text("Marcar presença")
   mine.locator("#des-presenca").click()
   expect(mine.locator("#des-conteudo")).to_contain_text("Aguardando")
   expect(mine.locator("#des-presenca")).to_contain_text("Retirar")
   # Revoke the linked pair explicitly (whether Andre was in it or not).
   if "André Teste" not in names:
    st=ctx.request.get(base+"/api/saidas/designacao").json()
    ids=next(g["ids"] for g in st["turno"]["grupos"] if " | ".join(next(p["nome"] for p in st["pessoas"] if p["id"]==u) for u in g["ids"])==names)
    acao(ctx,"designacao","encerrar_grupo",usuarios=ids)
   guest.reload();expect(guest.locator("#des-publico")).to_contain_text("link venceu")
   guestctx.close()
   mine.close();ctx2.close()

   # Check NC uses the same top and presence controls; transfer is real and exclusive.
   (pg.locator('#tabs [data-p="nao-em-casa"]').click() if pg.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (pg.locator("#tab-mais").click(),pg.locator('#mais-abas [data-p="nao-em-casa"]').click()))
   pg.get_by_role("button",name="Gerenciar listas",exact=True).click()
   pg.get_by_role("button",name="Iniciar saída com duplas",exact=True).click()
   expect(pg.locator("#nc-app [data-pres-toggle]")).to_contain_text("0 presentes")
   pg.locator("#nc-app [data-pres-toggle]").click()
   for i,n in enumerate(("André Teste","Bruno Teste"),1):
    pg.locator(f'#nc-app [data-pres-id="{users[n]}"]').check()
    # A currently dispatched participant needs to confirm the handoff.
    st=ctx.request.get(base+"/api/saidas/designacao").json()
    if users[n] in st.get("em_trabalho_ids",[]):
     expect(pg.locator("dialog[open] textarea")).to_be_visible()
     pg.locator("dialog[open] textarea").fill("Transferencia para NC")
     pg.get_by_role("button",name="Confirmar retirada").click()
    expect(pg.locator("#nc-app [data-pres-toggle]")).to_contain_text(f"{i} presente" if i==1 else f"{i} presentes")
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

   # If a partner leaves while the other has an online-only result open,
   # the form retains its data and does not report a successful submission.
   al=[x for x in ctx.request.get(base+"/api/nao-em-casa/gestao").json()["listas"] if x["ativa"]][0]
   assert ctx.request.post(base+"/api/nao-em-casa/listas/"+str(al["id"]),data={"acao":"anotar"}).ok
   pubctx=b.new_context(viewport={"width":width,"height":844},service_workers="block")
   login(pubctx,"Bruno Teste")
   pp=pubctx.new_page();pp.goto(base);(pp.locator('#tabs [data-p="nao-em-casa"]').click() if pp.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (pp.locator("#tab-mais").click(),pp.locator('#mais-abas [data-p="nao-em-casa"]').click()))
   expect(pp.locator("#nao-em-casa")).to_be_visible()
   pp.locator(".nc-outro").first.click()
   pp.locator("dialog[open] [data-res='re']").click()
   pp.locator("dialog[open] textarea").fill("Observacao ficticia em andamento")
   acao(ctx,"nc","presenca",usuario=users["André Teste"],presente=False,confirmar_saida=True,observacao="Parede numero 30")
   pp.get_by_role("button",name="Confirmar",exact=True).click()
   expect(pp.locator("dialog[open] .nc-status")).to_contain_text("Os dados continuam neste formulário")
   expect(pp.locator("dialog[open] textarea")).to_have_value("Observacao ficticia em andamento")
   pubctx.close()
   st=ctx.request.get(base+"/api/saidas/designacao").json()
   assert users["André Teste"] not in st["turno"]["presentes"]
   assert not errors,errors
   acao(ctx,"nc","encerrar");acao(ctx,"designacao","encerrar")
   ctx.close()
  # Ambiente Master: actual registered map metadata but no mutation RPC.
  Image.new("RGB",(100,100),"white").save(p/"3.img",format="PNG")
  ctx=b.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,service_workers="block")
  login(ctx,"Master Designacao Teste")
  antes=ctx.request.get(base+"/api/saidas/designacao").json()
  sim=ctx.request.get(base+"/api/saidas/designacao/simulacao").json()
  assert all(p["id"]<0 for p in sim["pessoas"]) and any(p["nome"]=="André Teste" for p in sim["pessoas"])
  assert ctx.request.get(base+"/api/territorios/1/3/quadras").json()["quantidade"] is None
  writes=[]
  def protect(route):
   if route.request.method!="GET":
    writes.append((route.request.method,route.request.url));route.abort()
   else:route.continue_()
  ctx.route("**/api/saidas/**",protect);ctx.route("**/api/territorios/**",protect)
  pg=ctx.new_page();pg.goto(base+"/#/designacao")
  expect(pg.locator("#des-testar")).to_be_visible()
  pg.locator("#des-testar").click()
  expect(pg.locator("#des-simulacao")).to_contain_text("SIMULAÇÃO")
  n=sum(p["grupo"] in ("H","M") and p["faixa"] in ("Adulto","Jovem adulto","Adolescente","Criança") for p in sim["pessoas"])
  expect(pg.locator("#des-presenca-lista")).to_contain_text(f"{min(n,34)} presentes")
  pg.locator("#des-presenca-lista [data-pres-toggle]").click()
  expect(pg.locator("#des-presenca-lista")).to_contain_text("André Teste")
  assert "Participante teste" not in pg.locator("#des-presenca-lista").text_content()
  pg.locator("#des-presenca-lista [data-pres-toggle]").click()
  pg.locator("#des-sortear").click()
  expect(pg.locator("#des-pares article").first).to_be_visible()
  pg.locator("#des-apenas-pares").click()
  pg.get_by_role("button",name="Enviar duplas",exact=True).click()
  expect(pg.locator("#des-msg")).to_contain_text("Nada foi enviado")
  pg.locator("#des-minha").click()
  pg.locator("#des-sim-usuario").select_option(label="André Teste")
  expect(pg.locator("#des-conteudo")).to_contain_text("André Teste")
  expect(pg.locator("#des-conteudo")).to_contain_text("Quadras a definir")
  pg.locator("#des-gerenciar").click()
  expect(pg.locator("#des-modo-edicao")).to_have_text("Alterar designação")
  pg.locator("#des-modo-edicao").click()
  pg.locator("#des-pares-territorio").click()
  dlg=pg.locator("dialog[open].nc-territorio-modal")
  dlg.locator('[data-des-selecionar="1"]').click()
  dlg.locator('[data-des-selecionar="3"]').click()
  dlg.get_by_label("Quantidade de quadras",exact=True).fill("4")
  dlg.get_by_role("button",name="Aplicar no teste",exact=True).click()
  dlg.locator("[data-des-aplicar]").click()
  expect(pg.locator("#des-territorio")).to_have_text("2 territ.")
  pg.locator("#des-distribuir").click()
  expect(pg.locator(".des-active-card .des-atribuicao").first).to_be_visible()
  expect(pg.locator("[data-des-link]").first).to_be_disabled()
  pg.locator("#des-pares-territorio").click()
  pg.locator("#excluir-ok").click()
  expect(pg.locator("#des-msg")).to_contain_text("Nada foi enviado")
  assert not writes,writes
  pg.locator("#des-sair-teste").click()
  expect(pg.locator("#des-testar")).to_be_visible()
  assert ctx.request.get(base+"/api/saidas/designacao").json()==antes
  assert ctx.request.get(base+"/api/territorios/1/3/quadras").json()["quantidade"] is None
  # Reload discards any separate fake data.
  pg.reload();expect(pg.locator("#des-testar")).to_be_visible()
  assert not writes,writes
  ctx.close()

  # Regressão: 16 duplas, dois territórios, ambos mapas e capacidade disponível.
  ctx=b.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,service_workers="block")
  login(ctx,"Master Designacao Teste")
  writes=[]
  ps=[{"id":-(i+1),"nome":f"Pessoa Teste {i+1:02}","tipo":"publicador","grupo":"M","faixa":"Adulto","vinculo":"sarandi","entra":True} for i in range(32)]
  def rect(x,y,w,h):return [[[x,y],[x+w,y],[x+w,y+h],[x,y+h],[x,y]]]
  def geo(n,x,contagem):
   return {"numero":n,"bbox":[x,0,x+300,400],"rota":[-30,-51],"geometria":{"type":"MultiPolygon","coordinates":[rect(x+i*300/contagem,10,300/contagem-12,380) for i in range(contagem)]}}
  mapa={"congregacao":1,"bbox":[0,0,650,400],"territorios":[geo(9,0,3),geo(13,350,8)],"ruas":{"Rua Teste Norte":[[30,400,280,400],[380,400,630,400]],"Rua Teste Sul":[[30,0,280,0],[380,0,630,0]],"Rua Teste Vertical":[[94,25,94,375],[381,25,381,375]]}}
  ctx.route("**/api/saidas/**",protect);ctx.route("**/api/territorios/**",protect)
  ctx.route("**/api/saidas/designacao/simulacao",lambda r:r.fulfill(json={"congregacao":1,"territorios":{"9":3,"13":8},"pessoas":ps}))
  ctx.route("**/api/territorios",lambda r:r.fulfill(json={"congregacao":1,"numeros":[9,13],"inativos":[],"dinamico":True,"quadras":{"9":3,"13":8}}))
  ctx.route("**/api/territorios/dinamico",lambda r:r.fulfill(json=mapa))
  pg=ctx.new_page();pg.goto(base+"/#/designacao");pg.locator("#des-testar").click()
  expect(pg.locator("#des-presenca-lista")).to_contain_text("32 presentes")
  pg.locator("#des-sortear").click();expect(pg.locator("#des-pares article")).to_have_count(16)
  h1=pg.locator("#des-pares h4").nth(0).inner_text().split(" | ")
  h2=pg.locator("#des-pares h4").nth(1).inner_text().split(" | ")
  pg.locator("#des-pares [data-par-editar]").first.click()
  pg.get_by_label("Manter na dupla").select_option(label=h1[0])
  pg.get_by_label("Quem entra nesta dupla?").select_option(label=h2[0]+" · Dupla 2")
  expect(pg.locator("[data-par-aviso]")).to_contain_text(h1[0]+" | "+h2[0])
  pg.get_by_role("button",name="Trocar os dois",exact=True).click()
  expect(pg.locator("#excluir")).to_contain_text(h1[0]+" | "+h2[0])
  pg.get_by_role("button",name="Trocar",exact=True).click()
  expect(pg.locator("#des-pares h4").nth(0)).to_have_text(h1[0]+" | "+h2[0])
  expect(pg.locator("#des-pares h4").nth(1)).to_have_text(h1[1]+" | "+h2[1])
  pg.locator("#des-territorio").click()
  dlg=pg.locator("dialog[open].nc-territorio-modal")
  dlg.locator('[data-des-selecionar="9"]').click();dlg.locator("[data-des-aplicar]").click()
  expect(pg.locator('[data-des-mapa="9"] .des-quadra-area')).to_have_count(3)
  expect(pg.locator('[data-des-mapa="9"] .des-rua-nome').first).to_be_visible()
  expect(pg.locator('[data-des-grupo-territorio="sem"] .des-active-card')).to_have_count(16)
  rotulo=pg.locator('[data-des-mapa="9"] .des-rua-nome').filter(has_text="Rua Teste Vertical")
  expect(rotulo).to_have_count(1)
  assert abs(abs(float(rotulo.get_attribute("transform").split("(")[1].split(" ")[0]))-90)<.01
  horizontal=pg.locator('[data-des-mapa="9"] .des-rua-nome').filter(has_text="Rua Teste Norte")
  expect(horizontal).to_have_count(1)
  assert abs(float(horizontal.get_attribute("transform").split("(")[1].split(" ")[0]))<.01

  # Compact modal: two-digit field, tight checkbox/text alignment, no horizontal scrolling.
  for width in (320,390,1024):
   pg.set_viewport_size({"width":width,"height":844})
   pg.locator('[data-des-mapa="9"] button[data-des-capacidade="9:1"]').click()
   modal=pg.locator(".des-capacidade-modal")
   expect(modal).to_be_visible()
   assert modal.evaluate("""el=>{const f=el.querySelector('#des-capacidade-valor').getBoundingClientRect(), t=el.querySelector('.des-cap-numero span').getBoundingClientRect(), c=el.querySelector('#des-capacidade-usar').getBoundingClientRect(), l=el.querySelector('.des-cap-usar span').getBoundingClientRect(), m=el.getBoundingClientRect(), cy=r=>(r.top+r.bottom)/2;return f.width>=60&&f.width<=80&&f.height>=44&&Math.abs(cy(f)-cy(t))<3&&c.width>=20&&c.width<=26&&Math.abs(cy(c)-cy(l))<3&&l.left-c.right>=4&&l.left-c.right<=14&&m.width<=350&&m.height<330&&el.scrollWidth<=el.clientWidth+1&&el.querySelector('#des-capacidade-aviso').getBoundingClientRect().height===0}"""), modal.bounding_box()
   # Invalid value remains in the modal; reset is available without committing.
   pg.locator("#des-capacidade-valor").fill("21");pg.locator("#des-capacidade-aplicar").click()
   expect(pg.locator("#des-capacidade-aviso")).to_contain_text("0 e 20")
   pg.locator("#des-capacidade-padrao").click();expect(pg.locator("#des-capacidade-valor")).to_have_value("2");expect(pg.locator("#des-capacidade-aviso")).not_to_be_visible()
   if width==320:pg.keyboard.press("Escape")
   else:modal.get_by_role("button",name="Fechar",exact=True).click()
   expect(modal).to_have_count(0)
  pg.set_viewport_size({"width":390,"height":844})
  def limite_individual(q,valor,mapa=False):
   alvo=pg.locator(f'[data-des-mapa="9"] path[data-des-capacidade="9:{q}"]' if mapa else f'[data-des-mapa="9"] button[data-des-capacidade="9:{q}"]')
   alvo.click()
   expect(pg.locator("#des-capacidade-valor")).to_be_visible()
   pg.locator("#des-capacidade-valor").fill(str(valor))
   pg.locator("#des-capacidade-aplicar").click()
   expect(pg.locator("#des-capacidade-valor")).not_to_be_visible()
   expect(pg.locator(f'button[data-des-capacidade="9:{q}"]')).to_contain_text(f"{valor} dupla")
  # Editing an excluded block does not silently reactivate it.
  pg.locator('[data-des-mapa="9"] input[data-des-quadra="3"]').uncheck()
  expect(pg.locator("#des-vagas-resumo")).to_contain_text("Vagas: 4")
  pg.locator('button[data-des-capacidade="9:3"]').click()
  expect(pg.locator("#des-capacidade-usar")).not_to_be_checked()
  pg.locator("#des-capacidade-valor").fill("4")
  pg.locator("#des-capacidade-aplicar").click()
  expect(pg.locator("#des-vagas-resumo")).to_contain_text("Vagas: 4")
  expect(pg.locator('[data-des-mapa="9"] input[data-des-quadra="3"]')).not_to_be_checked()
  pg.locator('button[data-des-capacidade="9:3"]').click()
  expect(pg.locator("#des-capacidade-usar")).not_to_be_checked()
  pg.locator("#des-capacidade-usar").check()
  pg.locator("#des-capacidade-aplicar").click()
  expect(pg.locator("#des-vagas-resumo")).to_contain_text("Vagas: 8")
  # Zero is a valid capacity; it excludes the block from allocation.
  pg.locator('button[data-des-capacidade="9:3"]').click()
  pg.locator("#des-capacidade-valor").fill("0")
  expect(pg.locator("#des-capacidade-usar")).not_to_be_checked()
  pg.locator("#des-capacidade-aplicar").click()
  expect(pg.locator("#des-vagas-resumo")).to_contain_text("Vagas: 4")
  expect(pg.locator('button[data-des-capacidade="9:3"]')).to_contain_text("0 duplas")
  pg.locator("#des-distribuir").click()
  expect(pg.locator("#des-vagas-resumo")).to_contain_text("Sem quadras: 12")
  assert pg.locator('[data-des-grupo-territorio="9"] .des-atribuicao').filter(has_text="Q3").count()==0
  pg.locator('[data-des-mapa="9"] input[data-des-quadra="3"]').check()
  expect(pg.locator('button[data-des-capacidade="9:3"]')).to_contain_text("2 duplas")
  expect(pg.locator("#des-vagas-resumo")).to_contain_text("Vagas: 6")
  limite_individual(1,4,True);limite_individual(2,3);limite_individual(3,2)
  # An edited default immediately resets individual limits, displays new values and keeps the preview button alive.
  pg.evaluate("window.__previewBtn=document.querySelector('#des-distribuir')")
  pg.locator("#des-limite").fill("5")
  expect(pg.locator("#des-vagas-resumo")).to_contain_text("Vagas: 15")
  for q in (1,2,3):
   expect(pg.locator(f'button[data-des-capacidade="9:{q}"]')).to_contain_text("5 duplas")
   expect(pg.locator(f'[data-des-limite-rotulo="9:{q}"]')).to_contain_text("/5 duplas")
  assert pg.evaluate("window.__previewBtn===document.querySelector('#des-distribuir')")
  # Restoring the three explicit limits gives the familiar 4/3/2 example.
  limite_individual(1,4,True);limite_individual(2,3);limite_individual(3,2)

  expect(pg.locator("#des-territorios-card")).to_contain_text("Vagas: 9")
  pg.locator("#des-distribuir").click()
  expect(pg.locator("#des-territorios-card")).to_contain_text("Sem quadras: 7")
  for q,cap in ((1,4),(2,3),(3,2)):
   expect(pg.locator('[data-des-grupo-territorio="9"] .des-atribuicao').filter(has_text=f"Q{q}")).to_have_count(cap)
   nomes=pg.locator('[data-des-grupo-territorio="9"] .des-active-card').filter(has=pg.locator(".des-atribuicao").filter(has_text=f"Q{q}")).locator("h4").all_text_contents()
   pg.locator(f'[data-des-mapa="9"] path[data-des-capacidade="9:{q}"]').click()
   modal=pg.locator("dialog[open].des-capacidade-modal")
   expect(modal.locator(".des-cap-grupo")).to_have_count(cap)
   assert sorted(modal.locator(".des-cap-grupo span").all_text_contents())==sorted(nomes)
   expect(modal.locator(".des-cap-enviada")).to_have_count(0)
   modal.get_by_role("button",name="Fechar",exact=True).click()
  preserved=pg.locator('[data-des-grupo-territorio="9"] .des-active-card').filter(has=pg.locator(".des-atribuicao").filter(has_text="Q2")).locator("h4").all_text_contents()
  limite_individual(1,2)
  expect(pg.locator("#des-quadras-aviso")).to_contain_text("Acima do limite: T9 Q1")
  expect(pg.locator("#des-territorios-card")).to_contain_text("Vagas: 7")
  pg.locator("#des-distribuir").click()
  expect(pg.locator("#excluir")).to_contain_text("Redistribuir quadras excedidas?")
  pg.get_by_role("button",name="Gerar nova prévia",exact=True).click()
  expect(pg.locator("#des-territorios-card")).to_contain_text("Sem quadras: 9")
  assert pg.locator('[data-des-grupo-territorio="9"] .des-active-card').filter(has=pg.locator(".des-atribuicao").filter(has_text="Q2")).locator("h4").all_text_contents()==preserved
  limite_individual(1,4)
  pg.locator("#des-territorio").click()
  dlg=pg.locator("dialog[open].nc-territorio-modal")
  dlg.locator('[data-des-selecionar="13"]').click();dlg.locator("[data-des-aplicar]").click()
  expect(pg.locator("[data-des-mapa]")).to_have_count(2)
  expect(pg.locator('[data-des-mapa="13"] .des-quadra-area')).to_have_count(8)
  pg.locator('[data-des-foco="13"]').click();pg.locator("#des-limite").fill("2")
  expect(pg.locator('[data-des-mapa="13"] .des-rua-nome').first).to_be_visible()
  expect(pg.locator("#des-territorios-card")).to_contain_text("Vagas: 25")
  expect(pg.locator("#des-quadras-aviso")).to_contain_text("Há vagas suficientes")
  pg.locator("#des-distribuir").click()
  expect(pg.locator("#des-territorios-card")).to_contain_text("Sem quadras: 0")
  expect(pg.locator("#des-quadras-aviso")).to_contain_text("Todas as duplas têm quadra.")
  assert pg.locator(".des-active-card .des-atribuicao").count()==16
  assert pg.locator(".des-active-card .des-atribuicao").filter(has_text="T09").count()>0
  assert pg.locator(".des-active-card .des-atribuicao").filter(has_text="T13").count()>0

  # Regression: tap Generate while the edited input is still focused, rather than dispatching change manually.
  pg.locator('[data-des-foco="9"]').click()
  pg.locator("#des-limite").fill("6")
  expect(pg.locator("#des-vagas-resumo")).to_contain_text("Vagas: 34")
  pg.locator("#des-distribuir").click()
  expect(pg.locator("#des-quadras-aviso")).to_contain_text("Prévia gerada.")
  expect(pg.locator("#des-territorios-card")).to_contain_text("Sem quadras: 0")
  assert pg.locator('[data-des-mapa="9"] button[data-des-capacidade]').evaluate_all("els=>els.every(e=>e.textContent.includes('6 duplas'))")
  assert pg.locator('[data-des-mapa="13"] button[data-des-capacidade]').evaluate_all("els=>els.every(e=>e.textContent.includes('2 duplas'))")
  pg.locator('[data-des-foco="13"]').click()
  expect(pg.locator('[data-des-mapa="9"]')).not_to_be_visible()
  expect(pg.locator('[data-des-mapa="13"]')).to_be_visible()
  for width in (320,390,1024):
   pg.set_viewport_size({"width":width,"height":844})
   grid=pg.locator('[data-des-mapa="13"] .des-q')
   assert grid.evaluate("""el=>{const a=[...el.children].map(e=>e.getBoundingClientRect()),r=el.getBoundingClientRect();return a.length===8&&Math.abs(a[0].top-a[3].top)<2&&a[4].top>a[0].top&&Math.abs(a[0].left-r.left)<2&&Math.abs(a[3].right-r.right)<2&&a.every(x=>Math.abs(x.width-a[0].width)<2)&&el.scrollWidth<=el.clientWidth+1}""")
  pg.set_viewport_size({"width":390,"height":844})
  # Each territory's map precedes only its own cards, in DOM order.
  sections=pg.locator("[data-des-grupo-territorio]")
  assert sections.evaluate_all("els=>els.map(e=>e.dataset.desGrupoTerritorio)")==["9","13"]
  for n in ("9","13"):
   block=pg.locator(f'[data-des-grupo-territorio="{n}"]')
   assert block.evaluate("(el)=>el.firstElementChild.dataset.desMapa===el.dataset.desGrupoTerritorio")
   assert block.locator(".des-active-card").count()>0
   assert block.locator(".des-active-card").evaluate_all("(els)=>els.every(e=>e.querySelector('.des-atribuicao strong').textContent==='T'+e.parentElement.dataset.desGrupoTerritorio.padStart(2,'0'))")
   assert block.locator(".des-active-card").evaluate_all("(els)=>els.map(e=>Number(e.querySelector('.des-atribuicao span').textContent.match(/Q(\\d+)/)[1])).every((q,i,a)=>i===0||a[i-1]<=q)")
  # A pair with multiple territories is visible beneath both maps. Actions still target one original group.
  pg.locator('[data-des-foco="9"]').click()
  expect(pg.locator('[data-des-mapa="13"]')).not_to_be_visible()
  first=pg.locator('[data-des-grupo-territorio="9"] .des-active-card').first
  idx=first.get_attribute("data-des-grupo");name=first.locator("h4").inner_text()
  free=next(q for q in range(1,9) if pg.locator('[data-des-grupo-territorio="13"] .des-atribuicao').filter(has_text=f"Q{q}").count()<2)
  first.locator("summary").click()
  first.locator(f'[data-des-atribuicao="{idx}|13:{free}"]').check()
  second=pg.locator(f'[data-des-grupo-territorio="13"] [data-des-grupo="{idx}"]')
  expect(second.locator("h4")).to_have_text(name)
  expect(pg.locator(f'[data-des-grupo="{idx}"]')).to_have_count(2)
  pg.locator('[data-des-foco="13"]').click()
  expect(second.locator(".des-multi-territorio")).to_be_visible()
  second.locator("summary").click()
  second.locator(f'[data-des-atribuicao="{idx}|13:{free}"]').click()
  expect(second).to_have_count(0)
  expect(pg.locator(f'[data-des-grupo-territorio="9"] [data-des-grupo="{idx}"] h4')).to_have_text(name)
  assert pg.locator(".des-active-card").count()==16
  # Restart confirmation, cancel and start again without changing attendance.
  pg.locator("#des-reiniciar").click()
  pg.locator("#excluir-x:visible, #excluir-voltar:visible").click()
  expect(pg.locator(".des-active-card")).to_have_count(16)
  pg.locator("#des-reiniciar").click()
  pg.get_by_role("button",name="Reiniciar",exact=True).click()
  expect(pg.locator(".des-active-card")).to_have_count(0)
  expect(pg.locator("#des-presenca-lista")).to_contain_text("32 presentes")
  expect(pg.locator("#des-territorio")).to_have_text("Selecionar")
  expect(pg.locator("#des-limite")).to_have_value("2")
  expect(pg.locator("#des-msg")).to_contain_text("Presenças mantidas")
  pg.locator("#des-sortear").click()
  expect(pg.locator("#des-pares article")).to_have_count(16)

  assert not writes,writes
  assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
  ctx.close()
  print("SIMULACAO 16 DUPLAS, DOIS MAPAS, LIMITES 4/3/2 E REDISTRIBUICAO OK")
  print("SIMULACAO_MASTER_ZERO_GRAVACOES_MAPAS_REAIS_OK")

  # New Master-only progressive workflow. All operations stay in the isolated browser state.
  for width in (320,390,1024):
   cx=b.new_context(viewport={"width":width,"height":844},service_workers="block")
   login(cx,"Master Designacao Teste")
   cx.route("**/api/saidas/designacao/simulacao",lambda r:r.fulfill(json={"congregacao":1,"territorios":{"9":3,"13":8},"pessoas":ps}))
   cx.route("**/api/territorios/dinamico",lambda r:r.fulfill(json=mapa))
   writes_p=[];errors_p=[]
   pp=cx.new_page();pp.on("request",lambda r:writes_p.append(r.url) if r.method!="GET" and "/api/saidas/" in r.url else None);pp.on("pageerror",lambda e:errors_p.append(str(e)))
   pp.goto(base+"/#/designacao-piloto")
   expect(pp.locator("#des-titulo")).to_have_text("Designações (piloto)")
   expect(pp.locator("#des-presenca-lista")).to_be_visible();expect(pp.locator("#des-presenca-lista")).to_contain_text("0 presentes")
   for i in range(1,9):
    pp.locator(f'[data-pres-id="{-i}"]').check();expect(pp.locator("#des-presenca-lista")).to_contain_text(f"{i} presente" if i==1 else f"{i} presentes")
   pp.get_by_role("button",name="Continuar",exact=True).click();expect(pp.locator(".des-piloto-modos")).to_be_visible()
   pp.get_by_role("button",name="Duplas com território",exact=False).click()
   pp.locator("#des-territorio").click();dlg=pp.locator("dialog[open].nc-territorio-modal");dlg.locator('[data-des-selecionar="9"]').click();dlg.locator('[data-des-selecionar="13"]').click();dlg.locator("[data-des-aplicar]").click()
   expect(pp.locator('[data-des-mapa="9"]')).to_be_visible();expect(pp.locator('[data-des-mapa="13"]')).not_to_be_visible()
   pp.locator("#des-limite").fill("3");pp.locator("#des-limite").press("Tab")
   pp.locator('[data-des-capacidade="9:2"]').first.click();pp.locator("#des-capacidade-valor").fill("0");pp.locator("#des-capacidade-aplicar").click()
   pp.get_by_role("button",name="Gerar designação",exact=True).click();expect(pp.locator(".des-piloto-resumo")).to_contain_text("Conferir designação")
   expect(pp.locator(".des-active-card:visible")).to_have_count(4)
   expect(pp.locator(".des-active-card:visible .des-atribuicao").filter(has_text="Q1")).to_have_count(3)
   expect(pp.locator(".des-active-card:visible .des-atribuicao").filter(has_text="Q3")).to_have_count(1)
   expect(pp.locator("#des-pares")).not_to_be_visible()
   pp.get_by_role("button",name="Enviar designações",exact=True).click();pp.get_by_role("button",name="Enviar",exact=True).click()
   expect(pp.locator(".des-piloto-resumo")).to_contain_text("8 designados")
   expect(pp.locator(".des-piloto-resumo")).to_contain_text("Saída em andamento")
   pp.locator("#des-presenca-lista [data-pres-toggle]").click();pp.locator('[data-pres-id="-9"]').check();expect(pp.locator(".des-piloto-alerta")).to_contain_text("1 presentes sem dupla")
   assert not writes_p,writes_p
   assert not errors_p,errors_p
   assert pp.locator(".des-piloto-palco").evaluate("el=>el.scrollWidth<=el.clientWidth+2")
   cx.close()
  print("PILOTO PROGRESSIVO MASTER: 3 LARGURAS, LIMITE E ZERO, ENVIO E ATRASADOS SEM GRAVACAO OK")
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
