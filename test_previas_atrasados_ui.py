"""Pairs only in Conferir, editing and adding latecomers without reshuffling drafts."""
import os,tempfile
from pathlib import Path
from contextlib import closing
from datetime import datetime,timezone,timedelta
from threading import Thread
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
with tempfile.TemporaryDirectory() as td:
 os.environ["DB_PATH"]=str(Path(td)/"qa.db")
 import app,designacao
 def pessoa(nome,tipo):
  u=app.salvar_usuario(nome,"","1234",tipo,1)
  with closing(app.db()) as c,c:
   c.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?",(u["id"],))
   designacao.salvar(c,"saida_classificacao:"+str(u["id"]),dict(grupo="H",faixa="Adulto"))
  return u["id"]
 m=pessoa("Master Atrasados QA","master");dr=pessoa("Dirigente Atrasados QA","dirigente")
 ids=[pessoa("Pessoa QA "+k,"publicador") for k in "ABCDEFG"]
 hoje=datetime.now(timezone(timedelta(hours=-3))).date().isoformat()
 with closing(app.db()) as c,c:
  for n in range(101,111):
   c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
    VALUES(?,?,'QA','Rua Ficticia',?,'nc',0,1,1,?,1)""",(hoje,"09:00",str(n),m))
 cli=app.app.test_client();assert cli.post("/api/entrar",json=dict(nome="Master Atrasados QA",senha="1234")).status_code==200
 def estado(tipo):return cli.get("/api/saidas/"+tipo).json
 def encerrar(tipo):
  d=estado(tipo);r=cli.post("/api/saidas/"+tipo,json=dict(acao="encerrar",id=d["id"],rev=d["rev"]));assert r.status_code==200,r.json
 srv=make_server("127.0.0.1",0,app.app,threaded=True);Thread(target=srv.serve_forever,daemon=True).start()
 url=f"http://127.0.0.1:{srv.server_port}"
 try:
  with sync_playwright() as pw:
   br=pw.chromium.launch(channel="msedge",headless=True)
   for w in (320,390,1024):
    cx=br.new_context(viewport=dict(width=w,height=850),service_workers="block")
    assert cx.request.post(url+"/api/entrar",data=dict(nome="Dirigente Atrasados QA" if w==390 else "Master Atrasados QA",senha="1234")).ok
    pg=cx.new_page();pg.set_default_timeout(12000);errs=[];pg.on("pageerror",lambda e:errs.append(str(e)));pg.goto(url)
    for tipo,pagina,botao,rotulo,gerar in [("designacao","designacao","#des-iniciar","Encerrar designação","Gerar designação"),("nc","nao-em-casa","#nc-abrir-presenca","Encerrar lista","Gerar listas")]:
     pg.locator('#tabs [data-p="'+pagina+'"]').click()
     btn=pg.locator(botao);expect(btn).to_have_text("Iniciar");btn.click();expect(btn).to_have_text(rotulo)
     def marcar(uid):
      c=pg.locator(f'.page:not([hidden]) [data-pres-id="{uid}"]')
      expect(c).to_be_visible()
      with pg.expect_response(lambda r:'/api/saidas/'+tipo in r.url and r.request.method=='POST' and r.request.post_data_json.get('acao')=='presenca'):
       c.check()
      expect(c).to_be_checked()
     for uid in ids[:4]:marcar(uid)
     sec=pg.locator(".page:not([hidden]) "+(".saida-previa-conferencia" if tipo=="designacao" else ".nc-previa-unificada"))
     def gerar_previa():
      expect(pg.locator(".page:not([hidden]) .saida-previa-presenca")).to_have_count(0)
      expect(sec).to_have_count(0)
      pg.get_by_role("button",name="Continuar",exact=True).click()
      expect(sec).to_have_count(0)
      if tipo=="nc":pg.locator("#nc-fluxo-limite").fill("1")
      else:pg.get_by_role("button",name="Somente duplas").click()
      pg.get_by_role("button",name=gerar,exact=True).click()
      expect(sec).to_be_visible()
     def voltar():
      pg.locator(".page:not([hidden]) .saida-etapas button").first.click()
      expect(sec).to_have_count(0)
      expect(pg.locator(".page:not([hidden]) .saida-previa-presenca")).to_have_count(0)
     gerar_previa()
     cards=sec.locator(".saida-previa-grupo" if tipo=="designacao" else ".nc-previa-pessoa");expect(cards).to_have_count(2);expect(cards.first).to_be_visible()
     antes=cards.locator("h4" if tipo=="designacao" else ".nc-previa-nome").all_text_contents()
     cards.first.locator("[data-par-editar]" if tipo=="designacao" else "[data-nc-editar-dupla]").click();editor=sec if tipo=="designacao" else pg.get_by_role("dialog",name="Editar dupla");novo=editor.locator("[data-par-novo]");novo.select_option(index=1)
     editor.get_by_role("button",name="Trocar os dois").click();pg.get_by_role("dialog",name="Confirmar troca?").get_by_role("button",name="Trocar",exact=True).click()
     expect(cards.first.locator("h4" if tipo=="designacao" else ".nc-previa-nome")).not_to_have_text(antes[0])
     ajustados=cards.locator("h4" if tipo=="designacao" else ".nc-previa-nome").all_text_contents()
     voltar()
     for uid in ids[4:6]:marcar(uid)
     gerar_previa()
     expect(cards).to_have_count(2);assert cards.locator("h4" if tipo=="designacao" else ".nc-previa-nome").all_text_contents()==ajustados
     pg.get_by_role("button",name="Sugerir duplas dos pendentes",exact=True).click()
     if tipo=="designacao":pg.locator("dialog[open]").get_by_role("button",name="Confirmar novos grupos").click()
     expect(cards).to_have_count(3);assert cards.locator("h4" if tipo=="designacao" else ".nc-previa-nome").all_text_contents()[:2]==ajustados
     voltar();marcar(ids[6]);gerar_previa();expect(cards).to_have_count(3)
     pg.get_by_role("button",name="Incluir presentes sem dupla",exact=True).click()
     dlg=pg.locator("dialog[open]");expect(dlg).to_be_visible()
     sel=dlg.locator(f'[data-pend-id="{ids[6]}"]' if tipo=="designacao" else f'[data-pend-local="{ids[6]}"]');sel.check()
     dest=dlg.locator("#des-pend-destino" if tipo=="designacao" else "[data-pend-destino]");dest.select_option("0")
     dlg.get_by_role("button",name="Confirmar inclusão").click();expect(dlg).to_have_count(0)
     expect(cards.first).to_contain_text("Pessoa Qa G");expect(cards.nth(1).locator("h4" if tipo=="designacao" else ".nc-previa-nome")).to_have_text(ajustados[1])
     expect(cards).to_have_count(3)
     expect(pg.get_by_role("button",name="Sugerir duplas dos pendentes",exact=True)).to_have_count(0)
     if tipo=="designacao":assert not pg.locator(".saida-acoes-individuais").evaluate("e=>e.open")
     if w==390 and Path(".qa-venv").is_dir():sec.screenshot(path=f".qa-venv/v201-{tipo}-conferir.png")
     assert set(estado(tipo)["turno"]["presentes"])==set(ids) and not estado(tipo)["turno"].get("recebidas")
     encerrar(tipo)
    assert not errs,errs
    cx.close()
   br.close()
 finally:srv.shutdown()
print("PREVIA_SO_CONFERIR_TROCA_VOLTAR_ATRASADOS_INCLUSAO_320_390_1024_OK")
