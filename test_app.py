import os
import sys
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
# o número da tentativa é do servidor: o que um formulário antigo mandar (ou não mandar) não vale
for velho in (None, 0, 99, "2"):
    assert c.post("/api/visitas", json={**ok, "visita": velho}).status_code == 201, velho
assert c.post("/api/visitas", json={k: v for k, v in ok.items() if k != "visita"}).status_code == 201
assert all(v["visita"] != 99 for v in c.get("/api/visitas").get_json())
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
# ruas; sem apagar pela API (corrigir tem regras próprias, testadas no fim)
r = c.post("/api/visitas", json={**ok, "endereco": "rua nova", "numero": "7", "chave": "k1"})
vid = r.get_json()["id"]
assert c.post("/api/visitas", json={**ok, "endereco": "rua nova", "numero": "7", "chave": "k1"}).get_json()["id"] == vid  # repetido devolve o mesmo id
assert "Rua Nova" in c.get("/api/ruas").get_json()
assert c.put(f"/api/visitas/{vid}", json=ok).status_code == 400  # correção sem resultado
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


def mudar_tipo(cli, uid, tipo, **x):
    with app.closing(app.db()) as con:
        u = con.execute("SELECT nome, vinculo FROM usuarios WHERE id=?", (uid,)).fetchone()
    corpo_ = {"nome": u["nome"], "vinculo": u["vinculo"]} if u else {"nome": "Ninguem", "vinculo": ""}
    return cli.put(f"/api/usuarios/{uid}", json={**corpo_, "tipo": tipo, "confirmar": True, **x})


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
# o convite já reserva o nome: ninguém cria outra conta igual enquanto ele está pendente, e sem aceitar não há acesso
s, token = convidar(c, "Ana Repetida", "publicador")
assert app.salvar_usuario("Ana Repetida", "", "7777", "publicador") is None and convidar(c, "ana repetida", "publicador")[0] == 409
assert app.app.test_client().post("/api/entrar", json={"nome": "Ana Repetida", "senha": ""}).status_code == 401
assert aceitar(token, "8888")[1].status_code == 201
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
assert mudar_tipo(c, tid, "publicador").status_code == 200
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
assert mudar_tipo(dirigente, rid, "master").status_code == 403
assert mudar_tipo(c, rid, "chefe").status_code == 400
assert mudar_tipo(c, 999, "dirigente").status_code == 404
assert mudar_tipo(c, c.get('/api/eu').get_json()['id'], "publicador").status_code == 403
assert mudar_tipo(rui, pid, "dirigente").status_code in (401, 403)
assert mudar_tipo(c, rid, "dirigente").status_code == 200
assert next(u["tipo"] for u in c.get("/api/usuarios").get_json() if u["id"] == rid) == "dirigente"
# conta com visitas não é excluída: o master inativa (sessão cai, entrada e fila bloqueadas) e reativa a mesma conta
total = c.get("/api/visitas").headers["X-Total"]
assert dirigente.delete(f"/api/usuarios/{pid}").status_code == 403
assert c.delete(f"/api/usuarios/{c.get('/api/eu').get_json()['id']}").status_code == 403
pedro = logar("Pedro Publicador", "5555")[0]
r = c.delete(f"/api/usuarios/{pid}")
assert r.status_code == 409 and r.get_json()["pode_inativar"] and "visitas" in r.get_json()["erro"]
assert c.post(f"/api/usuarios/{pid}/ativo", json={"ativo": False}).status_code == 400  # sem confirmar
assert c.post(f"/api/usuarios/{c.get('/api/eu').get_json()['id']}/ativo", json={"ativo": False, "confirmar": True}).status_code == 403
assert c.post(f"/api/usuarios/{pid}/ativo", json={"ativo": False, "confirmar": True}).status_code == 200
assert pedro.get("/api/eu").status_code == 401 and logar("Pedro Publicador", "5555")[1] == 403
assert pedro.post("/api/visitas", json={**ok, "chave": "fila-inativo"}).status_code == 401  # a fila offline espera
assert next(u["situacao"] for u in c.get("/api/usuarios").get_json() if u["id"] == pid) == "inativo"
assert c.get("/api/visitas").headers["X-Total"] == total
assert c.post(f"/api/usuarios/{pid}/ativo", json={"ativo": True, "confirmar": True}).status_code == 200
pedro, s = logar("Pedro Publicador", "5555")
assert s == 200 and pedro.get("/api/eu").get_json()["id"] == pid and usuarios_total() == len(c.get("/api/usuarios").get_json())
assert len(pedro.get("/api/visitas?aparelho=cel-1").get_json()) == 3  # o histórico continua dele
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

# ---------- páginas, filtros, última tentativa, fila, privacidade e senhas (banco novo) ----------
app.muitos_envios = lambda *a: False
app.DB = os.path.join(tempfile.mkdtemp(), "v3.db")
for nome, senha, tipo in (("Mestre Um", "1111", "master"), ("Diri Gente", "2222", "dirigente"), ("Ana Pub", "3333", "publicador"), ("Beto Pub", "4444", "publicador")):
    app.salvar_usuario(nome, "", senha, tipo)
m, d, ana, beto = (logar(n, s)[0] for n, s in (("Mestre Um", "1111"), ("Diri Gente", "2222"), ("Ana Pub", "3333"), ("Beto Pub", "4444")))
ids = {k: x.get("/api/eu").get_json()["id"] for k, x in (("ana", ana), ("beto", beto))}
base = {"data": "2026-12-10", "hora": "10:00", "endereco": "rua das flores", "numero": "1", "falou": True, "visita": 1, "obs": "segredo"}


def grava(cli, **x):
    r = cli.post("/api/visitas", json={**base, **x})
    assert r.status_code in (200, 201), r.get_json()
    return r.get_json()["id"]


def lista(cli, **q):
    r = cli.get("/api/visitas", query_string=q)
    assert r.status_code == 200, r.get_json()
    return r.get_json(), int(r.headers["X-Total"]), r.headers["X-Mais"] == "1"


velha = grava(ana, data="2026-01-05", endereco="Avenida Borges, de Medeiros", numero="900")
for i in range(1100):  # mais que o antigo teto de 1000, com muitos empates de data e hora
    with app.closing(app.db()) as con, con:
        con.execute("INSERT INTO visitas (data, nome, endereco, numero, falou, visita, hora, usuario_id) VALUES (?,?,?,?,?,?,?,?)",
                    (f"2026-11-{1 + i % 3:02d}", "Beto Pub" if i % 2 else "Ana Pub", "Rua Lote", str(i), int(i % 4 == 0), 1, "09:00", ids["beto"] if i % 2 else ids["ana"]))
pagina, total, mais = lista(m)
assert len(pagina) == 50 and total == 1101 and mais and velha not in [v["id"] for v in pagina]
vistos = [v["id"] for v in pagina]
while mais:
    ult = pagina[-1]
    pagina, total, mais = lista(m, antes=f"{ult['data']}|{ult['hora']}|{ult['id']}")
    assert total == 1101 and len(pagina) <= 50
    vistos += [v["id"] for v in pagina]
assert len(vistos) == len(set(vistos)) == 1101 and vistos[-1] == velha
assert len(lista(m, limite=5000)[0]) == 100
# a visita antiga aparece pela busca, sem depender da primeira página
for q in ("borges", "BORGES de medeiros 900", "Av. Borges", "avenida borges"):
    assert [v["id"] for v in lista(m, q=q)[0]] == [velha], q
# filtros combinados, com mais de 50 resultados
p1, total, mais = lista(m, publicador=f"id:{ids['ana']}", de="2026-11-01", ate="2026-11-02", falou="nao", q="lote")
esperado = sum(1 for i in range(1100) if i % 2 == 0 and i % 3 in (0, 1) and i % 4 != 0)
assert total == esperado > 50 and len(p1) == 50 and mais
ult = p1[-1]
p2 = lista(m, publicador=f"id:{ids['ana']}", de="2026-11-01", ate="2026-11-02", falou="nao", q="lote", antes=f"{ult['data']}|{ult['hora']}|{ult['id']}")[0]
assert not {v["id"] for v in p1} & {v["id"] for v in p2}
assert all(v["nomes"] == ["Ana Pub"] and not v["falou"] and v["data"] < "2026-11-03" for v in p1 + p2)
assert lista(m, de="2026-11-02")[1] == sum(1 for i in range(1100) if i % 3 == 1)  # um dia só
assert lista(m, ate="2026-01-31")[1] == 1
for ruim in ({"de": "ontem"}, {"antes": "x"}, {"publicador": "id:abc"}, {"publicador": "qualquer:1"}):
    assert m.get("/api/visitas", query_string=ruim).status_code == 400, ruim
