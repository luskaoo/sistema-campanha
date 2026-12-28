import os,tempfile,io,time,json,hmac,hashlib
from pathlib import Path
from urllib.parse import urlparse,parse_qs
from contextlib import closing
from PIL import Image
os.environ["DB_PATH"]=str(Path(tempfile.mkdtemp(prefix="wa-fig-qa-"))/"dados.db")
import app,figurinhas as fig,whatsapp_fig as wa
root=Path(app.DB).parent/"figurinhas"
for nome,tel,tipo in (("Master WA QA","51912345678","master"),("Publicador WA QA","51923456789","publicador"),("Novo WA QA","","publicador"),("Admin WA QA","","admin")):
 app.salvar_usuario(nome,tel,"1234",tipo,1)
def entrar(nome):
 c=app.app.test_client();assert c.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200;return c
m,a,b,d=map(entrar,("Master WA QA","Publicador WA QA","Novo WA QA","Admin WA QA"))
P=wa.PREFIX
assert wa.numero_meta("(51) 9123-4567")=="5551991234567"
assert wa.numero_meta("(51) 3234-5678")=="555132345678"
assert wa.numero_meta("+55 51 99123-4567")=="5551991234567"
assert wa.numero_meta("+1 202 555 0110")=="12025550110"
assert a.get(P+"/admin").status_code==403 and d.post(P+"/admin",json={}).status_code==403
assert not a.get(P+"/perfil").json["disponivel"]
token="META_TEST_TOKEN_12345678";secret="METATEST_APP_SECRET_12345678";verify="META_VERIFY_TOKEN_12345678"
config=dict(modo="off",numero="15559562395",phone_id="12345678901",waba_id="98765432101",token=token,app_secret=secret,verify=verify,limite=30)
r=m.post(P+"/admin",json=config);assert r.status_code==200,r.json
assert not any(x in r.get_data(as_text=True) for x in (token,secret,verify))
with closing(wa.abrir(root)) as c:
 r=wa.cfg(c);assert token.encode() not in r["token"] and secret.encode() not in r["app_secret"]
assert m.post(P+"/admin",json={**config,"token":"","app_secret":"","verify":"","modo":"master"}).status_code==400
config.update(token="",app_secret="",verify="")
calls=[]; estado_numero="CONNECTED"; app_inscrito=wa.APP_META_ID; erro_envio=False; real_graph=wa.graph
def graph(c,base,path,body=None,ctype=None):
 calls.append((path,body))
 if "/phone_numbers?" in path:return dict(data=[{"id":"12345678901","display_phone_number":"+1 555-956-2395"}])
 if "fields=" in path:return dict(display_phone_number="+1 555-956-2395",verified_name="FGC Tecnologia",status=estado_numero,code_verification_status="VERIFIED")
 if path.endswith("/subscribed_apps"):return dict(data=[{"whatsapp_business_api_data":{"id":app_inscrito}}])
 if path.endswith("/media"):
  assert b"image/webp" in body;return dict(id="12345678910")
 if path.endswith("/messages"):
  assert json.loads(body)["type"]=="sticker"
  if erro_envio:raise ValueError("A Meta recusou a mensagem. Fala com o Master. (Código 131042)")
  return dict(messages=[{"id":"wamid.qa"}])
 raise AssertionError(path)
