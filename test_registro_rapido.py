import os
import sys
import tempfile
import threading
import time
import sqlite3
import secrets
from contextlib import closing
from pathlib import Path
from uuid import uuid4

temp = tempfile.TemporaryDirectory()
os.environ["DB_PATH"] = str(Path(temp.name) / "teste.db")
os.environ["ANOTAR_RAPIDO_EQUIPE"] = "0"
import app

api = "/api/registro-rapido"
app.salvar_usuario("Master Piloto", "", "Abcd1234", "master")
for role in ("admin", "dirigente", "publicador"):
    app.salvar_usuario("Teste " + role, "", "1234", role)
master, fora = app.app.test_client(), app.app.test_client()
assert master.post("/api/entrar", json={"nome": "Master Piloto", "senha": "Abcd1234"}).status_code == 200
assert fora.get(api + "/master").status_code == 401
for role in ("admin", "dirigente", "publicador"):
    cli = app.app.test_client()
    assert cli.post("/api/entrar", json={"nome":"Teste "+role,"senha":"1234"}).status_code == 200
    assert cli.get("/registro-rapido/master").status_code == 403
    assert cli.get(api+"/master").status_code == 403
    assert cli.post(api+"/master",json={"criar":True,"territorio":1}).status_code == 403

assert master.get("/registro-rapido/master").status_code == 200
assert master.post(api+"/master",json={"criar":True}).status_code == 400
assert master.post(api+"/master",json={"criar":True,"territorio":999}).status_code == 400
assert master.post(api+"/master",json={"criar":True,"territorio":1}).status_code==400
def legado(territorio,congregacao=1):
    # Reproduz links existentes antes da obrigatoriedade do vínculo.
    agora=time.time()
    chave=secrets.token_urlsafe(32)
    with closing(app.db()) as c,c:
        uid=c.execute("SELECT id FROM usuarios WHERE tipo='master'").fetchone()[0]
        lid=c.execute("INSERT INTO rapido_links(chave,congregacao_id,autor_id,criado,expira) VALUES(?,?,?,?,?)",
                      (app.resumo(chave),congregacao,uid,agora,agora+8*3600)).lastrowid
        c.execute("INSERT INTO rapido_territorios VALUES (?,?)",(lid,territorio))
    return dict(id=lid,chave=chave,territorio=territorio,expira=agora+8*3600)
padrao = legado(1)
assert master.post(api+f"/master/{padrao['id']}/reenviar",json={"reenviar":True}).status_code==404
assert padrao["territorio"] == 1
assert 28795 < padrao["expira"]-time.time() <= 28800
k = padrao["chave"]
h = {"Authorization":"Bearer "+k}
assert fora.get("/registro-rapido").headers["Referrer-Policy"] == "no-referrer"
assert fora.get(api+"/validar",headers=h).status_code == 200
assert fora.post(api+"/validar",headers=h,json={}).status_code == 200
assert fora.post(api+"/validar",json={"convite":k}).json["congregacao"]==app.SARANDI
assert fora.post(api+"/validar",headers=h,json={"convite":"X"*43}).status_code == 410
assert fora.post(api+"/validar",json={"convite":123}).status_code == 410
assert fora.post(api+"/validar",json={}).status_code == 410
assert fora.get(api+"/master",headers=h).status_code == 401
assert not master.get(api+"/master").json["envios"]

with closing(app.db()) as c, c:
    beta = c.execute("INSERT INTO congregacoes (nome,chave_nome,criado) VALUES ('Beta','beta',0)").lastrowid
x,y = app.projetar_poa(-30.0,-51.139)
with closing(sqlite3.connect(app.base_ruas_poa())) as c, c:
    c.executescript("""CREATE TABLE ruas(id INTEGER PRIMARY KEY,nome TEXT);
        CREATE TABLE pontos(id INTEGER PRIMARY KEY,rua INTEGER, ax REAL,ay REAL,bx REAL,by REAL);
        CREATE VIRTUAL TABLE trechos USING rtree(id,xmin,xmax,ymin,ymax);""")
    c.execute("INSERT INTO ruas VALUES (1,'Rua Teste GPS')")
    c.execute("INSERT INTO pontos VALUES (1,1,?,?,?,?)",(x-20,y,x+20,y))
    c.execute("INSERT INTO trechos VALUES (1,?,?,?,?)",(x-20,x+20,y,y))