# nomes gravados em registros antigos (sem conta) continuam pesquisáveis
with app.closing(app.db()) as con, con:
    con.execute("INSERT INTO visitas (data, nome, endereco, numero, falou, obs) VALUES ('2025-10-01', 'joão antigo\nMaria Velha', 'Rua Velha', '3', 1, 'obs antiga')")
opcoes = {o["valor"]: o["nome"] for o in ana.get("/api/publicadores").get_json()}
assert opcoes[f"id:{ids['ana']}"] == "Ana Pub" and opcoes["nome:maria velha"] == "Maria Velha (registros antigos)"
assert lista(m, publicador="nome:maria velha")[1] == 1 and lista(m, publicador="nome:joao antigo")[1] == 1
assert fora.get("/api/publicadores").status_code == 401 and fora.post("/api/ultima", json={}).status_code == 401

# observações: quem registrou, dirigente e master; para os outros vai vazio
alvo = grava(ana, endereco="rua sigilo", obs="só da ana")
for cli in (d, m):
    v = lista(cli, q="sigilo")[0][0]
    assert v["obs"] == "só da ana" and v["nomes"] == ["Ana Pub"] and v["id"] == alvo
assert [v["obs"] for v in lista(ana)[0] if v["id"] == alvo] == ["só da ana"]
assert lista(d, q="velha")[0][0]["obs"] == "obs antiga"
# publicador só vê os próprios registros: a lista geral (e em cards) devolve só os dele, mesmo pedindo outro publicador
for q_ in ({}, {"agrupar": 1}):
    vb = lista(beto, **q_)[0]
    assert vb and all(v["nomes"] == ["Beto Pub"] for v in vb) and alvo not in [v["id"] for v in vb], q_
assert lista(beto, q="sigilo")[1] == 0 and lista(beto, publicador=f"id:{ids['ana']}")[1] == 0
assert all(v["nomes"] == ["Ana Pub"] for v in lista(ana, agrupar=1)[0])
assert lista(m, q="só da ana")[1] == 0  # a busca não lê as observações


# última tentativa: dois apartamentos no mesmo número não se confundem
def ultima(**x):
    return ana.post("/api/ultima", json={"endereco": "Rua das Flores", "numero": "50", "complemento": "", **x}).get_json()


grava(beto, numero="50", complemento="Bloco B, apto 302", data="2026-12-01", hora="08:15", falou=False)
grava(beto, numero="50", complemento="Bloco B, apto 303", data="2026-12-02", hora="19:40", falou=True)
u = ultima(complemento="bl. B ap 302")
assert {k: u[k] for k in ("data", "hora", "falou")} == {"data": "2026-12-01", "hora": "08:15", "falou": False} and u["existe"]["pode_tentar"]
assert ultima(complemento="Bloco B apartamento 303")["hora"] == "19:40"
assert ultima(bloco="Bloco B", apto="Apto 303")["hora"] == "19:40" and ultima(bloco="b", apto="303")["hora"] == "19:40"  # campos próprios
for comp, duvidas in (("", 2), ("apto 302", 1), ("Bloco A, apto 302", 0), ("Bloco B, apto 30", 0)):
    u = ultima(complemento=comp)
    assert "data" not in u and len(u.get("parecidos", [])) == duvidas, (comp, u)
grava(beto, numero="60", data="2026-12-03", hora="11:11")
assert ultima(numero="060")["hora"] == "11:11" and ultima(numero="60", complemento="fundos") == {}
assert ultima(numero="S/N") == {} and ultima(numero="") == {} and ultima(numero="61") == {}
grava(beto, numero="S/N", complemento="casa azul")
u = ultima(numero="S/N", complemento="casa azul")
assert "data" not in u and [p["unidade"] for p in u["parecidos"]] == ["casa azul"]  # sem número: só sugere, nunca junta sozinho

# fila offline: sessão vence, login de novo e a mesma chave sincroniza uma vez só
item = {**base, "endereco": "rua fila", "chave": "fila-1", "usuario": ids["ana"]}
assert ana.post("/api/sair", json={}).status_code == 200 and ana.post("/api/visitas", json=item).status_code == 401
assert beto.post("/api/visitas", json=item).status_code == 409  # outra conta não leva a visita
assert lista(m, q="rua fila")[1] == 0
ana = logar("Ana Pub", "3333")[0]
r1, r2 = ana.post("/api/visitas", json=item), ana.post("/api/visitas", json=item)
assert (r1.status_code, r2.status_code) == (201, 200) and r1.get_json()["id"] == r2.get_json()["id"]
assert lista(m, q="rua fila")[1] == 1

# senhas de master: o PIN atual continua entrando; a nova precisa ser forte
r = app.app.test_client().post("/api/entrar", json={"nome": "Mestre Um", "senha": "1111"})
assert r.status_code == 200 and r.get_json()["fraca"] is True
mid = m.get("/api/eu").get_json()["id"]
url = f"/api/usuarios/{mid}/senha"
assert m.put(url, json={"senha": "9999", "atual": "1111"}).status_code == 400
for ruim in ("curta1", "somenteletras", "1234567890"):
    assert m.put(url, json={"senha": ruim, "atual": "1111"}).status_code == 400, ruim
assert m.put(url, json={"senha": "chimarrao2026", "atual": "0000"}).status_code == 400
assert logar("Mestre Um", "1111")[1] == 200  # nada mudou até aqui
assert m.put(url, json={"senha": "chimarrao2026", "atual": "1111"}).status_code == 200 and m.get("/api/eu").status_code == 200
assert logar("Mestre Um", "1111")[1] == 401
r = app.app.test_client().post("/api/entrar", json={"nome": "Mestre Um", "senha": "chimarrao2026"})
assert r.status_code == 200 and "fraca" not in r.get_json()
assert m.put(f"/api/usuarios/{ids['beto']}/senha", json={"senha": "8888"}).status_code == 200  # publicador segue com 4 números

# ---------- acompanhamentos, agenda, transferência e ficha de papel (banco novo) ----------
app.DB = os.path.join(tempfile.mkdtemp(), "v4.db")
for nome, senha, tipo in (("Mestre Um", "1111", "master"), ("Diri Gente", "2222", "dirigente"), ("Ana Pub", "3333", "publicador"), ("Beto Pub", "4444", "publicador")):
    app.salvar_usuario(nome, "", senha, tipo)
m, d, ana, beto = (logar(n, s)[0] for n, s in (("Mestre Um", "1111"), ("Diri Gente", "2222"), ("Ana Pub", "3333"), ("Beto Pub", "4444")))
mid, did, aid_ana, bid = (x.get("/api/eu").get_json()["id"] for x in (m, d, ana, beto))
base = {"data": "2026-12-01", "hora": "10:00", "endereco": "Rua Teste", "numero": "1", "visita": 1, "resultado": "conversa", "obs": ""}


def reg(cli, ok=201, **x):
    r = cli.post("/api/visitas", json={**base, **x})
    assert r.status_code == ok, (r.status_code, r.get_json())
    return r.get_json()


def agenda(cli):
    return cli.get("/api/agenda").get_json()


def ficha(cli, i):
    return cli.get(f"/api/acompanhamentos/{i}").get_json()


def acao(cli, i, nome, ok=200, **x):
    r = cli.post(f"/api/acompanhamentos/{i}/{nome}", json=x)
    assert r.status_code == ok, (nome, r.status_code, r.get_json())


def textos(cli, i):
    return " | ".join(h["texto"] for h in ficha(cli, i)["historico"])


def da_lista(cli, rua, **q):
    return [v for v in cli.get("/api/visitas", query_string={"q": rua, **q}).get_json()]


