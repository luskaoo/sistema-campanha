"""Regression: the shared Iniciar/Encerrar button stays stable during delayed read-only polls."""
import os,tempfile
from pathlib import Path
from contextlib import closing
from threading import Thread
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
with tempfile.TemporaryDirectory() as td:
 os.environ['DB_PATH']=str(Path(td)/'qa.db')
 import app,designacao
 m=app.salvar_usuario('Master Ronda QA','','1234','master',1)
 with closing(app.db()) as c,c:
  c.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?",(m['id'],))
  designacao.salvar(c,'saida_classificacao:'+str(m['id']),dict(grupo='H',faixa='Adulto'))
 cli=app.app.test_client()
 assert cli.post('/api/entrar',json=dict(nome='Master Ronda QA',senha='1234')).status_code==200
 srv=make_server('127.0.0.1',0,app.app,threaded=True)
 Thread(target=srv.serve_forever,daemon=True).start()
 url=f'http://127.0.0.1:{srv.server_port}'
 def acao(tipo,acao):
  d=cli.get('/api/saidas/'+tipo).json
  r=cli.post('/api/saidas/'+tipo,json=dict(acao=acao,id=d['id'],rev=d['rev']))
  assert r.status_code==200,r.json
 try:
  with sync_playwright() as pw:
   br=pw.chromium.launch(channel='msedge',headless=True)
   cx=br.new_context(viewport=dict(width=390,height=850),is_mobile=True,has_touch=True,service_workers='block')
   cx.add_init_script("""(() => {
     const native=setInterval.bind(window);window.setInterval=(fn,ms,...args)=>native(fn,ms===12000?800:ms,...args);
     const f=fetch.bind(window);window.qaPollCount=0;
     window.fetch=async(...a)=>{
       const [url,opts]=a;
       if(window.qaDelay&&typeof url==='string'&&url==='/api/saidas/nc'&&(!opts?.method||opts.method==='GET')){
         window.qaPending=true;window.qaPollCount++;
         try { const res=await f(...a);await new Promise(r=>setTimeout(r,400));return res; }
         finally {window.qaPending=false;}
       }
       return f(...a);
     };
   })()""")
   assert cx.request.post(url+'/api/entrar',data=dict(nome='Master Ronda QA',senha='1234')).ok
   pg=cx.new_page();pg.set_default_timeout(10000)
   errors=[];pg.on('pageerror',lambda e:errors.append(str(e)))
   pg.goto(url);pg.locator('#tab-mais').click();pg.locator('#mais-abas [data-p="nao-em-casa"]').click()
   b=pg.locator('#nc-abrir-presenca');expect(b).to_have_text('Iniciar');expect(b).to_be_enabled()
   watch="""e=>{window.qaBtnChanges=[];window.qaBtnObserver?.disconnect();window.qaBtnObserver=new MutationObserver(rs=>window.qaBtnChanges.push(...rs.map(r=>r.type==='attributes'?r.attributeName:r.type)));window.qaBtnObserver.observe(e,{attributes:true,attributeFilter:['hidden','disabled','class'],childList:true,characterData:true,subtree:true});}"""
   b.evaluate(watch);pg.evaluate('window.qaDelay=true')
   pg.wait_for_function('window.qaPollCount>=3 && !window.qaPending')
   assert pg.evaluate('window.qaBtnChanges')==[],('closed poll blink',pg.evaluate('window.qaBtnChanges'))
   pg.wait_for_function('window.qaPending===true')
   # Even when a read is in flight, Iniciar remains tappable and cannot accidentally close a changed shift.
   expect(b).to_be_enabled();b.click();expect(b).to_have_text('Encerrar lista')
   assert cli.get('/api/saidas/nc').json['ativa']
   expect(b).to_be_enabled();b.evaluate(watch)
   pg.wait_for_function('window.qaPollCount>=6 && !window.qaPending')
   assert pg.evaluate('window.qaBtnChanges')==[],('active poll blink',pg.evaluate('window.qaBtnChanges'))
   pg.evaluate('window.qaDelay=false')
   b.click();pg.locator('dialog[open]').get_by_role('button',name='Encerrar',exact=True).click()
   expect(b).to_have_text('Iniciar')
   pg.locator('#tabs [data-p="designacao"]').click()
   d=pg.locator('#des-iniciar');expect(d).to_have_text('Iniciar');expect(d).to_be_visible();expect(d).to_be_enabled();d.evaluate(watch)
   # A change in the independent NC shift advances the shared version, refreshing Designação.
   acao('nc','iniciar');pg.wait_for_timeout(1750)
   assert pg.evaluate('window.qaBtnChanges')==[],('Designação rerender blink',pg.evaluate('window.qaBtnChanges'))
   expect(d).to_have_text('Iniciar')
   acao('nc','encerrar');assert not errors,errors
   cx.close();br.close()
 finally:srv.shutdown()
print('BOTAO_RONDA_SEM_PISCAR_E_CLIQUE_DURANTE_CONSULTA_OK')
