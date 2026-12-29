"""Testes reais de saídas, usando exclusivamente banco e usuários fictícios."""
import os,tempfile,time
from pathlib import Path
from contextlib import closing
from datetime import datetime,timezone,timedelta
from PIL import Image
tmp=tempfile.TemporaryDirectory()
os.environ["DB_PATH"]=str(Path(tmp.name)/"saida.sqlite")
import app,designacao
from unittest.mock import patch
def login(nome,tipo="publicador",cong=1):
    u=app.salvar_usuario(nome,"","senha123",tipo,cong)
    with closing(app.db()) as db,db:db.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?",(u["id"],))
    cli=app.app.test_client()
    assert cli.post("/api/entrar",json={"nome":nome,"senha":"senha123"}).status_code==200
    return cli,u["id"]
m,master=login("Master Real Teste","master")
leader,lid=login("Dirigente Real Teste","dirigente")
a,aid=login("André Real Teste");b,bid=login("Bruno Real Teste")
c,cid=login("Caio Real Teste");d,did=login("Daniel Real Teste")
with closing(app.db()) as db,db:
    beta=db.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES('Beta','beta',0)").lastrowid
e,eid=login("Outra Congregação",cong=beta)
other,otherid=login("Outra Liderança","dirigente",beta)
p=Path(app.pasta_mapas(1));p.mkdir(parents=True,exist_ok=True);Image.new("RGB",(40,40),"white").save(p/"1.img",format="PNG")
assert leader.put("/api/territorios/1/1/quadras",json={"quantidade":1,"anterior":None}).status_code==200
assert other.put("/api/territorios/1/1/quadras",json={"quantidade":2,"anterior":1}).status_code==404
def get(cli,tipo="designacao"):return cli.get("/api/saidas/"+tipo).json
def post(cli,acao,tipo="designacao",status=200,**j):
    st=get(cli,tipo);data={"acao":acao,"id":st["id"],"rev":st["rev"],"confirmar_edicao":True,**j}
    r=cli.post("/api/saidas/"+tipo,json=data)
    assert r.status_code==status,(acao,r.status_code,r.json)
    return r.json
assert app.app.test_client().get("/api/saidas/designacao").status_code==401
assert not get(a)["ativa"] and "pessoas" not in get(a)
post(a,"iniciar",status=403)
st=post(leader,"iniciar")
assert st["encerramento_manual"] and st["expira"]==designacao.SEM_PRAZO
assert designacao.ativa(st["turno"],time.time()+86400*30)
assert not designacao.ativa({"expira":time.time()-1,"encerrada":False})
post(leader,"prazo",status=409,horas=2)
for uid in [aid,bid,cid,did]:
    post(leader,"classificar",usuario=uid,grupo="H",faixa="Adulto")
