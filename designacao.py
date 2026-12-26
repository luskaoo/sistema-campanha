"""Saídas de trabalho: estado por congregação e turno, escrito atomicamente.
Não modifica visitas nem o esquema do banco. Os publicadores recebem apenas a própria designação.
"""
import json
import time
import secrets
import sqlite3
import re
from contextlib import closing
from flask import g, jsonify, request

TIPOS=("designacao","nc")
GESTORES=("master","admin","dirigente")
FAIXAS=("Adulto","Jovem adulto","Adolescente","Criança")
PRAZOS=(2,4,8,12)

def ler(c,chave,padrao):
    r=c.execute("SELECT valor FROM marcos WHERE chave=?",(chave,)).fetchone()
    return json.loads(r[0]) if r else padrao

def salvar(c,chave,dados):
    c.execute("INSERT INTO marcos(chave,valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
              (chave,json.dumps(dados,ensure_ascii=False,separators=(",",":"))))

def estado(c,cid):
    return ler(c,"saidas:"+str(cid),{"designacao":None,"nc":None,"historico":[],"rev":0})

def gravar_estado(c,cid,d):
    d["rev"]+=1
    salvar(c,"saidas:"+str(cid),d)

def ativa(s,agora=None):
    return bool(s and not s.get("encerrada") and s["expira"]>(time.time() if agora is None else agora))

def membros(c,cid,d):
    # Masters são globais; os outros usuários são estritamente da congregação, e todos precisam estar ativos.
    return {r["id"]:{**dict(r),**ler(c,"saida_classificacao:"+str(r["id"]),{"grupo":"","faixa":""})}
            for r in c.execute("""SELECT id,nome,tipo,vinculo,senha<>'' AS entra,chegada,saida
                FROM usuarios WHERE ativo=1 AND (congregacao_id=? OR tipo='master') ORDER BY chave_nome""",(cid,))}

def nova(horas,uid):
    agora=time.time()
    return {"id":secrets.token_hex(12),"inicio":agora,"expira":agora+horas*3600,"horas":horas,"encerrada":False,
            "dirigente":uid,"presentes":[],"grupos":[],"config":{},"recebidas":{},"avisos":[]}

def chave_grupo(ids):
    return ":".join(map(str,sorted(ids)))

def validar_grupos(grupos, presentes, pessoas):
    if not isinstance(grupos,list) or not 1<=len(grupos)<=160:
        raise ValueError("Gere pelo menos uma designação.")
    todos=[]
    for grupo in grupos:
        ids=grupo.get("ids") if isinstance(grupo,dict) else None
        if not isinstance(ids,list) or len(ids) not in (1,2,3) or any(type(i) is not int or i not in pessoas for i in ids):
            raise ValueError("Confira a composição das duplas.")
        ps=[pessoas[i] for i in ids]
        menores=[p for p in ps if p["faixa"] in ("Adolescente","Criança")]
        if any(p["grupo"] not in ("H","M") or p["faixa"] not in FAIXAS for p in ps):
            raise ValueError("Confirme grupo e faixa etária de todas as pessoas presentes.")
        if len({p["grupo"] for p in ps})!=1 or len(menores)>1 or (menores and (len(ids)==1 or menores[0]["faixa"]=="Criança" and len(ids)!=3)):
            raise ValueError("Duplas do mesmo grupo; adolescente com adulto e criança com dois adultos.")
        todos+=ids
    if len(todos)!=len(set(todos)) or set(todos)!=set(presentes):
        raise ValueError("A prévia deve incluir todos os presentes, uma única vez.")

def listar_vinculos_nc(c,cid,sid):
    prefixo="saida_nc_lista:"
    for r in c.execute("SELECT chave,valor FROM marcos WHERE chave LIKE 'saida_nc_lista:%'"):
        x=json.loads(r["valor"])
        if x.get("cong")==cid and x.get("saida")==sid:
            yield int(r["chave"][len(prefixo):]),x

def vinculo_nc(c,lst):
    x=ler(c,"saida_nc_lista:"+str(lst["id"]),None)
    return x if x and x.get("cong")==lst["cong"] else None

def autoriza_nc(c,lst,uid):
    x=vinculo_nc(c,lst)
    return uid==lst["usuario"] or bool(x and uid in x["ids"])

def encerrar_nc(c,cid,sid,uid=None):
    for lid,x in listar_vinculos_nc(c,cid,sid):
        if uid is None or uid in x["ids"]:
            c.execute("UPDATE nc_listas SET fechada=COALESCE(fechada,?) WHERE id=? AND cong=?",(time.time(),lid,cid))

