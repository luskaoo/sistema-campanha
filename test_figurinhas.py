import io,os,tempfile,time,json,sqlite3
from pathlib import Path
from PIL import Image,ImageDraw
os.environ["DB_PATH"]=str(Path(tempfile.mkdtemp(prefix="figurinhas-qa-"))/"dados.db")
import app,figurinhas as fig
from contextlib import closing
app.salvar_usuario("Master Fig QA","","1234","master",1)
app.salvar_usuario("Admin Fig QA","","1234","admin",1)
app.salvar_usuario("Publicador A QA","","1234","publicador",1)
app.salvar_usuario("Publicador B QA","","1234","publicador",1)
with closing(app.db()) as c,c:
 beta=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES('Beta Fig','beta fig',0)").lastrowid
app.salvar_usuario("Publicador C QA","","1234","publicador",beta)
def entrar(nome):
 c=app.app.test_client();assert c.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200
 return c
m,a,b,c,d=map(entrar,("Master Fig QA","Publicador A QA","Publicador B QA","Publicador C QA","Admin Fig QA"))
BASE="/api/figurinhas"
assert not m.get(BASE+"/config").json["ativo"]
assert a.get(BASE+"/admin").status_code==403
assert d.get(BASE+"/admin").status_code==403
mobile={"User-Agent":"iPhone Mobile","Sec-CH-UA-Mobile":"?1"}
assert m.get(BASE+"/admin",headers=mobile).status_code==200
assert a.get(BASE+"/admin",headers=mobile).status_code==403
assert d.post(BASE+"/admin",headers=mobile,json={}).status_code==403
cfg=m.get(BASE+"/admin").json
assert not cfg["chave_configurada"] and "chave" not in cfg
key="sk-proj-TESTE-NAO-E-CHAVE-REAL-123456789"
args=dict(ativo=False,acesso="todos",modelo="gpt-image-2.6-flare",qualidade="medium",prompt=fig.PROMPT,limite_usuario=1,limite_total=2,api_key=key,remover_chave=False)
r=m.post(BASE+"/admin",json=args,headers=mobile);assert r.status_code==200,r.json
assert r.json["chave_configurada"] and "chave" not in r.json and key not in r.get_data(as_text=True)
assert a.get(BASE+"/config").status_code==403
assert not a.get(BASE+"/visibilidade").json["visivel"]
assert a.get(BASE).status_code==403
# Master pode configurar mais de dez gerações sem alterar o limite geral.
r=m.post(BASE+"/admin",json={**args,"api_key":"","limite_usuario":250});assert r.status_code==200 and r.json["limite_usuario"]==250 and r.json["limite_total"]==2
for valor in (-1,True,1.5,2**53):
 assert m.post(BASE+"/admin",json={**args,"api_key":"","limite_usuario":valor}).status_code==400
assert a.post(BASE+"/admin",json={**args,"api_key":"","limite_usuario":100}).status_code==403
assert m.post(BASE+"/admin",json={**args,"api_key":""}).status_code==200
root=Path(app.DB).parent/"figurinhas"
with sqlite3.connect(root/"galeria.sqlite3") as con:
 encrypted=con.execute("SELECT chave FROM config").fetchone()[0]
 assert key.encode() not in encrypted and encrypted!=key.encode()
assert (root/"chave-criptografia").is_file()
# Configuração legada exata usa o novo padrão na leitura, sem mutação da base;
# configurações personalizadas do Master não recebem substituição.
antigo=fig.PROMPT.replace("Vista somente a pilcha gaúcha do Rio Grande do Sul, Brasil: peão de bombacha comprida e prenda de vestido tradicional inteiriço e comprido, conforme a regra obrigatória de figurino e a paleta da geração. Varie expressões, poses e cores discretas, sem alterar a modelagem regional; não repita um molde.",
                            "Vista pilcha gaúcha ou vestido de prenda colorido, com bombacha, lenço, botas, colete, chapéu ou laços e detalhes criativos quando apropriado. Varie as expressões, poses e detalhes da roupa em cada geração; não repita um molde.")
assert fig.hashlib.sha256(antigo.encode()).hexdigest()==fig.PROMPT_PADRAO_ANTERIOR_HASH
with sqlite3.connect(root/"galeria.sqlite3") as con:
 con.execute("UPDATE config SET prompt=? WHERE id=1",(antigo,))
