"""One start/close button, identical layout in both workflows. Synthetic DB only."""
import os,tempfile
from pathlib import Path
from contextlib import closing
from threading import Thread
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
with tempfile.TemporaryDirectory() as td:
 os.environ['DB_PATH']=str(Path(td)/'qa.db')
 import app,designacao
 m=app.salvar_usuario('Master Visual QA','','1234','master',1)
 p=app.salvar_usuario('Local Visual QA','','1234','publicador',1)
 guest=app.salvar_usuario('Convidado Visual QA','','1234','publicador',1)
 with closing(app.db()) as c,c:
  for u in (m,p,guest):designacao.salvar(c,'saida_classificacao:'+str(u['id']),dict(grupo='H',faixa='Adulto'))
  c.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id IN (?,?)",(m['id'],p['id']))
  c.execute("UPDATE usuarios SET vinculo='fora',chegada='2026-12-02',saida='2026-12-04' WHERE id=?",(guest['id'],))
 srv=make_server('127.0.0.1',0,app.app,threaded=True)
 Thread(target=srv.serve_forever,daemon=True).start()
 url=f'http://127.0.0.1:{srv.server_port}'
 try:
  with sync_playwright() as pw:
   br=pw.chromium.launch(channel='msedge',headless=True)
   for w in (320,390,1024):
    ctx=br.new_context(viewport=dict(width=w,height=850),service_workers='block')
    assert ctx.request.post(url+'/api/entrar',data=dict(nome='Master Visual QA',senha='1234')).ok
    pg=ctx.new_page();pg.set_default_timeout(10000);errors=[];pg.on('pageerror',lambda e:errors.append(str(e)))
    pg.goto(url)
    geometries=[]
    for panel,selector,label in [('designacao','#des-iniciar','Encerrar designação'),('nao-em-casa','#nc-abrir-presenca','Encerrar lista')]:
     if panel=='designacao':pg.locator('#tabs [data-p="designacao"]').click()
     else:pg.locator('#tab-mais').click();pg.locator('#mais-abas [data-p="nao-em-casa"]').click()
     btn=pg.locator(selector);expect(btn).to_have_text('Iniciar')
     expect(pg.locator(f'#{panel} .saida-presenca-fechada')).to_be_visible()
     expect(pg.locator(f'#{panel} .des-topo-acoes button:visible')).to_have_count(2)
     assert pg.locator(f'#{panel}>.saida-turno-botao').count()==1
     assert btn.evaluate("e=>getComputedStyle(e).backgroundColor==='rgb(33, 107, 67)'")
     pg.evaluate("document.fonts.ready")
     pg.wait_for_timeout(500)
     geometry=btn.evaluate("""b=>{const r=b.getBoundingClientRect(),h=b.previousElementSibling.getBoundingClientRect(),c=b.parentElement.querySelector('.saida-presenca-fechada').getBoundingClientRect();return [r.width,r.height,r.top-h.bottom,c.width,c.height,c.top-r.bottom]}""")
     geometries.append(geometry)
     if w==390 and Path('.qa-venv').is_dir():pg.screenshot(path=f'.qa-venv/v194-{panel}-fechada.png')
     btn.click();expect(btn).to_have_text(label)
     assert btn.evaluate("e=>getComputedStyle(e).backgroundColor==='rgb(161, 34, 44)'")
     expect(pg.locator(f'#{panel} [data-pres-toggle]:visible')).to_be_visible()
     if w==390 and Path('.qa-venv').is_dir():pg.screenshot(path=f'.qa-venv/v194-{panel}-aberta.png')
     if panel=='nao-em-casa':
      local=pg.locator(f'[data-pres-id="{p["id"]}"]');local.check();expect(local).to_be_checked()
      cal=pg.locator('#nc-datas');expect(cal).to_be_visible()
      # Date choice remains available after opening; selected participants stay selected.
      cal.locator('summary').click()
      pg.get_by_role('button',name='Todas as datas',exact=True).click()
      expect(pg.locator(f'[data-pres-id="{guest["id"]}"]')).to_be_visible()
      expect(local).to_be_checked()
     btn.click()
     # Cancel proves first click never closes a real shift silently.
     if panel=='designacao':pg.locator('#excluir-x:visible, #excluir-voltar:visible').click()
     else:pg.locator('dialog[open]').get_by_role('button',name='Fechar').click()
     expect(btn).to_have_text(label)
     btn.click()
     if panel=='designacao':pg.get_by_role('button',name='Encerrar',exact=True).click()
     else:pg.locator('dialog[open]').get_by_role('button',name='Encerrar',exact=True).click()
     expect(btn).to_have_text('Iniciar')
     assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
    print('MATCH_UI',w,geometries,'errors',errors,flush=True)
    assert not errors,errors
    assert max(abs(a-b) for a,b in zip(*geometries))<2,geometries
    ctx.close()
   br.close()
 finally:srv.shutdown()
print('UI_COMBINADA_CALENDARIO_OK')
