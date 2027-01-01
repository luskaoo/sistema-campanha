"""Saídas de trabalho: estado por congregação e turno, escrito atomicamente.
Não modifica visitas nem o esquema do banco. Os publicadores recebem apenas a própria designação.
"""
import json
import hashlib
from pathlib import Path
from io import BytesIO
import time
import secrets
import sqlite3
import re
from contextlib import closing
from datetime import datetime, timezone, timedelta
from flask import g, jsonify, request, send_file

TIPOS=("designacao","nc")
GESTORES=("master","admin","dirigente")
FAIXAS=("Adulto","Jovem adulto","Adolescente","Criança")
PRAZOS=(2,4,8,12)
# Reserva compatível com as consultas SQL e caches antigos. Nunca é uma validade de link.
SEM_PRAZO=253402214400
VALIDADE_LINK=8*3600

def manual(s):
    return bool(s and s.get("encerramento_manual"))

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
    return bool(s and not s.get("encerrada") and (manual(s) or s["expira"]>(time.time() if agora is None else agora)))

def responsavel_saida(s, ator):
    return ator["tipo"] in GESTORES and (not ativa(s) or ator["tipo"]=="master" or s.get("dirigente")==ator["id"])

def ajudante_saida(s, ator):
    return bool(ativa(s) and ator["id"] in s.get("ajudantes",[]) and not responsavel_saida(s,ator))

def gerencia_saida(s, ator):
    return responsavel_saida(s,ator) or ajudante_saida(s,ator)

def membros(c,cid,d):
    # Masters são globais; os outros usuários são estritamente da congregação, e todos precisam estar ativos.
    ps={r["id"]:{**dict(r),**ler(c,"saida_classificacao:"+str(r["id"]),{"grupo":"","faixa":""})}
            for r in c.execute("""SELECT id,nome,tipo,vinculo,senha<>'' AS entra,chegada,saida
                FROM usuarios WHERE ativo=1 AND (congregacao_id=? OR tipo='master') ORDER BY chave_nome""",(cid,))}
    rel={i:ler(c,"saida_conjuge:"+str(i),None) for i in ps}
    for i,p in ps.items():
        outro=rel[i]
        p["conjuge"]=outro if type(outro) is int and outro!=i and rel.get(outro)==i else None
    return ps

def nova(horas,uid):
    agora=time.time()
    return {"id":secrets.token_hex(12),"inicio":agora,"expira":SEM_PRAZO,"horas":horas,"encerramento_manual":True,"encerrada":False,
            "dirigente":uid,"ajudantes":[],"presentes":[],"grupos":[],"config":{},"recebidas":{},"avisos":[]}

def limite_quadra(cfg,q):
    """Capacidade específica desta quadra na saída; compatível com turnos anteriores."""
    return cfg.get("limites",{}).get(str(q),cfg.get("limite",0))


def chave_grupo(ids):
    return ":".join(map(str,sorted(ids)))

# O vínculo histórico "sarandi" identifica o voluntário local aprovado.
# Convidados podem trabalhar entre si ou com voluntários; nunca com publicador sem A2.
def aprovado_a2(p):
    return p.get("vinculo") == "sarandi"

def validar_a2(ps):
    if any(p.get("vinculo") not in ("sarandi","publicador","fora") for p in ps):
        raise ValueError("Confirme o vínculo dos participantes antes de designar.")
    convidados=any(p.get("vinculo")=="fora" for p in ps)
    if convidados and any(p.get("vinculo")=="publicador" for p in ps):
        raise ValueError("Convidado não pode trabalhar com publicador sem A2 aprovada.")
    if convidados and len(ps)<2:
        raise ValueError("Convidado precisa de companhia: outro convidado ou voluntário com A2 aprovada.")

def casal_confirmado(ids,ps):
    return (len(ids)==2 and set(p.get("grupo") for p in ps)=={"H","M"}
            and all(p.get("faixa") in ("Adulto","Jovem adulto") for p in ps)
            and ps[0].get("conjuge")==ids[1] and ps[1].get("conjuge")==ids[0])


def validar_grupos(grupos, presentes, pessoas, permitir_manual=False):
    if not isinstance(grupos,list) or not 1<=len(grupos)<=160:
        raise ValueError("Gere pelo menos uma designação.")
    todos=[]
    for grupo in grupos:
        ids=grupo.get("ids") if isinstance(grupo,dict) else None
        if not isinstance(ids,list) or len(ids) not in (1,2,3) or any(type(i) is not int or i not in pessoas for i in ids):
            raise ValueError("Confira a composição das duplas.")
        if permitir_manual and grupo.get("manual") is True:
            todos+=ids
            continue
        ps=[pessoas[i] for i in ids]
        menores=[p for p in ps if p["faixa"] in ("Adolescente","Criança")]
        if any(p["grupo"] not in ("H","M") or p["faixa"] not in FAIXAS for p in ps):
            raise ValueError("Confirme grupo e faixa etária de todas as pessoas presentes.")
        if (len({p["grupo"] for p in ps})!=1 and not casal_confirmado(ids,ps)) or len(menores)>1 or (menores and (len(ids)==1 or menores[0]["faixa"]=="Criança" and len(ids)!=3)):
            raise ValueError("Duplas do mesmo grupo ou casal cadastrado; adolescente com adulto e criança com dois adultos.")
        validar_a2(ps)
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

def retirar_da_lista_nc(c,cid,s,uid):
    """Desliga somente quem saiu. Mantém lista, casas e histórico dos demais."""
    grupos={}
    for lid,x in listar_vinculos_nc(c,cid,s["id"]):
        if uid not in x["ids"]:continue
        l=c.execute("SELECT * FROM nc_listas WHERE id=? AND cong=? AND fechada IS NULL AND expira>?",(lid,cid,time.time())).fetchone()
        if not l:continue
        atuais=[i for i in x["ids"] if i in s["presentes"]]
        grupos[tuple(x["ids"])]=atuais
        if not atuais:
            c.execute("UPDATE nc_listas SET fechada=COALESCE(fechada,?) WHERE id=? AND cong=?",(time.time(),lid,cid))
            continue
        nomes=dict(zip(x["ids"],x["nomes"]))
        anteriores={**x.get("autores_anteriores",{}),**{str(i):n for i,n in nomes.items()}}
        c.execute("UPDATE nc_listas SET usuario=?,nome=? WHERE id=? AND cong=?",(atuais[0],nomes[atuais[0]],lid,cid))
        salvar(c,"saida_nc_lista:"+str(lid),{**x,"ids":atuais,"nomes":[nomes[i] for i in atuais],"autores_anteriores":anteriores})
        # The old shared bearer link must not attribute new attempts to the wrong person.
        c.execute("DELETE FROM nc_links WHERE lista=?",(lid,))
    return grupos

def trabalhos(c,cid,s,tipo):
    if not ativa(s):return {}
    presentes=set(s["presentes"]);out={}
    if tipo=="designacao":
        for key,r in s["recebidas"].items():
            if not r.get("revisar"):
                for uid in r["ids"]:
                    if uid in presentes:out.setdefault(uid,r)
            if int(key) in presentes:out[int(key)]=r
        for gp in s["grupos"]:
            if chave_grupo(gp["ids"]) in s.get("links",{}):
                for uid in gp["ids"]:
                    if uid in presentes:out.setdefault(uid,gp)
    else:
        ativos={r[0] for r in c.execute("SELECT id FROM nc_listas WHERE cong=? AND fechada IS NULL AND expira>?",(cid,time.time()))}
        for lid,x in listar_vinculos_nc(c,cid,s["id"]):
            if lid in ativos:
                for uid in x["ids"]:
                    if uid in presentes:out.setdefault(uid,{"ids":x["ids"],"lista":lid})
    return out

