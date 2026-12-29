"""Owner-only management and atomic participant swaps on saved NC lists."""
import os,time
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timedelta,timezone
from contextlib import closing
with TemporaryDirectory(prefix="anotar-troca-salva-") as tmp:
 os.environ["DB_PATH"]=str(Path(tmp)/"teste.db")
 import app,designacao
 def conta(n,t="publicador",v="sarandi"):
  u=app.salvar_usuario(n,"","1234",t,1);id=u["id"]
  with closing(app.db()) as c,c:
   c.execute("UPDATE usuarios SET vinculo=? WHERE id=?",(v,id))
   designacao.salvar(c,"saida_classificacao:"+str(id),{"grupo":"H","faixa":"Adulto"})
  cl=app.app.test_client();assert cl.post("/api/entrar",json={"nome":n,"senha":"1234"}).status_code==200
  return cl,id
 owner,oid=conta("Dirigente Responsavel","dirigente")
 other,tid=conta("Dirigente Outro","dirigente")
 master,mid=conta("Master QA","master")
 admin,aid=conta("Admin QA","admin")
 pessoas=[conta("Pessoa "+n) for n in "ABCD"];ids=[p[1] for p in pessoas]
 ref=datetime.now(timezone(timedelta(hours=-3)))-timedelta(hours=1)
 with closing(app.db()) as c,c:
  for i in range(8):
   c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
   VALUES(?,?,'Teste','Rua Ficticia',?,'nc',0,6,1,?,1)""",(ref.date().isoformat(),ref.strftime("%H:%M"),str(100+i),ids[0]))
 rot="/api/nao-em-casa";saida="/api/saidas/nc";des="/api/saidas/designacao"
 def agir(cl,rota,**kw):
  d=cl.get(rota).json
  return cl.post(rota,json={"id":d.get("id"),"rev":d["rev"],**kw})
 assert agir(owner,saida,acao="iniciar").status_code==200
 assert other.get(saida).json["gerencia"] is False
 assert "turno" not in other.get(saida).json
 assert admin.get(saida).json["gerencia"] is False
 assert master.get(saida).json["gerencia"] is True
 for cl in (other,admin):
  assert cl.get(rot+"/gestao").status_code==403
  assert cl.get(rot+"/gestao/detalhes?grupo=total").status_code==403
  assert agir(cl,saida,acao="encerrar").status_code==403
  assert agir(cl,saida,acao="presenca",usuario=ids[0],presente=True).status_code==403
  assert cl.post(rot+"/gerar",json={"usuarios":[ids[0]],"limite":2,"horas":4}).status_code==403
 assert agir(other,saida,acao="presenca",presente=True).status_code==200
 assert agir(other,saida,acao="presenca",presente=False).status_code==200
 for i in ids:assert agir(owner,saida,acao="presenca",usuario=i,presente=True).status_code==200
 d=owner.get(saida).json;gr=[ids[:2],ids[2:]]
 req={"usuarios":[g[0] for g in gr],"limite":4,"territorio":[6],"saida_id":d["id"],"saida_rev":d["rev"],"grupos_novos":[{"ids":g} for g in gr],"modo_nc":"duplas"}
 pre=owner.post(rot+"/gerar",json=req);assert pre.status_code==200,pre.json
 casas={str(l["usuario"]):[{"local":a["local"],"origem":a["origem"]} for a in l["casas"]] for l in pre.json["listas"]}
 r=owner.post(rot+"/gerar",json={**req,"listas":casas});assert r.status_code==201,r.json
 la,lb=r.json["listas"]
 assert owner.post(rot+"/listas/enviar-anotar",json={"listas":[la,lb],"confirmar":True}).status_code==200
 assert other.post(rot+f"/listas/{la}",json={"acao":"encerrar"}).status_code==403
 assert other.post(rot+"/listas/enviar-anotar",json={"listas":[la],"confirmar":True}).status_code==403
 assert other.post(rot+"/reorganizar",json={"listas":[la]}).status_code==403
 # Record a completed visit and create an old external link. Nothing may be reattributed or deleted.
 link=owner.post(rot+f"/listas/{la}",json={"acao":"link"}).json["link"].split("#nc-")[1]
 l=pessoas[0][0].get(rot+"/minhas").json["listas"][0];casa=l["casas"][0]
 r=pessoas[0][0].post(rot+f"/minhas/{la}",json={"casa":casa["id"],"resultado":"nc","quando":time.time()*1000})
 assert r.status_code==201,r.json
 def snapshot():
  with closing(app.db()) as c:
   return {t:[tuple(x) for x in c.execute("SELECT * FROM "+t+" ORDER BY rowid")] for t in ("nc_casas","nc_retornos","nc_voltas","visitas")}
 before=snapshot()
 dados=dict(acao="trocar_dupla_nc",participante=ids[0],com=ids[2],lista_a=la,lista_b=lb,grupo_a=gr[0],grupo_b=gr[1])
 assert agir(other,saida,**dados,confirmar_sincronizado=True).status_code==403
 assert agir(owner,saida,**dados).status_code==409
 assert snapshot()==before
 r=agir(owner,saida,**dados,confirmar_sincronizado=True);assert r.status_code==200,r.json
 assert snapshot()==before
 assert agir(owner,saida,**dados,confirmar_sincronizado=True).status_code==409
 assert [l["id"] for l in pessoas[0][0].get(rot+"/minhas").json["listas"]]==[lb]
 assert [l["id"] for l in pessoas[2][0].get(rot+"/minhas").json["listas"]]==[la]
 assert pessoas[0][0].post(rot+f"/minhas/{la}",json={"casa":casa["id"],"resultado":"nc","quando":time.time()*1000}).status_code==404
 assert app.app.test_client().post(rot+"/externo",json={"token":link}).status_code==410
 assert agir(master,saida,acao="encerrar").status_code==200
 assert other.get(saida).json["gerencia"] is True
 assert agir(owner,des,acao="iniciar").status_code==200
 assert other.get(des).json["gerencia"] is False
 assert agir(other,des,acao="encerrar").status_code==403
 assert agir(other,des,acao="presenca",presente=True).status_code==200
 assert other.get(des+"/visualizar-publicador/"+str(ids[0])).status_code==403
 assert agir(master,des,acao="encerrar").status_code==200
 print("NC_TROCA_SALVA_TRAVA_RESPONSAVEL_PRESERVA_CASAS_RESULTADOS_OK")

 if "--ui" in __import__("sys").argv:
  from threading import Thread
  from werkzeug.serving import make_server
  from playwright.sync_api import sync_playwright,expect
  import re
  assert agir(owner,saida,acao="iniciar").status_code==200
  for i in ids:assert agir(owner,saida,acao="presenca",usuario=i,presente=True).status_code==200
  d=owner.get(saida).json
  req.update(saida_id=d["id"],saida_rev=d["rev"],limite=2)
  pre=owner.post(rot+"/gerar",json=req);assert pre.status_code==200,pre.json
  refs={str(l["usuario"]):[{"local":a["local"],"origem":a["origem"]} for a in l["casas"]] for l in pre.json["listas"]}
  r=owner.post(rot+"/gerar",json={**req,"listas":refs});assert r.status_code==201,r.json
  la,lb=r.json["listas"]
  assert agir(other,saida,acao="presenca",presente=True).status_code==200
  assert agir(owner,des,acao="iniciar").status_code==200
  srv=make_server("127.0.0.1",0,app.app,threaded=True);Thread(target=srv.serve_forever,daemon=True).start();url=f"http://127.0.0.1:{srv.server_port}"
  try:
   with sync_playwright() as pw:
    br=pw.chromium.launch(channel="msedge",headless=True)
    for width in (320,390,1024):
     ctx=br.new_context(viewport={"width":width,"height":850},service_workers="block")
     assert ctx.request.post(url+"/api/entrar",data={"nome":"Dirigente Responsavel","senha":"1234"}).ok
     pg=ctx.new_page();pg.set_default_timeout(12000);errs=[];pg.on("pageerror",lambda e:errs.append(str(e)))
     pg.goto(url);pg.locator('#tabs [data-p="nao-em-casa"]').click()
     expect(pg.get_by_role("heading",name="Listas ativas")).to_be_visible()
     pg.get_by_role("button",name="Gerar listas para 1 presente").click()
     expect(pg.locator(".saida-quatro-etapas [aria-current=step]")).to_contain_text("Conferir")
     voltar=pg.locator(".saida-quatro-etapas button").last;expect(voltar).to_be_visible()
     voltar.click();pg.get_by_role("dialog").get_by_role("button",name="Ver listas",exact=True).click();expect(pg.get_by_role("heading",name="Listas ativas")).to_be_visible()
     pencils=pg.get_by_role("button",name=re.compile("^Editar dupla "));expect(pencils).to_have_count(2)
     antes=snapshot();pencils.first.click()
     modal=pg.get_by_role("dialog",name="Editar dupla salva");expect(modal).to_be_visible()
     modal.locator("[data-par-novo]").select_option(index=1)
     modal.get_by_role("button",name="Trocar os dois").click()
     confirm=pg.get_by_role("dialog",name="Confirmar troca?");expect(confirm).to_contain_text("formulário aberto");expect(confirm).to_contain_text("celular original")
     confirm.get_by_role("button",name="Trocar",exact=True).click();expect(modal).not_to_be_visible()
     expect(pg.get_by_text("Duplas atualizadas. Casas e registros preservados.",exact=True)).to_be_visible()
     assert antes==snapshot()
     assert not errs,errs
     ctx.close()
     cx=br.new_context(viewport={"width":width,"height":850},service_workers="block")
     assert cx.request.post(url+"/api/entrar",data={"nome":"Dirigente Outro","senha":"1234"}).ok
     pg=cx.new_page();pg.goto(url);pg.locator('#tabs [data-p="nao-em-casa"]').click()
     expect(pg.get_by_role("heading",name="Presença em Não em Casa")).to_be_visible()
     expect(pg.get_by_role("button",name="Gerenciar listas")).not_to_be_visible()
     expect(pg.locator("#nc-abrir-presenca")).not_to_be_visible()
     pg.locator('#tabs [data-p="designacao"]').click()
     expect(pg.get_by_role("heading",name="Minha designação")).to_be_visible()
     expect(pg.locator("#des-gerenciar")).not_to_be_visible()
     expect(pg.locator("#des-iniciar")).not_to_be_visible()
     cx.close()
    br.close()
  finally:srv.shutdown()
  assert agir(owner,saida,acao="encerrar").status_code==200
  assert agir(owner,des,acao="encerrar").status_code==200
  print("NC_TROCA_SALVA_UI_TRAVA_RESPONSAVEL_320_390_1024_OK")
