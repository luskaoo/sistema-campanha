"""Testes funcionais do QR de primeiro acesso; sem rede e com banco descartável."""
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

API = "/api/ativacao-grupo"


def expect(response, status):
    assert response.status_code == status, (
        response.request.method, response.request.path, response.status_code, response.get_json()
    )
    return response.get_json()


def refused(response):
    assert 400 <= response.status_code < 500, (
        response.request.method, response.request.path, response.status_code, response.get_json()
    )


def run(browser=False):
    with TemporaryDirectory(prefix="anotar-qr-test-") as tmp:
        os.environ["DB_PATH"] = str(Path(tmp) / "isolado.db")
        os.environ["ANOTAR_PUBLIC_URL"] = "https://anotar.test"
        import app

        def login(nome, senha="1234"):
            cli = app.app.test_client()
            expect(cli.post("/api/entrar", json={"nome": nome, "senha": senha}), 200)
            return cli

        app.salvar_usuario("Master Teste QR", "", "1234", "master")
        app.salvar_usuario("Admin Teste QR", "", "1234", "admin", 1)
        app.salvar_usuario("Dirigente Teste QR", "", "1234", "dirigente", 1)
        app.salvar_usuario("Publicador Teste QR", "", "1234", "publicador", 1)
        with app.closing(app.db()) as c, c:
            beta = c.execute(
                "INSERT INTO congregacoes (nome,chave_nome,criado) VALUES (?,?,0)",
                ("Congregação QR Beta", "congregacao qr beta"),
            ).lastrowid
        master = login("Master Teste QR")
        an = app.app.test_client()

        def convite(nome, chegada="2027-01-04", saida="2027-01-06", *,
                    congregacao=1, tipo="publicador", vinculo="fora"):
            return expect(master.post("/api/convites", json={
                "nome": nome, "congregacao": congregacao, "tipo": tipo,
                "vinculo": vinculo, "chegada": chegada, "saida": saida,
            }), 201)

        alvo = convite("José Exemplo QR", saida="2027-01-05")
        outro = convite("Carla Exemplo QR", chegada="2027-01-05")
        convite("Fora Do Primeiro Dia QR", chegada="2027-01-06")
        convite("Outra Congregação QR", congregacao=beta)
        convite("Dirigente Pendente QR", tipo="dirigente")
        local = convite("Publicador Local QR", vinculo="")
        inativo = convite("Convidado Inativo QR")
        ativo = convite("Convidado Já Ativado QR")
        expect(app.app.test_client().post("/api/convite/aceitar", json={
            "token": ativo["token"], "senha": "4312", "confirmacao": "4312",
        }), 201)
        with app.closing(app.db()) as c, c:
            c.execute("UPDATE usuarios SET ativo=0 WHERE id=?", (inativo["id"],))
            # Mesmo com datas completas, o vínculo local não entra no lote de convidados.
            c.execute("UPDATE usuarios SET chegada=?, saida=? WHERE id=?",
                      ("2027-01-04", "2027-01-06", local["id"]))

        dia = {"congregacao_id": 1, "inicio": "2027-01-05"}
        voluntario = convite("Voluntario Local QR", chegada="", saida="", vinculo="sarandi")
        p_local = expect(master.post(API + "/prever", json={**dia, "vinculo":"sarandi"}), 200)
        assert p_local["participantes"] == [{"id":voluntario["id"], "nome":voluntario["nome"]}]
        assert expect(master.post(API + "/prever", json={**dia, "vinculo":"todos"}), 200)["total"] == 3
        assert expect(master.post(API + "/prever", json={**dia, "vinculo":"fora"}), 200)["total"] == 2
        expect(master.post(API + "/prever", json={**dia, "vinculo":"invalido"}), 400)
        assert expect(master.post(API + "/prever", json=dia), 200)["total"] == 2
        assert expect(master.post(API + "/prever", json={
            **dia, "inicio": "2027-01-04", "fim": "2027-01-06",
        }), 200)["total"] == 3
        assert expect(master.post(API + "/prever", json={
            **dia, "congregacao_id": beta,
        }), 200)["total"] == 1
        for ruim in (
            {**dia, "fim": "2027-01-03"}, {**dia, "inicio": "2027-02-30"},
            {**dia, "congregacao_id": 999999},
        ):
            refused(master.post(API + "/prever", json=ruim))

        with app.closing(app.db()) as c, c:
            c.execute("UPDATE usuarios SET privilegio=?, congregacao_origem=? WHERE id=?",
                      ("pioneiro", "Congregação Beta", alvo["id"]))
        filtro = {**dia, "nome":"jose", "origem":"congregacao beta", "privilegio":"pioneiro"}
        p = expect(master.post(API + "/prever", json=filtro), 200)
        assert p["total"] == 1 and p["participantes"] == [{"id":alvo["id"], "nome":alvo["nome"]}]
        assert expect(master.post(API + "/prever", json={**filtro,"privilegio":"servo"}), 200)["total"] == 0
        expect(master.post(API + "/prever", json={**filtro,"privilegio":"invalido"}), 400)
        expect(master.post(API, json={**filtro,"conferidos":[outro["id"]]}), 409)
        filtrado = expect(master.post(API, json={**filtro,"conferidos":[alvo["id"]]}), 201)
        with app.closing(app.db()) as c:
            rows = c.execute("SELECT usuario_id FROM ativacao_grupo_elegiveis WHERE grupo_id=?",
                             (filtrado["id"],)).fetchall()
            assert [r[0] for r in rows] == [alvo["id"]]
        expect(master.post(f"{API}/{filtrado['id']}/encerrar",json={}), 200)

        lote = expect(master.post(API, json=dia), 201)
        assert lote["total"] == 2 and lote["inicio"] == lote["fim"] == dia["inicio"]
        rota = API + "/" + str(lote["id"])
        url = urlsplit(lote["link"])
        assert url.path == "/ativacao" and not url.query and not url.username
        token = parse_qs(url.fragment)["grupo"][0]
        assert len(token) >= 32
        assert lote["id"] in [g["id"] for g in expect(master.get(API), 200)["grupos"]]

        for cli, esperado in ((an, 401), (login("Admin Teste QR"), 403),
                              (login("Dirigente Teste QR"), 403),
                              (login("Publicador Teste QR"), 403)):
            expect(cli.get(API), esperado)
            expect(cli.post(API + "/prever", json=dia), esperado)
            expect(cli.post(API, json=dia), esperado)
            expect(cli.get(rota), esperado)
            expect(cli.post(rota + "/liberar", json={"pedidos": [1]}), esperado)
            expect(cli.post(rota + "/encerrar", json={}), esperado)

        def solicitar(nome, cli=None, token_do_lote=token):
            if cli is None:
                cli = app.app.test_client()
            j = expect(cli.post(API + "/solicitar", json={"token": token_do_lote, "nome": nome}), 201)
            assert set(j) == {"pedido", "codigo"}, j
            assert len(j["pedido"]) >= 32 and re.fullmatch(r"[0-9]{6}", str(j["codigo"])), j
            return cli, {"token": token_do_lote, "pedido": j["pedido"] }, j["codigo"]

        def estado(cli, pedido, esperado):
            assert expect(cli.post(API + "/estado", json=pedido), 200)["estado"] == esperado

        # Uma conta cadastrada depois de projetar o QR só entra num lote novo.
        convite("Inclusão Posterior QR")
        candidato, pedido, codigo = solicitar("  JOSE   exemplo QR ")
        segundo, seg_pedido, seg_codigo = solicitar("Carla Exemplo QR")
        assert codigo != seg_codigo
        for nome in ("Sem Cadastro QR", "Fora Do Primeiro Dia QR", "Outra Congregação QR",
                     "Dirigente Pendente QR", "Publicador Local QR",
                     "Convidado Inativo QR", "Convidado Já Ativado QR", "Inclusão Posterior QR"):
            cli, payload, _ = solicitar(nome)
            estado(cli, payload, "aguardando")
        requisicoes = expect(master.get(rota), 200)["pedidos"]
        por_codigo = {str(x["codigo"]): x for x in requisicoes}
        assert set(por_codigo) == {str(codigo), str(seg_codigo)}, requisicoes
        assert por_codigo[str(codigo)]["nome"] == alvo["nome"]
        assert all(x["estado"] == "aguardando" for x in requisicoes)
        assert pedido["pedido"] not in repr(requisicoes), "Segredo do telefone não deve aparecer ao Master"
        estado(candidato, pedido, "aguardando")
        senha = {"senha": "0246", "confirmacao": "0246"}
        refused(candidato.post(API + "/finalizar", json={**pedido, **senha}))
        assert expect(master.post(rota + "/liberar", json={
            "pedidos": [por_codigo[str(codigo)]["id"]],
        }), 200)["total"] == 1
        estado(candidato, pedido, "liberado")
        estado(segundo, seg_pedido, "aguardando")
        for ruim in ({"senha": "abc", "confirmacao": "abc"}, {**senha, "confirmacao": "1234"}):
            refused(candidato.post(API + "/finalizar", json={**pedido, **ruim}))
        # Se outra conta estiver aberta no aparelho, o QR não a troca silenciosamente.
        expect(candidato.post("/api/entrar", json={"nome": "Publicador Teste QR", "senha": "1234"}), 200)
        expect(candidato.post(API + "/finalizar", json={**pedido, **senha}), 409)
        assert expect(candidato.get("/api/eu"), 200)["nome"] == "Publicador Teste Qr"
        expect(candidato.post("/api/sair", json={}), 200)
        expect(candidato.post(API + "/finalizar", json={
            **pedido, **senha, "tipo": "admin", "congregacao_id": beta,
        }), 201)
        eu = expect(candidato.get("/api/eu"), 200)
        assert eu["id"] == alvo["id"] and eu["tipo"] == "publicador" and eu["congregacao"]["id"] == 1
        refused(candidato.post(API + "/finalizar", json={**pedido, **senha}))
        expect(an.post("/api/convite/consultar", json={"token": alvo["token"]}), 410)
        estados = {str(x["codigo"]): x["estado"] for x in expect(master.get(rota), 200)["pedidos"]}
        assert estados[str(codigo)] == "concluido" and estados[str(seg_codigo)] == "aguardando"
        if browser:
            verificar_filtro_pendentes(app)
        assert expect(master.post(rota + "/liberar", json={
            "pedidos": [por_codigo[str(seg_codigo)]["id"]],
        }), 200)["total"] == 1
        estado(segundo, seg_pedido, "liberado")
        expect(master.post(rota + "/encerrar", json={}), 200)
        estado(segundo, seg_pedido, "encerrado")
        refused(segundo.post(API + "/finalizar", json={**seg_pedido, **senha}))
        refused(an.post(API + "/solicitar", json={"token": token, "nome": "Carla Exemplo QR"}))
        # O QR encerrado não invalidou o convite individual de quem não ativou.
        expect(an.post("/api/convite/consultar", json={"token": outro["token"]}), 200)

        expira = expect(master.post(API, json=dia), 201)
        token_expira = parse_qs(urlsplit(expira["link"]).fragment)["grupo"][0]
        assert expira["total"] == 2
        cli_expira, ped_expira, _ = solicitar("Carla Exemplo QR", token_do_lote=token_expira)
        extra, ped_extra, _ = solicitar("Inclusão Posterior QR", token_do_lote=token_expira)
        rota_expira = API + "/" + str(expira["id"])
        ids = [p["id"] for p in expect(master.get(rota_expira), 200)["pedidos"]]
        assert expect(master.post(rota_expira + "/liberar", json={"pedidos": ids}), 200)["total"] == 2
        estado(cli_expira, ped_expira, "liberado")
        estado(extra, ped_extra, "liberado")
        with patch("time.time", return_value=expira["expira"] + 2):
            estado(cli_expira, ped_expira, "encerrado")
            refused(cli_expira.post(API + "/finalizar", json={**ped_expira, **senha}))
        grupo_local = expect(master.post(API, json={**dia, "vinculo":"sarandi", "conferidos":[voluntario["id"]]}), 201)
        token_local = parse_qs(urlsplit(grupo_local["link"]).fragment)["grupo"][0]
        cli_local, ped_local, cod_local = solicitar(voluntario["nome"], token_do_lote=token_local)
        solicitar("Carla Exemplo QR", token_do_lote=token_local)
        rota_local = API + "/" + str(grupo_local["id"])
        pedidos_locais = expect(master.get(rota_local), 200)["pedidos"]
        assert len(pedidos_locais)==1 and pedidos_locais[0]["codigo"]==str(cod_local)
        expect(master.post(rota_local+"/liberar", json={"pedidos":[pedidos_locais[0]["id"]]}),200)
        expect(cli_local.post(API+"/finalizar", json={**ped_local, **senha}),201)
        assert expect(cli_local.get("/api/eu"),200)["id"]==voluntario["id"]
        assert expect(master.post(API+"/prever",json={**dia,"vinculo":"sarandi"}),200)["total"]==0
        print("ATIVACAO_GRUPO_VINCULO_OK")
        print("ATIVACAO_GRUPO_OK")