def trabalho(c,cid,s,tipo,uid):
    return trabalhos(c,cid,s,tipo).get(uid)

def retirar(c,cid,s,tipo,uid,observacao="",autor=None):
    if not ativa(s) or uid not in s["presentes"]:return
    atividade=trabalho(c,cid,s,tipo,uid)
    s["presentes"].remove(uid)
    if atividade:
        registro={"id":uid,"quando":time.time(),"observacao":observacao,"autor":autor or uid,"ids":atividade["ids"],"quadras":atividade.get("quadras",[])}
        if tipo=="designacao":
            registro["recebidos"]=[int(k) for k,r in s["recebidas"].items() if r["ids"]==atividade["ids"] and r.get("quadras")==atividade.get("quadras")]

        s["saidas_registradas"]=(s.get("saidas_registradas",[])+[registro])[-300:]
    for key,d in list(s["recebidas"].items()):
        if uid in d["ids"]:
            if int(key)==uid:del s["recebidas"][key]
            else:d["revisar"]=True
    if tipo=="nc":
        restantes=retirar_da_lista_nc(c,cid,s,uid)
        s["grupos"]=[{**gp,"ids":restantes[tuple(gp["ids"])]} if uid in gp["ids"] else gp for gp in s["grupos"] if uid not in gp["ids"] or restantes.get(tuple(gp["ids"]))]
    else:
        s["grupos"]=[gp for gp in s["grupos"] if uid not in gp["ids"]]
    s["links"]={k:v for k,v in s.get("links",{}).items() if str(uid) not in k.split(":")}
    s["avisos"].append({"id":uid,"quando":time.time()})
    s["avisos"]=s["avisos"][-50:]

def registrar_retorno(s,uid):
    for r in reversed(s.get("saidas_registradas",[])):
        if r["id"]==uid and not r.get("retornou"):
            r["retornou"]=time.time()
            break

def retomar_designacao(s,uid,ps,mapas,aplicar=False):
    """Restore only an already authorized assignment when still available.
    Never create a new pair or exceed the current block capacity.
    Existing links remain revoked and must be reissued by the leader.
    """
    if not ativa(s) or uid not in s["presentes"] or str(uid) in s["recebidas"]:return False
    registros=s.get("saidas_registradas",[])
    r=next((v for v in reversed(registros) if v["id"]==uid),None);legado=False
    if not r:
        # v148 recorded the withdrawal only as an aviso. Restore only if a
        # surviving partner's exact delivered assignment confirms it.
        aviso=next((v for v in reversed(s.get("avisos",[])) if v["id"]==uid),None)
        candidatos={chave_grupo(v["ids"]):v for v in s["recebidas"].values() if v.get("revisar") and uid in v["ids"] and v.get("quadras")}
        if not aviso or len(candidatos)!=1:return False
        anterior=next(iter(candidatos.values()))
        r={"id":uid,"quando":aviso["quando"],"retornou":time.time(),"observacao":"","autor":uid,"ids":anterior["ids"],"quadras":anterior["quadras"]}
        legado=True
    if r.get("quando",0)<=s.get("reiniciada_em",0) or not r.get("retornou") or r.get("restaurada") or not r.get("quadras") and uid not in r.get("recebidos",[]):return False
    ids=r["ids"];qs=r["quadras"];grupo={"ids":ids,"quadras":qs}
    if not all(i in s["presentes"] and i in ps for i in ids):return False
    if "recebidos" in r and uid not in r["recebidos"]:return False
    if any(v["id"] in ids and v["id"]!=uid and v["quando"]>r["quando"] for v in registros):return False
    grupos_ativos={chave_grupo(gp["ids"]):gp for gp in s["grupos"]}
    for gp in s["recebidas"].values():
        if not gp.get("revisar") and all(i in s["presentes"] for i in gp["ids"]):
            grupos_ativos.setdefault(chave_grupo(gp["ids"]),gp)
    if any(set(gp["ids"])&set(ids) for gp in grupos_ativos.values()):return False
    try:validar_grupos([grupo],ids,ps)
    except ValueError:return False
    for i in ids:
        if i==uid:continue
        outro=s["recebidas"].get(str(i))
        if outro:
            if not outro.get("revisar") or outro["ids"]!=ids or outro.get("quadras")!=qs:return False
        elif "recebidos" not in r or i in r["recebidos"]:return False
    quantidades={}
    for k in qs:
        try:n,q=map(int,k.split(":"))
        except (ValueError,AttributeError):return False
        cfg=s["config"].get(str(n),{});maxq=mapas.get(n)
        if not maxq or q not in cfg.get("quadras",[]) or q>maxq:return False
        if sum(k in gp["quadras"] for gp in grupos_ativos.values())>=limite_quadra(cfg,q):return False
        quantidades[str(n)]=maxq
    if aplicar:
        s["grupos"].append(grupo)
        # Restore only the returning publisher and existing recipients of
        # that exact original assignment. No new dispatch to other people.
        for i in ids:
            if i==uid or str(i) in s["recebidas"]:
                s["recebidas"][str(i)]={**grupo,"revisar":False,"quantidades":quantidades}
        r["restaurada"]=time.time()
        if legado:s.setdefault("saidas_registradas",[]).append(r)
    return True

def companhias_quadra(s,recebida,pessoas):
    """Só grupos com designação enviada e quadra coincidente; nunca revela a prévia."""
    if not recebida or recebida.get("revisar") or not recebida.get("quadras"):
        return []
    proprios=set(recebida["ids"]);quadras=set(recebida["quadras"]);presentes=set(s["presentes"])
    grupos={}
    for r in s["recebidas"].values():
        ids=r.get("ids",[]);comuns=quadras.intersection(r.get("quadras",[]))
        if not ids or r.get("revisar") or not comuns or proprios.intersection(ids) or not all(i in presentes and i in pessoas for i in ids):continue
        chave=chave_grupo(ids)
        if chave not in grupos:grupos[chave]={"nomes":[pessoas[i]["nome"] for i in ids],"quadras":set()}
        grupos[chave]["quadras"].update(comuns)
    return [{"nomes":v["nomes"],"quadras":sorted(v["quadras"],key=lambda q:tuple(map(int,q.split(":"))))} for v in grupos.values()]


def grupos_territorio_publicador(s,recebida,pessoas):
    """Grupos enviados e presentes, somente nos territórios da própria designação."""
    if not recebida or recebida.get("revisar") or not recebida.get("quadras"):
        return {}
    territorios={q.split(":")[0] for q in recebida["quadras"]}
    presentes=set(s["presentes"]);quadras={}
    for r in s["recebidas"].values():
        ids=r.get("ids",[])
        if not ids or r.get("revisar") or not all(i in presentes and i in pessoas for i in ids):continue
        for q in r.get("quadras",[]):
            if q.split(":")[0] not in territorios:continue
            quadras.setdefault(q,{})[chave_grupo(ids)]=[pessoas[i]["nome"] for i in ids]
    return {q:list(grupos.values()) for q,grupos in quadras.items()}


