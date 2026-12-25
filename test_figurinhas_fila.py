import io, os, time, threading
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from PIL import Image, ImageDraw
with TemporaryDirectory(prefix="anotar-fila-qa-") as tmp:
 os.environ["DB_PATH"]=str(Path(tmp)/"teste.db")
 import app,figurinhas as fig
 root=Path(tmp)/"figurinhas"
 def cliente(nome,tipo="publicador"):
  app.salvar_usuario(nome,"","1234",tipo,1)
  c=app.app.test_client()
  assert c.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200
  return c
 master=cliente("Master Fila QA","master")
 usuarios=[cliente("Pessoa Fila QA "+str(i)) for i in range(6)]
 key="sk-TEST_ONLY_FILA_123456789123456789"
 P=fig.BASE
 args=dict(ativo=True,acesso="todos",modelo="gpt-image-2.6-flare",qualidade="medium",prompt=fig.PROMPT,limite_usuario=10,limite_total=0,limite_usd=10,api_key=key,remover_chave=False)
 resp=master.post(P+"/admin",json=args)
 assert resp.status_code==200,resp.json
 foto=io.BytesIO();Image.new("RGB",(96,96),"orange").save(foto,"JPEG")
 png=io.BytesIO();im=Image.new("RGBA",(128,128));ImageDraw.Draw(im).ellipse((22,21,102,110),fill="blue");im.save(png,"PNG")
 chamadas=[];lock=threading.Lock();portas={str(i):threading.Event() for i in range(6)}
 def mock(foto,chave,modelo,qualidade,prompt,expressao,identificador,tipo,estilo):
  assert chave==key
  with lock:chamadas.append(expressao)
  assert portas[expressao].wait(30), "teste bloqueado"
  return png.getvalue(),100,100,4000
 fig.gerar_openai=mock
 def gerar(c,num):
  return c.post(P+"/gerar",data={"foto":(io.BytesIO(foto.getvalue()),"x.jpg"),"consentimento":"sim","chave":"fila-qa-pedido-00000000000"+str(num),"tipo":"estatica","expressao":str(num),"estilo":"3d"},headers={"X-Anotar-Figurinha":"1"},content_type="multipart/form-data")
 def estado(c,id):
  return c.get(P+"/"+str(id)).json
 def esperar(cond,seconds=10):
  fim=time.monotonic()+seconds
  while time.monotonic()<fim:
   if cond():return
   time.sleep(.15)
  raise AssertionError("tempo de teste excedido")
 try:
  ids=[]
  for i,c in enumerate(usuarios):
   resp=gerar(c,i);assert resp.status_code==202,resp.json
   ids.append(resp.json["id"])
   if i<2:esperar(lambda:len(chamadas)==i+1)
  assert chamadas==["0","1"],chamadas
  for i in range(2,6):
   a=estado(usuarios[i],ids[i]);assert a["estado"]=="processando" and a["em_fila"] and a["posicao_fila"]==i-1,a
  assert usuarios[3].get(P+"/"+str(ids[2])).status_code==404
  assert gerar(usuarios[2],2).json["id"]==ids[2]
  assert usuarios[2].get(P+"/config").json["rascunho"]["posicao_fila"]==1
  assert usuarios[3].post(P+"/"+str(ids[3])+"/cancelar",json={}).status_code==200
  with closing(fig.conectar(root)) as c:
   assert c.execute("select custo from gastos where item_id=?",(ids[3],)).fetchone()[0]==0
  assert estado(usuarios[4],ids[4])["posicao_fila"]==2
  portas["0"].set();esperar(lambda:"2" in chamadas)
  assert chamadas==["0","1","2"],chamadas
  portas["2"].set();esperar(lambda:"4" in chamadas)
  assert chamadas==["0","1","2","4"],chamadas
  # Queue cancellation after configuration change and no blind replay after stale heartbeat.
  args.update(ativo=False,api_key="")
  assert master.post(P+"/admin",json=args).status_code==200
  portas["1"].set();portas["4"].set()
  esperar(lambda: estado(usuarios[5],ids[5]) is None or estado(usuarios[5],ids[5]).get("estado")=="falhou" or usuarios[5].get(P+"/config").status_code==403)
  with closing(fig.conectar(root)) as c:
   esperar(lambda: c.execute("select estado from itens where id=?",(ids[5],)).fetchone()[0]=="falhou")
   assert c.execute("select custo from gastos where item_id=?",(ids[5],)).fetchone()[0]==0
  assert "3" not in chamadas and "5" not in chamadas
  assert not list(root.glob("*.jpg")) and not list(root.glob("*.jpeg"))
  with closing(fig.conectar(root)) as c,c:
   # Simulated queued job whose process vanished and another from a prior day.
   for k,marca in (("stale",time.time()-fig.PING_FILA-1),("midnight",time.time())):
    uid=c.execute("select id from itens limit 1").fetchone()[0]
    ident=c.execute("insert into itens(usuario,congregacao,nome,local,tipo,chave,criado,dia,estado,marca) values(?,?,?,?,?,?,?,?,?,?)",(uid,1,"QA","sem","estatica",k,time.time(),fig.dia() if k=="stale" else "2000-01-01","fila",marca)).lastrowid
    c.execute("insert into gastos(item_id,reserva) values(?,250000)",(ident,))
    if k=="midnight":midnight=ident
   fig.estagnados(c)
   assert c.execute("select custo from gastos join itens on itens.id=gastos.item_id where chave='stale'").fetchone()[0]==0
  assert fig.aguardar_fila(root,midnight,1,str(Path(tmp)/"teste.db"),dict(modelo="unused")) is False
  with closing(fig.conectar(root)) as c:
   assert c.execute("select custo from gastos where item_id=?",(midnight,)).fetchone()[0]==0
 finally:
  for e in portas.values():e.set()
  def sem_execucao():
   with closing(fig.conectar(root)) as conexao:
    return conexao.execute("select count(*) from itens where executando=1").fetchone()[0]==0
  esperar(sem_execucao)
  # Deixa as threads de teste saírem do bloco SQLite antes de remover o diretório no Windows.
  time.sleep(.3)
 # Matting tests: preserve enclosed white area and real motion with a uniform or checkerboard background.
 for fundo in ("white","#FF00FF","checker"):
  frames=[]
  for x in (32,49,65):
   f=Image.new("RGB",(160,160),"#eeeeee" if fundo=="checker" else fundo)
   d=ImageDraw.Draw(f)
   if fundo=="checker":
    for y0 in range(0,160,10):
     for x0 in range(0,160,10):
      if (x0//10+y0//10)%2:d.rectangle((x0,y0,x0+9,y0+9),fill="#ffffff")
   d.rectangle((x,35,x+55,124),fill="blue");d.rectangle((x+15,53,x+35,72),fill="white")
   mask=fig.sem_fundo_uniforme(f.convert("RGBA"))
   assert mask.getpixel((0,0))[3]==0 and mask.getpixel((x+20,60))[3]==255
   frames.append(f)
  gif=io.BytesIO();frames[0].save(gif,"GIF",save_all=True,append_images=frames[1:],duration=300,loop=0,disposal=2)
  _,webp=fig.preparar_arquivos(gif.getvalue(),"animada")
  assert fig.validar_transparencia_webp(webp,True)
  with Image.open(io.BytesIO(webp)) as f:assert f.n_frames==3
 irregular=Image.new("RGB",(120,120),"red");d=ImageDraw.Draw(irregular);d.rectangle((60,0,119,119),fill="blue")
 raw=io.BytesIO();irregular.save(raw,"PNG")
 try:fig.preparar_arquivos(raw.getvalue())
 except ValueError as e:assert "fundo" in str(e)
 else:raise AssertionError("Fundo irregular não pode ser entregue como transparente")
 print("FILA_FIFO_2_ATIVOS_PRIVACIDADE_CANCELAMENTO_ORCAMENTO_REINICIO_MEIA_NOITE_TRANSPARENCIA_OK")