# interesse → NC → reagendamento → perda de interesse
reg(ana, resultado="eb", endereco="Rua Interesse", contato="Seu Zé", contato_tel="51 9999", consentiu=False, ok=400)  # sem concordar, não guarda
reg(ana, resultado="eb", endereco="Rua Interesse", contato="Seu Zé", contato_tel="51 9999", consentiu=True, obs="gosta de mate", proximo_dia="2026-12-05", chave="eb-1")
reg(ana, ok=200, resultado="eb", endereco="Rua Interesse", chave="eb-1")  # reenvio não repete nada
[f] = agenda(ana)["minhas"]
assert (f["tipo"], f["dia"], f["hora"], f["contato"], f["estado"]) == ("eb", "2026-12-05", "", "Seu Zé", "ativo")
fid = f["id"]
reg(ana, resultado="nc", endereco="rua  interesse", data="2026-12-05")
[f] = agenda(ana)["minhas"]
assert f["tipo"] == "eb" and f["dia"] == "" and f["estado"] == "ativo"  # NC não apaga o interesse; compromisso cumprido
acao(ana, fid, "agendar", dia="2026-12-09", hora="19:00")
acao(ana, fid, "agendar", dia="2026-12-12")
acao(ana, fid, "agendar", hora="19:00", ok=400)  # hora sem dia
acao(ana, fid, "agendar")  # cancela só o compromisso
assert ficha(ana, fid)["estado"] == "ativo"
reg(ana, resultado="sem_interesse", endereco="Rua Interesse", data="2026-12-12")
[f] = agenda(ana)["minhas"]
assert f["estado"] == "encerrado"
h = textos(ana, fid)
for trecho in ("Acompanhamento aberto (EB (interesse))", "NC · Não em casa", "09/12/2026 19:00 → 12/12/2026", "Compromisso cancelado (era 12/12/2026)", "sem interesse no momento"):
    assert trecho in h, (trecho, h)
assert h.count("Acompanhamento aberto") == 1 and all(x["autor"] == "Ana Pub" and x["quando"] > 0 for x in ficha(ana, fid)["historico"])
acao(ana, fid, "agendar", ok=409, dia="2026-12-20")

# RE que evolui para EB: a mesma ficha; compromisso sem hora e sem data
reg(ana, resultado="re", endereco="Rua Evolui")
f = next(x for x in agenda(ana)["minhas"] if x["endereco"] == "Rua Evolui")
assert (f["tipo"], f["dia"]) == ("re", "")  # A combinar
reg(ana, resultado="eb", endereco="Rua Evolui", proximo_dia="2026-12-30")
fichas = [x for x in agenda(ana)["minhas"] if x["endereco"] == "Rua Evolui"]
assert len(fichas) == 1 and (fichas[0]["tipo"], fichas[0]["dia"], fichas[0]["hora"]) == ("eb", "2026-12-30", "")
assert "Passou de RE para EB" in textos(ana, fichas[0]["id"])
reg(ana, resultado="re", endereco="Rua Evolui")
assert ficha(ana, fichas[0]["id"])["tipo"] == "eb"  # não rebaixa
acao(ana, fichas[0]["id"], "estudo")
assert ficha(ana, fichas[0]["id"])["tipo"] == "estudo"
evolui = fichas[0]["id"]

# privacidade: outra conta não vê nada além de "Já tem acompanhamento"
reg(ana, resultado="re", endereco="Rua Segredo", contato="Dona Rosa", consentiu=True, obs="doente")
seg = next(x for x in agenda(ana)["minhas"] if x["endereco"] == "Rua Segredo")["id"]
assert da_lista(beto, "segredo") == []  # publicador não vê o registro de outro
for cli in (beto, d, m):
    for v in da_lista(cli, "segredo"):
        assert v["acompanhado"] and v["obs"] == "" and not v["nao_visitar"]
        assert not {"tipo", "resultado", "contato", "telefone", "acomp_id"} & set(v), v
    assert cli.get(f"/api/acompanhamentos/{seg}").status_code == 404
    for nome, corpo_ in (("agendar", {}), ("encerrar", {"motivo": "outro"}), ("transferir", {"para": bid}), ("acesso", {"usuario": bid, "pode": True}), ("estudo", {})):
        assert cli.post(f"/api/acompanhamentos/{seg}/{nome}", json=corpo_).status_code == 404, nome
    assert not any(x["id"] == seg for x in agenda(cli)["minhas"])
    assert da_lista(cli, "Dona Rosa") == [] and da_lista(cli, "doente") == []
assert fora.get("/api/agenda").status_code == 401 and fora.get(f"/api/acompanhamentos/{seg}").status_code == 401
assert da_lista(ana, "segredo")[0]["obs"] == "doente"
u = beto.post("/api/ultima", json={"endereco": "Rua Segredo", "numero": "1"}).get_json()
assert u["acompanhado"] and "meu" not in u and ana.post("/api/ultima", json={"endereco": "Rua Segredo", "numero": "1"}).get_json()["meu"] == seg
r = reg(beto, ok=403, resultado="re", endereco="Rua Segredo", acomp=seg, proximo_dia="2027-01-01")  # o retorno fica com quem acompanha
assert "quem acompanha" in r["erro"] and ficha(ana, seg)["dia"] == "" and not agenda(beto)["minhas"]
# permissão explícita: só ver
acao(ana, seg, "acesso", usuario=did, pode=True)
assert ficha(d, seg)["contato"] == "Dona Rosa" and not ficha(d, seg)["dono"] and da_lista(d, "segredo", publicador=f"id:{aid_ana}")[0]["obs"] == "doente"
assert d.post(f"/api/acompanhamentos/{seg}/agendar", json={"dia": "2027-01-01"}).status_code == 404
acao(ana, seg, "acesso", usuario=did, pode=False)
assert d.get(f"/api/acompanhamentos/{seg}").status_code == 404

# transferência recusada e aceita, sem duplicar a agenda
acao(ana, evolui, "transferir", para=mid, ok=400)  # master não recebe por aqui
acao(ana, evolui, "transferir", para=bid)
acao(ana, evolui, "transferir", para=did, ok=400)
[p] = agenda(beto)["pedidos"]
assert p["de"] == "Ana Pub" and p["dia"] == "2026-12-30" and not {"contato", "telefone", "tipo"} & set(p)
assert beto.get(f"/api/acompanhamentos/{evolui}").status_code == 404 and ficha(ana, evolui)["dono"]  # até aceitar, nada muda
assert d.post(f"/api/transferencias/{p['pedido']}/aceitar", json={}).status_code == 404
assert beto.post(f"/api/transferencias/{p['pedido']}/recusar", json={}).status_code == 200
assert ficha(ana, evolui)["dono"] and not agenda(beto)["pedidos"] and not agenda(beto)["minhas"]
acao(ana, evolui, "transferir", para=bid)
p = agenda(beto)["pedidos"][0]["pedido"]
assert beto.post(f"/api/transferencias/{p}/aceitar", json={}).status_code == 200
assert beto.post(f"/api/transferencias/{p}/aceitar", json={}).status_code == 404
assert [(x["id"], x["dia"]) for x in agenda(beto)["minhas"]] == [(evolui, "2026-12-30")]
assert not any(x["id"] == evolui for x in agenda(ana)["minhas"]) and ana.get(f"/api/acompanhamentos/{evolui}").status_code == 404
h = textos(beto, evolui)
assert "Transferência pedida para Beto Pub" in h and "Transferência recusada" in h and "Transferência aceita" in h
# conta com acompanhamento ativo não é excluída (a ficha ficaria sem ninguém)
assert m.delete(f"/api/usuarios/{bid}").status_code == 409

# pedido para não visitar
reg(ana, resultado="re", endereco="Rua Nao", proximo_dia="2026-12-25", contato="Sr. X", consentiu=True)
nao = next(x for x in agenda(ana)["minhas"] if x["endereco"] == "Rua Nao")["id"]
acao(ana, nao, "transferir", para=bid)
reg(d, resultado="nao_visitar", endereco="Rua Nao", obs="ficou brabo")  # quem ouviu o pedido, mesmo não sendo o responsável
f = ficha(ana, nao)
assert (f["estado"], f["dia"], f["contato"]) == ("nao_visitar", "", "") and not agenda(beto)["pedidos"]
[v] = [x for x in da_lista(m, "rua nao") if x["nomes"] == ["Ana Pub"]]
assert v["nao_visitar"] and not v["acompanhado"] and v["obs"] == "" and da_lista(beto, "rua nao") == []
assert beto.post("/api/ultima", json={"endereco": "Rua Nao", "numero": "1"}).get_json()["nao_visitar"]
r = reg(beto, ok=403, resultado="re", endereco="Rua Nao")
assert "não receber visitas" in r["erro"] and not any(x["endereco"] == "Rua Nao" for x in agenda(beto)["minhas"])
# sem ficha anterior, o pedido também fica marcado
reg(ana, resultado="nao_visitar", endereco="Rua Jamais")
assert da_lista(m, "jamais")[0]["nao_visitar"]
# casa sem número: não dá para ter certeza, então não junta fichas
reg(ana, resultado="re", endereco="Rua Sn", numero="S/N")
assert "parecidos" in reg(ana, ok=409, resultado="re", endereco="Rua Sn", numero="S/N")  # pergunta antes
reg(ana, resultado="re", endereco="Rua Sn", numero="S/N", distinta=True)  # "é outro imóvel"
assert sum(x["endereco"] == "Rua Sn" for x in agenda(ana)["minhas"]) == 2

