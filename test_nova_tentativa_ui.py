"""Regression in Meus registros, isolated synthetic records, browser + real local API."""
import os, subprocess
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from werkzeug.serving import make_server

def run():
    with TemporaryDirectory(prefix="anotar-nova-tentativa-") as td:
        os.environ["DB_PATH"]=str(Path(td)/"test.sqlite")
        import app
        p=app.salvar_usuario("Pessoa QA","","1234","publicador",1)
        t=datetime.now(timezone(timedelta(hours=-3)))-timedelta(hours=3)
        with closing(app.db()) as db,db:
            for n in (991,992,993,994,995):
                db.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""",(t.date().isoformat(),t.strftime("%H:%M"),"Pessoa QA","Rua Teste Botao",str(n),"nc",0,"1",1,p["id"],1))
        server=make_server("127.0.0.1",0,app.app,threaded=True)
        Thread(target=server.serve_forever,daemon=True).start()
        env={**os.environ,"TEST_BASE":f"http://127.0.0.1:{server.server_port}"}
        try:
            subprocess.run(["node","-e",JS],env=env,check=True,timeout=120)
        finally:
            server.shutdown()

JS=r"""
const {chromium,devices}=require('playwright'),assert=require('node:assert/strict');
(async()=>{
const base=process.env.TEST_BASE,b=await chromium.launch({channel:'msedge',headless:true});
try{
for(const [width,n,result] of [[320,991,'nc'],[390,992,'conversa'],[390,993,'re'],[390,994,'eb'],[390,995,'nao_visitar']]){
 const ctx=await b.newContext({...devices['iPhone 13'],viewport:{width,height:780},serviceWorkers:'block'});
 await ctx.addInitScript(()=>{Object.defineProperty(navigator,'standalone',{value:true});localStorage.setItem('anotar-localizacao-orientada-v1','1')});
 await ctx.route('**/*',r=>r.request().url().startsWith(base)?r.continue():r.abort());
 const p=await ctx.newPage();const errors=[];p.on('pageerror',e=>errors.push(String(e)));
 await p.goto(base,{waitUntil:'domcontentloaded'});
 assert(await p.evaluate(async()=> (await fetch('/api/entrar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nome:'Pessoa QA',senha:'1234'})})).ok));
 await p.goto(base+'/?qa=retry#meus',{waitUntil:'domcontentloaded'});
 await p.locator('#tabs').waitFor({state:'visible'}); const tab=p.locator('#tabs [data-p="meus"]');if(await tab.isVisible())await tab.click();else{await p.locator('#tab-mais').click();await p.locator('#mais-abas [data-p="meus"]').click()}
 const card=p.locator('#lista .v2-card-registro').filter({hasText:'Rua Teste Botao, '+n});
 await card.getByRole('button',{name:'Tentar novamente'}).click({timeout:10000});
 const d=p.locator('#ficha'),g=d.locator('#v2-nc-pessoal-resultado'),save=d.getByRole('button',{name:'Registrar tentativa'}),btn=r=>g.locator('button[data-resultado="'+r+'"]');
 assert.equal(await g.locator('button').count(),5);
 assert.equal(await d.locator('select').count(),0);
 assert.deepEqual(await g.locator('button').evaluateAll(bs=>bs.map(x=>x.dataset.resultado)),['nc','conversa','re','eb','nao_visitar']);
 await d.evaluate(e=>Promise.all(e.getAnimations({subtree:true}).map(a=>a.finished.catch(()=>{})))); assert(await g.evaluate(e=>Array.from(e.children).every(x=>{const b=x.getBoundingClientRect(),g=e.getBoundingClientRect();return b.height>=44&&b.left>=g.left-1&&b.right<=g.right+1&&b.width>0})));
 const cores=await g.locator('button').evaluateAll(bs=>bs.map(x=>[getComputedStyle(x).backgroundColor,getComputedStyle(x).color]));
 assert.equal(cores[1][0],'rgb(230, 240, 251)');
 await save.click();assert((await d.locator('.msg').innerText()).includes('Escolha'));
 await btn('re').click();assert(await d.locator('#v2-nc-pessoal-nome').isVisible());await d.locator('#v2-nc-pessoal-nome').fill('Morador ficticio');
 await save.click();assert((await d.locator('.msg').innerText()).includes('Confirme'));
 await btn('nc').click();assert(!(await d.locator('#v2-nc-pessoal-nome').isVisible()));assert.equal(await d.locator('#v2-nc-pessoal-nome').inputValue(),'');
 await btn(result).click();assert.equal(await btn(result).getAttribute('aria-pressed'),'true');assert.equal(await g.locator('[aria-pressed=true]').count(),1);
 const res=await Promise.all([p.waitForResponse(r=>r.url().endsWith('/api/visitas')&&r.request().method()==='POST'),save.click()]);
 assert.equal(res[0].status(),201);const data=res[0].request().postDataJSON();assert.equal(data.resultado,result);assert.equal(data.estudo_aceito,result==='eb');assert.equal(data.tentar_nc_pessoal,true);
 await d.waitFor({state:'hidden'});assert.deepEqual(errors,[]);
 console.log('NOVA_TENTATIVA_OK',width,result);
 await ctx.close();
}
}finally{await b.close()}
})().catch(e=>{console.error(e);process.exit(1)})
"""
if __name__=="__main__":run()

