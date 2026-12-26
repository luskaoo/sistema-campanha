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
(folder/"rascunho-dinamico.json").write_text(json.dumps({"versao":1,"congregacao":1,"status":"rascunho_nao_homologado","bbox":t["bbox"],"territorios":[t],"contorno_indicativo":geo,"conflitos_sem_atribuicao":{"type":"GeometryCollection","geometries":[]}}))
with closing(app.db()) as c,c:
 def vi(n,terr="",data=hoje,hora="09:00",autor=uid):return c.execute("INSERT INTO visitas(data,hora,nome,endereco,numero,falou,obs,visita,usuario_id,congregacao_id,territorio,resultado) VALUES(?,?,?,?,?,0,'',1,?,1,?,'nc')",(data,hora,"Fabio Teste Geo" if autor==uid else "Outro Teste Geo","Rua Teste",str(n),autor,terr)).lastrowid
 ref=vi(1,"12");a=vi(2);b=vi(3);sn=vi("S/N");conflito=vi(4,"13");historico=vi(5,"13",data=ontem);pende_hist=vi(5);tarde=vi(6,hora="14:00");outro=vi(7,autor=uid2);antigo=vi(8,data=ontem);sem_hora=vi(9,hora="")
url=f"/api/visitas/{ref}/territorio-turno";assert p.get(url).status_code==403;assert p2.put(url,json={}).status_code==403
prev=m.get(url).json;assert prev["quantidade"]==3 and prev["conflitos"]==2 and prev["memorias"]==2,prev
assert d.get(url).json["revisao"]==prev["revisao"]
assert m.put(url,json={"confirmar":True,"revisao":"invalida"}).status_code==409
with closing(app.db()) as c:assert c.execute("SELECT territorio FROM visitas WHERE id=?",(a,)).fetchone()[0]==""
resp=d.put(url,json={"confirmar":True,"revisao":prev["revisao"]});assert resp.status_code==200 and resp.json["corrigidos"]==3 and resp.json["memorias"]==2,resp.json
with closing(app.db()) as c:
 for id in (a,b,sn):assert c.execute("SELECT territorio FROM visitas WHERE id=?",(id,)).fetchone()[0]=="12"
 for id in (pende_hist,tarde,outro,antigo,sem_hora):assert c.execute("SELECT territorio FROM visitas WHERE id=?",(id,)).fetchone()[0]==""
 assert c.execute("SELECT territorio FROM visitas WHERE id=?",(conflito,)).fetchone()[0]=="13"
 assert c.execute("SELECT COUNT(*) FROM correcoes WHERE visita_id IN (?,?,?)",(a,b,sn)).fetchone()[0]==3
assert d.put(url,json={"confirmar":True,"revisao":prev["revisao"]}).status_code==409
r=p.post("/api/territorios/sugerir",json={"rua":"Rua Teste","numero":"2"}).json;assert r["territorio"]==12 and r["confirmado"]
assert p.post("/api/territorios/sugerir",json={"rua":"Rua Teste","numero":"S/N"}).json["territorio"] is None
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
            pg.goto(base);pg.locator("#tabs button[data-p=registros]").click();dia=pg.locator(f"#lista details[data-dia='{hoje}']");expect(dia).to_be_visible();dia.locator(":scope > summary").click();manha=dia.locator("[data-turno=manha]");manha.locator("summary").click();alvo=manha.locator(".v2-card-registro").filter(has=pg.get_by_text("Rua Teste, 10",exact=True));expect(alvo).to_be_visible();alvo.get_by_role("button",name="Editar endereço").click();dlg=pg.locator("#ficha");dlg.locator(".v2-editor-terr-abrir").click();dlg.locator('#v2-ed-territorios button').filter(has_text=__import__('re').compile('^12$')).click();dlg.get_by_role("button",name="Salvar endereço",exact=True).click();expect(pg.locator("#excluir")).to_contain_text("Fabio Teste Geo trabalhou no território 12?");pg.locator("#excluir-ok").click();expect(manha.locator(".v2-card-registro").filter(has=pg.get_by_text("Rua Teste, 11",exact=True))).to_contain_text("Terr. 12")
            with closing(app.db()) as c:assert c.execute("SELECT territorio FROM visitas WHERE id=?",(outro_novo,)).fetchone()[0]=="12"
            c2.close();br.close()
    finally:srv.shutdown()
    print("GPS_LOCAL_VISITA_E_CORRECAO_TURNO_UI_OK")
