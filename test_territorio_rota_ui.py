import os,tempfile,threading,sqlite3,json
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright,expect
from werkzeug.serving import make_server
from urllib.parse import urlparse,parse_qs
root=Path(tempfile.mkdtemp(prefix="geo-rota-ui-"));os.environ["DB_PATH"]=str(root/"teste.db")
import app
app.salvar_usuario("Master Geo UI","","1234","master",1)
app.salvar_usuario("Publicador Geo UI","","1234","publicador",1)
x,y=app.projetar_poa(-30.0276,-51.2287)
folder=Path(app.pasta_mapas(1));folder.mkdir(parents=True,exist_ok=True)
for n in (7,8):Image.new('RGB',(800,500),'#a45c24').save(folder/f'{n}.img',format='PNG')
def quad(cx):return {"type":"Polygon","coordinates":[[[cx-20,y-20],[cx+20,y-20],[cx+20,y+20],[cx-20,y+20],[cx-20,y-20]]]}
territorios=[{"numero":n,"geometria":quad(cx),"bbox":[cx-20,y-20,cx+20,y+20],"rotulo":[cx,y],"revisar":n==7} for n,cx in [(7,x),(8,x+100)]]
rasc={"versao":1,"congregacao":1,"status":"rascunho_nao_homologado","bbox":[x-50,y-60,x+150,y+60],"territorios":territorios,"conflitos_sem_atribuicao":{"type":"GeometryCollection","geometries":[]},"contorno_indicativo":quad(x)}
(folder/'rascunho-dinamico.json').write_text(json.dumps(rasc),encoding='utf-8')
with sqlite3.connect(app.base_ruas_poa()) as c:
 c.executescript('CREATE TABLE ruas(id INTEGER PRIMARY KEY,nome TEXT); CREATE TABLE pontos(id INTEGER PRIMARY KEY,rua INTEGER,ax,ay,bx,by); CREATE VIRTUAL TABLE trechos USING rtree(id,xmin,xmax,ymin,ymax);')
 c.execute('INSERT INTO ruas VALUES(1,?)',('Rua Ficticia',));c.execute('INSERT INTO pontos VALUES(1,1,?,?,?,?)',(x-20,y,x+120,y));c.execute('INSERT INTO trechos VALUES(1,?,?,?,?)',(x-20,x+120,y,y))
with sqlite3.connect(app.base_ruas_poa()) as c:
 c.execute("INSERT INTO ruas VALUES(2,'Rua Vertical Teste')")
 c.execute("INSERT INTO pontos VALUES(2,2,?,?,?,?)",(x+106,y-18,x+106,y+18))
 c.execute("INSERT INTO trechos VALUES(2,?,?,?,?)",(x+106,x+106,y-18,y+18))
