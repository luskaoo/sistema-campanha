import os
import tempfile
import threading
from datetime import date, timedelta

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
import app  # noqa: E402

c = app.app.test_client()
limite, app.muitos_envios = app.muitos_envios, lambda *a: False  # os testes enviam muito mais que 30 por minuto
app.salvar_usuario("Chefe Geral", "", "1111", "master")
assert c.post("/api/entrar", json={"nome": "  chefe  GERAL ", "senha": "1111"}).status_code == 200
ok = {"data": "2026-12-03", "hora": "14:30", "endereco": "  rUA  dOs   aNDRADAS ", "numero": "10", "falou": True, "visita": 2, "obs": "<b>x</b>"}

assert c.post("/api/visitas", json=ok).status_code == 201
assert c.post("/api/visitas", json={**ok, "data": "x"}).status_code == 400
for ruim in ("", "24:00", "9:30", "12h00"):
    assert c.post("/api/visitas", json={**ok, "hora": ruim}).status_code == 400, ruim
assert c.post("/api/visitas", json={k: v for k, v in ok.items() if k != "hora"}).status_code == 400
# registro offline da versão antiga (com "nomes" e sem hora) não se perde
assert c.post("/api/visitas", json={**{k: v for k, v in ok.items() if k != "hora"}, "nomes": ["x"]}).status_code == 201
assert c.post("/api/visitas", json={**ok, "falou": None}).status_code == 400
# data no futuro é recusada; amanhã passa (fuso do servidor)
assert c.post("/api/visitas", json={**ok, "data": "2099-01-01"}).status_code == 400
assert c.post("/api/visitas", json={**ok, "data": (date.today() + timedelta(days=1)).isoformat()}).status_code == 201
# tentativa: 1 a 5
for ruim in (None, 0, 6, "2", True, 1.5):
    assert c.post("/api/visitas", json={**ok, "visita": ruim}).status_code == 400, ruim
assert c.post("/api/visitas", json={k: v for k, v in ok.items() if k != "visita"}).status_code == 400
assert c.post("/api/visitas", json={**ok, "visita": 5}).status_code == 201
assert c.get("/api/visitas").get_json()[0]["visita"] in (1, 2, 3, 4, 5)
# número: só dígitos ou S/N
for ruim in ("12A", "1 2", "abc", "²", "123456789"):
    assert c.post("/api/visitas", json={**ok, "numero": ruim}).status_code == 400, ruim
assert c.post("/api/visitas", json={**ok, "numero": "S/N"}).status_code == 201
# mesma chave = mesmo envio: não duplica
n = len(c.get("/api/visitas").get_json())
assert c.post("/api/visitas", json={**ok, "chave": "abc"}).status_code == 201
assert c.post("/api/visitas", json={**ok, "chave": "abc"}).status_code == 200
assert len(c.get("/api/visitas").get_json()) == n + 1
primeiro = [v for v in c.get("/api/visitas").get_json() if v["data"] == "2026-12-03"][-1]
assert primeiro["falou"] is True and primeiro["obs"] == "<b>x</b>"
assert primeiro["nomes"] == ["Chefe Geral"] and "hora" in primeiro  # o nome vem de quem está logado
assert primeiro["endereco"] == "Rua dos Andradas"
# ruas; sem editar nem apagar pela API
r = c.post("/api/visitas", json={**ok, "endereco": "rua nova", "numero": "7", "chave": "k1"})
vid = r.get_json()["id"]
assert c.post("/api/visitas", json={**ok, "endereco": "rua nova", "numero": "7", "chave": "k1"}).get_json()["id"] == vid  # repetido devolve o mesmo id
assert "Rua Nova" in c.get("/api/ruas").get_json()
assert c.put(f"/api/visitas/{vid}", json=ok).status_code == 405
assert c.delete(f"/api/visitas/{vid}").status_code == 405
assert any(x["id"] == vid for x in c.get("/api/visitas").get_json())
assert c.post("/api/visitas", json={**ok, "endereco": "AVENIDA  borges de medeiros"}).status_code == 201
assert c.post("/api/visitas", json={**ok, "endereco": "rua avenidas"}).status_code == 201
ends = [x["endereco"] for x in c.get("/api/visitas").get_json()]
assert "Av. Borges de Medeiros" in ends and "Rua Avenidas" in ends
# contas: quem não entrou não vê nem grava nada
fora = app.app.test_client()
for metodo, url in (("get", "/api/visitas"), ("get", "/api/visitas?aparelho=x"), ("get", "/api/ruas"), ("get", "/api/eu"), ("get", "/api/usuarios"), ("post", "/api/visitas"), ("post", "/api/convites"), ("put", "/api/usuarios/1/senha")):
    assert getattr(fora, metodo)(url, json=ok).status_code == 401, url