gps = {"latitude":-30.0,"longitude":-51.139,"precisao":10}
assert fora.post(api+"/localizar",json=gps).status_code == 410
assert fora.post(api+"/localizar",json=gps,headers=h).json == {"ruas":["Rua Teste GPS"]}
assert fora.post(api+"/localizar",json={**gps,"convite":k}).json == {"ruas":["Rua Teste GPS"]}

def visita(n,res="nc"):
    return {"numero":n,"resultado":res,"quando":int(time.time()*1000)}
def lote(rua, casas, turno, retorno=False):
    return {"rua":rua,"nome":"Nome Fictício","lote":uuid4().hex,"turno":turno,"retorno":retorno,"linhas":casas}
def enviar(j):
    return fora.post(api+"/enviar",json={**j,"convite":k})
turno=uuid4().hex
j = lote("Rua Fictícia", [visita("10"),visita("12","atendeu")],turno)
assert enviar(j).status_code == 201
assert enviar(j).json["ja_enviado"]
assert enviar(lote("Rua Ficticia",[visita("12")],turno,True)).status_code == 409
assert enviar(lote("Rua Ficticia",[visita("10")],turno,False)).status_code == 409
for _ in range(3):
    assert enviar(lote("Rua Ficticia",[visita("10")],turno,True)).status_code == 201
assert enviar(lote("Rua Fictícia",[visita("10")],turno,True)).status_code == 409
assert enviar(lote("Rua Fictícia",[visita("10")],uuid4().hex,True)).status_code == 409
assert enviar(lote("Outra rua",[visita("10"),visita("10")],turno)).status_code == 400
assert not master.get("/api/visitas").json
r=master.get(api+"/master").json
assert sorted(x["tentativa"] for x in r["envios"] if x["numero"]=="10")==[1,2,3,4]
assert all(x["territorio"] == 1 for x in r["envios"])
assert all(x["nome"]=="Nome Fictício" and x["anotado"] and x["enviado"] for x in r["envios"])
ident=r["links"][0]["id"]
assert master.post("/api/congregacao/selecionar",json={"id":beta}).status_code==200
assert master.get(api+"/master").json["envios"]==[]
assert master.post(api+f"/master/{ident}/encerrar",json={"encerrar":True}).status_code==404
assert master.post("/api/congregacao/selecionar",json={"id":1}).status_code==200
assert master.post(api+f"/master/{ident}/encerrar",json={"encerrar":True}).status_code==200
assert fora.get(api+"/validar",headers=h).status_code==410
assert len(master.get(api+"/master").json["envios"])==5
with closing(app.db()) as c, c:
    k2 = legado(1)["chave"]
    c.execute("UPDATE rapido_links SET expira=0 WHERE chave=?",(app.resumo(k2),))
assert fora.get(api+"/validar",headers={"Authorization":"Bearer "+k2}).status_code==410
nome_qr = "Pessoa do Qr"
def cadastra(nome, cli=master):
    r = cli.post(api+"/master/usuarios",json={"nome":nome,"tipo":"master","congregacao":999999})
    assert r.status_code == 201 and r.json["tipo"]=="publicador",r.json
    return r.json["id"]
uid_qr = cadastra(nome_qr)
assert master.post(api+"/master/usuarios",json={"nome":nome_qr}).status_code==409
k3 = master.post(api+"/master",json={"criar":True,"territorio":1,"usuario_id":uid_qr}).json["chave"]
h3 = {"Authorization":"Bearer "+k3}
assert nome_qr not in k3 and fora.get(api+"/validar",headers=h3).json["nome"] == nome_qr
named = lote("Rua QR", [visita("1")], uuid4().hex)
named["nome"] = "Ignorar substituicao"
assert fora.post(api+"/enviar",json=named,headers=h3).status_code == 201
assert any(v["nome"]==nome_qr and v["usuario_id"]==uid_qr and v["rua"]=="Rua QR" for v in master.get(api+"/master").json["envios"])
assert master.post(api+"/master",json={"criar":True,"territorio":1,"nome":"A"*81}).status_code==400
for horas in (0, 25, 800, True, "8"):
    assert master.post(api+"/master",json={"criar":True,"territorio":1,"usuario_id":uid_qr,"horas":horas}).status_code == 400