wa.graph=graph
estado_numero="DISCONNECTED"
assert m.post(P+"/admin/testar",json={}).status_code==422
estado_numero="CONNECTED";app_inscrito="00000000000"
assert m.post(P+"/admin/testar",json={}).status_code==422
assert not m.get(P+"/admin").json["testado"]
app_inscrito=wa.APP_META_ID;calls.clear()
assert m.post(P+"/admin/testar",json={}).json["nome"]=="FGC Tecnologia"
assert m.get(P+"/webhook?hub.mode=subscribe&hub.verify_token=bad&hub.challenge=123").status_code==403
assert m.get(P+"/webhook?hub.mode=subscribe&hub.verify_token="+verify+"&hub.challenge=123").data==b"123"
assert m.post(P+"/admin",json={**config,"modo":"master"}).json["modo"]=="master"
assert not a.get(P+"/perfil").json["disponivel"]
assert m.post(P+"/perfil",json=dict(telefone="51923456789",confirmar=True)).status_code==403
assert m.post(P+"/perfil",json=dict(telefone="+55 51 91234-5678",confirmar=True)).status_code==200
assert m.post(P+"/solicitar",json={"item":0,"confirmar":False}).status_code==400
r=m.post(P+"/solicitar",json={"item":0,"confirmar":True});assert r.status_code==200,r.json
pedido=r.json["pedido"];msg=parse_qs(urlparse(r.json["url"]).query)["text"][0];assert r.json["estado"]=="pendente"
assert msg.startswith("Sim, quero receber minha figurinha do Anotar!\nCódigo de confirmação: ")
codigo=wa.ler_codigo_confirmacao(msg)
assert codigo and wa.hash_codigo(codigo)==pedido
assert wa.ler_codigo_confirmacao("ANOTAR "+codigo)==codigo
assert wa.ler_codigo_confirmacao(msg.replace("\n","\r\n"))==codigo
for marcador in ("😊","�","??","�️"):
    convertido=msg.replace("Anotar!\n",f"Anotar! {marcador}\n")
    assert wa.ler_codigo_confirmacao(convertido)==codigo
assert wa.ler_codigo_confirmacao(msg.replace("Anotar!\n","Anotar! outra frase\n")) is None
assert wa.ler_codigo_confirmacao(msg.replace("Código de confirmação: ","Código de confirmação:\n"))==codigo
assert wa.ler_codigo_confirmacao("Olá!") is None
assert wa.ler_codigo_confirmacao(msg+" extra") is None
assert wa.ler_codigo_confirmacao(msg.replace("Código de confirmação:","Código:")) is None

assert a.get(P+"/pedido/"+pedido).status_code==404
def webhook(msg,origem,valid=True):
 body=json.dumps({"object":"whatsapp_business_account","entry":[{"id":"98765432101","changes":[{"value":{"metadata":{"phone_number_id":"12345678901"},"messages":[{"type":"text","from":origem,"timestamp":str(int(time.time())),"text":{"body":msg}}]}}]}]}).encode()
 sig="sha256="+hmac.new(secret.encode(),body,hashlib.sha256).hexdigest() if valid else "sha256=bad"
 return m.post(P+"/webhook",data=body,content_type="application/json",headers={"X-Hub-Signature-256":sig})
def esperar(cli,pedido):
 for _ in range(100):
  estado=cli.get(P+"/pedido/"+pedido).json["estado"]
  if estado!="enviando":return estado
  time.sleep(.05)
 raise AssertionError("pedido não concluiu")
assert webhook(msg,"5551912345678",False).status_code==403
assert webhook("Olá!","5551912345678").status_code==200 and m.get(P+"/pedido/"+pedido).json["estado"]=="pendente"
assert webhook(msg,"5551923456789").status_code==200 and m.get(P+"/pedido/"+pedido).json["estado"]=="pendente"
assert len(calls)==3
assert webhook(msg.replace("Anotar!\n","Anotar! �\n"),"5551912345678").status_code==200
assert esperar(m,pedido)=="aceito"
assert json.loads(calls[-1][1])["to"]=="5551912345678"
assert webhook(msg,"5551912345678").status_code==200 and len(calls)==5
r=m.post(P+"/solicitar",json={"item":0,"confirmar":True});assert r.json["estado"]=="enviando" and esperar(m,r.json["pedido"])=="aceito"
assert m.post(P+"/perfil",json=dict(telefone="51923456789",confirmar=True)).status_code==403
assert m.post(fig.BASE+"/admin",json=dict(ativo=True,acesso="todos",modelo="gpt-image-2.6-flare",qualidade="low",prompt=fig.PROMPT,limite_usuario=10,limite_total=100,api_key="sk-TESTE-nao-real-1234567890123456",remover_chave=False)).status_code==200
assert m.post(P+"/admin",json={**config,"modo":"todos"}).json["modo"]=="todos"
assert a.get(P+"/perfil").json["sugerido"]=="5551923456789"
assert a.post(P+"/perfil",json={"telefone":"51912345678","confirmar":True}).status_code==403
assert a.post(P+"/perfil",json={"telefone":"51923456789","confirmar":True}).status_code==200
assert a.post(P+"/solicitar",json={"item":0,"confirmar":True}).status_code==403
with closing(app.db()) as c:
 ids={str(row[0]).casefold():row[1] for row in c.execute("SELECT nome,id FROM usuarios").fetchall()}