server=make_server('127.0.0.1',0,app.app,threaded=True);threading.Thread(target=server.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{server.server_port}'
try:
 with sync_playwright() as p:
  b=p.chromium.launch(channel='msedge',headless=True)
  for w in (320,390,1024,1920):
   c=b.new_context(viewport={'width':w,'height':844},is_mobile=w<600,has_touch=w<600,service_workers='block');assert c.request.post(url+'/api/entrar',data={'nome':'Master Geo UI','senha':'1234'}).ok
   if c.request.get(url+"/api/territorios/1/7/quadras").json()["quantidade"] is None:assert c.request.put(url+"/api/territorios/1/7/quadras",data={"quantidade":4,"anterior":None}).ok
   pg=c.new_page();errors=[];pg.on('pageerror',lambda e:errors.append(str(e)))
   def atividade(route):
    r=route.fetch();dados=r.json();dados["atividade"]={"7":15,"8":None};route.fulfill(response=r,json=dados)
   c.route("**/api/territorios?atividade=1",atividade)
   pg.goto(url);pg.locator('#tab-mais').click();pg.locator('#mais-abas [data-p=territorios]').click()
   tile=pg.locator('#mapas-lista [data-numero="7"]')
   expect(tile.locator(".mapa-detalhe")).to_have_text("15 dias* | 4Q")
   pg.locator('#mapas-trabalho').click();dlg=pg.locator('#territorio-trabalho-dialogo');expect(dlg).to_be_visible()
   assert dlg.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
   expect(dlg.locator('input[type=checkbox]:checked')).to_have_count(0)
   dlg.locator('input[value="7"]').check()
   expect(dlg.locator('input[value="7"]')).to_be_checked()
   dlg.get_by_role('button',name='Fechar').click();expect(dlg).to_have_count(0)
   assert c.request.get(url+'/api/territorios?atividade=1').json()['trabalho_confirmado']=={}
   expect(tile).to_have_attribute("data-revisar","1")
   expect(pg.locator('#mapas-lista [data-numero="8"] .mapa-detalhe')).to_have_text("Sem registro | —Q")
   assert tile.evaluate("el=>{const r=el.getBoundingClientRect(),c=getComputedStyle(el),f=el.querySelector('.mapa-detalhe').getBoundingClientRect();return Math.abs(r.width-r.height)<2 && parseFloat(c.borderTopLeftRadius)>4 && parseFloat(c.borderTopLeftRadius)<r.width/2 && f.bottom<=r.bottom && el.scrollWidth<=el.clientWidth+1 && c.outlineStyle==='dashed'}")
   assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
   pg.locator('#mapas-geral').click();expect(pg.locator('#geo-dialogo')).to_be_visible();expect(pg.locator('[data-geo-rota]')).to_have_count(2)
   a=pg.locator('[data-geo-rota="7"]');href=a.get_attribute('href');q=parse_qs(urlparse(href).query);assert urlparse(href).netloc=='www.google.com' and q['travelmode']==['walking'] and q['destination']==['-30.0276,-51.2287'] and 'origin' not in q
   # A real tap must trigger the anchor rather than the polygon drag/select handler. Block the external navigation in QA.
   pg.evaluate("document.addEventListener('click',e=>{const a=e.target.closest('[data-geo-rota]');if(a){e.preventDefault();window.lastRota=a.getAttribute('href')}})")
   if w<600:a.tap()
   else:a.click()
   assert pg.evaluate('window.lastRota')==href
   expect(pg.locator('#geo-territorio')).to_have_value('')
   expect(pg.locator('#geo-rota-escolher')).to_be_visible()
   pg.screenshot(path=f'.qa-venv/geo-geral-{w}.png')
   pg.locator('#geo-territorio').select_option('8');expect(pg.locator('#geo-rota')).to_be_visible();expect(pg.locator('[data-geo-rota]')).to_have_count(1)
   assert pg.locator('#geo-rota').get_attribute('href')==pg.locator('[data-geo-rota="8"]').get_attribute('href')
   vertical=pg.locator('#geo-rotulos > text').filter(has_text=__import__('re').compile('^Rua Vertical Teste$'))
   expect(vertical).to_have_count(1)
   ang=float(vertical.get_attribute('transform').split('(')[1].split()[0])
   assert abs(abs(ang)-90)<1,ang
   assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
   pg.locator('#geo-fechar').click();pg.locator('#mapas-lista [data-numero="7"]').click();expect(pg.locator('#geo-rota')).to_be_visible();assert pg.locator('#geo-rota').get_attribute('href')==href
   pg.screenshot(path=f'.qa-venv/geo-individual-{w}.png')
   limites=pg.locator('#geo-limites');expect(limites).to_be_visible();expect(limites).to_have_text('Confirmar limites')
   limites.click();expect(pg.locator('#excluir')).to_be_visible();pg.locator('#excluir-ok').click()
   expect(limites).to_have_text('Reabrir revisão dos limites');expect(tile).not_to_have_attribute('data-revisar','1')
   expect(pg.locator('#geo-poligonos [data-territorio="7"]')).to_have_attribute('data-revisar','0')
   for selector in ('#geo-rota','#geo-fechar','#geo-menos','#geo-mais','#geo-geral','#geo-original'):
    control=pg.locator(selector);expect(control).to_be_visible();assert control.locator('svg').count()==1 and control.get_attribute('aria-label')
    assert control.evaluate('el=>{const r=el.getBoundingClientRect();return r.width>=43 && r.height>=43 && r.left>=0 && r.right<=innerWidth+1}')
   assert pg.locator('#geo-svg').evaluate('el=>el.getBoundingClientRect().height>innerHeight*.5')

   assert pg.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
   limites.click();pg.locator('#excluir-ok').click();expect(limites).to_have_text('Confirmar limites')
   expect(tile).to_have_attribute('data-revisar','1');expect(pg.locator('#geo-poligonos [data-territorio="7"]')).to_have_attribute('data-revisar','1')

   cfg=pg.locator("#geo-quadras-config")
   cfg.get_by_role("button",name="Editar quantidade de quadras").click()
   cfg.get_by_label("Quantidade de quadras",exact=True).fill("5")
   cfg.get_by_role("button",name="Salvar",exact=True).click()
   expect(tile.locator(".mapa-detalhe")).to_have_text("15 dias* | 5Q")
   expect(tile).to_have_attribute("aria-label",__import__("re").compile("5 quadras"))
   expect(tile).to_have_attribute("data-revisar","1")
   assert c.request.get(url+"/api/territorios/1/7/quadras").json()["quantidade"]==5
   pg.locator('#geo-original').click();expect(pg.locator('#mapa-dialogo')).to_be_visible();expect(pg.locator('#mapa-rota')).to_be_visible();assert pg.locator('#mapa-rota').get_attribute('href')==href
   img=pg.locator('#mapa-imagem');expect(img).to_be_visible();expect(pg.locator('#mapa-ajustar')).to_be_enabled()
   def mapa_visivel():
    return pg.evaluate("""()=>{const d=document.querySelector('#mapa-dialogo').getBoundingClientRect(),t=document.querySelector('#mapa-tela').getBoundingClientRect(),i=document.querySelector('#mapa-imagem'),r=i.getBoundingClientRect(),a=document.querySelector('.mapa-acoes').getBoundingClientRect(); return i.naturalWidth===800 && t.height>160 && r.width>100 && r.height>100 && r.top>=t.top-1 && r.bottom<=t.bottom+1 && Math.abs((d.left+d.right)/2-innerWidth/2)<2 && a.bottom<=innerHeight+1 && t.bottom<=a.top+1}""")
   assert mapa_visivel(), 'Original card has no visible image area or is not centered'
   cfg=pg.locator("#mapa-quadras-config")
   cfg.get_by_role("button",name="Editar quantidade de quadras").click()
   cfg.get_by_label("Quantidade de quadras",exact=True).fill("4")
   cfg.get_by_role("button",name="Salvar",exact=True).click()
   expect(tile.locator(".mapa-detalhe")).to_have_text("15 dias* | 4Q")
   assert mapa_visivel()
   for selector in ('#mapa-menos','#mapa-mais','#mapa-girar','#mapa-ajustar','#mapa-compartilhar','#mapa-situacao','#mapa-rota','.mapa-barra form button'):
    control=pg.locator(selector);expect(control).to_be_visible();assert control.locator('svg').count()==1 and control.get_attribute('aria-label')
    assert control.evaluate('el=>{const r=el.getBoundingClientRect();return r.width>=43 && r.height>=43 && r.left>=0 && r.right<=innerWidth+1}')
   transform=img.evaluate('el=>el.style.transform');pg.locator('#mapa-mais').click();assert img.evaluate('el=>el.style.transform')!=transform
   pg.locator('#mapa-girar').click();assert 'rotate(1.570' in img.evaluate('el=>el.style.transform')
   pg.locator('#mapa-ajustar').click();assert mapa_visivel()
   pg.screenshot(path=f'.qa-venv/geo-original-{w}.png')
   assert c.request.get(url+"/api/territorios/1/7/quadras").json()["quantidade"]==4
   pg.locator('.mapa-barra form button').click();expect(pg.locator('#mapa-dialogo')).not_to_be_visible();expect(pg.locator('#geo-dialogo')).to_be_visible();expect(pg.locator('#geo-territorio')).to_have_value('7')
   pg.locator('#geo-original').click();expect(pg.locator('#mapa-dialogo')).to_be_visible();pg.keyboard.press('Escape');expect(pg.locator('#mapa-dialogo')).not_to_be_visible();expect(pg.locator('#geo-dialogo')).to_be_visible()
   expect(pg.locator('#geo-ruas')).to_have_attribute('mask','url(#geo-ruas-exteriores)')
   expect(pg.locator('#geo-defs mask path')).to_have_count(2)
   expect(pg.locator('.geo-contorno-geral')).not_to_be_visible()
   pg.locator('#geo-editar-quadras').click();ed=pg.locator('#geo-editor-quadras');expect(ed).to_be_visible();expect(ed.locator('[data-editor-quadra]')).to_have_count(1)
   ed.get_by_role('button',name='Dividir',exact=True).click();ed.locator('[data-editor-quadra="1"]').click()
   for xxx in (x-15,x+15):
    pos=ed.locator('#geo-editor-svg').evaluate('(el,p)=>{const a=new DOMPoint(p[0],-p[1]).matrixTransform(el.getScreenCTM());const r=el.getBoundingClientRect();return {x:a.x-r.left,y:a.y-r.top}}',[xxx,y]);ed.locator('#geo-editor-svg').click(position=pos)
   expect(ed.locator('[data-editor-quadra]')).to_have_count(2);assert c.request.get(url+"/api/territorios/1/7/quadras").json()["quantidade"]==4
   ed.get_by_role('button',name='Salvar quadras',exact=True).click();pg.locator('#excluir-ok').click();expect(ed).not_to_be_visible();expect(tile.locator('.mapa-detalhe')).to_have_text('15 dias* | 2Q')
   pg.locator('#geo-editar-quadras').click();expect(ed.locator('[data-editor-quadra]')).to_have_count(2)
   ed.get_by_role('button',name='Unir',exact=True).click();ed.locator('[data-editor-quadra="1"]').click();ed.locator('[data-editor-quadra="2"]').click();ed.get_by_role('button',name='Unir',exact=True).click();expect(ed.locator('[data-editor-quadra]')).to_have_count(1)
   ed.get_by_role('button',name='Salvar quadras',exact=True).click();pg.locator('#excluir-ok').click();expect(ed).not_to_be_visible();expect(tile.locator('.mapa-detalhe')).to_have_text('15 dias* | 1Q')
   assert c.request.put(url+"/api/territorios/1/7/quadras",data={"quantidade":4,"anterior":1}).ok
   assert not errors,errors;c.close()
  b.close()
finally:server.shutdown()
print('ROTA_MAPAS_GERAL_INDIVIDUAL_MOBILE_OK',flush=True)