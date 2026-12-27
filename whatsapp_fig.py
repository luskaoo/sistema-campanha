"""WhatsApp Cloud API: figurinha privada, solicitada pelo titular, sem templates."""
import hashlib,hmac,io,json,logging,re,secrets,sqlite3,threading,time,urllib.request,urllib.parse,urllib.error
from contextlib import closing
from pathlib import Path
from flask import g,request,Response
from PIL import Image,ImageDraw
from cryptography.fernet import InvalidToken
from figurinhas import conectar,cifra,config,json_priv,erro,arquivo,validar_transparencia_webp,BASE

PREFIX=BASE+"/whatsapp"
VERSAO="v27.0"
APP_META_ID="1882709999821459"
JANELA=23*3600
EXPIRA=15*60
ENVIOS=threading.BoundedSemaphore(4)
class SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def numero_meta(valor):
    """BR: DDD + assinante. Prefixo 55 somente quando não presente; 9 só para celular."""
    if not isinstance(valor,str) or not re.fullmatch(r"\s*\+?[0-9 ()-]{8,30}\s*",valor):raise ValueError("Confere o número do WhatsApp.")
    n=re.sub(r"\D","",valor);internacional=valor.strip().startswith("+")
    if internacional and not n.startswith("55"):
        if not 8<=len(n)<=15 or n.startswith("0"):raise ValueError("Confere o número internacional.")
        return n
    if len(n) in (12,13) and n.startswith("55"):n=n[2:]
    elif internacional:raise ValueError("Confere o número brasileiro.")
    if len(n)==10 and n[2] in "6789":n=n[:2]+"9"+n[2:]
    if len(n)==10 and n[2] not in "2345" or len(n)==11 and n[2]!="9" or len(n) not in (10,11) or n[0]=="0":raise ValueError("Confere o DDD e o número brasileiro.")
    return "55"+n

def hash_codigo(s):return hashlib.sha256(s.encode()).hexdigest()
MENSAGEM_ANOTAR="Sim, quero receber minha figurinha do Anotar!"
def mensagem_confirmacao(codigo):
    return MENSAGEM_ANOTAR+"\nCódigo de confirmação: "+codigo

def ler_codigo_confirmacao(texto):
    if not isinstance(texto,str):return None
    texto=texto.strip().replace("\r\n","\n")
    # Alguns aparelhos substituem o emoji antigo por U+FFFD ou interrogações.
    # Não depender de caracteres decorativos. Código exato, prazo, remetente e
    # assinatura do webhook continuam obrigatórios (inclusive no formato antigo).
    match=re.fullmatch(re.escape(MENSAGEM_ANOTAR)+r"[ \t]*(?:[😊\ufffd?\ufe0f\u200d\u200b]{1,8}[ \t]*)?\s+Código de confirmação:[ \t\n]+([A-Za-z0-9_-]{32})",texto)
    if not match:match=re.fullmatch(r"ANOTAR ([A-Za-z0-9_-]{32})",texto)
    return match[1] if match else None