def logar(nome, senha):
    cli = app.app.test_client()
    return cli, cli.post("/api/entrar", json={"nome": nome, "senha": senha}).status_code


def usuarios_total():
    with app.closing(app.db()) as con:
        return con.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]


def convidar(cli, nome, tipo):
    r = cli.post("/api/convites", json={"nome": nome, "tipo": tipo})
    return r.status_code, (r.get_json() or {}).get("token")


def aceitar(token, senha, cli=None, **extra):
    cli = cli or app.app.test_client()
    return cli, cli.post("/api/convite/aceitar", json={"token": token, "senha": senha, "confirmacao": senha, **extra})


# cadastro livre e criação direta não existem mais
for url in ("/api/cadastro", "/api/usuarios"):
    assert c.post(url, json={"nome": "Sem Convite", "senha": "1234", "tipo": "publicador"}).status_code in (404, 405), url
assert usuarios_total() == 1
# master convida dirigente e publicador; nunca master
assert convidar(c, "Alguem", "master")[0] == 403 and convidar(c, " ", "publicador")[0] == 400
assert convidar(c, "chefe  geral", "publicador")[0] == 409  # não mexe em conta que existe
s, token = convidar(c, "maria  dirigente", "dirigente")
assert s == 201 and len(token) > 30
with app.closing(app.db()) as con:
    assert token not in [r[0] for r in con.execute("SELECT token FROM convites")]  # só o hash
assert app.app.test_client().post("/api/convite/consultar", json={"token": token}).get_json() == {"nome": "Maria Dirigente"}
assert aceitar(token, "22")[1].status_code == 400
assert aceitar(token, "2222", confirmacao="2223")[1].status_code == 400
dirigente, r = aceitar(token, "2222", tipo="master", nome="Outro Nome")  # perfil e nome vêm do convite
assert r.status_code == 201 and r.get_json()["tipo"] == "dirigente" and r.get_json()["nome"] == "Maria Dirigente"
assert dirigente.get("/api/eu").status_code == 200
# usado uma vez: não vale mais
assert aceitar(token, "9999")[1].status_code == 410
assert app.app.test_client().post("/api/convite/consultar", json={"token": token}).status_code == 410
assert aceitar("inventado", "9999")[1].status_code == 410
# dirigente convida só publicador; publicador não convida
assert convidar(dirigente, "X Y", "dirigente")[0] == 403 and convidar(dirigente, "X Y", "master")[0] == 403
for nome, senha in (("Pedro Publicador", "3333"), ("Rui Publicador", "4444")):
    assert aceitar(convidar(dirigente, nome, "publicador")[1], senha)[1].status_code == 201
publicador = app.app.test_client()
publicador.post("/api/entrar", json={"nome": "Pedro Publicador", "senha": "3333"})
assert convidar(publicador, "Z W", "publicador")[0] == 403 and convidar(app.app.test_client(), "Z W", "publicador")[0] == 401
# vencido
s, token = convidar(c, "Atrasado", "publicador")
with app.closing(app.db()) as con, con:
    con.execute("UPDATE convites SET expira=? WHERE token=?", (app.time.time() - 1, app.resumo(token)))
assert aceitar(token, "1234")[1].status_code == 410
# vale 48 horas
s, token = convidar(c, "No Prazo", "publicador")
with app.closing(app.db()) as con:
    resta = con.execute("SELECT expira FROM convites WHERE token=?", (app.resumo(token),)).fetchone()[0] - app.time.time()
assert 47 * 3600 < resta <= 48 * 3600
# nome ocupado depois do convite: não altera a conta e o convite não é gasto
s, token = convidar(c, "Ana Repetida", "publicador")
app.salvar_usuario("Ana Repetida", "", "7777", "publicador")
assert aceitar(token, "8888")[1].status_code == 409
assert app.app.test_client().post("/api/entrar", json={"nome": "Ana Repetida", "senha": "7777"}).status_code == 200
with app.closing(app.db()) as con:
    assert con.execute("SELECT usado FROM convites WHERE token=?", (app.resumo(token),)).fetchone()[0] == 0
