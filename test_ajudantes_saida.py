"""Temporary assistant access, late arrivals, and list continuity on withdrawal."""
import os,time
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timedelta,timezone
from contextlib import closing
with TemporaryDirectory(prefix="anotar-ajudantes-") as tmp:
 os.environ["DB_PATH"]=str(Path(tmp)/"teste.db")
 import app,designacao
 def conta(n,t="publicador",cong=1):
  u=app.salvar_usuario(n,"","1234",t,cong);uid=u["id"]
  with closing(app.db()) as c,c:
   c.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?",(uid,))
   designacao.salvar(c,"saida_classificacao:"+str(uid),{"grupo":"H","faixa":"Adulto"})
  cli=app.app.test_client();assert cli.post("/api/entrar",json={"nome":n,"senha":"1234"}).status_code==200
  return cli,uid
 owner,oid=conta("Dirigente Dono","dirigente")
 master,mid=conta("Master QA","master")
 outro,ouid=conta("Dirigente Outro","dirigente")
 aux=[conta("Ajudante "+n) for n in "ABCD"]
 a,aid=aux[0];idsaux=[i for _,i in aux]
 ps=[conta("Pessoa "+n) for n in "ABCDEFGH"];ids=[i for _,i in ps]
 with closing(app.db()) as c,c:
  cid=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES('Outra','outra',0)").lastrowid
 estrangeiro,eid=conta("Pessoa Outra",cong=cid)
 st="/api/saidas/nc";des="/api/saidas/designacao";nc="/api/nao-em-casa"
 def agir(cl,rota,**kw):
  d=cl.get(rota).json
  if kw.get("acao")=="ajudantes":kw.setdefault("anterior",(d.get("turno") or {}).get("ajudantes",[]))
  return cl.post(rota,json={"id":d.get("id"),"rev":d["rev"],**kw})
 def ok(cl,rota,**kw):
  r=agir(cl,rota,**kw);assert r.status_code==200,(kw,r.status_code,r.json);return r.json
 ref=datetime.now(timezone(timedelta(hours=-3)))-timedelta(hours=2)
 with closing(app.db()) as c,c:
  for i in range(30):
   c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
   VALUES(?,?,'Teste','Rua Ficticia',?,'nc',0,6,1,?,1)""",(ref.date().isoformat(),ref.strftime("%H:%M"),str(100+i),ids[0]))
 # NC: default owner/Master only, delegate four publicadores + another dirigente.
 ok(owner,st,acao="iniciar")
 assert not a.get(st).json["gerencia"] and a.get(nc+"/gestao").status_code==403
 assert agir(owner,st,acao="ajudantes",usuarios=[eid]).status_code==400
 assert agir(owner,st,acao="ajudantes",usuarios=[mid]).status_code==400
 assert agir(owner,st,acao="ajudantes",usuarios=[oid]).status_code==400
 assert agir(outro,st,acao="ajudantes",usuarios=[ouid]).status_code==403
 assert agir(outro,st,acao="encerrar").status_code==403
 assert agir(a,st,acao="encerrar").status_code==403
 ok(owner,st,acao="ajudantes",usuarios=idsaux+[ouid])
 assert agir(owner,st,acao="ajudantes",usuarios=[],anterior=[]).status_code==409
 assert a.get(st).json["gerencia"] and a.get(st).json["ajudante"]
 assert not a.get(st).json["pode_compartilhar"] and a.get(st).json["pode_encerrar"]
 assert not a.get(des).json["gerencia"]
 assert a.get(nc+"/gestao").status_code==200
 for acao in ("reiniciar","ajudantes","novo","casal","prazo"):
  assert agir(a,st,acao=acao,usuarios=[]).status_code==403
 # Adjacent units in same territory remain unchanged when helper generates late pairs.
 def gerar(cl,grupos):
  d=cl.get(st).json
  req=dict(usuarios=[g[0] for g in grupos],limite=3,territorio=[6],saida_id=d["id"],saida_rev=d["rev"],grupos_novos=[{"ids":g} for g in grupos],modo_nc="duplas")
  r=cl.post(nc+"/gerar",json=req);assert r.status_code==200,r.json
  refs={str(l["usuario"]):[{k:h[k] for k in ("local","origem")} for h in l["casas"]] for l in r.json["listas"]}
  r=cl.post(nc+"/gerar",json={**req,"listas":refs});assert r.status_code==201,r.json
  assert cl.post(nc+"/listas/enviar-anotar",json={"listas":r.json["listas"],"confirmar":True}).status_code==200
  return r.json["listas"]
 for i in ids[:4]:ok(a,st,acao="presenca",usuario=i,presente=True)
 l1,l2=gerar(a,[ids[:2],ids[2:4]])
 before={l["id"]:l for l in a.get(nc+"/gestao").json["listas"] if l["ativa"]}
 for i in ids[4:6]:ok(a,st,acao="presenca",usuario=i,presente=True)
 l3,=gerar(a,[ids[4:6]])
 after={l["id"]:l for l in a.get(nc+"/gestao").json["listas"] if l["ativa"]}
 assert len(after)==3 and all(after[k]==v for k,v in before.items())
 # First of a pair leaves; other keeps exact list, no reallocation; last leaves closes.
 casa=ps[0][0].get(nc+"/minhas").json["listas"][0]["casas"][0]
 assert ps[0][0].post(nc+f"/minhas/{l1}",json={"casa":casa["id"],"resultado":"nc","quando":time.time()*1000}).status_code==201
 assert agir(ps[0][0],st,acao="presenca",presente=False).status_code==409
 original=ps[1][0].get(nc+"/minhas").json["listas"][0]
 ok(ps[0][0],st,acao="presenca",presente=False,confirmar_saida=True)
 assert not ps[0][0].get(nc+"/minhas").json["listas"]
 permanece=ps[1][0].get(nc+"/minhas").json["listas"][0]
 assert permanece["id"]==l1 and permanece["casas"]==original["casas"]
 assert ps[1][0].get(st).json["recebida"]["ids"]==[ids[1]]
 assert ps[0][0].post(nc+f"/minhas/{l1}",json={"casa":casa["id"],"resultado":"nc","quando":time.time()*1000}).status_code==404
 with closing(app.db()) as c:
  assert c.execute("SELECT usuario_id FROM visitas ORDER BY id DESC LIMIT 1").fetchone()[0]==ids[0]
 ok(ps[1][0],st,acao="presenca",presente=False,confirmar_saida=True)
 assert not ps[1][0].get(nc+"/minhas").json["listas"]
 assert [l["id"] for l in a.get(nc+"/gestao").json["listas"] if l["ativa"]]==[l3,l2]
 # Trio remains active while any member remains.
 trio=ids[6:]+[idsaux[1]]
 for i in trio:ok(a,st,acao="presenca",usuario=i,presente=True)
 lt,=gerar(a,[trio])
 for i,cl in enumerate((ps[6][0],ps[7][0],aux[1][0])):
  ok(cl,st,acao="presenca",presente=False,confirmar_saida=True)
  assert not cl.get(nc+"/minhas").json["listas"]
  l=next(x for x in a.get(nc+"/gestao").json["listas"] if x["id"]==lt)
  assert l["ativa"]==(i<2)
  if i<2:assert l["dupla"]==trio[i+1:]
 # Revocation takes effect immediately and does not carry to another sortie.
 ok(master,st,acao="ajudantes",usuarios=idsaux[1:])
 assert not a.get(st).json["gerencia"] and a.get(nc+"/gestao").status_code==403
 assert agir(a,st,acao="presenca",usuario=ids[6],presente=True).status_code==403
 assert agir(a,st,acao="encerrar").status_code==403
 ok(aux[1][0],st,acao="encerrar")
 with closing(app.db()) as c:
  s=designacao.estado(c,1)["nc"];assert s["encerrada_por"]==idsaux[1] and s["encerrada_em"]>s["inicio"]
  assert c.execute("SELECT autor_id FROM auditoria WHERE acao='saida_encerrar_nc' ORDER BY id DESC LIMIT 1").fetchone()[0]==idsaux[1]
 assert owner.get(st).json["ultimo_encerramento"]["nome"]=="Ajudante B"
 assert "ultimo_encerramento" not in aux[1][0].get(st).json
 assert not aux[1][0].get(st).json["gerencia"]
 assert not ps[2][0].get(nc+"/minhas").json["listas"]
 # Designação: assistant in same sortie can generate/extend existing groups.
 ok(owner,des,acao="iniciar")
 assert agir(outro,des,acao="encerrar").status_code==403
 assert agir(a,des,acao="encerrar").status_code==403
 ok(owner,des,acao="ajudantes",usuarios=[aid,ouid])
 assert a.get(des).json["gerencia"] and a.get(des).json["pode_encerrar"]
 for i in ids[:2]:ok(a,des,acao="presenca",usuario=i,presente=True)
 ok(a,des,acao="previa",grupos=[{"ids":ids[:2],"quadras":[]}],config={})
 ok(a,des,acao="enviar",usuarios=ids[:2],somente_pares=True)
 entregue=ps[0][0].get(des).json["recebida"]
 for i in ids[6:]:ok(a,des,acao="presenca",usuario=i,presente=True)
 ok(a,des,acao="sugerir_pendentes",grupos=[{"ids":ids[6:],"quadras":[]}])
 ok(a,des,acao="enviar",usuarios=ids[6:],somente_pares=True)
 assert ps[0][0].get(des).json["recebida"]==entregue
 assert ps[6][0].get(des).json["recebida"]["ids"]==ids[6:]
 ok(a,des,acao="encerrar")
 with closing(app.db()) as c:
  s=designacao.estado(c,1)["designacao"];assert s["encerrada_por"]==aid and s["encerrada_em"]>s["inicio"]
  assert c.execute("SELECT autor_id FROM auditoria WHERE acao='saida_encerrar_designacao' ORDER BY id DESC LIMIT 1").fetchone()[0]==aid
 assert owner.get(des).json["ultimo_encerramento"]["nome"]=="Ajudante A"
 assert "ultimo_encerramento" not in a.get(des).json
 assert not a.get(des).json["gerencia"]
 for rota in (st,des):
  for cl in (owner,master):
   ok(owner,rota,acao="iniciar");ok(cl,rota,acao="encerrar")
 print("AJUDANTES_PER_SAIDA_ATRASADOS_RETIRADA_INDIVIDUAL_OK")

 if "--ui" in __import__("sys").argv:
  from threading import Thread
  from werkzeug.serving import make_server
  from playwright.sync_api import sync_playwright,expect
  ok(owner,st,acao="iniciar");ok(owner,des,acao="iniciar")
  srv=make_server("127.0.0.1",0,app.app,threaded=True)
  Thread(target=srv.serve_forever,daemon=True).start();url=f"http://127.0.0.1:{srv.server_port}"
  try:
   with sync_playwright() as pw:
    br=pw.chromium.launch(channel="msedge",headless=True)
    for w in (320,390,1024):
     ctx=br.new_context(viewport={"width":w,"height":850},service_workers="block")
     assert ctx.request.post(url+"/api/entrar",data={"nome":"Dirigente Dono","senha":"1234"}).ok
     pg=ctx.new_page();pg.set_default_timeout(15000);errs=[];pg.on("pageerror",lambda e:errs.append(str(e)));pg.goto(url)
     for caminho,rota,topo in (("nao-em-casa",st,"#nc-abrir-presenca"),("designacao",des,"#des-iniciar")):
      pg.locator('#tabs [data-p="'+caminho+'"]').click()
      expect(pg.locator(topo)).to_be_visible()
      bot=pg.locator(".page:not([hidden]) [data-ajudantes]");expect(bot).to_be_visible()
      bot.click();dlg=pg.get_by_role("dialog",name="Ajudantes da saída");expect(dlg).to_be_visible()
      for ind in idsaux:
       nome="Ajudante "+"ABCD"[idsaux.index(ind)]
       dlg.get_by_role("searchbox",name="Buscar ajudante").fill(nome)
       dlg.locator(f"[data-ajudante-id='{ind}']").check()
      expect(dlg.locator(".saida-ajudantes-total")).to_have_text("4 ajudantes selecionados")
      assert dlg.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
      dlg.get_by_role("button",name="Salvar ajudantes").click();expect(dlg).not_to_be_visible()
      assert owner.get(rota).json["turno"]["ajudantes"]==idsaux
      assert a.get(rota).json["gerencia"]
     assert not errs,errs
     ctx.close()
     cx=br.new_context(viewport={"width":w,"height":850},service_workers="block")
     assert cx.request.post(url+"/api/entrar",data={"nome":"Ajudante A","senha":"1234"}).ok
     pg=cx.new_page();pg.set_default_timeout(15000);pg.goto(url)
     pg.locator('#tabs [data-p="nao-em-casa"]').click()
     expect(pg.locator(".page:not([hidden])").get_by_text("Ajudante nesta saída",exact=False)).to_be_visible()
     expect(pg.locator("#nc-abrir-presenca")).to_be_visible()
     expect(pg.locator("#nc-abrir-presenca")).to_have_text("Encerrar lista")
     expect(pg.locator("#nc-reiniciar")).not_to_be_visible()
     expect(pg.locator(".page:not([hidden]) [data-ajudantes]")).not_to_be_visible()
     pg.locator('#tabs [data-p="designacao"]').click()
     expect(pg.locator("#des-gerenciar")).to_be_visible();pg.locator("#des-gerenciar").click()
     expect(pg.locator(".page:not([hidden])").get_by_text("Ajudante nesta saída",exact=False)).to_be_visible()
     expect(pg.locator("#des-iniciar")).to_be_visible()
     expect(pg.locator("#des-iniciar")).to_have_text("Encerrar designação")
     expect(pg.locator("#des-reiniciar")).not_to_be_visible()
     cx.close()
     ok(owner,st,acao="ajudantes",usuarios=[]);ok(owner,des,acao="ajudantes",usuarios=[])
    ok(owner,st,acao="encerrar");ok(owner,des,acao="encerrar")
    cx=br.new_context(viewport={"width":390,"height":850},service_workers="block")
    assert cx.request.post(url+"/api/entrar",data={"nome":"Dirigente Dono","senha":"1234"}).ok
    pg=cx.new_page();pg.goto(url)
    for caminho in ("nao-em-casa","designacao"):
     pg.locator('#tabs [data-p="'+caminho+'"]').click()
     expect(pg.locator(".page:not([hidden]) .saida-ultimo-encerramento")).to_contain_text("Dirigente Dono")
    cx.close();br.close()
  finally:srv.shutdown()
  print("AJUDANTES_MODAL_GESTAO_TEMPORARIA_NC_DES_320_390_1024_OK")