assert m.get(BASE+"/admin").json["prompt"]==fig.PROMPT
with sqlite3.connect(root/"galeria.sqlite3") as con:
 assert con.execute("SELECT prompt FROM config WHERE id=1").fetchone()[0]==antigo
 personalizado="Acabamento artístico suave, roupa da Baviera"
 con.execute("UPDATE config SET prompt=? WHERE id=1",(personalizado,))
assert m.get(BASE+"/admin").json["prompt"]==personalizado
assert m.post(BASE+"/admin",json={**args,"api_key":""}).status_code==200
# Conexão testada por mock, sem gerar foto paga nem acessar OpenAI.
tests=[]
fig.testar_openai=lambda k,model:(tests.append((k,model)) or (True,"Conexão OK"))
assert a.post(BASE+"/admin/testar",json={}).status_code==403
assert m.post(BASE+"/admin/testar",json={},headers=mobile).json["ok"]
assert tests==[(key,args["modelo"])]
args.update(ativo=True,api_key="")
assert m.post(BASE+"/admin",json=args).status_code==200
assert a.get(BASE+"/config").json["ativo"]
assert a.get(BASE+"/visibilidade").json["visivel"]
assert m.post(BASE+"/admin",json={**args,"acesso":"master"}).status_code==200
assert m.get(BASE+"/visibilidade").json["visivel"] and not a.get(BASE+"/visibilidade").json["visivel"]
assert a.get(BASE+"/config").status_code==403 and a.get(BASE).status_code==403
assert m.post(BASE+"/admin",json=args).status_code==200
# Resultado fictício e foto sintética. A entrada não é gravada na galeria.
out=io.BytesIO();im=Image.new("RGBA",(1024,1024),(0,0,0,0));dr=ImageDraw.Draw(im);dr.ellipse((180,150,850,890),fill="#FF9900");im.save(out,"PNG")
entrada=io.BytesIO();Image.new("RGB",(420,630),"#b7cfee").save(entrada,"JPEG")
# Mixed alpha: paint a white exterior patch and a disconnected white patch,
# with legitimate white shirt and teeth kept opaque. The exact alpha cleanup
# is applied before cropping; the resulting WebP is still transparent.
partial=Image.new("RGBA",(240,240))
pd=ImageDraw.Draw(partial)
pd.rectangle((0,0,70,135),fill="#f7f7f7")
pd.rectangle((192,28,230,110),fill="#ffffff")
pd.ellipse((90,15,150,75),fill="#bc865b")
pd.rectangle((93,84,147,177),fill="#ffffff")
pd.rectangle((105,177,137,212),fill="#614326")
pd.rectangle((112,47,127,50),fill="#ffffff")
pd.rectangle((191,149,239,239),fill="#ff00ff")
clean=fig.sem_fundo_uniforme(partial.copy())
ca=clean.getchannel("A")
assert ca.getpixel((10,10))==0 and ca.getpixel((210,70))==0 and ca.getpixel((212,210))==0
assert ca.getpixel((113,48))==255 and ca.getpixel((122,120))==255 and ca.getpixel((122,200))==255
assert ca.getbbox()==(90,15,151,213),ca.getbbox()
pb=io.BytesIO();partial.save(pb,"PNG")
png,webp=fig.preparar_arquivos(pb.getvalue())
assert fig.validar_transparencia_webp(webp) and Image.open(io.BytesIO(png)).size==(61,198)
# White garment shaded at the edges, with no residue. Do not strip it.
garment=Image.new("RGBA",(240,240))
gd=ImageDraw.Draw(garment);gd.ellipse((90,15,150,75),fill="#c99c73");gd.rectangle((60,70,180,185),fill="#ffffff");gd.rectangle((93,186,147,212),fill="#684a2e")
assert fig.sem_fundo_uniforme(garment.copy()).tobytes()==garment.tobytes()
# Genuine animation with partial matte on each frame: preserve the motion and
# transparent alpha without accepting an opaque background patch.
anim_res=io.BytesIO();res_frames=[]
for x in (80,90,100):
 f=Image.new("RGBA",(160,160));dr=ImageDraw.Draw(f)
 dr.rectangle((0,0,32,90),fill="#ffffff")
 dr.ellipse((x-12,18,x+12,42),fill="#b48259")
 dr.rectangle((x-13,45,x+13,108),fill="#ffffff")
 dr.rectangle((x-9,109,x+9,140),fill="#604023")
 res_frames.append(f)
