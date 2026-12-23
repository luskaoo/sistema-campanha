"""Descarte seguro do turno: fila independente, recuperação, isolamento e expiração."""
import os
from contextlib import closing
from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Thread

def run():
    from playwright.sync_api import sync_playwright, expect
    from werkzeug.serving import make_server
    with TemporaryDirectory(prefix="anotar-descartar-qa-") as tmp:
        os.environ["DB_PATH"]=str(Path(tmp)/"isolada.db")
        import app
        srv=make_server("127.0.0.1",0,app.app,threaded=True)
        Thread(target=srv.serve_forever,daemon=True).start()
        url=f"http://127.0.0.1:{srv.server_port}"
        try:
            with sync_playwright() as pw:
                b=pw.chromium.launch(channel="msedge",headless=True)
                for w,papel in ((320,"publicador"),(390,"publicador"),(320,"master"),(390,"master")):
                    nome=f"{papel} Descarte QA {w}"
                    uid=app.salvar_usuario(nome,"","9876",papel,1)["id"]
                    k=f"anotar-registro-v2:{uid}:1"
                    ctx=b.new_context(viewport={"width":w,"height":700},is_mobile=True,has_touch=True)
                    p=ctx.new_page();p.set_default_timeout(12000)
                    erros=[];p.on("pageerror",lambda e:erros.append(str(e)))
                    assert p.request.post(url+"/api/entrar",data={"nome":nome,"senha":"9876"}).ok
                    p.goto(url,wait_until="domcontentloaded")
                    registro=p.locator("#v2-registrar");expect(registro).to_be_visible()
                    p.wait_for_function("()=>!!navigator.serviceWorker.controller")
                    grade=p.locator("#v2-terr-opcoes");rua=p.locator("#v2-rua");num=p.locator("#v2-numero")
                    progresso=p.locator("#v2-progresso");op=p.get_by_role("button",name="Opções do rascunho")
                    conf=p.locator("#excluir")
                    def menu(nome):
                        op.click()
                        p.get_by_role("button",name=nome,exact=True).click()
                    def escolher(r):
                        if grade.is_hidden():p.locator("#v2-terr-trocar").click()
                        grade.locator("[data-terr='4']").click()
                        rua.fill(r+" "+papel+str(w))
                        p.get_by_role("button",name="Confirmar rua",exact=True).click()
                    def marcar(n,res):
                        num.fill(n)
                        registro.locator(".v2-resultados").first.get_by_role("button",name=res,exact=True).click()
                    def raw(suf=""):
                        return p.evaluate("k=>localStorage.getItem(k)",k+suf)
                    ctx.route("**/api/visitas",lambda route: route.abort() if route.request.method=="POST" else route.continue_())
                    ctx.set_offline(True)
                    # Um endereço confirmado, sem nenhum número anotado, também pode ser reiniciado.
                    escolher("Rua Sem Numero QA")
                    num.fill("999 ac #")
                    menu("Descartar anotações");conf.locator("#excluir-ok").click()
                    expect(grade).to_be_visible()
                    menu("Recuperar rascunho");conf.locator("#excluir-ok").click()
                    expect(rua).to_have_value("Rua Sem Numero QA "+papel+str(w));expect(num).to_have_value("999 ac #")
                    assert raw(":descartado") is None
                    num.fill("")
                    p.get_by_role("button",name="Alterar rua atual").click()
                    # A: já confirmada, na fila. Não pode ser afetada por descarte de outro turno.
                    escolher("Rua Fila A")
                    marcar("11","Atendeu")
                    p.get_by_role("button",name="Enviar e encerrar",exact=True).click();conf.locator("#excluir-ok").click()
                    expect(p.locator("#v2-envio-status")).to_be_visible()
                    fila=p.evaluate("localStorage.getItem('fila')")
                    # B: turno em segunda volta, com tentativas reais no rascunho local.
                    escolher("Rua Rascunho B")
                    marcar("21","Não em casa");marcar("22","Não em casa")
                    p.get_by_role("button",name="Tentar de novo",exact=True).click()
                    registro.locator(".v2-repetir").filter(has_text="21").get_by_role("button",name="Atendeu",exact=True).click()
                    expect(progresso).to_contain_text("2 casas · 3 tentativas · 2ª volta")
                    original=raw();fluxo=raw(":fluxo")
                    assert op.evaluate("""b=>{const a=b.getBoundingClientRect(),h=document.querySelector('#t-registrar').getBoundingClientRect();return a.right<=innerWidth&&document.documentElement.scrollWidth<=innerWidth&&Math.abs((a.top+a.bottom-h.top-h.bottom)/2)<2}""")
                    if papel=="master":
                        assert op.evaluate("""b=>{const a=b.getBoundingClientRect(),c=document.querySelector('#em-nome-btn').getBoundingClientRect();return a.left>=c.right&&Math.abs((a.top+a.bottom-c.top-c.bottom)/2)<2}""")
                    else:
                        expect(p.locator("#em-nome-campo")).to_be_hidden()
                    menu("Descartar anotações")
                    expect(conf).to_contain_text("2 casas e 3 tentativas")
                    conf.locator("#excluir-x").click();expect(conf).to_be_hidden()
                    assert raw()==original and raw(":fluxo")==fluxo and raw(":descartado") is None
                    # Falha de armazenamento da cópia não descarta.
                    p.evaluate("()=>{window.originalSet=Storage.prototype.setItem;Storage.prototype.setItem=function(k,v){if(k.endsWith(':descartado'))throw new DOMException('Quota','QuotaExceededError');return window.originalSet.call(this,k,v)}}")
                    menu("Descartar anotações");conf.locator("#excluir-ok").click()
                    expect(conf).to_contain_text("Nada foi descartado")
                    assert raw()==original and raw(":fluxo")==fluxo
                    conf.locator("#excluir-x").click()
                    p.evaluate("()=>{Storage.prototype.setItem=window.originalSet}")
                    menu("Descartar anotações");conf.locator("#excluir-ok").click()
                    expect(conf).to_be_hidden();expect(grade).to_be_visible()
                    expect(progresso).to_contain_text("Rascunho disponível")
                    assert raw()=="[]" and p.evaluate("localStorage.getItem('fila')")==fila
                    backup=raw(":descartado")
                    # Reabertura offline, restauração de B incluindo estado da volta.
                    p.reload(wait_until="domcontentloaded")
                    expect(progresso).to_contain_text("Rascunho disponível")
                    menu("Recuperar rascunho");conf.locator("#excluir-ok").click()
                    expect(progresso).to_contain_text("2 casas · 3 tentativas · 2ª volta")
                    expect(registro.locator(".v2-repetir")).to_have_count(1)
                    expect(registro.locator(".v2-repetir")).to_contain_text("22")
                    assert raw()==original and raw(":descartado") is None
                    menu("Descartar anotações");conf.locator("#excluir-ok").click()
                    expect(grade).to_be_visible()
                    # C: recuperação não deve substituir rascunho ativo.
                    escolher("Rua Novo C");marcar("31","Atendeu")
                    novo=raw();backup=raw(":descartado")
                    menu("Recuperar rascunho");expect(p.locator("#ficha")).to_contain_text("Conclua o turno atual")
                    p.locator("#ficha").get_by_role("button",name="Fechar",exact=True).click()
                    assert raw()==novo and raw(":descartado")==backup
                    with closing(app.db()) as c:
                        assert not c.execute("SELECT 1 FROM visitas WHERE usuario_id=?",(uid,)).fetchone()
                    ctx.unroute("**/api/visitas")
                    ctx.set_offline(False)
                    expect(p.locator("#v2-envio-status")).to_be_hidden(timeout=25000)
                    with closing(app.db()) as c:
                        rs=c.execute("SELECT numero FROM visitas WHERE usuario_id=?",(uid,)).fetchall()
                        assert [r["numero"] for r in rs]==["11"],rs
                    # Expiração não atinge C nem a fila.
                    p.evaluate("k=>{const a=JSON.parse(localStorage.getItem(k));a.expira=Date.now()-1000;localStorage.setItem(k,JSON.stringify(a))}",k+":descartado")
                    p.reload(wait_until="domcontentloaded")
                    expect(progresso).to_contain_text("1 casa · 1 tentativa")
                    op.click();expect(p.get_by_role("button",name="Recuperar rascunho",exact=True)).to_have_count(0)
                    assert raw()==novo and raw(":descartado") is None
                    op.click()
                    # Falha no limpar após Enviar: C aparece na fila E no rascunho.
                    # Este estado não pode ser descartado como se nunca tivesse sido enviado.
                    ctx.route("**/api/visitas",lambda route: route.abort() if route.request.method=="POST" else route.continue_())
                    ctx.set_offline(True)
                    p.evaluate("""key=>{window.originalSet=Storage.prototype.setItem;Storage.prototype.setItem=function(k,v){if(k===key&&v==='[]')throw new DOMException('Quota','QuotaExceededError');return window.originalSet.call(this,k,v)}}""",k)
                    p.get_by_role("button",name="Enviar e encerrar",exact=True).click();conf.locator("#excluir-ok").click()
                    expect(p.locator("#v2-envio-status")).to_be_visible()
                    fila_c=p.evaluate("localStorage.getItem('fila')")
                    expect(progresso).to_contain_text("1 casa · 1 tentativa")
                    menu("Descartar anotações")
                    expect(p.locator("#v2-status")).to_contain_text("fila de envio")
                    expect(conf).to_be_hidden()
                    assert raw()==novo and p.evaluate("localStorage.getItem('fila')")==fila_c
                    p.evaluate("()=>{Storage.prototype.setItem=window.originalSet}")
                    assert not erros,erros
                    ctx.close()
                b.close()
        finally:srv.shutdown()
    print("RASCUNHO_DESCARTAR_RECUPERAR_FILA_OFFLINE_OK")
if __name__=="__main__":run()
