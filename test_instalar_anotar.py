"""Teste isolado do convite de instalação, sem acessar a VPS ou dados reais."""
import re
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parent
index = (ROOT / "static/index.html").read_text(encoding="utf8")
dialog = re.search(r'<dialog id="instalar".*?</dialog>', index, re.S).group()
helpers = index[index.index("function botaoFecharModal("):index.index("function telaComModalX(")]
module = (ROOT / "static/instalar-anotar.js").read_text(encoding="utf8")

IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
DESKTOP = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def run():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)

        def abrir(ua, instalado=False):
            ctx = browser.new_context(user_agent=ua, viewport={"width":390, "height":844}, has_touch=True)
            page = ctx.new_page()
            # Origem simulada pelo Playwright: storage real, nenhuma conexão externa.
            page.route("https://anotar-qa.invalid/**", lambda route: route.fulfill(
                content_type="text/html", body=
                """<!doctype html><html><body><input id="digitar"><dialog id="outro">Outro modal</dialog>"""
                + dialog + "</body></html>"))
            page.goto("https://anotar-qa.invalid/")
            page.evaluate("(instalado) => Object.defineProperty(navigator,'standalone',{get:()=>instalado,configurable:true})", instalado)
            page.add_script_tag(content=helpers + "\nfunction fecharAnimado(dlg){dlg.close();}")
            page.add_script_tag(content=module)
            return ctx, page, page.locator("#instalar")

        # iOS: não aparece em convite/login; ao entrar, instrução manual; modal não renasce na troca de aba.
        ctx, page, dlg = abrir(IOS)
        page.evaluate("anotarInstalacao.atualizar(false)")
        page.wait_for_timeout(800)
        expect(dlg).not_to_be_visible()
        page.evaluate("document.getElementById('outro').showModal(); anotarInstalacao.atualizar(true)")
        page.wait_for_timeout(800)
        expect(dlg).not_to_be_visible()
        page.evaluate("document.getElementById('outro').close()")
        expect(dlg).to_be_visible()
        expect(dlg.locator("#inst-txt")).to_contain_text("Compartilhar")
        expect(dlg.locator("#inst-ok")).to_have_text("Entendi")
        expect(dlg.locator(".modal-topo-x #inst-fechar")).to_have_attribute("aria-label","Fechar")
        dlg.locator("#inst-fechar").click()
        expect(dlg).not_to_be_visible()
        page.evaluate("anotarInstalacao.atualizar(true)")
        page.wait_for_timeout(800)
        expect(dlg).not_to_be_visible()
        page.evaluate("anotarInstalacao.atualizar(false); anotarInstalacao.atualizar(true)")
        expect(dlg).to_be_visible()
        page.keyboard.press("Escape")
        expect(dlg).not_to_be_visible()
        ctx.close()

        # Rascunhos, cópias recuperáveis e filas pendentes adiam o convite, sem qualquer gravação.
        key = "anotar-registro-v2:42:1"
        exemplos = [
            {key: [{"chave":"qa"}]},
            {key: [], key+":fluxo": {"ref":"","ruaFixa":"Rua Fictícia"}},
            {key+":descartado": {"contexto":key,"expira":9999999999999,"itens":[{"chave":"qa"}],"fluxo":{}}},
            {"fila": [{"chave":"qa","erro":"Pendente"}]},
            {"anotar-nc:conta:1:42:fila":[{"lista":1,"casa":2}]},
            {"anotar-nc:publico:abcdef:fila":[{"lista":1,"casa":2}]}
        ]
        ctx, page, dlg = abrir(IOS)
        for exemplo in exemplos:
            page.evaluate("""valores => {
                localStorage.clear();
                for(const [k,v] of Object.entries(valores)) localStorage.setItem(k,JSON.stringify(v));
                anotarInstalacao.atualizar(false); anotarInstalacao.atualizar(true);
            }""", exemplo)
            page.wait_for_timeout(800)
            expect(dlg).not_to_be_visible()
            assert page.evaluate("""() => Object.fromEntries(Object.keys(localStorage)
                .map(k=>[k,JSON.parse(localStorage.getItem(k))]))""") == exemplo
        # Filas vazias e rascunhos expirados/fluxos antigos não devem bloquear uma nova entrada.
        vazios = {
            key: [], key+":fluxo": {"ref":"anotacao-antiga","ruaFixa":"Antiga"},
            key+":descartado": {"contexto":key,"expira":1,"itens":[{"chave":"qa"}],"fluxo":{}},
            "fila": [], "anotar-nc:conta:1:42:fila": [],
            "anotar-registro-v2:43:1:fluxo": {"ref":"","territorio":"2","ruaFixa":"","ruaDigitada":"","numero":""}
        }
        page.evaluate("""valores => {
            localStorage.clear();
            for(const [k,v] of Object.entries(valores)) localStorage.setItem(k,JSON.stringify(v));
            anotarInstalacao.atualizar(true);
        }""", vazios)
        page.wait_for_timeout(800)
        expect(dlg).not_to_be_visible() # a entrada atual foi adiada
        page.evaluate("anotarInstalacao.atualizar(false); anotarInstalacao.atualizar(true)")
        expect(dlg).to_be_visible()
        assert page.evaluate("""() => Object.fromEntries(Object.keys(localStorage)
            .map(k=>[k,JSON.parse(localStorage.getItem(k))]))""") == vazios
        ctx.close()

        # Android: chamada nativa só após tocar no botão, nunca automaticamente; instalação suprime o modal.
        ctx, page, dlg = abrir(ANDROID)
        page.evaluate("""window.chamadas=0; const e = new Event('beforeinstallprompt',{cancelable:true});
            e.prompt=()=>{window.chamadas++; return Promise.resolve()}; window.dispatchEvent(e);
            anotarInstalacao.atualizar(true)""")
        expect(dlg).to_be_visible()
        expect(dlg.locator("#inst-ok")).to_have_text("Adicionar à tela inicial")
        assert page.evaluate("window.chamadas") == 0
        dlg.locator("#inst-ok").click()
        assert page.evaluate("window.chamadas") == 1
        expect(dlg).not_to_be_visible()
        page.evaluate("window.dispatchEvent(new Event('appinstalled')); anotarInstalacao.atualizar(false); anotarInstalacao.atualizar(true)")
        page.wait_for_timeout(800)
        expect(dlg).not_to_be_visible()
        ctx.close()

        # Android sem prompt: ensina manualmente, sem fingir instalação nativa.
        ctx, page, dlg = abrir(ANDROID)
        page.evaluate("anotarInstalacao.atualizar(true)")
        expect(dlg).to_be_visible()
        expect(dlg.locator("#inst-txt")).to_contain_text("menu do navegador")
        expect(dlg.locator("#inst-ok")).to_have_text("Entendi")
        ctx.close()

        # App instalado sem GPS pendente e desktop não são interrompidos.
        for ua, instalado in [(IOS,True),(ANDROID,True),(DESKTOP,False)]:
            ctx, page, dlg = abrir(ua, instalado)
            page.evaluate("anotarInstalacao.atualizar(true)")
            page.wait_for_timeout(850)
            expect(dlg).not_to_be_visible()
            ctx.close()
        # Embedded browsers now show safe specific guidance, rather than showing nothing.
        ctx,page,dlg=abrir(IOS+" Instagram")
        page.evaluate("anotarInstalacao.atualizar(true)")
        expect(dlg).to_be_visible()
        expect(dlg.locator("#inst-txt")).to_contain_text("Safari")
        dlg.locator("#inst-ok").click()
        expect(dlg).not_to_be_visible()
        ctx.close()
        # Installation and GPS appear independently; no native geo request without a click.
        for ua,instalado in [(IOS,False),(ANDROID,True),(ANDROID+" WhatsApp",False)]:
            ctx,page,dlg=abrir(ua,instalado)
            page.evaluate("""() => {
                window.geoChamadas=0;
                Object.defineProperty(navigator,'permissions',{value:{query:()=>Promise.resolve({state:'prompt'})},configurable:true});
                Object.defineProperty(navigator,'geolocation',{value:{getCurrentPosition:(ok)=>{window.geoChamadas++;ok({coords:{latitude:12,longitude:34}})}},configurable:true});
                anotarInstalacao.atualizar(true,true);
            }""")
            expect(dlg).to_be_visible()
            expect(dlg.locator("#inst-gps")).to_have_text("Permitir localização")
            assert page.evaluate("window.geoChamadas")==0
            if instalado:expect(dlg.locator("#inst-app")).not_to_be_visible()
            else:expect(dlg.locator("#inst-app")).to_be_visible()
            before=page.evaluate("Object.fromEntries(Object.entries(localStorage))")
            dlg.locator("#inst-gps").click()
            assert page.evaluate("window.geoChamadas")==1
            assert page.evaluate("Object.fromEntries(Object.entries(localStorage))")=={**before,"anotar-localizacao-orientada-v1":"1"}
            if not instalado:
                expect(dlg.locator("#inst-localizacao")).not_to_be_visible()
                dlg.locator("#inst-ok").click()
            expect(dlg).not_to_be_visible()
            ctx.close()
        # iOS may report prompt or omit the Permissions API after resuming.
        # A previously accepted onboarding must not ask again, even across a real reload.
        for estado in ("prompt","indisponivel"):
            ctx,page,dlg=abrir(IOS,True)
            def simular_geo():
                page.evaluate("""estado=>{
                    window.geoChamadas=0;
                    Object.defineProperty(navigator,'standalone',{get:()=>true,configurable:true});
                    Object.defineProperty(navigator,'permissions',{value:estado==='indisponivel'?undefined:{query:()=>Promise.resolve({state:'prompt'})},configurable:true});
                    Object.defineProperty(navigator,'geolocation',{value:{getCurrentPosition:(ok)=>{window.geoChamadas++;ok({coords:{latitude:12,longitude:34}})}},configurable:true});
                }""",estado)
            simular_geo()
            page.evaluate("anotarInstalacao.atualizar(true,true)")
            expect(dlg).to_be_visible()
            dlg.locator("#inst-gps").click()
            expect(dlg).not_to_be_visible()
            assert page.evaluate("geoChamadas")==1
            for _ in range(2):
                page.evaluate("""window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));document.dispatchEvent(new Event('visibilitychange'));""")
                page.wait_for_timeout(800)
                expect(dlg).not_to_be_visible()
            page.reload()
            simular_geo()
            page.add_script_tag(content=helpers + "\nfunction fecharAnimado(dlg){dlg.close();}")
            page.add_script_tag(content=module)
            page.evaluate("anotarInstalacao.atualizar(true,true)")
            page.wait_for_timeout(900)
            expect(dlg).not_to_be_visible()
            assert page.evaluate("geoChamadas")==0
            assert page.evaluate("Object.fromEntries(Object.entries(localStorage))")=={"anotar-localizacao-orientada-v1":"1"}
            page.evaluate("anotarInstalacao.atualizar(false);anotarInstalacao.atualizar(true,true)")
            page.wait_for_timeout(800)
            expect(dlg).not_to_be_visible()
            # The pin still makes its own deliberate permission request.
            page.evaluate("navigator.geolocation.getCurrentPosition(()=>anotarInstalacao.localizacaoConcedida())")
            assert page.evaluate("geoChamadas")==1
            ctx.close()
        # Dismissal is remembered too, so a refusal doesn't become a recurring modal.
        ctx,page,dlg=abrir(IOS,True)
        page.evaluate("Object.defineProperty(navigator,'permissions',{value:{query:()=>Promise.resolve({state:'prompt'})},configurable:true});anotarInstalacao.atualizar(true,true)")
        expect(dlg).to_be_visible();dlg.locator("#inst-fechar").click()
        page.evaluate("anotarInstalacao.atualizar(false);anotarInstalacao.atualizar(true,true);window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}))")
        page.wait_for_timeout(900);expect(dlg).not_to_be_visible()
        assert page.evaluate("localStorage.getItem('anotar-localizacao-orientada-v1')")=="1"
        ctx.close()
        # An already granted permission suppresses the GPS request when installed.
        ctx,page,dlg=abrir(IOS,True)
        page.evaluate("""Object.defineProperty(navigator,'permissions',{value:{query:()=>Promise.resolve({state:'granted'})},configurable:true}); anotarInstalacao.atualizar(true,true)""")
        page.wait_for_timeout(900);expect(dlg).not_to_be_visible();ctx.close()
        # Denial stays actionable, without repeated automatic requests.
        ctx,page,dlg=abrir(ANDROID,True)
        page.evaluate("""window.geoChamadas=0;Object.defineProperty(navigator,'permissions',{value:{query:()=>Promise.resolve({state:'denied'})},configurable:true});Object.defineProperty(navigator,'geolocation',{value:{getCurrentPosition:(ok,erro)=>{geoChamadas++;erro({code:1})}},configurable:true});anotarInstalacao.atualizar(true,true)""")
        expect(dlg).to_be_visible();expect(dlg.locator("#inst-loc-txt")).to_contain_text("bloqueada")
        assert page.evaluate("geoChamadas")==0
        dlg.locator("#inst-gps").click();expect(dlg.locator("#inst-loc-txt")).to_contain_text("bloqueada")
        assert page.evaluate("geoChamadas")==1
        dlg.locator("#inst-fechar").click();expect(dlg).not_to_be_visible()
        page.evaluate("anotarInstalacao.atualizar(true,true)");page.wait_for_timeout(900);expect(dlg).not_to_be_visible()
        ctx.close()
        browser.close()
    print("ANOTAR_INSTALAR_IOS_ANDROID_STANDALONE_PROXIMA_ENTRADA_OK")
    print("ANOTAR_LOCALIZACAO_PRIMEIRO_ACESSO_SEM_GRAVACAO_OK")

