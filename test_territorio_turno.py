"""Correção por turno e memória de endereços em banco exclusivamente fictício."""
import os,tempfile,json,hashlib
from contextlib import closing
from pathlib import Path
from PIL import Image
root=Path(tempfile.mkdtemp(prefix="territorio-turno-qa-"));os.environ["DB_PATH"]=str(root/"dados.db")
import app
from datetime import date,timedelta
hoje=app.hoje_pt();ontem=(date.fromisoformat(hoje)-timedelta(days=1)).isoformat()
def conta(nome,tipo):
    u=app.salvar_usuario(nome,"","1234",tipo,1);cl=app.app.test_client();assert cl.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200;return cl,u["id"]
m,_=conta("Master Turno Geo","master");d,_=conta("Dirigente Turno Geo","dirigente");p,uid=conta("Fabio Teste Geo","publicador");p2,uid2=conta("Outro Teste Geo","publicador")
folder=Path(app.pasta_mapas(1));folder.mkdir(parents=True,exist_ok=True);Image.new("RGB",(40,40),"white").save(folder/"12.img",format="PNG")
x,y=app.projetar_poa(-30.0276,-51.2287);geo={"type":"Polygon","coordinates":[[[x-70,y-70],[x+70,y-70],[x+70,y+70],[x-70,y+70],[x-70,y-70]]]};t={"numero":12,"geometria":geo,"bbox":[x-70,y-70,x+70,y+70],"rotulo":[x,y],"revisar":False,"hash_cartao":hashlib.sha256((folder/"12.img").read_bytes()).hexdigest()}
vizinho={"numero":13,"geometria":{"type":"Polygon","coordinates":[[[x+75,y-60],[x+140,y-60],[x+140,y+60],[x+75,y+60],[x+75,y-60]]]},"bbox":[x+75,y-60,x+140,y+60],"rotulo":[x+105,y],"revisar":True}
(folder/"rascunho-dinamico.json").write_text(json.dumps({"versao":1,"congregacao":1,"status":"rascunho_nao_homologado","bbox":[x-70,y-70,x+140,y+70],"territorios":[t,vizinho],"contorno_indicativo":geo,"conflitos_sem_atribuicao":{"type":"GeometryCollection","geometries":[]}}))
# Simula pontos exatos IBGE: o desvio marginal fora do mapa não tem vizinho;
# o desvio em território vizinho ou grande distância deve permanecer pendente.
consultar_pontos=app.pontos_territorio_por_endereco
app.pontos_territorio_por_endereco=lambda rua,n: ({"20":[(x,y),(x+71.9,y)], "21":[(x,y),(x+77,y)], "22":[(x,y),(x-90,y)],"23":[(x,y-71.9)]}.get(str(n),[]) if rua=="Rua Teste" else consultar_pontos(rua,n))
with closing(app.db()) as c,c:
 def vi(n,terr="",data=hoje,hora="09:00",autor=uid):return c.execute("INSERT INTO visitas(data,hora,nome,endereco,numero,falou,obs,visita,usuario_id,congregacao_id,territorio,resultado) VALUES(?,?,?,?,?,0,'',1,?,1,?,'nc')",(data,hora,"Fabio Teste Geo" if autor==uid else "Outro Teste Geo","Rua Teste",str(n),autor,terr)).lastrowid
 ref=vi(1,"12");a=vi(2);b=vi(3);sn=vi("S/N");conflito=vi(4,"13");historico=vi(5,"13",data=ontem);pende_hist=vi(5);tarde=vi(6,hora="14:00");outro=vi(7,autor=uid2);antigo=vi(8,data=ontem);sem_hora=vi(9,hora="");marginal=vi(20);geo_vizinho=vi(21);geo_longe=vi(22);marginal_sem_interno=vi(23)