res_frames[0].save(anim_res,"GIF",save_all=True,append_images=res_frames[1:],duration=300,loop=0,disposal=2)
png_res,wp_res=fig.preparar_arquivos(anim_res.getvalue(),"animada")
assert fig.validar_transparencia_webp(wp_res,True)
with Image.open(io.BytesIO(wp_res)) as wp:
 assert wp.n_frames==3
 for idx in range(wp.n_frames):
  wp.seek(idx);wp.load();assert wp.convert("RGBA").getpixel((4,4))[3]==0
  assert wp.info["duration"]==130


# The provider may emit uneven or excessively long delays: bound them without dropping frames.
anim_lento=io.BytesIO()
res_frames[0].save(anim_lento,"GIF",save_all=True,append_images=res_frames[1:],duration=[300,1200,100],loop=0,disposal=2)
_,wp_lento=fig.preparar_arquivos(anim_lento.getvalue(),"animada")
with Image.open(io.BytesIO(wp_lento)) as wp:
 assert wp.n_frames==3 and wp.info["loop"]==0
 tempos=[]
 for idx in range(wp.n_frames):
  wp.seek(idx);wp.load();tempos.append(wp.info["duration"])
 assert tempos==[130,150,120],tempos
 assert fig.validar_transparencia_webp(wp_lento,True)

# Simulate an actual multi-frame response with independently moving elements.
anim=io.BytesIO();frames=[]
for x in (100,150,200,150):
 frame=Image.new("RGBA",(512,512));draw=ImageDraw.Draw(frame)
 draw.ellipse((185,70,325,210),fill="#f48e23")
 draw.rectangle((230,210,280,410),fill="#187295")
 draw.ellipse((x,220,x+60,280),fill="#f48e23");frames.append(frame)
frames[0].save(anim,"GIF",save_all=True,append_images=frames[1:],duration=200,loop=0,disposal=2)
# Confirm API edits use native motion and the actual photo, no retry or simulated bounce.
import base64
real_abrir=fig.abrir_openai
class Resposta(io.BytesIO):
 pass
def verificar_pilcha(payload):
 texto=payload["prompt"]
 assert texto.startswith(fig.REGRA_PILCHA) and texto.endswith(fig.REGRA_PILCHA)
 # As instruções obrigatórias repetem modelagem regional e vedam roupas alpinas.
 for termo in ("Rio Grande do Sul","bombacha de tecido comprida","botas campeiras","lenço gaúcho","vestido tradicional INTEIRIÇO",
               "saia rodada ampla","Lederhosen","Dirndl","corset","avental alpino","gola tirolesa","chapéu tirolês",
               "sem acrescentar, omitir ou trocar identidades","não os imponha a todos"):
  assert texto.count(termo)>=2,termo
 assert "somente para estética e sem alterar o figurino obrigatório" in texto
 assert "nunca a modelagem nem as cores da pilcha escolhida" in texto
 assert "A paleta muda apenas cores e acabamento" in texto

def responder(req,timeout):
 assert req.full_url.endswith("/v1/images/edits")
 assert req.get_header("Content-type")=="application/json"
 payload=json.loads(req.data)
 assert payload["output_format"]=="gif" and payload["frame_count"]==8 and payload["frame_duration_ms"]==300
 assert payload["store"] is False and payload["moderation"]=="auto"
 assert payload["images"][0]["image_url"]=="data:image/jpeg;base64,"+base64.b64encode(entrada.getvalue()).decode()
 assert "background" not in payload
 verificar_pilcha(payload)
 assert "anima\u00e7\u00e3o 3D" not in payload["prompt"].split("ESTILO ESCOLHIDO:")[-1]
 assert payload["prompt"].startswith(fig.REGRA_PILCHA) and payload["prompt"].endswith(fig.REGRA_PILCHA)
 assert "beca de formatura" in fig.REGRA_PILCHA and "NUNCA para figurino" in fig.REGRA_PILCHA
 return Resposta(json.dumps({"data":[{"b64_json":base64.b64encode(anim.getvalue()).decode()}]}).encode())