def retirar(c,cid,s,tipo,uid):
    if not ativa(s) or uid not in s["presentes"]:return
    s["presentes"].remove(uid)
    for key,d in list(s["recebidas"].items()):
        if uid in d["ids"]:
            if int(key)==uid:del s["recebidas"][key]
            else:d["revisar"]=True
    if tipo=="nc":
        encerrar_nc(c,cid,s["id"],uid)
    s["grupos"]=[]
    s["avisos"].append({"id":uid,"quando":time.time()})
    s["avisos"]=s["avisos"][-50:]

def historico_add(d,grupos):
    d["historico"]=(d["historico"]+[list(grupo["ids"]) for grupo in grupos])[-300:]

def verificar_nc(c,cid,j,ids):
    """Opt-in pela nova tela; chamadas legadas preservam o fluxo individual."""
    if "saida_id" not in j:return None
    d=estado(c,cid);s=d["nc"];ps=membros(c,cid,d)
    if not ativa(s) or j["saida_id"]!=s["id"] or j.get("saida_rev")!=d["rev"]:
        raise ValueError("A presença ou a prévia mudou. Atualize antes de gerar as listas.")
    validar_grupos(s["grupos"],s["presentes"],ps)
    grupos={grupo["ids"][0]:grupo["ids"] for grupo in s["grupos"]}
    if set(grupos)!=set(ids):
        raise ValueError("Use todas as duplas da prévia confirmada pelo dirigente.")
    if list(listar_vinculos_nc(c,cid,s["id"])):
        ativos=any(c.execute("SELECT 1 FROM nc_listas WHERE id=? AND fechada IS NULL AND expira>?",(lid,time.time())).fetchone() for lid,_ in listar_vinculos_nc(c,cid,s["id"]))
        if ativos:raise ValueError("Já há listas ativas desta saída. Encerre ou reorganize antes de gerar novas.")
    return d,s,grupos,ps