post(leader,"classificar",usuario=eid,grupo="H",faixa="Adulto",status=400)
us=leader.get("/api/usuarios").json
assert next(u for u in us if u["id"]==aid)["classificacao"]=={"grupo":"H","faixa":"Adulto","completa":True}
assert not any(u["id"]==eid for u in us)
assert not next(u for u in m.get("/api/usuarios?escopo=atual").json if u["id"]==master)["classificacao"]["completa"]
assert a.get("/api/usuarios").status_code==403
# Bulk saves atomically and refuses unknown/cross-congregation IDs.
f,fid=login("Pendente Lote A");h,hid=login("Pendente Lote B")
post(leader,"classificar_lote",classificacoes=[{"usuario":fid,"grupo":"H","faixa":"Adulto"},{"usuario":eid,"grupo":"M","faixa":"Adulto"}],status=400)
assert not next(u for u in leader.get("/api/usuarios").json if u["id"]==fid)["classificacao"]["completa"]
post(leader,"classificar_lote",classificacoes=[{"usuario":lid,"grupo":"H","faixa":"Adulto"}],status=403)
post(leader,"classificar_lote",classificacoes=[{"usuario":fid,"grupo":"H","faixa":"Adulto"},{"usuario":hid,"grupo":"M","faixa":"Adulto"}])
assert next(u for u in leader.get("/api/usuarios").json if u["id"]==fid)["classificacao"]["completa"]
post(leader,"classificar_lote",classificacoes=[{"usuario":fid,"grupo":"M","faixa":"Adulto"}],status=409)
# Um adulto pode receber uma designação individual, mas um menor jamais.
post(leader,"classificar",usuario=aid,grupo="H",faixa="Adolescente")
post(a,"presenca",presente=True)
post(leader,"previa",grupos=[{"ids":[aid],"quadras":[]}],config={},status=400)
post(leader,"classificar",usuario=aid,grupo="H",faixa="Criança")
post(leader,"previa",grupos=[{"ids":[aid],"quadras":[]}],config={},status=400)
post(leader,"classificar",usuario=aid,grupo="H",faixa="Adulto")
post(leader,"previa",grupos=[{"ids":[aid],"quadras":["1:1"]}],config={"1":{"limite":2,"quadras":[1]}})
assert get(leader)["turno"]["grupos"][0]["ids"]==[aid]
assert not get(a)["recebida"]
post(leader,"enviar",usuarios=[aid])
assert get(a)["recebida"]["ids"]==[aid]
url_vis="/api/saidas/designacao/visualizar-publicador/"
rev=get(leader)["rev"]
vista=leader.get(url_vis+str(aid))
assert vista.status_code==200 and vista.json==get(a)
assert leader.get(url_vis+str(eid)).status_code==404
assert other.get(url_vis+str(aid)).status_code==404
assert a.get(url_vis+str(aid)).status_code==403
assert get(leader)["rev"]==rev
# A published sortie may be edited only via an explicit edit acknowledgement.
antes_lock=get(leader)
post(leader,"ajustar_quadra",usuarios=[aid],quadra="1:1",marcar=False,confirmar_edicao=False,status=409)
post(leader,"previa",grupos=[{"ids":[aid],"quadras":[]}],config={},confirmar_edicao=False,status=409)
assert get(leader)==antes_lock
post(a,"presenca",presente=False,confirmar_saida=True,observacao="Pausa")
post(a,"presenca",presente=True)
assert get(a)["recebida"]["ids"]==[aid] and get(a)["recebida"]["quadras"]==["1:1"]
assert get(leader)["turno"]["saidas_registradas"][-1]["restaurada"]
# Sending or editing the assignment alone is not confirmation of work.
assert leader.get("/api/territorios?atividade=1").json["trabalho_confirmado"]=={}
post(leader,"encerrar",territorios_trabalhados=[999],status=400)
assert get(leader)["ativa"]
post(leader,"encerrar",territorios_trabalhados=[1])
assert leader.get("/api/territorios?atividade=1").json["trabalho_confirmado"]=={"1":app.hoje_pt()}
post(leader,"iniciar")

for cli in [a,b,c,d]:
    post(cli,"presenca",presente=True)
post(a,"presenca",usuario=bid,presente=False,status=403)
assert get(a)["presente"] and "turno" not in get(a) and get(other)["ativa"] is False
cfg={"1":{"limite":1,"quadras":[1]}}
gs=[{"ids":[aid,bid],"quadras":["1:1"]},{"ids":[cid,did],"quadras":[]}]
post(leader,"previa",grupos=gs,config=cfg)
post(leader,"enviar",usuarios=[cid,did],status=400)
assert get(a)["recebida"] is None
post(leader,"previa",grupos=[gs[0],{"ids":[cid,did],"quadras":["1:1"]}],config=cfg,status=400)
post(leader,"ajustar_quadra",usuarios=[cid,did],quadra="1:1",marcar=True,status=409)
post(leader,"ajustar_quadra",usuarios=[cid,did],quadra="1:1",marcar=True,exceder=True)
assert get(leader)["turno"]["grupos"][1]["excessos"]==["1:1"]
# Troca direta entre duplas já com quadras e excesso manual, sem recriar a prévia.
def troca(a,b,ga,gb,status=200,**kw):
    return post(leader,"trocar_dupla",participante=a,com=b,grupo_a=ga,grupo_b=gb,status=status,**kw)
