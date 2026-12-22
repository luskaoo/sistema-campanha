"""Exclusão recuperável no Mural: autorização, confirmação e interface real."""
import os,time
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from io import BytesIO
from threading import Thread
from PIL import Image
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

API="/api/mural"
def run():
    with TemporaryDirectory(prefix="mural-exclusao-") as tmp:
        os.environ["DB_PATH"]=str(Path(tmp)/"teste.db")
        import app,mural
        mural.somente_leitura=lambda:False
        with closing(app.db()) as c,c:
            outra=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES (?,?,0)",("Outra","outra")).lastrowid
        def login(nome,tipo,cong=1):
            assert app.salvar_usuario(nome,"","1234",tipo,cong)
            cli=app.app.test_client()
            assert cli.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200
            return cli
        master=login("Master Mural QA","master")
        autor=login("Autor Mural QA","publicador")
        admin=login("Admin Mural QA","admin")
        dirigente=login("Dirigente Mural QA","dirigente")
        estranho=login("Outro Mural QA","publicador",outra)
        def publicar(cli):
            b=BytesIO();Image.new("RGB",(640,480),"blue").save(b,"JPEG")
            r=cli.post(API,data=b.getvalue(),content_type="application/octet-stream",headers={"X-Mural-Tipo":"foto"})
            assert r.status_code==201,r.get_json()
            pid=r.get_json()["id"]
            for _ in range(200):
                post=next(p for p in cli.get(API).get_json()["posts"] if p["id"]==pid)
                if post["estado"]=="pronto":return post
                time.sleep(.05)
            raise AssertionError("foto não ficou pronta")
        p=publicar(autor);q=publicar(admin)
        def url(p):return API+"/"+str(p["id"])
        def excluir(cli,p,confirmar=True):return cli.post(url(p)+"/excluir",json={"confirmar":confirmar})
        def permissao(cli,p):return next(x["pode_excluir"] for x in cli.get(API).get_json()["posts"] if x["id"]==p["id"])
        assert permissao(autor,p) and not permissao(autor,q)
        assert permissao(admin,q) and not permissao(admin,p)
        assert permissao(master,p) and permissao(master,q) and not permissao(dirigente,p)
        assert excluir(app.app.test_client(),p).status_code==401
        for cli in (admin,dirigente,estranho):assert excluir(cli,p).status_code==404
        assert excluir(autor,p,False).status_code==400
        assert master.post("/api/congregacao/selecionar",json={"id":outra}).status_code==200
        assert excluir(master,p).status_code==404
        assert master.post("/api/congregacao/selecionar",json={"id":1}).status_code==200
        assert autor.get(p["midia"]).status_code==200
        server=make_server("127.0.0.1",0,app.app)
        base=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="msedge",headless=True)
                for largura,nome in ((320,"Autor Mural QA"),(390,"Master Mural QA")):
                    ctx=browser.new_context(viewport={"width":largura,"height":800})
                    page=ctx.new_page();errors=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    page.goto(base,wait_until="domcontentloaded")
                    assert page.evaluate("""async nome=>(await fetch('/api/entrar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({nome,senha:'1234'})})).ok""",nome)
                    page.goto(base+"?mural=exclusao",wait_until="domcontentloaded")
                    page.locator("#tab-mais").click();page.locator("button[data-p=mural]").click()
                    cards=page.locator(".mural-card");expect(cards).to_have_count(2)
                    expect(page.locator(".mural-lixeira")).to_have_count(1 if largura==320 else 2)
                    card=cards.filter(has_text="Autor Mural QA" if largura==320 else "Admin Mural QA")
                    botao=card.get_by_role("button",name="Excluir publicação")
                    assert botao.evaluate("b=>getComputedStyle(b).borderWidth")=="0px"
                    botao.click()
                    dialog=page.locator("#mural-excluir");expect(dialog).to_be_visible()
                    assert dialog.evaluate("d=>{const r=d.getBoundingClientRect();return Math.abs((r.left+r.right)/2-innerWidth/2)<3}")
                    expect(dialog.locator("#mural-excluir-texto")).to_contain_text("esta foto")
                    page.keyboard.press("Escape");expect(dialog).not_to_be_visible();expect(cards).to_have_count(2)
                    botao.click();dialog.get_by_role("button",name="Fechar confirmação").click()
                    expect(dialog).not_to_be_visible();expect(cards).to_have_count(2)
                    botao.click();dialog.get_by_role("button",name="Excluir",exact=True).click()
                    expect(dialog).not_to_be_visible();expect(cards).to_have_count(1,timeout=15000)
                    expect(page.locator("#mural-status")).to_contain_text("Publicação excluída")
                    assert page.evaluate("document.documentElement.scrollWidth===innerWidth")
                    assert not errors,errors
                    ctx.close()
                    # Restore only via Master, confirm hidden content inaccessible to normal users.
                    alvo=p if largura==320 else q
                    assert autor.get(alvo["midia"]).status_code==404
                    assert master.get(alvo["midia"]+"?modo=moderacao").status_code==200
                    assert autor.post(url(alvo)+"/moderacao",json={"oculto":False}).status_code==403
                    assert master.post(url(alvo)+"/moderacao",json={"oculto":False}).status_code==200
                browser.close()
        finally:server.shutdown()
        # Failed uploads are private to the author and Master, and removable with confirmation.
        for cli in (autor,admin):
            resposta=cli.post(API,data=b"invalid image",content_type="application/octet-stream",headers={"X-Mural-Tipo":"foto"})
            assert resposta.status_code==201
            pid=resposta.get_json()["id"]
            for _ in range(200):
                falha=next(x for x in master.get(API).get_json()["posts"] if x["id"]==pid)
                if falha["estado"]=="falhou":break
                time.sleep(.05)
            assert falha["estado"]=="falhou" and falha["pode_excluir"] and falha["midia"] is None
            assert permissao(cli,falha)
            assert pid not in [x["id"] for x in dirigente.get(API).get_json()["posts"]]
            assert excluir(dirigente,falha).status_code==404
            assert excluir(cli,falha,False).status_code==400
            assert excluir(autor if cli is autor else master,falha).status_code==200
            assert pid not in [x["id"] for x in master.get(API).get_json()["posts"]]
            assert pid not in [x["id"] for x in master.get(API+"?modo=moderacao").get_json()["posts"]]
        assert autor.get(p["midia"]).status_code==200 and admin.get(q["midia"]).status_code==200
    print("MURAL_EXCLUSAO_PERMISSOES_MODAL_320_390_OK")
if __name__=="__main__":run()