# ficha de papel: dirigente lança visita de ontem, sem hora, de quem não tem conta, e assume a revisita
assert ana.post("/api/publicadores", json={"nome": "Vó Lurdes"}).status_code == 403
pid = d.post("/api/publicadores", json={"nome": "vó  lurdes"}).get_json()["id"]
for repetido in ("Vó Lurdes", "ana pub"):
    assert d.post("/api/publicadores", json={"nome": repetido}).status_code == 409
reg(ana, ok=403, em_nome=f"pub:{pid}")
reg(ana, ok=403, em_nome=f"id:{bid}")
reg(d, ok=400, em_nome="pub:999")
reg(d, ok=400, hora="")  # sem ser ficha de papel, a hora continua obrigatória
ontem = (date.today() - timedelta(days=1)).isoformat()
reg(d, em_nome=f"pub:{pid}", data=ontem, hora="", resultado="re", endereco="Rua Papel", aparelho="cel-do-dirigente", responsavel=did)
[v] = da_lista(m, "papel")
assert v["nomes"] == ["Vó Lurdes"] and v["hora"] == "" and v["data"] == ontem and da_lista(beto, "papel") == []
assert da_lista(m, "papel")[0]["digitado_por"] == "Diri Gente"
assert not any(x["endereco"] == "Rua Papel" for x in d.get("/api/visitas?aparelho=cel-do-dirigente").get_json())  # não vira "meu registro" de quem digitou
assert [x["id"] for x in da_lista(m, "", publicador=f"pub:{pid}")] == [v["id"]]
papel = next(x for x in agenda(d)["minhas"] if x["endereco"] == "Rua Papel")
assert papel["dia"] == ""
assert "Tentativa de Vó Lurdes" in textos(d, papel["id"]) and "digitada por Diri Gente" in textos(d, papel["id"])
with app.closing(app.db()) as con:
    linha = con.execute("SELECT usuario_id, publicador_id, digitado_por, criado FROM visitas WHERE id=?", (v["id"],)).fetchone()
    assert tuple(linha)[:3] == (None, pid, did) and linha["criado"]
# para um publicador com conta: aparece nos registros e na agenda dele
reg(d, em_nome=f"id:{aid_ana}", resultado="re", endereco="Rua Conta", data=ontem, hora="", responsavel=aid_ana)
assert any(x["endereco"] == "Rua Conta" and x["digitado_por"] == "Diri Gente" for x in ana.get("/api/visitas?aparelho=z").get_json())
assert any(x["endereco"] == "Rua Conta" for x in agenda(ana)["minhas"]) and not any(x["endereco"] == "Rua Conta" for x in agenda(d)["minhas"])
# depois a pessoa ganha conta: vincula sem duplicar, sem reescrever e sem passar compromisso
app.salvar_usuario("Lurdes Silva", "", "7777", "publicador")
lur = logar("Lurdes Silva", "7777")[0]
lid = lur.get("/api/eu").get_json()["id"]
assert d.post(f"/api/publicadores/{pid}/vincular", json={"usuario": lid}).status_code == 403
assert m.post(f"/api/publicadores/{pid}/vincular", json={"usuario": lid}).status_code == 200
assert m.post(f"/api/publicadores/{pid}/vincular", json={"usuario": bid}).status_code == 404
[meu] = lur.get("/api/visitas?aparelho=z").get_json()
assert meu["id"] == v["id"] and meu["nomes"] == ["Vó Lurdes"] and meu["digitado_por"] == "Diri Gente"
assert [x["id"] for x in da_lista(m, "", publicador=f"id:{lid}")] == [v["id"]]
opcoes = [o["valor"] for o in m.get("/api/publicadores").get_json()]
assert f"pub:{pid}" not in opcoes and f"id:{lid}" in opcoes and not m.get("/api/equipe").get_json()["sem_acesso"]
assert agenda(lur)["minhas"] == [] and any(x["id"] == papel["id"] for x in agenda(d)["minhas"])
with app.closing(app.db()) as con:
    assert tuple(con.execute("SELECT usuario_id, publicador_id, digitado_por FROM visitas WHERE id=?", (v["id"],)).fetchone()) == (None, pid, did)
    assert con.execute("SELECT COUNT(*) FROM visitas WHERE endereco='Rua Papel'").fetchone()[0] == 1

# banco da versão anterior: ganha as colunas sem perder registro
antigo, app.DB = app.DB, os.path.join(tempfile.mkdtemp(), "v3velho.db")
velho = app.SCHEMA
for coluna in ("    publicador_id INTEGER,\n", "    digitado_por INTEGER,\n", "    resultado TEXT NOT NULL DEFAULT '',\n", "    acomp_id INTEGER,\n"):
    velho = velho.replace(coluna, "")
assert "acomp_id" not in velho
with app.closing(app.sqlite3.connect(app.DB)) as con, con:
    con.execute(velho)
    con.execute("INSERT INTO visitas (data, nome, endereco, numero, falou, obs) VALUES ('2026-10-01','A','Rua X','1',1,'o')")
with app.closing(app.db()) as con:
    assert tuple(con.execute("SELECT endereco, obs, resultado, acomp_id, digitado_por FROM visitas").fetchone()) == ("Rua X", "o", "", None, None)
app.DB = antigo
# link do convite: com ANOTAR_PUBLIC_URL sai o endereço público, seja qual for o Host do pedido; sem ela, o navegador monta
def novo_convite(nome):
    interno = "http://127.0.0.1:8000"  # pedido chegando pelo endereço interno, como atrás de um proxy
    chefe = app.app.test_client()
    chefe.post("/api/entrar", json={"nome": "Mestre Um", "senha": "1111"}, base_url=interno)
    return chefe.post("/api/convites", json={"nome": nome, "tipo": "publicador"}, base_url=interno).get_json()


app.PUBLIC_URL = ""
assert novo_convite("Link Local")["link"] == ""
app.PUBLIC_URL = "https://anotar.fgc.app.br"
r = novo_convite("Link Publico")
assert r["link"] == "https://anotar.fgc.app.br/#convite=" + r["token"] and r["link"].startswith("https://anotar.fgc.app.br/")
assert fora.post("/api/convite/consultar", json={"token": r["token"]}).status_code == 200
import subprocess  # a variável é lida ao iniciar, e a barra no fim não duplica
lido = subprocess.run([sys.executable, "-c", "import app; print(app.PUBLIC_URL)"], env={**os.environ, "ANOTAR_PUBLIC_URL": "https://anotar.fgc.app.br/"}, capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(__file__))).stdout.strip()
assert lido == "https://anotar.fgc.app.br", lido
app.PUBLIC_URL = ""
# ---------- cards por endereço, nova tentativa e correção (banco novo) ----------
app.DB, app.PUBLIC_URL = os.path.join(tempfile.mkdtemp(), "v6.db"), ""
app.ENVIOS.clear()
for nome, senha, tipo in (("Mestre Um", "1111", "master"), ("Diri Gente", "2222", "dirigente"), ("Ana Pub", "3333", "publicador"), ("Beto Pub", "4444", "publicador")):
    app.salvar_usuario(nome, "", senha, tipo)
m, d, ana, beto = (logar(n, s)[0] for n, s in (("Mestre Um", "1111"), ("Diri Gente", "2222"), ("Ana Pub", "3333"), ("Beto Pub", "4444")))
hj = date.today().isoformat()
base = {"data": hj, "hora": "00:01", "endereco": "Rua Card", "numero": "10", "visita": 1, "resultado": "nc", "obs": ""}


def env(cli, ok=201, **x):
    app.ENVIOS.clear()
    r = cli.post("/api/visitas", json={**base, **x})
    assert r.status_code == ok, (r.status_code, r.get_json())
    return r.get_json()


def cards(cli, q="", **p):
    r = cli.get("/api/visitas", query_string={"agrupar": 1, "q": q, "hoje": hj, **p})
    assert r.status_code == 200, r.get_json()
    return r.get_json(), r.headers


def meus(cli):
    return cards(cli, aparelho="z")[0]


def um(cli, q):
    [c] = cards(cli, q)[0]
    return c