curto=master.post(api+"/master",json={"criar":True,"territorio":1,"usuario_id":uid_qr,"horas":1}).json
assert 3595 < curto["expira"]-time.time() <= 3600
item = next(v for v in master.get(api+"/master").json["envios"] if v["rua"] == "Rua QR")
excluir = api+f"/master/{item['link_id']}/excluir"
alvo = {"confirmar": True, "lote": item["lote"], "ordem": item["ordem"]}
assert fora.post(excluir,json=alvo).status_code == 401
assert master.post(excluir,json={**alvo,"confirmar":False}).status_code == 400
assert master.post("/api/congregacao/selecionar",json={"id":beta}).status_code == 200
assert master.post(excluir,json=alvo).status_code == 404
assert master.post("/api/congregacao/selecionar",json={"id":1}).status_code == 200
assert master.post(excluir,json=alvo).status_code == 200
assert master.post(excluir,json=alvo).status_code == 200
assert len(master.get(api+"/master").json["envios"]) == 5
assert all(v["rua"] != "Rua QR" for v in master.get(api+"/master").json["envios"])
assert fora.post(api+"/enviar",json=named,headers=h3).json["ja_enviado"]
assert not master.get("/api/visitas").json
# Cards ficam isolados por endereço, território e congregação.
itens = master.get(api+"/master").json["envios"]
casa = next(v for v in itens if v["numero"] == "10")
bulk_api = api+f"/master/{casa['link_id']}/excluir"
bulk = {"confirmar":True,"escopo":"endereco","lote":casa["lote"],"ordem":casa["ordem"],"total":4}
assert casa["total_endereco"] == 4
k_outra = legado(2)["chave"]
assert fora.post(api+"/enviar",json={**lote("Rua Ficticia",[visita("10")],uuid4().hex),"convite":k_outra}).status_code == 201
assert master.post("/api/congregacao/selecionar",json={"id":beta}).status_code == 200
assert master.post(bulk_api,json=bulk).status_code == 404
assert master.post("/api/congregacao/selecionar",json={"id":1}).status_code == 200
assert master.post(bulk_api,json={**bulk,"total":3}).status_code == 409
assert master.post(bulk_api,json={**bulk,"confirmar":False}).status_code == 400
assert master.post(bulk_api,json=bulk).json["excluidas"] == 4
restam = master.get(api+"/master").json["envios"]
assert {(v["numero"],v["territorio"]) for v in restam} == {("12",1),("10",2)}
assert not master.get("/api/visitas").json
# Restaura apenas a amostra fictícia para testes opcionais de navegador.
with closing(app.db()) as c, c:
    c.execute("DELETE FROM rapido_exclusoes WHERE link_id=?", (casa["link_id"],))
assert master.post("/api/congregacao/selecionar",json={"id":beta}).status_code == 200
conv_edit = legado(2,beta)["chave"]
turno_edit = uuid4().hex
def envio_beta(rua, numero, resultado, retorno=False):
    return fora.post(api+"/enviar",json={**lote(rua,[visita(numero,resultado)],turno_edit,retorno),"convite":conv_edit})
assert envio_beta("Rua Beta", "123A", "nc").status_code == 201
assert envio_beta("Rua Beta", "123A", "nao_visitar", True).status_code == 201
alvo = master.get(api+"/master").json["envios"][0]
url_card = api+f"/master/{alvo['link_id']}/card"
def chama_card(acao,**dados):
    return master.post(url_card,json={"acao":acao,"lote":alvo["lote"],"ordem":alvo["ordem"],**dados})
