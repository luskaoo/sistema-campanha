"""Mural: isolamento, mídia comprimida, contadores, moderação e pós-campanha."""
import os
import subprocess
import time
from contextlib import closing
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

API = "/api/mural"


def expect(r, status):
    assert r.status_code == status, (r.request.path, r.status_code, r.get_json(silent=True))
    return r.get_json(silent=True)


def run():
    with TemporaryDirectory(prefix="mural-isolado-") as tmp:
        os.environ["DB_PATH"] = str(Path(tmp) / "teste.db")
        import app
        import mural

        def logar(nome, tipo, cong=1):
            app.salvar_usuario(nome, "", "1234", tipo, cong)
            cli = app.app.test_client()
            expect(cli.post("/api/entrar", json={"nome":nome,"senha":"1234"}),200)
            return cli

        def envio(cli, dados, tipo="foto"):
            return cli.post(API,data=dados,content_type="application/octet-stream",headers={"X-Mural-Tipo":tipo})

        master = logar("Master Mural", "master")
        visitantes = [app.app.test_client(), logar("Admin Mural","admin"),
                      logar("Dirigente Mural","dirigente"), logar("Publicador Mural","publicador")]
        assert expect(master.get("/api/eu"),200)["congregacao"]["nome"].casefold() in {"sarandi", "congregação sarandi"}
        assert expect(master.get(API),200)["posts"] == []
        expect(visitantes[0].get(API),401)
        expect(envio(visitantes[0],b"imagem"),401)
        for cli in visitantes[1:]:
            assert expect(cli.get(API),200)["posts"] == []
            expect(cli.post(API+"/1/moderacao",json={"oculto":True}),403)
            expect(cli.get(API+"/1/midia"),404)
        cfg_url=API+"/admin/limites"
        cfg=expect(master.get(cfg_url),200)
        assert (cfg["limite_master"],cfg["limite_usuario"])==(50,12)
        for idx,cli in enumerate(visitantes):
            expect(cli.get(cfg_url),401 if idx==0 else 403)
            expect(cli.post(cfg_url,json={"limite_master":0,"limite_usuario":0}),401 if idx==0 else 403)
        for valor in (-1,False,1.5,"12",10001):
            expect(master.post(cfg_url,json={"limite_master":valor,"limite_usuario":12}),400)
        assert expect(master.get(cfg_url),200)["limite_master"]==50
        assert expect(master.post(cfg_url,json={"limite_master":60,"limite_usuario":12}),200)["limite_master"]==60
        assert expect(master.get(cfg_url),200)["limite_master"]==60
        with closing(app.db()) as c,c:
            outra=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES (?,?,0)",("Outra Mural","outra mural")).lastrowid

        with patch.object(mural,"somente_leitura",return_value=False):
            original=BytesIO()
            im=Image.effect_noise((1550,850),80).convert("RGB")
            meta=im.getexif();meta[315]="Nome de exemplo removido"
            im.save(original,format="JPEG",exif=meta)
            raw=original.getvalue()
            assert len(raw)>20000
            p=expect(envio(master,raw),201)
            assert p["estado"]=="processando"
            pid=p["id"]; url=API+"/"+str(pid)
            for _ in range(160):
                final=expect(master.get(API),200)["posts"][0]
                if final["estado"]!="processando":
                    break
                time.sleep(.05)
            assert final["estado"]=="pronto", final
            assert final["tipo"]=="foto" and final["miniatura"] and final["midia"]
            arquivo=master.get(final["midia"])
            assert arquivo.status_code==200 and arquivo.mimetype=="image/jpeg"
            assert "no-store" in arquivo.headers["Cache-Control"]
            assert "attachment" in master.get(final["midia"]+"?baixar=1").headers["Content-Disposition"]
            img=Image.open(BytesIO(arquivo.data)); assert max(img.size)<=1920 and len(arquivo.data)<=500*1024 and not img.getexif()
            arquivo.close()
            thumb=Image.open(BytesIO(master.get(final["miniatura"]).data)); assert max(thumb.size)<=480
            assert not list(Path(tmp).rglob("*.original"))
            assert final["curtidas"]==final["visualizacoes"]==final["compartilhamentos"]==0
            expect(master.post("/api/congregacao/selecionar",json={"id":outra}),200)
            assert expect(master.get(API),200)["posts"] == []; expect(master.get(final["midia"]),404)
            expect(master.post("/api/congregacao/selecionar",json={"id":1}),200)
            for cli, status in zip(visitantes,(401,200,200,200)):
                expect(cli.get(final["midia"]),status)
            detalhes = url+"/visualizacoes"
            assert expect(master.get(detalhes),200)=={"pessoas":[]}
            expect(visitantes[0].get(detalhes),401)
            for cli in visitantes[1:]:
                expect(cli.get(detalhes+"?modo=moderacao"),403)
            for _ in range(2):
                assert expect(master.post(url+"/visualizar",json={}),200)["visualizacoes"]==1
            assert expect(visitantes[-1].post(url+"/visualizar",json={}),200)["visualizacoes"]==2
            resposta=master.get(detalhes)
            assert expect(resposta,200)=={"pessoas":["Master Mural","Publicador Mural"]}
            assert "no-store" in resposta.headers["Cache-Control"]
            feed_publicador=expect(visitantes[-1].get(API),200)
            assert feed_publicador["posts"][0]["visualizacoes"]==2
            assert "Publicador Mural" not in str(feed_publicador)
            expect(master.post("/api/congregacao/selecionar",json={"id":outra}),200)
            expect(master.get(detalhes+"?modo=moderacao"),404)
            expect(master.post("/api/congregacao/selecionar",json={"id":1}),200)
            assert expect(master.post(url+"/compartilhar",json={}),200)["compartilhamentos"]==1
            for reacao in ("palmas","coracao"):
                resp=expect(master.post(url+"/reacao",json={"reacao":reacao}),200)
                assert resp=={"curtidas":1,"reacao":reacao,"reacoes":{reacao:1}}
            assert expect(master.post(url+"/reacao",json={"reacao":None}),200)["curtidas"]==0
            for reacao in ("alegria","maos","oracao","joinha"):
                resp=expect(master.post(url+"/reacao",json={"reacao":reacao}),200)
                assert resp["reacoes"]=={reacao:1}
            expect(master.post(url+"/reacao",json={"reacao":"estrela"}),400)
            with closing(app.db()) as lig, lig:
                antigo=lig.execute("SELECT id FROM usuarios WHERE nome=?", ("Master Mural",)).fetchone()[0]
                lig.execute("UPDATE mural_reacoes SET reacao='estrela' WHERE post_id=? AND usuario_id=?", (pid,antigo))
            assert expect(master.get(API),200)["posts"][0]["reacoes"]=={"estrela":1}
            assert expect(master.get(url+"/reacoes"),200)["reacoes"]==[{"nome":"Master Mural","reacao":"estrela"}]
            outro_master = logar("Outro Master Mural", "master")
            terceiro_master = logar("Terceiro Master Mural", "master")
            for cli, reacao in ((master,"coracao"),(outro_master,"coracao"),(terceiro_master,"palmas")):
                expect(cli.post(url+"/reacao",json={"reacao":reacao}),200)
            agregado=expect(master.get(API),200)["posts"][0]
            assert agregado["curtidas"]==3 and agregado["reacoes"]=={"coracao":2,"palmas":1}
            lista=expect(master.get(url+"/reacoes"),200)["reacoes"]
            assert lista==[{"nome":"Master Mural","reacao":"coracao"},
                           {"nome":"Outro Master Mural","reacao":"coracao"},
                           {"nome":"Terceiro Master Mural","reacao":"palmas"}], lista
            assert "no-store" in master.get(url+"/reacoes").headers["Cache-Control"]
            expect(master.post("/api/congregacao/selecionar",json={"id":outra}),200)
            expect(master.get(url+"/reacoes?modo=moderacao"),404)
            expect(master.post("/api/congregacao/selecionar",json={"id":1}),200)
            mudou=expect(outro_master.post(url+"/reacao",json={"reacao":"palmas"}),200)
            assert mudou["curtidas"]==3 and mudou["reacoes"]=={"coracao":1,"palmas":2}
            for cli in (master,outro_master,terceiro_master):
                expect(cli.post(url+"/reacao",json={"reacao":None}),200)
            assert expect(master.get(API),200)["posts"][0]["reacoes"]=={}
            expect(master.post(url+"/comentarios",json={"texto":"Comentário de teste"}),201)
            c=expect(master.get(url+"/comentarios"),200)["comentarios"][0]
            comentario=url+"/comentarios/"+str(c["id"])
            expect(master.post(comentario+"/denunciar",json={}),200)
            assert expect(master.get(API+"?modo=moderacao"),200)["posts"][0]["denuncias"]==1
            expect(master.post(comentario+"/moderacao",json={"oculto":True}),200)
            assert expect(master.get(url+"/comentarios"),200)["comentarios"]==[]
            assert expect(master.get(url+"/comentarios?modo=moderacao"),200)["comentarios"][0]["oculto"]==1
            expect(master.post(comentario+"/moderacao",json={"oculto":False}),200)
            expect(master.post(url+"/moderacao",json={"oculto":True}),200)
            assert expect(master.get(API),200)["posts"]==[]
            expect(master.get(final["midia"]),404)
            assert master.get(final["midia"]+"?modo=moderacao").status_code==200
            for cli in visitantes[1:]:
                assert expect(cli.get(API+"?modo=moderacao"),200)["posts"]==[]
                expect(cli.get(final["midia"]+"?modo=moderacao"),404)
                expect(cli.get(url+"/reacoes?modo=moderacao"),404)
                expect(cli.get(url+"/comentarios?modo=moderacao"),404)
            expect(master.get(detalhes),404)
            expect(master.get(detalhes+"?modo=moderacao"),200)
            expect(master.get(url+"/reacoes"),404)
            expect(master.get(url+"/reacoes?modo=moderacao"),200)
            expect(master.post(url+"/moderacao",json={"oculto":False}),200)

            # Exercita o mesmo caminho do navegador, incluindo dados binários e Range.
            from mural_midia import _ffmpeg
            ff = _ffmpeg()
            if ff:
                clipe = Path(tmp) / "teste.mp4"
                subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-f","lavfi",
                                "-i","color=c=blue:s=320x240:d=1","-c:v","libx264",
                                "-threads","1",str(clipe)],check=True,timeout=12)
                vid = expect(envio(master,clipe.read_bytes(),"video"),201)
                for _ in range(200):
                    pronto = expect(master.get(API),200)["posts"][0]
                    if pronto["estado"]!="processando":
                        break
                    time.sleep(.065)
                assert pronto["id"]==vid["id"] and pronto["estado"]=="pronto",pronto
                parcial=master.get(pronto["midia"],headers={"Range":"bytes=0-99"})
                assert parcial.status_code==206 and len(parcial.data)==100 and parcial.mimetype=="video/mp4"
                parcial.close()

        with patch.object(mural,"somente_leitura",return_value=False):
            frame_a=Image.new("RGBA",(512,512));frame_a.paste((255,0,0,255),(100,100,200,200))
            frame_b=Image.new("RGBA",(512,512));frame_b.paste((0,0,255,255),(200,100,300,200))
            frame_a.putpixel((101,101),(255,0,0,254));frame_b.putpixel((201,101),(0,0,255,254))
            sticker=BytesIO();frame_a.save(sticker,format="WEBP",save_all=True,append_images=[frame_b],duration=[300,400],loop=0)
            st=expect(envio(master,sticker.getvalue(),"figurinha"),201)
            for _ in range(160):
                item=expect(master.get(API),200)["posts"][0]
                if item["estado"]!="processando":break
                time.sleep(.05)
            assert item["id"]==st["id"] and item["estado"]=="pronto" and item["tipo"]=="figurinha",item
            for campo in ("midia","miniatura"):
                r=visitantes[3].get(item[campo]);assert r.status_code==200 and r.mimetype=="image/webp"
                with Image.open(BytesIO(r.data)) as im:assert im.n_frames==2 and im.convert("RGBA").getpixel((0,0))[3]==0
                r.close()
            if ff:
                copia=visitantes[3].get(item["midia"]+"?compartilhar=1")
                assert copia.status_code==200 and copia.mimetype=="video/mp4" and copia.data[4:8]==b"ftyp"
                assert {v.strip() for v in copia.headers["Cache-Control"].split(",")}=={"private","no-store"};copia.close()
            expect(master.post("/api/congregacao/selecionar",json={"id":outra}),200);expect(master.get(item["midia"]),404)
            expect(master.get(item["midia"]+"?compartilhar=1"),404)
            expect(master.post("/api/congregacao/selecionar",json={"id":1}),200)
            stat=BytesIO();frame_a.save(stat,format="WEBP")
            statid=expect(envio(master,stat.getvalue(),"figurinha"),201)["id"]
            for _ in range(160):
                item=expect(master.get(API),200)["posts"][0]
                if item["estado"]!="processando":break
                time.sleep(.05)
            assert item["id"]==statid and item["estado"]=="pronto",item
            r=visitantes[3].get(item["midia"]+"?compartilhar=1")
            assert r.status_code==200 and r.mimetype=="image/jpeg"
            with Image.open(BytesIO(r.data)) as im:assert im.mode=="RGB" and im.getpixel((0,0))==(255,255,255)
            r.close()
        with patch.object(mural,"somente_leitura",return_value=False),patch("app.muitos_envios",return_value=False):
            cfg=expect(master.post(cfg_url,json={"limite_master":1,"limite_usuario":1}),200)
            assert cfg["usadas_master"]>=1
            expect(envio(master,raw),429)
            with closing(app.db()) as c,c:
                uid=c.execute("SELECT id FROM usuarios WHERE nome=?",("Publicador Mural",)).fetchone()[0]
                c.execute("INSERT INTO mural_posts(congregacao_id,usuario_id,criado,tipo,arquivo,estado) VALUES (1,?,?,?,?,?)",(uid,time.time(),"foto","post-teste-limite","falhou"))
            expect(envio(visitantes[3],raw),429)
            expect(master.post(cfg_url,json={"limite_master":0,"limite_usuario":1}),200)
            assert expect(master.get(cfg_url),200)["limite_master"]==0
            expect(envio(visitantes[3],raw),429)
            novo=expect(envio(master,raw),201)
            for _ in range(160):
                item=expect(master.get(API),200)["posts"][0]
                if item["estado"]!="processando":break
                time.sleep(.05)
            assert item["id"]==novo["id"] and item["estado"]=="pronto"
            expect(master.post(cfg_url,json={"limite_master":0,"limite_usuario":0}),200)
            assert expect(master.get(cfg_url),200)["limite_usuario"]==0
            novo=expect(envio(visitantes[3],raw),201)
            for _ in range(160):
                item=expect(visitantes[3].get(API),200)["posts"][0]
                if item["estado"]!="processando":break
                time.sleep(.05)
            assert item["id"]==novo["id"] and item["estado"]=="pronto"
        with patch.object(mural,"somente_leitura",return_value=True):
            assert expect(master.get(API),200)["somente_leitura"]
            expect(envio(master,raw),409)
            expect(master.post(url+"/comentarios",json={"texto":"Não publica"}),409)
            expect(master.post(url+"/reacao",json={"reacao":"joinha"}),409)
            expect(master.get(url+"/reacoes"),200)
            assert expect(master.post(url+"/compartilhar",json={}),200)["compartilhamentos"]==2
            assert master.get(final["midia"]).status_code==200
    print("MURAL_OK isolamento, mídia, contadores, moderação e arquivo")


if __name__ == "__main__":
    run()