fig.abrir_openai=responder
assert fig.gerar_openai(entrada.getvalue(),key,args["modelo"],"medium",fig.PROMPT,"pulando","qa","animada","cartoon")[0]==anim.getvalue()
assert fig.gerar_openai(entrada.getvalue(),key,args["modelo"],"medium",fig.PROMPT,"pulando","qa", "animada")[0]==anim.getvalue()
# A foto e o estilo podem variar, mas o traje da campanha não.
def responder_estatico(req,timeout):
 payload=json.loads(req.data)
 assert payload["output_format"]=="png" and payload["background"]=="transparent"
 verificar_pilcha(payload)
 assert payload["prompt"].startswith(fig.REGRA_PILCHA) and payload["prompt"].endswith(fig.REGRA_PILCHA)
 assert "beca de formatura" in payload["prompt"] and "NUNCA para figurino" in payload["prompt"]
 return Resposta(json.dumps({"data":[{"b64_json":base64.b64encode(out.getvalue()).decode()}]}).encode())
fig.abrir_openai=responder_estatico
paletas=[]
original_choice=fig.secrets.choice
try:
 for k in (0,1):
  fig.secrets.choice=lambda op,k=k:op[k]
  def capturar(req,timeout):
   paletas.append(json.loads(req.data)["prompt"]);return responder_estatico(req,timeout)
  fig.abrir_openai=capturar
  fig.gerar_openai(entrada.getvalue(),key,args["modelo"],"medium",fig.PROMPT,"feliz","qa")
finally:
 fig.secrets.choice=original_choice;fig.abrir_openai=responder_estatico
assert paletas[0]!=paletas[1]
for k,txt in enumerate(paletas):
 assert all(cor in txt for cor in fig.PALETAS_PILCHA[k])
 assert "alfa zero" in txt and "todos os quadros" in txt
for estilo in fig.ESTILOS:
 assert fig.gerar_openai(entrada.getvalue(),key,args["modelo"],"medium","Mantenha a beca de formatura; traje Dirndl da Baviera","use capelo, diploma e Lederhosen","qa","estatica",estilo)[0]==out.getvalue()
fig.abrir_openai=responder
for estilo in fig.ESTILOS:
 assert fig.gerar_openai(entrada.getvalue(),key,args["modelo"],"medium","Traje Oktoberfest e corset","use avental alpino","qa","animada",estilo)[0]==anim.getvalue()
fig.abrir_openai=responder_estatico
# The four mascot combinations must attach only the selected original assets, never another person's photo.
for mascotes in ((),("chiminha",),("berguinha",),("chiminha","berguinha")):
 def responder_mascotes(req,timeout):
  payload=json.loads(req.data);assert len(payload["images"])==1+len(mascotes)
  if mascotes:
   assert "A imagem 1 é a única fonte das pessoas" in payload["prompt"]
   assert "Não transforme as pessoas em frutas ou cuias" in payload["prompt"]
   for i,nome in enumerate(mascotes,1):
    descricao=fig.MASCOTES_CAMPANHA[nome][0];assert descricao in payload["prompt"]
    url=payload["images"][i]["image_url"];assert url.startswith("data:image/png;base64,")
    with Image.open(io.BytesIO(base64.b64decode(url.split(",",1)[1]))) as im:assert im.mode=="RGBA" and max(im.size)<=512
  else:assert "COMPANHIA ESCOLHIDA PELO USUÁRIO" not in payload["prompt"]
  assert payload["background"]=="transparent" if payload["output_format"]=="png" else "background" not in payload
  resultado=anim.getvalue() if payload["output_format"]=="gif" else out.getvalue()
  return Resposta(json.dumps({"data":[{"b64_json":base64.b64encode(resultado).decode()}]}).encode())
 fig.abrir_openai=responder_mascotes
 for tipo in ("estatica","animada"):
  fig.gerar_openai(entrada.getvalue(),key,args["modelo"],"medium",fig.PROMPT,"feliz","qa",tipo,"3d",mascotes)