antes=get(leader)["turno"]
post(a,"trocar_dupla",participante=aid,com=cid,grupo_a=[aid,bid],grupo_b=[cid,did],status=403)
troca(aid,cid,[aid,bid],[cid],status=409)
assert get(leader)["turno"]["grupos"]==antes["grupos"]
# Late arrival does not block exchange between existing valid pairs.
post(f,"presenca",presente=True)
trocada=troca(aid,cid,[aid,bid],[cid,did])["turno"]
assert trocada["grupos"]==[{**antes["grupos"][0],"ids":[cid,bid]},{**antes["grupos"][1],"ids":[aid,did]}]
assert trocada["config"]==antes["config"] and fid in trocada["presentes"]
troca(cid,aid,[cid,bid],[aid,did])
post(f,"presenca",presente=False)
assert get(leader)["turno"]["grupos"]==antes["grupos"]
post(leader,"enviar",usuarios=[aid,bid,cid,did])
troca(aid,cid,[aid,bid],[cid,did],status=409)
assert get(a)["recebida"]["ids"]==[aid,bid]
troca(aid,cid,[aid,bid],[cid,did],confirmar_publicadas=True)
assert all(get(cli)["recebida"] is None for cli in [a,b,c,d])
troca(cid,aid,[cid,bid],[aid,did])
post(leader,"enviar",usuarios=[aid,bid,cid,did])
assert get(a)["recebida"]["nomes"]==["André Real Teste","Bruno Real Teste"]
assert get(c)["recebida"]["quadras"]==["1:1"] and get(e)["recebida"] is None
assert get(a)["recebida"]["companhias_quadra"]==[{"nomes":["Caio Real Teste","Daniel Real Teste"],"quadras":["1:1"]}]
assert get(c)["recebida"]["companhias_quadra"]==[{"nomes":["André Real Teste","Bruno Real Teste"],"quadras":["1:1"]}]
assert "pessoas" not in get(a)

# Only a valid group link can expose its assignment, without authentication.
def link(ids):
    st=get(leader)
    r=leader.post("/api/saidas/designacao/link",json={"id":st["id"],"rev":st["rev"],"usuarios":ids})
    assert r.status_code==200,r.json
    return r.json["link"].split("#")[1]
ext=app.app.test_client();url="/api/saidas/designacao/externo"
tok=link([aid,bid]);tok2=link([cid,did])
v=ext.post(url,json={"token":tok});assert v.status_code==200 and v.json["nomes"]==["André Real Teste","Bruno Real Teste"] and v.json["quadras"]==["1:1"] and "pessoas" not in v.json
assert time.time()<v.json["expira"]<=time.time()+designacao.VALIDADE_LINK
# A sortie and its received pairs remain after one day, but anonymous links do not.
futuro=time.time()+24*3600
with patch("time.time",return_value=futuro):
    assert get(leader)["ativa"] and get(a)["recebida"]["ids"]==[aid,bid]
    assert ext.post(url,json={"token":tok}).status_code==404
    assert ext.post(url,json={"token":tok,"acao":"mapa","numero":1}).status_code==404
assert ext.post(url,json={"token":tok,"acao":"mapa","numero":1}).mimetype=="image/png"
assert ext.post(url,json={"token":tok,"acao":"mapa","numero":2}).status_code==404
assert ext.post(url,json={"token":"x"*43}).status_code==404
post(a,"presenca",presente=False,status=409)
assert get(a)["presente"] and get(b)["recebida"]["ids"]==[aid,bid]
post(a,"presenca",presente=False,confirmar_saida=True,observacao="Rua ficticia, numero 100")
assert not get(a)["presente"] and get(a)["saida_registrada"]["observacao"]=="Rua ficticia, numero 100"
assert get(b)["recebida"]["revisar"] and get(b)["recebida"]["quadras"]==["1:1"]
assert get(c)["recebida"]["quadras"]==["1:1"] and len(get(leader)["turno"]["grupos"])==1
assert ext.post(url,json={"token":tok}).status_code==404
assert ext.post(url,json={"token":tok2}).status_code==200
post(a,"presenca",presente=True)
assert get(a)["presente"] and get(a)["recebida"] is None
assert get(leader)["turno"]["saidas_registradas"][-1]["retornou"]
# Reconfirm the pair and exercise transfer to NC after dispatch.
post(leader,"previa",grupos=[{"ids":[aid,bid],"quadras":["1:1"]},{"ids":[cid,did],"quadras":["1:1"]}],config={"1":{"limite":2,"quadras":[1]}})
post(leader,"enviar",usuarios=[aid,bid,cid,did])
tok3=link([aid,bid])
post(a,"presenca",presente=False,confirmar_saida=True,observacao="Pausa breve")
assert get(b)["recebida"]["revisar"]
post(a,"presenca",presente=True)
assert get(a)["recebida"]["quadras"]==["1:1"] and not get(b)["recebida"]["revisar"]
assert ext.post(url,json={"token":tok3}).status_code==404
# Simulate transition from the old published v148 state: departed/returned,
# no observation record, but the partner's reviewed receipt still exists.
with closing(app.db()) as db,db:
    st=__import__("designacao").estado(db,1)
    t=st["designacao"]
    t["recebidas"].pop(str(aid),None)
    t["recebidas"][str(bid)]["revisar"]=True
    t["grupos"]=[g for g in t["grupos"] if aid not in g["ids"]]
    t["saidas_registradas"]=[v for v in t["saidas_registradas"] if v["id"]!=aid]
    __import__("designacao").gravar_estado(db,1,st)