def verificar_filtro_pendentes(app):
    from threading import Thread
    from playwright.sync_api import sync_playwright, expect as check
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, app.app, threaded=True)
    Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(channel="msedge", headless=True)
            for w in (320,390,1024):
                ctx=b.new_context(viewport={"width":w,"height":850},is_mobile=w<400,has_touch=w<400)
                page=ctx.new_page(); page.set_default_timeout(8000)
                assert page.request.post(url+"/api/entrar",data={"nome":"Master Teste QR","senha":"1234"}).ok
                page.goto(url)
                page.locator("#tab-mais").click()
                page.locator('#mais-abas [data-p="usuarios"]').click()
                page.locator("#ag-abrir").click()
                page.locator("#ag-filtro-resumo").click()
                vinculo=page.locator("#ag-filtro-vinculo")
                check(vinculo).to_have_value("fora")
                vinculo.select_option("sarandi")
                check(vinculo).to_have_value("sarandi")
                vinculo.select_option("todos")
                check(vinculo).to_have_value("todos")
                page.locator("#ag-filtro-resumo").click()
                filtro=page.locator("#ag-so-pendentes")
                lista=page.locator("#ag-pedidos")
                check(filtro).to_be_checked()
                check(lista.locator("li")).to_have_count(1)
                check(lista).to_contain_text("Carla Exemplo")
                check(lista).not_to_contain_text("Cadastro ativado")
                item=lista.locator("input[data-pedido]")
                item.check()
                filtro.uncheck()
                check(lista.locator("li")).to_have_count(2)
                check(lista).to_contain_text("Cadastro ativado")
                check(item).to_be_checked()
                filtro.check()
                check(lista.locator("li")).to_have_count(1)
                check(item).to_be_checked()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                ctx.close()
            b.close()
        print("FILTRO_PENDENTES_320_390_1024_OK")
    finally:
        srv.shutdown()


if __name__ == "__main__":
    import sys
    run("--browser" in sys.argv)