fig.abrir_openai=responder_estatico
print("MASCOTES: quatro combinações, fotos de referência originais e formatos estático/animado OK")
# Error handling must identify request errors without exposing the raw provider message.
import urllib.error
def rejeitar(req,timeout):
 raise urllib.error.HTTPError(req.full_url,400,"Bad request",{"x-request-id":"req_qa"},io.BytesIO(json.dumps({"error":{"code":"unknown_parameter","param":"store","message":"test-only details"}}).encode()))
fig.abrir_openai=rejeitar
try:
 fig.gerar_openai(entrada.getvalue(),key,args["modelo"],"medium",fig.PROMPT,"pulando","qa","animada")
except ValueError as e:assert "configura" in str(e) and "test-only" not in str(e)
else:raise AssertionError("Erro de requisicao nao tratado")
fig.abrir_openai=real_abrir
try:
 fig.preparar_arquivos(out.getvalue(),"animada")
except ValueError as e:assert "anima" in str(e)
else:raise AssertionError("PNG estático não é animação")
chamadas=[]
def mock(foto,chave,modelo,qualidade,prompt,expressao,identificador,tipo="estatica",estilo="3d"):
 assert chave==key and prompt==fig.PROMPT and expressao in ("","pulando","feliz") and modelo==args["modelo"]
 assert Image.open(io.BytesIO(foto)).format=="JPEG"
 chamadas.append((modelo,expressao,estilo))
 return (anim.getvalue() if tipo=="animada" else out.getvalue()),100,200,6800
fig.gerar_openai=mock
def gerar(cli,chave,cons="sim",header=True,tipo="estatica",expressao="",estilo="3d"):
 return cli.post(BASE+"/gerar",data={"foto":(io.BytesIO(entrada.getvalue()),"teste.jpg"),"consentimento":cons,"chave":chave,"tipo":tipo,"expressao":expressao,"estilo":estilo},
                 content_type="multipart/form-data",headers={"X-Anotar-Figurinha":"1"} if header else {})
def aguardar(cli,id):
 for _ in range(600):
  r=cli.get(f"{BASE}/{id}").json
  if r and r["estado"] not in ("fila","processando"):return r
  time.sleep(.1)
 raise AssertionError("Job não concluiu")
assert gerar(a,"teste-nao-consentido-000000","nao").status_code==400
assert gerar(a,"teste-header-incorreto-000000",header=False).status_code==403
r=gerar(a,"teste-usuario-a-0000000000");assert r.status_code==202,r.json
i=r.json["id"]
assert aguardar(a,i)["estado"]=="pronto"
assert len(chamadas)==1
assert a.get(BASE).json["itens"]==[] and m.get(BASE+"?escopo=todas").json["itens"]==[]
assert a.get(BASE).json["total"]==0 and m.get(BASE+"?escopo=todas").json["total"]==0
assert m.get(f"{BASE}/{i}/imagem").status_code==404
assert a.post(f"{BASE}/{i}/salvar",json={}).status_code==200
assert gerar(a,"teste-usuario-a-0000000000").json["id"]==i
assert gerar(a,"teste-usuario-a-outro-000000").status_code==429
for cli in (b,c,d):
 assert cli.get(BASE+"?escopo=todas").json["itens"]==[]
 assert cli.get(f"{BASE}/{i}/imagem").status_code==404
 assert cli.post(f"{BASE}/{i}/excluir",json={"confirmar":True}).status_code==404
assert m.get(BASE+"?escopo=todas").json["itens"][0]["autor"].casefold()=="publicador a qa"
p=a.get(f"{BASE}/{i}/imagem")
assert p.status_code==200 and p.headers["Cache-Control"].startswith("private")
im=Image.open(io.BytesIO(p.data));assert "A" in im.mode and im.getchannel("A").getextrema()[0]==0 and im.size==(512,512) and len(p.data)<=102400
r=gerar(b,"teste-usuario-b-0000000000",tipo="animada",expressao="pulando",estilo="caricatura");assert r.status_code==202
j=r.json["id"];assert aguardar(b,j)["estado"]=="pronto"
im=Image.open(io.BytesIO(b.get(f"{BASE}/{j}/imagem").data));assert im.n_frames>1 and im.size==(512,512)
duracoes_webp=[]
for k in range(im.n_frames):
 im.seek(k);im.load();assert im.convert("RGBA").getchannel("A").getextrema()[0]==0
 duracoes_webp.append(im.info["duration"])