def registrar(app, db, exige, corpo, inserir_usuario, auditar, titulo_limpo, chave_nome, pasta_mapas, quadras_salvas):
    def resp(x,status=200):
        r=jsonify(x);r.status_code=status;r.headers["Cache-Control"]="private, no-store";return r
    def err(t,status=400):return resp({"erro":t},status)
    def mapa(c,cid):
        from pathlib import Path
        p=Path(pasta_mapas(cid))
        return {int(f.stem):quadras_salvas(c,cid,int(f.stem)) for f in p.glob("*.img")
                if f.stem.isdigit() and 1<=int(f.stem)<=999 and not (p/(f.stem+".inativo")).exists()}
    def vista(c,d,tipo):
        s=d[tipo];uid=g.eu["id"];modo=g.eu["tipo"] in GESTORES
        ps=membros(c,g.cong,d)
        a=ativa(s)
        recebida=s["recebidas"].get(str(uid)) if a else None
        if a and tipo=="nc":
            for lid,x in listar_vinculos_nc(c,g.cong,s["id"]):
                if uid in x["ids"] and c.execute("SELECT 1 FROM nc_listas WHERE id=? AND no_app=1 AND fechada IS NULL AND expira>?",(lid,time.time())).fetchone():
                    recebida={"ids":x["ids"],"nomes":x["nomes"]};break
        if recebida:
            recebida={**recebida,"nomes":recebida.get("nomes") or [ps[i]["nome"] for i in recebida["ids"] if i in ps]}
        out={"rev":d["rev"],"ativa":a,"gerencia":modo,"presente":bool(a and uid in s["presentes"]),
             "expira":s["expira"] if a else None,"recebida":recebida,"id":s["id"] if a else None}
        if modo:
            out.update(pessoas=list(ps.values()),territorios=mapa(c,g.cong),historico=d["historico"],turno=s if a else None)
        return out
    @app.get("/api/saidas/<tipo>")
    @exige()
    def consultar(tipo):
        if tipo not in TIPOS:return err("Saída não encontrada.",404)
        with closing(db()) as c:return resp(vista(c,estado(c,g.cong),tipo))

    @app.post("/api/saidas/<tipo>")
    @exige()
    def agir(tipo):
        if tipo not in TIPOS:return err("Saída não encontrada.",404)
        j=corpo();acao=j.get("acao");uid=g.eu["id"];cid=g.cong
        gestor=g.eu["tipo"] in GESTORES
        if acao!="presenca" and not gestor:return err("Somente a liderança gerencia as saídas.",403)
        try:
            with closing(db()) as c,c:
                c.execute("BEGIN IMMEDIATE")
                d=estado(c,cid);s=d[tipo];ps=membros(c,cid,d)
                if acao=="iniciar":
                    h=j.get("horas",8)
                    if type(h) is not int or h not in PRAZOS:raise ValueError("Confira a validade.")
                    if ativa(s):return err("Já existe uma saída ativa.",409)
                    d[tipo]=s=nova(h,uid)
                elif acao=="classificar":
                    alvo=j.get("usuario");grupo=j.get("grupo");faixa=j.get("faixa")
                    if type(alvo) is not int or alvo not in ps or grupo not in ("H","M") or faixa not in FAIXAS:raise ValueError("Confira o participante e a classificação.")
                    if any(ativa(d[t]) and any(alvo in r["ids"] for r in d[t]["recebidas"].values()) for t in TIPOS):
                        return err("Este participante já recebeu uma designação ativa. Encerre antes de editar a classificação.",409)
                    nc=d["nc"]
                    if ativa(nc) and any(alvo in x["ids"] and c.execute("SELECT 1 FROM nc_listas WHERE id=? AND fechada IS NULL AND expira>?",(lid,time.time())).fetchone() for lid,x in listar_vinculos_nc(c,cid,nc["id"])):
                        return err("Este participante tem lista de Não em Casa ativa. Encerre antes de editar a classificação.",409)
                    salvar(c,"saida_classificacao:"+str(alvo),{"grupo":grupo,"faixa":faixa})
                    for t in TIPOS:
                        if ativa(d[t]):d[t]["grupos"]=[]
                    auditar(c,"classificacao_saida","Classificação de participante #"+str(alvo),cong=cid)
                elif acao=="novo":
                    nome=" ".join(str(j.get("nome") or "").split());v=j.get("vinculo")
                    if not 2<=len(nome)<=80 or v not in ("sarandi","fora"):raise ValueError("Informe nome e vínculo.")
                    u=inserir_usuario(c,nome,"","","publicador",v,cid)
                    auditar(c,"novo_usuario",f"Cadastro #{u['id']}: {u['nome']} (Publicador). Convite pendente.",cong=cid)
                else:
                    if not ativa(s) or j.get("id")!=s["id"]:return err("A saída não está ativa. Atualize a tela.",409)
                    if acao!="presenca" and j.get("rev")!=d["rev"]:return err("A saída mudou. Atualize antes de confirmar.",409)
                    if acao=="presenca":
                        alvo=j.get("usuario",uid);pres=j.get("presente")
                        if type(alvo) is not int or alvo not in ps or type(pres) is not bool:raise ValueError("Confira o participante.")
                        if alvo!=uid and not gestor:return err("Só podes alterar tua presença.",403)
                        if pres and alvo not in s["presentes"]:
                            outro="nc" if tipo=="designacao" else "designacao"
                            retirar(c,cid,d[outro],outro,alvo)
                            s["presentes"].append(alvo);s["grupos"]=[]
                        elif not pres:retirar(c,cid,s,tipo,alvo)
                    elif acao=="prazo":
                        h=j.get("horas")
                        if type(h) is not int or h not in PRAZOS:raise ValueError("Confira a validade.")
                        if tipo=="nc" and any(c.execute("SELECT 1 FROM nc_listas WHERE id=? AND fechada IS NULL AND expira>?",(lid,time.time())).fetchone() for lid,_ in listar_vinculos_nc(c,cid,s["id"])):
                            return err("Há listas ativas; a validade delas deve ser preservada.",409)
                        s["horas"]=h;s["expira"]=time.time()+3600*h
                    elif acao=="previa":
                        grupos=j.get("grupos");validar_grupos(grupos,s["presentes"],ps)
                        if tipo=="designacao":
                            cfg=j.get("config")
                            if not isinstance(cfg,dict) or len(cfg)>999:raise ValueError("Confira territórios.")
                            mapas=mapa(c,cid);capacidades={}
                            for key,v in cfg.items():
                                if not isinstance(key,str) or not key.isdigit() or not isinstance(v,dict):raise ValueError("Território inválido.")
                                n=int(key);q=mapas.get(n);cap=v.get("limite");qs=v.get("quadras")
                                if not q or type(cap) is not int or not 1<=cap<=20 or not isinstance(qs,list) or any(type(k) is not int or not 1<=k<=q for k in qs) or len(set(qs))!=len(qs):raise ValueError("Confira a quantidade de quadras cadastradas.")
                                capacidades.update({f"{n}:{k}":cap for k in qs})
                            usados={}
                            for grupo in grupos:
                                qs=grupo.get("quadras",[])
                                if not isinstance(qs,list) or any(type(k) is not str or k not in capacidades for k in qs) or len(set(qs))!=len(qs):raise ValueError("Confira as quadras atribuídas.")
                                for k in qs:
                                    usados[k]=usados.get(k,0)+1
                                    if usados[k]>capacidades[k]:raise ValueError("Limite de duplas por quadra excedido.")
                            s["config"]=cfg
                        s["grupos"]=[{"ids":grupo["ids"],"quadras":grupo.get("quadras",[]) if tipo=="designacao" else []} for grupo in grupos]
                    elif acao=="ajustar_quadra" and tipo=="designacao":
                        ids=j.get("usuarios");k=j.get("quadra");pres=j.get("marcar")
                        if not isinstance(ids,list) or not isinstance(k,str) or type(pres) is not bool or not re.fullmatch(r"[1-9][0-9]{0,2}:[1-9][0-9]?",k):raise ValueError("Confira a dupla e a quadra.")
                        gp=next((x for x in s["grupos"] if x["ids"]==ids),None)
                        if gp is None:raise ValueError("Dupla não encontrada.")
                        n,q=map(int,k.split(":"));cfg=s["config"].get(str(n),{})
                        if not mapa(c,cid).get(n) or q>mapa(c,cid)[n] or q not in cfg.get("quadras",[]):raise ValueError("Quadra indisponível.")
                        if pres and k not in gp["quadras"]:
                            ocupadas=sum(k in x["quadras"] for x in s["grupos"])
                            if ocupadas>=cfg.get("limite",0):
                                if gp["quadras"] or j.get("exceder") is not True:return err("Quadra no limite. Só é permitido incluir manualmente uma dupla ainda sem quadra, confirmando o excesso.",409)
                                gp.setdefault("excessos",[]).append(k)
                                auditar(c,"saida_excesso_manual",f"Quadra {k} recebeu uma dupla adicional por decisão da liderança.",cong=cid)
                            gp["quadras"].append(k)
                        elif not pres and k in gp["quadras"]:
                            gp["quadras"].remove(k);gp["excessos"]=[v for v in gp.get("excessos",[]) if v!=k]
                    elif acao=="enviar" and tipo=="designacao":
                        validar_grupos(s["grupos"],s["presentes"],ps)
                        if any(not x["quadras"] for x in s["grupos"]):raise ValueError("Há duplas sem quadras. Complete a prévia.")
                        mapas=mapa(c,cid);usados={}
                        for gp in s["grupos"]:
                            for k in gp["quadras"]:
                                n,q=map(int,k.split(":"));cfg=s["config"].get(str(n),{})
                                if not mapas.get(n) or q>mapas[n] or q not in cfg.get("quadras",[]):raise ValueError("O território mudou. Gere a prévia novamente.")
                                if k not in gp.get("excessos",[]):
                                    usados[k]=usados.get(k,0)+1
                                    if usados[k]>cfg.get("limite",0):raise ValueError("Limite automático de duplas por quadra excedido.")
                        alvos=j.get("usuarios")
                        if not isinstance(alvos,list) or not alvos or any(type(i) is not int or i not in s["presentes"] for i in alvos):raise ValueError("Confira os destinatários.")
                        enviadas=[]
                        for gp in s["grupos"]:
                            if any(i in alvos for i in gp["ids"]):
                                enviadas.append(gp)
                                for i in gp["ids"]:
                                    if i in alvos:s["recebidas"][str(i)]={**gp,"revisar":False,"quantidades":{str(n):q for n,q in mapa(c,cid).items() if q and any(k.startswith(str(n)+":") for k in gp["quadras"])}}
                        historico_add(d,enviadas)
                    elif acao=="encerrar":
                        s["encerrada"]=True
                        if tipo=="nc":encerrar_nc(c,cid,s["id"])
                    elif acao=="encerrar_grupo" and tipo=="designacao":
                        ids=j.get("usuarios")
                        if not isinstance(ids,list) or not any(set(x["ids"])==set(ids) for x in s["grupos"]):raise ValueError("Dupla não encontrada.")
                        for i in ids:s["recebidas"].pop(str(i),None)
                        s["grupos"]=[x for x in s["grupos"] if set(x["ids"])!=set(ids)]
                        s["presentes"]=[i for i in s["presentes"] if i not in ids]
                    else:raise ValueError("Ação inválida.")
                gravar_estado(c,cid,d)
                return resp(vista(c,d,tipo))
        except ValueError as e:return err(str(e))
        except sqlite3.IntegrityError:return err("Já existe um usuário com esse nome.",409)
