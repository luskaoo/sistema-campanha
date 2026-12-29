"""Verified spouse relationship and legal mixed pairs; artificial database only."""
import os,tempfile,sys,time
from contextlib import closing
from pathlib import Path
from datetime import datetime,timezone,timedelta
tmp=tempfile.TemporaryDirectory()
os.environ["DB_PATH"]=str(Path(tmp.name)/"teste.sqlite")
import app,designacao
def conta(nome,grupo,vinculo="fora",tipo="publicador",cid=1,faixa="Adulto"):
    u=app.salvar_usuario(nome,"","1234",tipo,cid)
    with closing(app.db()) as c,c:
        c.execute("UPDATE usuarios SET vinculo=? WHERE id=?",(vinculo,u["id"]))
        designacao.salvar(c,"saida_classificacao:"+str(u["id"]),dict(grupo=grupo,faixa=faixa))
    cli=app.app.test_client()
    assert cli.post("/api/entrar",json=dict(nome=nome,senha="1234")).status_code==200
    return cli,u["id"]
master,mid=conta("Master Casais QA","H","sarandi","master")
a,aid=conta("A Convidado QA","H")
b,bid=conta("B Convidada QA","M")
c,cid=conta("C Voluntaria QA","M","sarandi")
d,did=conta("D Publicadora QA","M","publicador")
e,eid=conta("E Adolescente QA","M","fora",faixa="Adolescente")
f,fid=conta("F Convidado QA","H")
with closing(app.db()) as db,db:
    outra=db.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES ('Outra QA','outra qa',0)").lastrowid
_,outid=conta("Outra Congregacao QA","M","fora",cid=outra)
def saida(acao,tipo="designacao",status=200,cli=master,**j):
    st=cli.get("/api/saidas/"+tipo).json
    r=cli.post("/api/saidas/"+tipo,json=dict(acao=acao,id=st["id"],rev=st["rev"],**j))
    assert r.status_code==status,(acao,r.status_code,r.json)
    return r.json
def vinc(i,j,anterior=None,status=200,cli=master):
    return saida("casal",usuario=i,conjuge=j,anterior=anterior,status=status,cli=cli)
def membros():
    return {p["id"]:p for p in master.get("/api/saidas/designacao").json["pessoas"]}
def prever(*ids,status=200):
    return saida("previa",grupos=[dict(ids=list(ids),quadras=[])],config={},status=status)
vinc(aid,bid,status=403,cli=a)
for alvo in [aid,fid,eid,outid]:vinc(aid,alvo,status=400)
vinc(aid,bid)
assert membros()[aid]["conjuge"]==bid and membros()[bid]["conjuge"]==aid
vinc(aid,cid,status=409)
vinc(fid,bid,status=409)
vinc(aid,None,anterior=None,status=409)
saida("classificar",usuario=aid,grupo="M",faixa="Adulto",status=409)
# Public user can never access a global spouse directory.
assert "pessoas" not in a.get("/api/saidas/designacao").json
piloto=master.get("/api/saidas/designacao/simulacao").json["pessoas"]
pp={x["nome"]:x for x in piloto}
assert pp["A Convidado Qa"]["conjuge"]==pp["B Convidada Qa"]["id"]<0
assert pp["B Convidada Qa"]["conjuge"]==pp["A Convidado Qa"]["id"]<0
saida("iniciar")
for i in [aid,bid]:saida("presenca",usuario=i,presente=True)
prever(aid,bid)
saida("enviar",usuarios=[aid,bid],somente_pares=True)
assert a.get("/api/saidas/designacao").json["recebida"]["ids"]==[aid,bid]
vinc(aid,None,anterior=bid,status=409)
saida("encerrar")
with closing(app.db()) as db,db:
    hoje=datetime.now(timezone(timedelta(hours=-3)))
    for n in (12,14,16):
        db.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
        VALUES(?,?,'QA','Rua Teste',?,'nc',0,12,1,?,1)""",(hoje.date().isoformat(),"09:00",str(n),aid))
saida("iniciar","nc")
for i in [aid,bid]:saida("presenca","nc",usuario=i,presente=True)
st=master.get("/api/saidas/nc").json
req=dict(usuarios=[aid],limite=2,territorio=[12],saida_id=st["id"],saida_rev=st["rev"],grupos_novos=[dict(ids=[aid,bid])],modo_nc="duplas")
pre=master.post("/api/nao-em-casa/gerar",json=req)
assert pre.status_code==200,pre.json
lst={str(aid):[dict(local=x["local"],origem=x["origem"]) for x in pre.json["listas"][0]["casas"]]}
assert master.post("/api/nao-em-casa/gerar",json=dict(req,listas=lst)).status_code==201
vinc(bid,None,anterior=aid,status=409)
saida("encerrar","nc")
p=master.get("/api/nao-em-casa/piloto").json
assert next(p_ for p_ in p["pessoas"] if p_["id"]==-aid)["conjuge"]==-bid
assert master.post("/api/nao-em-casa/piloto",json=dict(modo="duplas",grupos=[dict(ids=[-aid,-bid])],limite=2,territorios=[12])).status_code==200
vinc(bid,None,anterior=aid)
assert membros()[aid]["conjuge"] is None and membros()[bid]["conjuge"] is None
saida("iniciar")
for i in [aid,bid]:saida("presenca",usuario=i,presente=True)
prever(aid,bid,status=400)
saida("encerrar")
# A real marriage is not an exception to the A2 rule.
vinc(aid,did)
saida("iniciar")
for i in [aid,did]:saida("presenca",usuario=i,presente=True)
prever(aid,did,status=400)
saida("encerrar")
vinc(aid,None,anterior=did)
print("CASAIS_API_OK: reciprocal, role/scope, adult, pairing, NC, pilots, active locking, A2 independent")
if "--ui" in sys.argv:
    from threading import Thread
    from werkzeug.serving import make_server
    from playwright.sync_api import sync_playwright,expect
    server=make_server("127.0.0.1",0,app.app,threaded=True)
    Thread(target=server.serve_forever,daemon=True).start()
    url=f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as pw:
            br=pw.chromium.launch(channel="msedge",headless=True)
            for w in (320,390,1024):
                cx=br.new_context(viewport=dict(width=w,height=850),service_workers="block")
                assert cx.request.post(url+"/api/entrar",data=dict(nome="Master Casais QA",senha="1234")).ok
                pg=cx.new_page();pg.set_default_timeout(10000);errs=[];pg.on("pageerror",lambda e:errs.append(str(e)))
                pg.goto(url);pg.locator("#tab-mais").click();pg.locator('#mais-abas [data-p="usuarios"]').click()
                row=pg.locator("#usuarios-lista tr").filter(has_text="A Convidado Qa")
                row.locator(".u-classificacao").click()
                sel=pg.locator("#u-conjuge")
                expect(sel.locator(f"option[value='{bid}']")).to_have_count(1)
                assert sel.locator(f"option[value='{eid}']").count()==0 and sel.locator(f"option[value='{outid}']").count()==0
                sel.select_option(str(bid))
                pg.get_by_role("button",name="Salvar c\u00f4njuge",exact=True).click()
                expect(pg.get_by_text("V\u00ednculo salvo nos dois cadastros.")).to_be_visible()
                assert membros()[aid]["conjuge"]==bid and membros()[bid]["conjuge"]==aid
                assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1") and not errs,errs
                cx.close()
                vinc(aid,None,anterior=bid)
            br.close()
    finally:server.shutdown()
    print("CASAIS_UI_OK: 320/390/1024; explicit spouse selection and reciprocal link")