assert fora.post(url_card,json={"acao":"revisar","lote":alvo["lote"],"ordem":alvo["ordem"]}).status_code == 401
assert chama_card("prever").status_code == 409
antes = chama_card("revisar").json
assert antes["total"] == 2 and antes["endereco"]["numero"] == "123A"
mudanca = dict(versao=antes["versao"],rua="Rua Beta",numero="123",territorio=2,apto="A")
assert chama_card("alterar",**mudanca).status_code == 200
assert chama_card("alterar",**mudanca).status_code == 409
assert chama_card("prever").status_code == 409
assert chama_card("associar",usuario_id=uid_qr).status_code == 400
uid_beta = cadastra("Autor Beta")
assert chama_card("associar",usuario_id=uid_beta).status_code == 200
assert chama_card("associar",usuario_id=uid_beta).status_code == 409
previa = chama_card("prever").json
assert {v["usuario_nome"] for v in previa["tentativas"]}=={"Autor Beta"}
assert previa["destino"]["apto"] == "A" and previa["destino"]["nao_visitar"]
assert len(previa["tentativas"]) == 2 and {t["resultado"] for t in previa["tentativas"]} == {"nc","nao_visitar"}
assert chama_card("enviar",versao=previa["versao"]).status_code == 409
assert master.post("/api/congregacao/selecionar",json={"id":1}).status_code == 200
assert chama_card("enviar",confirmar=True,versao=previa["versao"]).status_code == 404
assert master.post("/api/congregacao/selecionar",json={"id":beta}).status_code == 200
assert chama_card("enviar",confirmar=True,versao=previa["versao"]).json["total"] == 2
assert chama_card("enviar",confirmar=True,versao=previa["versao"]).json["ja_enviado"]
assert not master.get(api+"/master").json["envios"]
vis = master.get("/api/visitas").json
assert len(vis) == 2 and all(x["registro_rapido"] and x["nao_visitar"] and x["nomes"] for x in vis)
with closing(app.db()) as c:
    assert {(r["usuario_id"],r["nome"]) for r in c.execute("SELECT usuario_id,nome FROM visitas")}=={(uid_beta,"Autor Beta")}
assert master.post(api+"/master",json={"criar":True,"territorio":2,"usuario_id":uid_qr}).status_code==400
cards_beta = master.get("/api/visitas?agrupar=1").json
assert len(cards_beta) == 1 and {x["resultado"] for x in cards_beta[0]["tentativas"]} == {"nc","nao_visitar"}
assert not master.get("/api/visitas?aparelho=t").json
assert master.post("/api/congregacao/selecionar",json={"id":1}).status_code == 200
assert not master.get("/api/visitas").json
nota = {"convite":k_outra,"turno":uuid4().hex,"observacao":"Rua Guia, 31: pediu para não receber visitas.\nRevisar com o Master."}
assert fora.post(api+"/relatorio",json=nota).status_code == 409
rel_lote = lote("Rua Guia",[visita("31","atendeu")],nota["turno"])
assert fora.post(api+"/enviar",json={**rel_lote,"convite":k_outra}).status_code == 201
assert fora.post(api+"/relatorio",json={**nota,"observacao":"x"*601}).status_code == 400
assert fora.post(api+"/relatorio",json=nota).status_code == 201
assert fora.post(api+"/relatorio",json=nota).json["ja_enviado"]
assert fora.post(api+"/relatorio",json={**nota,"observacao":"Outra observação"}).status_code == 409
rel = master.get(api+"/master").json["relatorios"]
assert len(rel)==1 and rel[0]["territorio"]==2 and rel[0]["observacao"]==nota["observacao"]
assert fora.get(api+"/master").status_code == 401
assert master.post("/api/congregacao/selecionar",json={"id":beta}).status_code == 200
assert not master.get(api+"/master").json["relatorios"]
assert master.post("/api/congregacao/selecionar",json={"id":1}).status_code == 200
assert not master.get("/api/visitas").json
reenvio_piloto = master.post(api+"/master",json={"criar":True,"territorio":2,"usuario_id":cadastra("Pessoa Reenvio")}).json
rid = reenvio_piloto["id"]
reabrir = api+f"/master/{rid}/reenviar"
assert fora.post(reabrir,json={"reenviar":True}).status_code == 401
assert master.post("/api/congregacao/selecionar",json={"id":beta}).status_code == 200
assert master.post(reabrir,json={"reenviar":True}).status_code == 404
assert master.post("/api/congregacao/selecionar",json={"id":1}).status_code == 200
copia = master.post(reabrir,json={"reenviar":True})
assert copia.status_code == 201 and copia.json["chave"] != reenvio_piloto["chave"]
assert copia.json["expira"] == reenvio_piloto["expira"] and copia.json["territorio"] == 2
for chave in (copia.json["chave"],reenvio_piloto["chave"]):
    assert fora.post(api+"/validar",json={"convite":chave}).json["nome"] == "Pessoa Reenvio"
env_copia = lote("Rua Cópia",[visita("8")],uuid4().hex)
assert fora.post(api+"/enviar",json={**env_copia,"convite":copia.json["chave"]}).status_code == 201
assert fora.post(api+"/enviar",json={**env_copia,"convite":reenvio_piloto["chave"]}).json["ja_enviado"]
assert master.post(api+f"/master/{rid}/encerrar",json={"encerrar":True}).status_code == 200
assert master.post(reabrir,json={"reenviar":True}).status_code == 404
assert all(fora.post(api+"/validar",json={"convite":x["chave"]}).status_code==410 for x in (copia.json,reenvio_piloto))
print("REGISTRO_RAPIDO_BACKEND_OK")

