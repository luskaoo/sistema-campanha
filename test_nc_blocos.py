"""Balanced NC collections retain all eligible houses and preserve territorial blocks."""
import os, math
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime, timedelta, timezone
from contextlib import closing
from nao_em_casa import plano_blocos, descrever_blocos, par_proximo

class Geo:
    def distancia(self,a,b):return math.dist(a,b)
geo=Geo()
def fixture(clusters):
    fila={};pos={}
    for i,(t,n,x) in enumerate(clusters):
        for j in range(n):
            k=f"{i}:{j}"
            fila[k]=dict(local=k,territorio=t,rua=f"Rua Teste {i}",numero=str(10+j),unidade="",usuario=1)
            pos[k]=(x+j*5,0) if x is not None else None
    return fila,pos
def check(clusters, groups, limit, sizes):
    fila,pos=fixture(clusters)
    ids=list(range(1,groups+1))
    plano=plano_blocos(fila,ids,limit,geo,pos)
    assert list(map(len,plano.values()))==sizes,plano
    all_keys=[a["local"] for l in plano.values() for a in l]
    assert len(all_keys)==len(set(all_keys))==min(len(fila),groups*limit)
    assert plano==plano_blocos(fila,ids,limit,geo,pos)
    for l in plano.values():
        desc,meta=descrever_blocos(l,geo,pos)
        for i,a in enumerate(desc):
            for b in desc[:i]:
                if a["bloco"]==b["bloco"]:
                    assert a["territorio"]==b["territorio"] and par_proximo(a,b,geo,pos)[0]
        assert meta["distancia_m"] is None or meta["distancia_m"]<=500
    return plano,pos
p,pos=check([(6,3,0),(6,10,700),(6,7,1450)],1,20,[20])
assert descrever_blocos(p[1],geo,pos)[1]["blocos"]==3
check([(6,10,0),(6,20,700),(6,32,1500)],4,20,[16,16,15,15])
check([(6,40,0),(7,40,1000)],4,20,[20]*4)
p,_=check([(6,20,0),(7,20,1000)],2,20,[20,20])
assert all(len({a["territorio"] for a in l})==1 for l in p.values())
check([(6,1,None),(7,2,None)],4,20,[1,1,1,0])
check([(6,10,None),(6,10,None)],1,20,[20])
print("NC_BALANCEAMENTO_BLOCOS_OK")

with TemporaryDirectory(prefix="anotar-nc-equilibrio-") as tmp:
    os.environ["DB_PATH"]=str(Path(tmp)/"teste.db")
    import app, designacao
    def conta(nome,tipo="publicador"):
        u=app.salvar_usuario(nome,"","1234",tipo,1)
        c=app.app.test_client()
        assert c.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200
        with closing(app.db()) as db,db:
            db.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?",(u["id"],))
            designacao.salvar(db,"saida_classificacao:"+str(u["id"]),{"grupo":"M","faixa":"Adulto"})
        return c,u["id"]
    master,_=conta("Master NC Equilibrio","master")
    pessoas=[conta("Pessoa NC "+str(i)) for i in range(8)]
    ids=[u for _,u in pessoas]
    d=datetime.now(timezone(timedelta(hours=-3)))-timedelta(hours=1)
    with closing(app.db()) as c,c:
        for i in range(62+3):
            c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
            VALUES(?,?,'Teste',?,?,'nc',0,?,1,?,1)""",(d.date().isoformat(),d.strftime("%H:%M"),"Rua Ficticia "+str(i//10),str(100+i),6 if i<62 else 7,ids[i%8]))
    saida="/api/saidas/nc"; rota="/api/nao-em-casa"
    def agir(**kw):
        d=master.get(saida).json
        r=master.post(saida,json={"id":d["id"],"rev":d["rev"],**kw})
        assert r.status_code==200,r.json
        return r.json
    agir(acao="iniciar")
    for i in ids:agir(acao="presenca",usuario=i,presente=True)
    d=master.get(saida).json
    grupos=[ids[i:i+2] for i in range(0,8,2)]
    req=dict(usuarios=[g[0] for g in grupos],limite=20,territorio=[6],saida_id=d["id"],saida_rev=d["rev"],grupos_novos=[{"ids":g} for g in grupos],modo_nc="duplas")
    r=master.post(rota+"/gerar",json=req)
    assert r.status_code==200,r.json
    v=r.json
    assert v["total"]==62 and v["restantes"]==0
    assert [len(l["casas"]) for l in v["listas"]]==[16,16,15,15]
    assert all(l["blocos"]>=2 for l in v["listas"])
    assert not master.get(rota+"/gestao").json["listas"]
    refs={str(l["usuario"]):[{"local":a["local"],"origem":a["origem"]} for a in l["casas"]] for l in v["listas"]}
    r=master.post(rota+"/gerar",json={**req,"listas":refs})
    assert r.status_code==201,r.json
    lids=r.json["listas"]
    assert master.post(rota+"/listas/enviar-anotar",json={"listas":lids,"confirmar":True}).status_code==200
    for i,lid in enumerate(lids):
        l=next(l for l in master.get(rota+"/gestao").json["listas"] if l["id"]==lid)
        original=v["listas"][i]["casas"]
        assert [(a["local"],a["bloco"]) for a in l["casas"]]==[(a["local"],a["bloco"]) for a in original]
        public=pessoas[i*2][0].get(rota+"/minhas").json["listas"][0]
        assert [(a["rua"],a["numero"],a["bloco"]) for a in public["casas"]]==[(a["rua"],a["numero"],a["bloco"]) for a in original]
    assert master.get(rota+"/gestao").json["territorios"]=={"7":3}
    agir(acao="encerrar")
    print("NC_BALANCEAMENTO_OFICIAL_62_CASAS_4_DUPLAS_OK")