# duas pessoas aceitando ao mesmo tempo: só uma conta
for i in range(15):
    s, token = convidar(c, f"Corrida {i}", "publicador")
    largada, respostas = threading.Barrier(2), []

    def correr():
        cli = app.app.test_client()
        largada.wait()
        respostas.append(aceitar(token, "1234", cli)[1].status_code)

    fios = [threading.Thread(target=correr) for _ in range(2)]
    [f.start() for f in fios], [f.join() for f in fios]
    assert sorted(respostas) == [201, 410], respostas
# quem convidou perdeu o acesso: o convite deixa de valer
s, token = convidar(c, "Temporario Dirigente", "dirigente")
t_dir = aceitar(token, "1234")[0]
s, pendente = convidar(t_dir, "Convidado Orfao", "publicador")
tid = t_dir.get("/api/eu").get_json()["id"]
assert c.put(f"/api/usuarios/{tid}/tipo", json={"tipo": "publicador"}).status_code == 200
assert aceitar(pendente, "1234")[1].status_code == 410
assert c.delete(f"/api/usuarios/{tid}").status_code == 200 and aceitar(pendente, "1234")[1].status_code == 410
assert dirigente.get("/api/usuarios").status_code == 403
assert dirigente.put("/api/usuarios/1/senha", json={"senha": "0000"}).status_code == 403
assert dirigente.get("/api/visitas").status_code == 200
pedro, s = logar("pedro publicador", "3333")
rui, s2 = logar("rui publicador", "4444")
assert s == s2 == 200
assert pedro.get("/api/eu").get_json()["tipo"] == "publicador"
assert pedro.get("/api/visitas").status_code == 200 and pedro.get("/api/ruas").status_code == 200
assert convidar(pedro, "Alguem", "publicador")[0] == 403
assert all("senha" not in u for u in c.get("/api/usuarios").get_json())
# meus registros: só os da conta, dia mais novo primeiro, e dentro do dia pela hora
for rua, d, h in (("a", "2026-12-02", "10:00"), ("c", "2026-12-03", "11:00"), ("b", "2026-12-03", "09:00")):
    assert pedro.post("/api/visitas", json={**ok, "endereco": rua, "data": d, "hora": h, "aparelho": "cel-1"}).status_code == 201
assert rui.post("/api/visitas", json={**ok, "endereco": "z", "aparelho": "cel-1"}).status_code == 201
meus = pedro.get("/api/visitas?aparelho=cel-1").get_json()
assert [(x["endereco"], x["hora"]) for x in meus] == [("B", "09:00"), ("C", "11:00"), ("A", "10:00")]
assert meus[0]["nomes"] == ["Pedro Publicador"] and "aparelho" not in meus[0]
# registro de antes das contas continua aparecendo no aparelho que enviou
with app.closing(app.db()) as con, con:
    con.execute("UPDATE visitas SET usuario_id=NULL, aparelho='velho' WHERE endereco='Z'")
assert [x["endereco"] for x in rui.get("/api/visitas?aparelho=velho").get_json()] == ["Z"]
assert rui.get("/api/visitas?aparelho=").get_json() == []
# master troca a senha: a antiga para de valer e quem estava logado sai
pid = next(u["id"] for u in c.get("/api/usuarios").get_json() if u["nome"] == "Pedro Publicador")
assert c.put(f"/api/usuarios/{pid}/senha", json={"senha": "5555"}).status_code == 200
assert c.put("/api/usuarios/999/senha", json={"senha": "5555"}).status_code == 404
assert pedro.get("/api/eu").status_code == 401 and c.get("/api/eu").status_code == 200
assert logar("Pedro Publicador", "3333")[1] == 401 and logar("Pedro Publicador", "5555")[1] == 200
# 5 erros travam a conta, mesmo com a senha certa; senha nova destrava
assert [logar("Rui Publicador", "0000")[1] for _ in range(5)] == [401] * 5
assert logar("Rui Publicador", "4444")[1] == 429
rid = next(u["id"] for u in c.get("/api/usuarios").get_json() if u["nome"] == "Rui Publicador")
assert c.put(f"/api/usuarios/{rid}/senha", json={"senha": "4444"}).status_code == 200
assert logar("Rui Publicador", "4444")[1] == 200
# master muda o tipo de outra pessoa; vale na hora, sem novo login
assert dirigente.put(f"/api/usuarios/{rid}/tipo", json={"tipo": "master"}).status_code == 403
assert c.put(f"/api/usuarios/{rid}/tipo", json={"tipo": "chefe"}).status_code == 400
assert c.put("/api/usuarios/999/tipo", json={"tipo": "dirigente"}).status_code == 404
assert c.put(f"/api/usuarios/{c.get('/api/eu').get_json()['id']}/tipo", json={"tipo": "publicador"}).status_code == 403
assert rui.put(f"/api/usuarios/{pid}/tipo", json={"tipo": "dirigente"}).status_code in (401, 403)
assert c.put(f"/api/usuarios/{rid}/tipo", json={"tipo": "dirigente"}).status_code == 200
assert next(u["tipo"] for u in c.get("/api/usuarios").get_json() if u["id"] == rid) == "dirigente"
# master exclui conta (menos a própria): quem estava logado sai e os registros ficam
total = c.get("/api/visitas").headers["X-Total"]
assert dirigente.delete(f"/api/usuarios/{pid}").status_code == 403
assert c.delete(f"/api/usuarios/{c.get('/api/eu').get_json()['id']}").status_code == 403
pedro = logar("Pedro Publicador", "5555")[0]
assert c.delete(f"/api/usuarios/{pid}").status_code == 200 and c.delete(f"/api/usuarios/{pid}").status_code == 404
assert pedro.get("/api/eu").status_code == 401 and logar("Pedro Publicador", "5555")[1] == 401
assert c.get("/api/visitas").headers["X-Total"] == total
# complemento: opcional, guardado à parte, com número ou sem
for extra in ({"endereco": "comp um", "numero": "5"}, {"endereco": "comp dois", "numero": "S/N"}):
    r = c.post("/api/visitas", json={**ok, **extra, "complemento": "  Bloco B,   apto 302 ", "chave": extra["endereco"]})
    assert r.status_code == 201
    v = next(x for x in c.get("/api/visitas?limite=1000").get_json() if x["id"] == r.get_json()["id"])
    assert v["complemento"] == "Bloco B, apto 302" and v["numero"] == extra["numero"]