# NC de manhã → nova tentativa à tarde → RE, no mesmo card
v1 = env(ana, hora="00:01")["id"]
c = um(ana, "rua card")
assert (c["falou"], c["visita"], c["pode_tentar"], len(c["tentativas"])) == (False, 1, True, 1)
assert meus(ana)[0]["nc_hoje"]
env(ana, hora="00:02", visita=2, resultado="re", continua=v1, chave="tarde", contato="Seu Rui", consentiu=True, proximo_dia="2027-01-05")
env(ana, ok=200, hora="00:02", visita=2, resultado="re", continua=v1, chave="tarde")  # reenvio offline não duplica
c = um(ana, "rua card")
assert [t["resultado"] for t in c["tentativas"]] == ["nc", "re"] and c["resultado"] == "re" and c["falou"] and c["acomp"]
assert not meus(ana)[0]["nc_hoje"] and len(agenda(ana)["minhas"]) == 1
env(ana, hora="00:03", visita=3, resultado="eb", continua=v1)  # mesmo caso: a mesma ficha
assert [(f["tipo"], f["dia"]) for f in agenda(ana)["minhas"]] == [("eb", "2027-01-05")]
# outro perfil: só atendido/não atendido e "já tem acompanhamento", nunca RE/EB (publicador nem vê o card de outro)
assert cards(beto, "rua card")[0] == []
c = um(d, "rua card")
assert c["acompanhado"] and not c["pode_tentar"] and c["acomp"] is None
assert [t["resultado"] for t in c["tentativas"]] == ["nc", "", ""] and not any(t["pode_corrigir"] or t["obs"] or t["correcoes"] for t in c["tentativas"])
env(beto, ok=403, hora="00:04", continua=v1)  # card desatualizado: o servidor segura
env(beto, ok=403, hora="00:04")  # digitando o endereço à mão também

# unidades no mesmo número e Sem número não se misturam
env(ana, endereco="Rua Predio", complemento="Apto 101")
env(beto, endereco="Rua Predio", complemento="apartamento 101")
env(ana, endereco="Rua Predio", complemento="Apto 202")
assert len(env(ana, ok=409, endereco="Rua Predio")["parecidos"]) == 2  # sem complemento num prédio: pergunta
env(ana, endereco="Rua Predio", distinta=True)  # confirmou que é outra: fica num card só dela, sem juntar
env(beto, endereco="Rua Predio", distinta=True)
lista, h = cards(m, "rua predio")
assert sorted(len(c["tentativas"]) for c in lista) == [1, 1, 1, 2] and h["X-Total"] == "4" and h["X-Tentativas"] == "5"
sn = env(ana, endereco="Rua Sn", numero="S/N")["id"]
env(ana, endereco="Rua Sn", numero="S/N", distinta=True)
assert len(cards(ana, "rua sn")[0]) == 2
env(ana, endereco="Rua Sn", numero="S/N", visita=2, hora="00:05", continua=sn, resultado="re")  # "Nova tentativa" liga de propósito
assert sorted(len(c["tentativas"]) for c in cards(ana, "rua sn")[0]) == [1, 2]
ligado = next(c for c in cards(ana, "rua sn")[0] if len(c["tentativas"]) == 2)
assert ligado["acomp"]
env(ana, endereco="Rua Sn", numero="S/N", visita=3, hora="00:06", continua=sn, resultado="re")
assert sum(f["endereco"] == "Rua Sn" for f in agenda(ana)["minhas"]) == 1  # a ficha sem número não duplica

# retorno em NC de colega; e o atalho "NC de hoje" some sem contar o que o colega viu
nc = env(ana, endereco="Rua Colega")["id"]
assert um(d, "rua colega")["pode_tentar"]
env(beto, endereco="Rua Colega", visita=2, hora="00:07", resultado="conversa", continua=nc)
assert [t["nomes"] for t in um(beto, "rua colega")["tentativas"]] == [["Beto Pub"]]  # só a dele
c = um(m, "rua colega")
assert len(c["tentativas"]) == 2 and c["nomes"] == ["Beto Pub"]
[meu] = [c for c in meus(ana) if c["endereco"] == "Rua Colega"]
assert not meu["nc_hoje"] and len(meu["tentativas"]) == 1 and meu["resultado"] == "nc" and "Beto" not in str(meu)
env(d, ok=403, endereco="Rua Colega", visita=3, hora="00:08", continua=nc)  # já não está como NC

# bloqueio por pedido para não visitar, inclusive com card velho
nv = env(ana, endereco="Rua Parar")["id"]
env(ana, endereco="Rua Parar", hora="00:09", resultado="nao_visitar", continua=nv)
assert not um(d, "rua parar")["pode_tentar"] and not um(ana, "rua parar")["pode_tentar"]
env(beto, ok=403, endereco="Rua Parar", continua=nv)
env(ana, ok=403, endereco="Rua Parar", continua=nv)
assert not any(c["nc_hoje"] for c in meus(ana) if c["endereco"] == "Rua Parar")

# paginação por local e filtros
todos, h = cards(m)
total = int(h["X-Total"])
assert total == len(todos) and int(h["X-Tentativas"]) > total
vistos, antes = [], ""
while True:
    pagina, h = cards(m, limite=3, antes=antes)
    vistos += [c["chave"] for c in pagina]
    assert h["X-Total"] == str(total)
    if h["X-Mais"] == "0":
        break
    u = pagina[-1]
    antes = f"{u['data']}|{u['hora']}|{u['id']}"
assert vistos == [c["chave"] for c in todos] and len(set(vistos)) == total
nao = cards(m, falou="nao")[0]
assert nao and not any(c["falou"] for c in nao) and "rua|10|" not in [c["chave"] for c in nao]
beto_id = beto.get("/api/eu").get_json()["id"]
assert {c["endereco"] for c in cards(m, publicador=f"id:{beto_id}")[0]} == {"Rua Predio", "Rua Colega"}
assert cards(m, de="2020-01-01")[0] == []


# correção: muda só aquela tentativa, anota o que mudou e não mexe na agenda sem avisar
def corrigir(cli, i, ok=200, **x):
    r = cli.put(f"/api/visitas/{i}", json={**base, **x})
    assert r.status_code == ok, (r.status_code, r.get_json())
    return r.get_json()


def contar():
    with app.closing(app.db()) as con:
        return con.execute("SELECT COUNT(*) FROM visitas").fetchone()[0], con.execute("SELECT COUNT(*) FROM acompanhamentos").fetchone()[0]


e = env(ana, endereco="Rua Erro", hora="00:10", obs="antes")["id"]
n = contar()
corrigir(beto, e, ok=404, endereco="Rua Erro", hora="00:11")
corrigir(d, e, ok=404, endereco="Rua Erro", hora="00:11")  # dirigente sem relação com o registro
corrigir(ana, e, endereco="Rua Erro", hora="00:11", obs="depois")
[t] = um(ana, "rua erro")["tentativas"]
assert (t["hora"], t["obs"], t["pode_corrigir"]) == ("00:11", "depois", True) and contar() == n
[x] = t["correcoes"]
assert x["autor"] == "Ana Pub" and "Hora: 00:10 → 00:11" in x["texto"] and "antes" not in x["texto"] and x["quando"] > 0
assert cards(beto, "rua erro")[0] == []  # publicador não vê o registro de outro
r = corrigir(ana, e, ok=409, endereco="Rua Erro", hora="00:11", resultado="re", obs="depois")
assert "aberto" in r["erro"] and contar() == n  # sem confirmar, nada muda
corrigir(ana, e, endereco="Rua Erro", hora="00:11", resultado="re", obs="depois", confirmar=True)
assert contar() == (n[0], n[1] + 1)
fid = um(ana, "rua erro")["acomp"]
acao(ana, fid, "agendar", dia="2027-02-02")
r = corrigir(ana, e, ok=409, endereco="Rua Certa", hora="00:11", resultado="re", obs="depois")
assert "endereço do acompanhamento" in r["erro"]
corrigir(ana, e, endereco="Rua Certa", hora="00:11", resultado="re", obs="depois", confirmar=True)
f = ficha(ana, fid)
assert (f["endereco"], f["dia"], f["estado"], f["dono"]) == ("Rua Certa", "2027-02-02", "ativo", True)
r = corrigir(ana, e, ok=409, endereco="Rua Certa", hora="00:11", resultado="nc", obs="depois")
assert "continuam como estão" in r["erro"]
corrigir(ana, e, endereco="Rua Certa", hora="00:11", resultado="nc", obs="depois", confirmar=True)
f = ficha(ana, fid)
assert (f["dia"], f["estado"], f["tipo"]) == ("2027-02-02", "ativo", "re") and "Resultado: RE · Revisitar → NC" in textos(ana, fid)
assert contar() == (n[0], n[1] + 1)
# master e dirigente: o que digitaram, ou o de uma ficha liberada para eles
corrigir(d, e, ok=404, endereco="Rua Certa", hora="00:12")
did = d.get("/api/eu").get_json()["id"]
acao(ana, fid, "acesso", usuario=did, pode=True)
corrigir(d, e, endereco="Rua Certa", hora="00:12", obs="depois")
assert ficha(ana, fid)["dono"] and um(ana, "rua certa")["tentativas"][0]["correcoes"][-1]["autor"] == "Diri Gente"
papel = env(d, endereco="Rua Papelzinho", hora="", em_nome=f"id:{beto_id}")["id"]
corrigir(d, papel, endereco="Rua Papelzinho", hora="", obs="ok")
assert um(beto, "rua papelzinho")["tentativas"][0]["pode_corrigir"]
assert fora.put(f"/api/visitas/{e}", json=base).status_code == 401
# tema claro travado e cor da campanha no navegador e no app instalado
pagina = fora.get("/").get_data(as_text=True)
assert '<meta name="color-scheme" content="only light">' in pagina and "color-scheme: only light;" in pagina and 'content="#ff8000"' in pagina
assert fora.get("/manifest.webmanifest").get_json(force=True)["theme_color"] == "#ff8000"
# ---------- numeração automática (banco novo) ----------
app.DB = os.path.join(tempfile.mkdtemp(), "v7.db")
for nome, senha, tipo in (("Diri Gente", "2222", "dirigente"), ("Ana Pub", "3333", "publicador")):
    app.salvar_usuario(nome, "", senha, tipo)