with closing(fig.conectar(root)) as c,c:
 i=c.execute("INSERT INTO itens(usuario,congregacao,nome,local,tipo,chave,criado,dia,salvo,executando,estado) VALUES(?,?,?,?,?,?,?,?,?,?,?)",(ids["publicador wa qa"],1,"Publicador WA QA","sem","animada","teste-123456789",time.time(),fig.dia(),1,0,"pronto")).lastrowid
 fig.gravar_privado(fig.arquivo(root,i,"webp"),wa.amostra())
assert b.post(P+"/perfil",json={"telefone":"51923456789","confirmar":True}).status_code==403
assert b.post(P+"/perfil",json={"telefone":"51934567890","confirmar":True}).status_code==200
assert b.post(P+"/solicitar",json={"item":i,"confirmar":True}).status_code==404
r=a.post(P+"/solicitar",json={"item":i,"confirmar":True});assert r.status_code==200,r.json
msg=parse_qs(urlparse(r.json["url"]).query)["text"][0]
assert webhook(msg,"5551923456789").status_code==200
assert esperar(a,r.json["pedido"])=="aceito"
assert json.loads(calls[-1][1])["to"]=="5551923456789"
# A figurinha compartilhada só vai ao telefone próprio do destinatário; a revogação cancela pendentes.
comp=f"{fig.BASE}/{i}/compartilhar"
def dar_acesso(usuarios):
    r=a.get(comp);assert r.status_code==200,r.json
    return a.post(comp,json={"modo":"usuarios","usuarios":usuarios,"revisao":r.json["revisao"],"confirmar":True,"consentimento":True})
assert dar_acesso([ids["novo wa qa"]]).status_code==200
r=b.post(P+"/solicitar",json={"item":i,"confirmar":True});assert r.status_code==200 and r.json["estado"]=="pendente",r.json
token_pedido=r.json["pedido"];msg2=parse_qs(urlparse(r.json["url"]).query)["text"][0]
assert dar_acesso([]).status_code==200
antes=len(calls)
assert webhook(msg2,"5551934567890").status_code==200 and b.get(P+"/pedido/"+token_pedido).json["estado"]=="cancelado"
assert len(calls)==antes and b.post(P+"/solicitar",json={"item":i,"confirmar":True}).status_code==404
assert dar_acesso([ids["novo wa qa"]]).status_code==200
r=b.post(P+"/solicitar",json={"item":i,"confirmar":True});assert r.status_code==200 and r.json["estado"]=="pendente",r.json
msg2=parse_qs(urlparse(r.json["url"]).query)["text"][0]
assert webhook(msg2,"5551934567890").status_code==200
assert esperar(b,r.json["pedido"])=="aceito"
assert json.loads(calls[-1][1])["to"]=="5551934567890"
assert dar_acesso([]).status_code==200
assert b.post(P+"/solicitar",json={"item":i,"confirmar":True}).status_code==404
# Erro do envio fica visível somente para quem fez o pedido e não revela resposta bruta.
erro_envio=True
r=a.post(P+"/solicitar",json={"item":i,"confirmar":True})
assert esperar(a,r.json["pedido"])=="falhou"
assert a.get(P+"/pedido/"+r.json["pedido"]).json["erro"].endswith("(Código 131042)")
assert b.get(P+"/pedido/"+r.json["pedido"]).status_code==404
class OpenerRecusado:
 def open(self,req,timeout):
  raise wa.urllib.error.HTTPError(req.full_url,400,"falhou",{},io.BytesIO(json.dumps({"error":{"code":131042,"error_subcode":4,"message":"dado-pessoal-ficticio"}}).encode()))
original=wa.urllib.request.build_opener
wa.urllib.request.build_opener=lambda *args:OpenerRecusado()
try:
 with closing(wa.abrir(root)) as c:
  try:real_graph(wa.cfg(c),root,"12345678901/messages",b"{}")
  except ValueError as e:assert "131042" in str(e) and "dado-pessoal" not in str(e)
  else:raise AssertionError("erro não tratado")
finally:wa.urllib.request.build_opener=original
print("WHATSAPP_MASTER_PRIVACIDADE_NUMERO_PROPRIO_WEBHOOK_JANELA_OK (mock)")
