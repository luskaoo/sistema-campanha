"""Alphabetical More menu and the NC leadership default, synthetic database only."""
import os,tempfile
from pathlib import Path
from threading import Thread
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
with tempfile.TemporaryDirectory() as td:
 os.environ["DB_PATH"]=str(Path(td)/"qa.db")
 import app
 for role in ["master","admin","dirigente","publicador"]:
  app.salvar_usuario("Pessoa "+role+" QA","","1234",role,1)
 srv=make_server("127.0.0.1",0,app.app,threaded=True);Thread(target=srv.serve_forever,daemon=True).start()
 url=f"http://127.0.0.1:{srv.server_port}"
 try:
  with sync_playwright() as pw:
   br=pw.chromium.launch(channel="msedge",headless=True)
   for w in (320,390,1024):
    for role in ("master","admin","dirigente","publicador"):
     ctx=br.new_context(viewport=dict(width=w,height=850),service_workers="block")
     assert ctx.request.post(url+"/api/entrar",data=dict(nome="Pessoa "+role+" QA",senha="1234")).ok
     pg=ctx.new_page();pg.set_default_timeout(12000);errs=[];pg.on("pageerror",lambda e:errs.append(str(e)))
     pg.goto(url)
     pg.locator("#tab-mais").click()
     menu=pg.locator("#mais-abas");expect(menu).to_be_visible()
     assert menu.evaluate('''e=>{const a=[...e.querySelectorAll("button:not([hidden])")],n=a.map(b=>b.querySelector("span").textContent.trim());return n.join("|")===[...n].sort((a,b)=>a.localeCompare(b,"pt-BR",{sensitivity:"base",numeric:true})).join("|")&&a.every((b,i)=>i===0||b.getBoundingClientRect().top>=a[i-1].getBoundingClientRect().bottom-1)}''')
     expect(menu.locator("#sair")).to_be_visible()
     expect(menu.locator('[data-p="nc-piloto"]')).to_be_hidden();expect(menu.locator('[data-p="designacao-piloto"]')).to_be_hidden()
     expect(pg.locator('#tabs [data-p="designacao"]')).to_be_visible()
     assert pg.locator("#tabs .tab:visible").evaluate_all("xs=>xs.map(x=>x.dataset.p||'mais')")==["registrar","meus" if role=="publicador" else "registros","designacao","nao-em-casa","mais"]
     assert pg.locator("#tabs .tab:visible").evaluate_all("xs=>xs.every(x=>{const r=x.getBoundingClientRect();return r.width>=44&&r.height>=44&&x.scrollWidth<=x.clientWidth+1})")
     if w==390 and role=="dirigente" and Path(".qa-venv").is_dir():menu.screenshot(path=".qa-venv/v198-menu.png")
     expect(menu.locator('[data-p="nao-em-casa"]')).to_be_hidden()
     pg.locator('#tabs [data-p="nao-em-casa"]').click()
     expect(pg.locator('#tabs [data-p="nao-em-casa"]')).to_have_attribute("aria-current","page")
     pg.wait_for_function("""()=>{const e=document.querySelector('#tabs'),c=getComputedStyle(e,'::before'),r=e.getBoundingClientRect(),b=e.querySelector('[data-p="nao-em-casa"]').getBoundingClientRect(),m=new DOMMatrixReadOnly(c.transform);return Math.abs(r.left+parseFloat(c.left)+m.m41-b.left)<2&&Math.abs(parseFloat(c.width)-b.width)<2}""")
     if w in (320,390) and role=="publicador" and Path(".qa-venv").is_dir():pg.locator("#tabs").screenshot(path=f".qa-venv/v199-rodape-{w}.png")
     inicio=pg.locator("#nc-abrir-presenca")
     if role=="publicador":
      expect(inicio).to_be_hidden();expect(pg.get_by_role("button",name="Gerenciar listas")).to_have_count(0);expect(pg.get_by_text("Nenhuma saída de duplas ativa.")).to_be_visible()
     else:
      expect(pg.get_by_role("button",name="Gerenciar listas")).to_have_attribute("aria-pressed","true")
      expect(inicio).to_be_visible();expect(inicio).to_have_text("Iniciar")
      inicio.click();expect(inicio).to_have_text("Encerrar lista")
      pg.get_by_role("button",name="Minhas listas",exact=True).click();expect(inicio).to_be_hidden()
      pg.get_by_role("button",name="Gerenciar listas",exact=True).click();expect(inicio).to_have_text("Encerrar lista")
      inicio.click();pg.locator("dialog[open]").get_by_role("button",name="Encerrar",exact=True).click();expect(inicio).to_have_text("Iniciar")
     assert not errs,errs
     ctx.close()
   br.close()
 finally:srv.shutdown()
print("MAIS_ALFABETICO_NC_LIDERANCA_4_PERFIS_320_390_1024_OK")