# O acesso da equipe vem ligado por padrão; as negativas acima usam a trava de emergência.
del os.environ["ANOTAR_RAPIDO_EQUIPE"]
for perfil in ("admin","dirigente","publicador"):
    cli=app.app.test_client()
    sess=cli.post("/api/entrar",json={"nome":"Teste "+perfil,"senha":"1234"})
    assert sess.status_code==200
    if perfil=="publicador":
        assert cli.get(api+"/master").status_code==403
        assert cli.post(api+"/master/usuarios",json={"nome":"Não permitido"}).status_code==403
        continue
    assert cli.get("/registro-rapido/master").status_code==200
    assert uid_beta not in {x["id"] for x in cli.get(api+"/master").json["usuarios"]}
    assert cli.post(api+"/master",json={"criar":True,"territorio":1,"usuario_id":uid_beta}).status_code==400
    uid=cadastra("Publicador de "+perfil,cli)
    convite=cli.post(api+"/master",json={"criar":True,"territorio":1,"usuario_id":uid})
    assert convite.status_code==201,convite.json
    link_equipe=convite.json
    chave=link_equipe["chave"]
    validado=fora.post(api+"/validar",json={"convite":chave}).json
    assert validado=={"ok":True,"nome":app.titulo_limpo("Publicador de "+perfil),"congregacao":app.SARANDI}
    assert fora.post(api+"/enviar",json={**lote("Rua Equipe "+perfil,[visita("91","nc")],uuid4().hex),"convite":chave}).status_code==201
    v=next(x for x in cli.get(api+"/master").json["envios"] if x["link_id"]==link_equipe["id"])
    dados={"lote":v["lote"],"ordem":v["ordem"]}
    url=api+f"/master/{v['link_id']}/card"
    assert cli.post(url,json={**dados,"acao":"revisar"}).status_code==403
    prev=cli.post(url,json={**dados,"acao":"prever"})
    assert prev.status_code==200,prev.json
    assert cli.post(url,json={**dados,"acao":"enviar","versao":prev.json["versao"],"confirmar":True}).status_code==200
    assert cli.post(api+f"/master/{v['link_id']}/reenviar",json={"reenviar":True}).status_code==201
    titulo="Equipe remota "+perfil
    app.salvar_usuario(titulo,"","1234",perfil,beta)
    remota=app.app.test_client()
    assert remota.post("/api/entrar",json={"nome":titulo,"senha":"1234"}).status_code==200
    assert link_equipe["id"] not in {l["id"] for l in remota.get(api+"/master").json["links"]}
    assert remota.post(url,json={**dados,"acao":"prever"}).status_code==404
    assert remota.post(api+f"/master/{v['link_id']}/reenviar",json={"reenviar":True}).status_code==404
    assert remota.post(api+f"/master/{v['link_id']}/encerrar",json={"encerrar":True}).status_code==404
os.environ["ANOTAR_RAPIDO_EQUIPE"]="0"
assert fora.post(api+"/validar",json={"convite":chave}).status_code==410
del os.environ["ANOTAR_RAPIDO_EQUIPE"]