url=f"/api/visitas/{ref}/territorio-turno";assert p.get(url).status_code==403;assert p2.put(url,json={}).status_code==403
prev=m.get(url).json;assert prev["quantidade"]==5 and prev["conflitos"]==4 and prev["memorias"]==4,prev
assert {x["numero"] for x in prev["detalhes_conflitos"]}=={"4","5","21","22"},prev
assert next(x for x in prev["detalhes_conflitos"] if x["numero"]=="21")["motivo"]=="Referência geográfica divergente"
assert d.get(url).json["revisao"]==prev["revisao"]
assert m.put(url,json={"confirmar":True,"revisao":"invalida"}).status_code==409
with closing(app.db()) as c:assert c.execute("SELECT territorio FROM visitas WHERE id=?",(a,)).fetchone()[0]==""
assert d.put(url,json={"confirmar":True,"revisao":prev["revisao"]}).status_code==400
assert d.put(url,json={"confirmar":True,"revisao":prev["revisao"],"ids":[conflito]}).status_code==400
resp=d.put(url,json={"confirmar":True,"revisao":prev["revisao"],"ids":[a,b,sn,marginal,marginal_sem_interno]});assert resp.status_code==200 and resp.json["corrigidos"]==5 and resp.json["memorias"]==4,resp.json
with closing(app.db()) as c:
 for id in (a,b,sn,marginal,marginal_sem_interno):assert c.execute("SELECT territorio FROM visitas WHERE id=?",(id,)).fetchone()[0]=="12"
 for id in (pende_hist,tarde,outro,antigo,sem_hora,geo_vizinho,geo_longe):assert c.execute("SELECT territorio FROM visitas WHERE id=?",(id,)).fetchone()[0]==""
 assert c.execute("SELECT territorio FROM visitas WHERE id=?",(conflito,)).fetchone()[0]=="13"
 assert c.execute("SELECT COUNT(*) FROM correcoes WHERE visita_id IN (?,?,?)",(a,b,sn)).fetchone()[0]==3
assert d.put(url,json={"confirmar":True,"revisao":prev["revisao"]}).status_code==409
r=p.post("/api/territorios/sugerir",json={"rua":"Rua Teste","numero":"2"}).json;assert r["territorio"]==12 and r["confirmado"]
assert p.post("/api/territorios/sugerir",json={"rua":"Rua Teste","numero":"S/N"}).json["territorio"] is None
r=p.post("/api/territorios/sugerir",json={"rua":"Rua Teste","numero":"20"}).json;assert r["territorio"]==12 and r["confirmado"]
assert not p.post("/api/territorios/sugerir",json={"rua":"Rua Teste","numero":"21"}).json.get("confirmado")
# Revisão individual pode prevalecer sobre uma base geográfica divergente, com memória exata.
assert m.put(f"/api/visitas/{geo_vizinho}/territorio",json={"territorio":"12","anterior":""}).status_code==200
assert p.post("/api/territorios/sugerir",json={"rua":"Rua Teste","numero":"21"}).json["confirmado"]
sem_aptos=m.get(url).json;assert sem_aptos["quantidade"]==0 and sem_aptos["conflitos"]==3,sem_aptos
# A geometria das quadras não pode mudar enquanto o território está em designação ativa.
from designacao import nova,estado,gravar_estado
with closing(app.db()) as c,c:
 st=estado(c,1);st["designacao"]=nova(4,uid);st["designacao"]["config"]={"12":{"quadras":[1],"limite":2}};gravar_estado(c,1,st)
editor="/api/territorios/1/12/quadras-geograficas";ed=m.get(editor).json;assert ed["ocupado"] is True
assert m.post(editor,json={"revisao":ed["revisao"],"operacoes":[]}).status_code==200
assert m.put(editor,json={"revisao":ed["revisao"],"operacoes":[],"confirmar":True}).status_code==409
with closing(app.db()) as c,c:c.execute("DELETE FROM marcos WHERE chave='saidas:1'")
print("TURNO_AUTOR_DATA_MEMORIA_CONFLITOS_OK")

