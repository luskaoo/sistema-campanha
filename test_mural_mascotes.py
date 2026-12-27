"""Mural IA: composição de camada transparente, consentimento, isolamento e orçamento. Sem chamada externa."""
import os,io,time,json,base64,tempfile,threading
from contextlib import closing
from pathlib import Path
from PIL import Image, ImageDraw, ImageChops
os.environ["DB_PATH"]=str(Path(tempfile.mkdtemp(prefix="mural-mascotes-qa-"))/"dados.db")
import app,figurinhas as fig,mural
mural.somente_leitura=lambda:False
for nome,tipo in [("Master Mural IA QA","master"),("Publicador Mural IA QA","publicador"),("Outro Mural IA QA","publicador")]:
 app.salvar_usuario(nome,"","1234",tipo,1)
with closing(app.db()) as c,c:
 beta=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES('Beta','beta',0)").lastrowid
app.salvar_usuario("Outra Congregacao Mural QA","","1234","publicador",beta)
def entrar(nome):
 c=app.app.test_client();assert c.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200
 return c
m,a,b,z=map(entrar,("Master Mural IA QA","Publicador Mural IA QA","Outro Mural IA QA","Outra Congregacao Mural QA"))
BASE="/api/figurinhas";API=BASE+"/mural"
assert not a.get(API+"/disponivel").json["disponivel"]
params=dict(ativo=True,acesso="todos",modelo="gpt-image-2.6-flare",qualidade="medium",prompt=fig.PROMPT,limite_usuario=0,limite_total=0,api_key="sk-proj-TESTE-NAO-E-CHAVE-REAL-123456789",remover_chave=False)
assert m.post(BASE+"/admin",json=params).status_code==200
assert a.get(API+"/disponivel").json["disponivel"]
foto=Image.new("RGB",(640,480),(10,80,150));ImageDraw.Draw(foto).rectangle((360,30,550,320),fill=(240,200,80))
orig=io.BytesIO();foto.save(orig,"PNG")
# Fake provider returns only layer; image 1 is square letterboxed, original pixels never replaced.
camada=Image.new("RGBA",(1024,1024),(0,0,0,0));ImageDraw.Draw(camada).ellipse((70,460,290,850),fill=(224,100,15,255));buf=io.BytesIO();camada.save(buf,"PNG")
chamadas=[];bloquear=threading.Event();bloquear.set();modo=["ok"]
def mock(req,timeout):
 j=json.loads(req.data);chamadas.append(j);bloquear.wait(10)
 assert req.full_url.endswith("/v1/images/edits") and j["store"] is False and j["background"]=="transparent"
 assert "ONE METRE" in j["prompt"] and "Do not draw, regenerate" in j["prompt"]
 assert j["images"][0]["image_url"].startswith("data:image/jpeg;base64,")
 if modo[0]=="invalida":
  x=io.BytesIO();Image.new("RGBA",(1024,1024),"white").save(x,"PNG");saida=x.getvalue()
 else:saida=buf.getvalue()
 return io.BytesIO(json.dumps({"data":[{"b64_json":base64.b64encode(saida).decode()}],"usage":{"input_tokens":100,"output_tokens":200}}).encode())
fig.abrir_openai=mock
headers={"X-Anotar-Figurinha":"1"}
def gerar(cli,mascotes,cons="sim",chave=None):
 return cli.post(API+"/gerar",data={"foto":(io.BytesIO(orig.getvalue()),"foto.png"),"mascotes":list(mascotes),"consentimento":cons,"chave":chave or fig.uuid4().hex},headers=headers,content_type="multipart/form-data")
def esperar(cli,id):
 for _ in range(200):
  r=cli.get(f"{API}/{id}");assert r.status_code==200,r.json
  if r.json["estado"]!="processando":return r.json
  time.sleep(.03)
 raise AssertionError("Prévia não terminou")
assert gerar(a,["chiminha"],"nao").status_code==400
for sel in ([],["errado"],["chiminha","chiminha"]):assert gerar(a,sel).status_code==400
assert not chamadas
for sel in (["chiminha"],["berguinha"],["chiminha","berguinha"]):
 chave=fig.uuid4().hex;r=gerar(a,sel,chave=chave);assert r.status_code==202,r.json;id=r.json["id"]
 assert gerar(a,sel,chave=chave).json["id"]==id # no duplicate cost
 assert esperar(a,id)["estado"]=="pronto"
 assert len(chamadas[-1]["images"])==1+len(sel)
 for n in sel:assert fig.MASCOTES_CAMPANHA[n][0] in chamadas[-1]["prompt"]
 for outsider in (b,z,m):assert outsider.get(f"{API}/{id}/imagem").status_code==404
 r=a.get(f"{API}/{id}/imagem");assert r.status_code==200 and r.mimetype=="image/png"
 im=Image.open(io.BytesIO(r.data));assert im.size==foto.size
 assert ImageChops.difference(im.crop((400,0,640,480)),foto.crop((400,0,640,480))).getbbox() is None
 assert ImageChops.difference(im,foto).getbbox() is not None
 assert a.get(BASE+f"/{id}").status_code==404
 assert a.get(BASE).json["total"]==0 and a.get("/api/mural").json["posts"]==[]
 assert a.delete(f"{API}/{id}").status_code==200
 assert a.get(f"{API}/{id}/imagem").status_code==404
assert len(chamadas)==3
# Invalid (opaque) model result cannot overwrite the photo or become a publication.
modo[0]="invalida";id=gerar(a,["chiminha"]).json["id"];r=esperar(a,id);assert r["estado"]=="falhou" and "original" in r["erro"]
# Before an in-flight generation is finished, a discard still counts as busy for the deployment guard.
modo[0]="ok";bloquear.clear();id=gerar(a,["chiminha"]).json["id"]
assert a.delete(f"{API}/{id}").status_code==200
root=Path(app.DB).parent/"figurinhas"
with closing(fig.conectar(root)) as c:
 r=c.execute("SELECT estado,executando FROM itens WHERE id=?",(id,)).fetchone();assert r["estado"]=="processando" and r["executando"]==1
bloquear.set();assert esperar(a,id)["estado"]=="falhou"
assert a.get(f"{API}/{id}/imagem").status_code==404
with closing(fig.conectar(root)) as c,c:
 assert c.execute("SELECT count(*) FROM gastos WHERE custo IS NOT NULL").fetchone()[0]==5
 assert c.execute("SELECT count(*) FROM itens WHERE salvo=1").fetchone()[0]==0
 c.execute("INSERT OR REPLACE INTO orcamento(id,centavos) VALUES(1,1)")
assert gerar(a,["chiminha"]).status_code==429
print("MURAL_MASCOTES: transparência, pixels originais, três escolhas, orçamento, privacidade e cancelamento OK")
