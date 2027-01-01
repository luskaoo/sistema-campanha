"""Turn-based distribution of unanswered homes. All mutations are scoped by congregation."""
from contextlib import closing
from flask import g, request, jsonify
import re
import secrets
import time
import json, hashlib
import sqlite3, unicodedata, math, heapq
from pathlib import Path
from collections import defaultdict, OrderedDict
import designacao as saidas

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

DISTANCIA_NC = 500.0
FAIXA_SEM_GPS = 50
TIPOS_RUA = {"r":"rua","rua":"rua","av":"avenida","avenida":"avenida","trav":"travessa","tv":"travessa","travessa":"travessa","estr":"estrada","estrada":"estrada","bc":"beco","beco":"beco","al":"alameda","alameda":"alameda","praca":"praca","pca":"praca","acesso":"acesso","passagem":"passagem","via":"via","viela":"viela","largo":"largo","rodovia":"rodovia"}
TITULOS_RUA = {"dr":"doutor","dra":"doutora","prof":"professor","profa":"professora","gen":"general","cel":"coronel","ten":"tenente","cap":"capitao","pres":"presidente","ver":"vereador"}

def normalizar_rua(nome):
    nome=unicodedata.normalize("NFKD",str(nome or "").casefold())
    itens=re.findall(r"[a-z0-9]+", "".join(c for c in nome if not unicodedata.combining(c)))
    if itens:
        itens[0]=TIPOS_RUA.get(itens[0],itens[0])
        itens=[TITULOS_RUA.get(x,x) for x in itens]
    return " ".join(itens)

def rua_curta(nome):
    partes=nome.split()
    return " ".join(partes[1:]) if partes and partes[0] in set(TIPOS_RUA.values()) else nome

def numero_nc(numero):
    m=re.match(r"^\s*([0-9]{1,8})(?:\s*([a-zA-Z])\s*$)?",str(numero or ""))
    if not m or not int(m[1]):return None
    return int(m[1]),(m[2] or "").casefold()

def numero_para_ordenar(numero):
    n=numero_nc(numero)
    return (0,n[0],str(numero).casefold()) if n else (1,0,str(numero).casefold())

def chave_endereco(r):
    return normalizar_rua(r["rua"]),numero_para_ordenar(r["numero"]),str(r.get("unidade","")),str(r["local"])

class GeoNC:
    """Referências públicas locais, sem enviar endereços a serviços externos.
    Caminho aproximado na malha de eixos de rua; não é garantia de calçada/passagem."""
    def __init__(self,base_ruas=None,projetar=None):
        self.geo=self.malha=None
        self.projetar=projetar
        self.cache={};self.rotas=OrderedDict()
        if base_ruas and projetar:
            p=Path(base_ruas)
            try:
                if p.is_file() and p.with_name("enderecos-poa-nc.sqlite3").is_file():
                    self.geo=sqlite3.connect(p.with_name("enderecos-poa-nc.sqlite3").as_uri()+"?mode=ro&immutable=1",uri=True)
                    self.malha=sqlite3.connect(p.as_uri()+"?mode=ro&immutable=1",uri=True)
            except sqlite3.Error:self.close()
    def close(self):
        for c in (self.geo,self.malha):
            if c is not None:c.close()
        self.geo=self.malha=None
    def __enter__(self):return self
    def __exit__(self,*args):self.close()
    @staticmethod
    def no(x,y):return round(x,1),round(y,1)
    def posicao(self,r):
        rua=normalizar_rua(r["rua"]);n=numero_nc(r["numero"])
        k=(rua,n)
        if k not in self.cache:
            self.cache[k]=None
            if self.geo is not None and n:
                try:self.cache[k]=self._posicao(rua,n)
                except (sqlite3.Error,ValueError,OverflowError):pass
        return self.cache[k]
    def _posicao(self,rua,n):
        # Não usar coordenadas de setor ou face de quadra. Não improvisar se a
        # mesma rua/número tem posições incompatíveis ou o nome curto é ambíguo.
        numero,mod=n
        dados=self.geo.execute("SELECT rua,lat,lon FROM pontos_endereco WHERE rua=? AND numero=? AND mod=?",(rua,numero,mod)).fetchall()
        if not dados:
            dados=self.geo.execute("SELECT rua,lat,lon FROM pontos_endereco WHERE rua=? AND numero=?",(rua,numero)).fetchall()
        if not dados:
            dados=self.geo.execute("SELECT rua,lat,lon FROM pontos_endereco WHERE curta=? AND numero=?",(rua_curta(rua),numero)).fetchall()
            if len({a[0] for a in dados})!=1:return None
        if not dados or any(lat is None or lon is None for _,lat,lon in dados):return None
        pts=[self.projetar(float(lat),float(lon)) for _,lat,lon in dados]
        if any(math.hypot(x-pts[0][0],y-pts[0][1])>40 for x,y in pts):return None
        x=sum(a[0] for a in pts)/len(pts);y=sum(a[1] for a in pts)/len(pts)
        # Encaixar somente no eixo da própria rua, nunca na avenida paralela.
        best=None;nomes={rua_curta(rua),rua_curta(dados[0][0])}
        for nome,ax,ay,bx,by in self.malha.execute("""SELECT r.nome,p.ax,p.ay,p.bx,p.by
            FROM trechos t JOIN pontos p ON p.id=t.id JOIN ruas r ON r.id=p.rua
            WHERE t.xmin<=? AND t.xmax>=? AND t.ymin<=? AND t.ymax>=?""",(x+60,x-60,y+60,y-60)):
            if rua_curta(normalizar_rua(nome)) not in nomes:continue
            dx,dy=bx-ax,by-ay;d2=dx*dx+dy*dy
            if not d2:continue
            t=max(0.,min(1.,((x-ax)*dx+(y-ay)*dy)/d2))
            afast=math.hypot(x-ax-t*dx,y-ay-t*dy);compr=math.sqrt(d2)
            if afast>60 or (best is not None and afast>=best[0]):continue
            best=(afast,self.no(ax,ay),self.no(bx,by),t*compr,(1-t)*compr,compr)
        if best is None:return None
        afast,a,b,da,db,compr=best
        return (x,y,afast,a,b,da,db,compr)
    def _alcance(self,o):
        if o in self.rotas:
            self.rotas.move_to_end(o);return self.rotas[o]
        x,y,afast,a,b,da,db,_=o
        R=DISTANCIA_NC+65;grafo=defaultdict(list)
        for ax,ay,bx,by in self.malha.execute("""SELECT p.ax,p.ay,p.bx,p.by FROM trechos t JOIN pontos p ON p.id=t.id
            WHERE t.xmin<=? AND t.xmax>=? AND t.ymin<=? AND t.ymax>=?""",(x+R,x-R,y+R,y-R)):
            u,v=self.no(ax,ay),self.no(bx,by)
            if u==v:continue
            # Margem pequena evita subestimar por arredondamento das junções.
            w=math.hypot(bx-ax,by-ay)+.05
            grafo[u].append((v,w));grafo[v].append((u,w))
        dist={};heap=[(afast+da,a),(afast+db,b)];heapq.heapify(heap)
        while heap:
            d,u=heapq.heappop(heap)
            if d>DISTANCIA_NC:break
            if u in dist:continue
            dist[u]=d
            for v,w in grafo[u]:
                if v not in dist and d+w<=DISTANCIA_NC:heapq.heappush(heap,(d+w,v))
        self.rotas[o]=dist
        if len(self.rotas)>64:self.rotas.popitem(last=False)
        return dist
    def distancia(self,a,b):
        if a is None or b is None:return None
        if math.hypot(a[0]-b[0],a[1]-b[1])>DISTANCIA_NC:return math.inf
        # Dois pontos no mesmo trecho podem andar diretamente, sem ir à esquina.
        if a[3:5]==b[3:5]:return a[2]+b[2]+abs(a[5]-b[5])
        if a[3:5]==tuple(reversed(b[3:5])):return a[2]+b[2]+abs(a[5]-b[6])
        try:
            d=self._alcance(a)
            return b[2]+min(d.get(b[3],math.inf)+b[5],d.get(b[4],math.inf)+b[6])
        except sqlite3.Error:return math.inf

