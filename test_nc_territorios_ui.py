"""Selected-territory totals and guest pairing UX; isolated fake database."""
import os,tempfile,time
from pathlib import Path
from contextlib import closing
from threading import Thread
from datetime import datetime,timezone,timedelta
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright,expect
tmp=tempfile.TemporaryDirectory()
os.environ["DB_PATH"]=str(Path(tmp.name)/"nc.db")
import app,designacao

def conta(nome,tipo,vinculo,grupo):
    u=app.salvar_usuario(nome,"","1234",tipo,1)
    with closing(app.db()) as c,c:
        c.execute("UPDATE usuarios SET vinculo=? WHERE id=?",(vinculo,u["id"]))
        designacao.salvar(c,"saida_classificacao:"+str(u["id"]),dict(grupo=grupo,faixa="Adulto"))
    return u["id"]
m=conta("Master NC QA","master","sarandi","H")
h=conta("Convidado QA","publicador","fora","H")
f=conta("Convidada QA","publicador","fora","M")
vh=conta("Voluntario QA","publicador","sarandi","H")
vf=conta("Voluntaria QA","publicador","sarandi","M")
r=conta("Reserva QA","publicador","sarandi","M")
cli=app.app.test_client()
assert cli.post("/api/entrar",json=dict(nome="Master NC QA",senha="1234")).status_code==200
rota="/api/nao-em-casa"
t=datetime.now(timezone(timedelta(hours=-3)))-timedelta(hours=1)
with closing(app.db()) as c,c:
    for terr,nums in [(12,[10,12,14]),(13,[16,18]),(1,[20,22,24,26])]:
        for n in nums:
            c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
                VALUES(?,?,'QA','Rua Teste',?,'nc',0,?,1,?,1)""",(t.date().isoformat(),t.strftime("%H:%M"),str(n),terr,r))
req=dict(usuarios=[r],limite=1,territorio=12,horas=4)
pre=cli.post(rota+"/gerar",json=req)
assert pre.status_code==200,pre.json
a=pre.json["listas"][0]["casas"][0]
assert cli.post(rota+"/gerar",json=dict(req,listas={str(r):[dict(local=a["local"],origem=a["origem"])]})).status_code==201
g=cli.get(rota+"/gestao").json
assert g["territorios_total"]=={"1":4,"12":3,"13":2} and g["territorios"]=={"1":4,"12":2,"13":2},g
def saida(acao,**j):
    d=cli.get("/api/saidas/nc").json
    resp=cli.post("/api/saidas/nc",json=dict(acao=acao,id=d["id"],rev=d["rev"],**j))
    assert resp.status_code==200,(acao,resp.json)
    return resp.json
saida("iniciar")
for i in [h,f]:saida("presenca",usuario=i,presente=True)
srv=make_server("127.0.0.1",0,app.app,threaded=True)
Thread(target=srv.serve_forever,daemon=True).start()
url=f"http://127.0.0.1:{srv.server_port}"
try:
    with sync_playwright() as pw:
        br=pw.chromium.launch(channel="msedge",headless=True)
        for w in [320,390,1024]:
            cx=br.new_context(viewport=dict(width=w,height=844),service_workers="block")
            pg=cx.new_page();pg.set_default_timeout(10000);errs=[];pg.on("pageerror",lambda e:errs.append(str(e)))
            assert cx.request.post(url+"/api/entrar",data=dict(nome="Master NC QA",senha="1234")).ok
            pg.goto(url)
            pg.locator("#tab-mais").click()
            pg.locator('#mais-abas [data-p="nao-em-casa"]').click()
            pg.get_by_role("button",name="Gerar listas para presentes sem lista").click()
            pg.get_by_role("button",name="Continuar",exact=True).click()
            metrics=pg.locator("#nc-app .nc-metrica-detalhes strong")
            expect(metrics).to_have_text(["9","8"])
            sel=pg.locator(".nc-territorio-abrir");sel.click()
            dlg=pg.locator("dialog.nc-territorio-modal[open]")
            dlg.get_by_role("button",name="Territ\u00f3rio 12 (2 dispon\u00edveis)").click()
            dlg.get_by_role("button",name="Aplicar").click()
            expect(metrics).to_have_text(["3","2"])
            for pos,n in [(0,3),(1,2)]:
                pg.locator("#nc-app .nc-metrica-detalhes").nth(pos).click()
                details=pg.locator("dialog.nc-metrica-modal[open]")
                expect(details.locator("li")).to_have_count(n)
                assert details.locator("li").evaluate_all("els=>els.every(el=>el.textContent.includes('12'))")
                details.get_by_role("button",name="Fechar").click()
            pg.get_by_role("button",name="Gerar listas",exact=True).click()
            expect(pg.locator("#nc-app .nc-status").first).to_contain_text("Nenhum grupo compat\u00edvel")
            sel.click();dlg.get_by_role("button",name="Territ\u00f3rio 13 (2 dispon\u00edveis)").click();dlg.get_by_role("button",name="Aplicar").click()
            expect(metrics).to_have_text(["5","4"])
            sel.click();dlg.get_by_role("button",name="Todos",exact=True).click();dlg.get_by_role("button",name="Aplicar").click()
            expect(metrics).to_have_text(["9","8"])
            # Verify the actual pairing rule is retained and a compatible pair gets only selected territory.
            pg.get_by_role("button",name="Voltar",exact=True).click()
            if not pg.locator(f"[data-pres-id='{vh}']").is_visible():
                pg.locator("#nc-app [data-pres-toggle]").click()
            for i in [vh,vf]:
                with pg.expect_response(lambda q:q.url.endswith("/api/saidas/nc") and q.request.method=="POST"):
                    pg.locator(f"[data-pres-id='{i}']").check()
                expect(pg.locator(f"[data-pres-id='{i}']")).to_be_checked()
            pg.get_by_role("button",name="Continuar",exact=True).click()
            sel.click();dlg.get_by_role("button",name="Territ\u00f3rio 12 (2 dispon\u00edveis)").click();dlg.get_by_role("button",name="Aplicar").click()
            with pg.expect_response(lambda q:q.url.endswith("/gerar") and q.request.method=="POST") as resp:
                pg.get_by_role("button",name="Gerar listas",exact=True).click()
            data=resp.value.json()
            assert resp.value.status==200 and data["total"]==2,data
            assert len(data["listas"])==2 and {a["territorio"] for l in data["listas"] for a in l["casas"]}=={12}
            assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1") and not errs,errs
            cx.close()
            for i in [vh,vf]:saida("presenca",usuario=i,presente=False)
        br.close()
finally:srv.shutdown()
print("NC_TERRITORIOS_UI_OK: 320/390/1024; selected counts, details, incompatible guests, valid pairs")
