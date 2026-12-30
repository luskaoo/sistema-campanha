"""Visible validation/server errors and colored quick result filters, synthetic data only."""
import os,tempfile
from pathlib import Path
from contextlib import closing
from threading import Thread
from datetime import datetime,timezone,timedelta
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
with tempfile.TemporaryDirectory() as td:
 os.environ['DB_PATH']=str(Path(td)/'qa.db')
 import app,designacao
 def conta(nome,tipo,grupo,vinculo):
  u=app.salvar_usuario(nome,'','1234',tipo,1)
  with closing(app.db()) as c,c:
   c.execute("UPDATE usuarios SET vinculo=? WHERE id=?",(vinculo,u['id']))
   designacao.salvar(c,"saida_classificacao:"+str(u['id']),dict(grupo=grupo,faixa="Adulto"))
  return u['id']
 m=conta('Master Aviso QA','master','H','sarandi')
 h=conta('Convidado Aviso QA','publicador','H','fora')
 f=conta('Convidada Aviso QA','publicador','M','fora')
 hoje=datetime.now(timezone(timedelta(hours=-3))).date().isoformat()
 with closing(app.db()) as c,c:
  for r,n in [('nc','101'),('re','102'),('eb','103'),('conversa','104')]:
   c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
    VALUES(?,?,'QA','Rua Filtro Ficticia',?,?,?,1,1,?,1)""",(hoje,'09:00',n,r,int(r!='nc'),m))
 cli=app.app.test_client();assert cli.post('/api/entrar',json=dict(nome='Master Aviso QA',senha='1234')).status_code==200
 def saida(tipo,acao,**j):
  d=cli.get('/api/saidas/'+tipo).json
  r=cli.post('/api/saidas/'+tipo,json=dict(acao=acao,id=d['id'],rev=d['rev'],**j))
  assert r.status_code==200,r.json
 srv=make_server('127.0.0.1',0,app.app,threaded=True);Thread(target=srv.serve_forever,daemon=True).start()
 url=f'http://127.0.0.1:{srv.server_port}'
 try:
  with sync_playwright() as pw:
   br=pw.chromium.launch(channel='msedge',headless=True)
   for w in (320,390,1024):
    cx=br.new_context(viewport=dict(width=w,height=850),service_workers='block')
    assert cx.request.post(url+'/api/entrar',data=dict(nome='Master Aviso QA',senha='1234')).ok
    pg=cx.new_page();pg.set_default_timeout(12000);errs=[];pg.on('pageerror',lambda e:errs.append(str(e)))
    pg.goto(url)
    def ir(p):
     btn=pg.locator(f'#tabs [data-p="{p}"]')
     if btn.is_visible():btn.click()
     else:pg.locator('#tab-mais').click();pg.locator(f'#mais-abas [data-p="{p}"]').click()
    def local(btn,erro,trecho):
     expect(erro).to_be_visible();expect(erro).to_contain_text(trecho)
     assert erro.evaluate("e=>{const b=e.previousElementSibling,r=e.getBoundingClientRect(),q=b.getBoundingClientRect(); return r.top>=q.bottom-1&&r.top-q.bottom<18&&r.left>=b.parentElement.getBoundingClientRect().left-1&&r.right<=b.parentElement.getBoundingClientRect().right+1&&getComputedStyle(e).color==='rgb(141, 32, 43)' }")
     expect(btn).to_have_attribute('aria-describedby',erro.get_attribute('id'))
     assert erro.evaluate("e=>e.getBoundingClientRect().bottom<=document.querySelector('#tabs').getBoundingClientRect().top+2")
    # Real Designação: incompatible male/female guests, then valid spouse + rejected HTTP request.
    saida('designacao','iniciar')
    for i in [h,f]:saida('designacao','presenca',usuario=i,presente=True)
    ir('designacao');pg.get_by_role('button',name='Continuar',exact=True).click();pg.get_by_role('button',name='Somente duplas').click()
    b=pg.locator('#des-gerar-designacao');erro=pg.locator('#des-gerar-erro')
    b.click();local(b,erro,'sem vínculo de cônjuge')
    if w==390 and Path('.qa-venv').is_dir():erro.screenshot(path='.qa-venv/v196-designacao-erro.png')
    assert not cli.get('/api/saidas/designacao').json['turno']['grupos']
    pg.get_by_role('button',name='Voltar',exact=True).click()
    saida('designacao','casal',usuario=h,conjuge=f,anterior=None)
    pg.get_by_role('button',name='Atualizar',exact=True).click()
    pg.get_by_role('button',name='Continuar',exact=True).click()
    def rejeicao(route):
     j=route.request.post_data_json
     if route.request.method=='POST' and j and j.get('acao')=='previa':
      route.fulfill(status=409,json={'erro':'Limite alterado em outra tela. Confere a quadra.'})
     else:route.continue_()
    pg.route('**/api/saidas/designacao',rejeicao)
    b.click();local(b,erro,'Limite alterado em outra tela')
    pg.unroute('**/api/saidas/designacao',rejeicao)
    b.click();expect(pg.get_by_role('button',name='Enviar designações',exact=True)).to_be_visible()
    assert cli.get('/api/saidas/designacao').json['turno']['grupos']
    pg.locator('#des-iniciar').click();pg.get_by_role('button',name='Encerrar',exact=True).click()
    expect(pg.locator('#des-iniciar')).to_have_text('Iniciar')
    saida('designacao','casal',usuario=h,conjuge=None,anterior=f)
    # NC: both invalid limit and exact group error in same location.
    saida('nc','iniciar')
    for i in [h,f]:saida('nc','presenca',usuario=i,presente=True)
    ir('nao-em-casa');pg.get_by_role('button',name='Continuar',exact=True).click()
    b=pg.get_by_role('button',name='Gerar listas',exact=True);erro=pg.locator('#nc-erro-geracao')
    pg.locator('#nc-fluxo-limite').fill('0')
    b.click();local(b,erro,'limite de 1 a 80 casas')
    pg.locator('#nc-fluxo-limite').fill('20')
    b.click();local(b,erro,'sem vínculo de cônjuge')
    assert cli.get('/api/saidas/nc').json['turno']['grupos']==[]
    if w==390 and Path('.qa-venv').is_dir():erro.screenshot(path='.qa-venv/v196-nc-erro.png')
    pg.get_by_role('button',name='Voltar',exact=True).click()
    saida('nc','casal',usuario=h,conjuge=f,anterior=None)
    pg.get_by_role('button',name='Atualizar',exact=True).click()
    pg.get_by_role('button',name='Continuar',exact=True).click()
    def nc_rejeicao(route):
     route.fulfill(status=400,json={'erro':'Não existem casas disponíveis nesse território.'})
    pg.route('**/api/nao-em-casa/gerar',nc_rejeicao)
    b.click();local(b,erro,'Não existem casas disponíveis')
    pg.unroute('**/api/nao-em-casa/gerar',nc_rejeicao)
    b.click();expect(pg.get_by_text('Prévia das listas',exact=True)).to_be_visible()
    pg.locator('#nc-abrir-presenca').click();pg.locator('dialog[open]').get_by_role('button',name='Encerrar',exact=True).click()
    expect(pg.locator('#nc-abrir-presenca')).to_have_text('Iniciar')
    saida('nc','casal',usuario=h,conjuge=None,anterior=f)
    # Same quick controls move with Registros / Meus registros, using the native result filter.
    for painel in ('registros','meus'):
     ir(painel)
     filtros=pg.locator('#reg-resultados-rapidos');expect(filtros).to_be_visible()
     bs=filtros.locator('button');expect(bs).to_have_count(3)
     if w==390 and Path('.qa-venv').is_dir():filtros.screenshot(path=f'.qa-venv/v196-{painel}-filtros.png')
     assert filtros.evaluate("""e=>{const r=e.getBoundingClientRect(),q=document.querySelector('#busca').getBoundingClientRect();return r.top>=q.bottom&&r.top-q.bottom<30&&[...e.children].every(b=>b.getBoundingClientRect().height>=44)&&document.documentElement.scrollWidth<=innerWidth+1}""")
     assert bs.evaluate_all("""bs=>bs.every(b=>getComputedStyle(b).backgroundColor===getComputedStyle(b).getPropertyValue('--resultado-bg').trim()||getComputedStyle(b).color===({'nc':'rgb(138, 69, 0)','re':'rgb(86, 49, 130)','eb':'rgb(0, 112, 15)'}[b.dataset.resultado]))""")
     for r,num in [('nc','101'),('re','102'),('eb','103')]:
      sel=filtros.locator(f'[data-resultado="{r}"]')
      if painel=='registros':
       with pg.expect_response(lambda q:'/api/visitas?' in q.url and 'resultado='+r in q.url):sel.click()
       expect(pg.locator('#lista details.dia')).to_have_count(1)
       dia=pg.locator('#lista details.dia').first
       if not dia.evaluate('e=>e.open'):dia.locator(':scope > summary').click()
       for turno in dia.locator('details.reg-turno').all():
        if not turno.evaluate('e=>e.open'):turno.locator(':scope > summary').click()
      else:sel.click()
      expect(sel).to_have_attribute('aria-pressed','true')
      expect(pg.locator('#f-result')).to_have_value(r)
      expect(pg.locator('#lista .v2-card-registro').filter(has_text=num)).to_be_visible()
      assert pg.locator('#lista .v2-card-registro').count()==1
      assert filtros.locator('[aria-pressed=true]').count()==1
     # Tap again clears; search and advanced filter still synchronized.
     filtros.locator('[data-resultado="eb"]').click();expect(pg.locator('#f-result')).to_have_value('')
     assert filtros.locator('[aria-pressed=true]').count()==0
    assert not errs,errs
    cx.close()
   br.close()
 finally:srv.shutdown()
print("AVISO_GERAR_E_FILTROS_RAPIDOS_320_390_1024_OK")
