import os
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path

temp = tempfile.TemporaryDirectory()
os.environ["DB_PATH"] = str(Path(temp.name) / "teste.db")
import app

api = "/api/treinamento"
master, visitante = app.app.test_client(), app.app.test_client()
assert visitante.get(api).status_code == 401
assert visitante.post(api, json={"tipo": "nc"}).status_code == 401
assert visitante.post(api+"/encerrar", json={}).status_code == 401
app.salvar_usuario("Master Demo", "", "Master1234", "master")
master.post("/api/entrar", json={"nome":"Master Demo","senha":"Master1234"})
for role in ("admin","dirigente","publicador"):
    app.salvar_usuario("Teste "+role,"","1234",role)
    c=app.app.test_client()
    assert c.post("/api/entrar",json={"nome":"Teste "+role,"senha":"1234"}).status_code == 200
    assert c.get(api).status_code == 403
    assert c.post(api,json={"tipo":"nc"}).status_code == 403
    assert c.post(api+"/encerrar",json={}).status_code == 403

def criar(tipo):
    r=master.post(api,json={"tipo":tipo})
    assert r.status_code == 201
    return {"chave":r.json["chave"],"tipo":tipo}

rr, nc = criar("rapido"), criar("nc")
assert len(master.get(api).json["links"]) == 2
validar=api+"/publico/validar"
assert visitante.post(validar,json={**rr,"tipo":"nc"}).status_code == 410
assert visitante.post(validar,json={**rr,"linhas":[{"numero":12}]}).status_code == 400
assert visitante.post(api+"/publico/enviar",json=rr).status_code == 404
assert visitante.post(api+"/publico/rascunho",json=rr).status_code == 404
assert visitante.post("/api/registro-rapido/validar",json={"convite":rr["chave"]}).status_code == 410
assert visitante.post("/api/nao-em-casa/externo",json={"token":nc["chave"]}).status_code == 410
r=visitante.post(validar,json=rr)
assert r.json["territorio"]=="Treino 01" and r.json["nome"]=="Publicador de Treinamento"
assert "no-store" in r.headers["Cache-Control"]
casas=visitante.post(validar,json=nc).json["listas"][0]["casas"]
assert len({a["id"] for a in casas})==20 and len({a["territorio"] for a in casas})==4
assert all(a["rua"].startswith("Rua de Treinamento") for a in casas)

x,y=app.projetar_poa(-30,-51.139)
with closing(sqlite3.connect(app.base_ruas_poa())) as c,c:
    c.executescript("""CREATE TABLE ruas(id INTEGER PRIMARY KEY,nome TEXT);
        CREATE TABLE pontos(id INTEGER PRIMARY KEY,rua INTEGER, ax REAL,ay REAL,bx REAL,by REAL);
        CREATE VIRTUAL TABLE trechos USING rtree(id,xmin,xmax,ymin,ymax);""")
    c.execute("INSERT INTO ruas VALUES (1,'Rua Exemplo GPS')")
    c.execute("INSERT INTO pontos VALUES (1,1,?,?,?,?)",(x-20,y,x+20,y))
    c.execute("INSERT INTO trechos VALUES (1,?,?,?,?)",(x-20,x+20,y,y))
gps=api+"/publico/localizar"
coord=dict(latitude=-30,longitude=-51.139,precisao=10)
assert visitante.post(gps,json={**rr,**coord}).json=={"ruas":["Rua Exemplo GPS"]}
assert visitante.post(gps,json={**nc,**coord}).status_code==404
assert master.post(api+"/encerrar",json=rr).status_code==200
assert visitante.post(gps,json={**rr,**coord}).status_code==410
assert visitante.post(validar,json=rr).status_code==410
with closing(app.db()) as c,c:
    c.execute("UPDATE treino_links SET expira=? WHERE chave=?",(int(time.time())-1,nc["chave"]))
    for tabela in ("visitas","rapido_lotes","nc_retornos"):
        assert c.execute("SELECT count(*) FROM "+tabela).fetchone()[0]==0
assert visitante.post(validar,json=nc).status_code==410
assert master.get(api).json["links"]==[]
print("TREINAMENTO: isolamento, GPS, 20 casas, perfis, encerramento e validade OK")
