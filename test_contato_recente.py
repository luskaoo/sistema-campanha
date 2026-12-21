import os
import secrets
import tempfile
import time
from contextlib import closing
from datetime import date, timedelta, datetime, timezone
from pathlib import Path

temp = tempfile.TemporaryDirectory()
os.environ["DB_PATH"] = str(Path(temp.name) / "teste.db")
import app

app.salvar_usuario("Master Aviso", "", "Abcd1234", "master")
app.salvar_usuario("Publicador Aviso", "", "1234", "publicador", 1)
with closing(app.db()) as c, c:
    beta = c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES('Beta','beta',0)").lastrowid
    autor = c.execute("SELECT id FROM usuarios WHERE tipo='master'").fetchone()[0]

def visita(n, idade, tipo, cid=1, apto="", territorio=1, excluido=None):
    with closing(app.db()) as c,c:
        return c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,congregacao_id,apto,territorio,excluido)
             VALUES(?,'10:00','Pessoa teste','Rua do Aviso',?,?,?,?,?,?,?)""",
            ((date.fromisoformat(app.hoje_pt())-timedelta(days=idade)).isoformat(),str(n),tipo,int(tipo!="nc"),cid,apto,str(territorio),excluido)).lastrowid

visita(12, 8, "conversa")
visita(12, 2, "nc")
visita(13, 15, "conversa")
visita(14, 14, "re")
visita(15, 0, "eb")
visita(16, 1, "conversa", beta)
visita(17, 1, "conversa", apto="101")
visita(18, 1, "conversa", territorio=2)
visita(19, 1, "conversa", excluido=time.time())
visita(20, 2, "nc")
vid = visita(21, 18, "eb")
with closing(app.db()) as c,c:
    ficha = c.execute("""INSERT INTO acompanhamentos(local,endereco,numero,tipo,estado,responsavel_id,congregacao_id)
          VALUES('rua do aviso|21|||','Rua do Aviso','21','estudo','ativo',?,1)""", (autor,)).lastrowid
    c.execute("UPDATE visitas SET acomp_id=? WHERE id=?", (ficha,vid))
    c.execute("INSERT INTO estudos(acomp_id,congregacao_id,dia,registrado_por,quando) VALUES(?,?,?,?,?)",
              (ficha,1,(date.fromisoformat(app.hoje_pt())-timedelta(days=4)).isoformat(),autor,time.time()))

def link(cid, terr=1, valido=True):
    k=secrets.token_urlsafe(32)
    t=time.time()
    with closing(app.db()) as c,c:
        lid=c.execute("INSERT INTO rapido_links(chave,congregacao_id,autor_id,criado,expira) VALUES(?,?,?,?,?)",
                      (app.resumo(k),cid,autor,t-30,t+(3600 if valido else -5))).lastrowid
        c.execute("INSERT INTO rapido_territorios VALUES(?,?)",(lid,terr))
    return k

pub, fora=app.app.test_client(),app.app.test_client()
assert pub.post("/api/entrar",json={"nome":"Publicador Aviso","senha":"1234"}).status_code==200
k=link(1)
rota="/api/registro-rapido/contato-recente"
rua="  RUA do Avíso  "
def normal(n, **j):
    return pub.post("/api/ultima",json=dict(numero=str(n),endereco=rua,**j)).json.get("dias_desde_contato")
def rapido(n, token=k):
    return fora.post(rota,json=dict(numero=str(n),rua=rua,convite=token))

assert fora.post("/api/ultima",json={}).status_code==401
assert normal("0012")==8
for n, dias in [(12,8),(13,None),(14,14),(15,0),(16,None),(17,None),(19,None),(20,None),(21,4)]:
    assert normal(n)==dias,(n,normal(n))
    r=rapido(n)
    assert r.status_code==200 and r.json==({"dias_desde_contato":dias} if dias is not None else {}),(n,r.json)
    assert "no-store" in r.headers["Cache-Control"]
assert normal(17,apto="101")==1
assert normal(18)==1 and rapido(18).json=={}
assert rapido(16,link(beta)).json=={"dias_desde_contato":1}
assert rapido(12,link(beta)).json=={}
assert rapido(12,link(1,valido=False)).status_code==410
assert fora.post(rota,json={"rua":rua,"numero":"12"}).status_code==410

# Uma rua enviada, mas ainda não transferida aos Registros, também vale.
quando = datetime.now(timezone(timedelta(hours=-3))).timestamp()
r=fora.post("/api/registro-rapido/enviar",json={"convite":k,"lote":"a"*32,"turno":"b"*32,
    "nome":"Pessoa teste","rua":"Rua do Aviso","linhas":[{"numero":"22","resultado":"atendeu","quando":int(quando*1000)}]})
assert r.status_code==201,r.json
assert normal(22)==0 and rapido(22).json=={"dias_desde_contato":0}
# O aviso é apenas informativo: um novo registro ainda pode ser salvo.
r=pub.post("/api/visitas",json={"data":app.hoje_pt(),"hora":"10:30","endereco":"Rua do Aviso","numero":"12","resultado":"nc","territorio":"1"})
assert r.status_code==201,r.json
print("AVISO DE CONTATO OK")