# Rascunho da rua aparece ao Master antes do envio final e nunca é publicado sem revisão.
pr = master.post(api+"/master",json={"criar":True,"territorio":1,"usuario_id":uid_qr}).json
pro = api+f"/master/{pr['id']}/progresso"
rodada=uuid4().hex
dado={**lote("Rua Prévia",[visita("72","nc")],rodada),"convite":pr["chave"],"rev":1}
assert fora.post(pro,json={}).status_code==401
assert master.post(pro,json={}).json["total"]==0
assert fora.post(api+"/rascunho",json=dado).status_code==200
pv=master.post(pro,json={}).json
assert pv["total"]==pv["rascunhos"]==1 and pv["itens"][0]["numero"]=="72"
assert pv["pode_concluir"]
assert master.post("/api/congregacao/selecionar",json={"id":beta}).status_code==200
assert master.post(pro,json={}).status_code==404
assert master.post("/api/congregacao/selecionar",json={"id":1}).status_code==200
assert fora.post(api+"/rascunho",json={**dado,"rev":3,"linhas":[visita("74","atendeu")]}).status_code==200
assert fora.post(api+"/rascunho",json={**dado,"rev":2,"linhas":[]}).status_code==200
assert master.post(pro,json={"concluir":True,"assinatura":pv["assinatura"]}).status_code==409
pv=master.post(pro,json={}).json
assert pv["itens"][0]["numero"]=="74" and pv["itens"][0]["resultado"]=="atendeu"
assert master.post(pro,json={"concluir":True,"assinatura":pv["assinatura"]}).json["recuperadas"]==1
status=master.get(api+"/master").json
assert pr["id"] not in {l["id"] for l in status["links"]}
assert [(r["numero"],r["usuario_id"]) for r in status["envios"] if r["link_id"]==pr["id"]]==[("74",uid_qr)]
assert fora.post(api+"/validar",json={"convite":pr["chave"]}).status_code==410
assert fora.post(api+"/enviar",json=dado).status_code==409
assert fora.post(api+"/enviar",json={**dado,"linhas":[visita("74","atendeu")]}).json["ja_enviado"]
assert fora.post(api+"/enviar",json={**dado,"lote":uuid4().hex}).status_code==410

# Quando a própria pessoa envia, a mesma identidade não duplica a nota que estava como rascunho.
pr2=master.post(api+"/master",json={"criar":True,"territorio":1,"usuario_id":uid_qr}).json
dado2={**lote("Rua Prévia Dupla",[visita("92")],uuid4().hex),"convite":pr2["chave"],"rev":1}
assert fora.post(api+"/rascunho",json=dado2).status_code==200
assert fora.post(api+"/enviar",json=dado2).status_code==201
assert fora.post(api+"/rascunho",json={**dado2,"rev":2}).status_code==200
pv2=master.post(api+f"/master/{pr2['id']}/progresso",json={}).json
assert pv2["total"]==1 and pv2["rascunhos"]==0
print("REGISTRO_RAPIDO_PROGRESSO_OK")