assert get(a)["pode_retomar"]
post(a,"retomar")
assert get(a)["recebida"]["quadras"]==["1:1"] and not get(b)["recebida"]["revisar"]
post(leader,"iniciar","nc")
post(a,"presenca","nc",presente=True,status=409)
post(a,"presenca","nc",presente=True,confirmar_saida=True,observacao="Transferencia")
assert not get(a)["presente"] and get(a,"nc")["presente"] and get(b)["recebida"]["revisar"]
post(b,"presenca","nc",presente=True,confirmar_saida=True,observacao="Transferencia dupla")
assert not get(b)["presente"] and get(b,"nc")["presente"]
post(leader,"previa","nc",grupos=[{"ids":[aid,bid]}])
t=datetime.now(timezone(timedelta(hours=-3)))-timedelta(hours=1)
with closing(app.db()) as db,db:
    db.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
                 VALUES(?,?,?,?,?,'nc',0,1,1,?,1)""",(t.date().isoformat(),t.strftime("%H:%M"),"TESTE","Rua Fictícia","30",aid))
x="/api/nao-em-casa"
st=get(leader,"nc")
req={"usuarios":[aid],"limite":2,"territorio":1,"horas":8,"saida_id":st["id"],"saida_rev":st["rev"]}
r=leader.post(x+"/gerar",json=req);assert r.status_code==200,r.json
lista=r.json["listas"][0];assert " | " in lista["nome"]
r=leader.post(x+"/gerar",json={**req,"listas":{str(aid):[{"local":v["local"],"origem":v["origem"]} for v in lista["casas"]]}})
assert r.status_code==201,r.json
ident=r.json["listas"][0]
assert a.get(x+"/minhas").json=={"listas":[]} and b.get(x+"/minhas").json=={"listas":[]}
assert leader.post(x+f"/listas/{ident}",json={"acao":"anotar"}).status_code==200
aa=a.get(x+"/minhas").json["listas"];bb=b.get(x+"/minhas").json["listas"]
assert aa==bb and len(aa)==1 and aa[0]["id"]==ident and get(b,"nc")["recebida"]["nomes"]==["André Real Teste","Bruno Real Teste"]
assert e.get(x+"/minhas").json=={"listas":[]} and c.get(x+"/minhas").json=={"listas":[]}
j={"casa":aa[0]["casas"][0]["id"],"resultado":"nc","quando":int(time.time()*1000)}
assert c.post(x+f"/minhas/{ident}",json=j).status_code==404
r=b.post(x+f"/minhas/{ident}",json=j);assert r.status_code==201,r.json
assert a.post(x+f"/minhas/{ident}",json=j).status_code==200
with closing(app.db()) as db:
    assert db.execute("SELECT usuario_id FROM visitas ORDER BY id DESC LIMIT 1").fetchone()[0]==bid
    assert db.execute("SELECT COUNT(*) FROM visitas").fetchone()[0]==2
bb=b.get(x+"/minhas").json["listas"]
post(a,"presenca",presente=True,status=409)
post(a,"presenca",presente=True,confirmar_saida=True,observacao="Encerrado no numero 30")
assert get(a,"nc")["saida_registrada"]["observacao"]=="Encerrado no numero 30"
assert not get(b,"nc")["aguardando_revisao"]
assert not get(a,"nc")["presente"] and get(a)["presente"]
assert a.get(x+"/minhas").json=={"listas":[]}
restante=b.get(x+"/minhas").json["listas"]
assert len(restante)==1 and restante[0]["id"]==ident and restante[0]["casas"]==bb[0]["casas"]
assert get(b,"nc")["recebida"]["ids"]==[bid]
post(b,"presenca","nc",presente=False,confirmar_saida=True)
assert b.get(x+"/minhas").json=={"listas":[]}
assert not any(l["id"]==ident and l["ativa"] for l in leader.get(x+"/gestao").json["listas"])
post(leader,"encerrar")
assert not get(a)["ativa"] and get(a)["recebida"] is None
post(leader,"iniciar")
assert get(leader)["turno"]["presentes"]==[]
post(leader,"novo",nome="Convidado Pendente Teste",vinculo="fora")
with closing(app.db()) as db:
    assert db.execute("SELECT senha FROM usuarios WHERE nome='Convidado Pendente Teste'").fetchone()[0]==""
# O Não em Casa aproveita a mesma regra: lista individual real e privada.
post(leader,"encerrar","nc")
post(leader,"iniciar","nc")
post(a,"presenca","nc",presente=True)
post(leader,"previa","nc",grupos=[{"ids":[aid]}])
with closing(app.db()) as db,db:
    db.execute("INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id) VALUES(?,?,?,?,?,'nc',0,1,1,?,1)",(t.date().isoformat(),t.strftime("%H:%M"),"TESTE","Rua Individual","31",aid))
st=get(leader,"nc");req={"usuarios":[aid],"limite":2,"territorio":1,"horas":8,"saida_id":st["id"],"saida_rev":st["rev"]}
r=leader.post(x+"/gerar",json=req);assert r.status_code==200,r.json
lista=r.json["listas"][0];assert lista["nome"]=="André Real Teste"
r=leader.post(x+"/gerar",json={**req,"listas":{str(aid):[{"local":v["local"],"origem":v["origem"]} for v in lista["casas"]]}})
assert r.status_code==201,r.json
ind=r.json["listas"][0]
assert a.get(x+"/minhas").json=={"listas":[]}
assert leader.post(x+f"/listas/{ind}",json={"acao":"anotar"}).status_code==200
aa=a.get(x+"/minhas").json["listas"];assert len(aa)==1 and aa[0]["id"]==ind
assert b.get(x+"/minhas").json=={"listas":[]}
j={"casa":aa[0]["casas"][0]["id"],"resultado":"atendeu","quando":int(time.time()*1000)}
assert a.post(x+f"/minhas/{ind}",json=j).status_code==201
with closing(app.db()) as db:
    assert db.execute("SELECT usuario_id FROM visitas ORDER BY id DESC LIMIT 1").fetchone()[0]==aid
print("NC_INDIVIDUAL_GERAR_ENVIAR_REGISTRAR_OK")
print("SAIDAS_REAIS: escopo por congregação, presença exclusiva, excesso manual, duplas NC, autoria, duplicidade e encerramento OK")

# Three pairs: one mapped, two sent as names only, then complement and exchange.
post(leader,"encerrar","nc")
post(leader,"encerrar")
post(leader,"iniciar")
post(leader,"classificar",usuario=hid,grupo="H",faixa="Adulto")
for cli in [a,b,c,d,f,h]:post(cli,"presenca",presente=True)
Image.new("RGB",(40,40),"white").save(p/"2.img",format="PNG")
assert leader.put("/api/territorios/1/2/quadras",json={"quantidade":2,"anterior":None}).status_code==200
grupos=[{"ids":[aid,bid],"quadras":["1:1"]},{"ids":[cid,did],"quadras":[]},{"ids":[fid,hid],"quadras":[]}]
post(leader,"previa",grupos=grupos,config={"1":{"limite":1,"quadras":[1]}})
assert leader.get("/api/saidas/designacao/simulacao").status_code==403
sim=m.get("/api/saidas/designacao/simulacao")
assert sim.status_code==200 and sim.json["territorios"]["1"]==1
assert all(p["id"]<0 and set(p)=={"id","nome","tipo","vinculo","grupo","faixa","entra","conjuge"} and (p["conjuge"] is None or p["conjuge"]<0) for p in sim.json["pessoas"])
sim_adr=next(p for p in sim.json["pessoas"] if p["nome"]=="André Real Teste")
assert sim_adr["grupo"]=="H" and sim_adr["faixa"]=="Adulto"
assert not any(p["nome"]=="Outra Congregação" for p in sim.json["pessoas"])
post(leader,"enviar",usuarios=[aid,bid],somente_pares=True)
assert get(a)["recebida"]["quadras"]==[] and get(leader)["turno"]["grupos"][0]["quadras"]==["1:1"]
post(leader,"enviar",usuarios=[aid,bid])
post(leader,"enviar",usuarios=[aid,bid],somente_pares=True)
assert get(a)["recebida"]["quadras"]==["1:1"]
assert get(a)["recebida"]["quadras"]==["1:1"] and get(c)["recebida"] is None
post(leader,"enviar",usuarios=[cid,did,fid,hid],status=400)
post(leader,"enviar",usuarios=[cid,did,fid,hid],confirmar_sem_quadras=True)
assert get(c)["recebida"]["ids"]==[cid,did] and get(c)["recebida"]["quadras"]==[]
assert get(f)["recebida"]["quadras"]==[] and get(a)["recebida"]["quadras"]==["1:1"]
post(f,"presenca",presente=False,confirmar_saida=True,observacao="Pausa antes das quadras")
post(f,"presenca",presente=True)
assert get(f)["recebida"]["ids"]==[fid,hid] and get(f)["recebida"]["quadras"]==[]
cfg2={"1":{"limite":1,"quadras":[1]},"2":{"limite":1,"quadras":[1,2]}}
completo=[grupos[0],{**grupos[1],"quadras":["2:1"]},{**grupos[2],"quadras":["2:2"]}]
post(leader,"previa",grupos=completo,config=cfg2)
assert get(a)["recebida"]["quadras"]==["1:1"] and get(c)["recebida"]["quadras"]==[] and get(f)["recebida"]["quadras"]==[]
post(leader,"enviar",usuarios=[cid,did,fid,hid])
assert get(c)["recebida"]["quadras"]==["2:1"] and get(f)["recebida"]["quadras"]==["2:2"]
ta=link([aid,bid]);tb=link([cid,did]);tc=link([fid,hid])
terceira=get(f)["recebida"]
troca(aid,cid,[aid,bid],[cid,did],confirmar_publicadas=True)
assert all(get(cli)["recebida"] is None for cli in [a,b,c,d])
assert {k:v for k,v in get(f)["recebida"].items() if k!="grupos_territorio"}=={k:v for k,v in terceira.items() if k!="grupos_territorio"} and ext.post(url,json={"token":tc}).status_code==200
assert ext.post(url,json={"token":ta}).status_code==404 and ext.post(url,json={"token":tb}).status_code==404
post(leader,"enviar",usuarios=[aid,bid,cid,did])
assert get(a)["recebida"]["ids"]==[aid,did] and get(a)["recebida"]["quadras"]==["2:1"]
assert get(c)["recebida"]["ids"]==[cid,bid] and get(c)["recebida"]["quadras"]==["1:1"]
assert {k:v for k,v in get(f)["recebida"].items() if k!="grupos_territorio"}=={k:v for k,v in terceira.items() if k!="grupos_territorio"}
print("ENVIO_PARCIAL_COMPLEMENTO_TROCA_TRES_DUPLAS_QR_OK")

# Different capacities within the same territory, using existing fictitious pairs.
atuais=get(leader)["turno"]["grupos"]
cfg={"2":{"limite":1,"quadras":[1,2],"limites":{"1":2,"2":1}}}
variados=[{"ids":gp["ids"],"quadras":["2:1" if i<2 else "2:2"]} for i,gp in enumerate(atuais)]
post(leader,"previa",grupos=variados,config=cfg)
assert get(leader)["turno"]["config"]==cfg
for invalido in ({"1":1},{"1":0},{"1":True},{"1":21},{"3":2},{"01":2}):
 post(leader,"previa",grupos=variados,config={"2":{"limite":1,"quadras":[1,2],"limites":invalido}},status=400)
 assert get(leader)["turno"]["config"]==cfg
post(leader,"enviar",usuarios=[aid,bid,cid,did,fid,hid])
assert len(get(a)["recebida"]["companhias_quadra"])==1
assert get(f)["recebida"]["companhias_quadra"]==[]
post(leader,"ajustar_quadra",usuarios=variados[2]["ids"],quadra="2:1",marcar=True,exceder=True,status=409)
post(leader,"ajustar_quadra",usuarios=variados[2]["ids"],quadra="2:2",marcar=False)
post(leader,"ajustar_quadra",usuarios=variados[2]["ids"],quadra="2:1",marcar=True,exceder=True)
assert get(leader)["turno"]["grupos"][2]["excessos"]==["2:1"]
post(leader,"enviar",usuarios=variados[2]["ids"])
print("CAPACIDADE_INDIVIDUAL_VALIDACAO_ENVIO_E_EXCESSO_MANUAL_OK")

# Restart is an explicit action, not a new turn: attendance, expiry, records
# and the independent NC workflow must survive; old public links are revoked.
post(leader,"enviar",usuarios=variados[0]["ids"])
token_reinicio=link(variados[0]["ids"])
post(f,"presenca",presente=False,confirmar_saida=True,observacao="Pausa antes de reiniciar")
antes=get(leader);turno=antes["turno"]
nc_antes=get(leader,"nc")
post(a,"reiniciar",status=403,confirmar_reinicio=True)
post(leader,"reiniciar",status=409)
assert get(leader)==antes
post(leader,"reiniciar",status=409,confirmar_reinicio=True,rev=antes["rev"]-1)
assert get(leader)==antes
depois=post(leader,"reiniciar",confirmar_reinicio=True)
assert depois["ativa"] and depois["id"]==antes["id"] and depois["expira"]==antes["expira"]
assert depois["turno"]["presentes"]==turno["presentes"]
assert depois["turno"]["saidas_registradas"]==turno["saidas_registradas"]
assert depois["historico"]==antes["historico"]
assert depois["turno"]["config"]=={} and depois["turno"]["grupos"]==[] and depois["turno"]["recebidas"]=={}
assert not depois["turno"]["links"]
assert ext.post(url,json={"token":token_reinicio}).status_code==404
assert all(get(cli)["recebida"] is None for cli in [a,b,c,d,f,h])
assert get(leader,"nc")["turno"]==nc_antes["turno"]
post(f,"presenca",presente=True)
assert get(f)["presente"] and not get(f)["recebida"] and not get(f).get("pode_retomar")
# Can make a fresh preview immediately, but only an explicit new send publishes.
post(leader,"previa",grupos=[{"ids":g["ids"],"quadras":[]} for g in variados],config=cfg)
assert all(get(cli)["recebida"] is None for cli in [a,b,c,d,f,h])
print("REINICIO_CONFIRMACAO_PRESENCAS_HISTORICO_LINKS_NC_OK")

# Zero excludes a quadra from this sortie only; neither automatic nor manual
# assignment may select it, and the registered territory count stays intact.
sem_q=[{"ids":g["ids"],"quadras":[]} for g in variados]
cfg_zero={"2":{"limite":2,"quadras":[1],"limites":{"2":0}}}
post(leader,"previa",grupos=sem_q,config=cfg_zero)
assert get(leader)["turno"]["config"]==cfg_zero
assert get(leader)["territorios"]["2"]==2
post(leader,"previa",grupos=sem_q,config={"2":{"limite":2,"quadras":[1,2],"limites":{"2":0}}},status=400)
post(leader,"ajustar_quadra",usuarios=sem_q[0]["ids"],quadra="2:2",marcar=True,exceder=True,status=400)
assert get(leader)["turno"]["config"]==cfg_zero
print("LIMITE_ZERO_QUADRA_EXCLUIDA_OK")

# Late arrival: independently include new people without touching the other received groups.
late,lateid=login("Atrasado Teste A");late2,late2id=login("Atrasado Teste B");late3,late3id=login("Atrasado Teste C")
for pessoa in [lateid,late2id,late3id]:post(leader,"classificar",usuario=pessoa,grupo="H",faixa="Adulto")
post(leader,"previa",grupos=[{**sem_q[0],"quadras":["2:1"]},{**sem_q[1],"quadras":["2:1"]},sem_q[2]],config=cfg_zero)
post(leader,"enviar",usuarios=sem_q[0]["ids"]+sem_q[1]["ids"])
token_inalterado=link(sem_q[1]["ids"])
token_alterado=link(sem_q[0]["ids"])
# Another leader participates, but only the owner or Master manages the outing.
# A stale send cannot overwrite a participant's new presence.
leader2,_=login("Segundo Dirigente Teste","dirigente")
stale=get(leader)["rev"]
post(leader2,"presenca",usuario=lateid,presente=True,status=403)
post(late,"presenca",presente=True)
assert get(leader2)["gerencia"] is False and "turno" not in get(leader2)
snapshot=get(leader)
post(leader,"enviar",usuarios=sem_q[0]["ids"],rev=stale,status=409)
assert get(leader)==snapshot
for cli in [late2,late3]:post(cli,"presenca",presente=True)
assert get(leader2)["gerencia"] is False and "turno" not in get(leader2)
# A late arrival never requires rebuilding groups just to assign existing blocks.
base_pendente=get(leader)
post(leader,"previa",grupos=base_pendente["turno"]["grupos"],config=cfg_zero,preservar_duplas=True)
assert get(leader)["turno"]["grupos"]==base_pendente["turno"]["grupos"]
before=get(leader);grupo1,grupo2,grupo3=before["turno"]["grupos"]
post(late,"incluir_pendentes",grupo=grupo1["ids"],usuarios=[lateid],status=403)
post(leader,"incluir_pendentes",grupo=grupo1["ids"],usuarios=[lateid],rev=before["rev"]-1,status=409)
post(leader,"incluir_pendentes",grupo=grupo1["ids"],usuarios=[lateid],status=409)
assert get(leader)==before
post(leader,"incluir_pendentes",grupo=grupo1["ids"],usuarios=[lateid],confirmar_publicadas=True)
after=get(leader)
assert after["turno"]["grupos"]==[{**grupo1,"ids":grupo1["ids"]+[lateid]},grupo2,grupo3]
assert after["turno"]["recebidas"]=={k:v for k,v in before["turno"]["recebidas"].items() if int(k) not in grupo1["ids"]}
assert get(late)["recebida"] is None
assert ext.post(url,json={"token":token_inalterado}).status_code==200
assert ext.post(url,json={"token":token_alterado}).status_code==404
# Other pending people do not block sending just the changed trio.
post(leader,"enviar",usuarios=grupo1["ids"]+[lateid])
assert get(late)["recebida"]["ids"]==grupo1["ids"]+[lateid]
assert get(late2)["recebida"] is None
post(leader,"incluir_pendentes",grupo=[],usuarios=[late2id,late3id],quadra="2:2",status=409)
post(leader,"incluir_pendentes",grupo=[],usuarios=[late2id,late3id],quadra="2:1",status=409)
post(leader,"incluir_pendentes",grupo=[],usuarios=[late2id,late3id])
assert get(leader)["turno"]["grupos"][-1]=={"ids":[late2id,late3id],"quadras":[]}
post(leader,"enviar",usuarios=[late2id,late3id],somente_pares=True)
assert get(late2)["recebida"]["ids"]==[late2id,late3id]
assert get(leader)["turno"]["recebidas"][str(grupo2["ids"][0])]==before["turno"]["recebidas"][str(grupo2["ids"][0])]
print("ATRASADOS_INCLUSAO_TRIO_NOVA_DUPLA_ENVIO_PARCIAL_LINKS_PRESERVADOS_OK")

# Suggesting pending groups never mutates a published group or receipt.
novos_usuarios=[]
for i in range(4):
 cli,uid=login(f"Pendente Auto {i}")
 post(leader,"classificar",usuario=uid,grupo="H",faixa="Adulto")
 post(cli,"presenca",presente=True)
 novos_usuarios.append(uid)
before=get(leader);original=before["turno"]
na,nb,nc,nd=novos_usuarios
proposta=[{"ids":[na,nb],"quadras":[]},{"ids":[nc,nd],"quadras":[]}]
post(a,"sugerir_pendentes",grupos=proposta,status=403)
post(leader,"sugerir_pendentes",grupos=proposta,rev=before["rev"]-1,status=409)
post(leader,"sugerir_pendentes",grupos=[{"ids":[original["grupos"][0]["ids"][0],na],"quadras":[]}],status=409)
post(leader,"sugerir_pendentes",grupos=[{"ids":[na,nb],"quadras":["2:1"]}],status=409)
assert get(leader)==before
novo=post(leader,"sugerir_pendentes",grupos=proposta)["turno"]
assert novo["grupos"]==original["grupos"]+proposta
assert novo["recebidas"]==original["recebidas"] and novo["config"]==original["config"]
post(leader,"sugerir_pendentes",grupos=proposta,status=409)
post(leader,"enviar",usuarios=novos_usuarios,somente_pares=True)
assert all(get(leader)["turno"]["recebidas"][k]==r for k,r in original["recebidas"].items())
print("SUGESTAO_PENDENTES_APPEND_SEM_REORGANIZAR_OK")