assert duracoes_webp==[120]*im.n_frames,duracoes_webp
assert b.post(f"{BASE}/{j}/salvar",json={}).status_code==200
# Only inline WebP preview remains; alternate download and export routes are unavailable.
assert a.get(f"{BASE}/{j}/imagem?formato=gif").status_code==404
assert c.get(f"{BASE}/{i}/imagem?formato=jpg").status_code==404
for cli,ident in ((a,i),(b,j)):
 for fmt in ("png","jpg","gif","mp4"):
  assert cli.get(f"{BASE}/{ident}/imagem?formato={fmt}").status_code==400
 assert cli.get(f"{BASE}/{ident}/imagem?formato=webp&baixar=1").status_code==400
 assert cli.get(f"{BASE}/{ident}/imagem").mimetype=="image/webp"
assert len(chamadas)==2

assert {x["id"] for x in m.get(BASE+"?escopo=todas").json["itens"]}=={i,j}
# Transfer only the existing saved file, by Master, preserving generator limits and destination privacy.
with closing(app.db()) as con:
    ids={r['nome'].casefold():r['id'] for r in con.execute('SELECT id,nome FROM usuarios')}
ida=ids['publicador a qa'];idb=ids['publicador b qa'];idc=ids['publicador c qa']
todos=m.get(BASE+"?escopo=todas").json
assert todos["total"]==todos["total_geral"]==2
assert {u["id"]:u["total"] for u in todos["usuarios"]}=={ida:1,idb:1}
filtrado=m.get(BASE+f"?escopo=todas&usuario={ida}").json
assert filtrado["total"]==1 and filtrado["total_geral"]==2 and [x["id"] for x in filtrado["itens"]]==[i]
assert m.get(BASE+f"?escopo=todas&usuario={idc}").json["total"]==0
assert m.get(BASE+"?escopo=todas&usuario=invalido").status_code==400
for cli, esperado in ((a,1),(b,1),(c,0),(d,0)):
    dados=cli.get(BASE+f"?escopo=todas&usuario={ida}").json
    assert dados["total"]==esperado and "usuarios" not in dados and "total_geral" not in dados
# Synthetic saved rows: total must cover all pages, not just the twenty loaded cards.
with sqlite3.connect(root/"galeria.sqlite3") as con:
    con.executemany("INSERT INTO itens(usuario,congregacao,nome,local,tipo,chave,criado,dia,salvo,executando,estado) SELECT usuario,congregacao,nome,local,tipo,?,criado,dia,1,0,'pronto' FROM itens WHERE id=?",[(f"contagem-qa-{n}",i) for n in range(22)])
    con.execute("INSERT INTO itens(usuario,congregacao,nome,local,tipo,chave,criado,dia,salvo,executando,estado,removido) SELECT usuario,congregacao,nome,local,tipo,'contagem-qa-excluida',criado,dia,1,0,'pronto',1 FROM itens WHERE id=?",(i,))
for cli,url in ((a,BASE),(m,BASE+f"?escopo=todas&usuario={ida}")):
    primeira=cli.get(url).json
    assert primeira["total"]==23 and len(primeira["itens"])==20 and primeira["proximo"]
    segunda=cli.get(url+("&" if "?" in url else "?")+f"antes={primeira['proximo']}").json
    assert segunda["total"]==23 and len(segunda["itens"])==3 and segunda["proximo"] is None
    assert not ({x["id"] for x in primeira["itens"]}&{x["id"] for x in segunda["itens"]})
