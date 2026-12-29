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
 ps=[pessoa("Pessoa QA "+n) for n in "ABCDEFGH"];ids=[i for _,i in ps]
 with closing(app.db()) as c,c:
  for i in ids[:3]:designacao.salvar(c,"saida_classificacao:"+str(i),{"grupo":"M","faixa":"Adulto"})
 with closing(app.db()) as c,c:
  for n in range(100,125):
   c.execute("INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id) VALUES(?,?,?,?,?,'nc',0,6,1,?,1)",(datetime.now(timezone(timedelta(hours=-3))).date().isoformat(),"08:00","QA","Rua Ficticia",str(n),mid))

 def estado(tipo):return owner.get("/api/saidas/"+tipo).json
 def agir(tipo,**j):
  d=estado(tipo);return owner.post("/api/saidas/"+tipo,json={"id":d["id"],"rev":d["rev"],**j})
 nc="/api/nao-em-casa"
 grupos=[ids[:3],ids[3:5],ids[5:7]]
 def preparar(tipo):
  assert agir(tipo,acao="iniciar").status_code==200
  for uid in ids:assert agir(tipo,acao="presenca",usuario=uid,presente=True).status_code==200
  if tipo=="nc":
   d=estado(tipo);req={"usuarios":[g[0] for g in grupos],"limite":2,"territorio":[6],"saida_id":d["id"],"saida_rev":d["rev"],"grupos_novos":[{"ids":g} for g in grupos],"modo_nc":"duplas"}
   r=owner.post(nc+"/gerar",json=req);assert r.status_code==200,r.json
   refs={str(l["usuario"]):[{k:h[k] for k in ("local","origem")} for h in l["casas"]] for l in r.json["listas"]}
   r=owner.post(nc+"/gerar",json={**req,"listas":refs});assert r.status_code==201,r.json
   assert owner.post(nc+"/listas/enviar-anotar",json={"listas":r.json["listas"],"confirmar":True}).status_code==200
   return r.json["listas"]
  else:
   r=agir(tipo,acao="previa",grupos=[{"ids":g,"quadras":[]} for g in grupos],config={},pendentes_a2=True);assert r.status_code==200,r.json
   r=agir(tipo,acao="enviar",usuarios=ids[:7],somente_pares=True);assert r.status_code==200,r.json
 def snapshot():
  with closing(app.db()) as c:
   return {t:[tuple(x) for x in c.execute("SELECT * FROM "+t+" ORDER BY rowid")] for t in ("nc_casas","nc_retornos","nc_voltas","visitas")}
 srv=make_server("127.0.0.1",0,app.app,threaded=True);Thread(target=srv.serve_forever,daemon=True).start();url=f"http://127.0.0.1:{srv.server_port}"
 try:
  for tipo in ("nc","designacao"):
   listas=preparar(tipo);antes=snapshot()
   dados=dict(acao="trocar_dupla_nc" if tipo=="nc" else "trocar_dupla",participante=ids[0],com=ids[4],grupo_a=grupos[0],grupo_b=grupos[1])
   if tipo=="nc":dados.update(lista_a=listas[0],lista_b=listas[1],confirmar_sincronizado=True)
   else:dados.update(confirmar_edicao=True,confirmar_publicadas=True)
   # Without explicit manual override, incompatible swap remains rejected.
   assert agir(tipo,**dados).status_code>=400
   if "--ui" not in __import__("sys").argv:
    r=agir(tipo,**dados,manual=True);assert r.status_code==200,r.json
   else:
    with sync_playwright() as pw:
     br=pw.chromium.launch(channel="msedge",headless=True)
     cx=br.new_context(viewport={"width":390,"height":850},service_workers="block")
     assert cx.request.post(url+"/api/entrar",data={"nome":"Dirigente QA","senha":"1234"}).ok
     pg=cx.new_page();pg.set_default_timeout(15000);errs=[];pg.on("pageerror",lambda e:errs.append(str(e)))
     pg.goto(url);pg.locator('#tabs [data-p="'+("nao-em-casa" if tipo=="nc" else "designacao")+'"]').click()
     if tipo=="designacao":pg.locator("#des-gerenciar").click()
     etapa=pg.locator(".page:not([hidden]) .saida-quatro-etapas")
     expect(etapa.locator("button")).to_have_count(4)
     expect(etapa.locator("svg")).to_have_count(4)
     for name in ("Presença","Organizar","Conferir","Em andamento"):
      etapa.get_by_role("button",name=name,exact=True).click()
      expect(etapa.locator("[aria-current=step]")).to_have_text(name)
     if tipo=="nc":
      expect(pg.get_by_role("heading",name="Listas ativas")).to_be_visible()
      print("NC_EDITORES",pg.get_by_role("button",name=__import__("re").compile("Editar dupla",__import__("re").I)).count(),flush=True)
      pg.get_by_role("button",name=__import__("re").compile("Editar dupla Pessoa QA A",__import__("re").I)).click()
      alvo=pg.get_by_role("dialog",name="Editar dupla salva")
     else:
      etapa.get_by_role("button",name="Conferir",exact=True).click()
      pg.locator("#des-pares [data-par-editar]").first.click()
      alvo=pg.locator("#des-pares")
     expect(alvo.locator("[data-par-novo] option")).to_have_count(6) # placeholder + all 5 outside trio
     alvo.locator("[data-par-antigo]").select_option(str(ids[0]))
     alvo.locator("[data-par-novo]").select_option(str(ids[4]))
     alvo.get_by_role("button",name="Trocar os dois").click()
     pg.get_by_role("dialog",name="Confirmar troca?").get_by_role("button",name="Trocar",exact=True).click()
     pg.wait_for_timeout(1000)
     assert not errs,errs
     cx.close();br.close()
   d=estado(tipo);gs=d["turno"]["grupos"]
   assert gs[0]["ids"]==[ids[4],ids[1],ids[2]],gs
   assert gs[1]["ids"]==[ids[3],ids[0]],gs
   assert gs[0]["manual"] and gs[1]["manual"]
   assert gs[2]["ids"]==grupos[2]
   assert snapshot()==antes
   # A pending participant can replace an assigned one; the displaced one becomes pending.
   dados.update(participante=ids[4],com=ids[7],grupo_a=gs[0]["ids"],grupo_b=[],manual=True)
   if tipo=="nc":dados["lista_b"]=None
   r=agir(tipo,**dados);assert r.status_code==200,r.json
   assert ids[4] not in [i for gp in estado(tipo)["turno"]["grupos"] for i in gp["ids"]]
   assert snapshot()==antes
   if tipo=="designacao":
    r=agir(tipo,acao="enviar",usuarios=[ids[7],ids[1],ids[2],ids[3],ids[0]],somente_pares=True);assert r.status_code==200,r.json
   assert agir(tipo,acao="encerrar").status_code==200
 finally:srv.shutdown()
print("TROCA_MANUAL_TRIO_DUPLA_PRESENTE_PENDENTE_ABAS_PRESERVADOS_OK")
