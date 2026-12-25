"""Turn-based distribution of unanswered homes. All mutations are scoped by congregation."""
from contextlib import closing
from flask import g, request, jsonify
import re
import secrets
import time

DDL = (
    """CREATE TABLE IF NOT EXISTS nc_listas (
        id INTEGER PRIMARY KEY AUTOINCREMENT, cong INTEGER NOT NULL, usuario INTEGER NOT NULL,
        nome TEXT NOT NULL, criada REAL NOT NULL, expira REAL NOT NULL, fechada REAL,
        no_app INTEGER NOT NULL DEFAULT 0, limite INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS nc_casas (
        id INTEGER PRIMARY KEY AUTOINCREMENT, lista INTEGER NOT NULL, local TEXT NOT NULL, origem INTEGER NOT NULL,
        rua TEXT NOT NULL, numero TEXT NOT NULL, unidade TEXT NOT NULL, territorio INTEGER NOT NULL,
        designada REAL NOT NULL, retirada REAL, UNIQUE(lista,local))""",
    """CREATE TABLE IF NOT EXISTS nc_links (
        chave TEXT PRIMARY KEY, lista INTEGER NOT NULL, criada REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS nc_retornos (
        casa INTEGER PRIMARY KEY, resultado TEXT NOT NULL, quando REAL NOT NULL, recebido REAL NOT NULL,
        por_link INTEGER NOT NULL, estado TEXT NOT NULL, visita INTEGER)""",
    """CREATE TABLE IF NOT EXISTS nc_voltas (
        casa INTEGER NOT NULL, tentativa INTEGER NOT NULL, resultado TEXT NOT NULL,
        quando REAL NOT NULL, recebido REAL NOT NULL, por_link INTEGER NOT NULL,
        estado TEXT NOT NULL, visita INTEGER, PRIMARY KEY(casa,tentativa))""",
    """CREATE TABLE IF NOT EXISTS nc_listas_ocultas (
        lista INTEGER PRIMARY KEY, por INTEGER NOT NULL, quando REAL NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS nc_listas_cong ON nc_listas(cong,expira)",
    "CREATE INDEX IF NOT EXISTS nc_casas_local ON nc_casas(local,lista)",
    "CREATE INDEX IF NOT EXISTS nc_casas_lista ON nc_casas(lista)",
    "CREATE INDEX IF NOT EXISTS nc_links_lista ON nc_links(lista)",
)
LIMITE = 80
RETENCAO = 48*3600
OUTROS_RESULTADOS = ("re", "eb", "nao_visitar")

def registrar(app, db, exige, corpo, resumo, candidatos, gravar, corrigir_visita):
    def resp(d, status=200):
        r=jsonify(d)
        r.status_code=status
        r.headers["Cache-Control"]="private, no-store"
        return r

    def erro(t, status=400):
        return resp({"erro":t},status)

    def inteiro(x):
        return type(x) is int and 0 < x < 2**63

    def membros(c):
        return {x["id"]:dict(x) for x in c.execute("""SELECT id,nome,vinculo,privilegio,chegada,saida,senha<>'' AS entra
            FROM usuarios WHERE ativo=1 AND ((congregacao_id=? AND tipo IN ('publicador','dirigente','admin'))
              OR (tipo='master' AND id=?)) ORDER BY chave_nome,id""",(g.cong,g.eu['id'] if g.eu['tipo']=='master' else -1))}

    def fim(lst):
        return min(lst["expira"],lst["fechada"] or lst["expira"])

    def resumo_lista(c,lst,agora,gestao=False,validas=None,por_link=False):
        casas=[]
        for csa in c.execute("""SELECT a.*,r.estado,r.resultado,r.quando,r.recebido,r.por_link,(SELECT COUNT(*) FROM nc_voltas v WHERE v.casa=a.id) AS anteriores FROM nc_casas a LEFT JOIN nc_retornos r ON r.casa=a.id
            WHERE a.lista=? AND (a.retirada IS NULL OR r.estado='revisar') ORDER BY a.territorio,a.rua,CAST(a.numero AS INTEGER),a.numero COLLATE NOCASE,a.unidade,a.id""",(lst["id"],)):
            if not gestao and csa["retirada"] is not None:
                continue
            if not gestao and csa["estado"] is None and validas is not None and (
                    csa["local"] not in validas or validas[csa["local"]]["origem"]!=csa["origem"]):
                continue
            item={k:csa[k] for k in ("id","rua","numero","unidade","territorio","estado","resultado")}
            item["tentativas"]=csa["anteriores"]+int(csa["estado"] is not None)
            if not gestao and csa["estado"] in ("enviado","revisar") and csa["resultado"] in ("nc","atendeu") and csa["por_link"]==int(por_link) and (not por_link or csa["estado"]=="revisar"):
                item.update(quando=csa["quando"]*1000,versao=csa["recebido"],pode_corrigir=True)
            if gestao:
                item["local"]=csa["local"]
            casas.append(item)
        d={k:lst[k] for k in ("id","nome","no_app","limite")}
        if gestao:
            d["usuario"]=lst["usuario"]
        return dict(d,casas=casas,ativa=fim(lst)>agora,expira=fim(lst))

    def disponiveis(c, todas, agora):
        ocupadas={r[0] for r in c.execute("""SELECT a.local FROM nc_casas a JOIN nc_listas l ON l.id=a.lista
          LEFT JOIN nc_retornos r ON r.casa=a.id WHERE l.cong=?
          AND (r.estado='revisar' OR (a.retirada IS NULL AND l.fechada IS NULL AND l.expira>?))""",(g.cong,agora))}
        return {k:v for k,v in todas.items() if k not in ocupadas}

    def numero_para_ordenar(numero):
        texto = str(numero or "").strip().casefold()
        prefixo = re.match(r"[0-9]+", texto)
        if not prefixo:
            return (1, 0, "", texto)
        digitos = prefixo[0].lstrip("0") or "0"
        return (0, len(digitos), digitos, texto[prefixo.end():].strip())

    def plano(fila, ids, limite, territorio):
        alocadas={uid:[] for uid in ids}
        possiveis=dict(fila)
        def ordenar(x, centro):
            k,r=x
            return (abs(r["territorio"]-centro),r["territorio"],r["rua"],numero_para_ordenar(r["numero"]),r["unidade"],k)
        # Cada pessoa tem preferência pelos endereços que já tentou, sem ultrapassar seu limite.
        for uid in ids:
            meus=[x for x in possiveis.items() if x[1]["usuario"]==uid]
            centro=territorio or min((r["territorio"] for _,r in meus),default=1)
            for k,r in sorted(meus,key=lambda x:ordenar(x,centro))[:limite]:
                alocadas[uid].append(r)
                del possiveis[k]
        centros={u:(alocadas[u][-1]["territorio"] if alocadas[u] else None) for u in ids}
        # Rodízio limita a concentração; novos grupos começam onde ainda há casas.
        while possiveis:
            falta=[u for u in ids if len(alocadas[u])<limite]
            if not falta:
                break
            for uid in falta:
                if not possiveis:
                    break
                centro=centros[uid] or territorio or min(r["territorio"] for r in possiveis.values())
                k,r=min(possiveis.items(),key=lambda x:ordenar(x,centro))
                centros[uid]=centros[uid] or r["territorio"]
                alocadas[uid].append(r)
                del possiveis[k]
        return alocadas

    def escopo_lista(c, ident):
        return c.execute("SELECT * FROM nc_listas WHERE id=? AND cong=?",(ident,g.cong)).fetchone()

    def gravar_casa(c,lid,r,agora):
        c.execute("""INSERT INTO nc_casas(lista,local,origem,rua,numero,unidade,territorio,designada)
          VALUES (?,?,?,?,?,?,?,?)""",(lid,r["local"],r["origem"],r["rua"],r["numero"],r["unidade"],r["territorio"],agora))

    @app.get("/api/nao-em-casa/gestao")
    @exige("master", "admin", "dirigente")
    def nc_gestao():
        agora=time.time()
        with closing(db()) as c:
            usuarios_atuais=membros(c)
            todas=candidatos(c)
            fila=disponiveis(c,todas,agora)
            cont={}
            for r in fila.values():
                n=r["territorio"]
                cont[n]=cont.get(n,0)+1
            # Se chegar uma tentativa offline depois da exclusão visual, ela volta à gestão
            # só para revisão; nada muda nas visitas, nos endereços ou na validade original da lista.
            listas=[dict(resumo_lista(c,l,agora,True),
                        pode_anotar=bool(usuarios_atuais.get(l["usuario"],{}).get("entra")),
                        pode_excluir=g.eu["tipo"]=="master" and fim(l)<=agora and not l["pendente"])
                    for l in c.execute("""WITH pendentes AS (
                        SELECT DISTINCT a.lista FROM nc_casas a JOIN nc_retornos r ON r.casa=a.id
                          JOIN nc_listas lp ON lp.id=a.lista WHERE lp.cong=? AND r.estado='revisar')
                    SELECT l.*, p.lista IS NOT NULL AS pendente FROM nc_listas l
                      LEFT JOIN pendentes p ON p.lista=l.id
                      LEFT JOIN nc_listas_ocultas o ON o.lista=l.id
                    WHERE l.cong=? AND (p.lista IS NOT NULL OR (o.lista IS NULL AND COALESCE(l.fechada,l.expira)>?))
                    ORDER BY (l.fechada IS NULL AND l.expira>?) DESC,l.id DESC LIMIT 160""",
                    (g.cong,g.cong,agora-14*86400,agora))]
        return resp(dict(usuarios=list(usuarios_atuais.values()),territorios=cont,total=len(todas),disponiveis=len(fila),listas=listas))

    @app.get("/api/nao-em-casa/gestao/detalhes")
    @exige("master", "admin", "dirigente")
    def nc_gestao_detalhes():
        grupo=request.args.get("grupo", "")
        pos=request.args.get("offset", "0")
        if grupo not in ("total","disponiveis") or not re.fullmatch(r"[0-9]{1,9}",pos):
            return erro("Confira os detalhes solicitados.")
        offset=int(pos)
        passo=50
        with closing(db()) as c, c:
            c.execute("BEGIN")
            todas=candidatos(c)
            fila=disponiveis(c,todas,time.time())
            origem=todas if grupo=="total" else fila
            ordenadas=sorted(origem.items(),key=lambda x:(
                x[1]["territorio"],x[1]["rua"].casefold(),numero_para_ordenar(x[1]["numero"]),x[1]["unidade"],x[0]))
            casas=[dict({campo:r[campo] for campo in ("rua","numero","unidade","territorio")},disponivel=k in fila)
                   for k,r in ordenadas[offset:offset+passo]]
        return resp(dict(casas=casas,total=len(ordenadas),proximo=offset+passo if offset+passo<len(ordenadas) else None))

    @app.post("/api/nao-em-casa/gerar")
    @exige("master", "admin", "dirigente")
    def nc_gerar():
        j=corpo()
        ids,limite,terr,horas=(j.get(k) for k in ("usuarios","limite","territorio","horas"))
        # O cliente antigo envia um número ou null; o novo também permite uma lista não vazia.
        if isinstance(terr,list):
            valido_terr=0<len(terr)<=999 and all(inteiro(n) and n<=999 for n in terr)
            territorios=set(terr) if valido_terr else set()
        elif terr is None:
            valido_terr=True
            territorios=None
        else:
            valido_terr=inteiro(terr) and terr<=999
            territorios={terr} if valido_terr else set()
        if (not isinstance(ids,list) or not 1<=len(ids)<=80 or not all(inteiro(x) for x in ids)
            or len(set(ids))!=len(ids) or not inteiro(limite) or limite>LIMITE or
            not valido_terr or type(horas) is not int or horas not in (2,4,8,12)):
            return erro("Confira quem está presente, o limite de casas e a validade.")
        agora=time.time()
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            users=membros(c)
            if any(u not in users for u in ids):
                return erro("Escolha usuários ativos da congregação.")
            fila=disponiveis(c,candidatos(c),agora)
            if territorios is not None:
                fila={k:v for k,v in fila.items() if v["territorio"] in territorios}
            centro=next(iter(territorios)) if territorios and len(territorios)==1 else None
            sugeridas=plano(fila,ids,limite,centro)
            confirmadas=j.get("listas")
            if confirmadas is None:
                return resp(dict(listas=[{"usuario":u,"nome":users[u]["nome"],"casas":sugeridas[u]} for u in ids],
                                 total=len(fila),restantes=len(fila)-sum(map(len,sugeridas.values()))))
            if not isinstance(confirmadas,dict) or set(confirmadas)!=set(map(str,ids)):
                return erro("Confira a distribuição.")
            usadas=set()
            for u in ids:
                casas=confirmadas[str(u)]
                if not isinstance(casas,list) or len(casas)>limite:
                    return erro("A lista excedeu o limite de casas.")
                for v in casas:
                    if not isinstance(v,dict) or not isinstance(v.get("local"),str) or v["local"] in usadas:
                        return erro("Cada endereço pode estar em apenas uma lista.")
                    atual=fila.get(v["local"])
                    if not atual or atual["origem"]!=v.get("origem"):
                        return erro("Uma casa mudou de situação. Gere novamente a prévia.",409)
                    usadas.add(v["local"])
            if not usadas:
                return erro("Não há endereços para distribuir.")
            listas=[]
            for u in ids:
                casas=confirmadas[str(u)]
                if casas:
                    lid=c.execute("""INSERT INTO nc_listas(cong,usuario,nome,criada,expira,limite)
                        VALUES(?,?,?,?,?,?)""",(g.cong,u,users[u]["nome"],agora,agora+3600*horas,limite)).lastrowid
                    for v in casas:
                        gravar_casa(c,lid,fila[v["local"]],agora)
                    listas.append(lid)
        return resp({"ok":True,"listas":listas},201)

    @app.post("/api/nao-em-casa/listas/enviar-anotar")
    @exige("master", "admin", "dirigente")
    def nc_enviar_anotar():
        j=corpo()
        ids=j.get("listas")
        if (j.get("confirmar") is not True or not isinstance(ids,list) or not 1<=len(ids)<=160
                or not all(inteiro(x) for x in ids) or len(set(ids))!=len(ids)):
            return erro("Confirme quais listas serão enviadas.")
        enviadas=ja_enviadas=sem_acesso=encerradas=0
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            # Valida o escopo de todo o lote antes de alterar qualquer lista.
            listas=[escopo_lista(c,lid) for lid in ids]
            if any(l is None for l in listas):
                return erro("Uma lista não pertence à congregação selecionada.",404)
            usuarios=membros(c)
            agora=time.time()
            for l in listas:
                if fim(l)<=agora:
                    encerradas+=1
                elif l["no_app"]:
                    ja_enviadas+=1
                elif not usuarios.get(l["usuario"],{}).get("entra"):
                    sem_acesso+=1
                else:
                    c.execute("UPDATE nc_listas SET no_app=1 WHERE id=?",(l["id"],))
                    enviadas+=1
        return resp(dict(ok=True,enviadas=enviadas,ja_enviadas=ja_enviadas,sem_acesso=sem_acesso,encerradas=encerradas))

    @app.post("/api/nao-em-casa/listas/<int:lid>")
    @exige("master", "admin", "dirigente")
    def nc_operar(lid):
        j=corpo()
        acao=j.get("acao")
        agora=time.time()
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            lst=escopo_lista(c,lid)
            if lst is None:
                return erro("Lista não encontrada.",404)
            if acao=="excluir":
                if g.eu["tipo"]!="master":
                    return erro("Somente o Master pode excluir listas encerradas.",403)
                if j.get("confirmar") is not True:
                    return erro("Confirme a exclusão da lista.",400)
                if fim(lst)>agora:
                    return erro("Encerre a lista antes de excluir.",409)
                if c.execute("""SELECT 1 FROM nc_casas a JOIN nc_retornos r ON r.casa=a.id
                                WHERE a.lista=? AND r.estado='revisar' LIMIT 1""",(lid,)).fetchone():
                    return erro("Confira os retornos pendentes antes de excluir a lista.",409)
                c.execute("INSERT OR IGNORE INTO nc_listas_ocultas(lista,por,quando) VALUES(?,?,?)",
                          (lid,g.eu["id"],agora))
                return resp({"ok":True})
            if acao=="encerrar":
                c.execute("UPDATE nc_listas SET fechada=COALESCE(fechada,?) WHERE id=?",(agora,lid))
                return resp({"ok":True})
            if fim(lst)<=agora:
                return erro("Esta lista foi encerrada.",409)
            if acao=="anotar":
                if not membros(c).get(lst["usuario"],{}).get("entra"):
                    return erro("Este publicador não tem acesso ativo ao Anotar. Use Link ou QR Code.",409)
                c.execute("UPDATE nc_listas SET no_app=1 WHERE id=?",(lid,))
                return resp({"ok":True})
            if acao=="link":
                c.execute("DELETE FROM nc_links WHERE criada<? AND lista IN (SELECT id FROM nc_listas WHERE cong=? AND COALESCE(fechada,expira)<?)",(agora-RETENCAO,g.cong,agora-RETENCAO))
                if c.execute("SELECT COUNT(*) FROM nc_links WHERE lista=?",(lid,)).fetchone()[0]>=20:
                    return erro("A lista atingiu o limite de links. Reuse um link já copiado.",409)
                token=secrets.token_urlsafe(32)
                c.execute("INSERT INTO nc_links VALUES (?,?,?)",(resumo(token),lid,agora))
                return resp({"link":"/registro-rapido#nc-"+token},201)
            if acao not in ("retirar","mover") or not inteiro(j.get("casa")):
                return erro("Confira a ação.")
            csa=c.execute("""SELECT * FROM nc_casas a WHERE lista=? AND id=? AND retirada IS NULL
                AND NOT EXISTS (SELECT 1 FROM nc_retornos r WHERE r.casa=a.id)""",(lid,j["casa"])).fetchone()
            if csa is None:
                return erro("Esta casa já foi anotada ou retirada.",409)
            if acao=="mover":
                alvo=j.get("destino")
                dst=escopo_lista(c,alvo) if inteiro(alvo) else None
                if dst is None or dst["id"]==lid or fim(dst)<=agora or dst["usuario"] not in membros(c):
                    return erro("Escolha outra lista ativa da congregação.",409)
                if c.execute("SELECT COUNT(*) FROM nc_casas WHERE lista=? AND retirada IS NULL",(alvo,)).fetchone()[0]>=dst["limite"]:
                    return erro("A outra lista já atingiu seu limite.",409)
                if c.execute("SELECT 1 FROM nc_casas WHERE lista=? AND local=?",(alvo,csa["local"])).fetchone():
                    return erro("Este endereço já fez parte da outra lista.",409)
                r=candidatos(c).get(csa["local"])
                if not r or r["origem"]!=csa["origem"]:
                    return erro("O endereço mudou de situação. Confira em Registros.",409)
                gravar_casa(c,alvo,r,agora)
            c.execute("UPDATE nc_casas SET retirada=? WHERE id=?",(agora,csa["id"]))
        return resp({"ok":True})

    @app.get("/api/nao-em-casa/minhas")
    @exige()
    def nc_minhas():
        agora=time.time()
        with closing(db()) as c:
            validas=candidatos(c)
            listas=[resumo_lista(c,l,agora,validas=validas) for l in c.execute("""SELECT * FROM nc_listas
              WHERE cong=? AND usuario=? AND no_app=1 AND fechada IS NULL AND expira>? ORDER BY id DESC""",(g.cong,g.eu["id"],agora))]
        return resp({"listas":listas})

    def publico(c,j):
        token=j.get("token")
        if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):
            return None
        l=c.execute("""SELECT l.*,k.criada AS link_criado,c.nome AS congregacao FROM nc_links k JOIN nc_listas l ON l.id=k.lista
          JOIN congregacoes c ON c.id=l.cong
          JOIN usuarios u ON u.id=l.usuario AND (u.congregacao_id=l.cong OR u.tipo='master') AND u.ativo=1
          WHERE k.chave=? AND NOT EXISTS (SELECT 1 FROM congregacoes_inativas i WHERE i.congregacao_id=l.cong)""",(resumo(token),)).fetchone()
        if l:
            g.cong=l["cong"]
        return l

    @app.post("/api/nao-em-casa/externo")
    def nc_externo():
        j=corpo()
        agora=time.time()
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE" if "resultado" in j else "BEGIN")
            lst=publico(c,j)
            if lst is None:
                return erro("Este link não está mais disponível.",410)
            if "resultado" not in j:
                if fim(lst)<=agora:
                    return erro("Esta lista foi encerrada.",410)
                return resp({"congregacao":lst["congregacao"],"listas":[resumo_lista(c,lst,agora,validas=candidatos(c),por_link=True)]})
            return tentar(c,lst,j,agora,True)

    @app.post("/api/nao-em-casa/minhas/<int:lid>")
    @exige()
    def nc_anotar(lid):
        j=corpo()
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            lst=escopo_lista(c,lid)
            if not lst or lst["usuario"]!=g.eu["id"] or not lst["no_app"]:
                return erro("Lista não encontrada.",404)
            return tentar(c,lst,j,time.time(),False)

    def corrigir(c,lst,j,agora,por_link):
        cid,novo,antigo,n=j.get("casa"),j.get("resultado"),j.get("resultado_anterior"),j.get("tentativa")
        quando,editado,versao=j.get("quando"),j.get("editado"),j.get("versao")
        local=j.get("pendente_local") is True
        if (not inteiro(cid) or novo not in ("nc","atendeu") or antigo not in ("nc","atendeu")
            or type(n) is not int or not 1<=n<=4 or type(quando) not in (int,float) or not 0<quando<1e13
            or type(editado) not in (int,float) or not 0<editado<1e13
            or (not local and (type(versao) not in (int,float) or not 0<versao<1e10))):
            return erro("Confira o resultado a corrigir.")
        casa=c.execute("SELECT * FROM nc_casas WHERE id=? AND lista=?",(cid,lst["id"])).fetchone()
        if casa is None:return erro("Casa não encontrada nesta lista.",404)
        limite=min(fim(lst),casa["retirada"] or fim(lst))
        if casa["retirada"] is not None or editado/1000>limite or editado/1000<quando/1000 or agora>limite+RETENCAO:
            return erro("Esta lista não permite mais a correção. Confira em Meus registros ou com a liderança.",410)
        r=c.execute("SELECT * FROM nc_retornos WHERE casa=?",(cid,)).fetchone()
        atual=c.execute("SELECT COUNT(*) FROM nc_voltas WHERE casa=?",(cid,)).fetchone()[0]+int(r is not None)
        # Uma anotação editada antes de chegar ao servidor continua sendo uma única tentativa.
        if local and n==atual+1:
            return tentar(c,lst,dict(j,acao=None),agora,por_link)
        if n!=atual or r is None or r["por_link"]!=int(por_link) or r["estado"] not in ("enviado","revisar") or (por_link and r["estado"]!="revisar"):
            return erro("Esta tentativa mudou ou já foi conferida. Atualize a lista.",409)
        if local and abs(r["quando"]-quando/1000)>5:
            return erro("A tentativa já foi registrada em outro momento. Confira antes de corrigir.",409)
        if r["resultado"]==novo:
            if r["estado"]=="enviado" and not corrigir_visita(c,lst,casa,r,novo,agora):
                return erro("O registro já mudou ou recebeu outra visita. Confira em Meus registros.",409)
            # Resposta perdida: a alteração já está aplicada, sem duplicar.
            return resp(dict(ok=True,estado=r["estado"],quando=r["quando"]*1000,versao=r["recebido"]))
        if r["resultado"]!=antigo or (not local and r["recebido"]!=versao):
            return erro("O resultado mudou em outra tela. Atualize a lista antes de corrigir.",409)
        if r["estado"]=="enviado":
            if not corrigir_visita(c,lst,casa,r,novo,agora):
                return erro("O registro já mudou ou recebeu outra visita. Confira em Meus registros.",409)
        c.execute("UPDATE nc_retornos SET resultado=?,recebido=? WHERE casa=?",(novo,agora,cid))
        return resp(dict(ok=True,estado=r["estado"],quando=r["quando"]*1000,versao=agora))

    def tentar(c,lst,j,agora,por_link):
        if j.get("acao")=="corrigir":
            return corrigir(c,lst,j,agora,por_link)
        cid,resultado,quando=j.get("casa"),j.get("resultado"),j.get("quando")
        outros = not por_link and resultado in OUTROS_RESULTADOS
        if not inteiro(cid) or (resultado not in ("nc","atendeu") and not outros) or type(quando) not in (int,float) or not 0<quando<1e13:
            return erro("Confira a casa e o resultado.")
        casa=c.execute("SELECT * FROM nc_casas WHERE id=? AND lista=?",(cid,lst["id"])).fetchone()
        if not casa:
            return erro("Casa não encontrada nesta lista.",404)
        anterior=c.execute("SELECT * FROM nc_retornos WHERE casa=?",(cid,)).fetchone()
        anteriores=c.execute("SELECT COUNT(*) FROM nc_voltas WHERE casa=?",(cid,)).fetchone()[0]
        tentativa=j.get("tentativa",1)
        if type(tentativa) is not int or not 1<=tentativa<=4:
            return erro("Confira o número da tentativa.")
        atual_n=anteriores+int(anterior is not None)
        if tentativa<=atual_n:
            repetida=anterior if tentativa==atual_n else c.execute(
                "SELECT * FROM nc_voltas WHERE casa=? AND tentativa=?",(cid,tentativa)).fetchone()
            if not repetida or repetida["resultado"]!=resultado:
                return erro("Já foi recebido outro resultado para esta casa. Confira com o Master.",409)
            return resp(dict(ok=True,estado=repetida["estado"],quando=repetida["quando"]*1000,versao=repetida["recebido"]))
        if tentativa!=atual_n+1 or (anterior and (anterior["resultado"]!="nc" or anterior["estado"]=="arquivado" or anterior["por_link"]!=int(por_link) or casa["retirada"] is not None)):
            return erro("Esta casa não aceita outra tentativa.",409)
        origem=(anterior["visita"] if anterior and anterior["estado"]=="enviado" else casa["origem"])
        limite=min(fim(lst),casa["retirada"] or fim(lst))
        quando=quando/1000
        if anterior and quando<anterior["quando"]:
            return erro("A nova tentativa precisa ser posterior à anterior.",409)
        if agora>limite+RETENCAO or quando>limite or quando<max(casa["designada"],lst["link_criado"] if por_link else 0)-300:
            return erro("A lista não aceita esta tentativa. Avise o Master para conferir.",410)
        quando=min(agora,max(casa["designada"],quando))
        atual=candidatos(c).get(casa["local"])
        outra_pendente=c.execute("""SELECT 1 FROM nc_casas a JOIN nc_listas l ON l.id=a.lista
          JOIN nc_retornos r ON r.casa=a.id WHERE l.cong=? AND a.local=? AND r.estado='revisar' AND a.id<>?""",
          (g.cong,casa["local"],cid)).fetchone()
        pendente=por_link or agora>=limite or atual is None or atual["origem"]!=origem or outra_pendente or (anterior and anterior["estado"]=="revisar")
        if outros and pendente:
            return erro("Este endereço mudou ou a lista expirou. Confira antes de registrar.",409)
        try:
            visita=None if pendente else gravar(c,lst,casa,atual,resultado,quando,lst["usuario"],j if outros else None)
        except ValueError as e:
            c.rollback()
            return erro(str(e))
        if outros and visita is None:
            return erro("Este endereço mudou. Confira antes de registrar.",409)
        estado="revisar" if visita is None else "enviado"
        if anterior:
            c.execute("""INSERT INTO nc_voltas SELECT casa,?,resultado,quando,recebido,por_link,estado,visita
                FROM nc_retornos WHERE casa=?""",(atual_n,cid))
            c.execute("DELETE FROM nc_retornos WHERE casa=?",(cid,))
        c.execute("INSERT INTO nc_retornos VALUES(?,?,?,?,?,?,?)",(cid,resultado,quando,agora,int(por_link),estado,visita))
        return resp(dict(ok=True,estado=estado,quando=quando*1000,versao=agora),201)

    @app.post("/api/nao-em-casa/revisar/<int:cid>")
    @exige("master", "admin", "dirigente")
    def nc_revisar(cid):
        j=corpo()
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            casa=c.execute("""SELECT a.*,r.estado,r.resultado,r.quando FROM nc_casas a JOIN nc_retornos r ON r.casa=a.id
              JOIN nc_listas l ON l.id=a.lista AND l.cong=? WHERE a.id=?""",(g.cong,cid)).fetchone()
            if casa is None or casa["estado"]!="revisar":
                return erro("Retorno pendente não encontrado.",404)
            if j.get("acao")=="arquivar":
                c.execute("UPDATE nc_retornos SET estado='arquivado' WHERE casa=?",(cid,))
                c.execute("UPDATE nc_voltas SET estado='arquivado' WHERE casa=? AND estado='revisar'",(cid,))
                return resp({"ok":True})
            if j.get("acao")!="confirmar":
                return erro("Confira a ação.")
            lst=escopo_lista(c,casa["lista"])
            atual=candidatos(c).get(casa["local"])
            ultimo=c.execute("""SELECT visita FROM nc_voltas WHERE casa=? AND estado='enviado'
                                ORDER BY tentativa DESC LIMIT 1""",(cid,)).fetchone()
            esperado=ultimo["visita"] if ultimo else casa["origem"]
            if not atual or atual["origem"]!=esperado or lst["usuario"] not in membros(c):
                return erro("Já existe outro resultado, o endereço está bloqueado ou o usuário mudou. Confira o histórico antes de arquivar este retorno.",409)
            outra=c.execute("""SELECT 1 FROM nc_casas a JOIN nc_listas l ON l.id=a.lista
              WHERE l.cong=? AND a.local=? AND a.id<>? AND l.fechada IS NULL AND l.expira>? AND a.retirada IS NULL""",
              (g.cong,casa["local"],cid,time.time())).fetchone()
            if outra:
                return erro("Endereço em outra lista ativa. Retire de lá ou encerre a lista antes de confirmar.",409)
            for anterior in c.execute("SELECT * FROM nc_voltas WHERE casa=? AND estado='revisar' ORDER BY tentativa",(cid,)).fetchall():
                vid=gravar(c,lst,casa,atual,anterior["resultado"],anterior["quando"],g.eu["id"])
                if not vid:
                    c.rollback()
                    return erro("Confira a ordem das tentativas antes de publicar.",409)
                c.execute("UPDATE nc_voltas SET estado='enviado',visita=? WHERE casa=? AND tentativa=?",(vid,cid,anterior["tentativa"]))
                atual=dict(atual,origem=vid)
            vid=gravar(c,lst,casa,atual,casa["resultado"],casa["quando"],g.eu["id"])
            if not vid:
                c.rollback()
                return erro("O horário não é posterior ao registro de origem. Confira antes de arquivar.",409)
            c.execute("UPDATE nc_retornos SET estado='enviado',visita=? WHERE casa=?",(vid,cid))
        return resp({"ok":True})
