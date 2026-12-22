"""Dashboard cards: isolated records and the real Master UI."""
import os
import re
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server


def run():
    with TemporaryDirectory(prefix="anotar-dashboard-") as tmp:
        os.environ["DB_PATH"] = str(Path(tmp) / "isolado.db")
        import app

        data = app.hoje_pt()
        if not app.CAMPANHA_INICIO <= data <= app.CAMPANHA_FIM:
            data = "2026-12-21"
            app.hoje_pt = lambda: data
        users = [
            ("Master Dashboard QA", "master", ""),
            ("Local Dashboard QA", "publicador", "sarandi"),
            ("Convidado Dashboard QA", "publicador", "fora"),
        ]
        clients = []
        for nome, tipo, vinculo in users:
            assert app.salvar_usuario(nome, "", "9876", tipo, 1)
            client = app.app.test_client()
            assert client.post("/api/entrar", json={"nome": nome, "senha": "9876"}).status_code == 200
            uid=client.get("/api/eu").json["id"]
            with closing(app.db()) as c, c:
                c.execute("UPDATE usuarios SET vinculo=? WHERE id=?", (vinculo, uid))
            clients.append(client)

        master, local, convidado = clients
        exemplo = {"data": data, "endereco": "Rua Sintética Dashboard", "territorio": "4"}
        for cli, numero, hora, resultado in [(local, "25", "09:00", "nc"), (convidado, "25", "09:15", "conversa"),
                                               (convidado, "26", "09:30", "eb"), (master, "27", "09:45", "nao_visitar"), (local, "28", "10:00", "re")]:
            dados = {"contato": "Nome Privado Fictício", "contato_tel": "51999999999",
                     "consentiu": True, "obs": "Observação Privada Fictícia"} if resultado in ("eb","re") else ({"obs": "Motivo de teste"} if resultado=="nao_visitar" else {})
            r = cli.post("/api/visitas", json={**exemplo, **dados, "numero": numero, "hora": hora,
                                               "resultado": resultado, "estudo_aceito": resultado == "eb"})
            assert r.status_code == 201, r.json

        r = master.get(f"/api/dashboard?de={data}&ate={data}&territorio=4")
        assert r.status_code == 200, r.json
        resumo = r.json["resumo"]
        assert {k: resumo[k] for k in ("aceitos","interesses","participantes","voluntarios","convidados","sem_vinculo","nc","nao_visitar","enderecos","tentativas")} == {
            "aceitos":1,"interesses":1,"participantes":3,"voluntarios":1,"convidados":1,"sem_vinculo":1,"nc":1,"nao_visitar":1,"enderecos":4,"tentativas":5
        }, resumo
        query = f"/api/dashboard?de={data}&ate={data}&territorio=4"
        for k in app.DASH_CARDS:
            resp = master.get(query + "&detalhe=" + k)
            assert resp.status_code == 200 and resp.headers.get("Cache-Control") == "no-store"
            detalhe = resp.json
            assert detalhe["total"] == resumo[k] == len(detalhe["itens"]), (k, detalhe)
            assert all(x["titulo"] for x in detalhe["itens"])
            assert all(segredo not in resp.get_data(as_text=True) for segredo in
                       ("51999999999", '"contato":', '"obs":'))
            if k not in ("aceitos", "interesses"):
                assert "Privad" not in resp.get_data(as_text=True)
            if k != "nao_visitar":
                assert "Motivo de teste" not in resp.get_data(as_text=True)
        assert master.get(query+"&detalhe=nc").json["itens"][0]["resultado"] == "Não em casa"
        estudo = master.get(query+"&detalhe=aceitos").json["itens"][0]
        interesse = master.get(query+"&detalhe=interesses").json["itens"][0]
        assert estudo["titulo"].endswith(", 26") and estudo["resultado"] == "Estudo" and estudo["publicador"].casefold() == "convidado dashboard qa"
        assert interesse["titulo"].endswith(", 28") and interesse["resultado"] == "Revisita" and interesse["publicador"].casefold() == "local dashboard qa"
        assert estudo["morador"] == interesse["morador"] == "Nome Privado Fictício"
        assert estudo["vinculo"] != interesse["vinculo"]
        assert master.get(query+"&detalhe=nao_visitar").json["itens"][0]["motivo"] == "Motivo de teste"
        assert master.get(query+"&detalhe=convidados").json["itens"][0]["quantidade"] == 2
        assert master.get(query+"&detalhe=nao_visitar").json["itens"][0]["titulo"].endswith(", 27")
        assert local.get("/api/dashboard").status_code == 403
        assert local.get(query+"&detalhe=nc").status_code == 403
        assert app.app.test_client().get(query+"&detalhe=nc").status_code == 401
        assert master.get(query+"&detalhe=teste").status_code == 400
        assert master.get(query+"&detalhe=nc&offset=-1").status_code == 400
        # A segunda página deve trazer apenas o que faltou, excluindo um teste já retirado.
        with closing(app.db()) as c,c:
            origem=c.execute("SELECT id FROM visitas WHERE territorio='4' AND resultado='nc'").fetchone()["id"]
            for i in range(27):
                ultima=c.execute("""
                    INSERT INTO visitas (data, hora, nome, endereco, numero, territorio, resultado, falou, visita, usuario_id, congregacao_id)
                    SELECT data, '10:00', nome, endereco, ?, '9', 'nc', 0, 1, usuario_id, congregacao_id FROM visitas WHERE id=?
                """,(str(200+i),origem)).lastrowid
        fora = master.post(f"/api/visitas/{ultima}/excluir",json={"motivo":"Registro de teste"})
        assert fora.status_code==200,fora.json
        pag=f"/api/dashboard?de={data}&ate={data}&territorio=9&detalhe=nc"
        p1=master.get(pag).json
        p2=master.get(pag+"&offset=25").json
        assert (p1["total"],len(p1["itens"]),p1["proximo"])==(26,25,25)
        assert (p2["total"],len(p2["itens"]),p2["proximo"])==(26,1,None)
        assert not {x["titulo"] for x in p1["itens"]}&{x["titulo"] for x in p2["itens"]}
        assert all(not x["titulo"].endswith(", 226") for x in p1["itens"]+p2["itens"])
        with closing(app.db()) as c,c:
            outra=c.execute("INSERT INTO congregacoes (nome,chave_nome,criado) VALUES ('Congregação Isolada QA','congregacao isolada qa',0)").lastrowid
        assert app.salvar_usuario("Publicador Isolado QA", "", "9876", "publicador", outra)
        isolado=app.app.test_client()
        assert isolado.post("/api/entrar",json={"nome":"Publicador Isolado QA","senha":"9876"}).status_code==200
        registro=isolado.post("/api/visitas",json={**exemplo,"endereco":"Rua Outra Congregação QA","numero":"777","hora":"09:00","resultado":"nc"})
        assert registro.status_code==201,registro.json
        assert not any(u["congregacao"] and u["congregacao"]["id"]==outra for u in master.get("/api/usuarios?escopo=atual").json)
        assert master.get(f"/api/dashboard?escopo=atual&cong={outra}&de={data}&ate={data}").status_code==409
        assert master.post("/api/congregacao/selecionar",json={"id":outra}).status_code==200
        apenas=master.get("/api/usuarios?escopo=atual").json
        assert [u["congregacao"]["id"] for u in apenas if u["congregacao"]]==[outra]
        outro=master.get(f"/api/dashboard?escopo=atual&de={data}&ate={data}&detalhe=tentativas").json
        assert outro["total"]==1 and outro["itens"][0]["titulo"].endswith(", 777")
        assert master.post("/api/congregacao/selecionar",json={"id":1}).status_code==200
        mes_nc=app.datetime.now(app.timezone(app.timedelta(hours=-3))).date().isoformat()[:8]
        with closing(app.db()) as c,c:
            c.execute("UPDATE usuarios SET chegada=?, saida=? WHERE id=?",
                      (mes_nc+"03",mes_nc+"07",convidado.get("/api/eu").json["id"]))
        srv = make_server("127.0.0.1", 0, app.app, threaded=True)
        t = Thread(target=srv.serve_forever, daemon=True)
        t.start()
        url = "http://127.0.0.1:" + str(srv.server_port)
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="msedge",headless=True)
                for w in [320, 1024]:
                    ctx = browser.new_context(viewport={"width":w,"height":670},is_mobile=w==320,has_touch=w==320)
                    p = ctx.new_page(); p.set_default_timeout(6500)
                    erros=[]; p.on("pageerror",lambda e:erros.append(str(e)))
                    assert p.request.post(url+"/api/entrar",data={"nome":users[0][0],"senha":"9876"}).ok
                    p.goto(url)
                    p.locator("#tab-mais").click()
                    p.locator('#mais-abas [data-p="dashboard"]').click()
                    expect(p.locator("#dashboard")).to_be_visible()
                    expect(p.locator("#d-de, #d-ate, #d-cong")).to_have_count(0)
                    atalhos=p.locator(".dash-atalhos button")
                    assert atalhos.all_text_contents()==["Hoje","Ontem","Semana","Campanha"]
                    assert atalhos.evaluate_all("bs=>bs.every(b=>Math.abs(b.getBoundingClientRect().top-bs[0].getBoundingClientRect().top)<1&&b.scrollWidth<=b.clientWidth+1)")
                    ontem=(date.fromisoformat(data)-timedelta(days=1)).isoformat()
                    with p.expect_response(lambda r:"/api/dashboard?" in r.url and "de="+ontem in r.url and "ate="+ontem in r.url) as ontem_resp:
                        p.locator("#d-ontem").click()
                    assert ontem_resp.value.ok
                    semana=(date.fromisoformat(data)-timedelta(days=6)).isoformat()
                    with p.expect_response(lambda r:"/api/dashboard?" in r.url and "de="+semana in r.url and "ate="+data in r.url) as semana_resp:
                        p.locator("#d-semana").click()
                    assert semana_resp.value.ok
                    p.locator("#d-hoje").click()
                    if w==320:
                        cal=p.locator("#d-periodo")
                        cal.locator("summary").tap()
                        inicio=data[:8]+"01"
                        with p.expect_response(lambda r:"/api/dashboard?" in r.url and "de="+inicio in r.url and "ate="+data in r.url) as intervalo:
                            cal.locator(f'button[data-dia="{inicio}"]').tap()
                            expect(cal.locator("#d-cal-orienta")).to_contain_text("último dia")
                            cal.locator(f'button[data-dia="{data}"]').tap()
                        assert intervalo.value.ok
                        expect(cal).not_to_have_attribute("open","")
                        p.locator("#d-campanha").tap()
                        expect(cal.locator("summary")).to_have_css("white-space","nowrap")
                        assert cal.locator("summary").evaluate("e => e.scrollWidth <= e.clientWidth")
                        p.locator("#d-hoje").tap()
                    with p.expect_response(lambda r:"/api/dashboard?" in r.url and "territorio=4" in r.url) as resposta:
                        p.locator("#d-terr").select_option("4")
                    assert resposta.value.ok
                    botoes = p.locator("#d-cards button")
                    expect(botoes).to_have_count(13)
                    cores = {
                        "Estudos": "rgb(229, 244, 232)",
                        "Pessoas interessadas": "rgb(230, 240, 251)",
                        "Casas contatadas": "rgb(230, 240, 251)",
                        "Revisitas": "rgb(230, 240, 251)",
                        "Não em casa": "rgb(255, 241, 224)",
                        "Pediu para não receber visitas": "rgb(253, 236, 234)",
                    }
                    for nome_card, cor in cores.items():
                        card=botoes.filter(has=p.get_by_text(nome_card,exact=True))
                        expect(card).to_have_css("background-color",cor)
                    for nome_card in ("Casas visitadas", "Voluntários", "Tentativas"):
                        card=botoes.filter(has=p.get_by_text(nome_card,exact=True))
                        assert card.get_attribute("data-tom") is None
                    expect(botoes.filter(has_text="Não em casa").locator("b")).to_have_text("1")
                    m=p.locator("#d-detalhe")
                    definicoes = [
                        ("Estudos","Não é o total de sessões",resumo["aceitos"]),
                        ("Pessoas interessadas","marcados como Revisita",resumo["interesses"]),
                        ("Pessoas que trabalharam","Cada pessoa conta uma vez",resumo["participantes"]),
                        ("Voluntários","vínculo de voluntário local",resumo["voluntarios"]),
                        ("Convidados","vínculo de convidado de fora",resumo["convidados"]),
                        ("Sem vínculo informado","sem vínculo de voluntário",resumo["sem_vinculo"]),
                        ("Casas visitadas","ao menos uma tentativa",resumo["enderecos"]),
                        ("Casas contatadas","pelo menos um atendimento",resumo["contatadas"]),
                        ("Tentativas","contam duas vezes",resumo["tentativas"]),
                        ("Visitas iniciais","não foram classificados como revisita",resumo["visitas"]),
                        ("Revisitas","visitas posteriores",resumo["revisitas"]),
                        ("Não em casa","inclusive quando houve atendimento depois",resumo["nc"]),
                        ("Pediu para não receber visitas","Conta cada registro",resumo["nao_visitar"]),
                    ]
                    for i,(titulo,trecho,total) in enumerate(definicoes):
                        b=botoes.nth(i)
                        if w==320: b.tap()
                        else: b.press("Enter")
                        expect(m.get_by_role("heading",name=titulo,exact=True)).to_be_visible()
                        expect(m.locator("#d-detalhe-texto")).to_contain_text(trecho)
                        expect(m.locator(".dash-modal-escopo")).to_contain_text("Território 4")
                        expect(m.locator(".dash-modal-total")).to_have_text(str(total))
                        expect(m.locator(".dash-detalhe-lista li")).to_have_count(total)
                        if titulo == "Convidados":
                            expect(m.locator(".dash-detalhe-lista")).to_contain_text("2 tentativas")
                        if titulo == "Não em casa":
                            expect(m.locator(".dash-detalhe-lista")).to_contain_text("Rua Sintética Dashboard, 25")
                        if titulo == "Estudos":
                            expect(m.locator(".dash-detalhe-lista")).to_contain_text("Rua Sintética Dashboard, 26")
                        if titulo == "Estudos":
                            expect(m.locator(".dash-detalhe-lista")).to_contain_text("Morador: Nome Privado Fictício")
                            expect(m.locator(".dash-detalhe-lista")).to_contain_text("Publicador: Convidado Dashboard")
                        if titulo == "Pessoas interessadas":
                            expect(m.locator(".dash-detalhe-lista")).to_contain_text("Rua Sintética Dashboard, 28")
                        if titulo == "Pediu para não receber visitas":
                            expect(m.locator(".dash-detalhe-lista")).to_contain_text("Motivo: Motivo de teste")
                        expect(m).not_to_contain_text("Congregação Sarandi")
                        x=m.get_by_role("button",name="Fechar")
                        expect(x).to_have_css("outline-style","none")
                        expect(x).to_be_in_viewport()
                        assert x.evaluate("e=>getComputedStyle(e).borderTopWidth==='0px'")
                        if w==320: x.tap()
                        else: p.keyboard.press("Escape")
                        expect(m).to_be_hidden()
                        expect(b).to_be_focused()
                    if w==320:
                        p.locator("#d-terr").select_option("9")
                        nc=botoes.filter(has_text="Não em casa")
                        expect(nc.locator("b")).to_have_text("26")
                        nc.tap()
                        expect(m.locator(".dash-detalhe-lista li")).to_have_count(25)
                        m.get_by_role("button",name="Ver mais").tap()
                        expect(m.locator(".dash-detalhe-lista li")).to_have_count(26)
                        expect(m.get_by_role("button",name="Ver mais")).to_be_hidden()
                        m.get_by_role("button",name="Fechar").tap()
                    if w==320:
                        p.get_by_role("button",name="Não em Casa",exact=True).tap()
                        cal=p.locator("#nc-datas")
                        expect(cal).to_be_visible()
                        lista=p.locator(".nc-lista-presentes")
                        local_nc=lista.get_by_role("checkbox",name=re.compile("Local Dashboard",re.I))
                        expect(local_nc).to_be_visible()
                        local_nc.check()
                        cal.locator("summary").tap()
                        cal.locator(f'[data-dia="{mes_nc}02"]').tap()
                        expect(cal.get_by_text("Agora toque no último dia.")).to_be_visible()
                        assert cal.evaluate("e=>e.open")
                        cal.locator(f'[data-dia="{mes_nc}04"]').tap()
                        expect(cal.locator("summary")).to_have_text(re.compile(r"^02/.* a 04/"))
                        expect(lista.get_by_text("Convidado Dashboard",exact=False)).to_be_visible()
                        expect(local_nc).to_be_checked()
                        cal.locator("summary").tap()
                        cal.locator(f'[data-dia="{mes_nc}08"]').tap()
                        cal.locator(f'[data-dia="{mes_nc}08"]').tap()
                        expect(cal.locator("summary")).to_have_text(re.compile(r"^Dia 08/"))
                        expect(lista.get_by_text("Convidado Dashboard",exact=False)).to_have_count(1)
                        expect(lista.get_by_text("Convidado Dashboard",exact=False)).to_be_hidden()
                        expect(local_nc).to_be_checked()
                        cal.locator("summary").tap()
                        cal.get_by_role("button",name="Todas as datas").tap()
                        expect(lista.get_by_text("Convidado Dashboard",exact=False)).to_be_visible()
                    assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    assert not erros, erros
                    if w==1024:
                        with p.expect_navigation():
                            p.locator("#cong-sel").select_option(str(outra))
                        expect(p.locator("#cong-sel")).to_have_value(str(outra))
                        p.locator("#tab-mais").click()
                        p.locator('#mais-abas [data-p="usuarios"]').click()
                        expect(p.locator("#usuarios-lista")).to_contain_text("Publicador Isolado")
                        expect(p.locator("#usuarios-lista")).not_to_contain_text("Local Dashboard")
                        expect(p.locator("#fu-cong")).to_have_count(0)
                        p.locator("#tab-mais").click()
                        p.locator('#mais-abas [data-p="dashboard"]').click()
                        card=p.locator("#d-cards button").filter(has=p.get_by_text("Tentativas",exact=True))
                        expect(card.locator("b")).to_have_text("1")
                        card.click()
                        expect(m.locator(".dash-detalhe-lista")).to_contain_text("Outra Congregação")
                        expect(m).not_to_contain_text("Congregação Isolada QA")
                        p.keyboard.press("Escape")
                        expect(m).to_be_hidden()
                    ctx.close()
                browser.close()
        finally:
            srv.shutdown()
    print("DASHBOARD_CARDS_MASTER_320_1024_OK")


if __name__ == "__main__":
    run()