d, ana = (logar(n, s)[0] for n, s in (("Diri Gente", "2222"), ("Ana Pub", "3333")))
ontem = (date.today() - timedelta(days=1)).isoformat()
base = {"data": ontem, "hora": "10:00", "endereco": "Rua Num", "numero": "3", "resultado": "nc", "obs": ""}
um_dia = env(ana, chave="a")
assert um_dia["visita"] == 1
assert env(ana, data=hj, hora="00:01", continua=um_dia["id"])["visita"] == 2  # retorno no dia seguinte não reinicia
assert env(ana, ok=200, chave="a")["visita"] == 1  # reenvio offline: mesmo registro e número
assert [env(ana, data=hj, hora="00:01")["visita"] for _ in range(4)] == [3, 4, 5, 6]  # sem limite de cinco
papel = env(d, data="2026-01-02", hora="", em_nome=f"id:{ana.get('/api/eu').get_json()['id']}")
assert papel["visita"] == 7  # ficha de papel antiga não renumera as outras
linha = um(ana, "rua num")["tentativas"]
assert [t["visita"] for t in linha] == [7, 1, 2, 3, 4, 5, 6] and linha[0]["data"] == "2026-01-02" and um(ana, "rua num")["visita"] == 6
corrigir(ana, um_dia["id"], data=ontem, hora="10:30", endereco="Rua Num", numero="3", resultado="nc", visita=50)
assert next(t for t in um(ana, "rua num")["tentativas"] if t["id"] == um_dia["id"])["visita"] == 1
# apartamentos não se misturam
assert [env(ana, endereco="Rua Ap", complemento=x)["visita"] for x in ("Apto 1", "Apto 2", "apartamento 1")] == [1, 1, 2]
# Sem número: sozinho começa do 1; pelo card ou pela ficha da agenda continua a sequência
sn = env(ana, endereco="Rua Sem", numero="S/N")
assert env(ana, endereco="Rua Sem", numero="S/N", distinta=True)["visita"] == 1
r = env(ana, endereco="Rua Sem", numero="S/N", hora="10:05", continua=sn["id"], resultado="re")
assert r["visita"] == 2
ficha_sn = agenda(ana)["minhas"][0]["id"]
assert env(ana, endereco="Rua Sem", numero="S/N", hora="10:06", acomp=ficha_sn)["visita"] == 3
assert sorted(len(x["tentativas"]) for x in cards(ana, "rua sem")[0]) == [1, 3]
# dois envios simultâneos no mesmo local
import threading
clientes = [logar(n, s)[0] for n, s in (("Ana Pub", "3333"), ("Diri Gente", "2222"))] * 4
saiu = []
app.ENVIOS.clear()
fios = [threading.Thread(target=lambda c=c: saiu.append(c.post("/api/visitas", json={**base, "endereco": "Rua Junto"}).get_json()["visita"])) for c in clientes]
for f in fios:
    f.start()
for f in fios:
    f.join()
assert sorted(saiu) == list(range(1, 9)), saiu
# ---------- um card por unidade, união, edição e exclusão pelo Master (banco novo, dados fictícios) ----------
app.DB = os.path.join(tempfile.mkdtemp(), "v8.db")
for nome, senha, tipo in (("Mestre Um", "1111", "master"), ("Diri Gente", "2222", "dirigente"), ("Ana Pub", "3333", "publicador"), ("Beto Pub", "4444", "publicador")):
    app.salvar_usuario(nome, "", senha, tipo)
m, d, ana, beto = (logar(n, s)[0] for n, s in (("Mestre Um", "1111"), ("Diri Gente", "2222"), ("Ana Pub", "3333"), ("Beto Pub", "4444")))
mid, did, aid_ana, bid = (x.get("/api/eu").get_json()["id"] for x in (m, d, ana, beto))
base = {"data": hj, "hora": "00:01", "endereco": "Rua Torre", "numero": "100", "resultado": "nc", "obs": ""}
# grafias equivalentes da mesma unidade: um card, números em sequência
assert env(ana, complemento="Torre 1 Apto 1001")["visita"] == 1
assert env(beto, bloco="T1", apto="Ap 1001")["visita"] == 2
assert env(ana, complemento="t.1, apartamento 1001", hora="00:02")["visita"] == 3
[card] = cards(m, "rua torre")[0]
assert len(card["tentativas"]) == 3 and card["unidade"] == "t.1, apartamento 1001"
u = ana.post("/api/ultima", json={**base, "bloco": "Torre 1", "apto": "1001"}).get_json()
assert u["existe"]["chave"] == card["chave"] and u["existe"]["pode_tentar"]
# "T1 ao 1001": nunca equivale sozinho; sugere e pede confirmação
r = env(ana, ok=409, complemento="T1 ao 1001")
assert [p["chave"] for p in r["parecidos"]] == [card["chave"]] and "ao" in r["dica"]
assert "parecidos" in ana.post("/api/ultima", json={**base, "complemento": "T1 ao 1001"}).get_json()
assert env(ana, complemento="T1 ao 1001", card=card["chave"], chave="ao-1")["visita"] == 4  # "é este": entra no mesmo card
assert env(ana, ok=200, complemento="T1 ao 1001", card=card["chave"], chave="ao-1")["visita"] == 4  # reenvio offline
assert len(um(m, "rua torre")["tentativas"]) == 4
assert "parecidos" in env(ana, ok=409, complemento="T1 ao 1001")  # confirmar uma vez não vira equivalência
env(ana, ok=409, complemento="T1 ao 1001", card="rua inexistente|1|||")
# apartamentos e torres diferentes: cards distintos, sem pergunta
assert env(ana, complemento="Torre 1 Apto 1002")["visita"] == 1
assert env(ana, bloco="Torre 2", apto="1001")["visita"] == 1
assert len(cards(m, "rua torre")[0]) == 3
# bloco ausente: pergunta; "é outra unidade" cria sem juntar
r = env(ana, ok=409, apto="1001")
assert len(r["parecidos"]) == 2  # torre 1 e torre 2
assert env(ana, apto="1001", distinta=True)["visita"] == 1 and len(cards(m, "rua torre")[0]) == 4
# imóvel S/N: pergunta; "Nova tentativa" no card liga com segurança
sn = env(ana, endereco="Rua Sem Numero", numero="S/N", complemento="casa verde")
assert env(ana, ok=409, endereco="Rua Sem Numero", numero="S/N", complemento="casa verde")["parecidos"][0]["id"] == sn["id"]
assert env(ana, endereco="Rua Sem Numero", numero="S/N", complemento="casa verde", continua=sn["id"])["visita"] == 2
assert env(ana, endereco="Rua Sem Numero", numero="S/N", distinta=True)["visita"] == 1
assert sorted(len(x["tentativas"]) for x in cards(m, "sem numero")[0]) == [1, 2]
# envios simultâneos (grafias diferentes da mesma unidade) e reenvio: números sem repetir, sem duplicar
grafias = [{"complemento": "Torre 3 Apto 7"}, {"bloco": "T3", "apto": "7"}, {"complemento": "bl 3 ap 7"}, {"bloco": "3", "apto": "Apto 7"}] * 2
saiu = []
clientes = [logar(n, s)[0] for n, s in (("Ana Pub", "3333"), ("Beto Pub", "4444"))] * 4
app.ENVIOS.clear()
fios = [threading.Thread(target=lambda cl=cl, gf=gf, i=i: saiu.append(cl.post("/api/visitas", json={**base, **gf, "chave": f"sim-{i}"}).get_json()["visita"])) for i, (cl, gf) in enumerate(zip(clientes, grafias))]
[f.start() for f in fios], [f.join() for f in fios]
assert sorted(saiu) == list(range(1, 9)), saiu
assert all(clientes[i].post("/api/visitas", json={**base, **grafias[i], "chave": f"sim-{i}"}).status_code == 200 for i in range(8))
assert len([c_ for c_ in cards(m, "rua torre")[0] if len(c_["tentativas"]) == 8]) == 1
# ícone pelo perfil de quem fez (pelo ID), não de quem digitou
assert {t["autor_tipo"] for c_ in cards(m, "rua torre")[0] for t in c_["tentativas"]} == {"publicador"}
env(m, endereco="Rua Icone", numero="1")
env(d, endereco="Rua Icone", numero="2")
pid = d.post("/api/publicadores", json={"nome": "Sem Conta"}).get_json()["id"]
env(d, endereco="Rua Icone", numero="3", hora="", em_nome=f"pub:{pid}")
env(m, endereco="Rua Icone", numero="4", hora="", em_nome=f"id:{did}")
assert {c_["numero"]: c_["autor_tipo"] for c_ in cards(m, "rua icone")[0]} == {"1": "master", "2": "dirigente", "3": "publicador", "4": "dirigente"}