assert c.post("/api/visitas", json={**ok, "complemento": "x" * 61}).status_code == 400
assert c.post("/api/visitas", json={**ok, "numero": ""}).status_code == 400
r = c.post("/api/visitas", json={**ok, "endereco": "sem comp"})  # envio antigo, sem o campo
assert next(x for x in c.get("/api/visitas?limite=1000").get_json() if x["id"] == r.get_json()["id"])["complemento"] == ""
# banco criado antes do complemento: registros continuam lá
antigo, app.DB = app.DB, os.path.join(tempfile.mkdtemp(), "velho.db")
with app.closing(app.sqlite3.connect(app.DB)) as con, con:
    con.execute(app.SCHEMA.replace("    complemento TEXT NOT NULL DEFAULT '',\n", ""))
    con.execute("INSERT INTO visitas (data, nome, endereco, numero, falou) VALUES ('2026-12-01','A','Rua X','1',1)")
with app.closing(app.db()) as con:
    assert tuple(con.execute("SELECT endereco, complemento FROM visitas").fetchone()) == ("Rua X", "")
app.DB = antigo
# sair encerra a sessão
assert dirigente.post("/api/sair").status_code == 200 and dirigente.get("/api/eu").status_code == 401
# lista geral em páginas, com totais reais nos cabeçalhos
r = c.get("/api/visitas?limite=3")
todos = c.get("/api/visitas?limite=1000").get_json()
assert len(r.get_json()) == 3 and int(r.headers["X-Total"]) == len(todos) > 3
assert int(r.headers["X-Atendidos"]) == sum(x["falou"] for x in todos)
assert len(c.get("/api/visitas?limite=abc").get_json()) == min(50, len(todos))
# pedido gigante recusado; lista geral limitada a 500; excesso de envios leva 429
assert c.post("/api/visitas", json={**ok, "obs": "x" * 30000}).status_code == 413
app.muitos_envios = limite
app.ENVIOS.clear()
códigos = [c.post("/api/visitas", json=ok).status_code for _ in range(32)]
assert códigos[-1] == 429 and 429 not in códigos[:30], códigos
t = app.titulo_limpo
assert t("av. sete DE setembro") == "Av. Sete de Setembro"
assert t("de gaulle") == "De Gaulle"
assert t("PRAÇA DA MATRIZ do sul") == "Praça da Matriz do Sul"
assert t("rua joão XXIII") == "Rua João XXIII" and t("pio xii") == "Pio XII"
assert t("br-116") == "BR-116" and t("rs 118") == "RS 118"
assert t("maria e josé") == "Maria e José"
assert t("d'ávila") == "D'Ávila" and t("josé-maria") == "José-Maria"
assert t("rua civil") == "Rua Civil" and t("di cavalcanti") == "Di Cavalcanti" and t("li") == "Li"
print("OK")