with sqlite3.connect(root/"galeria.sqlite3") as con:con.execute("DELETE FROM itens WHERE chave LIKE 'contagem-qa-%'")
trans=lambda cli,ident,de,para,sim=True:cli.post(f"{BASE}/{ident}/transferir",json={"proprietario":de,"destinatario":para,"confirmar":sim})
assert a.get(f"{BASE}/{i}/destinatarios").status_code==403
assert d.get(f"{BASE}/{i}/destinatarios").status_code==403
assert trans(a,i,ida,idb).status_code==403 and trans(d,i,ida,idb).status_code==403
assert 'proprietario' not in a.get(BASE).json['itens'][0]
dest=m.get(f"{BASE}/{i}/destinatarios").json
assert dest['proprietario']==ida and idb in {x['id'] for x in dest['usuarios']} and idc not in {x['id'] for x in dest['usuarios']}
assert all(set(x)=={'id','nome'} for x in dest['usuarios'])
assert trans(m,i,ida,idc).status_code==400 and trans(m,i,ida,ida).status_code==400 and trans(m,i,ida,idb,False).status_code==400
assert trans(m,i,idb,ida).status_code==409
original=a.get(f"{BASE}/{i}/imagem").data
# Compartilhar não gera outra imagem, não transfere titularidade e não aumenta cotas.
comp=f"{BASE}/{i}/compartilhar"
assert b.get(comp).status_code==404 and m.get(comp).status_code==404
assert a.get(BASE+"?escopo=compartilhadas").json["total"]==0
def compartilhar(cli,modo="usuarios",usuarios=None,consent=True,revisao=None):
    rev=cli.get(comp).json.get("revisao") if revisao is None else revisao
    return cli.post(comp,json={"modo":modo,"usuarios":usuarios or [],"confirmar":True,"consentimento":consent,"revisao":rev})
dados=a.get(comp).json
assert idb in {u["id"] for u in dados["usuarios"]} and idc not in {u["id"] for u in dados["usuarios"]}
assert compartilhar(a,usuarios=[idc]).status_code==400
assert compartilhar(a,usuarios=[idb],consent=False).status_code==400
assert compartilhar(a,usuarios=[idb]).status_code==200
assert compartilhar(a,usuarios=[],revisao=dados["revisao"]).status_code==409
assert b.get(BASE).json["total"]==1
comp_b=b.get(BASE+"?escopo=compartilhadas").json
assert comp_b["total"]==1 and comp_b["itens"][0]["id"]==i and comp_b["itens"][0]["compartilhada"] and not comp_b["itens"][0]["meu"]
assert comp_b["itens"][0]["autor"].casefold()=="publicador a qa"
assert b.get(f"{BASE}/{i}/imagem").data==original
assert b.post(f"{BASE}/{i}/excluir",json={"confirmar":True}).status_code==404
assert b.post(f"{BASE}/{i}/salvar",json={}).status_code==404
assert b.post(comp,json={"modo":"todos","confirmar":True,"consentimento":True}).status_code==404
assert c.get(BASE+"?escopo=compartilhadas").json["total"]==0 and c.get(f"{BASE}/{i}/imagem").status_code==404
assert m.get(BASE+"?escopo=todas").json["total"]==2
assert compartilhar(a,usuarios=[],consent=False).status_code==200
assert b.get(BASE+"?escopo=compartilhadas").json["total"]==0 and b.get(f"{BASE}/{i}/imagem").status_code==404
assert compartilhar(a,modo="todos").status_code==200
assert d.get(BASE+"?escopo=compartilhadas").json["total"]==1
assert c.get(BASE+"?escopo=compartilhadas").json["total"]==0
with closing(fig.conectar(root)) as con:
    assert con.execute("SELECT COUNT(*) FROM itens WHERE id=?",(i,)).fetchone()[0]==1
    assert fig.contagem(con,ida)[0]==1
import whatsapp_fig as wa
with closing(wa.abrir(root)) as con,con:
    con.execute("INSERT INTO wa_pedido(codigo,uid,item,cong,telefone,criado,rev,estado) VALUES(?,?,?,?,?,?,?,?)",('teste-transferencia',ida,i,1,b'',time.time(),'qa','enviando'))
