"""Visible editable pair previews and no Encerrar repaint on presence POST."""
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
 m=pessoa("Master Prévia QA","master");dr=pessoa("Dirigente Prévia QA","dirigente")
 ids=[pessoa("Pessoa QA "+k,"publicador") for k in "ABCD"]
 with closing(app.db()) as c,c:
  for uid in ids[2:]:c.execute("UPDATE usuarios SET vinculo='fora' WHERE id=?",(uid,))
 hoje=datetime.now(timezone(timedelta(hours=-3))).date().isoformat()
 with closing(app.db()) as c,c:
  for n in range(101,111):
   c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
    VALUES(?,?,'QA','Rua Ficticia',?,'nc',0,1,1,?,1)""",(hoje,"09:00",str(n),m))
 cli=app.app.test_client();assert cli.post("/api/entrar",json=dict(nome="Master Prévia QA",senha="1234")).status_code==200
 def estado(tipo):return cli.get("/api/saidas/"+tipo).json
 def encerrar(tipo):
  d=estado(tipo);r=cli.post("/api/saidas/"+tipo,json=dict(acao="encerrar",id=d["id"],rev=d["rev"]));assert r.ok if hasattr(r,"ok") else r.status_code==200,r.json
 srv=make_server("127.0.0.1",0,app.app,threaded=True);Thread(target=srv.serve_forever,daemon=True).start()
 url=f"http://127.0.0.1:{srv.server_port}"
 try:
  with sync_playwright() as pw:
   br=pw.chromium.launch(channel="msedge",headless=True)
   for w in (320,390,1024):
    cx=br.new_context(viewport=dict(width=w,height=850),service_workers="block")
    cx.add_init_script("""(()=>{const f=fetch.bind(window);window.fetch=async(...args)=>{const [u,o]=args;if(typeof u==='string'&&u.startsWith('/api/saidas/')&&o?.method==='POST'&&JSON.parse(o.body||'{}').acao==='presenca'){await new Promise(r=>setTimeout(r,300));}return f(...args);};})()""")
    assert cx.request.post(url+"/api/entrar",data=dict(nome="Dirigente Prévia QA" if w==390 else "Master Prévia QA",senha="1234")).ok
    pg=cx.new_page();pg.set_default_timeout(12000);errs=[];pg.on("pageerror",lambda e:errs.append(str(e)));pg.goto(url)
    for tipo,pagina,botao,rotulo,gerar in [("designacao","designacao","#des-iniciar","Encerrar designação","Gerar designação"),("nc","nao-em-casa","#nc-abrir-presenca","Encerrar lista","Gerar listas")]:
     pg.locator('#tabs [data-p="'+pagina+'"]').click()
     btn=pg.locator(botao);expect(btn).to_have_text("Iniciar");btn.click();expect(btn).to_have_text(rotulo);expect(btn).to_be_enabled()
     card_presentes=pg.locator(".page:not([hidden]) [data-card-presentes]")
     expect(card_presentes).to_have_attribute("aria-label","Ver lista de presentes: 0 presentes")
     card_presentes.click()
     mod=pg.get_by_role("dialog",name="Presentes",exact=True);expect(mod).to_be_visible();expect(mod).to_contain_text("Nenhuma pessoa marcou presença.")
     pg.keyboard.press("Escape");expect(mod).not_to_be_visible()
     btn.evaluate("""e=>{window.qaMudancas=[];window.qaOb?.disconnect();window.qaOb=new MutationObserver(rs=>window.qaMudancas.push(...rs.map(r=>r.type==='attributes'?r.attributeName:r.type)));window.qaOb.observe(e,{attributes:true,attributeFilter:['hidden','disabled','class'],childList:true,characterData:true,subtree:true});}""")
     for uid in ids:
      c=pg.locator(f'.page:not([hidden]) [data-pres-id="{uid}"]')
      expect(c).to_be_visible()
      with pg.expect_response(lambda r:'/api/saidas/'+tipo in r.url and r.request.method=='POST' and r.request.post_data_json.get('acao')=='presenca'):
       c.check()
      expect(c).to_be_checked();expect(btn).to_be_enabled()
     assert set(estado(tipo)["turno"]["presentes"])==set(ids)
     def conferir_presentes():
      expect(card_presentes).to_have_attribute("aria-label","Ver lista de presentes: 4 presentes")
      antes=estado(tipo)["rev"]
      card_presentes.click();expect(mod).to_be_visible()
      expect(mod.locator(".saida-presentes-nomes li")).to_have_text(["Pessoa Qa "+k for k in "ABCD"])
      assert mod.evaluate("e=>e.getBoundingClientRect().width<=innerWidth && e.scrollWidth<=e.clientWidth+1")
      assert mod.get_by_role("button").count()==1
      mod.get_by_role("button",name="Fechar").click();expect(mod).not_to_be_visible()
      assert estado(tipo)["rev"]==antes
     conferir_presentes()
     assert pg.evaluate("window.qaMudancas")==[],("pisca presença",tipo,pg.evaluate("window.qaMudancas"))
     pg.get_by_role("button",name="Continuar",exact=True).click()
     conferir_presentes()
     if tipo=="nc":pg.locator("#nc-fluxo-limite").fill("1")
     else:pg.get_by_role("button",name="Somente duplas").click()
     pg.get_by_role("button",name=gerar,exact=True).click()
     sec=pg.locator(".page:not([hidden]) "+(".saida-previa-conferencia" if tipo=="designacao" else ".nc-previa-unificada"));expect(sec).to_be_visible();expect(sec.get_by_role("heading",name="Prévia das duplas" if tipo=="designacao" else "Prévia das listas",exact=True)).to_be_visible()
     cards=sec.locator(".saida-previa-grupo" if tipo=="designacao" else ".nc-previa-pessoa");expect(cards).to_have_count(2)
     conferir_presentes()
     expect(cards.first).to_be_visible();expect(cards.last).to_be_visible()
     antes=cards.locator("h4" if tipo=="designacao" else ".nc-previa-nome").all_text_contents()
     for nomes in antes:
      assert len(set(nomes.split(" | ")) & {"Pessoa Qa A","Pessoa Qa B"})==1,nomes
      assert len(set(nomes.split(" | ")) & {"Pessoa Qa C","Pessoa Qa D"})==1,nomes
     if tipo=="nc":
      assert pg.locator("#nc-app .saida-previa-conferencia").count()==0
      for c in cards.all():
       expect(c.locator(".nc-previa-quantidade")).to_have_attribute("aria-label","1 casa")
       assert c.locator("summary").evaluate("e=>{const a=e.querySelector('.nc-previa-nome').getBoundingClientRect(),b=e.querySelector('.nc-previa-quantidade').getBoundingClientRect(),p=e.querySelector('button').getBoundingClientRect();return a.right<=b.left+1&&b.right<=p.left+1&&p.width>=44&&p.height>=44}")
      cards.first.locator("summary").click();assert cards.first.evaluate("e=>e.open")
      r=cards.first.locator("select").first;r.select_option("retirar")
      expect(cards.first.locator(".nc-previa-quantidade")).to_have_attribute("aria-label","0 casas")
      expect(sec.locator('select[aria-label^="Devolver"]')).to_have_count(1)
      assert cards.first.locator("summary").evaluate("e=>{const b=e.querySelector('button').getBoundingClientRect(),n=e.querySelector('.nc-previa-nome').getBoundingClientRect();return Math.abs(b.top+b.height/2-n.top-n.height/2)<8}")
     if w==390 and Path(".qa-venv").is_dir():sec.screenshot(path=f".qa-venv/v202-{tipo}-previa.png")
     cards.first.locator("[data-par-editar]" if tipo=="designacao" else "[data-nc-editar-dupla]").click()
     editor=sec if tipo=="designacao" else pg.get_by_role("dialog",name="Editar dupla");novo=editor.locator("[data-par-novo]");expect(novo).to_be_visible();assert novo.locator("option").count()>1
     novo.select_option(index=1);editor.get_by_role("button",name="Trocar os dois").click()
     conf=pg.get_by_role("dialog",name="Confirmar troca?")
     if tipo=="nc":
      expect(conf).to_contain_text("endereços movidos ou retirados manualmente")
      conf.get_by_role("button",name="Fechar").click();expect(conf).not_to_be_visible()
      expect(cards.first.locator(".nc-previa-quantidade")).to_have_attribute("aria-label","0 casas")
      expect(sec.locator('select[aria-label^="Devolver"]')).to_have_count(1)
      editor.get_by_role("button",name="Trocar os dois").click();expect(conf).to_contain_text("endereços movidos ou retirados manualmente")
     conf.get_by_role("button",name="Trocar",exact=True).click()
     if tipo=="nc":
      expect(editor).not_to_be_visible();expect(sec.locator('select[aria-label^="Devolver"]')).to_have_count(0)
     expect(cards.first.locator("h4" if tipo=="designacao" else ".nc-previa-nome")).not_to_have_text(antes[0])
     depois=cards.locator("h4" if tipo=="designacao" else ".nc-previa-nome").all_text_contents();assert depois!=antes and set(" | ".join(depois).split(" | "))==set(" | ".join(antes).split(" | "))
     assert not estado(tipo)["turno"].get("recebidas")
     if tipo=="designacao":
      assert len(estado(tipo)["turno"]["grupos"])==2
     else:
      expect(pg.get_by_text("Prévia das listas",exact=True)).to_be_visible()
      assert not estado(tipo)["turno"]["grupos"]
     encerrar(tipo)
    assert not errs,errs
    cx.close()
   br.close()
 finally:srv.shutdown()
print("PRESENCA_SEM_PISCAR_PREVIA_TROCA_NC_DESIGNACAO_320_390_1024_OK")
