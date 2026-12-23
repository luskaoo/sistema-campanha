"""Correção antes de enviar: publicador fictício, armazenamento e base isolados."""
import os
from contextlib import closing
from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Thread

def run():
    from playwright.sync_api import sync_playwright, expect
    from werkzeug.serving import make_server
    with TemporaryDirectory(prefix="anotar-edicao-rascunho-") as tmp:
        os.environ["DB_PATH"]=str(Path(tmp)/"isolada.db")
        import app
        srv=make_server("127.0.0.1",0,app.app,threaded=True)
        Thread(target=srv.serve_forever,daemon=True).start()
        url=f"http://127.0.0.1:{srv.server_port}"
        try:
            with sync_playwright() as pw:
                b=pw.chromium.launch(channel="msedge",headless=True)
                for w in (320,390):
                    nome=f"Publicador QA {w}"
                    uid=app.salvar_usuario(nome,"","9876","publicador",1)["id"]
                    ctx=b.new_context(viewport={"width":w,"height":700},is_mobile=True,has_touch=True)
                    p=ctx.new_page();p.set_default_timeout(10000)
                    erros=[];p.on("pageerror",lambda e:erros.append(str(e)))
                    assert p.request.post(url+"/api/entrar",data={"nome":nome,"senha":"9876"}).ok
                    p.goto(url,wait_until="domcontentloaded")
                    registrar=p.locator("#v2-registrar")
                    expect(registrar).to_be_visible()
                    grade=p.locator("#v2-terr-opcoes")
                    grade.locator("[data-terr='4']").click()
                    rua=p.locator("#v2-rua");num=p.locator("#v2-numero")
                    rua.fill("Rua Errada QA")
                    p.get_by_role("button",name="Confirmar rua",exact=True).click()
                    expect(rua).to_have_js_property("readOnly",True)
                    p.locator("#v2-terr-trocar").click()
                    expect(grade).to_be_visible()
                    grade.locator("[data-terr='7']").click()
                    expect(rua).to_have_value("Rua Errada QA")
                    p.get_by_role("button",name="Alterar rua atual").click()
                    expect(rua).to_have_js_property("readOnly",False)
                    rua.fill(f"Rua Correta QA {w}")
                    p.get_by_role("button",name="Confirmar rua",exact=True).click()
                    ctx.set_offline(True)
                    resultados=registrar.locator(".v2-resultados").first
                    for n, res in [("101","Não em casa"),("202","Atendeu"),("303","Não em casa")]:
                        num.fill(n);resultados.get_by_role("button",name=res,exact=True).click()
                    expect(p.locator("#v2-progresso")).to_contain_text("3 casas · 3 tentativas")
                    linha=registrar.locator(".v2-anotadas .v2-rascunho").filter(has_text="202")
                    assert linha.evaluate("""e=>{const [a,b]=e.querySelectorAll('button');const [x,y]=[a,b].map(t=>t.getBoundingClientRect());return x.top===y.top&&y.right<=e.getBoundingClientRect().right+1&&document.documentElement.scrollWidth<=innerWidth}""")
                    linha.get_by_role("button",name="Corrigir anotação no rascunho").click()
                    modal=p.locator("#ficha")
                    expect(modal.get_by_role("textbox",name="Rua",exact=True)).to_have_value(f"Rua Correta QA {w}")
                    modal.locator(".v2-editor-terr-abrir").click()
                    modal.locator("#v2-rascunho-territorios [data-terr='8']").click()
                    modal.get_by_role("textbox",name="Rua",exact=True).fill(f"Rua Outra QA {w}")
                    modal.get_by_role("textbox",name="Número",exact=True).fill("202 ac #3")
                    modal.get_by_role("button",name="Confirmar",exact=True).click()
                    expect(modal).to_be_hidden()
                    grupo=registrar.locator("details.v2-rua").filter(has_text=f"Rua Outra QA {w}")
                    expect(grupo.locator("summary")).to_contain_text("Terr. 8")
                    grupo.locator("summary").click()
                    expect(grupo).to_contain_text("202 ac #3")
                    # Cancelamento não modifica os dados.
                    linha=registrar.locator(".v2-anotadas .v2-rascunho").filter(has_text="303")
                    linha.get_by_role("button",name="Excluir anotação no rascunho").click()
                    conf=p.locator("#excluir")
                    expect(conf).to_be_visible()
                    expect(conf.locator("#excluir-x")).to_be_visible()
                    conf.locator("#excluir-x").click()
                    expect(conf).to_be_hidden()
                    expect(linha).to_be_visible()
                    linha.get_by_role("button",name="Excluir anotação no rascunho").click()
                    conf.get_by_role("button",name="Excluir anotação",exact=True).click()
                    expect(conf).to_be_hidden();expect(linha).to_have_count(0)
                    expect(p.locator("#v2-progresso")).to_contain_text("2 casas · 2 tentativas")
                    # Cria outra tentativa; excluir a primeira não deixa referência órfã.
                    p.get_by_role("button",name="Tentar de novo",exact=True).click()
                    retry=registrar.locator(".v2-repetir").filter(has_text="101")
                    retry.get_by_role("button",name="Atendeu",exact=True).click()
                    p.get_by_role("button",name="Voltar às ruas",exact=True).click()
                    linhas=registrar.locator(".v2-anotadas .v2-rascunho").filter(has_text="101")
                    expect(linhas).to_have_count(2)
                    linhas.first.get_by_role("button",name="Excluir anotação no rascunho").click()
                    conf.get_by_role("button",name="Excluir anotação",exact=True).click()
                    expect(linhas).to_have_count(1)
                    expect(linhas.first).to_contain_text("Atendeu")
                    expect(p.locator("#v2-progresso")).to_contain_text("2 casas · 2 tentativas")
                    # Rascunho permanece no aparelho e não alterou o servidor.
                    with closing(app.db()) as c:
                        assert not c.execute("SELECT 1 FROM visitas WHERE usuario_id=?",(uid,)).fetchone()
                    ctx.set_offline(False)
                    p.reload(wait_until="domcontentloaded")
                    expect(p.locator("#v2-progresso")).to_contain_text("2 casas · 2 tentativas")
                    p.get_by_role("button",name="Enviar e encerrar",exact=True).click()
                    p.locator("#excluir-ok").click()
                    expect(p.locator("#v2-envio-status")).to_be_hidden(timeout=25000)
                    with closing(app.db()) as c:
                        rs=c.execute("SELECT endereco,numero,territorio,resultado FROM visitas WHERE usuario_id=? ORDER BY numero",(uid,)).fetchall()
                        assert [(r["numero"],r["territorio"],r["resultado"]) for r in rs]==[("101","7","conversa"),(app.numero_normalizado("202 ac #3"),"8","conversa")],rs
                        assert rs[0]["endereco"]==app.rua_limpa(f"Rua Correta QA {w}") and rs[1]["endereco"]==app.rua_limpa(f"Rua Outra QA {w}")
                    assert not erros,erros
                    ctx.close()
                b.close()
        finally:
            srv.shutdown()
    print("RASCUNHO_EDITAR_EXCLUIR_RUA_TERRITORIO_OFFLINE_OK")
if __name__=="__main__":
    run()