def run_integracao():
    import os
    from tempfile import TemporaryDirectory
    from threading import Thread
    from werkzeug.serving import make_server
    with TemporaryDirectory(prefix="anotar-instalar-") as t:
        os.environ["DB_PATH"] = str(Path(t) / "isolada.db")
        import app
        app.salvar_usuario("Publicador Teste PWA", "", "1234", "publicador", 1)
        srv = make_server("127.0.0.1", 0, app.app, threaded=True)
        Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_port}"
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge", headless=True)
                ctx = browser.new_context(user_agent=IOS, viewport={"width":390,"height":844}, has_touch=True)
                page = ctx.new_page()
                page.goto(url)
                dlg = page.locator("#instalar")
                expect(page.locator("#login")).to_be_visible()
                page.wait_for_timeout(900)
                expect(dlg).not_to_be_visible()
                # A instalação é sugerida após autenticação; não no formulário de entrada.
                page.locator("#l-nome").fill("Publicador Teste PWA")
                page.locator("#l-senha").fill("1234")
                page.locator("#login .send").click()
                expect(dlg).to_be_visible()
                dlg.locator("#inst-fechar").click()
                expect(dlg).not_to_be_visible()
                page.wait_for_timeout(800)
                expect(dlg).not_to_be_visible()
                page.reload()
                expect(dlg).to_be_visible()
                dlg.locator("#inst-ok").click()
                expect(dlg).not_to_be_visible()
                ctx.close()
                # Usuário abriu pelo ícone instalado: autenticar e não sugerir.
                ctx = browser.new_context(user_agent=IOS, viewport={"width":390,"height":844}, has_touch=True)
                ctx.add_init_script("Object.defineProperty(navigator,'standalone',{get:()=>true})")
                page = ctx.new_page()
                assert page.request.post(url+"/api/entrar", data={"nome":"Publicador Teste PWA","senha":"1234"}).ok
                page.goto(url)
                expect(page.locator("#conta")).to_be_visible()
                page.wait_for_timeout(900)
                expect(page.locator("#instalar")).not_to_be_visible()
                ctx.close()
                browser.close()
        finally:
            srv.shutdown()
    print("ANOTAR_INSTALAR_INTEGRACAO_LOGIN_REABERTURA_OK")

if __name__ == "__main__":
    run()
    run_integracao()