def par_proximo(a,b,geo,pos):
    pa,pb=pos[a["local"]],pos[b["local"]]
    if pa is not None and pb is not None:
        d=geo.distancia(pa,pb)
        return d<=DISTANCIA_NC,d
    # Sem coordenada comprovada, somente uma faixa pequena da mesma rua.
    # Não é distância em metros e deve aparecer como não conferida na prévia.
    na,nb=numero_nc(a["numero"]),numero_nc(b["numero"])
    vale=bool(na and nb and normalizar_rua(a["rua"]) and normalizar_rua(a["rua"])==normalizar_rua(b["rua"]) and abs(na[0]-nb[0])<=FAIXA_SEM_GPS)
    return vale,None

def resumo_proximidade(casas,geo,pos):
    maximo=0.;sem_gps=any(pos[a["local"]] is None for a in casas)
    for i,a in enumerate(casas):
        for b in casas[:i]:
            vale,d=par_proximo(a,b,geo,pos)
            if not vale:return None
            if d is not None:maximo=max(maximo,d)
    return {"distancia_m":math.ceil(maximo) if not sem_gps else None,"distancia_conferida":not sem_gps}

def plano_proximo(fila,ids,limite,geo,pos,sementes=None):
    """Um bloco por publicador, não sorteio: mesma rua e percurso compacto.
    Quedas de geocodificação jamais misturam ruas distintas."""
    possiveis=dict(fila);alocadas={u:[] for u in ids}
    rua_indices=defaultdict(list);grade=defaultdict(list)
    for k,r in fila.items():
        rua_indices[normalizar_rua(r["rua"])].append(k)
        p=pos[k]
        if p:grade[(int(p[0]//500),int(p[1]//500))].append(k)
    pre={}
    def vizinhos(k):
        if k in pre:return pre[k]
        a=fila[k];p=pos[k];rua=normalizar_rua(a["rua"])
        ns=set(rua_indices[rua])
        if p:
            x,y=int(p[0]//500),int(p[1]//500)
            for dx in (-1,0,1):
                for dy in (-1,0,1):ns.update(grade.get((x+dx,y+dy),()))
        def perto(k2):
            if k2==k:return True
            b=fila[k2];q=pos[k2]
            if p and q:return math.hypot(p[0]-q[0],p[1]-q[1])<=DISTANCIA_NC
            na,nb=numero_nc(a["numero"]),numero_nc(b["numero"])
            return bool(rua and rua==normalizar_rua(b["rua"]) and na and nb and abs(na[0]-nb[0])<=FAIXA_SEM_GPS)
        pre[k]=[z for z in ns if perto(z)]
        return pre[k]
    for uid in ids:
        if not possiveis:break
        # Densidade vem antes da autoria histórica; autoria só desempata.
        opcoes=[k for k in possiveis if sementes and k in sementes] or possiveis
        k=min(opcoes,key=lambda z:(-min(limite,sum(v in possiveis for v in vizinhos(z))),fila[z]["usuario"]!=uid,chave_endereco(fila[z])))
        a=possiveis[k];escolhidos=[a];del possiveis[k]
        p=pos[k];na=numero_nc(a["numero"]);rua=normalizar_rua(a["rua"])
        def ordem(z):
            b=fila[z];q=pos[z];nb=numero_nc(b["numero"])
            mesma=normalizar_rua(b["rua"])==rua
            delta=abs(na[0]-nb[0]) if mesma and na and nb else math.inf
            d=math.hypot(p[0]-q[0],p[1]-q[1]) if p and q else math.inf
            return (not mesma,delta if mesma else d,d,b["usuario"]!=uid,chave_endereco(b))
        for z in sorted((z for z in vizinhos(k) if z in possiveis),key=ordem):
            if len(escolhidos)>=limite:break
            b=possiveis[z]
            if all(par_proximo(c,b,geo,pos)[0] for c in escolhidos):
                escolhidos.append(b);del possiveis[z]
        alocadas[uid]=sorted(escolhidos,key=chave_endereco)
    return alocadas


def plano_blocos(fila,ids,limite,geo,pos,ancora=None,sementes=None):
    """Equilibra quantidade, prioriza um território e acrescenta blocos compactos.
    O limite de 500 m vale dentro de cada bloco, não entre blocos.
    A proximidade entre blocos usa a coordenada conhecida (distância em linha reta).
    Sem coordenada, prioriza mesma rua e número; nunca supõe metros desconhecidos.
    """
    saida={u:[] for u in ids}
    if not ids or not fila:return saida
    total=min(len(fila),len(ids)*limite);base,extra=divmod(total,len(ids))
    pools=defaultdict(set);ruas=defaultdict(set);grade=defaultdict(set)
    for k,r in fila.items():
        t=r.get("territorio");rua=normalizar_rua(r["rua"]);p=pos[k]
        pools[t].add(k);ruas[(t,rua)].add(k)
        if p is not None:grade[(t,int(p[0]//500),int(p[1]//500))].add(k)
    pre={}
    def vizinhos(k):
        if k in pre:return pre[k]
        r=fila[k];t=r.get("territorio");rua=normalizar_rua(r["rua"]);p=pos[k]
        ns=set(ruas[(t,rua)])
        if p is not None:
            x,y=int(p[0]//500),int(p[1]//500)
            for dx in (-1,0,1):
                for dy in (-1,0,1):ns.update(grade.get((t,x+dx,y+dy),()))
        def perto(z):
            if z==k:return True
            q=pos[z];b=fila[z]
            if p is not None and q is not None:return math.hypot(p[0]-q[0],p[1]-q[1])<=DISTANCIA_NC
            na,nb=numero_nc(r["numero"]),numero_nc(b["numero"])
            return bool(rua and rua==normalizar_rua(b["rua"]) and na and nb and abs(na[0]-nb[0])<=FAIXA_SEM_GPS)
        pre[k]={z for z in ns if perto(z)}
        return pre[k]
    def custo(a,k):
        b=fila[k];p=pos.get(a["local"]);q=pos[k]
        if p is not None and q is not None:return (0,math.hypot(p[0]-q[0],p[1]-q[1]))
        na,nb=numero_nc(a["numero"]),numero_nc(b["numero"])
        if na and nb and normalizar_rua(a["rua"])==normalizar_rua(b["rua"]):return (1,abs(na[0]-nb[0]))
        return (2,math.inf)
    for i,uid in enumerate(ids):
        alvo=base+int(i<extra)
        ultimo=ancora if i==0 else None
        terr=object()
        while len(saida[uid])<alvo:
            faltam=alvo-len(saida[uid]);disps=[t for t,v in pools.items() if v]
            if not disps:break
            if terr not in disps:
                if ultimo and ultimo.get("territorio") in disps:terr=ultimo["territorio"]
                elif ultimo:
                    terr=min(disps,key=lambda t:(min(custo(ultimo,k) for k in pools[t]),t in (None,0),-len(pools[t]),str(t)))
                else:
                    ts=[t for t in disps if sementes and pools[t].intersection(sementes)]
                    terr=min(ts or disps,key=lambda t:(t in (None,0),len(pools[t])<faltam,abs(len(pools[t])-faltam),str(t)))
            pool=pools[terr]
            if ultimo:
                k=min(pool,key=lambda z:(custo(ultimo,z),fila[z]["usuario"]!=uid,chave_endereco(fila[z])))
            else:
                opcoes=pool.intersection(sementes or ()) or pool
                k=min(opcoes,key=lambda z:(-min(faltam,len(vizinhos(z)&pool)),fila[z]["usuario"]!=uid,chave_endereco(fila[z])))
            a=fila[k];bloco=[a];pool.remove(k)
            for z in sorted(vizinhos(k)&pool,key=lambda z:(custo(a,z),fila[z]["usuario"]!=uid,chave_endereco(fila[z]))):
                if len(bloco)>=faltam:break
                b=fila[z]
                if all(par_proximo(c,b,geo,pos)[0] for c in bloco):
                    bloco.append(b);pool.remove(z)
            # Caminhar por vizinhos conhecidos dentro do bloco, em vez de alternar ruas.
            ordenado=[bloco[0]];resto=bloco[1:]
            while resto:
                b=min(resto,key=lambda b:(custo(ordenado[-1],b["local"]),chave_endereco(b)))
                ordenado.append(b);resto.remove(b)
            saida[uid].extend(ordenado);ultimo=ordenado[-1]
    return saida


def descrever_blocos(casas,geo,pos):
    """Reconfere a ordem apresentada/salva; inicia outro bloco quando necessário.
    Os blocos são locais ao território; intervalos não são declarados como metros.
    """
    linhas=[];bloco=[];n=0;maior=0.;sem=False
    for a in casas:
        testes=[par_proximo(a,b,geo,pos) for b in bloco] if bloco and a.get("territorio")==bloco[0].get("territorio") else []
        novo=not bloco or a.get("territorio")!=bloco[0].get("territorio") or any(not vale for vale,_ in testes)
        if novo:n+=1;bloco=[]
        else:
            for _,d in testes:
                if d is not None:maior=max(maior,d)
        bloco.append(a);sem=sem or pos.get(a["local"]) is None
        linhas.append({**a,"bloco":n})
    return linhas,{"blocos":n,"distancia_m":None if sem else math.ceil(maior),"distancia_conferida":not sem}


def registrar(app, db, exige, corpo, resumo, candidatos, gravar, corrigir_visita, base_ruas=None, projetar=None, navegar=None):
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
        r={x["id"]:dict(x) for x in c.execute("""SELECT id,nome,vinculo,privilegio,chegada,saida,senha<>'' AS entra
            FROM usuarios WHERE ativo=1 AND ((congregacao_id=? AND tipo IN ('publicador','dirigente','admin'))
              OR (tipo='master' AND id=?)) ORDER BY chave_nome,id""",(g.cong,g.eu['id'] if g.eu['tipo']=='master' else -1))}
        # Outros masters só entram neste escopo se estiverem presentes na saída ou associados a lista da congregação.
        d=saidas.estado(c,g.cong);turno=d["nc"]
        masters=set(turno["presentes"]) if saidas.ativa(turno) else set()
        for x in c.execute("SELECT id,nome,vinculo,privilegio,chegada,saida,senha<>'' AS entra FROM usuarios WHERE ativo=1 AND tipo='master'"):
            if x["id"] in masters or c.execute("SELECT 1 FROM nc_listas WHERE usuario=? AND cong=? LIMIT 1",(x["id"],g.cong)).fetchone():r[x["id"]]=dict(x)
        return r

    def lista_manual(lst):
        return lst["expira"]==saidas.SEM_PRAZO

    def fim(lst,por_link=False):
        limite=min(lst["expira"],lst["fechada"] or lst["expira"])
        # Um convite externo continua temporário, inclusive para listas de encerramento manual.
        if por_link and lista_manual(lst):
            limite=min(limite,lst["link_criado"]+saidas.VALIDADE_LINK)
        return limite

    def roteiro_lista(c,lid):
        r=saidas.ler(c,"nc_roteiro:"+str(lid),None)
        return r if isinstance(r,dict) and r.get("versao")==1 else None

    def salvar_roteiro(c,lid,pares,territorios):
        saidas.salvar(c,"nc_roteiro:"+str(lid),{"versao":1,"ordem":[i for i,_ in pares],"blocos":{str(i):n for i,n in pares},"territorios":sorted(territorios) if territorios is not None else None})

    def resumo_lista(c,lst,agora,gestao=False,validas=None,por_link=False):
        casas=[];roteiro=roteiro_lista(c,lst["id"])
        for csa in c.execute("""SELECT a.*,r.estado,r.resultado,r.quando,r.recebido,r.por_link,(SELECT COUNT(*) FROM nc_voltas v WHERE v.casa=a.id) AS anteriores FROM nc_casas a LEFT JOIN nc_retornos r ON r.casa=a.id
            WHERE a.lista=? AND (a.retirada IS NULL OR r.estado='revisar') ORDER BY a.rua COLLATE NOCASE,CAST(a.numero AS INTEGER),a.numero COLLATE NOCASE,a.unidade,a.id""",(lst["id"],)):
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
            if roteiro:item["bloco"]=roteiro["blocos"].get(str(csa["id"]),max(roteiro["blocos"].values(),default=0)+1)
            casas.append(item)
        if roteiro:
            ordem={i:k for k,i in enumerate(roteiro["ordem"])}
            casas.sort(key=lambda a:(ordem.get(a["id"],len(ordem)),a["id"]))
        d={k:lst[k] for k in ("id","nome","no_app","limite")}
        if roteiro:d["blocos"]=len({a["bloco"] for a in casas})
        vinc=saidas.vinculo_nc(c,lst)
        if vinc:
            d["nome"]=" | ".join(vinc["nomes"])
            if gestao:
                d.update(dupla=vinc["ids"],saida_id=vinc["saida"])
                if roteiro:d["territorios_geracao"]=roteiro["territorios"]
        if gestao:
            d["usuario"]=lst["usuario"]
        limite=fim(lst,por_link)
        if navegar and limite>agora:
            d.update(navegar(casas,lst["cong"]))
        return dict(d,casas=casas,ativa=limite>agora,expira=limite,encerramento_manual=lista_manual(lst) and not por_link)

    def autores_lista(c,lst):
        x=saidas.vinculo_nc(c,lst)
        return x["ids"] if x else [lst["usuario"]]

    def pode_enviar_lista(c,lst,usuarios):
        return any(usuarios.get(uid,{}).get("entra") for uid in autores_lista(c,lst))

    def autoria_pendente(c,lst,cid,tentativa):
        autor=saidas.ler(c,f"saida_nc_autor:{cid}:{tentativa}",lst["usuario"])
        if autor==lst["usuario"]:return lst
        x=saidas.vinculo_nc(c,lst)
        if x and autor in x["ids"]:
            return {**dict(lst),"usuario":autor,"nome":x["nomes"][x["ids"].index(autor)]}
        if x and str(autor) in x.get("autores_anteriores",{}):
            return {**dict(lst),"usuario":autor,"nome":x["autores_anteriores"][str(autor)]}
        return lst

    def disponiveis(c, todas, agora):
        ocupadas={r[0] for r in c.execute("""SELECT a.local FROM nc_casas a JOIN nc_listas l ON l.id=a.lista
          LEFT JOIN nc_retornos r ON r.casa=a.id WHERE l.cong=?
          AND (r.estado='revisar' OR (a.retirada IS NULL AND l.fechada IS NULL AND l.expira>?))""",(g.cong,agora))}
        return {k:v for k,v in todas.items() if k not in ocupadas}

    def totais_territorios(casas):
        cont={}
        for r in casas.values():
            n=r["territorio"]
            cont[n]=cont.get(n,0)+1
        return cont

    def escopo_lista(c, ident):
        return c.execute("SELECT * FROM nc_listas WHERE id=? AND cong=?",(ident,g.cong)).fetchone()

    def gravar_casa(c,lid,r,agora):
        return c.execute("""INSERT INTO nc_casas(lista,local,origem,rua,numero,unidade,territorio,designada)
          VALUES (?,?,?,?,?,?,?,?)""",(lid,r["local"],r["origem"],r["rua"],r["numero"],r["unidade"],r["territorio"],agora)).lastrowid

    def gerencia_nc(c):
        return saidas.gerencia_saida(saidas.estado(c,g.cong)["nc"],g.eu)

    def turno_ajudante(c):
        s=saidas.estado(c,g.cong)["nc"]
        return s if saidas.ajudante_saida(s,g.eu) else None

    def escopo_gestao_lista(c, ident):
        l=escopo_lista(c,ident)
        s=turno_ajudante(c)
        if s and l:
            v=saidas.vinculo_nc(c,l)
            if not v or v["saida"]!=s["id"]:return None
        return l

    @app.get("/api/nao-em-casa/gestao")
    @exige()
    def nc_gestao():
        agora=time.time()
        with closing(db()) as c:
            c.execute("BEGIN")
            if not gerencia_nc(c):return erro("Somente o responsável, seus ajudantes ou o Master podem gerenciar.",403)
            usuarios_atuais=membros(c)
            todas=candidatos(c)
            fila=disponiveis(c,todas,agora)
            cont=totais_territorios(fila)
            cont_total=totais_territorios(todas)
            # Se chegar uma tentativa offline depois da exclusão visual, ela volta à gestão
            # só para revisão; nada muda nas visitas, nos endereços ou na validade original da lista.
            turno_aux=turno_ajudante(c)
            listas=[dict(resumo_lista(c,l,agora,True),
                        pode_anotar=pode_enviar_lista(c,l,usuarios_atuais),
                        pode_excluir=g.eu["tipo"]=="master" and fim(l)<=agora and not l["pendente"])
                    for l in c.execute("""WITH pendentes AS (
                        SELECT DISTINCT a.lista FROM nc_casas a JOIN nc_retornos r ON r.casa=a.id
                          JOIN nc_listas lp ON lp.id=a.lista WHERE lp.cong=? AND r.estado='revisar')
                    SELECT l.*, p.lista IS NOT NULL AS pendente FROM nc_listas l
                      LEFT JOIN pendentes p ON p.lista=l.id
                      LEFT JOIN nc_listas_ocultas o ON o.lista=l.id
                    WHERE l.cong=? AND (p.lista IS NOT NULL OR (o.lista IS NULL AND COALESCE(l.fechada,l.expira)>?))
                    ORDER BY (l.fechada IS NULL AND l.expira>?) DESC,l.id DESC LIMIT 160""",
                    (g.cong,g.cong,agora-14*86400,agora)) if turno_aux is None or (saidas.vinculo_nc(c,l) or {}).get("saida")==turno_aux["id"]]
        return resp(dict(usuarios=list(usuarios_atuais.values()),territorios=cont,territorios_total=cont_total,total=len(todas),disponiveis=len(fila),listas=listas))

    @app.get("/api/nao-em-casa/gestao/detalhes")
    @exige()
    def nc_gestao_detalhes():
        grupo=request.args.get("grupo", "")
        pos=request.args.get("offset", "0")
        if grupo not in ("total","disponiveis") or not re.fullmatch(r"[0-9]{1,9}",pos):
            return erro("Confira os detalhes solicitados.")
        filtro=request.args.get("territorios")
        if filtro is not None and not re.fullmatch(r"[1-9][0-9]{0,2}(?:,[1-9][0-9]{0,2}){0,998}",filtro):
            return erro("Confira os territórios solicitados.")
        selecionados=set(map(int,filtro.split(","))) if filtro is not None else None
        offset=int(pos)
        passo=50
        with closing(db()) as c, c:
            c.execute("BEGIN")
            if not gerencia_nc(c):return erro("Somente o responsável, seus ajudantes ou o Master podem gerenciar.",403)
            todas=candidatos(c)
            fila=disponiveis(c,todas,time.time())
            origem=todas if grupo=="total" else fila
            if selecionados is not None:
                origem={k:r for k,r in origem.items() if r["territorio"] in selecionados}
            ordenadas=sorted(origem.items(),key=lambda x:(
                x[1]["territorio"],x[1]["rua"].casefold(),numero_para_ordenar(x[1]["numero"]),x[1]["unidade"],x[0]))
            casas=[dict({campo:r[campo] for campo in ("rua","numero","unidade","territorio")},disponivel=k in fila)
                   for k,r in ordenadas[offset:offset+passo]]
        return resp(dict(casas=casas,total=len(ordenadas),proximo=offset+passo if offset+passo<len(ordenadas) else None))

    # Master-only simulation, independent of both live outing states. Never reserve or write a home.
    def piloto_pessoas(c):
        ps=saidas.membros(c,g.cong,{})
        return {-i:{**{k:p[k] for k in ("nome","entra","vinculo","chegada","saida","grupo","faixa")},"id":-i,"conjuge":-p["conjuge"] if p["conjuge"] in ps and (ps[p["conjuge"]]["tipo"]!="master" or p["conjuge"]==g.eu["id"]) else None}
                for i,p in ps.items() if p["tipo"]!="master" or i==g.eu["id"]}

    def piloto_chave(r):
        return hashlib.sha256((r["local"]+"|"+str(r["origem"])).encode()).hexdigest()

    @app.route("/api/nao-em-casa/piloto",methods=["GET","POST"])
    @exige("master")
    def nc_piloto():
        with closing(db()) as c:
            c.execute("PRAGMA query_only=ON")
            c.execute("BEGIN")
            pessoas=piloto_pessoas(c)
            todas=candidatos(c)
            fila=disponiveis(c,todas,time.time())
            cont=totais_territorios(fila)
            if request.method=="GET":
                return resp(dict(simulacao=True,pessoas=list(pessoas.values()),territorios=cont,territorios_total=totais_territorios(todas),
                                 total=len(todas),disponiveis=len(fila)))
            j=corpo();grupos=j.get("grupos");modo=j.get("modo");limite=j.get("limite");terr=j.get("territorios")
            excluir=j.get("excluir",[])
            if (modo not in ("duplas","individual") or not inteiro(limite) or limite>LIMITE
                or not isinstance(grupos,list) or not 1<=len(grupos)<=80
                or not isinstance(excluir,list) or len(excluir)>6400
                or any(not isinstance(x,str) or not re.fullmatch(r"[0-9a-f]{64}",x) for x in excluir)
                or (terr is not None and (not isinstance(terr,list) or not 1<=len(terr)<=999 or any(not inteiro(n) or n>999 for n in terr)))):
                return erro("Confira os participantes, territórios e limite da simulação.")
            ids=[]
            for gr in grupos:
                gs=gr.get("ids") if isinstance(gr,dict) else None
                if not isinstance(gs,list) or not 1<=len(gs)<=3 or any(type(i) is not int or i not in pessoas for i in gs):
                    return erro("Participante indisponível nesta congregação.")
                ids.extend(gs)
                if modo=="individual" and len(gs)!=1:return erro("Escolha listas individuais.")
            if len(set(ids))!=len(ids):return erro("Cada participante só pode entrar uma vez.")
            if modo=="duplas":
                try:saidas.validar_grupos(grupos,ids,pessoas,permitir_manual=True)
                except ValueError as e:return erro(str(e))
            excl=set(excluir)
            fila={k:v for k,v in fila.items() if (terr is None or v["territorio"] in terr) and piloto_chave(v) not in excl}
            def casa(r):return {**{k:r[k] for k in ("rua","numero","unidade","territorio","bloco")},"chave":piloto_chave(r)}
            titulares=[-gr["ids"][0] for gr in grupos]
            with GeoNC(base_ruas() if base_ruas else None,projetar) as geo:
                pos={k:geo.posicao(r) for k,r in fila.items()}
                if j.get("listas") is None:
                    plano=plano_blocos(fila,titulares,limite,geo,pos)
                else:
                    drafts=j["listas"];por_chave={piloto_chave(r):r for r in fila.values()}
                    if not isinstance(drafts,list) or len(drafts)!=len(grupos):return erro("Confira as listas.")
                    plano={};usadas=set()
                    for u,cs in zip(titulares,drafts):
                        if not isinstance(cs,list) or len(cs)>limite or any(not isinstance(k,str) or k in usadas or k not in por_chave for k in cs) or len(set(cs))!=len(cs):
                            return erro("O endereço não está disponível ou o limite foi excedido. Gere nova prévia.",409)
                        usadas.update(cs);plano[u]=[por_chave[k] for k in cs]
                descritos={u:descrever_blocos(plano[u],geo,pos) for u in titulares}
                return resp(dict(simulacao=True,total=len(fila),restantes=len(fila)-sum(len(v) for v in plano.values()),
                    listas=[dict(ids=gr["ids"],casas=[casa(r) for r in descritos[u][0]],**descritos[u][1],**({"manual":True} if gr.get("manual") is True else {}))
                            for gr,u in zip(grupos,titulares)]))

    @app.post("/api/nao-em-casa/previa")
    @exige()
    def nc_previa_editar():
        # O rascunho pertence à saída, não à tela nem a um aparelho.
        j=corpo()
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            d=saidas.estado(c,g.cong); turno=d["nc"]
            if not gerencia_nc(c):return erro("Sem permissão para gerenciar esta saída.",403)
            if not saidas.ativa(turno) or j.get("saida_id")!=turno["id"]:
                return erro("A saída mudou. Atualize a tela.",409)
            previa=turno.get("previa_nc")
            if not previa or j.get("token_previa")!=previa["token"]:
                return erro("A prévia mudou. Abra a prévia atual antes de editar.",409)
            if j.get("acao")=="cancelar":
                if j.get("confirmar") is not True:return erro("Confirme o cancelamento da prévia.",409)
                turno.pop("previa_nc",None)
                saidas.gravar_estado(c,g.cong,d)
                return resp({"ok":True,"rev":d["rev"]})
            if j.get("acao")!="editar":return erro("Ação inválida.")
            listas=j.get("listas"); req=previa["req"]; dados=previa["dados"]
            if not isinstance(listas,dict) or set(listas)!=set(map(str,req["usuarios"])):
                return erro("Confira a distribuição.")
            originais={a["local"]:a for a in previa["originais"]}
            usadas=set(); atualizadas=[]
            for l in dados["listas"]:
                refs=listas[str(l["usuario"])]
                if not isinstance(refs,list) or len(refs)>req["limite"]:return erro("A lista excedeu o limite.")
                cs=[]
                for ref in refs:
                    if not isinstance(ref,dict) or not isinstance(ref.get("local"),str):return erro("Confira os endereços.")
                    k=ref["local"];a=originais.get(k)
                    if k in usadas or not a or a["origem"]!=ref.get("origem"):
                        return erro("Endereço inválido ou duplicado.")
                    usadas.add(k);cs.append(a)
                atualizadas.append({**l,"casas":cs,"alterada":l.get("alterada",False) or cs!=l["casas"]})
            dados["listas"]=atualizadas
            dados["restantes"]=dados["total"]-len(usadas)
            previa["token"]=secrets.token_hex(16)
            req["token_previa"]=previa["token"]
            req["saida_rev"]=d["rev"]+1
            saidas.gravar_estado(c,g.cong,d)
            return resp({"previa":previa,"rev":d["rev"]})

    @app.post("/api/nao-em-casa/gerar")
    @exige()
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
            not valido_terr or not ((type(horas) is int and horas in (2,4,8,12)) or (horas is None and "saida_id" in j))):
            return erro("Confira quem está presente e o limite de casas.")
        agora=time.time()
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE" if j.get("listas") is not None or j.get("persistir_previa") is True or j.get("token_previa") else "BEGIN")
            if not gerencia_nc(c):return erro("Somente o responsável, seus ajudantes ou o Master podem gerenciar.",403)
            estado_turno=saidas.estado(c,g.cong); saida_atual=estado_turno["nc"]
            previa_ativa=saida_atual.get("previa_nc") if saidas.ativa(saida_atual) else None
            token=j.get("token_previa")
            if previa_ativa and (j.get("saida_id")!=saida_atual["id"] or token!=previa_ativa["token"]):
                return erro("Já existe uma prévia protegida. Volte a Conferir para continuar ou cancele-a explicitamente.",409)
            if token and not previa_ativa:return erro("A prévia já foi salva ou cancelada. Atualize.",409)
            # Uma presença nova (ou outra saída) não invalida a prévia por si só:
            # a composição e os endereços são revalidados integralmente abaixo.
            if previa_ativa:
                j["saida_rev"]=estado_turno["rev"]
            if (j.get("persistir_previa") is True or previa_ativa) and (not saidas.ativa(saida_atual) or j.get("saida_id")!=saida_atual["id"] or not j.get("grupos_novos")):
                return erro("Abra uma saída ativa para proteger a prévia.",409)
            users=membros(c)
            # Novo fluxo: planeja apenas presentes sem lista ativa, sem tocar nas listas anteriores.
            novos=j.get("grupos_novos")
            if turno_ajudante(c) and novos is None:return erro("Ajudantes só gerenciam as listas desta saída.",403)
            try:
                if novos is None:
                    pareamento=saidas.verificar_nc(c,g.cong,j,ids)
                else:
                    d=saidas.estado(c,g.cong); turno=d["nc"]; ps=saidas.membros(c,g.cong,d)
                    if not saidas.ativa(turno) or j.get("saida_id")!=turno["id"] or j.get("saida_rev")!=d["rev"]:
                        raise ValueError("A presença mudou. Atualize antes de gerar as listas.")
                    ocupados=set()
                    for l in c.execute("SELECT * FROM nc_listas WHERE cong=? AND fechada IS NULL AND expira>?",(g.cong,agora)):
                        ocupados.update(autores_lista(c,l))
                    if not isinstance(novos,list) or not 1<=len(novos)<=80 or any(not isinstance(gp,dict) or not isinstance(gp.get("ids"),list) or not 1<=len(gp["ids"])<=3 for gp in novos):
                        raise ValueError("Confira os grupos.")
                    participantes=[i for gp in novos for i in gp["ids"]]
                    if any(not inteiro(i) or i not in turno["presentes"] or i not in users or i in ocupados for i in participantes) or len(set(participantes))!=len(participantes):
                        raise ValueError("Use apenas presentes que ainda não têm lista ativa.")
                    if j.get("modo_nc")=="individual":
                        if any(len(gp["ids"])!=1 for gp in novos):raise ValueError("Confira as listas individuais.")
                    elif j.get("modo_nc")=="duplas":
                        saidas.validar_grupos(novos,participantes,ps,permitir_manual=True)
                    else:raise ValueError("Confira o modo de trabalho.")
                    grupos={gp["ids"][0]:gp["ids"] for gp in novos}
                    if set(grupos)!=set(ids):raise ValueError("Confira os titulares das listas.")
                    if not saidas.manual(turno) and horas is not None and horas!=turno["horas"]:raise ValueError("A validade mudou. Atualize a saída.")
                    pareamento=(d,turno,grupos,ps)
            except ValueError as e:return erro(str(e),409)
            if not pareamento and horas is None:return erro("Confira a validade da lista avulsa.")
            if any(u not in users for u in ids):
                return erro("Escolha usuários ativos da congregação.")
            fila=disponiveis(c,candidatos(c),agora)
            if territorios is not None:
                fila={k:v for k,v in fila.items() if v["territorio"] in territorios}
            confirmadas=j.get("listas")
            with GeoNC(base_ruas() if base_ruas else None,projetar) as geo:
                pos={k:geo.posicao(r) for k,r in fila.items()}
                if confirmadas is None:
                    sugeridas=plano_blocos(fila,ids,limite,geo,pos)
                    descritas={u:descrever_blocos(sugeridas[u],geo,pos) for u in ids}
                    dados=dict(listas=[dict(usuario=u,nome=" | ".join(pareamento[3][i]["nome"] for i in pareamento[2][u]) if pareamento else users[u]["nome"],casas=descritas[u][0],
                        **descritas[u][1]) for u in ids],
                        total=len(fila),restantes=len(fila)-sum(map(len,sugeridas.values())),
                        limite_m=500,sem_coordenadas=sum(p is None for p in pos.values()))
                    if j.get("persistir_previa") is True or previa_ativa:
                        if not any(l["casas"] for l in dados["listas"]):
                            return erro("Nenhum endereço disponível. A preparação anterior foi preservada.",409)
                        d,turno,_,_=pareamento
                        token=secrets.token_hex(16)
                        req={k:j[k] for k in ("usuarios","limite","territorio","saida_id","grupos_novos","modo_nc")}
                        req.update(saida_rev=d["rev"]+1,token_previa=token,persistir_previa=True)
                        previa={"token":token,"req":req,"dados":dados,"originais":[a for l in dados["listas"] for a in l["casas"]]}
                        turno["previa_nc"]=previa
                        saidas.gravar_estado(c,g.cong,d)
                        return resp({**dados,"previa":previa,"rev":d["rev"]})
                    return resp(dados)
                if not isinstance(confirmadas,dict) or set(confirmadas)!=set(map(str,ids)):
                    return erro("Confira a distribuição.")
                if previa_ativa:
                    req=previa_ativa["req"]
                    if any(j.get(k)!=req[k] for k in ("usuarios","limite","territorio","saida_id","grupos_novos","modo_nc")):
                        return erro("A configuração da prévia mudou. Confirme a prévia atual.",409)
                    esperadas={str(l["usuario"]):[{k:a[k] for k in ("local","origem")} for a in l["casas"]] for l in previa_ativa["dados"]["listas"]}
                    if confirmadas!=esperadas:return erro("Salve as alterações da prévia antes de distribuir.",409)
                usadas=set();planos_confirmados={}
                for u in ids:
                    casas=confirmadas[str(u)]
                    if not isinstance(casas,list) or len(casas)>limite:
                        return erro("A lista excedeu o limite de casas.")
                    escolhidas=[]
                    for v in casas:
                        if not isinstance(v,dict) or not isinstance(v.get("local"),str) or v["local"] in usadas:
                            return erro("Cada endereço pode estar em apenas uma lista.")
                        atual=fila.get(v["local"])
                        if not atual or atual["origem"]!=v.get("origem"):
                            return erro("Uma casa mudou de situação. Gere novamente a prévia.",409)
                        usadas.add(v["local"]);escolhidas.append(atual)
                    planos_confirmados[u]=descrever_blocos(escolhidas,geo,pos)[0]
                if not usadas:
                    return erro("Não há endereços para distribuir.")
                listas=[]
                for u in ids:
                    casas=confirmadas[str(u)]
                    if casas:
                        lid=c.execute("""INSERT INTO nc_listas(cong,usuario,nome,criada,expira,limite)
                            VALUES(?,?,?,?,?,?)""",(g.cong,u,users[u]["nome"],agora,pareamento[1]["expira"] if pareamento else agora+3600*horas,limite)).lastrowid
                        if pareamento:
                            d,turno,duplas,ps=pareamento
                            saidas.salvar(c,"saida_nc_lista:"+str(lid),{"cong":g.cong,"saida":turno["id"],"ids":duplas[u],"nomes":[ps[i]["nome"] for i in duplas[u]]})
                        pares=[(gravar_casa(c,lid,r,agora),r["bloco"]) for r in planos_confirmados[u]]
                        salvar_roteiro(c,lid,pares,territorios)
                        listas.append(lid)
                if pareamento:
                    manuais={gp["ids"][0] for gp in (novos or []) if gp.get("manual") is True}
                    efetivos=[{"ids":pareamento[2][u],"quadras":[],**({"manual":True} if u in manuais else {})} for u in ids if confirmadas[str(u)]]
                    if novos is not None:
                        # Só substitui rascunhos dos participantes recém-atendidos.
                        usados_ids={i for gp in efetivos for i in gp["ids"]}
                        pareamento[1]["grupos"]=[gp for gp in pareamento[1]["grupos"] if not usados_ids.intersection(gp["ids"])]+efetivos
                    if novos is not None:
                        pareamento[1]["config_nc"]={"modo":j["modo_nc"],"limite":limite,"territorios":sorted(territorios) if territorios is not None else None}
                    if novos is None or j.get("modo_nc")=="duplas":
                        saidas.historico_add(pareamento[0],efetivos)
                    if previa_ativa:
                        pareamento[1].pop("previa_nc",None)
                    saidas.gravar_estado(c,g.cong,pareamento[0])
        return resp({"ok":True,"listas":listas},201)

    @app.post("/api/nao-em-casa/reorganizar")
    @exige()
    def nc_reorganizar():
        j=corpo()
        ids=j.get("listas")
        confirmar=j.get("confirmar") is True
        if not isinstance(ids,list) or not 1<=len(ids)<=160 or not all(inteiro(x) for x in ids) or len(set(ids))!=len(ids):
            return erro("Escolha as listas ativas que deseja reorganizar.")
        if confirmar and (j.get("sincronizado") is not True or not isinstance(j.get("versao"),str)):
            return erro("Confirme que os publicadores sincronizaram e pausaram as anotações.")
        agora=time.time()
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE" if confirmar else "BEGIN")
            if not gerencia_nc(c):return erro("Somente o responsável, seus ajudantes ou o Master podem gerenciar.",403)
            listas=[escopo_gestao_lista(c,i) for i in sorted(ids)]
            if any(l is None for l in listas):return erro("Uma lista não pertence à congregação selecionada.",404)
            if any(fim(l)<=agora for l in listas):return erro("Uma lista foi encerrada. Atualize a gestão.",409)
            for l in listas:
                if not c.execute("SELECT 1 FROM usuarios WHERE id=? AND ativo=1 AND (congregacao_id=? OR tipo='master')",(l["usuario"],g.cong)).fetchone():
                    return erro("Um publicador não tem mais acesso. Confira a lista.",409)
            marcas=",".join("?" for _ in ids)
            todas=candidatos(c)
            fila=disponiveis(c,todas,agora)
            # Reservas de outras listas e retornos em conferência não entram na redistribuição.
            bloqueadas={x[0] for x in c.execute(f"""SELECT a.local FROM nc_casas a JOIN nc_listas l ON l.id=a.lista
                LEFT JOIN nc_retornos r ON r.casa=a.id WHERE l.cong=? AND
                (r.estado='revisar' OR (l.id NOT IN ({marcas}) AND a.retirada IS NULL AND l.fechada IS NULL AND l.expira>?))""",
                (g.cong,*ids,agora))}
            originais={};registros={};ja_retiradas={}
            for l in listas:
                rows=[dict(x) for x in c.execute("""SELECT a.*,r.estado,r.resultado,r.quando,r.recebido
                    FROM nc_casas a LEFT JOIN nc_retornos r ON r.casa=a.id
                    WHERE a.lista=? ORDER BY a.id""",(l["id"],))]
                registros[l["id"]]=rows
                originais[l["id"]]={r["local"]:r for r in rows if r["retirada"] is None and r["estado"] is None}
                ja_retiradas[l["id"]]={r["local"] for r in rows if r["retirada"] is not None}
                for k,r in originais[l["id"]].items():
                    atual=todas.get(k)
                    if atual and atual["origem"]==r["origem"] and k not in bloqueadas:fila[k]=atual
            disponiveis_novas=dict(fila)
            propostas=[];planos={};roteiros_novos={}
            with GeoNC(base_ruas() if base_ruas else None,projetar) as geo:
                pos={k:geo.posicao(r) for k,r in fila.items()}
                # Listas com trabalho registrado são priorizadas para manter o publicador perto da última casa.
                def trabalhadas(l):
                    return [r for r in registros[l["id"]] if r["retirada"] is None and r["estado"] is not None]
                ordenadas=sorted(listas,key=lambda l:(-int(bool(trabalhadas(l))),l["id"]))
                for l in ordenadas:
                    lid=l["id"];feitas=trabalhadas(l)
                    cap=max(0,l["limite"]-len(feitas))
                    opcoes={k:r for k,r in disponiveis_novas.items() if k not in ja_retiradas[lid]}
                    roteiro=roteiro_lista(c,lid);ancora=None
                    if roteiro and roteiro["territorios"] is not None:opcoes={k:r for k,r in opcoes.items() if r["territorio"] in roteiro["territorios"]}
                    if feitas:
                        ancora=dict(max(feitas,key=lambda r:(r["quando"] or 0,r["id"])))
                        ancora["local"]="ref:"+str(lid)
                        pos[ancora["local"]]=geo.posicao(ancora)
                        if not roteiro:opcoes={k:r for k,r in opcoes.items() if par_proximo(ancora,r,geo,pos)[0]}
                    # Sem visitas registradas, partir de um endereço já atribuído
                    # sempre que possível, evitando mudar a pessoa para outro bairro.
                    sementes=set(originais[lid])&set(opcoes) if not ancora else None
                    novas=(plano_blocos(opcoes,[l["usuario"]],cap,geo,pos,ancora=ancora,sementes=sementes) if roteiro else plano_proximo(opcoes,[l["usuario"]],cap,geo,pos,sementes=sementes))[l["usuario"]] if cap and opcoes else []
                    for r in novas:disponiveis_novas.pop(r["local"],None)
                    antigos=set(originais[lid]);novos={r["local"] for r in novas}
                    planos[lid]=novas
                    if roteiro:
                        descritas,meta=descrever_blocos(novas,geo,pos)
                        roteiros_novos[lid]=(roteiro,descritas)
                    else:meta=resumo_proximidade(novas+([ancora] if ancora else []),geo,pos) or {"distancia_conferida":False,"distancia_m":None}
                    propostas.append(dict(id=lid,nome=l["nome"],trabalhados=len(feitas),pendentes_antes=len(antigos),
                        pendentes_depois=len(novos),mantidos=len(antigos&novos),retirados=len(antigos-novos),novos=len(novos-antigos),
                        casas=[{k:r[k] for k in ("rua","numero","unidade","territorio")} for r in novas],**meta))
            # Recalcular sob lock na confirmação. Se houve nova anotação, correção,
            # transferência ou mudança do plano, exigir uma nova prévia.
            assinatura=hashlib.sha256(json.dumps({
                "listas":[dict(l) for l in listas],"registros":registros,
                "planos":{lid:[(r["local"],r["origem"]) for r in novas] for lid,novas in planos.items()}
            },sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
            if not confirmar:
                return resp(dict(listas=sorted(propostas,key=lambda p:p["id"]),versao=assinatura,
                    retirados=sum(p["retirados"] for p in propostas),novos=sum(p["novos"] for p in propostas)))
            if j["versao"]!=assinatura:
                return erro("As listas mudaram ou receberam anotações. Gere uma nova prévia antes de reorganizar.",409)
            # Preservar identificadores e todos os retornos. A retirada lógica
            # permite receber anotações offline anteriores à retirada para conferência.
            momento=time.time()
            if any(fim(l)<=momento for l in listas):return erro("Uma lista acabou de encerrar. Atualize a gestÃ£o.",409)
            removidas=0;incluidas=0
            for l in listas:
                lid=l["id"];mantidos={r["local"] for r in planos[lid]}
                for k,r in originais[lid].items():
                    if k not in mantidos:
                        c.execute("UPDATE nc_casas SET retirada=? WHERE id=? AND retirada IS NULL",(momento,r["id"]))
                        removidas+=1
            for l in listas:
                lid=l["id"]
                for r in planos[lid]:
                    if r["local"] not in originais[lid]:
                        gravar_casa(c,lid,r,momento);incluidas+=1
                if lid in roteiros_novos:
                    roteiro,descritas=roteiros_novos[lid]
                    ativos={r["local"]:r["id"] for r in c.execute("SELECT id,local FROM nc_casas WHERE lista=? AND retirada IS NULL",(lid,))}
                    pend_ids={ativos[r["local"]] for r in descritas if r["local"] in ativos}
                    ativos_ids=set(ativos.values())
                    feitas_ids=[i for i in roteiro["ordem"] if i in ativos_ids and i not in pend_ids]
                    feitas_ids.extend(sorted(ativos_ids-pend_ids-set(feitas_ids)))
                    pares=[(i,roteiro["blocos"].get(str(i),1)) for i in feitas_ids]
                    offset=max((n for _,n in pares),default=0)
                    pares.extend((ativos[r["local"]],offset+r["bloco"]) for r in descritas if r["local"] in ativos)
                    salvar_roteiro(c,lid,pares,roteiro["territorios"])
            return resp(dict(ok=True,retirados=removidas,novos=incluidas,listas=len(listas)))

    @app.post("/api/nao-em-casa/listas/enviar-anotar")
    @exige()
    def nc_enviar_anotar():
        j=corpo()
        ids=j.get("listas")
        if (j.get("confirmar") is not True or not isinstance(ids,list) or not 1<=len(ids)<=160
                or not all(inteiro(x) for x in ids) or len(set(ids))!=len(ids)):
            return erro("Confirme quais listas serão enviadas.")
        enviadas=ja_enviadas=sem_acesso=encerradas=0
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            if not gerencia_nc(c):return erro("Somente o responsável, seus ajudantes ou o Master podem gerenciar.",403)
            # Valida o escopo de todo o lote antes de alterar qualquer lista.
            listas=[escopo_gestao_lista(c,lid) for lid in ids]
            if any(l is None for l in listas):
                return erro("Uma lista não pertence à congregação selecionada.",404)
            usuarios=membros(c)
            agora=time.time()
            for l in listas:
                if fim(l)<=agora:
                    encerradas+=1
                elif l["no_app"]:
                    ja_enviadas+=1
                elif not pode_enviar_lista(c,l,usuarios):
                    sem_acesso+=1
                else:
                    c.execute("UPDATE nc_listas SET no_app=1 WHERE id=?",(l["id"],))
                    enviadas+=1
        return resp(dict(ok=True,enviadas=enviadas,ja_enviadas=ja_enviadas,sem_acesso=sem_acesso,encerradas=encerradas))

    @app.post("/api/nao-em-casa/listas/<int:lid>")
    @exige()
    def nc_operar(lid):
        j=corpo()
        acao=j.get("acao")
        agora=time.time()
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            if not gerencia_nc(c):return erro("Somente o responsável, seus ajudantes ou o Master podem gerenciar.",403)
            lst=escopo_gestao_lista(c,lid)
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
                if not pode_enviar_lista(c,lst,membros(c)):
                    return erro("Este publicador não tem acesso ativo ao Anotar. Use Link ou QR Code.",409)
                c.execute("UPDATE nc_listas SET no_app=1 WHERE id=?",(lid,))
                return resp({"ok":True})
            if acao=="link":
                c.execute("DELETE FROM nc_links WHERE criada<? AND lista IN (SELECT id FROM nc_listas WHERE cong=? AND COALESCE(fechada,expira)<?)",(agora-RETENCAO,g.cong,agora-RETENCAO))
                if lista_manual(lst):
                    # Retain the offline recovery window; discard only tokens that can no longer be used.
                    c.execute("DELETE FROM nc_links WHERE lista=? AND criada<?",(lid,agora-saidas.VALIDADE_LINK-RETENCAO))
                if c.execute("SELECT COUNT(*) FROM nc_links WHERE lista=?",(lid,)).fetchone()[0]>=20:
                    return erro("A lista atingiu o limite de links. Reuse um link já copiado.",409)
                token=secrets.token_urlsafe(32)
                c.execute("INSERT INTO nc_links VALUES (?,?,?)",(resumo(token),lid,agora))
                return resp({"link":"/registro-rapido#nc-"+token,"expira":min(fim(lst),agora+saidas.VALIDADE_LINK) if lista_manual(lst) else fim(lst)},201)
            if acao not in ("retirar","mover") or not inteiro(j.get("casa")):
                return erro("Confira a ação.")
            csa=c.execute("""SELECT * FROM nc_casas a WHERE lista=? AND id=? AND retirada IS NULL
                AND NOT EXISTS (SELECT 1 FROM nc_retornos r WHERE r.casa=a.id)""",(lid,j["casa"])).fetchone()
            if csa is None:
                return erro("Esta casa já foi anotada ou retirada.",409)
            if acao=="mover":
                alvo=j.get("destino")
                dst=escopo_gestao_lista(c,alvo) if inteiro(alvo) else None
                if dst is None or dst["id"]==lid or fim(dst)<=agora or dst["usuario"] not in membros(c):
                    return erro("Escolha outra lista ativa da congregação.",409)
                if c.execute("SELECT COUNT(*) FROM nc_casas WHERE lista=? AND retirada IS NULL",(alvo,)).fetchone()[0]>=dst["limite"]:
                    return erro("A outra lista já atingiu seu limite.",409)
                if c.execute("SELECT 1 FROM nc_casas WHERE lista=? AND local=?",(alvo,csa["local"])).fetchone():
                    return erro("Este endereço já fez parte da outra lista.",409)
                r=candidatos(c).get(csa["local"])
                if not r or r["origem"]!=csa["origem"]:
                    return erro("O endereço mudou de situação. Confira em Registros.",409)
                # Manter as listas próximas também na movimentação manual.
                roteiro=roteiro_lista(c,alvo)
                escolhidas=[dict(x) for x in c.execute("SELECT id,local,rua,numero,unidade,territorio FROM nc_casas WHERE lista=? AND retirada IS NULL",(alvo,))]
                if roteiro:
                    permitidos=roteiro["territorios"]
                    if permitidos is not None and r["territorio"] not in permitidos:
                        return erro("Este endereço está fora dos territórios escolhidos para a lista.",409)
                    ordem={i:k for k,i in enumerate(roteiro["ordem"])}
                    escolhidas.sort(key=lambda a:(ordem.get(a["id"],len(ordem)),a["id"]))
                escolhidas.append(r)
                with GeoNC(base_ruas() if base_ruas else None,projetar) as geo:
                    pos={v["local"]:geo.posicao(v) for v in escolhidas}
                    if not roteiro and resumo_proximidade(escolhidas,geo,pos) is None:
                        return erro("O endereço fica distante da outra lista (limite de 500 m). Escolha uma lista próxima.",409)
                    novo_id=gravar_casa(c,alvo,r,agora)
                    if roteiro:
                        descritas,_=descrever_blocos(escolhidas,geo,pos)
                        pares=[(novo_id if a["local"]==r["local"] else a["id"],a["bloco"]) for a in descritas]
                        salvar_roteiro(c,alvo,pares,roteiro["territorios"])
            c.execute("UPDATE nc_casas SET retirada=? WHERE id=?",(agora,csa["id"]))
        return resp({"ok":True})

    @app.get("/api/nao-em-casa/minhas")
    @exige()
    def nc_minhas():
        agora=time.time()
        with closing(db()) as c:
            validas=candidatos(c)
            listas=[resumo_lista(c,l,agora,validas=validas) for l in c.execute("""SELECT * FROM nc_listas
              WHERE cong=? AND no_app=1 AND fechada IS NULL AND expira>? ORDER BY id DESC""",(g.cong,agora))
                    if saidas.autoriza_nc(c,l,g.eu["id"])]
        return resp({"listas":listas})

    def publico(c,j):
        token=j.get("token")
        if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):
            return None
        l=c.execute("""SELECT l.*,k.criada AS link_criado,c.nome AS congregacao FROM nc_links k JOIN nc_listas l ON l.id=k.lista
          JOIN congregacoes c ON c.id=l.cong
          JOIN usuarios u ON u.id=l.usuario AND (u.congregacao_id=l.cong OR u.tipo='master') AND u.ativo=1
          WHERE k.chave=? AND NOT EXISTS (SELECT 1 FROM congregacoes_inativas i WHERE i.congregacao_id=l.cong)""",(resumo(token),)).fetchone()
        if l and lista_manual(l) and time.time()>fim(l,True)+RETENCAO:return None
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
                if fim(lst,True)<=agora:
                    return erro("Este link venceu ou a lista foi encerrada. Peça um novo link ao dirigente.",410)
                return resp({"congregacao":lst["congregacao"],"listas":[resumo_lista(c,lst,agora,validas=candidatos(c),por_link=True)]})
            return tentar(c,lst,j,agora,True)

    @app.post("/api/nao-em-casa/minhas/<int:lid>")
    @exige()
    def nc_anotar(lid):
        j=corpo()
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            lst=escopo_lista(c,lid)
            if not lst or not saidas.autoriza_nc(c,lst,g.eu["id"]) or not lst["no_app"]:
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
        limite=min(fim(lst,por_link),casa["retirada"] or fim(lst,por_link))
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
        limite=min(fim(lst,por_link),casa["retirada"] or fim(lst,por_link))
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
            autor=lst["usuario"] if por_link else g.eu["id"]
            autoria=lst
            if not por_link and autor!=lst["usuario"]:
                u=c.execute("SELECT nome FROM usuarios WHERE id=? AND ativo=1",(autor,)).fetchone()
                if not u:return erro("Participante inválido.",403)
                autoria={**dict(lst),"usuario":autor,"nome":u["nome"]}
            visita=None if pendente else gravar(c,autoria,casa,atual,resultado,quando,autor,j if outros else None)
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
        if saidas.vinculo_nc(c,lst):saidas.salvar(c,f"saida_nc_autor:{cid}:{tentativa}",autor)
        return resp(dict(ok=True,estado=estado,quando=quando*1000,versao=agora),201)

    @app.post("/api/nao-em-casa/revisar/<int:cid>")
    @exige()
    def nc_revisar(cid):
        j=corpo()
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            if not gerencia_nc(c):return erro("Somente o responsável, seus ajudantes ou o Master podem gerenciar.",403)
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
            lst=escopo_gestao_lista(c,casa["lista"])
            if lst is None:return erro("Retorno indisponível nesta saída.",403)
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
                vid=gravar(c,autoria_pendente(c,lst,cid,anterior["tentativa"]),casa,atual,anterior["resultado"],anterior["quando"],g.eu["id"])
                if not vid:
                    c.rollback()
                    return erro("Confira a ordem das tentativas antes de publicar.",409)
                c.execute("UPDATE nc_voltas SET estado='enviado',visita=? WHERE casa=? AND tentativa=?",(vid,cid,anterior["tentativa"]))
                atual=dict(atual,origem=vid)
            tentativa=c.execute("SELECT COUNT(*) FROM nc_voltas WHERE casa=?",(cid,)).fetchone()[0]+1
            vid=gravar(c,autoria_pendente(c,lst,cid,tentativa),casa,atual,casa["resultado"],casa["quando"],g.eu["id"])
            if not vid:
                c.rollback()
                return erro("O horário não é posterior ao registro de origem. Confira antes de arquivar.",409)
            c.execute("UPDATE nc_retornos SET estado='enviado',visita=? WHERE casa=?",(vid,cid))
        return resp({"ok":True})
