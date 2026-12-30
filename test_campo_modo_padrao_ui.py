"""Campo: new outings use territory by default; pair-only remains available."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright, expect

with TemporaryDirectory(prefix="anotar-modo-padrao-") as td:
    os.environ["DB_PATH"] = str(Path(td) / "qa.sqlite")
    import app
    app.salvar_usuario("Master QA", "", "1234", "master", 1)
    app.salvar_usuario("Dirigente QA", "", "1234", "dirigente", 1)
    srv = make_server("127.0.0.1", 0, app.app, threaded=True)
    Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="msedge", headless=True)
            for width in (320, 390, 1024):
                for piloto in (False, True):
                    ctx = browser.new_context(viewport={"width": width, "height": 844}, service_workers="block")
                    nome = "Master QA" if piloto else "Dirigente QA"
                    assert ctx.request.post(url + "/api/entrar", data={"nome": nome, "senha": "1234"}).ok
                    pg = ctx.new_page()
                    pg.set_default_timeout(15000)
                    erros = []
                    pg.on("pageerror", lambda err: erros.append(str(err)))
                    pg.goto(url + ("/#/designacao-piloto" if piloto else "/#/designacao"))
                    if not piloto:
                        pg.locator("#des-gerenciar").click()
                        pg.locator("#des-iniciar").click()
                    passos = pg.locator(".des-piloto-etapas")
                    passos.get_by_role("button", name="Organizar", exact=True).click()
                    territorio = pg.get_by_role("button", name="Duplas com território")
                    pares = pg.get_by_role("button", name="Somente duplas")
                    expect(territorio).to_have_attribute("aria-pressed", "true")
                    expect(pares).to_have_attribute("aria-pressed", "false")
                    expect(pg.get_by_label("Limite de pares")).to_be_visible()
                    expect(pg.get_by_label("Limite de pares")).to_have_value("2")
                    pares.click()
                    expect(pares).to_have_attribute("aria-pressed", "true")
                    expect(pg.get_by_label("Limite de pares")).not_to_be_visible()
                    passos.get_by_role("button", name="Presença", exact=True).click()
                    passos.get_by_role("button", name="Organizar", exact=True).click()
                    expect(pares).to_have_attribute("aria-pressed", "true")
                    territorio.click()
                    expect(pg.get_by_label("Limite de pares")).to_be_visible()
                    assert not erros, erros
                    assert pg.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                    if not piloto:
                        d = ctx.request.get(url + "/api/saidas/designacao").json()
                        assert ctx.request.post(url + "/api/saidas/designacao", data={"acao": "encerrar", "id": d["id"], "rev": d["rev"]}).ok
                    ctx.close()
            browser.close()
    finally:
        srv.shutdown()
print("CAMPO_TERRITORIO_PADRAO_LIMITE_DE_PARES_320_390_1024_OK")
