"""Pending classification repair in the active leadership workflow, synthetic DB only."""
import os,tempfile
from pathlib import Path
from contextlib import closing
from threading import Thread
from datetime import datetime,timezone,timedelta
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
with tempfile.TemporaryDirectory() as td:
 os.environ["DB_PATH"]=str(Path(td)/"qa.db")
 import app,designacao
 def conta(nome,tipo):
  u=app.salvar_usuario(nome,"","1234",tipo,1)
  with closing(app.db()) as c,c:
   c.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?",(u["id"],))
   designacao.salvar(c,"saida_classificacao:"+str(u["id"]),dict(grupo="H",faixa="Adulto"))
  return u["id"]
 m=conta("Master Modal QA","master");dr=conta("Dirigente Modal QA","dirigente");a=conta("Pessoa Pendente A","publicador");b=conta("Pessoa Pendente B","publicador");extra=conta("Ausente Pendente","publicador")
 hoje=datetime.now(timezone(timedelta(hours=-3))).date().isoformat()
 with closing(app.db()) as c,c:
  c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
    VALUES(?,?,'QA','Rua Ficticia','101','nc',0,1,1,?,1)""",(hoje,'09:00',m))
 cli=app.app.test_client();assert cli.post("/api/entrar",json=dict(nome="Master Modal QA",senha="1234")).status_code==200
 def saida(tipo,acao,**j):
  d=cli.get("/api/saidas/"+tipo).json
  r=cli.post("/api/saidas/"+tipo,json=dict(acao=acao,id=d["id"],rev=d["rev"],**j));assert r.status_code==200,r.json
 def reset():
  with closing(app.db()) as c,c:
   for uid in [a,b,extra]:designacao.salvar(c,"saida_classificacao:"+str(uid),dict(grupo="",faixa=""))
 srv=make_server("127.0.0.1",0,app.app,threaded=True);Thread(target=srv.serve_forever,daemon=True).start()
 url=f"http://127.0.0.1:{srv.server_port}"
 try:
  with sync_playwright() as pw:
   br=pw.chromium.launch(channel="msedge",headless=True)
   for w in (320,390,1024):
    cx=br.new_context(viewport=dict(width=w,height=850),service_workers="block")
    assert cx.request.post(url+"/api/entrar",data=dict(nome="Dirigente Modal QA" if w==390 else "Master Modal QA",senha="1234")).ok
    pg=cx.new_page();pg.set_default_timeout(12000);errs=[];pg.on("pageerror",lambda e:errs.append(str(e)));pg.goto(url)
    def ir(p):
     btn=pg.locator(f'#tabs [data-p="{p}"]')
     if btn.is_visible():btn.click()
     else:pg.locator("#tab-mais").click();pg.locator(f'#mais-abas [data-p="{p}"]').click()
    for tipo,painel,erro_id,gera in [("designacao","designacao","#des-gerar-erro","Continuar"),("nc","nao-em-casa","#nc-erro-geracao","Gerar listas")]:
     reset();saida(tipo,"iniciar")
     for uid in [a,b]:saida(tipo,"presenca",usuario=uid,presente=True)
     ir(painel)
     if tipo=="nc":
      if w==390:pg.get_by_role("button",name="Gerenciar listas",exact=True).click()
      pg.get_by_role("button",name="Continuar",exact=True).click()
     pg.get_by_role("button",name=gera,exact=True).click()
     erro=pg.locator(erro_id);expect(erro).to_be_visible();expect(erro).to_contain_text("Pessoa Pendente A");expect(erro).to_contain_text("Pessoa Pendente B")
     pend=pg.locator(".saida-classificar-pendentes");expect(pend).to_be_visible();expect(pend).to_contain_text("Pessoa Pendente A");expect(pend).to_contain_text("Pessoa Pendente B");expect(pend).not_to_contain_text("Ausente Pendente")
     assert pend.evaluate("e=>e.getBoundingClientRect().top>=e.previousElementSibling.getBoundingClientRect().bottom-1")
     pend.get_by_role("button",name="Editar classificação").click()
     dlg=pg.locator("dialog.saida-classificar-modal[open]");expect(dlg).to_be_visible();expect(dlg.locator(".saida-classificar-item")).to_have_count(2)
     r=dlg.locator(f'[data-classificar-id="{a}"]')
     r.get_by_role("button",name="Salvar classificação").click();expect(r.locator("[role=alert]")).to_contain_text("Seleciona")
     if w==390 and Path(".qa-venv").is_dir():dlg.screenshot(path=f".qa-venv/v197-{tipo}-modal.png")
     assert dlg.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
     def rejeicao(route):
      j=route.request.post_data_json
      if route.request.method=="POST" and j and j.get("acao")=="classificar_lote":route.fulfill(status=400,json={"erro":"Classificação indisponível no momento."})
      else:route.continue_()
     for uid in [a,b]:
      r=dlg.locator(f'[data-classificar-id="{uid}"]')
      r.locator("[data-classificar-grupo]").select_option("H");r.locator("[data-classificar-faixa]").select_option("Adulto")
      if uid==a:
       pg.route("**/api/saidas/"+tipo,rejeicao)
       r.get_by_role("button",name="Salvar classificação").click();expect(r.locator("[role=alert]")).to_contain_text("indisponível")
       pg.unroute("**/api/saidas/"+tipo,rejeicao)
      if uid==b:
       def concorrente(route):
        j=route.request.post_data_json
        if route.request.method=="POST" and j and j.get("acao")=="classificar_lote":
         saida(tipo,"classificar",usuario=b,grupo="H",faixa="Adulto")
        route.continue_()
       r.locator("[data-classificar-grupo]").select_option("M")
       pg.route("**/api/saidas/"+tipo,concorrente)
      r.get_by_role("button",name="Salvar classificação").click();expect(r).to_have_count(0)
      if uid==b:
       pg.unroute("**/api/saidas/"+tipo,concorrente)
       expect(dlg.locator("[data-classificar-status]")).to_contain_text("Cadastro atualizado em outra tela")
     expect(dlg.locator("[data-classificar-status]")).to_contain_text("Tudo certo")
     dlg.get_by_role("button",name="Fechar").click();expect(dlg).to_have_count(0)
     expect(pend).to_have_count(0);expect(erro).not_to_be_visible()
     if tipo=="designacao":
      pg.get_by_role("button",name="Continuar",exact=True).click();pg.get_by_role("button",name="Somente duplas").click();pg.get_by_role("button",name="Gerar designação",exact=True).click();expect(pg.get_by_role("button",name="Enviar designações",exact=True)).to_be_visible()
     else:
      pg.get_by_role("button",name="Gerar listas",exact=True).click();expect(pg.get_by_text("Prévia das listas",exact=True)).to_be_visible()
     d=cli.get("/api/saidas/"+tipo).json;assert set(d["turno"]["presentes"])=={a,b}
     for p in d["pessoas"]:
      if p["id"] in [a,b]:assert p["grupo"]=="H" and p["faixa"]=="Adulto"
      if p["id"]==extra:assert not p["grupo"] and not p["faixa"]
     saida(tipo,"encerrar")
    assert not errs,errs
    cx.close()
   br.close()
 finally:srv.shutdown()
print("CLASSIFICACAO_MODAL_NC_DESIGNACAO_320_390_1024_OK")
