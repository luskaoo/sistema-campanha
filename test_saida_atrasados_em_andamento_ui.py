"""End-to-end late arrivals after saving, using an already active sortie."""
import os,tempfile
from pathlib import Path
from contextlib import closing
from datetime import datetime,timezone,timedelta
from threading import Thread
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
with tempfile.TemporaryDirectory() as td:
 os.environ["DB_PATH"]=str(Path(td)/"qa.sqlite")
 import app,designacao
 def pessoa(n,t="publicador"):
  u=app.salvar_usuario(n,"","1234",t,1);uid=u["id"]
  with closing(app.db()) as c,c:
   c.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?",(uid,))
   designacao.salvar(c,"saida_classificacao:"+str(uid),{"grupo":"H","faixa":"Adulto"})
  cli=app.app.test_client();assert cli.post("/api/entrar",json={"nome":n,"senha":"1234"}).status_code==200
  return cli,uid
 owner,oid=pessoa("Dirigente QA","dirigente");master,mid=pessoa("Master QA","master")
 ps=[pessoa("Pessoa QA "+n) for n in "ABCD"];ids=[i for _,i in ps]
 with closing(app.db()) as c,c:
  for n in range(100,125):
   c.execute("INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id) VALUES(?,?,?,?,?,'nc',0,6,1,?,1)",(datetime.now(timezone(timedelta(hours=-3))).date().isoformat(),"08:00","QA","Rua Ficticia",str(n),mid))
 def estado(tipo):return owner.get("/api/saidas/"+tipo).json
 def agir(tipo,**j):
  d=estado(tipo);r=owner.post("/api/saidas/"+tipo,json={"id":d["id"],"rev":d["rev"],**j});assert r.status_code==200,r.json;return r.json
 nc="/api/nao-em-casa"
 def salvar_nc():
  d=estado("nc");req={"usuarios":[ids[0]],"limite":2,"territorio":[6],"saida_id":d["id"],"saida_rev":d["rev"],"grupos_novos":[{"ids":ids[:2]}],"modo_nc":"duplas"}
  r=owner.post(nc+"/gerar",json=req);assert r.status_code==200,r.json
  refs={str(l["usuario"]):[{k:h[k] for k in ("local","origem")} for h in l["casas"]] for l in r.json["listas"]}
  r=owner.post(nc+"/gerar",json={**req,"listas":refs});assert r.status_code==201,r.json
  assert owner.post(nc+"/listas/enviar-anotar",json={"listas":r.json["listas"],"confirmar":True}).status_code==200
  return r.json["listas"][0]
 srv=make_server("127.0.0.1",0,app.app,threaded=True);Thread(target=srv.serve_forever,daemon=True).start();url=f"http://127.0.0.1:{srv.server_port}"
 try:
  with sync_playwright() as pw:
   br=pw.chromium.launch(channel="msedge",headless=True)
   for w in (320,390,1024):
    for tipo,pagina in (("nc","nao-em-casa"),("designacao","designacao")):
     agir(tipo,acao="iniciar")
     for uid in ids[:2]:agir(tipo,acao="presenca",usuario=uid,presente=True)
     if tipo=="nc":
      lid=salvar_nc();original=ps[0][0].get(nc+"/minhas").json["listas"][0]
     else:
      agir(tipo,acao="previa",grupos=[{"ids":ids[:2],"quadras":[]}],config={})
      agir(tipo,acao="enviar",usuarios=ids[:2],somente_pares=True);original=ps[0][0].get("/api/saidas/designacao").json["recebida"]
     def marcar_atrasados():
      for cl,_ in ps[2:]:
       d=cl.get("/api/saidas/"+tipo).json
       assert cl.post("/api/saidas/"+tipo,json={"acao":"presenca","presente":True,"id":d["id"],"rev":d["rev"]}).status_code==200
     if w!=390:marcar_atrasados()
     cx=br.new_context(viewport={"width":w,"height":850},service_workers="block")
     assert cx.request.post(url+"/api/entrar",data={"nome":"Dirigente QA","senha":"1234"}).ok
     pg=cx.new_page();pg.set_default_timeout(15000);errs=[];pg.on("pageerror",lambda e:errs.append(str(e)))
     pg.goto(url);pg.locator('#tabs [data-p="'+pagina+'"]').click()
     if tipo=="designacao":
      expect(pg.locator("#des-titulo")).to_have_text("Campo")
      expect(pg.locator('#tabs [data-p="designacao"]')).to_have_text("Campo")
      pg.locator("#des-gerenciar").click()
     etapa=pg.locator(".page:not([hidden]) .saida-quatro-etapas")
     expect(etapa.locator("button")).to_have_count(4)
     expect(etapa.locator("[aria-current=step]")).to_contain_text("Em andamento")
     assert etapa.evaluate("e=>e.scrollWidth<=e.clientWidth+1&&[...e.children].every(b=>b.offsetWidth>=44&&b.offsetHeight>=44)")
     # At mobile width, participants actually arrive while the screen is open.
     if w==390:
      expect(pg.locator(".page:not([hidden]) [data-card-presentes]")).to_contain_text("2 presentes")
      marcar_atrasados()
      expect(pg.locator(".page:not([hidden]) [data-card-presentes]")).to_contain_text("4 presentes",timeout=18000)
     # A single action for both late arrivals, before secondary controls.
     if tipo=="nc":
      b=pg.locator("[data-nc-gerar-atrasados]");expect(b).to_have_text("Gerar listas para 2 presentes")
      if w==390:pg.locator("#nc-app .nc-fluxo").screenshot(path=".qa-venv/v208-nc-andamento.png")
      b.click();expect(pg.get_by_text("Como vamos trabalhar?",exact=True)).to_be_visible()
      expect(etapa.locator("[aria-current=step]")).to_contain_text("Organizar")
      pg.locator("#nc-fluxo-limite").fill("2")
      pg.get_by_role("button",name="Gerar listas",exact=True).click()
      expect(etapa.locator("[aria-current=step]")).to_contain_text("Conferir")
      expect(pg.locator(".nc-previa-pessoa")).to_have_count(1)
      pg.get_by_role("button",name="Salvar listas",exact=True).click()
      expect(etapa.locator("[aria-current=step]")).to_contain_text("Em andamento")
      b=pg.locator("[data-nc-enviar-pendentes]");expect(b).to_have_text("Enviar 1 lista pendente");b.click()
      pg.get_by_role("dialog").get_by_role("button",name="Enviar",exact=True).click()
      expect(b).to_have_count(0)
      novas=ps[2][0].get(nc+"/minhas").json["listas"];assert len(novas)==1 and novas[0]["id"]!=lid
      assert [l["id"] for l in ps[3][0].get(nc+"/minhas").json["listas"]]==[novas[0]["id"]]
      assert ps[0][0].get(nc+"/minhas").json["listas"][0]==original
     else:
      b=pg.locator("#des-sortear-pendentes");expect(b).to_have_text("Designar 2 presentes")
      if w==390:pg.locator("#des-conteudo").screenshot(path=".qa-venv/v208-des-andamento.png")
      b.click();pg.get_by_role("dialog").get_by_role("button",name="Confirmar novos grupos").click()
      b=pg.locator("#des-enviar-pendentes");expect(b).to_be_visible();b.click()
      pg.get_by_role("dialog").get_by_role("button",name="Enviar duplas",exact=True).click()
      expect(b).to_have_count(0)
      assert set(ps[2][0].get("/api/saidas/designacao").json["recebida"]["ids"])==set(ids[2:])
      assert ps[0][0].get("/api/saidas/designacao").json["recebida"]==original
     assert not errs,errs
     cx.close();agir(tipo,acao="encerrar")
   br.close()
 finally:srv.shutdown()
print("ATRASADOS_EM_ANDAMENTO_ENVIO_PRESERVADO_320_390_1024_OK")