# união de duplicados com NC e EB: agenda, números e autores preservados; NC mais recente não encerra o EB
base = {**base, "endereco": "Rua Une", "numero": "5"}
nc = env(beto, complemento="Ap 12")
assert env(ana, ok=409, complemento="Bloco A Ap 12")  # parece o mesmo: pergunta
eb = env(ana, complemento="Bloco A Ap 12", distinta=True, resultado="eb", proximo_dia="2027-03-03", contato="Dona Fictícia", consentiu=True)
[ficha_eb] = [f for f in agenda(ana)["minhas"] if f["endereco"] == "Rua Une"]
assert len(cards(m, "rua une")[0]) == 2
k_nc = next(c_["chave"] for c_ in cards(m, "rua une")[0] if c_["id"] == nc["id"])
k_eb = next(c_["chave"] for c_ in cards(m, "rua une")[0] if c_["id"] == eb["id"])
assert ana.get("/api/cards/parecidos", query_string={"chave": k_nc}).status_code == 403
par = m.get("/api/cards/parecidos", query_string={"chave": k_nc}).get_json()
assert [o["chave"] for o in par["outros"]] == [k_eb] and any("EB" in v_ for v_ in par["outros"][0]["vinculos"])
for cli in (ana, d):
    assert cli.post("/api/cards/unir", json={"de": k_nc, "para": k_eb}).status_code == 403
assert m.post("/api/cards/unir", json={"de": k_nc, "para": k_eb}).status_code == 200
[unido] = cards(m, "rua une")[0]
assert [(t["visita"], t["nomes"]) for t in unido["tentativas"]] == [(1, ["Beto Pub"]), (1, ["Ana Pub"])] and unido["acompanhado"]
assert agenda(ana)["minhas"][0]["id"] == ficha_eb["id"] and ficha(ana, ficha_eb["id"])["dia"] == "2027-03-03"
assert env(ana, complemento="Ap 12", hora="00:05")["visita"] == 2  # grafia do card unido: mesmo card, próximo número
f = ficha(ana, ficha_eb["id"])
assert (f["estado"], f["tipo"], f["dia"]) == ("ativo", "eb", "2027-03-03")
# quem não tem acesso à agenda: só "Já tem acompanhamento", inclusive pela outra grafia
env(beto, ok=403, complemento="Ap 12", hora="00:06")
c_ = um(beto, "rua une")
assert c_["acompanhado"] and not c_["pode_tentar"] and c_["acomp"] is None and "eb" not in [t["resultado"] for t in c_["tentativas"]]
assert beto.post("/api/ultima", json={**base, "complemento": "Ap 12"}).get_json().get("meu") is None
# dois cards com acompanhamento ativo: o Master resolve antes de unir
env(ana, endereco="Rua Conflito", complemento="Ap 1", resultado="re")
env(beto, endereco="Rua Conflito", complemento="Bloco 9 Ap 1", resultado="re", distinta=True)
k1, k2 = (c_["chave"] for c_ in cards(m, "rua conflito")[0])
r = m.post("/api/cards/unir", json={"de": k1, "para": k2})
assert r.status_code == 409 and "Resolva" in r.get_json()["erro"] and len(cards(m, "rua conflito")[0]) == 2

# corrigir: lápis em qualquer tentativa permitida, inclusive a primeira; mesma tentativa, número e autoria
base = {**base, "endereco": "Rua Torre", "numero": "100", "complemento": "Torre 1 Apto 1001"}
primeira = next(c_ for c_ in cards(m, "rua torre")[0] if c_["chave"] == card["chave"])["tentativas"][0]
assert primeira["visita"] == 1 and primeira["pode_corrigir"] and primeira["pode_excluir"]
corrigir(beto, primeira["id"], ok=404, hora="00:09")  # publicador: só as próprias
corrigir(d, primeira["id"], ok=404, hora="00:09")  # dirigente: escopo de antes
corrigir(m, primeira["id"], hora="00:09", obs="hora corrigida")
t = next(c_ for c_ in cards(m, "rua torre")[0] if c_["chave"] == card["chave"])["tentativas"]
t1 = next(x for x in t if x["id"] == primeira["id"])
assert (t1["visita"], t1["hora"], t1["nomes"]) == (1, "00:09", ["Ana Pub"]) and "Hora: 00:01 → 00:09" in t1["correcoes"][0]["texto"]
outra = next(c_ for c_ in cards(ana, "rua torre")[0] if c_["unidade"] == "Torre 1 Apto 1002")
r = corrigir(ana, outra["id"], ok=409, complemento="Torre 1 Apto 1001")  # mudar a unidade não une sem confirmar
assert "já está cadastrado" in r["erro"] and len(cards(m, "rua torre")[0]) == 5
corrigir(ana, outra["id"], complemento="Torre 1 Apto 1001", confirmar=True)
assert len(cards(m, "rua torre")[0]) == 4

# excluir: só Master, com prévia, motivo, auditoria e contagem revalidada
alvo_card = next(c_ for c_ in cards(m, "rua torre")[0] if c_["chave"] == card["chave"])
ult = alvo_card["tentativas"][-1]
vizinhos = sorted((c_["chave"], len(c_["tentativas"])) for c_ in cards(m, "rua torre")[0] if c_["chave"] != card["chave"])
for cli in (ana, d):
    assert cli.post(f"/api/visitas/{ult['id']}/excluir", json={"motivo": "teste"}).status_code == 403
    assert cli.post("/api/cards/excluir", json={"chave": card["chave"], "n": 1, "motivo": "teste"}).status_code == 403
    assert cli.get("/api/auditoria").status_code == 403