if "--ui" in __import__("sys").argv:
    from playwright.sync_api import sync_playwright,expect
    from werkzeug.serving import make_server
    from threading import Thread
    import sqlite3
    with closing(sqlite3.connect(app.base_ruas_poa())) as c,c:
        c.executescript("CREATE TABLE ruas(id INTEGER PRIMARY KEY,nome TEXT); CREATE TABLE pontos(id INTEGER PRIMARY KEY,rua INTEGER,ax,ay,bx,by); CREATE VIRTUAL TABLE trechos USING rtree(id,xmin,xmax,ymin,ymax);")
        c.execute("INSERT INTO ruas VALUES(1,'Rua Teste')");c.execute("INSERT INTO pontos VALUES(1,1,?,?,?,?)",(x-80,y,x+80,y));c.execute("INSERT INTO trechos VALUES(1,?,?,?,?)",(x-80,x+80,y,y))
    with closing(app.db()) as c,c:
        novo=vi(10);outro_novo=vi(11)
    srv=make_server("127.0.0.1",0,app.app,threaded=True);Thread(target=srv.serve_forever,daemon=True).start();base=f"http://127.0.0.1:{srv.server_port}"
    try:
        with sync_playwright() as pw:
            br=pw.chromium.launch(channel="msedge",headless=True);ctx=br.new_context(viewport={"width":390,"height":844},service_workers="block",geolocation={"latitude":-30.0276,"longitude":-51.2287,"accuracy":5},permissions=["geolocation"]);page=ctx.new_page();page.set_default_timeout(12000);errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            assert ctx.request.post(base+"/api/entrar",data={"nome":"Fabio Teste Geo","senha":"1234"}).ok
            page.goto(base);expect(page.locator("#v2-registrar")).to_be_visible()
            if page.locator("#v2-terr-auto").is_visible():page.locator("#v2-terr-auto").click()
            page.get_by_role("button",name="Localizar minha rua").click();page.get_by_role("button",name="Rua Teste",exact=True).click();page.locator("#v2-numero").fill("1000")
            expect(page.locator(".v2-territorio-auto p")).to_contain_text("identificado pelo GPS");expect(page.locator("#v2-territorio-endereco")).to_have_value("12")
            page.get_by_role("button",name="Não em casa",exact=True).first.click();expect(page.locator("#v2-status")).to_contain_text("guardado no celular")
            assert page.evaluate("()=>!JSON.stringify(localStorage).includes('latitude')&&!JSON.stringify(sessionStorage).includes('latitude')")
            page.locator("#v2-numero").fill("1001");expect(page.locator(".v2-territorio-auto p")).not_to_contain_text("identificado pelo GPS")
            page.get_by_role("button",name="Identificar território pela localização atual").click();expect(page.locator(".v2-territorio-auto p")).to_contain_text("identificado pelo GPS")
            assert not errors,errors;ctx.close()
            c2=br.new_context(viewport={"width":390,"height":844},service_workers="block");pg=c2.new_page();pg.set_default_timeout(12000);assert c2.request.post(base+"/api/entrar",data={"nome":"Master Turno Geo","senha":"1234"}).ok
            pg.goto(base);pg.locator("#tabs button[data-p=registros]").click();dia=pg.locator(f"#lista details[data-dia='{hoje}']");expect(dia).to_be_visible();dia.locator(":scope > summary").click();manha=dia.locator("[data-turno=manha]");manha.locator("summary").click();alvo=manha.locator(".v2-card-registro").filter(has=pg.get_by_text("Rua Teste, 10",exact=True));expect(alvo).to_be_visible();alvo.get_by_role("button",name="Editar endereço").click();dlg=pg.locator("#ficha");dlg.locator(".v2-editor-terr-abrir").click();dlg.locator('#v2-ed-territorios button').filter(has_text=__import__('re').compile('^12$')).click();dlg.get_by_role("button",name="Salvar endereço",exact=True).click();expect(dlg).to_contain_text("Conferir outros endereços");expect(dlg).to_contain_text("Rua Teste, 22 (Referência geográfica divergente)");expect(dlg.get_by_role("button",name="Corrigir selecionados (0)")).to_be_disabled();assert dlg.locator(".v2-turno-selecao input:checked").count()==0
            # A caixa de seleção não herda a largura total e não espreme o texto.
            for largura in (320,390,933,1280):
                pg.set_viewport_size({"width":largura,"height":844})
                lista=dlg.locator(".v2-turno-selecao")
                linha=lista.locator(".v2-turno-row").filter(has_text="Rua Teste, 11")
                expect(linha).to_be_visible()
                medidas=linha.evaluate("""row=>{const list=row.parentElement,ck=row.querySelector('input'),label=row.querySelector('span'),r=row.getBoundingClientRect(),b=ck.getBoundingClientRect(),t=label.getBoundingClientRect();return {width:b.width,height:b.height,rowHeight:r.height,textWidth:t.width,textHeight:t.height,contained:t.right<=r.right+1,overflow:list.scrollWidth>list.clientWidth+1}}""")
                assert 20<=medidas["width"]<=24 and 20<=medidas["height"]<=24 and medidas["rowHeight"]<=90 and medidas["textWidth"]>=80 and medidas["textHeight"]<=64 and medidas["contained"] and not medidas["overflow"], (largura,medidas)
                # Os botões ficam em linhas separadas, com largura útil e alvos de toque.
                rodape=dlg.locator(".v2-editar-rodape")
                botoes=rodape.evaluate("""el=>{const buttons=[...el.querySelectorAll('button')], [a,b]=buttons.map(x=>x.getBoundingClientRect()), r=el.getBoundingClientRect(), list=el.parentElement.querySelector('.v2-turno-selecao').getBoundingClientRect();return {gap:b.top-a.bottom,space:a.top-list.bottom,ha:a.height,hb:b.height,wa:a.width,wb:b.width,full:r.width,al:a.left,bl:b.left,overflow:el.scrollWidth>el.clientWidth+1}}""")
                assert botoes["gap"]>=10 and botoes["space"]>=20 and min(botoes["ha"],botoes["hb"])>=47 and abs(botoes["al"]-botoes["bl"])<=1 and abs(botoes["wa"]-botoes["full"])<=2 and abs(botoes["wb"]-botoes["full"])<=2 and not botoes["overflow"], (largura,botoes)
                if largura in (320,390,933):
                    pg.screenshot(path=f".qa-venv/territorio-turno-botoes-{largura}.png")
            pg.set_viewport_size({"width":390,"height":844})
            dlg.get_by_role("button",name="Somente este endereço").click()
            expect(dlg).not_to_be_visible();expect(alvo).to_contain_text("Terr. 12")
            with closing(app.db()) as c:assert c.execute("SELECT territorio FROM visitas WHERE id=?",(outro_novo,)).fetchone()[0]==""
            alvo.get_by_role("button",name="Editar endereço").click();dlg.locator(".v2-editor-terr-abrir").click();dlg.locator('#v2-ed-territorios button').filter(has_text=__import__('re').compile('^12$')).click();dlg.get_by_role("button",name="Salvar endereço",exact=True).click();expect(dlg).to_contain_text("Conferir outros endereços");dlg.locator(".v2-turno-row").filter(has_text="Rua Teste, 11").locator("input").check();dlg.get_by_role("button",name="Corrigir selecionados (1)").click();expect(manha.locator(".v2-card-registro").filter(has=pg.get_by_text("Rua Teste, 11",exact=True))).to_contain_text("Terr. 12")
            with closing(app.db()) as c:assert c.execute("SELECT territorio FROM visitas WHERE id=?",(outro_novo,)).fetchone()[0]=="12"
            # O dirigente ainda consegue ver os motivos se o turno já não tiver nenhum endereço apto.
            alvo.get_by_role("button",name="Editar endereço").click()
            dlg.locator(".v2-editor-terr-abrir").click()
            dlg.locator('#v2-ed-territorios button').filter(has_text=__import__('re').compile('^12$')).click()
            dlg.get_by_role("button",name="Salvar endereço",exact=True).click()
            expect(dlg).not_to_be_visible()
            assert c2.request.get(base+url).json()["quantidade"]==0
            c2.close();br.close()
    finally:srv.shutdown()
    print("GPS_LOCAL_VISITA_E_CORRECAO_TURNO_UI_OK")