def estado_link(c,cid,s,info,digest,ps,mapas):
    if not ativa(s) or s["id"]!=info.get("sid") or info.get("expira",0)<=time.time():return None
    ids=info.get("ids",[])
    gp=next((x for x in s["grupos"] if x["ids"]==ids and x["quadras"]==info.get("quadras")),None)
    if not gp or not gp["quadras"] or not all(i in ps and i in s["presentes"] for i in ids):return None
    if s.get("links",{}).get(chave_grupo(ids))!=digest:return None
    if any(int(k.split(":")[0]) not in mapas or not mapas[int(k.split(":")[0])] or int(k.split(":")[1])>mapas[int(k.split(":")[0])] for k in gp["quadras"]):return None
    return gp

def territorios_enviados(s):
    return sorted(set(s.get("territorios_enviados",[])) | {
        int(q.split(":")[0]) for r in s.get("recebidas",{}).values() for q in r.get("quadras",[])
    })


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

def registrar(app, db, exige, corpo, inserir_usuario, auditar, titulo_limpo, chave_nome, pasta_mapas, quadras_salvas, tipo_mapa, mapa_max, mapa_publico, confirmar_trabalho):
    def resp(x,status=200):
        r=jsonify(x);r.status_code=status;r.headers["Cache-Control"]="private, no-store";return r
    def err(t,status=400):return resp({"erro":t},status)
    def mapa(c,cid):
        from pathlib import Path
        p=Path(pasta_mapas(cid))
        return {int(f.stem):quadras_salvas(c,cid,int(f.stem)) for f in p.glob("*.img")
                if f.stem.isdigit() and 1<=int(f.stem)<=999 and not (p/(f.stem+".inativo")).exists()}
    def vista(c,d,tipo,alvo=None):
        s=d[tipo];uid=g.eu["id"] if alvo is None else alvo;modo=alvo is None and gerencia_saida(s,g.eu)
        ps=membros(c,g.cong,d)
        a=ativa(s)
        recebida=s["recebidas"].get(str(uid)) if a else None
        if a and tipo=="nc":
            for lid,x in listar_vinculos_nc(c,g.cong,s["id"]):
                if uid in x["ids"] and c.execute("SELECT 1 FROM nc_listas WHERE id=? AND no_app=1 AND fechada IS NULL AND expira>?",(lid,time.time())).fetchone():
                    recebida={"ids":x["ids"],"nomes":x["nomes"]};break
        if recebida:
            recebida={**recebida,"nomes":recebida.get("nomes") or [ps[i]["nome"] for i in recebida["ids"] if i in ps]}
            if tipo=="designacao":
                recebida["companhias_quadra"]=companhias_quadra(s,recebida,ps)
                recebida["grupos_territorio"]=grupos_territorio_publicador(s,recebida,ps)
                recebida["modo_saida"]=s.get("modo_designacao") or ("territorio" if s.get("config") else "pares")
        out={"rev":d["rev"],"ativa":a,"gerencia":modo,"pode_compartilhar":bool(modo and a and responsavel_saida(s,g.eu)),"pode_encerrar":bool(modo and gerencia_saida(s,g.eu)),"ajudante":bool(modo and ajudante_saida(s,g.eu)),"presente":bool(a and uid in s["presentes"]),
             "expira":s["expira"] if a else None,"encerramento_manual":bool(a and manual(s)),"recebida":recebida,"id":s["id"] if a else None}
        outra=d["nc" if tipo=="designacao" else "designacao"]
        out["outra_saida_ativa"]=ativa(outra)
        out["presente_outra_saida"]=bool(ativa(outra) and uid in outra["presentes"])
        if a:
            registros=s.get("saidas_registradas",[])
            trabalhando=trabalhos(c,g.cong,s,tipo)
            out["em_trabalho"]=uid in trabalhando
            if tipo=="designacao" and uid in s["presentes"] and not recebida and (any(r["id"]==uid and r.get("retornou") and not r.get("restaurada") for r in registros) or any(r["id"]==uid for r in s.get("avisos",[]))):
                out["pode_retomar"]=retomar_designacao(s,uid,ps,mapa(c,g.cong))
            out["saida_registrada"]=next(({k:r[k] for k in ("quando","observacao")} for r in reversed(registros) if r["id"]==uid and not r.get("retornou")),None) if uid not in s["presentes"] else None
            out["aguardando_revisao"]=bool(uid in s["presentes"] and not recebida and any(uid in r["ids"] and r["id"]!=uid and r.get("quando",0)>s.get("reiniciada_em",0) for r in registros))
        if modo:
            out.update(pessoas=list(ps.values()),territorios=mapa(c,g.cong),historico=d["historico"],turno=s if a else None,responsavel=ps.get(s.get("dirigente"),{}).get("nome") if a else None)
            out["em_trabalho_ids"]=list(trabalhando) if a else []
            if s and not a and s.get("encerrada_nome") and s.get("encerrada_em"):
                out["ultimo_encerramento"]={"nome":s["encerrada_nome"],"quando":s["encerrada_em"]}
        return out
    @app.get("/api/saidas/designacao/visualizar-publicador/<int:uid>")
    @exige()
    def visualizar_publicador(uid):
        with closing(db()) as c:
            d=estado(c,g.cong);ps=membros(c,g.cong,d)
            if not gerencia_saida(d["designacao"],g.eu):return err("Somente quem iniciou a saída ou o Master pode gerenciar.",403)
            if uid not in ps or ps[uid]["tipo"]=="master" and uid!=g.eu["id"]:
                return err("Participante indisponível.",404)
            return resp(vista(c,d,"designacao",alvo=uid))

    @app.get("/api/saidas/designacao/simulacao")
    @exige("master")
    def simulacao_designacao():
        # Read-only name/classification snapshot, with synthetic negative IDs so
        # even an erroneous mutation cannot address any real participant.
        with closing(db()) as c:
            base=membros(c,g.cong,{})
            neg={uid:-i for i,uid in enumerate(base,1)}
            pessoas=[{"id":neg[uid],"nome":p["nome"],"tipo":p["tipo"],"vinculo":p["vinculo"],"grupo":p["grupo"],"faixa":p["faixa"],"entra":bool(p["entra"]),"conjuge":neg.get(p["conjuge"])}
                     for uid,p in base.items()]
            return resp({"territorios":mapa(c,g.cong),"congregacao":g.cong,"pessoas":pessoas})

    @app.get("/api/saidas/<tipo>")
    @exige()
    def consultar(tipo):
        if tipo not in TIPOS:return err("Saída não encontrada.",404)
        with closing(db()) as c:return resp(vista(c,estado(c,g.cong),tipo))

    @app.post("/api/saidas/designacao/link")
    @exige()
    def link_designacao():
        j=corpo();cid=g.cong
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            d=estado(c,cid);s=d["designacao"];ps=membros(c,cid,d)
            if not gerencia_saida(s,g.eu):return err("Somente quem iniciou a saída ou o Master pode gerenciar.",403)
            if not ativa(s) or j.get("id")!=s["id"] or j.get("rev")!=d["rev"]:return err("Atualize a designação antes de compartilhar.",409)
            ids=j.get("usuarios")
            if not isinstance(ids,list) or not ids or any(type(i) is not int for i in ids):return err("Confira a dupla.")
            gp=next((x for x in s["grupos"] if x["ids"]==ids),None)
            if not gp or not gp["quadras"]:return err("Designa as quadras antes de compartilhar.")
            try:validar_grupos([gp],ids,ps)
            except ValueError as e:return err(str(e),409)
            token=secrets.token_urlsafe(32);digest=hashlib.sha256(token.encode()).hexdigest()
            info={"cid":cid,"sid":s["id"],"ids":gp["ids"],"quadras":gp["quadras"],"expira":min(s["expira"],time.time()+VALIDADE_LINK) if manual(s) else s["expira"]}
            chave=chave_grupo(ids);s.setdefault("links",{})[chave]=digest
            if estado_link(c,cid,s,info,digest,ps,mapa(c,cid)) is None:
                c.rollback();return err("Designação indisponível.",409)
            salvar(c,"saida_des_link:"+digest,info)
            s.setdefault("publicada_em",time.time())
            gravar_estado(c,cid,d)
            return resp({"link":"/designacao-publica.html#"+token,"rev":d["rev"],"expira":info["expira"],"digest":digest})

    @app.post("/api/saidas/designacao/externo")
    def designacao_externa():
        j=corpo();token=j.get("token")
        invalido="Este link venceu, foi substituído ou não está mais disponível. Peça um novo ao dirigente."
        if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):return err(invalido,404)
        digest=hashlib.sha256(token.encode()).hexdigest()
        with closing(db()) as c:
            info=ler(c,"saida_des_link:"+digest,None)
            if not info:return err(invalido,404)
            cid=info["cid"]
            if not c.execute("SELECT 1 FROM congregacoes WHERE id=? AND NOT EXISTS(SELECT 1 FROM congregacoes_inativas WHERE congregacao_id=?)",(cid,cid)).fetchone():return err(invalido,404)
            d=estado(c,cid);s=d["designacao"];ps=membros(c,cid,d);mapas=mapa(c,cid)
            gp=estado_link(c,cid,s,info,digest,ps,mapas)
            if not gp:return err(invalido,404)
            nums={int(k.split(":")[0]) for k in gp["quadras"]}
            if j.get("acao")=="mapa":
                n=j.get("numero")
                if type(n) is not int or n not in nums:return err(invalido,404)
                try:
                    with open(Path(pasta_mapas(cid))/f"{n}.img","rb") as f: dados=f.read(mapa_max+1)
                except OSError:return err("Mapa indisponível.",404)
                mime=tipo_mapa(dados) if len(dados)<=mapa_max else None
                if not mime:return err("Mapa indisponível.",404)
                r=send_file(BytesIO(dados),mimetype=mime,conditional=False,etag=False)
                r.headers["Cache-Control"]="private, no-store";r.headers["X-Content-Type-Options"]="nosniff";return r
            if j.get("acao") not in (None,"consultar"):return err("Ação inválida.")
            return resp({"nomes":[ps[i]["nome"] for i in gp["ids"]],"quadras":gp["quadras"],"expira":min(s["expira"],info["expira"]),"congregacao":cid,"quantidades":{str(n):mapas[n] for n in nums},"mapa":mapa_publico(cid,nums)})

    @app.post("/api/saidas/<tipo>")
    @exige()
    def agir(tipo):
        if tipo not in TIPOS:return err("Saída não encontrada.",404)
        j=corpo();acao=j.get("acao");uid=g.eu["id"];cid=g.cong
        try:
            with closing(db()) as c,c:
                c.execute("BEGIN IMMEDIATE")
                d=estado(c,cid);s=d[tipo];ps=membros(c,cid,d)
                gestor=gerencia_saida(s,g.eu)
                if not gestor and (acao not in ("presenca","retomar") or acao=="presenca" and j.get("usuario",uid)!=uid):
                    return err("Somente o responsável, seus ajudantes ou o Master podem gerenciar.",403)
                if ajudante_saida(s,g.eu) and acao in ("iniciar","reiniciar","ajudantes","casal","novo","prazo"):
                    return err("Esta ação é exclusiva do responsável ou do Master.",403)
                if acao=="ajudantes":
                    if not ativa(s) or not responsavel_saida(s,g.eu) or j.get("id")!=s["id"] or j.get("rev")!=d["rev"]:
                        return err("A saída mudou ou você não é o responsável. Atualize.",409)
                    if j.get("anterior")!=s.get("ajudantes",[]):return err("Os ajudantes mudaram. Atualize antes de salvar.",409)
                    ids=j.get("usuarios")
                    if not isinstance(ids,list) or any(type(i) is not int or i not in ps or i==s["dirigente"] or ps[i]["tipo"]=="master" or not ps[i]["entra"] for i in ids) or len(set(ids))!=len(ids):
                        raise ValueError("Escolhe usuários ativos desta congregação com acesso ao Anotar.")
                    s["ajudantes"]=list(ids)
                    auditar(c,"saida_ajudantes",f"Ajudantes da saída {tipo}: "+", ".join("#"+str(i) for i in ids),cong=cid)
                elif acao=="iniciar":
                    h=j.get("horas",8)
                    if type(h) is not int or h not in PRAZOS:raise ValueError("Confira a validade.")
                    if ativa(s):return err("Já existe uma saída ativa.",409)
                    d[tipo]=s=nova(h,uid)
                elif acao in ("classificar","classificar_lote"):
                    registros=j.get("classificacoes") if acao=="classificar_lote" else [j]
                    if not isinstance(registros,list) or not 1<=len(registros)<=300:raise ValueError("Selecione as classificações a salvar.")
                    vistos=set();em_trabalho=set().union(*(trabalhos(c,cid,d[t],t) for t in TIPOS))
                    for item in registros:
                        if not isinstance(item,dict):raise ValueError("Confira a classificação.")
                        alvo=item.get("usuario");grupo=item.get("grupo");faixa=item.get("faixa")
                        if type(alvo) is not int or alvo not in ps or alvo in vistos or grupo not in ("H","M") or faixa not in FAIXAS:raise ValueError("Confira o participante e a classificação.")
                        vistos.add(alvo)
                        if ajudante_saida(s,g.eu) and alvo not in s["presentes"]:
                            return err("Classifica apenas participantes presentes nesta saída.",403)
                        if any(ativa(d[t]) and alvo in d[t]["presentes"] and not gerencia_saida(d[t],g.eu) for t in TIPOS):
                            return err("O participante está em uma saída de outro dirigente.",409)
                        outro=ps[alvo].get("conjuge")
                        if outro and (grupo==ps[outro]["grupo"] or faixa not in ("Adulto","Jovem adulto")):
                            return err("Retire o vínculo de cônjuge antes de mudar esta classificação.",409)
                        if acao=="classificar_lote":
                            papel=g.eu["tipo"];perfil=ps[alvo]["tipo"]
                            if (perfil=="master" and alvo!=uid) or (papel=="dirigente" and perfil!="publicador") or (papel=="admin" and perfil not in ("publicador","dirigente") and alvo!=uid):
                                return err("Participante fora da lista de usuários.",403)
                        if acao=="classificar_lote" and ps[alvo]["grupo"] in ("H","M") and ps[alvo]["faixa"] in FAIXAS and (ps[alvo]["grupo"],ps[alvo]["faixa"])!=(grupo,faixa):
                            return err("Uma classificação mudou. Atualize a lista antes de salvar.",409)
                        if alvo in em_trabalho:
                            return err("Este participante já recebeu uma designação ativa. Encerre antes de editar a classificação.",409)
                    # Validate the whole batch before making any writes.
                    for item in registros:
                        alvo=item["usuario"];grupo=item["grupo"];faixa=item["faixa"]
                        salvar(c,"saida_classificacao:"+str(alvo),{"grupo":grupo,"faixa":faixa})
                        for t in TIPOS:
                            if ativa(d[t]):d[t]["grupos"]=[gp for gp in d[t]["grupos"] if alvo not in gp["ids"]]
                        auditar(c,"classificacao_saida","Classificação de participante #"+str(alvo),cong=cid)
                elif acao=="casal":
                    alvo=j.get("usuario");outro=j.get("conjuge")
                    if type(alvo) is not int or alvo not in ps or (outro is not None and (type(outro) is not int or outro not in ps or outro==alvo)):
                        raise ValueError("Escolha dois participantes da congregação ativa.")
                    anterior=ler(c,"saida_conjuge:"+str(alvo),None)
                    if "anterior" not in j or j["anterior"]!=anterior:
                        return err("O cônjuge mudou. Atualize antes de salvar.",409)
                    if anterior is not None and anterior not in ps:
                        return err("Vínculo de cônjuge indisponível nesta congregação.",409)
                    afetados={i for i in (alvo,outro,anterior) if i is not None}
                    if any(ps[i]["tipo"]=="master" and i!=uid for i in afetados):
                        return err("Participante fora do escopo.",403)
                    if outro==anterior:return resp(vista(c,d,tipo))
                    if anterior is not None and outro is not None:
                        return err("Retire o cônjuge atual antes de vincular outro.",409)
                    if outro is not None:
                        if ler(c,"saida_conjuge:"+str(outro),None) is not None:
                            return err("Esta pessoa já possui cônjuge cadastrado.",409)
                        if {ps[alvo]["grupo"],ps[outro]["grupo"]}!={"H","M"} or any(ps[i]["faixa"] not in ("Adulto","Jovem adulto") for i in (alvo,outro)):
                            raise ValueError("Classifique os dois cônjuges como adultos de grupos diferentes.")
                    if any(i in trabalhos(c,cid,d[t],t) for t in TIPOS for i in afetados):
                        return err("Um dos participantes já tem designação ativa. Aguarde o encerramento.",409)
                    if anterior is not None:
                        if ler(c,"saida_conjuge:"+str(anterior),None)!=alvo:
                            return err("Vínculo de cônjuge inconsistente; confira o cadastro.",409)
                        salvar(c,"saida_conjuge:"+str(anterior),None)
                    salvar(c,"saida_conjuge:"+str(alvo),outro)
                    if outro is not None:salvar(c,"saida_conjuge:"+str(outro),alvo)
                    ps=membros(c,cid,d)
                    # Only discard an invalid, not-yet-published draft; live work was guarded above.
                    for t in TIPOS:
                        if ativa(d[t]):
                            validos=[]
                            for gp in d[t]["grupos"]:
                                if not afetados.intersection(gp["ids"]):validos.append(gp);continue
                                try:validar_grupos([gp],gp["ids"],ps)
                                except ValueError:continue
                                validos.append(gp)
                            d[t]["grupos"]=validos
                    auditar(c,"classificacao_casal","Vínculo de cônjuge atualizado.",cong=cid)
                elif acao=="novo":
                    nome=" ".join(str(j.get("nome") or "").split());v=j.get("vinculo")
                    if not 2<=len(nome)<=80 or v not in ("sarandi","publicador","fora"):raise ValueError("Informe nome e vínculo.")
                    if v=="sarandi" and g.eu["tipo"]!="master":return err("Só o master confirma A2 aprovada.",403)
                    u=inserir_usuario(c,nome,"","","publicador",v,cid)
                    auditar(c,"novo_usuario",f"Cadastro #{u['id']}: {u['nome']} (Publicador). Convite pendente.",cong=cid)
                else:
                    if not ativa(s) or j.get("id")!=s["id"]:return err("A saída não está ativa. Atualize a tela.",409)
                    if acao!="presenca" and j.get("rev")!=d["rev"]:return err("A saída mudou. Atualize antes de confirmar.",409)
                    if tipo=="designacao" and (s.get("publicada_em") or s.get("recebidas") or s.get("links")):
                        if acao in ("previa","trocar_dupla","ajustar_quadra","prazo","encerrar_grupo") and j.get("confirmar_edicao") is not True:
                            return err("Designação em consulta. Toca em Alterar designação antes de editar.",409)
                        s.setdefault("publicada_em",time.time())
                    if tipo=="designacao":
                        s["territorios_enviados"]=territorios_enviados(s)
                    if acao=="presenca":
                        alvo=j.get("usuario",uid);pres=j.get("presente")
                        if type(alvo) is not int or alvo not in ps or type(pres) is not bool:raise ValueError("Confira o participante.")
                        if alvo!=uid and not gestor:return err("Só podes alterar tua presença.",403)
                        outro="nc" if tipo=="designacao" else "designacao"
                        fonte=d[outro] if pres else s
                        fonte_tipo=outro if pres else tipo
                        movendo=(pres and alvo not in s["presentes"]) or (not pres and alvo in s["presentes"])
                        if movendo and pres and alvo!=uid and ativa(fonte) and alvo in fonte["presentes"] and not gerencia_saida(fonte,g.eu):
                            return err("Este participante está em outra saída. Ele deve marcar a própria presença ou pedir ao responsável.",409)
                        if not movendo:
                            return resp(vista(c,d,tipo))
                        if pres and ativa(fonte) and alvo in fonte["presentes"]:
                            if j.get("confirmar_troca") is not True or j.get("saida_origem")!=fonte["id"]:
                                return err("Esta pessoa está presente em outra saída. Confirme a troca antes de retirar a presença.",409)
                        obs=j.get("observacao","")
                        if not isinstance(obs,str) or len(obs)>500:raise ValueError("A observação deve ter até 500 caracteres.")
                        obs=obs.strip()
                        if movendo and trabalho(c,cid,fonte,fonte_tipo,alvo) and j.get("confirmar_saida") is not True:
                            return err("Confirma a retirada de presença e informa onde paraste.",409)
                        if pres and alvo not in s["presentes"]:
                            retirar(c,cid,d[outro],outro,alvo,obs,uid)
                            s["presentes"].append(alvo)
                            registrar_retorno(s,alvo)
                            if tipo=="designacao":retomar_designacao(s,alvo,ps,mapa(c,cid),aplicar=True)
                        elif not pres:retirar(c,cid,s,tipo,alvo,obs,uid)
                        auditar(c,"saida_presenca_"+tipo,("Marcou" if pres else "Retirou")+" presença #"+str(alvo)+" na saída "+s["id"],cong=cid)
                    elif acao=="retomar" and tipo=="designacao":
                        if j.get("usuario",uid)!=uid:return err("So podes retomar tua propria designacao.",403)
                        if not retomar_designacao(s,uid,ps,mapa(c,cid),aplicar=True):return err("Aguarda uma nova designacao do dirigente.",409)
                    elif acao=="prazo":
                        if manual(s):return err("Esta saída permanece aberta até o dirigente encerrar.",409)
                        h=j.get("horas")
                        if type(h) is not int or h not in PRAZOS:raise ValueError("Confira a validade.")
                        if tipo=="nc" and any(c.execute("SELECT 1 FROM nc_listas WHERE id=? AND fechada IS NULL AND expira>?",(lid,time.time())).fetchone() for lid,_ in listar_vinculos_nc(c,cid,s["id"])):
                            return err("Há listas ativas; a validade delas deve ser preservada.",409)
                        s["horas"]=h;s["expira"]=time.time()+3600*h
                    elif acao=="previa":
                        grupos=j.get("grupos")
                        if isinstance(grupos,list):
                            manuais={chave_grupo(gp["ids"]) for gp in s["grupos"] if gp.get("manual") is True}
                            for gp in grupos:
                                if isinstance(gp,dict) and isinstance(gp.get("ids"),list) and all(type(i) is int for i in gp["ids"]):
                                    gp["manual"]=chave_grupo(gp["ids"]) in manuais
                        if tipo=="designacao" and j.get("preservar_duplas") is True:
                            designados=[i for gp in s["grupos"] for i in gp["ids"]]
                            if not set(designados)<=set(s["presentes"]):raise ValueError("Confere as presenças dos grupos.")
                            validar_grupos(grupos,designados,ps,permitir_manual=True)
                            if [gp["ids"] for gp in grupos]!=[gp["ids"] for gp in s["grupos"]]:raise ValueError("Preserva a composição dos grupos ao definir quadras.")
                            s["modo_designacao"]="territorio"
                        elif tipo=="designacao" and j.get("pendentes_a2") is True:
                            ids=[i for gp in grupos if isinstance(gp,dict) and isinstance(gp.get("ids"),list) for i in gp["ids"]] if isinstance(grupos,list) else []
                            if any(type(i) is not int or i not in s["presentes"] for i in ids):raise ValueError("Confere as presenças dos grupos.")
                            validar_grupos(grupos,ids,ps,permitir_manual=True)
                        else:validar_grupos(grupos,s["presentes"],ps,permitir_manual=True)
                        if tipo=="designacao":
                            cfg=j.get("config")
                            if not isinstance(cfg,dict) or len(cfg)>999:raise ValueError("Confira territórios.")
                            mapas=mapa(c,cid);capacidades={};config_validada={}
                            for key,v in cfg.items():
                                if not isinstance(key,str) or not key.isdigit() or not isinstance(v,dict):raise ValueError("Território inválido.")
                                n=int(key);q=mapas.get(n);cap=v.get("limite");qs=v.get("quadras")
                                if not q or type(cap) is not int or not 1<=cap<=20 or not isinstance(qs,list) or any(type(k) is not int or not 1<=k<=q for k in qs) or len(set(qs))!=len(qs):raise ValueError("Confira a quantidade de quadras cadastradas.")
                                limites=v.get("limites",{})
                                if key!=str(n) or not isinstance(limites,dict) or any(not isinstance(k,str) or not k.isdigit() or k!=str(int(k)) or not 1<=int(k)<=q or type(l) is not int or not 0<=l<=20 for k,l in limites.items()):
                                    raise ValueError("Confira o limite individual das quadras (0 a 20).")
                                if any(limites.get(str(k),cap)==0 for k in qs):raise ValueError("Quadra com limite zero deve ficar fora da saída.")
                                config_validada[key]={"limite":cap,"quadras":qs,**({"limites":limites} if limites else {})}
                                capacidades.update({f"{n}:{k}":limite_quadra(config_validada[key],k) for k in qs})
                            usados={}
                            anteriores={chave_grupo(gp["ids"]):gp for gp in s["grupos"]}
                            for grupo in grupos:
                                qs=grupo.get("quadras",[])
                                if not isinstance(qs,list) or any(type(k) is not str or k not in capacidades for k in qs) or len(set(qs))!=len(qs):raise ValueError("Confira as quadras atribuídas.")
                                # Preserve only an already-authorized manual excess on an unchanged pair/block.
                                anterior=anteriores.get(chave_grupo(grupo["ids"]),{})
                                grupo["excessos"]=[k for k in anterior.get("excessos",[]) if k in anterior.get("quadras",[]) and k in qs]
                                for k in qs:
                                    if k not in grupo["excessos"]:
                                        usados[k]=usados.get(k,0)+1
                                        if usados[k]>capacidades[k]:raise ValueError("Limite de duplas por quadra excedido.")
                            s["config"]=config_validada
                        s["grupos"]=[{"ids":grupo["ids"],"quadras":grupo.get("quadras",[]) if tipo=="designacao" else [],
                                      **({"excessos":grupo["excessos"]} if tipo=="designacao" and grupo.get("excessos") else {}), **({"manual":True} if grupo.get("manual") is True else {})} for grupo in grupos]
                    elif acao=="trocar_dupla_nc" and tipo=="nc":
                        a,b=j.get("participante"),j.get("com")
                        la,lb=j.get("lista_a"),j.get("lista_b")
                        manual_override=j.get("manual") is True
                        if any(type(i) is not int for i in (a,b,la)) or a==b or la==lb or (type(lb) is not int and not (manual_override and lb is None)):
                            raise ValueError("Confira os participantes e as listas.")
                        lids=(la,lb) if lb is not None else (la,)
                        lis=[c.execute("SELECT * FROM nc_listas WHERE id=? AND cong=? AND fechada IS NULL AND expira>?",(lid,cid,time.time())).fetchone() for lid in lids]
                        if any(l is None for l in lis):return err("As listas mudaram. Atualize antes de trocar.",409)
                        vs=[vinculo_nc(c,l) for l in lis];va=vs[0];vb=vs[1] if len(vs)>1 else None
                        if not va or va["saida"]!=s["id"] or va["ids"]!=j.get("grupo_a") or a not in va["ids"] or (lb is not None and (not vb or vb["saida"]!=s["id"] or vb["ids"]!=j.get("grupo_b") or b not in vb["ids"])):
                            return err("As duplas mudaram. Atualize antes de trocar.",409)
                        envolvidos=va["ids"]+(vb["ids"] if vb else [b])
                        if len(envolvidos)!=len(set(envolvidos)) or not set(envolvidos)<=set(s["presentes"]):
                            return err("Confere as presenças antes de trocar.",409)
                        ga=next((gp for gp in s["grupos"] if gp["ids"]==va["ids"]),None)
                        gb=next((gp for gp in s["grupos"] if gp["ids"]==vb["ids"]),None) if vb else None
                        if not ga or (vb and (not gb or ga is gb)) or (not vb and any(b in gp["ids"] for gp in s["grupos"])):return err("A composição da saída mudou. Atualize.",409)
                        na=[b if i==a else i for i in va["ids"]];nb=[a if i==b else i for i in vb["ids"]] if vb else []
                        novos_grupos=[{"ids":na,"manual":manual_override}]+([{"ids":nb,"manual":manual_override}] if vb else [])
                        validar_grupos(novos_grupos,[i for gp in novos_grupos for i in gp["ids"]],ps,permitir_manual=manual_override)
                        for lid,x in listar_vinculos_nc(c,cid,s["id"]):
                            if lid not in lids and set(x["ids"]).intersection(envolvidos) and c.execute("SELECT 1 FROM nc_listas WHERE id=? AND fechada IS NULL AND expira>?",(lid,time.time())).fetchone():
                                return err("Um participante tem outra lista ativa. Atualize.",409)
                        for l in lis:
                            if c.execute("SELECT 1 FROM nc_casas a JOIN nc_retornos r ON r.casa=a.id WHERE a.lista=? AND r.estado='revisar' LIMIT 1",(l["id"],)).fetchone() or c.execute("SELECT 1 FROM nc_casas a JOIN nc_voltas v ON v.casa=a.id WHERE a.lista=? AND v.estado='revisar' LIMIT 1",(l["id"],)).fetchone():
                                return err("Confira os retornos pendentes antes de trocar.",409)
                        if j.get("confirmar_sincronizado") is not True:return err("Confirme que as duplas sincronizaram as anotações antes da troca.",409)
                        for l,v,novos,gp in zip(lis,vs,[na,nb],[ga,gb]):
                            c.execute("UPDATE nc_listas SET usuario=?,nome=? WHERE id=? AND cong=?",(novos[0],ps[novos[0]]["nome"],l["id"],cid))
                            salvar(c,"saida_nc_lista:"+str(l["id"]),{**v,"ids":novos,"nomes":[ps[i]["nome"] for i in novos],"autores_anteriores":{**v.get("autores_anteriores",{}),**{str(i):n for i,n in zip(v["ids"],v["nomes"])}}})
                            c.execute("DELETE FROM nc_links WHERE lista=?",(l["id"],))
                            gp["ids"]=novos
                            if manual_override:gp["manual"]=True
                        historico_add(d,[ga]+([gb] if gb else []))
                        auditar(c,"saida_nc_troca_dupla",f"Troca {'manual' if manual_override else 'compatível'} entre participantes #{a} e #{b}; endereços e retornos preservados.",cong=cid)
                    elif acao=="trocar_dupla" and tipo=="designacao":
                        a,b=j.get("participante"),j.get("com");manual_override=j.get("manual") is True
                        if type(a) is not int or type(b) is not int or a==b or a not in s["presentes"] or b not in s["presentes"]:
                            raise ValueError("Seleciona dois participantes presentes.")
                        ga=next((gp for gp in s["grupos"] if a in gp["ids"]),None)
                        gb=next((gp for gp in s["grupos"] if b in gp["ids"]),None)
                        if not ga or ga is gb or (not gb and not manual_override):raise ValueError("Seleciona participantes de grupos diferentes.")
                        if j.get("grupo_a")!=ga["ids"] or j.get("grupo_b")!=(gb["ids"] if gb else []):
                            return err("As duplas mudaram. Confere a prévia antes de trocar.",409)
                        envolvidos=ga["ids"]+(gb["ids"] if gb else [b])
                        if not set(envolvidos)<=set(s["presentes"]):raise ValueError("A presença mudou. Confere as duplas.")
                        na=[b if i==a else i for i in ga["ids"]];nb=[a if i==b else i for i in gb["ids"]] if gb else []
                        novos=[{"ids":na,"manual":manual_override}]+([{"ids":nb,"manual":manual_override}] if gb else [])
                        validar_grupos(novos,[i for gp in novos for i in gp["ids"]],ps,permitir_manual=manual_override)
                        publicados=[i for i in envolvidos if str(i) in s["recebidas"]]
                        if publicados and j.get("confirmar_publicadas") is not True:
                            return err("Confirma a troca das duplas já enviadas; será necessário reenviá-las.",409)
                        ga["ids"]=na
                        if manual_override:ga["manual"]=True
                        if gb:
                            gb["ids"]=nb
                            if manual_override:gb["manual"]=True
                        for i in publicados:s["recebidas"].pop(str(i),None)
                        auditar(c,"saida_troca_dupla",f"Troca {'manual' if manual_override else 'compatível'} entre participantes #{a} e #{b}; demais duplas e quadras preservadas.",cong=cid)
                    elif acao=="sugerir_pendentes" and tipo=="designacao":
                        # Append new groups only. Revision, congregation, presence, age and capacity remain authoritative.
                        novos=j.get("grupos")
                        if not isinstance(novos,list) or not 1<=len(novos)<=160-len(s["grupos"]) or any(not isinstance(gp,dict) or not isinstance(gp.get("ids"),list) for gp in novos):
                            raise ValueError("Confere os novos grupos.")
                        ids=[i for gp in novos for i in gp["ids"]]
                        validar_grupos(novos,ids,ps)
                        ocupados={i for gp in s["grupos"] for i in gp["ids"]}
                        if not set(ids)<=set(s["presentes"]) or ocupados.intersection(ids):return err("Algum participante já está designado ou saiu. Confere as pendências.",409)
                        mapas=mapa(c,cid);usados={}
                        for gp in s["grupos"]:
                            for k in gp["quadras"]:usados[k]=usados.get(k,0)+1
                        limpos=[]
                        for gp in novos:
                            qs=gp.get("quadras",[])
                            if not isinstance(qs,list) or len(qs)>1:raise ValueError("Confere a quadra do novo grupo.")
                            for k in qs:
                                if not isinstance(k,str) or not re.fullmatch(r"[1-9][0-9]{0,2}:[1-9][0-9]?",k):raise ValueError("Quadra inválida.")
                                n,q=map(int,k.split(":"));cfg=s["config"].get(str(n),{})
                                if q not in cfg.get("quadras",[]) or q>mapas.get(n,0) or usados.get(k,0)>=limite_quadra(cfg,q):return err("A vaga da quadra mudou. Gera novamente somente os pendentes.",409)
                                usados[k]=usados.get(k,0)+1
                            limpos.append({"ids":gp["ids"],"quadras":qs})
                        s["grupos"].extend(limpos)
                        auditar(c,"saida_sugerir_pendentes","Grupos pendentes incluídos; designações anteriores preservadas.",cong=cid)
                    elif acao=="incluir_pendentes" and tipo=="designacao":
                        novos=j.get("usuarios");destino=j.get("grupo");quadra=j.get("quadra","")
                        ocupados={i for gp in s["grupos"] for i in gp["ids"]}
                        if not isinstance(novos,list) or not 1<=len(novos)<=3 or any(type(i) is not int or i not in ps or i not in s["presentes"] or i in ocupados for i in novos) or len(set(novos))!=len(novos):
                            raise ValueError("Escolhe participantes presentes que ainda não têm dupla.")
                        if not isinstance(destino,list) or any(type(i) is not int for i in destino) or not isinstance(quadra,str):
                            raise ValueError("Confere o grupo e a quadra.")
                        gp=next((x for x in s["grupos"] if x["ids"]==destino),None) if destino else None
                        if destino and gp is None:return err("O grupo mudou. Atualiza antes de incluir.",409)
                        ids=destino+novos
                        if not set(ids)<=set(s["presentes"]):raise ValueError("A presença mudou. Confere os participantes.")
                        validar_grupos([{"ids":ids}],ids,ps)
                        if gp and gp["quadras"] and quadra:raise ValueError("Mantém as quadras do grupo existente.")
                        if quadra:
                            if not re.fullmatch(r"[1-9][0-9]{0,2}:[1-9][0-9]?",quadra):raise ValueError("Quadra inválida.")
                            n,q=map(int,quadra.split(":"));cfg=s["config"].get(str(n),{})
                            if q not in cfg.get("quadras",[]) or q>mapa(c,cid).get(n,0) or sum(quadra in x["quadras"] for x in s["grupos"])>=limite_quadra(cfg,q):
                                return err("Quadra sem vaga ou indisponível. Escolhe outra.",409)
                        if gp:
                            publicados=[i for i in destino if str(i) in s["recebidas"]]
                            if (publicados or chave_grupo(destino) in s.get("links",{})) and j.get("confirmar_publicadas") is not True:
                                return err("Confirma a alteração do grupo já enviado.",409)
                            gp["ids"]=ids
                            if quadra:gp["quadras"]=[quadra]
                            for i in publicados:s["recebidas"].pop(str(i),None)
                        else:
                            s["grupos"].append({"ids":ids,"quadras":[quadra] if quadra else []})
                        if quadra:s["modo_designacao"]="territorio"
                        auditar(c,"saida_incluir_pendentes","Participantes incluídos em designação; demais grupos preservados.",cong=cid)
                    elif acao=="ajustar_quadra" and tipo=="designacao":
                        ids=j.get("usuarios");k=j.get("quadra");pres=j.get("marcar")
                        if not isinstance(ids,list) or not isinstance(k,str) or type(pres) is not bool or not re.fullmatch(r"[1-9][0-9]{0,2}:[1-9][0-9]?",k):raise ValueError("Confira a dupla e a quadra.")
                        gp=next((x for x in s["grupos"] if x["ids"]==ids),None)
                        if gp is None:raise ValueError("Dupla não encontrada.")
                        n,q=map(int,k.split(":"));cfg=s["config"].get(str(n),{})
                        if not mapa(c,cid).get(n) or q>mapa(c,cid)[n] or q not in cfg.get("quadras",[]):raise ValueError("Quadra indisponível.")
                        if pres and k not in gp["quadras"]:
                            ocupadas=sum(k in x["quadras"] for x in s["grupos"])
                            if ocupadas>=limite_quadra(cfg,q):
                                if gp["quadras"] or j.get("exceder") is not True:return err("Quadra no limite. Só é permitido incluir manualmente uma dupla ainda sem quadra, confirmando o excesso.",409)
                                gp.setdefault("excessos",[]).append(k)
                                auditar(c,"saida_excesso_manual",f"Quadra {k} recebeu uma dupla adicional por decisão da liderança.",cong=cid)
                            gp["quadras"].append(k)
                            s["modo_designacao"]="territorio"
                        elif not pres and k in gp["quadras"]:
                            gp["quadras"].remove(k);gp["excessos"]=[v for v in gp.get("excessos",[]) if v!=k]
                    elif acao=="enviar" and tipo=="designacao":
                        # Late arrivals may remain pending while already valid groups are sent.
                        designados=[i for gp in s["grupos"] for i in gp["ids"]]
                        if not set(designados)<=set(s["presentes"]):raise ValueError("Confere as presenças dos grupos.")
                        validar_grupos(s["grupos"],designados,ps,permitir_manual=True)
                        alvos=j.get("usuarios")
                        if not isinstance(alvos,list) or not alvos or any(type(i) is not int or i not in designados for i in alvos):raise ValueError("Confira os destinatários.")
                        selecionadas=[gp for gp in s["grupos"] if any(i in alvos for i in gp["ids"])]
                        somente=j.get("somente_pares") is True
                        if not somente and any(not gp["quadras"] for gp in selecionadas) and j.get("confirmar_sem_quadras") is not True:
                            raise ValueError("Há duplas sem quadras. Confirma o envio apenas dos nomes para essas duplas.")
                        mapas=mapa(c,cid);usados={}
                        for gp in ([] if somente else s["grupos"]):
                            for k in gp["quadras"]:
                                n,q=map(int,k.split(":"));cfg=s["config"].get(str(n),{})
                                if not mapas.get(n) or q>mapas[n] or q not in cfg.get("quadras",[]):raise ValueError("O território mudou. Gere a prévia novamente.")
                                if k not in gp.get("excessos",[]):
                                    usados[k]=usados.get(k,0)+1
                                    if usados[k]>limite_quadra(cfg,q):raise ValueError("Limite automático de duplas por quadra excedido.")
                        historico_existente={chave_grupo(x["ids"]) for x in s["recebidas"].values() if not x.get("revisar")}
                        enviadas=[]
                        for gp in selecionadas:
                            if chave_grupo(gp["ids"]) not in historico_existente:enviadas.append(gp)
                            for i in gp["ids"]:
                                if i not in alvos:continue
                                anterior=s["recebidas"].get(str(i),{})
                                # Pair-only never removes an already received, current full assignment.
                                if somente and not anterior.get("revisar") and anterior.get("ids")==gp["ids"] and anterior.get("quadras") and set(anterior["quadras"])==set(gp["quadras"]):continue
                                dados={"ids":gp["ids"],"quadras":[]} if somente else gp
                                s["recebidas"][str(i)]={**dados,"revisar":False,"quantidades":{str(n):q for n,q in mapas.items() if q and any(k.startswith(str(n)+":") for k in dados["quadras"])}}
                        if not somente and any(gp["quadras"] for gp in selecionadas):s["modo_designacao"]="territorio"
                        elif somente and set(alvos)==set(designados) and not any(r.get("quadras") for r in s["recebidas"].values()):s["modo_designacao"]="pares"
                        s.setdefault("publicada_em",time.time())
                        historico_add(d,enviadas)
                    elif acao=="reiniciar":
                        return err("A saída já está ativa. Continue a organização ou encerre a saída; não é possível reiniciar.",409)
                    elif acao=="encerrar":
                        if tipo=="designacao" and "territorios_trabalhados" in j:
                            escolhidos=j["territorios_trabalhados"]
                            if not isinstance(escolhidos,list) or any(type(n) is not int or n not in territorios_enviados(s) for n in escolhidos):
                                raise ValueError("Confirme apenas territórios enviados nesta saída.")
                            if escolhidos:
                                dia=datetime.fromtimestamp(s["inicio"],timezone(timedelta(hours=-3))).date().isoformat()
                                confirmar_trabalho(c,cid,escolhidos,dia,somente_mais_recente=True)
                        s["encerrada"]=True
                        s["encerrada_por"]=uid;s["encerrada_em"]=time.time();s["encerrada_nome"]=g.eu["nome"]
                        if tipo=="nc":
                            encerrar_nc(c,cid,s["id"])
                            s.pop("previa_nc",None)
                        auditar(c,"saida_encerrar_"+tipo,"Saida encerrada: "+s["id"],cong=cid)
                    elif acao=="encerrar_grupo" and tipo=="designacao":
                        ids=j.get("usuarios")
                        if not isinstance(ids,list) or not any(set(x["ids"])==set(ids) for x in s["grupos"]):raise ValueError("Dupla não encontrada.")
                        for i in ids:s["recebidas"].pop(str(i),None)
                        s["grupos"]=[x for x in s["grupos"] if set(x["ids"])!=set(ids)]
                        s["presentes"]=[i for i in s["presentes"] if i not in ids]
                    else:raise ValueError("Ação inválida.")
                if s and tipo=="designacao":
                    for chave,digest in list(s.get("links",{}).items()):
                        info=ler(c,"saida_des_link:"+digest,{})
                        if estado_link(c,cid,s,info,digest,ps,mapa(c,cid)) is None:
                            s["links"].pop(chave,None)
                if s and tipo=="designacao":s["territorios_enviados"]=territorios_enviados(s)
                gravar_estado(c,cid,d)
                return resp(vista(c,d,tipo))
        except ValueError as e:return err(str(e))
        except sqlite3.IntegrityError:return err("Já existe um usuário com esse nome.",409)