def abrir(base):
    c=conectar(base)
    c.execute("""CREATE TABLE IF NOT EXISTS wa_config(id INTEGER PRIMARY KEY CHECK(id=1),modo TEXT NOT NULL,numero TEXT NOT NULL,phone_id TEXT NOT NULL,waba_id TEXT NOT NULL,token BLOB,app_secret BLOB,verify BLOB,testado INTEGER NOT NULL DEFAULT 0,webhook INTEGER NOT NULL DEFAULT 0,limite INTEGER NOT NULL DEFAULT 300,rev TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS wa_perfil(uid INTEGER PRIMARY KEY,telefone BLOB NOT NULL,confirmado REAL NOT NULL DEFAULT 0,meta_to BLOB)""")
    if "meta_to" not in {x[1] for x in c.execute("PRAGMA table_info(wa_perfil)")}:c.execute("ALTER TABLE wa_perfil ADD COLUMN meta_to BLOB")
    c.execute("""CREATE TABLE IF NOT EXISTS wa_pedido(codigo TEXT PRIMARY KEY,uid INTEGER NOT NULL,item INTEGER NOT NULL,cong INTEGER NOT NULL,telefone BLOB NOT NULL,criado REAL NOT NULL,rev TEXT NOT NULL,estado TEXT NOT NULL)""")
    if "erro" not in {x[1] for x in c.execute("PRAGMA table_info(wa_pedido)")}:
        try:c.execute("ALTER TABLE wa_pedido ADD COLUMN erro TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError:
            if "erro" not in {x[1] for x in c.execute("PRAGMA table_info(wa_pedido)")}:raise
    c.execute("CREATE INDEX IF NOT EXISTS wa_pedido_data ON wa_pedido(criado,uid)")
    c.commit();return c
def cfg(c):
    r=c.execute("SELECT * FROM wa_config WHERE id=1").fetchone()
    return dict(r) if r else dict(modo="off",numero="15559562395",phone_id="",waba_id="",token=None,app_secret=None,verify=None,testado=0,webhook=0,limite=300,rev="")
def dec(base,blob):
    if not blob:return ""
    try:return cifra(base).decrypt(blob).decode()
    except (OSError,ValueError,InvalidToken):return ""
def publico(base,r):
    return dict(modo=r["modo"],numero=r["numero"],phone_id=r["phone_id"],waba_id=r["waba_id"],limite=r["limite"],
                token_configurado=bool(dec(base,r["token"])),segredo_configurado=bool(dec(base,r["app_secret"])),verificacao_configurada=bool(dec(base,r["verify"])),
                testado=bool(r["testado"]),webhook=bool(r["webhook"]))
def pronto(base,r,tipo):
    return bool(r["testado"] and r["webhook"] and r["phone_id"] and r["waba_id"] and all(dec(base,r[k]) for k in ("token","app_secret","verify")) and (r["modo"]=="todos" or r["modo"]=="master" and tipo=="master"))
def graph(c,base,endpoint,body=None,ctype=None):
    token=dec(base,c["token"])
    if not token:raise ValueError("Token da Meta indisponível.")
    headers={"Authorization":"Bearer "+token,"Accept":"application/json"}
    if body is not None:headers["Content-Type"]=ctype or "application/json"
    req=urllib.request.Request("https://graph.facebook.com/"+VERSAO+"/"+endpoint,data=body,headers=headers,method="POST" if body is not None else "GET")
    try:
        with urllib.request.build_opener(SemRedirecionar()).open(req,timeout=12) as r:
            j=json.loads(r.read(65536))
        if not isinstance(j,dict) or "error" in j:raise ValueError()
        return j
    except urllib.error.HTTPError as e:
        etapa="arquivo" if endpoint.endswith("/media") else "mensagem" if endpoint.endswith("/messages") else "conexao"
        try:
            detalhe=json.loads(e.read(16384)).get("error",{})
            codigo=detalhe.get("code");subcodigo=detalhe.get("error_subcode")
        except (ValueError,TypeError,AttributeError,OSError):codigo=subcodigo=None
        if type(codigo) is not int:codigo=None
        if type(subcodigo) is not int:subcodigo=None
        logging.getLogger(__name__).warning("WhatsApp oficial: etapa=%s HTTP=%s code=%s subcode=%s",etapa,e.code,codigo,subcodigo)
        if etapa in ("arquivo","mensagem"):
            raise ValueError("A Meta recusou "+("o arquivo" if etapa=="arquivo" else "a mensagem")+". Fala com o Master."+(" (Código "+str(codigo)+")" if codigo is not None else "")) from None
        raise ValueError("A Meta não confirmou a operação. Confere a conta e as permissões.") from None
    except Exception:raise ValueError("A Meta não confirmou a operação. Confere a conta e as permissões.") from None
def teste_meta(base,r):
    if not re.fullmatch(r"\d{5,25}",r["phone_id"]):raise ValueError("Preenche o ID do número.")
    if not re.fullmatch(r"\d{5,25}",r["waba_id"]):raise ValueError("Preenche o ID da conta WhatsApp Business.")
    lista=graph(r,base,r["waba_id"]+"/phone_numbers?fields=id,display_phone_number")
    if not any(str(x.get("id",""))==r["phone_id"] for x in lista.get("data",[]) if isinstance(x,dict)):raise ValueError("O número não está vinculado à conta WABA informada.")
    j=graph(r,base,r["phone_id"]+"?fields=display_phone_number,verified_name,status,code_verification_status")
    if re.sub(r"\D","",j.get("display_phone_number",""))!=r["numero"]:raise ValueError("O ID não corresponde ao número informado.")
    if str(j.get("verified_name","")).strip().casefold()!="fgc tecnologia":raise ValueError("O nome de exibição ainda não corresponde a FGC Tecnologia.")
    if j.get("status")!="CONNECTED" or j.get("code_verification_status")!="VERIFIED":raise ValueError("O número ainda não está conectado e verificado na Meta.")
    inscritos=graph(r,base,r["waba_id"]+"/subscribed_apps")
    if not any(isinstance(x,dict) and isinstance(x.get("whatsapp_business_api_data"),dict) and str(x["whatsapp_business_api_data"].get("id",""))==APP_META_ID for x in inscritos.get("data",[])):raise ValueError("O aplicativo Anotar ainda não está inscrito nesta conta WABA.")
    return j["verified_name"]
def amostra():
    quadros=[]
    for dx in (0,35,70,35):
        im=Image.new("RGBA",(512,512));d=ImageDraw.Draw(im);d.ellipse((135+dx,120,325+dx,310),fill="#ff8000");d.ellipse((180+dx,170,200+dx,190),fill="#222222");d.ellipse((260+dx,170,280+dx,190),fill="#222222");d.arc((185+dx,190,275+dx,265),10,170,fill="#222222",width=8);quadros.append(im)
    b=io.BytesIO();quadros[0].save(b,"WEBP",save_all=True,append_images=quadros[1:],duration=300,loop=0,quality=85)
    return b.getvalue()
def enviar_meta(base,r,dados,telefone):
    if not 0<len(dados)<=500*1024:raise ValueError("Arquivo fora do limite da Meta.")
    limite="----anotar-"+secrets.token_hex(12)
    body=(f"--{limite}\r\nContent-Disposition: form-data; name=\"messaging_product\"\r\n\r\nwhatsapp\r\n--{limite}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"figurinha.webp\"\r\nContent-Type: image/webp\r\n\r\n".encode()+dados+f"\r\n--{limite}--\r\n".encode())
    media=graph(r,base,r["phone_id"]+"/media",body,"multipart/form-data; boundary="+limite).get("id")
    if not isinstance(media,str) or not re.fullmatch(r"\d{3,40}",media):raise ValueError("A Meta não retornou o arquivo.")
    j=graph(r,base,r["phone_id"]+"/messages",json.dumps(dict(messaging_product="whatsapp",recipient_type="individual",to=telefone,type="sticker",sticker={"id":media})).encode())
    if not j.get("messages"):raise ValueError("A Meta não aceitou o envio.")
def registrar(app,exige,db_path):
    def base():return Path(db_path()).resolve().parent/"figurinhas"
    def usuario(uid):
        with closing(sqlite3.connect(db_path())) as c:
            c.row_factory=sqlite3.Row
            r=c.execute("SELECT id,tipo,telefone,ativo,congregacao_id FROM usuarios WHERE id=?",(uid,)).fetchone()
            return dict(r) if r and r["ativo"] else None
    def telefone_cadastro(u):
        if not u["telefone"]:return ""
        try:return numero_meta(u["telefone"])
        except ValueError:return None
    def autoriza_tel(u,p,tel):
        atual=telefone_cadastro(u)
        return atual is not None and (not atual or atual==tel) and p and dec(base(),p["telefone"])==tel
    def permitido(c,r,u):
        f=config(c)
        return pronto(base(),r,u["tipo"]) and (u["tipo"]=="master" or f["ativo"] and f["acesso"]=="todos")
    def midia(c,p):
        if not p["item"]:return amostra()
        row=c.execute("SELECT * FROM itens WHERE id=? AND usuario=? AND salvo=1 AND estado='pronto' AND removido IS NULL",(p["item"],p["uid"])).fetchone()
        if not row:raise ValueError("Figurinha indisponível.")
        dados=arquivo(base(),p["item"],"webp").read_bytes()
        if len(dados)>(500 if row["tipo"]=="animada" else 100)*1024 or not validar_transparencia_webp(dados,row["tipo"]=="animada"):raise ValueError("Figurinha inválida.")
        return dados
    def executar(codigo):
        if not ENVIOS.acquire(timeout=30):
            with closing(abrir(base())) as c,c:c.execute("UPDATE wa_pedido SET estado='falhou',erro=? WHERE codigo=? AND estado='enviando'",("Há muitos envios em andamento. Tenta novamente em instantes.",codigo))
            return
        mensagem_erro=''
        try:
            with closing(abrir(base())) as c:
                p=c.execute("SELECT * FROM wa_pedido WHERE codigo=? AND estado='enviando'",(codigo,)).fetchone()
                if not p:return
                r=cfg(c);u=usuario(p["uid"])
                if not u or r["rev"]!=p["rev"] or not permitido(c,r,u) or (u["tipo"]!="master" and u["congregacao_id"]!=p["cong"]) or (not p["item"] and u["tipo"]!="master"):raise ValueError()
                tel=dec(base(),p["telefone"]);perfil=c.execute("SELECT * FROM wa_perfil WHERE uid=?",(p["uid"],)).fetchone()
                if not autoriza_tel(u,perfil,tel) or not (0<=time.time()-perfil["confirmado"]<JANELA):raise ValueError()
                destino=dec(base(),perfil["meta_to"]) or tel
                if numero_meta("+"+destino)!=tel:raise ValueError()
                dados=midia(c,p)
            enviar_meta(base(),r,dados,destino)
            estado="aceito"
        except Exception as e:
            estado="falhou"
            msg=str(e)
            if isinstance(e,ValueError) and re.fullmatch(r"A Meta recusou (o arquivo|a mensagem)\. Fala com o Master\.( \(Código [0-9]+\))?",msg):
                mensagem_erro=msg
            else:
                mensagem_erro="Não foi possível enviar. Fala com o Master."
                logging.getLogger(__name__).warning("WhatsApp oficial: pedido falhou na validação ou operação, sem código Meta")

        finally:ENVIOS.release()
        with closing(abrir(base())) as c,c:c.execute("UPDATE wa_pedido SET estado=?,erro=? WHERE codigo=? AND estado='enviando'",(estado,mensagem_erro,codigo))
    @app.route(PREFIX+"/admin",methods=["GET","POST"])
    @exige("master")
    def wa_admin():
        with closing(abrir(base())) as c,c:
            r=cfg(c)
            if request.method=="POST":
                j=request.get_json(silent=True)
                if not isinstance(j,dict):return erro("Confere as configurações.")
                modo=j.get("modo");num=re.sub(r"\D","",str(j.get("numero","")));pid=str(j.get("phone_id",""));waba=str(j.get("waba_id",""));lim=j.get("limite")
                if modo not in ("off","master","todos") or not 8<=len(num)<=15 or not re.fullmatch(r"\d{0,25}",pid) or not re.fullmatch(r"\d{0,25}",waba) or type(lim)!=int or not 1<=lim<=1500:return erro("Confere número, IDs e limite diário.")
                c.execute("BEGIN IMMEDIATE");r=cfg(c);mudou=(num,pid,waba)!=(r["numero"],r["phone_id"],r["waba_id"])
                blobs={}
                for k in ("token","app_secret","verify"):
                    v=j.get(k,"")
                    if not isinstance(v,str) or len(v)>2000 or v and not re.fullmatch(r"[A-Za-z0-9_.|:-]{12,2000}",v):return erro("Confere os campos secretos.")
                    if v:
                        blobs[k]=cifra(base(),True).encrypt(v.encode());mudou=True
                    else:blobs[k]=r[k]
                testado,webhook=(0,0) if mudou else (r["testado"],r["webhook"])
                if mudou:modo="off"
                if modo!="off" and not (testado and webhook and pid and waba):return erro("Testa a conexão e confirma o webhook antes de liberar.")
                if modo=="todos" and r["modo"]!="todos" and not c.execute("SELECT 1 FROM wa_pedido WHERE item=0 AND rev=? AND estado='aceito' LIMIT 1",(r["rev"],)).fetchone():return erro("Conclui primeiro um teste de figurinha no modo Master.")
                rev=secrets.token_hex(16) if mudou or modo!=r["modo"] else r["rev"]
                c.execute("""INSERT INTO wa_config VALUES(1,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET modo=excluded.modo,numero=excluded.numero,phone_id=excluded.phone_id,waba_id=excluded.waba_id,token=excluded.token,app_secret=excluded.app_secret,verify=excluded.verify,testado=excluded.testado,webhook=excluded.webhook,limite=excluded.limite,rev=excluded.rev""",(modo,num,pid,waba,blobs["token"],blobs["app_secret"],blobs["verify"],testado,webhook,lim,rev))
                r=cfg(c)
            d=publico(base(),r);d["pedidos_hoje"]=c.execute("SELECT count(*) FROM wa_pedido WHERE criado>?",(time.time()-86400,)).fetchone()[0]
            return json_priv(d)
    @app.post(PREFIX+"/admin/testar")
    @exige("master")
    def wa_teste():
        with closing(abrir(base())) as c:r=cfg(c)
        try:nome=teste_meta(base(),r)
        except ValueError as e:return erro(str(e),422)
        with closing(abrir(base())) as c,c:c.execute("UPDATE wa_config SET testado=1 WHERE id=1 AND rev=?",(r["rev"],))
        return json_priv(dict(ok=True,nome=nome))
    @app.route(PREFIX+"/perfil",methods=["GET","POST"])
    @exige()
    def wa_perfil():
        uid=g.eu["id"];u=usuario(uid)
        if not u:return erro("Conta indisponível.",403)
        with closing(abrir(base())) as c,c:
            r=cfg(c);disponivel=permitido(c,r,u)
            if request.method=="POST":
                if not disponivel:return erro("Envio oficial ainda não liberado.",403)
                j=request.get_json(silent=True)
                if not isinstance(j,dict) or j.get("confirmar") is not True:return erro("Confirma que o WhatsApp é teu.")
                try:tel=numero_meta(j.get("telefone"))
                except ValueError as e:return erro(str(e))
                p=c.execute("SELECT * FROM wa_perfil WHERE uid=?",(uid,)).fetchone()
                atual=telefone_cadastro(u)
                if atual is None or (atual and atual!=tel):return erro("Usa o telefone do teu cadastro. Solicita uma correção ao Master.",403)
                if p and dec(base(),p["telefone"])!=tel and p["confirmado"] and not atual:return erro("O telefone já foi confirmado. Solicita uma correção ao Master.",403)
                with closing(sqlite3.connect(db_path())) as conta_db:
                    for (v,) in conta_db.execute("SELECT telefone FROM usuarios WHERE id<>? AND ativo=1 AND telefone<>''",(uid,)):
                        try:outro=numero_meta(v)
                        except ValueError:continue
                        if outro==tel and not atual:return erro("Este telefone já pertence a outro cadastro.",403)
                if any(dec(base(),q[0])==tel for q in c.execute("SELECT telefone FROM wa_perfil WHERE uid<>? AND confirmado>0",(uid,))):return erro("Este telefone já está confirmado por outra conta.",403)
                if not p or dec(base(),p["telefone"])!=tel:
                    c.execute("INSERT INTO wa_perfil(uid,telefone,confirmado) VALUES(?,?,0) ON CONFLICT(uid) DO UPDATE SET telefone=excluded.telefone,confirmado=0,meta_to=NULL",(uid,cifra(base(),True).encrypt(tel.encode())))
                    c.execute("UPDATE wa_pedido SET estado='cancelado' WHERE uid=? AND estado='pendente'",(uid,))
            p=c.execute("SELECT * FROM wa_perfil WHERE uid=?",(uid,)).fetchone()
            try:sugerido=numero_meta(u["telefone"]) if u["telefone"] else ""
            except ValueError:sugerido=""
            tel=dec(base(),p["telefone"]) if p else ""
            if sugerido and tel!=sugerido:tel=""
            return json_priv(dict(disponivel=disponivel,telefone=tel,sugerido=sugerido,bloqueado=bool(sugerido or p and p["confirmado"]),janela=bool(p and 0<=time.time()-p["confirmado"]<JANELA)))
    @app.post(PREFIX+"/solicitar")
    @exige()
    def wa_solicitar():
        uid=g.eu["id"];u=usuario(uid);j=request.get_json(silent=True)
        if not u or not isinstance(j,dict) or j.get("confirmar") is not True or type(j.get("item")) is not int or j["item"]<0:return erro("Solicitação inválida.")
        item=j["item"]
        with closing(abrir(base())) as c,c:
            c.execute("BEGIN IMMEDIATE");r=cfg(c)
            if not permitido(c,r,u) or (item==0 and u["tipo"]!="master"):return erro("Envio oficial ainda não liberado.",403)
            if item and not c.execute("SELECT 1 FROM itens WHERE id=? AND usuario=? AND salvo=1 AND estado='pronto' AND removido IS NULL",(item,uid)).fetchone():return erro("Figurinha não encontrada.",404)
            perfil=c.execute("SELECT * FROM wa_perfil WHERE uid=?",(uid,)).fetchone()
            if not perfil or not autoriza_tel(u,perfil,dec(base(),perfil["telefone"])):return erro("Confirma o telefone do teu próprio cadastro antes.",400)
            agora=time.time()
            if c.execute("SELECT count(*) FROM wa_pedido WHERE criado>?",(agora-86400,)).fetchone()[0]>=r["limite"] or c.execute("SELECT count(*) FROM wa_pedido WHERE uid=? AND criado>?",(uid,agora-3600)).fetchone()[0]>=15:return erro("Limite de envios atingido. Tenta mais tarde.",429)
            codigo=secrets.token_urlsafe(24);h=hash_codigo(codigo);direto=0<=agora-perfil["confirmado"]<JANELA
            c.execute("DELETE FROM wa_pedido WHERE criado<?",(agora-7*86400,))
            c.execute("INSERT INTO wa_pedido(codigo,uid,item,cong,telefone,criado,rev,estado) VALUES(?,?,?,?,?,?,?,?)",(h,uid,item,g.cong,perfil["telefone"],agora,r["rev"],"enviando" if direto else "pendente"))
        if direto:
            threading.Thread(target=executar,args=(h,),daemon=True).start()
            return json_priv(dict(estado="enviando",pedido=h))
        url="https://wa.me/"+r["numero"]+"?text="+urllib.parse.quote(mensagem_confirmacao(codigo))
        return json_priv(dict(estado="pendente",url=url,pedido=h))
    @app.get(PREFIX+"/pedido/<string:h>")
    @exige()
    def wa_status(h):
        with closing(abrir(base())) as c:
            p=c.execute("SELECT estado,criado,erro FROM wa_pedido WHERE codigo=? AND uid=?",(h,g.eu["id"])).fetchone()
            if not p:return erro("Solicitação indisponível.",404)
            estado="expirado" if p["estado"]=="pendente" and time.time()-p["criado"]>EXPIRA else "falhou" if p["estado"]=="enviando" and time.time()-p["criado"]>EXPIRA+60 else p["estado"]
            return json_priv(dict(estado=estado,erro=p["erro"] if estado=="falhou" else ""))
    @app.route(PREFIX+"/webhook",methods=["GET","POST"])
    def wa_webhook():
        pasta=base()
        with closing(abrir(pasta)) as c:r=cfg(c)
        if request.method=="GET":
            token=dec(pasta,r["verify"]);challenge=request.args.get("hub.challenge","")
            if not token or not hmac.compare_digest(token,request.args.get("hub.verify_token","")) or request.args.get("hub.mode")!="subscribe" or not re.fullmatch(r"\d{1,50}",challenge):return Response(status=403)
            with closing(abrir(pasta)) as c,c:c.execute("UPDATE wa_config SET webhook=1 WHERE id=1 AND rev=?",(r["rev"],))
            return Response(challenge,mimetype="text/plain")
        corpo=request.get_data(cache=True);secret=dec(pasta,r["app_secret"])
        assinatura="sha256="+hmac.new(secret.encode(),corpo,hashlib.sha256).hexdigest()
        if not secret or not hmac.compare_digest(assinatura,request.headers.get("X-Hub-Signature-256","")):return Response(status=403)
        j=request.get_json(silent=True)
        if not isinstance(j,dict) or j.get("object")!="whatsapp_business_account":return Response(status=200)
        for e in j.get("entry",[]):
            if not isinstance(e,dict) or (r["waba_id"] and str(e.get("id"))!=r["waba_id"]):continue
            for change in e.get("changes",[]):
                v=change.get("value",{}) if isinstance(change,dict) else {}
                if not isinstance(v,dict) or str(v.get("metadata",{}).get("phone_number_id"))!=r["phone_id"]:continue
                for m in v.get("messages",[]):
                    if not isinstance(m,dict) or m.get("type")!="text":continue
                    codigo=ler_codigo_confirmacao(m.get("text",{}).get("body",""))
                    if not codigo:continue
                    raw=str(m.get("from",""))
                    if not re.fullmatch(r"\d{8,15}",raw):continue
                    try:tel=numero_meta("+"+raw);ts=int(m.get("timestamp",0))
                    except (TypeError,ValueError):continue
                    if not 0<=time.time()-ts<EXPIRA:continue
                    h=hash_codigo(codigo)
                    with closing(abrir(pasta)) as c,c:
                        c.execute("BEGIN IMMEDIATE");rr=cfg(c);p=c.execute("SELECT * FROM wa_pedido WHERE codigo=? AND estado='pendente' AND criado>?",(h,time.time()-EXPIRA)).fetchone()
                        if not p or p["rev"]!=rr["rev"] or dec(pasta,p["telefone"])!=tel:continue
                        u=usuario(p["uid"]);perfil=c.execute("SELECT * FROM wa_perfil WHERE uid=?",(p["uid"],)).fetchone()
                        if not u or not autoriza_tel(u,perfil,tel) or not permitido(c,rr,u):continue
                        if any(dec(pasta,q[0])==tel for q in c.execute("SELECT telefone FROM wa_perfil WHERE uid<>? AND confirmado>0",(p["uid"],))):continue
                        c.execute("UPDATE wa_perfil SET confirmado=?,meta_to=? WHERE uid=?",(ts,cifra(pasta,True).encrypt(raw.encode()),p["uid"]))
                        c.execute("UPDATE wa_pedido SET estado='enviando' WHERE codigo=?",(h,))
                    threading.Thread(target=executar,args=(h,),daemon=True).start()
        return Response(status=200)
