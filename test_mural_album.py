"""Álbum privado: envio indivisível, ordenação, permissões e arquivos antigos."""
import os
import time
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from unittest.mock import patch

from PIL import Image

BASE = "/api/mural"


def jpeg(cor):
    f = BytesIO()
    Image.new("RGB", (320, 240), cor).save(f, format="JPEG")
    return f.getvalue()


def run():
    with TemporaryDirectory(prefix="mural-album-") as tmp:
        os.environ["DB_PATH"] = str(Path(tmp) / "teste.db")
        import app
        import mural

        def logar(nome, tipo):
            app.salvar_usuario(nome, "", "1234", tipo, 1)
            cli = app.app.test_client()
            assert cli.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code == 200
            return cli

        master = logar("Master Álbum","master")
        publicador = logar("Publicador Álbum","publicador")
        anon = app.app.test_client()
        primeira, segunda = jpeg("red"), jpeg("blue")

        def enviar(cli, itens, sigla="foto", cab=True):
            h = {"X-Mural-Tipo":sigla}
            if cab:
                h["X-Mural-Fotos"] = ",".join(str(len(x)) for x in itens)
            return cli.post(BASE, data=b"".join(itens), content_type="application/octet-stream",headers=h)

        def esperar(pid):
            for _ in range(150):
                r=next(p for p in master.get(BASE).get_json()["posts"] if p["id"]==pid)
                if r["estado"]!="processando":
                    return r
                time.sleep(.06)
            raise AssertionError("Tempo de preparo excedido.")

        with patch.object(mural,"somente_leitura",return_value=False):
            assert enviar(anon,[primeira,segunda]).status_code == 401
            assert publicador.get(BASE).status_code == 200
            assert publicador.post(BASE+"/1/moderacao",json={"oculto":True}).status_code == 403
            assert enviar(master,[primeira,segunda],"video").status_code == 400
            assert enviar(master,[primeira]*6).status_code == 400
            assert master.post(BASE,data=primeira,headers={"X-Mural-Tipo":"foto","X-Mural-Fotos":"1,1"}).status_code == 400
            pid=enviar(master,[primeira,segunda]).get_json()["id"]
            pronto=esperar(pid)
            assert pronto["estado"]=="pronto" and pronto["fotos"]==2
            assert len(master.get(BASE).get_json()["posts"])==1
            url=pronto["midia"]
            with master.get(url) as r:
                assert r.status_code==200 and Image.open(BytesIO(r.data)).getpixel((20,20))[0]>200
            with master.get(url+"?foto=2&baixar=1") as r:
                assert r.status_code==200 and Image.open(BytesIO(r.data)).getpixel((20,20))[2]>200
                assert "foto-2.jpg" in r.headers["Content-Disposition"]
                assert r.headers["Cache-Control"]=="no-store, private"
            with master.get(pronto["miniatura"]+"?foto=2") as r:
                assert r.status_code==200
            assert master.get(url+"?foto=3").status_code==404
            assert publicador.get(url+"?foto=2").status_code==200
            assert anon.get(url+"?foto=2").status_code==401
            with closing(app.db()) as c,c:
                outra=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES (?,?,0)",("Outra Álbum","outra album")).lastrowid
            assert master.post("/api/congregacao/selecionar",json={"id":outra}).status_code==200
            assert master.get(url+"?foto=2").status_code==404
            assert master.post("/api/congregacao/selecionar",json={"id":1}).status_code==200
            assert master.post(f"{BASE}/{pid}/moderacao",json={"oculto":True}).status_code==200
            assert master.get(url+"?foto=2").status_code==404
            assert publicador.get(url+"?foto=2&modo=moderacao").status_code==404
            with master.get(url+"?foto=2&modo=moderacao") as r:
                assert r.status_code==200
            falha=enviar(master,[primeira,b"nao e uma foto"]).get_json()["id"]
            falhou=esperar(falha)
            assert falhou["estado"]=="falhou" and falhou["midia"] is None
            assert master.get(f"{BASE}/{falha}/midia?foto=1").status_code==404
            assert not list(Path(tmp).rglob("*.original"))
            assert len(list(Path(tmp).rglob("*.jpg")))==4
            antiga=esperar(enviar(master,[primeira],cab=False).get_json()["id"])
            assert antiga["estado"]=="pronto" and antiga["fotos"]==1
            with master.get(antiga["midia"]) as r:
                assert r.status_code==200
            assert master.get(antiga["midia"]+"?foto=2").status_code==404
    print("MURAL_ALBUM_OK")


if __name__ == "__main__":
    run()