p_ = m.post(f"/api/visitas/{ult['id']}/excluir", json={"previa": True}).get_json()
assert p_["n"] == 1 and p_["restam"] == len(alvo_card["tentativas"]) - 1 and "tentativa" in p_["alvo"]
assert m.post(f"/api/visitas/{ult['id']}/excluir", json={"motivo": ""}).status_code == 400
assert m.post(f"/api/visitas/{ult['id']}/excluir", json={"motivo": "lançado em dobro"}).status_code == 200
assert m.post(f"/api/visitas/{ult['id']}/excluir", json={"motivo": "de novo"}).status_code == 404
depois = next(c_ for c_ in cards(m, "rua torre")[0] if c_["chave"] == card["chave"])
assert len(depois["tentativas"]) == len(alvo_card["tentativas"]) - 1 and depois["id"] == depois["tentativas"][-1]["id"] != ult["id"]
assert sorted((c_["chave"], len(c_["tentativas"])) for c_ in cards(m, "rua torre")[0] if c_["chave"] != card["chave"]) == vizinhos
assert env(ana, ok=200, complemento="T1 ao 1001", card=card["chave"], chave="ao-1")["id"]  # reenvio da fila não recria
maior = max(t["visita"] for t in alvo_card["tentativas"])
assert env(ana, hora="00:10")["visita"] == maior + 1  # número excluído não é reutilizado
# o card inteiro, mesmo vendo filtrado: a contagem é a do card todo e é conferida de novo
n_total = next(c_ for c_ in cards(m, "rua torre", publicador=f"id:{bid}")[0] if c_["chave"] == card["chave"])["n_total"]
prev = m.post("/api/cards/excluir", json={"chave": card["chave"], "previa": True}).get_json()
assert prev["n"] == n_total == len(next(c_ for c_ in cards(m, "rua torre")[0] if c_["chave"] == card["chave"])["tentativas"])
env(beto, hora="00:11")  # alguém registrou no meio do caminho
r = m.post("/api/cards/excluir", json={"chave": card["chave"], "n": prev["n"], "motivo": "endereço inexistente"})
assert r.status_code == 409 and r.get_json()["n"] == prev["n"] + 1
assert m.post("/api/cards/excluir", json={"chave": card["chave"], "n": prev["n"] + 1, "motivo": "endereço inexistente"}).status_code == 200
assert all(c_["chave"] != card["chave"] for c_ in cards(m, "rua torre")[0])
assert sorted((c_["chave"], len(c_["tentativas"])) for c_ in cards(m, "rua torre")[0]) == vizinhos
# agenda, RE/EB e bloqueio ficam: excluir o card unido mantém o EB e avisa
k_une = um(m, "rua une")["chave"]
pv = m.post("/api/cards/excluir", json={"chave": k_une, "previa": True}).get_json()
assert any("EB" in v_ for v_ in pv["vinculos"])
assert m.post("/api/cards/excluir", json={"chave": k_une, "n": pv["n"], "motivo": "teste de vínculo"}).status_code == 200
assert ficha(ana, ficha_eb["id"])["estado"] == "ativo" and cards(m, "rua une")[0] == []
aud = m.get("/api/auditoria").get_json()
assert {"excluir_tentativa", "excluir_card", "unir_cards"} <= {a_["acao"] for a_ in aud} and any("lançado em dobro" in a_["detalhe"] and a_["autor"] == "Mestre Um" for a_ in aud)

# ---------- Admin → Usuários (vínculo, convite, inativar, excluir, permissões) ----------
lista_u = lambda: {u_["nome"]: u_ for u_ in m.get("/api/usuarios").get_json()}
assert lista_u()["Ana Pub"]["vinculo"] == "" and lista_u()["Ana Pub"]["situacao"] == "ativo"  # antigos: Não informado
r = m.post("/api/convites", json={"nome": "Nova Pessoa", "tipo": "publicador", "vinculo": "fora"})
assert r.status_code == 201
t1, nid = r.get_json()["token"], r.get_json()["id"]
assert (lista_u()["Nova Pessoa"]["situacao"], lista_u()["Nova Pessoa"]["vinculo"]) == ("pendente", "fora")
assert logar("Nova Pessoa", "")[1] == 401  # sem aceitar, sem acesso
assert m.post("/api/convites", json={"nome": "X Y", "tipo": "publicador", "vinculo": "outro"}).status_code == 400
assert d.post("/api/convites", json={"nome": "Convite Dirigente", "tipo": "publicador", "vinculo": "sarandi"}).status_code == 400  # vínculo é do master
assert d.post("/api/convites", json={"nome": "Convite Dirigente", "tipo": "publicador"}).status_code == 201  # dirigente segue convidando
assert d.post("/api/convites", json={"nome": "Outro Dirigente", "tipo": "dirigente"}).status_code == 403
# gerar novo convite invalida o anterior
t2 = m.post(f"/api/usuarios/{nid}/convite", json={}).get_json()["token"]
assert aceitar(t1, "1234")[1].status_code == 410
nova, r = aceitar(t2, "1234")
assert r.status_code == 201 and r.get_json()["id"] == nid and lista_u()["Nova Pessoa"]["situacao"] == "ativo"
assert aceitar(t2, "5678")[1].status_code == 410
assert m.post(f"/api/usuarios/{nid}/convite", json={}).status_code == 409  # não redefine senha de conta ativa
# editar nome, perfil e vínculo (perfil pede confirmação)
r = m.put(f"/api/usuarios/{nid}", json={"nome": "Nova Pessoa", "tipo": "dirigente", "vinculo": "sarandi"})
assert r.status_code == 409 and r.get_json()["confirmar"]
assert m.put(f"/api/usuarios/{nid}", json={"nome": "Nova  pessoa silva", "tipo": "dirigente", "vinculo": "sarandi", "confirmar": True}).status_code == 200
assert (lista_u()["Nova Pessoa Silva"]["tipo"], lista_u()["Nova Pessoa Silva"]["vinculo"]) == ("dirigente", "sarandi")
assert nova.get("/api/eu").get_json()["tipo"] == "dirigente"
assert m.put(f"/api/usuarios/{mid}", json={"nome": "Mestre Um", "tipo": "dirigente", "vinculo": "", "confirmar": True}).status_code == 403
assert m.put(f"/api/usuarios/{mid}", json={"nome": "Mestre Um", "tipo": "master", "vinculo": "sarandi"}).status_code == 200  # o próprio vínculo pode
assert m.put(f"/api/usuarios/{nid}", json={"nome": "Ana Pub", "tipo": "dirigente", "vinculo": "sarandi"}).status_code == 409  # nome ocupado
# inativar: com RE/EB ativos, mostra o que transferir; o master transfere; a sessão cai; reativar devolve a mesma conta
r = m.post(f"/api/usuarios/{aid_ana}/ativo", json={"ativo": False, "confirmar": True})
assert r.status_code == 409 and r.get_json()["fichas"] and all("contato" not in f_ for f_ in r.get_json()["fichas"])
for f_ in r.get_json()["fichas"]:
    assert ana.post(f"/api/acompanhamentos/{f_['id']}/reatribuir", json={"para": bid}).status_code == 403
    assert m.post(f"/api/acompanhamentos/{f_['id']}/reatribuir", json={"para": bid}).status_code == 200
assert m.post(f"/api/usuarios/{aid_ana}/ativo", json={"ativo": False, "confirmar": True}).status_code == 200
assert ana.get("/api/eu").status_code == 401 and logar("Ana Pub", "3333")[1] == 403
antes_ = cards(m, "rua torre")[0]
assert m.post(f"/api/usuarios/{aid_ana}/convite", json={}).status_code == 409  # convite não reativa
assert m.post(f"/api/usuarios/{aid_ana}/ativo", json={"ativo": True, "confirmar": True}).status_code == 200
ana, s_ = logar("Ana Pub", "3333")
assert s_ == 200 and ana.get("/api/eu").get_json()["id"] == aid_ana and cards(m, "rua torre")[0] == antes_
assert len([u_ for u_ in m.get("/api/usuarios").get_json() if u_["nome"] == "Ana Pub"]) == 1
# excluir: conta com visitas não; conta sem histórico sim
r = m.delete(f"/api/usuarios/{aid_ana}")
assert r.status_code == 409 and r.get_json()["pode_inativar"]
cid = lista_u()["Convite Dirigente"]["id"]
assert m.delete(f"/api/usuarios/{cid}").status_code == 200 and "Convite Dirigente" not in lista_u()
# Dirigente e Publicador não chamam a gestão de usuários pela API
for cli in (d, ana):
    for metodo, url, corpo_ in (("get", "/api/usuarios", None), ("put", f"/api/usuarios/{bid}", {"nome": "Beto Pub", "tipo": "master", "vinculo": "", "confirmar": True}),
                                ("post", f"/api/usuarios/{bid}/ativo", {"ativo": False, "confirmar": True}), ("delete", f"/api/usuarios/{nid}", None),
                                ("post", f"/api/usuarios/{nid}/convite", {}), ("put", f"/api/usuarios/{bid}/senha", {"senha": "0000"}), ("get", "/api/auditoria", None)):
        assert getattr(cli, metodo)(url, json=corpo_).status_code == 403, (url, cli)
assert lista_u()["Beto Pub"]["tipo"] == "publicador" and lista_u()["Beto Pub"]["situacao"] == "ativo"
# auditoria das ações administrativas, sem senha nem link
aud = m.get("/api/auditoria").get_json()
assert {"novo_usuario", "convite", "editar_usuario", "inativar", "ativar", "excluir_usuario", "reatribuir"} <= {a_["acao"] for a_ in aud}
assert not any(t1 in a_["detalhe"] or t2 in a_["detalhe"] or "1234" in a_["detalhe"] for a_ in aud)

print("OK")