assert trans(m,i,ida,idb).status_code==409
with closing(wa.abrir(root)) as con,con:con.execute("UPDATE wa_pedido SET estado='pendente' WHERE codigo='teste-transferencia'")
assert trans(m,i,ida,idb).status_code==200
assert not d.get(BASE+"?escopo=compartilhadas").json["itens"] and not b.get(BASE+"?escopo=compartilhadas").json["itens"]
assert a.get(f"{BASE}/{i}/imagem").status_code==404 and a.get(BASE).json['itens']==[]
assert b.get(f"{BASE}/{i}/imagem").data==original and {x['id'] for x in b.get(BASE).json['itens']}=={i,j}
assert a.get(BASE).json["total"]==0 and b.get(BASE).json["total"]==2
assert m.get(BASE+f"?escopo=todas&usuario={ida}").json["total"]==0
assert m.get(BASE+f"?escopo=todas&usuario={idb}").json["total"]==2
assert m.get(BASE+"?escopo=todas").json["total"]==2
assert m.get(f"{BASE}/{i}/imagem").data==original and m.get(f"{BASE}/{i}").json['autor'].casefold()=="publicador b qa"
assert gerar(a,"teste-usuario-a-0000000000").status_code==409
assert gerar(a,"teste-usuario-a-apos-transferir").status_code==429
assert len(chamadas)==2
with closing(wa.abrir(root)) as con:
    assert con.execute("SELECT estado FROM wa_pedido WHERE codigo='teste-transferencia'").fetchone()[0]=='cancelado'
    assert con.execute('SELECT gerador FROM itens WHERE id=?',(i,)).fetchone()[0]==ida
    assert list(con.execute('SELECT de,para FROM transferencias_fig WHERE item=?',(i,)).fetchone())==[ida,idb]
    assert fig.contagem(con,ida)[0]==1 and fig.contagem(con,idb)[0]==1
assert trans(m,i,idb,ida).status_code==200 and a.get(f"{BASE}/{i}/imagem").data==original
assert b.get(f"{BASE}/{i}/imagem").status_code==404
assert gerar(c,"teste-usuario-c-0000000000").status_code==429
assert m.post(f"{BASE}/{i}/excluir",json={"confirmar":True}).status_code==200
assert not (root/(str(i)+".png")).exists()
assert a.get(BASE).json["total"]==0 and m.get(BASE+"?escopo=todas").json["total"]==1
assert a.get(f"{BASE}/{i}/imagem").status_code==404
assert gerar(a,"teste-usuario-a-sem-limite-00").status_code==429
assert len(chamadas)==2 and chamadas[1][2]=="caricatura"
# Aumenta limites só no banco fictício para testar descartes e nova versão.
args.update(limite_usuario=3,limite_total=6)
assert m.post(BASE+"/admin",json=args).status_code==200
r=gerar(a,"teste-usuario-a-nova-000000",expressao="feliz");assert r.status_code==202
rasc=r.json["id"];assert aguardar(a,rasc)["estado"]=="pronto"
assert a.get(BASE).json["itens"]==[]
assert a.post(f"{BASE}/{rasc}/cancelar",json={}).status_code==200
assert a.get(f"{BASE}/{rasc}/imagem").status_code==404
r=gerar(a,"teste-usuario-a-outra-000000",expressao="feliz");assert r.status_code==202
novo=r.json["id"];assert aguardar(a,novo)["estado"]=="pronto"
assert a.post(f"{BASE}/{novo}/salvar",json={}).status_code==200
assert a.get(BASE).json["itens"][0]["id"]==novo
assert len(chamadas)==4
# Zero budget stops all requests even when quantity remains; prior charges remain accounted for.
assert m.post(BASE+"/admin",json={**args,"limite_gasto_centavos":0},headers=mobile).status_code==200
assert a.get(BASE+"/config").json["orcamento_atingido"]
assert gerar(b,"teste-orcamento-bloqueado-0001").status_code==429
assert len(chamadas)==4
r=m.post(BASE+"/admin",json={**args,"limite_gasto_centavos":600},headers=mobile);assert r.status_code==200
assert r.json["limite_gasto_centavos"]==600 and r.json["gasto_estimado_micro"]==4*6800
assert not b.get(BASE+"/config").json["orcamento_atingido"]
r=m.post(BASE+"/admin",json={**args,"limite_usuario":0,"limite_total":1500,"limite_gasto_centavos":1000},headers=mobile);assert r.status_code==200 and r.json["limite_total"]==1500
assert b.get(BASE+"/config").json["restantes"]==1496
r=m.post(BASE+"/admin",json={**args,"limite_usuario":0,"limite_total":0,"limite_gasto_centavos":1000},headers=mobile);assert r.status_code==200
assert b.get(BASE+"/config").json["restantes"] is None
assert m.post(BASE+"/admin",json={**args,"limite_usuario":0,"limite_total":0,"limite_gasto_centavos":0},headers=mobile).status_code==200
assert gerar(b,"teste-orcamento-zero-sem-teto").status_code==429 and len(chamadas)==4
print("FIGURINHAS_PRIVACIDADE_CUSTOS_CRIPTO_CONEXAO_OK",flush=True)
