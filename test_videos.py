import os
import shutil
import tempfile
from pathlib import Path

base = tempfile.TemporaryDirectory()
os.environ["DB_PATH"] = str(Path(base.name) / "test.db")
import app

app.salvar_usuario("Master Teste", "", "Abcd1234", "master")
app.salvar_usuario("Publicador Teste", "", "1234", "publicador")
storage = Path(app.pasta_tutorial())
storage.mkdir()
token = "teste" * 4 + "1234"
principal = Path(app.tutorial_publicado(token))
fontes = os.environ.get("ANOTAR_TESTE_VIDEOS")
def conteudo(destino, glob):
    if fontes:
        shutil.copyfile(next(Path(fontes).glob(glob)), destino)
    else:
        destino.write_bytes(b"0123456789")
conteudo(principal, "*Tutorial*1080*.mp4")
for tipo,nome in app.TREINAMENTO_VIDEOS.items():
    conteudo(storage / nome, "*Registro*1080*.mp4" if tipo == "rapido" else "*Nao*1080*.mp4")
with app.closing(app.db()) as c,c:
    app.tutorial_gravar(c,"tutorial_video",token)
    app.tutorial_gravar(c,"tutorial_ativo","1")

visitante = app.app.test_client()
assert visitante.get("/api/tutorial").status_code == 401
assert visitante.get("/api/treinamento/video/nc").status_code == 401

def logar(nome, senha):
    cli=app.app.test_client()
    assert cli.post("/api/entrar",json={"nome":nome,"senha":senha}).status_code==200
    return cli

master = logar("Master Teste", "Abcd1234")
pub = logar("Publicador Teste", "1234")
assert pub.get("/api/treinamento/video/rapido").status_code==403
for role in ("publicador","admin","dirigente"):
    nome = "Conta " + role
    app.salvar_usuario(nome, "", "1234", role)
    conta = logar(nome,"1234")
    assert conta.get("/api/tutorial/status").status_code == 403
    assert conta.get("/api/tutorial", headers={"Range":"bytes=0-7"}).status_code == 403
assert master.get("/api/tutorial/status").json == {"ativo":True,"tem_video":True}
r=master.get("/api/tutorial", headers={"Range":"bytes=0-7"})
assert r.status_code==206
r.close()
for tipo in ("nc","rapido"):
    r=master.get("/api/treinamento/video/"+tipo,headers={"Range":"bytes=0-7"})
    assert r.status_code==206
    assert r.mimetype=="video/mp4" and "no-store" in r.headers["Cache-Control"]
    with (storage / app.TREINAMENTO_VIDEOS[tipo]).open("rb") as f:
        assert r.data==f.read(8)
    r.close()
assert master.get("/api/treinamento/video/inexistente").status_code==404
print("VIDEOS PRIVADOS OK")
