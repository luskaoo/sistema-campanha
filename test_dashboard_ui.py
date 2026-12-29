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
            if k not in ("aceitos", "interesses", "eb", "re"):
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
        # Mesmo publicador e mesmas duas casas em dois dias.
        ontem = (date.fromisoformat(data)-timedelta(days=1)).isoformat()
        exemplo6 = {**exemplo, "territorio":"6", "endereco":"Rua Reconciliação QA"}
        for dia, numero, res in [(ontem,"10","conversa"),(ontem,"20","re"),(data,"10","conversa")]:
            rr=local.post("/api/visitas",json={**exemplo6,"data":dia,"numero":numero,"hora":"09:00","resultado":res})
            assert rr.status_code==201,rr.json
        with closing(app.db()) as c:
            aid=c.execute("SELECT acomp_id FROM visitas WHERE territorio='6' AND numero='20'").fetchone()[0]
        retorno=local.post(f"/api/acompanhamentos/{aid}/retorno-campanha",json={"resultado":"aceitou","chave":"dashboard-reconciliacao-qa"})
        assert retorno.status_code==201,retorno.json
        q6=f"/api/dashboard?de={ontem}&ate={data}&territorio=6"
        d6=master.get(q6).json
        chaves=("nc","conversa","re","eb","nao_visitar","sem_interesse")
        assert d6["resumo"]["tentativas"]==4
        assert tuple(d6["resumo"][k] for k in chaves)==(0,2,1,1,0,0),d6
        assert d6["resumo"]["enderecos"]==d6["resumo"]["contatadas"]==2
        assert d6["resumo"]["sem_contato"]==0
        assert d6["resumo"]["participantes"]==d6["resumo"]["voluntarios"]==1
        assert d6["resumo"]["interesses"]==d6["resumo"]["aceitos"]==1
        for linha in d6["dias"]:
            assert sum(linha[k] for k in chaves)==linha["tentativas"]
        assert sum(d6["resumo"][k] for k in chaves)==d6["resumo"]["tentativas"]
        for k in ("conversa","re","eb","enderecos","contatadas"):
            assert master.get(q6+"&detalhe="+k).json["total"]==d6["resumo"][k]
        assert master.get(q6+"&detalhe=eb").json["itens"][0]["resultado"]=="Estudo"
        # Simula a representação de um aceite legado, sem a opção de retorno.
        with closing(app.db()) as c,c:
            c.execute("UPDATE visitas SET retorno_opcao='' WHERE id=?",(retorno.json["id"],))
        assert master.get(q6).json["resumo"]==d6["resumo"]
        with closing(app.db()) as c,c:
            c.execute("UPDATE visitas SET retorno_opcao='aceitou' WHERE id=?",(retorno.json["id"],))
        # Dois endereços que o Master já confirmou como um só.
        with closing(app.db()) as c,c:
            v=c.execute("SELECT id FROM visitas WHERE territorio='6' AND numero='10' ORDER BY id LIMIT 1").fetchone()[0]
            c.execute("UPDATE visitas SET card='qa-uniao-casa10' WHERE id=?",(v,))
            c.execute("UPDATE visitas SET card='qa-uniao-casa10',endereco='Rua Grafia Confirmada QA' WHERE territorio='6' AND numero='10' AND id<>?",(v,))
        assert master.get(q6).json["resumo"]["enderecos"]==2
        assert master.get(q6+"&detalhe=contatadas").json["total"]==2
        # Sem interesse é um resultado distinto, não uma solicitação de não visitar.
        exemplo7={**exemplo,"territorio":"7","endereco":"Rua Resultado Legado QA"}
        rr=local.post("/api/visitas",json={**exemplo7,"numero":"85","hora":"10:00","resultado":"re"})
        assert rr.status_code==201,rr.json
        with closing(app.db()) as c:
            aid7=c.execute("SELECT acomp_id FROM visitas WHERE territorio='7'").fetchone()[0]
        for res,cod in [("remarcar","dashboard-remarcar-qa"),("nao_agora","dashboard-sem-interesse-qa")]:
            rr=local.post(f"/api/acompanhamentos/{aid7}/retorno-campanha",json={"resultado":res,"chave":cod,"obs":"Observação teste"})
            assert rr.status_code==201,rr.json
        q7=f"/api/dashboard?de={data}&ate={data}&territorio=7"
        r7=master.get(q7).json["resumo"]
        assert r7["enderecos"]==1 and r7["tentativas"]==3
        assert tuple(r7[k] for k in chaves)==(0,0,2,0,0,1),r7
        assert r7["interesses"]==1 and r7["aceitos"]==0
        assert master.get(q7+"&detalhe=sem_interesse").json["total"]==1
        # Um endereço recebeu atendimento depois; outro teve duas ausências.
        exemplo8={**exemplo,"territorio":"8","endereco":"Rua Não Em Casa QA"}
        for dia, numero, res in [(ontem,"10","nc"),(data,"10","conversa"),(ontem,"20","nc"),(data,"20","nc")]:
            rr=local.post("/api/visitas",json={**exemplo8,"data":dia,"numero":numero,"hora":"10:30","resultado":res})
            assert rr.status_code==201,rr.json
        q8=f"/api/dashboard?de={ontem}&ate={data}&territorio=8"
        r8=master.get(q8).json["resumo"]
        assert (r8["enderecos"],r8["contatadas"],r8["sem_contato"],r8["nc"],r8["tentativas"])==(2,1,1,3,4),r8
        sem=master.get(q8+"&detalhe=sem_contato").json
        assert sem["total"]==1 and sem["itens"][0]["titulo"].endswith(", 20") and sem["itens"][0]["quantidade"]==2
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
                    p.locator("#d-terr").select_option("6")
                    expect(p.locator("#d-tabela tfoot [data-rot='Contatadas']")).to_have_text("2")
                    expect(p.locator("#d-tabela tfoot [data-rot='Visitadas']")).to_have_text("2")
                    expect(p.locator("#d-tabela tfoot [data-rot='Pessoas']")).to_have_text("1")
                    expect(p.locator("#d-tabela tfoot [data-rot='Publicadores locais']")).to_have_text("1")
                    expect(p.locator("#d-tabela tfoot [data-rot='Tentativas']")).to_have_text("4")
                    expect(p.locator("#d-tabela tfoot [data-rot='Atendeu']")).to_have_text("2")
                    expect(p.locator("#d-tabela tfoot [data-rot='Revisita']")).to_have_text("1")
                    expect(p.locator("#d-tabela tfoot [data-rot='Estudo']")).to_have_text("1")
                    for cls, cor in [("b-atendeu","rgb(230, 240, 251)"),("b-revisita","rgb(234, 220, 248)"),("b-estudo","rgb(229, 244, 232)")]:
                        expect(p.locator("#g-estudos ."+cls).last).to_have_css("background-color",cor)
                    p.locator("#d-terr").select_option("8")
                    expect(p.locator('[data-indicador="sem_contato"] b')).to_have_text("1")
                    expect(p.locator('[data-indicador="nc"] b')).to_have_text("3")
                    p.locator('[data-indicador="sem_contato"]').click()
                    expect(p.locator("#d-detalhe .dash-detalhe-lista li")).to_have_count(1)
                    expect(p.locator("#d-detalhe .dash-detalhe-lista")).to_contain_text("Rua Não Em Casa Qa, 20")
                    p.locator("#d-detalhe").get_by_role("button",name="Fechar").click()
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
                    expect(p.locator("#d-cards .dash-grupo")).to_have_count(4)
                    expect(botoes).to_have_count(17)
                    cores = {
                        "aceitos": "rgb(229, 244, 232)", "eb": "rgb(229, 244, 232)",
                        "conversa": "rgb(230, 240, 251)", "re": "rgb(234, 220, 248)",
                        "interesses": "rgb(234, 220, 248)", "contatadas": "rgb(230, 240, 251)",
                        "revisitas": "rgb(234, 220, 248)", "nc": "rgb(255, 241, 224)",
                        "sem_contato": "rgb(255, 241, 224)", "nao_visitar": "rgb(229, 244, 232)",
                    }
                    for k, cor in cores.items():
                        expect(p.locator(f'[data-indicador="{k}"]')).to_have_css("background-color",cor)
                    for k in ("enderecos", "voluntarios", "tentativas"):
                        assert p.locator(f'[data-indicador="{k}"]').get_attribute("data-tom") is None
                    expect(p.locator('[data-indicador="nc"] b')).to_have_text("1")
                    assert not p.locator('[data-grupo="tentativas"] details').evaluate("e=>e.open")
                    p.locator('[data-grupo="tentativas"] summary').click()
                    for grupo in p.locator("#d-cards .dash-grupo").all():
                        assert grupo.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                    m=p.locator("#d-detalhe")
                    definicoes = [
                        ("Estudos aceitos","Não é o total de sessões",resumo["aceitos"]),
                        ("Pessoas interessadas","marcados como Revisita",resumo["interesses"]),
                        ("Atendeu","sem contar revisitas",resumo["conversa"]),
                        ("Revisita","incluindo retorno remarcado",resumo["re"]),
                        ("Estudo","inclusive aceites no retorno",resumo["eb"]),
                        ("Pessoas que trabalharam","Cada pessoa conta uma vez",resumo["participantes"]),
                        ("Publicadores locais","com ou sem A2",resumo["voluntarios"]),
                        ("Convidados","vínculo de convidado de fora",resumo["convidados"]),
                        ("Sem vínculo informado","sem vínculo local",resumo["sem_vinculo"]),
                        ("Casas visitadas","ao menos uma tentativa",resumo["enderecos"]),
                        ("Casas contatadas","pelo menos um atendimento",resumo["contatadas"]),
                        ("Tentativas","contam duas vezes",resumo["tentativas"]),
                        ("Visitas iniciais","não foram classificados como revisita",resumo["visitas"]),
                        ("Retornos realizados","visitas posteriores",resumo["revisitas"]),
                        ("Não em casa","nenhum atendimento no período",resumo["sem_contato"]),
                        ("Tentativas de Não em casa","inclusive quando houve atendimento depois",resumo["nc"]),
                        ("Pediu para não receber visitas","Conta cada registro",resumo["nao_visitar"]),
                    ]
                    keys=("aceitos","interesses","conversa","re","eb","participantes","voluntarios","convidados","sem_vinculo","enderecos","contatadas","tentativas","visitas","revisitas","sem_contato","nc","nao_visitar")
                    for k,(titulo,trecho,total) in zip(keys,definicoes,strict=True):
                        b=p.locator(f'[data-indicador="{k}"]')
                        if w==320: b.tap()
                        else: b.press("Enter")
                        expect(m.get_by_role("heading",name=titulo,exact=True)).to_be_visible()
                        expect(m.locator("#d-detalhe-texto")).to_contain_text(trecho)
                        expect(m.locator(".dash-modal-escopo")).to_contain_text("Território 4")
                        expect(m.locator(".dash-modal-total")).to_have_text(str(total))
                        expect(m.locator(".dash-detalhe-lista li")).to_have_count(total)
                        if titulo == "Convidados":
                            expect(m.locator(".dash-detalhe-lista")).to_contain_text("2 tentativas")
                        if titulo == "Tentativas de Não em casa":
                            expect(m.locator(".dash-detalhe-lista")).to_contain_text("Rua Sintética Dashboard, 25")
                        if titulo in ("Estudos aceitos","Estudo"):
                            expect(m.locator(".dash-detalhe-lista")).to_contain_text("Rua Sintética Dashboard, 26")
                        if titulo in ("Estudos aceitos","Estudo"):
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
                        nc=p.locator('[data-indicador="nc"]')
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
                        p.locator("#tab-mais").click()
                        p.locator('#mais-abas [data-p="admin"]').click()
                        expect(p.locator("#admin #cong-sel")).to_be_visible()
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