if "--browser" in sys.argv:
    from werkzeug.serving import make_server
    from playwright.sync_api import sync_playwright, expect
    server=make_server("127.0.0.1", 0, app.app, threaded=True)
    servidor=threading.Thread(target=server.serve_forever,daemon=True)
    servidor.start()
    url=f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as p:
            b=p.chromium.launch(channel="msedge",headless=True)
            admin=b.new_context(viewport={"width":390,"height":844},reduced_motion="reduce")
            adm=admin.new_page()
            adm.goto(url)
            adm.locator("#l-nome").fill("Master Piloto")
            adm.locator("#l-senha").fill("Abcd1234")
            adm.locator("#login button[type=submit]").click()
            adm.locator("#tab-mais").click()
            adm.get_by_role("button",name="Registro rápido").click()
            adm.get_by_label("Validade do convite").select_option("4")
            admin.route("**/api/registro-rapido/validar",lambda r:r.abort())
            adm.get_by_role("button",name="Gerar link").click()
            verificar=adm.get_by_role("button",name="Verificar convite")
            expect(verificar).to_be_visible()
            pendente=adm.locator("#link").input_value()
            expect(adm.locator("#compartilhar-acoes")).to_be_hidden()
            admin.unroute("**/api/registro-rapido/validar")
            verificar.click()
            expect(adm.locator("#compartilhar-acoes")).to_be_visible()
            assert adm.locator("#link").input_value()==pendente
            expect(adm.locator("#expira")).to_contain_text("Válido até")
            expect(adm.locator("#link")).to_have_value(__import__("re").compile(r"registro-rapido#"))
            link=adm.locator("#link").input_value()
            admin.grant_permissions(["clipboard-read","clipboard-write"])
            adm.get_by_role("button",name="Copiar link").click()
            expect(adm.locator("#copia-status")).to_contain_text("Link copiado")
            assert adm.evaluate("navigator.clipboard.readText()") == link
            voluntario=b.new_context(viewport={"width":320,"height":568},is_mobile=True,has_touch=True,
                  reduced_motion="reduce",color_scheme="dark",permissions=["geolocation"],geolocation={"latitude":-30,"longitude":-51.139,"accuracy":10})
            page=voluntario.new_page()
            erros=[]
            page.on("pageerror",lambda e:erros.append(str(e)))
            page.goto(url+"/registro-rapido")
            expect(page.locator("#mensagem")).to_contain_text("Link incompleto")
            expect(page.get_by_role("link",name="Voltar ao Anotar")).to_be_visible()
            page.goto(url+"/registro-rapido#"+"X"*43)
            expect(page.locator("#mensagem")).to_contain_text("venceu ou foi encerrado")
            expect(page.get_by_role("link",name="Voltar ao Anotar")).to_be_visible()
            page.get_by_role("link",name="Voltar ao Anotar").click()
            expect(page.locator("#login")).to_be_visible()
            page.goto(link)
            expect(page.locator("#publico")).to_be_visible()
            expect(page.locator(".duo img")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
            assert page.evaluate("getComputedStyle(document.body).backgroundColor")=="rgb(255, 255, 255)"
            page.get_by_label("Teu nome").fill("Voluntário Fictício")
            page.get_by_role("button",name="Localizar minha rua").click()
            page.get_by_role("button",name="Rua Teste GPS").click()
            page.get_by_role("button",name="Confirmar rua").click()
            page.get_by_label("Número da casa 1").fill("10")
            page.locator("#linhas button").first.click()
            page.get_by_label("Número da casa 2").fill("12")
            page.locator("#linhas button").nth(3).click()
            page.get_by_role("button",name="Nova rua").click()
            expect(page.locator("#mensagem")).to_contain_text("Rua enviada")
            expect(page.get_by_label("Teu nome")).to_have_value("Voluntário Fictício")
            page.get_by_label("Rua",exact=True).fill("Rua Manual")
            page.get_by_role("button",name="Confirmar rua").click()
            page.get_by_label("Número da casa 1").fill("30")
            page.locator("#linhas button").first.click()
            page.get_by_role("button",name="Tentar de novo").click()
            expect(page.locator("#volta")).to_have_text("2ª volta")
            expect(page.locator("#lista-pendente strong")).to_have_text(["10","30"])
            page.locator("#lista-pendente button").nth(1).click()
            expect(page.locator("#lista-pendente strong")).to_have_text(["30"])
            voluntario.route("**/api/registro-rapido/enviar",lambda r:r.abort())
            page.locator("#lista-pendente button").first.click()
            expect(page.get_by_role("button",name="Tentar enviar novamente")).to_be_visible()
            expect(page.locator("#mensagem")).to_contain_text("Não consegui confirmar")
            voluntario.unroute("**/api/registro-rapido/enviar")
            page.reload()
            page.get_by_role("button",name="Tentar enviar novamente").click()
            for n in (3,4):
                page.get_by_role("button",name="Tentar de novo").click()
                expect(page.locator("#volta")).to_have_text(f"{n}ª volta")
                page.locator("#lista-pendente button").first.click()
                expect(page.locator("#lista-pendente strong")).to_have_count(0)
            expect(page.get_by_role("button",name="Tentar de novo")).to_be_hidden()
            page.get_by_role("button",name="Enviar e encerrar").click()
            expect(page.locator("#mensagem")).to_contain_text("Enviado!")
            expect(page.locator("#publico")).to_be_hidden()
            assert page.evaluate("sessionStorage.getItem('anotar-rapido:'+location.hash.slice(1))")=='{"fim":true}'
            assert not erros,erros
            cadastra("Nome do Publicador")
            adm.get_by_role("button",name="Atualizar envios").click()
            expect(adm.locator("#envios")).to_contain_text("4ª tentativa")
            adm.get_by_label("Para quem é o link?").select_option(label="Nome do Publicador (cadastro pendente)")
            adm.get_by_role("button",name="Gerar link").click()
            expect(adm.locator("#link")).not_to_have_value(link)
            novo=adm.locator("#link").input_value()
            assert "Nome" not in novo
            adm.get_by_role("button",name="Mostrar QR Code").click()
            qr_img=adm.get_by_role("img",name="QR Code do link do Registro rápido")
            expect(qr_img).to_be_visible()
            assert qr_img.get_attribute("src").startswith("data:image/gif;base64,")
            page.goto(novo)
            expect(page.get_by_label("Teu nome")).to_have_value("Nome do Publicador")
            assert page.get_by_label("Teu nome").evaluate("e => e.readOnly")
            expect(page.locator("#publico")).to_be_visible()
            assert not erros,erros
            b.close()
    finally:
        server.shutdown()
    print("REGISTRO_RAPIDO_BROWSER_320_OK")
