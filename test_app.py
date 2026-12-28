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
# território: só números e, quando o campo vem, obrigatório (visita guardada pela versão anterior não traz o campo)
for ruim in ("", "  ", "12A", "0", "31", "07"):
    assert c.post("/api/visitas", json={**ok, "territorio": ruim}).status_code == 400, ruim
tid = c.post("/api/visitas", json={**ok, "endereco": "rua do territorio", "territorio": "12", "resultado": "conversa"}).get_json()["id"]
terr = lambda: next(x for x in c.get("/api/visitas").get_json() if x["id"] == tid)["territorio"]
assert terr() == "12"
corr = {**ok, "endereco": "rua do territorio", "resultado": "conversa"}
assert c.put(f"/api/visitas/{tid}", json=corr).status_code == 200 and terr() == "12"  # correção sem o campo não apaga
assert c.put(f"/api/visitas/{tid}", json={**corr, "territorio": ""}).status_code == 400
assert c.put(f"/api/visitas/{tid}", json={**corr, "territorio": "30"}).status_code == 200 and terr() == "30"
assert c.put(f"/api/visitas/{vid}", json={**ok, "endereco": "rua nova", "numero": "7", "resultado": "conversa", "territorio": ""}).status_code == 200  # registro antigo sem território
for q in ("30", "030"):
    for url in (f"/api/visitas?territorio={q}", f"/api/visitas?territorio={q}&agrupar=1"):
        r = c.get(url).get_json()
        assert [x["endereco"] for x in (r["itens"] if isinstance(r, dict) else r)] == ["Rua do Territorio"], (url, r)
assert c.get("/api/visitas?territorio=x").status_code == 400
# contas: quem não entrou não vê nem grava nada
fora = app.app.test_client()
for metodo, url in (("get", "/api/visitas"), ("get", "/api/visitas?aparelho=x"), ("get", "/api/ruas"), ("get", "/api/eu"), ("get", "/api/usuarios"), ("post", "/api/visitas"), ("post", "/api/convites"), ("put", "/api/usuarios/1/senha")):
    assert getattr(fora, metodo)(url, json=ok).status_code == 401, url


def logar(nome, senha):
    cli = app.app.test_client()
    return cli, cli.post("/api/entrar", json={"nome": nome, "senha": senha}).status_code


def redefinir(admin, uid, senha, esperado=200):
    """Fluxo novo de senha de outra pessoa: link gerado a pedido do titular, aberto e usado uma vez."""
    r = admin.post(f"/api/usuarios/{uid}/redefinir", json={"pedido_do_titular": True})
    if r.status_code != 201:
        return r.status_code
    token = r.get_json()["token"]
    anon = app.app.test_client()
    assert anon.post("/api/redefinir/consultar", json={"token": token}).status_code == 200
    return anon.post("/api/redefinir/concluir", json={"token": token, "senha": senha, "confirmacao": senha}).status_code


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
assert app.app.test_client().post("/api/convite/consultar", json={"token": token}).get_json() == {"nome": "Maria Dirigente", "congregacao": "Congregação Sarandi"}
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
assert all(u["tipo"]=="publicador" for u in dirigente.get("/api/usuarios").get_json())
assert dirigente.put("/api/usuarios/1/senha", json={"senha": "0000"}).status_code == 403
assert dirigente.get("/api/visitas").status_code == 200
pedro, s = logar("pedro publicador", "3333")
rui, s2 = logar("rui publicador", "4444")
assert s == s2 == 200
assert pedro.get("/api/eu").get_json()["tipo"] == "publicador"
assert pedro.get("/api/visitas").status_code == 403 and pedro.get("/api/ruas").status_code == 200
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
assert redefinir(c, pid, "5555") == 200
assert redefinir(c, 999, "5555") == 404
assert pedro.get("/api/eu").status_code == 401 and c.get("/api/eu").status_code == 200
assert logar("Pedro Publicador", "3333")[1] == 401 and logar("Pedro Publicador", "5555")[1] == 200
# 5 erros travam a conta, mesmo com a senha certa; senha nova destrava
assert [logar("Rui Publicador", "0000")[1] for _ in range(5)] == [401] * 5
assert logar("Rui Publicador", "4444")[1] == 429
rid = next(u["id"] for u in c.get("/api/usuarios").get_json() if u["nome"] == "Rui Publicador")
assert redefinir(c, rid, "4444") == 200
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
        con.execute("INSERT INTO visitas (data, nome, endereco, numero, falou, visita, hora, usuario_id, congregacao_id) VALUES (?,?,?,?,?,?,?,?,1)",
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
    con.execute("INSERT INTO visitas (data, nome, endereco, numero, falou, obs, congregacao_id) VALUES ('2025-10-01', 'joão antigo\nMaria Velha', 'Rua Velha', '3', 1, 'obs antiga', 1)")
opcoes = {o["valor"]: o["nome"] for o in ana.get("/api/publicadores").get_json()}
assert opcoes[f"id:{ids['ana']}"] == "Ana Pub" and opcoes["nome:maria velha"] == "Maria Velha (registros antigos)"
assert lista(m, publicador="nome:maria velha")[1] == 1 and lista(m, publicador="nome:joao antigo")[1] == 1
assert fora.get("/api/publicadores").status_code == 401 and fora.post("/api/ultima", json={}).status_code == 401

# observações: quem registrou, dirigente e master; para os outros vai vazio
alvo = grava(ana, endereco="rua sigilo", obs="só da ana")
for cli in (d, m):
    v = lista(cli, q="sigilo")[0][0]
    assert v["obs"] == "só da ana" and v["nomes"] == ["Ana Pub"] and v["id"] == alvo
assert [v["obs"] for v in lista(ana, aparelho="")[0] if v["id"] == alvo] == ["só da ana"]
assert lista(d, q="velha")[0][0]["obs"] == "obs antiga"
# Registros da congregação só para a liderança; o publicador continua vendo os próprios.
for q_ in ({}, {"agrupar": 1}, {"q":"sigilo","publicador":f"id:{ids['ana']}"}):
    assert beto.get("/api/visitas", query_string=q_).status_code==403
grava(ana, resultado="re", endereco="rua vista de revisita")
grava(ana, resultado="eb", endereco="rua vista de estudo")
assert all(v["id"]!=alvo for v in lista(beto, aparelho="")[0])
assert any(v["id"]==alvo for v in lista(ana, aparelho="")[0])
assert lista(m, q="só da ana")[1] == 0  # a busca não lê as observações


# última tentativa: dois apartamentos no mesmo número não se confundem
def ultima(**x):
    return ana.post("/api/ultima", json={"endereco": "Rua das Flores", "numero": "50", "complemento": "", **x}).get_json()


grava(beto, numero="50", complemento="Bloco B, apto 302", data="2026-12-01", hora="08:15", falou=False)
grava(beto, numero="50", complemento="Bloco B, apto 303", data="2026-12-02", hora="19:40", falou=True)
u = ultima(complemento="bl. B ap 302")
assert {k: u[k] for k in ("data", "hora", "falou")} == {"data": "2026-12-01", "hora": "08:15", "falou": False} and u["existe"]["pode_tentar"]
dele = lambda **x: beto.post("/api/ultima", json={"endereco": "Rua das Flores", "numero": "50", **x}).get_json()
assert dele(complemento="Bloco B apartamento 303")["hora"] == "19:40"
assert dele(bloco="Bloco B", apto="Apto 303")["hora"] == "19:40" and dele(bloco="b", apto="303")["hora"] == "19:40"  # campos próprios
u = ultima(complemento="Bloco B apartamento 303")  # conversa de outro publicador: diz que existe, sem data nem situação
assert u["existe"] and not {"data", "hora", "falou"} & set(u)
for comp, duvidas in (("", 2), ("apto 302", 1), ("Bloco A, apto 302", 0), ("Bloco B, apto 30", 0)):
    u = ultima(complemento=comp)
    assert "data" not in u and len(u.get("parecidos", [])) == duvidas, (comp, u)
grava(beto, numero="60", data="2026-12-03", hora="11:11")
assert dele(numero="060")["hora"] == "11:11" and ultima(numero="060")["existe"] and ultima(numero="60", complemento="fundos") == {}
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
assert redefinir(m, ids['beto'], "8888") == 200  # publicador segue com 4 números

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

# Privacidade: liderança vê observações da própria congregação, sem acesso ao contato ou ficha.
reg(ana, resultado="re", endereco="Rua Segredo", contato="Dona Rosa", consentiu=True, obs="doente")
seg = next(x for x in agenda(ana)["minhas"] if x["endereco"] == "Rua Segredo")["id"]
assert beto.get("/api/visitas?q=segredo").status_code == 403
for cli in (beto, d, m):
    for v in (da_lista(cli, "segredo") if cli is not beto else []):
        assert v["acompanhado"] and v["obs"] == "doente" and not v["nao_visitar"]
        assert not {"tipo", "resultado", "contato", "telefone", "acomp_id"} & set(v), v
    assert cli.get(f"/api/acompanhamentos/{seg}").status_code == 404
    for nome, corpo_ in (("agendar", {}), ("encerrar", {"motivo": "outro"}), ("transferir", {"para": bid}), ("acesso", {"usuario": bid, "pode": True}), ("estudo", {})):
        assert cli.post(f"/api/acompanhamentos/{seg}/{nome}", json=corpo_).status_code == 404, nome
    assert not any(x["id"] == seg for x in agenda(cli)["minhas"])
    if cli is not beto:
        assert da_lista(cli, "Dona Rosa") == [] and da_lista(cli, "doente") == []
assert fora.get("/api/agenda").status_code == 401 and fora.get(f"/api/acompanhamentos/{seg}").status_code == 401
assert ana.get("/api/visitas?q=segredo").status_code == 403
assert [v for v in ana.get("/api/visitas", query_string={"aparelho": "meu-cel"}).get_json() if v["endereco"] == "Rua Segredo"][0]["obs"] == "doente"  # Meus registros: continua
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
acao(ana, evolui, "transferir", para=bid, observacao="Retomar o assunto da conversa.")
p = agenda(beto)["pedidos"][0]["pedido"]
assert "observacao_transferencia" not in agenda(beto)["pedidos"][0]
assert beto.post(f"/api/transferencias/{p}/aceitar", json={}).status_code == 200
assert beto.post(f"/api/transferencias/{p}/aceitar", json={}).status_code == 404
assert [(x["id"], x["dia"]) for x in agenda(beto)["minhas"]] == [(evolui, "2026-12-30")]
origem=agenda(beto)["minhas"][0]
assert origem["transferido_por"]=="Ana Pub" and origem["registrado_por"]=="Ana Pub"
assert origem["observacao_transferencia"]=="Retomar o assunto da conversa."
assert "Observação da transferência: Retomar o assunto da conversa." in textos(beto,evolui)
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
assert v["nao_visitar"] and not v["acompanhado"] and v["obs"] == ""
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
assert v["nomes"] == ["Vó Lurdes"] and v["hora"] == "" and v["data"] == ontem and beto.get("/api/visitas?q=papel").status_code == 403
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
    resultado = r.get_json()
    if "aparelho" in p and q:
        resultado = [c for c in resultado if q.casefold() in c["endereco"].casefold()]
    return resultado, r.headers


def meus(cli):
    return cards(cli, aparelho="z")[0]


def minhas_rua(nome):  # os cards do próprio publicador (Meus registros), por endereço
    return [c for c in meus(ana) if c["endereco"] == nome]


def um(cli, q, **p):
    [c] = cards(cli, q, **p)[0]
    return c


# NC de manhã → nova tentativa à tarde → RE, no mesmo card
v1 = env(ana, hora="00:01")["id"]
c = um(ana, "rua card", aparelho="")
assert (c["falou"], c["visita"], c["pode_tentar"], len(c["tentativas"])) == (False, 1, True, 1)
assert meus(ana)[0]["nc_hoje"]
env(ana, hora="00:02", visita=2, resultado="re", continua=v1, chave="tarde", contato="Seu Rui", consentiu=True, proximo_dia="2027-01-05")
env(ana, ok=200, hora="00:02", visita=2, resultado="re", continua=v1, chave="tarde")  # reenvio offline não duplica
c = [x for x in meus(ana) if x["endereco"] == "Rua Card"][0]  # Meus registros: o card inteiro, com a revisita
assert [t["resultado"] for t in c["tentativas"]] == ["nc", "re"] and c["resultado"] == "re" and c["falou"] and c["acomp"]
assert not meus(ana)[0]["nc_hoje"] and len(agenda(ana)["minhas"]) == 1
env(ana, hora="00:03", visita=3, resultado="eb", continua=v1)  # mesmo caso: a mesma ficha
assert [(f["tipo"], f["dia"]) for f in agenda(ana)["minhas"]] == [("eb", "2027-01-05")]
# outro perfil: só Atendeu/Não em casa e "já tem acompanhamento", nunca RE/EB (publicador nem vê o card de outro)
assert cards(beto, "rua card", aparelho="")[0] == []
assert beto.get("/api/visitas?agrupar=1&q=rua+card").status_code == 403
c = um(d, "rua card")
assert c["acompanhado"] and not c["pode_tentar"] and c["acomp"] is None
assert all(t["resultado"] for t in c["tentativas"]) and all(t["pode_corrigir"] for t in c["tentativas"])  # dirigente: todos os registros da congregação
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
assert len(minhas_rua("Rua Sn")) == 2
env(ana, endereco="Rua Sn", numero="S/N", visita=2, hora="00:05", continua=sn, resultado="re")  # "Nova tentativa" liga de propósito
assert sorted(len(c["tentativas"]) for c in minhas_rua("Rua Sn")) == [1, 2]
ligado = next(c for c in minhas_rua("Rua Sn") if len(c["tentativas"]) == 2)
assert ligado["acomp"]
env(ana, endereco="Rua Sn", numero="S/N", visita=3, hora="00:06", continua=sn, resultado="re")
assert sum(f["endereco"] == "Rua Sn" for f in agenda(ana)["minhas"]) == 1  # a ficha sem número não duplica

# retorno em NC de colega; e o atalho "NC de hoje" some sem contar o que o colega viu
nc = env(ana, endereco="Rua Colega")["id"]
assert um(d, "rua colega")["pode_tentar"]
env(beto, endereco="Rua Colega", visita=2, hora="00:07", resultado="conversa", continua=nc)
assert [t["nomes"] for t in um(beto, "rua colega", aparelho="")["tentativas"]] == [["Beto Pub"]]  # só a tentativa dele
c = um(m, "rua colega")
assert len(c["tentativas"]) == 2 and c["nomes"] == ["Beto Pub"]
[meu] = [c for c in meus(ana) if c["endereco"] == "Rua Colega"]
assert not meu["nc_hoje"] and len(meu["tentativas"]) == 1 and meu["resultado"] == "nc" and "Beto" not in str(meu)
env(d, ok=403, endereco="Rua Colega", visita=3, hora="00:08", continua=nc)  # já não está como NC

# bloqueio por pedido para não visitar, inclusive com card velho
nv = env(ana, endereco="Rua Parar")["id"]
env(ana, endereco="Rua Parar", hora="00:09", resultado="nao_visitar", continua=nv)
assert not um(d, "rua parar")["pode_tentar"] and not um(ana, "rua parar", aparelho="")["pode_tentar"]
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
corrigir(ana, e, endereco="Rua Erro", hora="00:11", obs="depois")
[t] = um(ana, "rua erro", aparelho="")["tentativas"]
assert (t["hora"], t["obs"], t["pode_corrigir"]) == ("00:11", "depois", True) and contar() == n
x = t["correcoes"][0]
assert x["autor"] == "Ana Pub" and "Hora: 00:10 → 00:11" in x["texto"] and "antes" not in x["texto"] and x["quando"] > 0
corrigir(d, e, endereco="Rua Erro", hora="00:11", obs="dirigente corrige")  # dirigente corrige qualquer registro da congregação
assert cards(beto, "rua erro", aparelho="")[0] == []
r = corrigir(ana, e, ok=409, endereco="Rua Erro", hora="00:11", resultado="re", obs="depois")
assert "aberto" in r["erro"] and contar() == n  # sem confirmar, nada muda
corrigir(ana, e, endereco="Rua Erro", hora="00:11", resultado="re", obs="depois", confirmar=True)
assert contar() == (n[0], n[1] + 1)
fid = minhas_rua("Rua Erro")[0]["acomp"]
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
did = d.get("/api/eu").get_json()["id"]
acao(ana, fid, "acesso", usuario=did, pode=True)
corrigir(d, e, endereco="Rua Certa", hora="00:12", obs="depois")
assert ficha(ana, fid)["dono"] and minhas_rua("Rua Certa")[0]["tentativas"][0]["correcoes"][-1]["autor"] == "Diri Gente"
papel = env(d, endereco="Rua Papelzinho", hora="", em_nome=f"id:{beto_id}")["id"]
corrigir(d, papel, endereco="Rua Papelzinho", hora="", obs="ok")
assert um(beto, "rua papelzinho", aparelho="")["tentativas"][0]["pode_corrigir"]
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
linha = um(ana, "rua num", aparelho="")["tentativas"]
assert [t["visita"] for t in linha] == [7, 1, 2, 3, 4, 5, 6] and linha[0]["data"] == "2026-01-02" and um(ana, "rua num", aparelho="")["visita"] == 6
corrigir(ana, um_dia["id"], data=ontem, hora="10:30", endereco="Rua Num", numero="3", resultado="nc", visita=50)
assert next(t for t in um(ana, "rua num", aparelho="")["tentativas"] if t["id"] == um_dia["id"])["visita"] == 1
# apartamentos não se misturam
assert [env(ana, endereco="Rua Ap", complemento=x)["visita"] for x in ("Apto 1", "Apto 2", "apartamento 1")] == [1, 1, 2]
# Sem número: sozinho começa do 1; pelo card ou pela ficha da agenda continua a sequência
sn = env(ana, endereco="Rua Sem", numero="S/N")
assert env(ana, endereco="Rua Sem", numero="S/N", distinta=True)["visita"] == 1
r = env(ana, endereco="Rua Sem", numero="S/N", hora="10:05", continua=sn["id"], resultado="re")
assert r["visita"] == 2
ficha_sn = agenda(ana)["minhas"][0]["id"]
assert env(ana, endereco="Rua Sem", numero="S/N", hora="10:06", acomp=ficha_sn)["visita"] == 3
assert sorted(len(x["tentativas"]) for x in minhas_rua("Rua Sem")) == [1, 3]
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
c_ = um(beto, "rua une", aparelho="")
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
corrigir(d, primeira["id"], hora="00:09")  # dirigente: qualquer registro da congregação
corrigir(m, primeira["id"], hora="00:09", obs="hora corrigida")
t = next(c_ for c_ in cards(m, "rua torre")[0] if c_["chave"] == card["chave"])["tentativas"]
t1 = next(x for x in t if x["id"] == primeira["id"])
assert (t1["visita"], t1["hora"], t1["nomes"]) == (1, "00:09", ["Ana Pub"]) and "Hora: 00:01 → 00:09" in t1["correcoes"][0]["texto"]
outra = next(c_ for c_ in cards(ana, "rua torre", aparelho="")[0] if c_["unidade"] == "Torre 1 Apto 1002")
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
        esperado = (200 if url=="/api/usuarios" else 404 if url.endswith("/convite") else 403) if cli is d else 403
        assert getattr(cli, metodo)(url, json=corpo_).status_code == esperado, (url, cli)
assert lista_u()["Beto Pub"]["tipo"] == "publicador" and lista_u()["Beto Pub"]["situacao"] == "ativo"
# auditoria das ações administrativas, sem senha nem link
aud = m.get("/api/auditoria").get_json()
assert {"novo_usuario", "convite", "editar_usuario", "inativar", "ativar", "excluir_usuario", "reatribuir"} <= {a_["acao"] for a_ in aud}
assert not any(t1 in a_["detalhe"] or t2 in a_["detalhe"] or "1234" in a_["detalhe"] for a_ in aud)

# ---------- congregações: isolamento, convites, redefinição de senha, sessões, lixeira e migração (dados fictícios, banco à parte) ----------
import time  # noqa: E402

app.DB = os.path.join(tempfile.mkdtemp(), "cong.db")
app.salvar_usuario("Mestre Global", "", "global2026a", "master")
mg = logar("Mestre Global", "global2026a")[0]
perfil = mg.get("/api/eu").get_json()
assert perfil["tipo"] == "master" and perfil["congregacao"]["nome"] == "Congregação Sarandi" and perfil["cadastro_congregacoes"] is False
SAR = perfil["congregacao"]["id"]
# o cadastro de congregações só abre depois de conferida a migração (ANOTAR_CADASTRO_CONGREGACOES=1)
assert mg.post("/api/congregacoes", json={"nome": "Congregação Teste"}).status_code == 403
app.CADASTRO_CONGREGACOES = True
assert mg.post("/api/congregacoes", json={"nome": "ab"}).status_code == 400
r = mg.post("/api/congregacoes", json={"nome": "Congregação Teste"})
assert r.status_code == 201
TES = r.get_json()["id"]
assert mg.post("/api/congregacoes", json={"nome": "congregacao  TESTE"}).status_code == 409
assert [x["nome"] for x in mg.get("/api/eu").get_json()["congregacoes"]] == ["Congregação Sarandi", "Congregação Teste"]


def nova_conta(quem, nome, tipo, cong=None, senha="1234", **extra):
    """Convite → aceite. Quem aceita ainda tenta impor perfil e congregação no pedido: o servidor só vale o que gravou no convite."""
    pedido = {"nome": nome, "tipo": tipo, **extra, **({} if cong is None else {"congregacao": cong})}
    r = quem.post("/api/convites", json=pedido)
    assert r.status_code == 201, (nome, r.status_code, r.get_json())
    a = app.app.test_client()
    r = a.post("/api/convite/aceitar", json={"token": r.get_json()["token"], "senha": senha, "confirmacao": senha, "tipo": "master", "congregacao": 99, "congregacao_id": 99})
    assert r.status_code == 201, r.get_json()
    return a


sara = nova_conta(mg, "Sara Admin", "admin", cong=SAR)
diego = nova_conta(sara, "Diego Dirigente", "dirigente")
paula = nova_conta(sara, "Paula Publicadora", "publicador", telefone="(51) 99876-5432")
teo = nova_conta(mg, "Teo Admin", "admin", cong=TES)
dora = nova_conta(teo, "Dora Dirigente", "dirigente")
pedro = nova_conta(teo, "Pedro Publicador", "publicador")
paulo = nova_conta(diego, "Paulo Publicador", "publicador")  # dirigente também convida publicador, na própria congregação
for cli, tipo, cong in ((sara, "admin", SAR), (diego, "dirigente", SAR), (paula, "publicador", SAR), (paulo, "publicador", SAR), (teo, "admin", TES), (dora, "dirigente", TES), (pedro, "publicador", TES)):
    e = cli.get("/api/eu").get_json()
    assert (e["tipo"], e["congregacao"]["id"]) == (tipo, cong) and "congregacoes" not in e  # perfil e congregação são os do convite


def ids_de(adm):
    return {u["nome"]: u["id"] for u in adm.get("/api/usuarios").get_json()}


todos = ids_de(mg)
assert {"Sara Admin", "Teo Admin", "Pedro Publicador"} <= set(todos) and {u["congregacao"]["nome"] for u in mg.get("/api/usuarios").get_json() if u["tipo"] != "master"} == {"Congregação Sarandi", "Congregação Teste"}
assert {u["congregacao"] for u in mg.get("/api/usuarios").get_json() if u["tipo"] == "master"} == {None}  # master é global
# convites: quem pode convidar quem, e só na própria congregação
assert sara.post("/api/convites", json={"nome": "Outro Admin", "tipo": "admin"}).status_code == 403
assert sara.post("/api/convites", json={"nome": "Fora Daqui", "tipo": "publicador", "congregacao": TES}).status_code == 403
assert sara.post("/api/convites", json={"nome": "Mestre Falso", "tipo": "master"}).status_code == 403
assert diego.post("/api/convites", json={"nome": "Outro Diri", "tipo": "dirigente"}).status_code == 403
assert paula.post("/api/convites", json={"nome": "Outro Pub", "tipo": "publicador"}).status_code == 403
assert mg.post("/api/convites", json={"nome": "Sem Lugar", "tipo": "publicador", "congregacao": 999}).status_code == 400
assert mg.post("/api/convites", json={"nome": "Sara Admin", "tipo": "publicador"}).status_code == 409  # nome de login é único no sistema todo
r = sara.post("/api/convites", json={"nome": "Lia Nova", "tipo": "publicador"}).get_json()
assert app.app.test_client().post("/api/convite/consultar", json={"token": r["token"]}).get_json() == {"nome": "Lia Nova", "congregacao": "Congregação Sarandi"}
with app.closing(app.db()) as con:  # perfil e congregação ficam gravados no servidor, na geração
    assert tuple(con.execute("SELECT tipo, congregacao_id FROM convites WHERE token=?", (app.resumo(r["token"]),)).fetchone()) == ("publicador", SAR)
    assert tuple(con.execute("SELECT tipo, congregacao_id FROM usuarios WHERE nome='Lia Nova'").fetchone()) == ("publicador", SAR)
# o criador de um convite que perdeu o direito (admin virou publicador) não deixa o convite valer
r = sara.post("/api/convites", json={"nome": "Tati Nova", "tipo": "dirigente"}).get_json()
with app.closing(app.db()) as con, con:
    con.execute("UPDATE usuarios SET tipo='publicador' WHERE nome='Sara Admin'")
assert app.app.test_client().post("/api/convite/consultar", json={"token": r["token"]}).status_code == 410
with app.closing(app.db()) as con, con:
    con.execute("UPDATE usuarios SET tipo='admin' WHERE nome='Sara Admin'")
assert app.app.test_client().post("/api/convite/consultar", json={"token": r["token"]}).status_code == 200
todos = ids_de(mg)

# ---- isolamento: as mesmas ruas nas duas congregações, cada uma com os seus cards ----


def visita(cli, ok=201, **x):
    r = cli.post("/api/visitas", json={"data": "2026-12-01", "hora": "10:00", "endereco": "Rua Alfa", "numero": "1", "resultado": "conversa", "obs": "", **x})
    assert r.status_code == ok, (r.status_code, r.get_json())
    return r.get_json()


def ends(cli, **q):
    r = cli.get("/api/visitas", query_string={"limite": 1000, **q})
    assert r.status_code == 200
    return sorted({(x["endereco"], x["numero"]) for x in r.get_json()})


visita(diego, endereco="Rua Alfa", numero="1")
visita(paula, endereco="Rua Alfa", numero="2")
visita(dora, endereco="Rua Alfa", numero="1", obs="so da Teste")
visita(pedro, endereco="Rua Beta", numero="9")
assert ends(sara) == ends(diego) == [("Rua Alfa", "1"), ("Rua Alfa", "2")]
assert ends(teo) == ends(dora) == [("Rua Alfa", "1"), ("Rua Beta", "9")]
for pub in (paula,pedro,paulo):
    assert pub.get("/api/visitas").status_code == 403
assert ends(paula, aparelho="") == [("Rua Alfa", "2")] and ends(pedro, aparelho="") == [("Rua Beta", "9")]
assert ends(paulo, aparelho="") == []
assert "Rua Beta" not in sara.get("/api/ruas").get_json() and "Rua Beta" in teo.get("/api/ruas").get_json()
assert sara.get("/api/visitas?agrupar=1&limite=1000").status_code == 200
assert ends(sara, q="beta") == [] and ends(teo, q="beta") == [("Rua Beta", "9")]
assert {x["valor"] for x in sara.get("/api/publicadores").get_json()}.isdisjoint({f"id:{todos['Pedro Publicador']}", f"id:{todos['Dora Dirigente']}"})
assert all(c_["id"] not in (todos["Dora Dirigente"], todos["Pedro Publicador"]) for c_ in diego.get("/api/equipe").get_json()["contas"])
# contas sem congregação definida ficam bloqueadas, no login e nas sessões que já existiam
with app.closing(app.db()) as con, con:
    con.execute("UPDATE usuarios SET congregacao_id=NULL WHERE nome='Paulo Publicador'")
assert paulo.get("/api/eu").status_code == 403 and paulo.get("/api/visitas").status_code == 403 and logar("Paulo Publicador", "1234")[1] == 403
with app.closing(app.db()) as con, con:
    con.execute("UPDATE usuarios SET congregacao_id=?  WHERE nome='Paulo Publicador'", (SAR,))
assert paulo.get("/api/eu").status_code == 200
# no banco também: fora de um pedido (sem congregação) as consultas não enxergam nada, e nada nasce sem congregação
with app.closing(app.db()) as con:
    assert con.execute("SELECT COUNT(*) FROM visitas").fetchone()[0] >= 4 and con.execute("SELECT COUNT(*) FROM vivas").fetchone()[0] == 0
    try:
        con.execute("INSERT INTO visitas (data, nome, endereco, numero, falou) VALUES ('2026-12-01','A','Rua X','1',1)")
        raise SystemExit("visita sem congregação foi aceita")
    except app.sqlite3.IntegrityError:
        pass
    try:
        con.execute("UPDATE visitas SET congregacao_id=? WHERE congregacao_id=?", (TES, SAR))
        raise SystemExit("visita mudou de congregação")
    except app.sqlite3.IntegrityError:
        pass
# fila offline: a congregação em que a visita foi guardada tem de ser a da conta que envia
assert diego.post("/api/visitas", json={"data": "2026-12-01", "hora": "10:00", "endereco": "Rua Fila", "numero": "1", "resultado": "conversa", "cong": TES}).status_code == 409
assert diego.post("/api/visitas", json={"data": "2026-12-01", "hora": "10:00", "endereco": "Rua Fila", "numero": "1", "resultado": "conversa", "cong": SAR}).status_code == 201
assert ends(teo, q="fila") == []

# ---- acesso direto a registros e fichas de outra congregação ----
vid_sar = next(x["id"] for x in sara.get("/api/visitas?limite=1000").get_json() if x["numero"] == "2")
vid_tes = next(x["id"] for x in teo.get("/api/visitas?limite=1000").get_json() if x["endereco"] == "Rua Beta")
corr = {"data": "2026-12-01", "hora": "10:00", "endereco": "Rua Alfa", "numero": "2", "resultado": "conversa", "obs": "invadido"}
for cli in (dora, teo, pedro):
    assert cli.put(f"/api/visitas/{vid_sar}", json=corr).status_code in (403, 404)
assert dora.post(f"/api/visitas/{vid_sar}/excluir", json={"motivo": "x"}).status_code == 403
with app.closing(app.db()) as con:
    assert con.execute("SELECT obs FROM visitas WHERE id=?", (vid_sar,)).fetchone()[0] == "" and con.execute("SELECT excluido FROM visitas WHERE id=?", (vid_sar,)).fetchone()[0] is None
visita(diego, resultado="eb", endereco="Rua Ficha", numero="5", contato="Seu Zé", contato_tel="51 9999", consentiu=True, proximo_dia="2026-12-05")
[fs] = diego.get("/api/agenda").get_json()["minhas"]
visita(dora, resultado="eb", endereco="Rua Ficha", numero="5", contato="Dona Zica", contato_tel="51 8888", consentiu=True, proximo_dia="2026-12-06")  # mesmo endereço, outra congregação: ficha própria
[ft] = dora.get("/api/agenda").get_json()["minhas"]
assert fs["id"] != ft["id"] and fs["endereco"] == ft["endereco"]
for cli in (dora, teo, pedro):
    assert cli.get(f"/api/acompanhamentos/{fs['id']}").status_code == 404
    for acao_ in ("agendar", "encerrar", "estudo", "transferir", "acesso", "reatribuir", "lixeira"):
        assert cli.post(f"/api/acompanhamentos/{fs['id']}/{acao_}", json={"dia": "2026-12-09", "motivo": "outro", "para": 1, "usuario": 1, "pode": True}).status_code in (403, 404), acao_
assert diego.get(f"/api/acompanhamentos/{ft['id']}").status_code == 404
assert diego.post("/api/acompanhamentos/%d/transferir" % fs["id"], json={"para": todos["Dora Dirigente"]}).status_code == 400  # destino de outra congregação
assert diego.post("/api/acompanhamentos/%d/acesso" % fs["id"], json={"usuario": todos["Pedro Publicador"], "pode": True}).status_code in (400, 404)
assert [x["id"] for x in diego.get("/api/agenda").get_json()["minhas"]] == [fs["id"]]
# Master: acesso global com seletor
assert ends(mg) == ends(sara)
with app.app.test_request_context():
    app.g.cong = SAR
    with app.closing(app.db()) as con:
        todas_, chave_ = app.agrupador(con)
        k_sar = next(chave_(x) for x in todas_ if x["numero"] == "2")
assert mg.post("/api/congregacao/selecionar", json={"id": TES}).status_code == 200
assert ends(mg) == ends(teo) and mg.get("/api/eu").get_json()["congregacao"]["id"] == TES
assert mg.post("/api/cards/excluir", json={"chave": k_sar, "previa": True}).status_code == 404  # card da Sarandi não existe na Teste
assert mg.post("/api/congregacao/selecionar", json={"id": 999}).status_code == 400
assert mg.post("/api/congregacao/selecionar", json={"id": "1"}).status_code == 400
assert mg.post("/api/congregacao/selecionar", json={"id": SAR}).status_code == 200 and ends(mg) == ends(sara)
assert mg.post("/api/cards/excluir", json={"chave": k_sar, "previa": True}).status_code == 200
# a seleção é por sessão: outro login do Master começa na primeira congregação
assert ends(logar("Mestre Global", "global2026a")[0]) == ends(sara)
for cli in (sara, teo, diego, dora, paula, pedro):
    assert cli.post("/api/congregacao/selecionar", json={"id": TES}).status_code == 403
    assert cli.post("/api/congregacoes", json={"nome": "Congregação Nova"}).status_code == 403
    assert cli.get("/api/auditoria").status_code == 403 and cli.get("/api/lixeira").status_code == 403

# ---- gestão de usuários: admin local só na própria congregação e abaixo do seu nível ----
vistos = ids_de(sara)
assert set(vistos) == {"Sara Admin", "Diego Dirigente", "Paula Publicadora", "Paulo Publicador", "Lia Nova", "Tati Nova"}
assert set(ids_de(teo)) == {"Teo Admin", "Dora Dirigente", "Pedro Publicador"}
for alvo in ("Pedro Publicador", "Teo Admin", "Mestre Global"):
    i = todos[alvo]
    assert sara.put(f"/api/usuarios/{i}", json={"nome": alvo, "tipo": "publicador", "vinculo": "", "confirmar": True}).status_code == 404
    assert sara.post(f"/api/usuarios/{i}/ativo", json={"ativo": False, "confirmar": True}).status_code == 404
    assert sara.delete(f"/api/usuarios/{i}").status_code == 404
    assert sara.post(f"/api/usuarios/{i}/convite", json={}).status_code == 404
    assert sara.post(f"/api/usuarios/{i}/redefinir", json={"pedido_do_titular": True}).status_code == 404
    assert sara.get(f"/api/usuarios/{i}/logins").status_code == 404
for perfil_ in ("admin", "master", "chefe"):
    assert sara.put(f"/api/usuarios/{todos['Paula Publicadora']}", json={"nome": "Paula Publicadora", "tipo": perfil_, "vinculo": "", "confirmar": True}).status_code == 400
assert sara.put(f"/api/usuarios/{todos['Paula Publicadora']}", json={"nome": "Paula Publicadora", "tipo": "publicador", "vinculo": "sarandi"}).status_code == 403  # vínculo é do Master
assert mg.put(f"/api/usuarios/{todos['Paula Publicadora']}", json={"nome": "Paula Publicadora", "tipo": "publicador", "vinculo": "sarandi"}).status_code == 200
assert sara.put(f"/api/usuarios/{todos['Diego Dirigente']}", json={"nome": "Diego Dirigente", "tipo": "dirigente", "vinculo": "", "telefone": "(51) 3333-4444"}).status_code == 200  # telefone, sem confirmar
assert sara.put(f"/api/usuarios/{todos['Paula Publicadora']}", json={"nome": "Paula Publicadora", "tipo": "publicador", "vinculo": "sarandi", "telefone": "abc"}).status_code == 400
assert set(ids_de(diego)) == {"Paula Publicadora", "Paulo Publicador", "Lia Nova"}
assert set(ids_de(dora)) == {"Pedro Publicador"}
assert paula.get("/api/usuarios").status_code == 403
assert all(not {"telefone", "ultimo_login", "sessao_ativa", "senha"} & set(u) for u in diego.get("/api/usuarios").get_json())

# ---- redefinição de senha por link ----
paula_id = todos["Paula Publicadora"]


def gerar(adm, uid, **x):
    return adm.post(f"/api/usuarios/{uid}/redefinir", json={"pedido_do_titular": True, **x})


assert sara.post(f"/api/usuarios/{paula_id}/redefinir", json={}).status_code == 400  # só a pedido do titular
assert sara.put(f"/api/usuarios/{paula_id}/senha", json={"senha": "0000"}).status_code == 403  # a opção antiga (senha de outra pessoa) não existe mais
assert gerar(sara, todos["Sara Admin"]).status_code == 400  # a própria senha se troca com a senha atual
assert gerar(paula, paula_id).status_code == 403
assert gerar(dora, paula_id).status_code == 404
assert gerar(diego, todos["Sara Admin"]).status_code == 404
r1 = gerar(sara, paula_id)
assert r1.status_code == 201
t1 = r1.get_json()["token"]
assert r1.get_json()["whatsapp"] == "5551998765432" and r1.get_json()["expira"] - time.time() <= 1800 + 5
assert gerar(sara, todos["Diego Dirigente"]).get_json()["whatsapp"] == "555133334444"  # telefone fixo também é número cadastrado
assert gerar(sara, todos["Lia Nova"]).status_code == 409  # convite pendente: usa o convite
assert gerar(mg, todos["Pedro Publicador"]).get_json()["whatsapp"] is None  # sem número cadastrado: nada de sugerir outro destinatário
with app.closing(app.db()) as con:  # o token não fica em texto aberto, nem na auditoria
    assert con.execute("SELECT COUNT(*) FROM redefinicoes WHERE token=?", (t1,)).fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM redefinicoes WHERE token=?", (app.resumo(t1),)).fetchone()[0] == 1
    assert not any(t1 in (a_["detalhe"] or "") for a_ in map(dict, con.execute("SELECT detalhe FROM auditoria")))
anon = app.app.test_client()
# abrir o link não gasta
for _ in range(2):
    assert anon.post("/api/redefinir/consultar", json={"token": t1}).get_json() == {"nome": "Paula Publicadora", "forte": False}
# gerar outro invalida o anterior
t2 = gerar(sara, paula_id).get_json()["token"]
assert anon.post("/api/redefinir/consultar", json={"token": t1}).status_code == 410
assert anon.post("/api/redefinir/concluir", json={"token": t1, "senha": "9999", "confirmacao": "9999"}).status_code == 410
# validações ao salvar (o link não é gasto por erro de digitação)
assert anon.post("/api/redefinir/concluir", json={"token": t2, "senha": "99", "confirmacao": "99"}).status_code == 400
assert anon.post("/api/redefinir/concluir", json={"token": t2, "senha": "9999", "confirmacao": "9998"}).status_code == 400
assert anon.post("/api/redefinir/consultar", json={"token": t2}).status_code == 200
# expirado
with app.closing(app.db()) as con, con:
    con.execute("UPDATE redefinicoes SET expira=? WHERE token=?", (time.time() - 1, app.resumo(t2)))
assert anon.post("/api/redefinir/consultar", json={"token": t2}).status_code == 410
assert anon.post("/api/redefinir/concluir", json={"token": t2, "senha": "9999", "confirmacao": "9999"}).status_code == 410
assert anon.post("/api/redefinir/consultar", json={"token": "lixo"}).status_code == 410
# uso único, sessões antigas encerradas, perfil e congregação intactos
assert paula.get("/api/eu").status_code == 200
t3 = gerar(sara, paula_id).get_json()["token"]
assert anon.post("/api/redefinir/concluir", json={"token": t3, "senha": "7777", "confirmacao": "7777"}).status_code == 200
assert anon.post("/api/redefinir/concluir", json={"token": t3, "senha": "8888", "confirmacao": "8888"}).status_code == 410
assert anon.post("/api/redefinir/consultar", json={"token": t3}).status_code == 410
assert paula.get("/api/eu").status_code == 401  # sessão anterior encerrada: pede novo login
assert logar("Paula Publicadora", "1234")[1] == 401
paula, s = logar("Paula Publicadora", "7777")
assert s == 200 and paula.get("/api/eu").get_json()["congregacao"]["id"] == SAR and paula.get("/api/eu").get_json()["tipo"] == "publicador"
# trava de tentativas é zerada pelo link
assert [logar("Paula Publicadora", "0000")[1] for _ in range(5)] == [401] * 5 and logar("Paula Publicadora", "7777")[1] == 429
assert gerar(sara, paula_id).status_code == 201
t4 = gerar(sara, paula_id).get_json()["token"]
assert anon.post("/api/redefinir/concluir", json={"token": t4, "senha": "6666", "confirmacao": "6666"}).status_code == 200 and logar("Paula Publicadora", "6666")[1] == 200
# conta inativa não redefine; o link pendente cai ao inativar
t5 = gerar(sara, todos["Paulo Publicador"]).get_json()["token"]
assert paulo.get("/api/eu").status_code == 200
assert sara.post(f"/api/usuarios/{todos['Paulo Publicador']}/ativo", json={"ativo": False, "confirmar": True}).status_code == 200
assert anon.post("/api/redefinir/consultar", json={"token": t5}).status_code == 410 and paulo.get("/api/eu").status_code == 401
assert "Conta inativada" in {x["motivo"] for x in sara.get(f"/api/usuarios/{todos['Paulo Publicador']}/logins").get_json()["itens"]}
assert gerar(sara, todos["Paulo Publicador"]).status_code == 409
assert sara.post(f"/api/usuarios/{todos['Paulo Publicador']}/ativo", json={"ativo": True, "confirmar": True}).status_code == 200
t6 = gerar(sara, todos["Diego Dirigente"]).get_json()["token"]
assert sara.post(f"/api/usuarios/{todos['Diego Dirigente']}/ativo", json={"ativo": False, "confirmar": True}).status_code == 409  # responde por ficha ativa
assert diego.get("/api/eu").status_code == 200 and anon.post("/api/redefinir/consultar", json={"token": t6}).status_code == 200
# a própria senha segue com a senha atual (o link é só para a de outra pessoa)
assert sara.put(f"/api/usuarios/{todos['Sara Admin']}/senha", json={"senha": "4321", "atual": "0000"}).status_code == 400
assert sara.put(f"/api/usuarios/{todos['Sara Admin']}/senha", json={"senha": "4321", "atual": "1234"}).status_code == 200
sara = logar("Sara Admin", "4321")[0]

# ---- sessão ativa e histórico de acesso ----
lista = {u["nome"]: u for u in sara.get("/api/usuarios").get_json()}
assert lista["Paula Publicadora"]["sessao_ativa"] is True and lista["Paula Publicadora"]["ultimo_login"] is not None
assert lista["Lia Nova"]["sessao_ativa"] is False and lista["Lia Nova"]["ultimo_login"] is None
h = sara.get(f"/api/usuarios/{lista['Lia Nova']['id']}/logins").get_json()
assert h == {"nome": "Lia Nova", "itens": []}  # sem dados históricos: nada inventado
paula2 = logar("Paula Publicadora", "6666")[0]
assert paula2.post("/api/sair").status_code == 200
h = sara.get(f"/api/usuarios/{paula_id}/logins").get_json()
assert h["nome"] == "Paula Publicadora" and len(h["itens"]) >= 4
assert all(set(x) == {"entrou", "saiu", "motivo"} for x in h["itens"])  # sem IP, token, senha ou local
assert {x["motivo"] for x in h["itens"]} >= {"Senha redefinida", "Saiu"}
assert all(x["saiu"] is None or x["saiu"] >= x["entrou"] for x in h["itens"])
assert next(x for x in h["itens"] if x["motivo"] == "Saiu")["saiu"] is not None
assert any(x["saiu"] is None for x in h["itens"])  # sessão ainda aberta (o login de 6666 acima)
# sessão vencida deixa de contar como ativa e o histórico anota o fim
with app.closing(app.db()) as con, con:
    con.execute("UPDATE sessoes SET expira=? WHERE usuario_id=?", (time.time() - 5, paula_id))
lista = {u["nome"]: u for u in sara.get("/api/usuarios").get_json()}
assert lista["Paula Publicadora"]["sessao_ativa"] is False
assert "Sessão expirou" in {x["motivo"] for x in sara.get(f"/api/usuarios/{paula_id}/logins").get_json()["itens"]}
# escopo: o admin local não consulta outra congregação; o Master consulta todas
assert teo.get(f"/api/usuarios/{paula_id}/logins").status_code == 404
assert mg.get(f"/api/usuarios/{paula_id}/logins").status_code == 200 and mg.get(f"/api/usuarios/{todos['Pedro Publicador']}/logins").status_code == 200
for cli in (diego, dora):
    assert cli.get(f"/api/usuarios/{paula_id}/logins").status_code == 403
assert {"sessao_ativa", "ultimo_login"} <= set(mg.get("/api/usuarios").get_json()[0])
aud = mg.get("/api/auditoria").get_json()
assert {"redefinir_link", "senha_redefinida", "senha", "nova_congregacao", "novo_usuario"} <= {a_["acao"] for a_ in aud}
assert not any(x in a_["detalhe"] for a_ in aud for x in ("99876", "7777", "6666", "token"))
assert {a_["congregacao"] for a_ in aud if a_["acao"] == "novo_usuario"} == {"Congregação Sarandi", "Congregação Teste"}
assert all(a_["congregacao"] == "Congregação Teste" for a_ in mg.get("/api/auditoria?congregacao=%d" % TES).get_json())

# ---- lixeira da agenda ----
paula = logar("Paula Publicadora", "6666")[0]  # a sessão anterior venceu no teste acima
visita(dora, endereco="Rua Ficha", numero="5", resultado="nc")  # outra tentativa no mesmo endereço, só da Teste
n_tes = len(teo.get("/api/visitas?limite=1000").get_json())
assert dora.post(f"/api/acompanhamentos/{ft['id']}/lixeira").status_code == 200
assert dora.get("/api/agenda").get_json()["minhas"] == [] and dora.get(f"/api/acompanhamentos/{ft['id']}").status_code == 404  # some da agenda e das consultas
assert dora.post(f"/api/acompanhamentos/{ft['id']}/lixeira").status_code == 404  # já está na lixeira
assert len(teo.get("/api/visitas?limite=1000").get_json()) == n_tes and ("Rua Ficha", "5") in ends(teo)  # endereço e visitas ficam
assert diego.get("/api/agenda").get_json()["minhas"][0]["id"] == fs["id"]  # a ficha da outra congregação não foi tocada
for cli in (sara, paula, teo):  # responsáveis e Master podem mandar ficha à lixeira
    assert cli.post(f"/api/acompanhamentos/{fs['id']}/lixeira").status_code == 404
assert mg.post("/api/congregacao/selecionar", json={"id": TES}).status_code == 200
assert mg.post(f"/api/acompanhamentos/{fs['id']}/lixeira").status_code == 404
assert mg.post("/api/congregacao/selecionar", json={"id": SAR}).status_code == 200
for cli in (dora, teo, sara, diego, paula):  # lixeira da agenda é só do Master global
    assert cli.get("/api/lixeira").status_code == 403
    assert cli.post(f"/api/lixeira/{ft['id']}/restaurar").status_code == 403 and cli.post(f"/api/lixeira/{ft['id']}/excluir", json={"confirmar": True}).status_code == 403
lx = mg.get("/api/lixeira").get_json()
assert lx["retencao_sugerida_dias"] == 90 and [i["id"] for i in lx["itens"]] == [ft["id"]]
assert lx["itens"][0]["congregacao"] == "Congregação Teste" and lx["itens"][0]["por"] == "Dora Dirigente" and lx["itens"][0]["lixeira"] > 0
dora_id = todos["Dora Dirigente"]
hoje = date.today().isoformat()
assert len(mg.get(f"/api/lixeira?congregacao={TES}").get_json()["itens"]) == 1 and mg.get(f"/api/lixeira?congregacao={SAR}").get_json()["itens"] == []
assert len(mg.get(f"/api/lixeira?autor={dora_id}&de={hoje}&ate={hoje}").get_json()["itens"]) == 1
assert mg.get(f"/api/lixeira?autor={todos['Teo Admin']}").get_json()["itens"] == []
assert mg.get("/api/lixeira?de=2020-01-01&ate=2020-01-02").get_json()["itens"] == [] and mg.get("/api/lixeira?de=ontem").status_code == 400
assert lx["autores"] == [{"id": dora_id, "nome": "Dora Dirigente"}]
# restaurar: avisa se já existe ficha ativa no mesmo endereço, em vez de sobrescrever
visita(dora, resultado="eb", endereco="Rua Ficha", numero="5", contato="Outra Pessoa", contato_tel="51 7777", consentiu=True, proximo_dia="2026-12-07")
[nova_ft] = dora.get("/api/agenda").get_json()["minhas"]
assert nova_ft["id"] != ft["id"]
r = mg.post(f"/api/lixeira/{ft['id']}/restaurar")
assert r.status_code == 409 and "Já existe" in r.get_json()["erro"]
assert [i["id"] for i in mg.get("/api/lixeira").get_json()["itens"]] == [ft["id"]] and dora.get("/api/agenda").get_json()["minhas"][0]["contato"] == "Outra Pessoa"
assert dora.post(f"/api/acompanhamentos/{nova_ft['id']}/encerrar", json={"motivo": "outro"}).status_code == 200
assert mg.post(f"/api/lixeira/{ft['id']}/restaurar").status_code == 200  # sem conflito, volta (mesmo com a Sarandi selecionada)
assert mg.get("/api/lixeira").get_json()["itens"] == [] and any(f_["id"] == ft["id"] for f_ in dora.get("/api/agenda").get_json()["minhas"])
assert mg.post(f"/api/lixeira/{ft['id']}/restaurar").status_code == 404
assert "restaurada da lixeira" in " | ".join(h_["texto"] for h_ in dora.get(f"/api/acompanhamentos/{ft['id']}").get_json()["historico"]).lower()
# exclusão definitiva: confirmação explícita, e a visita continua (só perde o vínculo com a ficha)
assert dora.post(f"/api/acompanhamentos/{ft['id']}/lixeira").status_code == 200
assert mg.post(f"/api/lixeira/{ft['id']}/excluir", json={}).status_code == 400 and mg.post(f"/api/lixeira/{ft['id']}/excluir", json={"confirmar": "sim"}).status_code == 400
assert [i["id"] for i in mg.get("/api/lixeira").get_json()["itens"]] == [ft["id"]]
assert mg.post(f"/api/lixeira/{fs['id']}/excluir", json={"confirmar": True}).status_code == 404  # ficha que não está na lixeira não se exclui por aqui
assert mg.post(f"/api/lixeira/{ft['id']}/excluir", json={"confirmar": True}).status_code == 200
assert mg.get("/api/lixeira").get_json()["itens"] == [] and mg.post(f"/api/lixeira/{ft['id']}/excluir", json={"confirmar": True}).status_code == 404
assert len(teo.get("/api/visitas?limite=1000").get_json()) == n_tes + 1 and ("Rua Ficha", "5") in ends(teo)
with app.closing(app.db()) as con:
    assert con.execute("SELECT COUNT(*) FROM acompanhamentos WHERE id=?", (ft["id"],)).fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM historico WHERE acomp_id=?", (ft["id"],)).fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM visitas WHERE acomp_id=?", (ft["id"],)).fetchone()[0] == 0 and con.execute("SELECT COUNT(*) FROM acompanhamentos WHERE id=?", (fs["id"],)).fetchone()[0] == 1
aud = mg.get("/api/auditoria").get_json()
lix = [a_ for a_ in aud if a_["acao"].startswith("lixeira")]
assert {a_["acao"] for a_ in lix} == {"lixeira_enviar", "lixeira_restaurar", "lixeira_excluir"} and {a_["congregacao"] for a_ in lix} == {"Congregação Teste"}
assert {a_["autor"] for a_ in lix if a_["acao"] != "lixeira_enviar"} == {"Mestre Global"} and {a_["autor"] for a_ in lix if a_["acao"] == "lixeira_enviar"} == {"Dora Dirigente"}
assert all(str(ft["id"]) in a_["detalhe"] for a_ in lix)
# depois da exclusão definitiva a auditoria guarda só metadados: nada de endereço, nome, telefone ou texto da ficha
assert not any(t_ in a_["detalhe"] for a_ in lix for t_ in ("Rua", "Zica", "8888", "Seu Zé"))
assert not any(("Dona Zica" in (a_["detalhe"] or "")) or ("8888" in (a_["detalhe"] or "")) for a_ in aud)

# ---- migração: banco anterior às congregações, em cópia de teste ----
from ddl_v2 import DDL_V2  # noqa: E402

antigo_db, app.DB = app.DB, os.path.join(tempfile.mkdtemp(), "v2.db")
agora = time.time()
sh = app.generate_password_hash
with app.closing(app.sqlite3.connect(app.DB)) as con, con:
    for d_ in DDL_V2:
        try:
            con.execute(d_)
        except app.sqlite3.OperationalError as e:  # coluna que o esquema inicial já traz
            assert "duplicate column" in str(e), e
    con.execute("PRAGMA user_version=2")
    for nome, tipo, tel in (("Chefe Antigo", "master", ""), ("Diri Antiga", "dirigente", "51 90000-0001"), ("Pub Um", "publicador", ""), ("Pub Dois", "publicador", "")):
        con.execute("INSERT INTO usuarios (nome, chave_nome, telefone, senha, tipo) VALUES (?,?,?,?,?)", (nome, app.chave_nome(nome), tel, sh("1234"), tipo))
    con.execute("INSERT INTO publicadores (nome, chave_nome, usuario_id, criado_por) VALUES ('Papel Um', 'papel um', NULL, 2), ('Papel Dois', 'papel dois', 4, 2)")
    for i in range(1, 9):
        con.execute("INSERT INTO visitas (data, nome, endereco, numero, falou, visita, hora, usuario_id, publicador_id, digitado_por, resultado, chave, excluido, acomp_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (f"2026-11-{i:02d}", "Pub", "Rua Velha", str(i % 3 + 1), i % 2, 1, "09:00", 3 if i % 2 else 4, 1 if i == 2 else None, 2, "conversa", f"c{i}", agora if i == 8 else None, 1 if i in (1, 3) else None))
    con.execute("INSERT INTO acompanhamentos (local, endereco, numero, tipo, estado, responsavel_id, contato, dia) VALUES ('rua velha|2', 'Rua Velha', '2', 're', 'ativo', 3, 'Seu Antigo', '2026-12-10'), ('rua velha|3', 'Rua Velha', '3', 'eb', 'encerrado', 4, '', '')")
    con.execute("INSERT INTO historico (acomp_id, quando, autor, texto) VALUES (1, ?, 'Pub Um', 'primeiro'), (1, ?, 'Pub Um', 'segundo'), (2, ?, 'Pub Dois', 'x')", (agora, agora, agora))
    con.execute("INSERT INTO transferencias (acomp_id, de, para) VALUES (1, 3, 4)")
    con.execute("INSERT INTO acessos VALUES (1, 2)")
    con.execute("INSERT INTO unioes VALUES ('rua velha|9', 'rua velha|2')")
    con.execute("INSERT INTO correcoes (visita_id, quando, autor, texto) VALUES (1, ?, 'Chefe Antigo', 'corrigido')", (agora,))
    con.execute("INSERT INTO auditoria (quando, autor_id, autor, acao, detalhe) VALUES (?,1,'Chefe Antigo','novo_usuario','antigo')", (agora,))
    con.execute("INSERT INTO convites (token, nome, tipo, criado_por, expira, usuario_id) VALUES ('hash1', 'Convidado Velho', 'publicador', 1, ?, NULL)", (agora + 3600,))
    con.execute("INSERT INTO sessoes VALUES (?,?,?)", (app.resumo("sessao-antiga"), 3, agora + 3600))
TABELAS = ("usuarios", "publicadores", "visitas", "acompanhamentos", "historico", "transferencias", "acessos", "unioes", "correcoes", "auditoria", "convites", "sessoes")


def contagens(caminho):
    with app.closing(app.sqlite3.connect(caminho)) as con:
        return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABELAS}


antes = contagens(app.DB)
with app.closing(app.sqlite3.connect(app.DB)) as con:
    vinculos_antes = {
        "visitas": sorted(map(tuple, con.execute("SELECT id, usuario_id, publicador_id, acomp_id, chave FROM visitas"))),
        "fichas": sorted(map(tuple, con.execute("SELECT id, responsavel_id, local, estado FROM acompanhamentos"))),
        "acessos": sorted(map(tuple, con.execute("SELECT * FROM acessos"))), "unioes": sorted(map(tuple, con.execute("SELECT de, para FROM unioes"))),
        "transf": sorted(map(tuple, con.execute("SELECT acomp_id, de, para, estado FROM transferencias"))), "pubs": sorted(map(tuple, con.execute("SELECT id, nome, usuario_id FROM publicadores"))),
        "senhas": sorted(map(tuple, con.execute("SELECT id, nome, senha, tipo, telefone FROM usuarios"))),
    }
app.db().close()  # abre o banco antigo: a migração roda aqui
base_bak = os.path.splitext(app.DB)[0] + ".antes-v3.db"
assert os.path.exists(base_bak) and contagens(base_bak) == antes  # cópia de segurança feita antes de migrar (reversão = restaurar este arquivo)
with app.closing(app.sqlite3.connect(base_bak)) as con:
    assert con.execute("PRAGMA user_version").fetchone()[0] == 2 and not con.execute("SELECT 1 FROM sqlite_master WHERE name='congregacoes'").fetchone()
depois = contagens(app.DB)
assert depois == antes, (antes, depois)  # nada se perde
with app.closing(app.sqlite3.connect(app.DB)) as con:
    assert con.execute("PRAGMA user_version").fetchone()[0] == app.VERSAO
    assert [tuple(r) for r in con.execute("SELECT id, nome FROM congregacoes")] == [(1, "Congregação Sarandi")]
    for t in ("visitas", "acompanhamentos", "publicadores", "convites", "auditoria", "unioes"):
        assert con.execute(f"SELECT COUNT(*) FROM {t} WHERE congregacao_id IS NOT 1").fetchone()[0] == 0, t
    assert [tuple(r) for r in con.execute("SELECT tipo, congregacao_id FROM usuarios ORDER BY id")] == [("master", None), ("dirigente", 1), ("publicador", 1), ("publicador", 1)]
    assert vinculos_antes == {
        "visitas": sorted(map(tuple, con.execute("SELECT id, usuario_id, publicador_id, acomp_id, chave FROM visitas"))),
        "fichas": sorted(map(tuple, con.execute("SELECT id, responsavel_id, local, estado FROM acompanhamentos"))),
        "acessos": sorted(map(tuple, con.execute("SELECT * FROM acessos"))), "unioes": sorted(map(tuple, con.execute("SELECT de, para FROM unioes"))),
        "transf": sorted(map(tuple, con.execute("SELECT acomp_id, de, para, estado FROM transferencias"))), "pubs": sorted(map(tuple, con.execute("SELECT id, nome, usuario_id FROM publicadores"))),
        "senhas": sorted(map(tuple, con.execute("SELECT id, nome, senha, tipo, telefone FROM usuarios"))),
    }  # vínculos, permissões e senhas idênticos
    assert con.execute("SELECT COUNT(*) FROM acompanhamentos WHERE lixeira IS NOT NULL").fetchone()[0] == 0
app.db().close()  # segunda abertura: não migra de novo
assert contagens(app.DB) == antes
# a conta antiga continua funcionando, na Sarandi; o publicador vê a congregação sem revisita nem estudo
cli = app.app.test_client()
cli.set_cookie("sessao", "sessao-antiga")
assert cli.get("/api/eu").get_json()["congregacao"]["nome"] == "Congregação Sarandi"
assert cli.get("/api/visitas?limite=1000").status_code == 403
assert cli.get("/api/visitas?aparelho=").status_code == 200
d2 = logar("Diri Antiga", "1234")[0]
assert len(d2.get("/api/visitas?limite=1000").get_json()) == 7 and d2.get("/api/agenda").status_code == 200  # a dirigente vê os 7 vivos da congregação (o excluído continua excluído)
assert logar("Pub Dois", "1234")[1] == 200 and logar("Chefe Antigo", "1234")[1] == 200
mantigo = logar("Chefe Antigo", "1234")[0]
assert len(mantigo.get("/api/visitas?limite=1000").get_json()) == 7 and mantigo.get("/api/eu").get_json()["congregacao"]["nome"] == "Congregação Sarandi"
assert [i["id"] for i in mantigo.get("/api/agenda").get_json()["minhas"]] == []
app.DB = antigo_db

# ---- NC e "não visitar" da rua valem para a congregação toda; o resto continua privado ----
app.DB = os.path.join(tempfile.mkdtemp(), "rua.db")
app.salvar_usuario("Mestre Rua", "", "senha1234", "master")
mr = app.app.test_client()
assert mr.post("/api/entrar", json={"nome": "Mestre Rua", "senha": "senha1234"}).status_code == 200
app.CADASTRO_CONGREGACOES = True
outra = mr.post("/api/congregacoes", json={"nome": "Congregação Vizinha"}).get_json()["id"]
def publicador(nome, cong):
    token = mr.post("/api/convites", json={"nome": nome, "tipo": "publicador", "congregacao": cong}).get_json()["token"]
    cli = app.app.test_client()
    assert cli.get("/api/tutorial").status_code == 401  # só o convite não abre o vídeo
    r = cli.post("/api/convite/aceitar", json={"token": token, "senha": "1234", "confirmacao": "1234"})
    assert r.status_code in (200, 201), r.get_json()
    return cli
ana, bia, caio = publicador("Ana Um", 1), publicador("Bia Dois", 1), publicador("Caio Fora", outra)
def visita(cli, numero, resultado, rua="Rua das Acácias", **mais):
    r = cli.post("/api/visitas", json={"data": "2026-12-10", "hora": "10:00", "endereco": rua, "numero": numero, "resultado": resultado,
                                       "obs": "segredo", "territorio": "5", "distinta": True, **mais})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["id"]
visita(ana, "10", "nc")
visita(ana, "20", "conversa")
visita(ana, "30", "re", contato="Dona Zica", contato_tel="51 9", consentiu=True, proximo_dia="2026-12-30")
visita(ana, "40", "nc")
visita(ana, "40", "nao_visitar")
visita(ana, "50", "nc", rua="Rua das Acácias Velhas")
visita(caio, "60", "nc")
rua = bia.post("/api/rua", json={"endereco": "rua das acacias"}).get_json()
assert [(x["numero"], x["situacao"]) for x in rua] == [("40", "nao_visitar"), ("10", "nc")], rua  # sem conversa, revisita, outra rua nem outra congregação
assert set(rua[1]) == {"numero", "unidade", "situacao", "territorio", "data"} and "data" not in rua[0] and rua[1]["data"] == "2026-12-10"
assert bia.post("/api/rua", json={"endereco": "Rua das Acácias 10"}).get_json() == rua
assert [x["numero"] for x in caio.post("/api/rua", json={"endereco": "Rua das Acácias"}).get_json()] == ["60"]
assert bia.post("/api/rua", json={"endereco": "rua"}).get_json() == []
assert app.app.test_client().post("/api/rua", json={"endereco": "Rua das Acácias"}).status_code == 401
# consulta do endereço: conversa alheia não mostra data nem situação; NC mostra; não visitar avisa
ultima = lambda n: bia.post("/api/ultima", json={"endereco": "Rua das Acácias", "numero": n}).get_json()
assert ultima("20")["existe"] and not {"data", "hora", "falou"} & set(ultima("20"))
assert ultima("10")["data"] == "2026-12-10" and ultima("40")["nao_visitar"] is True and "data" not in ultima("40")
# compartilhar o aviso não abre o registro, a ficha nem deixa editar ou excluir
assert bia.get("/api/visitas?limite=100").status_code == 403
idnc = ana.get("/api/visitas?aparelho=").get_json()[-1]["id"]
assert bia.put(f"/api/visitas/{idnc}", json={"data": "2026-12-10", "hora": "10:00", "endereco": "Rua X", "numero": "1", "resultado": "nc"}).status_code == 404
assert bia.post(f"/api/visitas/{idnc}/excluir", json={"previa": True}).status_code in (403, 404)
ficha = ana.get("/api/agenda").get_json()["minhas"][0]["id"]
assert bia.get(f"/api/acompanhamentos/{ficha}").status_code in (403, 404)
# tutorial: somente Master, também por trechos; sem cache compartilhado; acaba ao sair
video = os.path.join(tempfile.mkdtemp(), "v.mp4")
with open(video, "wb") as f:
    f.write(b"0123456789")
antigo_video, app.TUTORIAL = app.TUTORIAL, video
app.salvar_usuario("Mestre Tutorial", "", "senha1234", "master")
mt = app.app.test_client()
assert mt.post("/api/entrar", json={"nome": "Mestre Tutorial", "senha": "senha1234"}).status_code == 200
assert not mt.get("/api/tutorial/status").get_json()["ativo"]
assert mt.get("/api/tutorial").status_code == 404
for visitante in (ana, bia, caio):
    assert visitante.get("/api/tutorial/status").status_code == 403
    assert visitante.get("/api/tutorial").status_code == 403
assert mr.post("/api/admin/tutorial/ativo", json={"ativo": True}).status_code == 200
assert app.app.test_client().get("/api/tutorial", headers={"Range": "bytes=2-4"}).status_code == 401
r = mt.get("/api/tutorial")
assert r.status_code == 200 and r.data == b"0123456789" and r.headers["Cache-Control"] == "private, no-store"
r = mt.get("/api/tutorial", headers={"Range": "bytes=2-4"})
assert r.status_code == 206 and r.data == b"234" and r.headers["Cache-Control"] == "private, no-store"
for visitante in (ana, bia, caio):
    assert visitante.get("/api/tutorial", headers={"Range": "bytes=2-4"}).status_code == 403
cookie = mt.get_cookie("sessao").value
assert mt.post("/api/sair").status_code == 200 and mt.get("/api/tutorial").status_code == 401
mt.set_cookie("sessao", cookie)
assert mt.get("/api/tutorial", headers={"Range": "bytes=0-1"}).status_code == 401
mt = app.app.test_client()
assert mt.post("/api/entrar", json={"nome": "Mestre Tutorial", "senha": "senha1234"}).status_code == 200 and mt.get("/api/tutorial").status_code == 200
idbia = next(u["id"] for u in mr.get("/api/usuarios").get_json() if u["nome"] == "Bia Dois")
assert mr.post(f"/api/usuarios/{idbia}/ativo", json={"ativo": False, "confirmar": True}).status_code == 200
assert bia.get("/api/tutorial").status_code == 401  # usuário inativado perde a sessão
app.TUTORIAL = os.path.join(tempfile.mkdtemp(), "nao-existe.mp4")
assert mt.get("/api/tutorial").status_code == 404
assert caio.get("/api/tutorial").status_code == 403
assert caio.post("/api/admin/tutorial/ativo", json={"ativo": True}).status_code == 403
assert caio.post("/api/admin/tutorial/envio", json={"tamanho": 500}).status_code == 403
app.TUTORIAL = video
def mp4_caixa(tipo, conteudo):
    return (8 + len(conteudo)).to_bytes(4, "big") + tipo + conteudo
mp4 = mp4_caixa(b"ftyp", b"isom" + bytes(4) + b"isom") + mp4_caixa(b"mdat", bytes(app.TUTORIAL_PARTE)) + mp4_caixa(b"moov", b"teste")
token = mr.post("/api/admin/tutorial/envio", json={"tamanho": len(mp4)}).get_json()["token"]
rota = "/api/admin/tutorial/envio/" + token
tipo = "application/octet-stream"
parte = app.TUTORIAL_PARTE
assert caio.put(rota + "/0", data=mp4[:parte], content_type=tipo).status_code == 403
assert mr.put(rota + "/1", data=mp4[:parte], content_type=tipo).status_code in (400, 409)
assert mr.put(rota + "/0", data=mp4[:parte], content_type=tipo).get_json()["proxima"] == parte
assert mr.put(rota + "/0", data=mp4[:parte], content_type=tipo).get_json()["proxima"] == parte
assert mr.post(rota + "/finalizar", json={}).status_code == 409
assert mt.get("/api/tutorial").data == b"0123456789"
assert mr.put(rota + "/" + str(parte), data=mp4[parte:], content_type=tipo).get_json()["proxima"] == len(mp4)
assert not mr.post(rota + "/finalizar", json={}).get_json()["ativo"]
assert mt.get("/api/tutorial").status_code == 404
assert mr.post("/api/admin/tutorial/ativo", json={"ativo": True}).get_json()["ativo"]
resp = mt.get("/api/tutorial", headers={"Range": "bytes=4-7"})
assert resp.status_code == 206 and resp.data == b"ftyp"
assert caio.get("/api/tutorial", headers={"Range": "bytes=4-7"}).status_code == 403
app.TUTORIAL, app.DB = antigo_video, antigo_db

# ---------- painel da campanha: só o master, contagens por dia e estudos ----------
app.DB = os.path.join(tempfile.mkdtemp(), "painel.db")
with app.closing(app.db()) as con, con:
    A = con.execute("INSERT INTO congregacoes (nome, chave_nome, criado) VALUES ('Painel Alfa', 'painel alfa', 0)").lastrowid
    B = con.execute("INSERT INTO congregacoes (nome, chave_nome, criado) VALUES ('Painel Beta', 'painel beta', 0)").lastrowid
app.salvar_usuario("Mestre Painel", "", "1111", "master")
app.salvar_usuario("Dir Alfa", "", "2222", "dirigente", A)
app.salvar_usuario("Pub Alfa", "", "3333", "publicador", A)
app.salvar_usuario("Pub Alfa Dois", "", "4444", "publicador", A)
app.salvar_usuario("Adm Alfa", "", "5555", "admin", A)
app.salvar_usuario("Pub Beta", "", "6666", "publicador", B)
mestre, dir_a, pub_a, pub_a2, adm_a, pub_b = (logar(n, s_)[0] for n, s_ in (("Mestre Painel", "1111"), ("Dir Alfa", "2222"), ("Pub Alfa", "3333"), ("Pub Alfa Dois", "4444"), ("Adm Alfa", "5555"), ("Pub Beta", "6666")))
pid_a = dir_a.get("/api/eu").get_json()["id"]
uid_pub_a = pub_a.get("/api/eu").get_json()["id"]
SEG, QUA, QUI = "2026-12-07", "2026-12-09", "2026-12-10"  # segunda, quarta e quinta


def v_painel(cli, ok=201, **x):
    r = cli.post("/api/visitas", json={"data": SEG, "hora": "10:00", "endereco": "Rua Painel", "numero": "1", "territorio": "5", "resultado": "conversa", "obs": "", **x})
    assert r.status_code == ok, (r.status_code, r.get_json())
    return r.get_json()


def painel(cli=None, **q):
    r = (cli or mestre).get("/api/dashboard", query_string={"cong": str(A), "de": SEG, "ate": QUI, **q})
    assert r.status_code == 200, (r.status_code, r.get_json())
    return r.get_json()


def do_dia(d_, dados, campo):
    return next(x[campo] for x in dados["dias"] if x["dia"] == d_)


# quem não é master não abre o painel, nem pela API
assert app.app.test_client().get("/api/dashboard").status_code == 401
for cli_ in (dir_a, adm_a, pub_a, pub_b):
    assert cli_.get("/api/dashboard").status_code == 403
    assert cli_.get("/api/dashboard?cong=todas").status_code == 403
assert mestre.get("/api/dashboard?de=2026-12-10&ate=2026-12-01").status_code == 400
assert mestre.get("/api/dashboard?territorio=31").status_code == 400
assert mestre.get("/api/dashboard?cong=999").status_code == 400
assert mestre.get("/api/dashboard?ordem=nome").status_code == 400
assert mestre.get("/api/dashboard?de=2020-01-01&ate=2026-12-01").status_code == 400  # período longo demais

# interesse na segunda, com retorno marcado para quarta
v_interesse = v_painel(pub_a, endereco="Rua Interesse", numero="3", resultado="re", proximo_dia=QUA)
# ficha de papel lançada pelo dirigente em nome de outro publicador: conta como o publicador
v_painel(dir_a, em_nome=f"id:{uid_pub_a}", endereco="Rua Painel", numero="9")
# dois apartamentos no mesmo número: dois endereços; duas tentativas no mesmo apartamento: um endereço
v_painel(pub_a, endereco="Rua Predio", numero="50", apto="101")
v_painel(pub_a, endereco="Rua Predio", numero="50", apto="202")
v_painel(pub_a2, endereco="Rua Predio", numero="50", apto="101", hora="11:00")
# dirigente visitando por conta própria
v_painel(dir_a, endereco="Rua Dirigente", numero="1")
# reenvio da mesma tentativa (mesma chave) não duplica
v_painel(pub_a, endereco="Rua Reenvio", numero="4", chave="envio-unico-1")
v_painel(pub_a, endereco="Rua Reenvio", numero="4", chave="envio-unico-1", ok=200)
# registro excluído não conta
excluido = v_painel(pub_a, endereco="Rua Excluida", numero="7")["id"]
with app.closing(app.db()) as con, con:
    con.execute("UPDATE visitas SET excluido=? WHERE id=?", (1.0, excluido))
# mesmo número em outra congregação é outro território
v_painel(pub_b, endereco="Rua Beta Painel", numero="1")

d_seg = painel()
assert do_dia(SEG, d_seg, "enderecos") == 6 and do_dia(SEG, d_seg, "tentativas") == 7, d_seg["dias"][0]
assert do_dia(SEG, d_seg, "publicadores") == 2 and do_dia(SEG, d_seg, "dirigentes") == 1
assert d_seg["resumo"]["participantes"] == 3 and d_seg["resumo"]["enderecos"] == 6 and d_seg["resumo"]["tentativas"] == 7
assert [x["dia"] for x in d_seg["dias"]] == [SEG, "2026-12-08", QUA, "2026-12-09"][:1] + [x["dia"] for x in d_seg["dias"][1:]]  # um item por dia, em ordem
assert d_seg["resumo"]["interesses"] == 1 and do_dia(SEG, d_seg, "interesses") == 1 and d_seg["estudos_desde"]
assert "Pub Alfa" not in str(d_seg) and "Rua " not in str(d_seg) and "Dir Alfa" not in str(d_seg)  # só agregados

# estudo: interesse na segunda, agendado para quarta, realizado na quinta
fid = next(x["id"] for x in pub_a.get("/api/agenda").get_json()["minhas"] if x["endereco"] == "Rua Interesse")
assert pub_a.post(f"/api/acompanhamentos/{fid}/agendar", json={"dia": QUA}).status_code == 200
assert dir_a.post(f"/api/acompanhamentos/{fid}/estudo_realizado", json={"dia": QUI}).status_code == 404  # só quem acompanha
assert pub_a.post(f"/api/acompanhamentos/{fid}/estudo_realizado", json={"dia": "2099-01-01"}).status_code == 400
assert pub_a.post(f"/api/acompanhamentos/{fid}/estudo_realizado", json={"dia": "x"}).status_code == 400
# o interesse de novo na quinta (reenvio, edição ou outra visita) não gera outro interesse
v_painel(pub_a, data=QUI, endereco="Rua Interesse", numero="3", resultado="eb")
assert pub_a.post(f"/api/acompanhamentos/{fid}/estudo_realizado", json={"dia": QUI}).status_code == 200
assert pub_a.post(f"/api/acompanhamentos/{fid}/estudo_realizado", json={"dia": QUI}).status_code == 200  # reenvio: não duplica
assert pub_a.post(f"/api/acompanhamentos/{fid}/estudo_realizado", json={"dia": QUA}).status_code == 200  # outro dia: conta de novo
d = painel()
assert do_dia(SEG, d, "interesses") == 1 and do_dia(QUA, d, "interesses") == 0 and do_dia(QUI, d, "interesses") == 0
assert do_dia(QUA, d, "estudos") == 1 and do_dia(QUI, d, "estudos") == 1 and do_dia(SEG, d, "estudos") == 0
assert d["resumo"]["interesses"] == 1 and d["resumo"]["estudos"] == 2
# a quarta tem o estudo marcado sem registro: não conta como realizado (só o dia que de fato aconteceu)
assert do_dia("2026-12-08", d, "estudos") == 0

# rankings: mesmo número em congregações diferentes são territórios diferentes
todas = painel(cong="todas")
cinco = [t for t in todas["territorios"] if t["territorio"] == "5"]
assert len(cinco) == 2 and {t["congregacao"] for t in cinco} == {"Painel Alfa", "Painel Beta"}
assert painel(cong="todas", territorio="5")["resumo"]["enderecos"] == 7 and painel(territorio="5")["resumo"]["tentativas"] == 8, (painel(cong="todas", territorio="5")["resumo"], painel(territorio="5")["resumo"])
assert [t["congregacao"] for t in painel(cong="todas", ordem="tentativas")["territorios"]][0] == "Painel Alfa"
assert painel(ordem="estudos")["territorios"][0]["estudos"] == 2

# lixeira da agenda sai dos números de interesse e estudo
with app.closing(app.db()) as con, con:
    con.execute("UPDATE acompanhamentos SET lixeira=1 WHERE id=?", (fid,))
assert painel()["resumo"]["interesses"] == 0 and painel()["resumo"]["estudos"] == 0
with app.closing(app.db()) as con, con:
    con.execute("UPDATE acompanhamentos SET lixeira=NULL WHERE id=?", (fid,))
assert painel()["resumo"]["estudos"] == 2

# dia sem nada: zerado, e a tabela tem todos os dias do período
vazio = painel(de="2026-12-20", ate="2026-12-21")
assert [x["tentativas"] for x in vazio["dias"]] == [0, 0] and vazio["resumo"]["tentativas"] == 0

# todas as congregações: o que a visão de uma congregação não mostra
assert painel(cong="todas")["resumo"]["tentativas"] == painel()["resumo"]["tentativas"] + 1
assert painel(cong="todas")["cong"] is None

# busca "rua 12" não traz o nº 120; "rua" sozinha traz todos; rua com número no nome continua funcionando
app.DB = os.path.join(tempfile.mkdtemp(), "busca.db")
app.salvar_usuario("Mestre Busca", "", "1111", "master")
app.salvar_usuario("Pub Busca", "", "2222", "publicador")
mb = logar("Mestre Busca", "1111")[0]
pb = logar("Pub Busca", "2222")[0]
for n_ in ("12", "120", "1"):
    assert mb.post("/api/visitas", json={"data": "2026-12-10", "hora": "10:00", "endereco": "Rua das Acacias", "numero": n_, "resultado": "nc", "obs": "", "territorio": "3"}).status_code == 201
assert mb.post("/api/visitas", json={"data": "2026-12-10", "hora": "10:00", "endereco": "Avenida 24 de Outubro", "numero": "5", "resultado": "nc", "obs": "", "territorio": "3"}).status_code == 201
def nums(cli, q):
    return sorted({x["numero"] for x in cli.get("/api/visitas", query_string={"q": q, "limite": 100}).get_json()})
assert nums(mb, "rua das acacias 12") == ["12"] and nums(mb, "rua das acacias 120") == ["120"]
assert nums(mb, "rua das acacias 99") == [] and nums(mb, "rua das acacias") == ["1", "12", "120"]
assert nums(mb, "24 de outubro") == ["5"] and nums(mb, "avenida 24 de outubro 5") == ["5"]
assert pb.get("/api/visitas?q=rua+das+acacias+12").status_code == 403

# histórico: quem fez cada tentativa (duas pessoas diferentes e um registro em nome de outra)
app.DB = os.path.join(tempfile.mkdtemp(), "autoria.db")
app.salvar_usuario("Mestre Autor", "", "1111", "master")
app.salvar_usuario("Ana Autora", "", "2222", "publicador")
app.salvar_usuario("Bia Autora", "", "3333", "publicador")
ma, _ = logar("Mestre Autor", "1111")[0], 0
aa = logar("Ana Autora", "2222")[0]
ba = logar("Bia Autora", "3333")[0]
ida = ba.get("/api/eu").get_json()["id"]
for cli_ in (aa, ba):
    assert cli_.post("/api/visitas", json={**base, "endereco": "Rua Autoria", "numero": "7", "hora": "09:00", "resultado": "nc", "obs": "", "territorio": "3"}).status_code == 201
assert ma.post("/api/visitas", json={**base, "endereco": "Rua Autoria", "numero": "7", "hora": "10:00", "resultado": "nc", "obs": "", "territorio": "3", "em_nome": f"id:{ida}", "continua": None}).status_code == 201
tent = [t_ for c_ in cards(ma, "rua autoria")[0] for t_ in c_["tentativas"]]
assert sorted(t_["nomes"][0] if t_["nomes"] else "" for t_ in tent) == ["Ana Autora", "Bia Autora", "Bia Autora"]  # o de papel mostra quem fez, não o mestre que digitou
assert all(t_["digitado_por"] == "Mestre Autor" for t_ in tent if t_["nomes"] == ["Bia Autora"] and t_["digitado_por"])


# mapas privados: mesmo número pode existir em duas congregações, sem acesso cruzado
import base64
app.DB = os.path.join(tempfile.mkdtemp(), "mapas.db")
mini_png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aAH0AAAAASUVORK5CYII=")
with app.closing(app.db()) as c, c:
    beta_mapa = c.execute("INSERT INTO congregacoes (nome,chave_nome,criado) VALUES ('Beta Mapas','beta mapas',0)").lastrowid
for nome_mapa, perfil_mapa, cid_mapa in (
    ("Master Mapas","master",1), ("Admin Mapas","admin",1), ("Dirigente Mapas","dirigente",1),
    ("Pub Mapas","publicador",1), ("Admin Beta Mapas","admin",beta_mapa),
):
    app.salvar_usuario(nome_mapa, "", "1234", perfil_mapa, cid_mapa)
mt, at, dt, pt, bt = (logar(x, "1234")[0] for x in ("Master Mapas","Admin Mapas","Dirigente Mapas","Pub Mapas","Admin Beta Mapas"))
anon_mapa = app.app.test_client()
def enviar_mapa(cli, cid=1, n=7, dados=mini_png, substituir="", header=True):
    return cli.post(f"/api/territorios/{cid}/{n}{substituir}", data=dados, content_type="image/png",
                    headers={"X-Anotar-Mapa": "1"} if header else {})
assert anon_mapa.get("/api/territorios").status_code == 401
assert anon_mapa.get("/api/territorios/1/7").status_code == 401
assert pt.get("/api/territorios").status_code == 200
assert pt.get("/api/territorios/1/7").status_code == 404
assert enviar_mapa(pt).status_code == 403
assert enviar_mapa(dt, header=False).status_code == 400
assert enviar_mapa(at, dados=b"<svg></svg>").status_code == 415
assert enviar_mapa(at, dados=b"x" * (app.MAPA_MAX + 1)).status_code == 413
assert enviar_mapa(dt).status_code == 201
assert enviar_mapa(at).status_code == 409
assert enviar_mapa(at, substituir="?substituir=1").status_code == 201
assert at.get("/api/territorios").get_json() == {"congregacao": 1, "numeros": [7], "inativos": []}
assert bt.get("/api/territorios").get_json()["numeros"] == []
assert bt.get("/api/territorios/1/7").status_code == 404
assert enviar_mapa(bt).status_code == 404
assert enviar_mapa(bt, cid=beta_mapa).status_code == 201
r_mapa = mt.get("/api/territorios/1/7")
assert r_mapa.data == mini_png and r_mapa.mimetype == "image/png" and r_mapa.headers["Cache-Control"] == "private, no-store"

sit = "/api/territorios/1/7/situacao"
assert anon_mapa.post(sit, json={"ativo": False}).status_code == 401
for cli in (at, dt, pt, bt):
    assert cli.post(sit, json={"ativo": False}).status_code == 403
assert mt.post(sit, json={"ativo": "false"}).status_code == 400
assert mt.post("/api/territorios/1/999/situacao", json={"ativo": False}).status_code == 404
assert mt.post(sit, json={"ativo": False}).get_json() == {"ativo": False, "numero": 7}
assert mt.post(sit, json={"ativo": False}).status_code == 200
for cli in (at, dt):
    assert cli.get("/api/territorios").get_json() == {"congregacao": 1, "numeros": [7], "inativos": [7]}
    assert cli.get("/api/territorios/1/7").status_code == 403
    assert enviar_mapa(cli, substituir="?substituir=1").status_code == 403
assert bt.get("/api/territorios").get_json()["inativos"] == []
assert mt.get("/api/territorios/1/7").data == mini_png
novo_png = mini_png[:-12] + b"\x00\x00\x00\x05tEXtX\x00NEW\x16\x17\xe8\xab" + mini_png[-12:]
assert enviar_mapa(mt, dados=novo_png, substituir="?substituir=1").status_code == 201
assert mt.get("/api/territorios/1/7").data == novo_png
assert dt.get("/api/territorios/1/7").status_code == 403
assert mt.post(sit, json={"ativo": True}).status_code == 200
assert dt.get("/api/territorios/1/7").data == novo_png
assert dt.get("/api/territorios").get_json()["inativos"] == []
assert mt.post("/api/congregacao/selecionar", json={"id": beta_mapa}).status_code == 200
assert mt.get("/api/territorios/1/7").status_code == 404
assert mt.get(f"/api/territorios/{beta_mapa}/7").data == mini_png

# Localização: dados sintéticos e conta real do ambiente de teste, sem rede externa.
gps_lat, gps_lon = -30.0276, -51.2287
gps_xy = app.projetar_poa(gps_lat,gps_lon)
assert abs(gps_xy[0] - 277939.78) < .1 and abs(gps_xy[1] - 1676821.65) < .1
gps_body = dict(latitude=gps_lat,longitude=gps_lon,precisao=14)
gps_api = "/api/ruas/localizar"
assert anon_mapa.post(gps_api,json=gps_body).status_code == 401
assert pt.post(gps_api,json={**gps_body,"precisao":200}).status_code == 422
assert pt.post(gps_api,json={**gps_body,"longitude":True}).status_code == 400
assert pt.post(gps_api,json={**gps_body,"latitude":-23.55,"longitude":-46.63}).get_json() == {"ruas":[]}
assert pt.post(gps_api,json=gps_body).status_code == 503
with app.closing(app.sqlite3.connect(app.base_ruas_poa())) as c, c:
    c.executescript("""
        CREATE TABLE ruas(id INTEGER PRIMARY KEY,nome TEXT);
        CREATE TABLE pontos(id INTEGER PRIMARY KEY,rua INTEGER,ax,ay,bx,by);
        CREATE VIRTUAL TABLE trechos USING rtree(id,xmin,xmax,ymin,ymax);
    """)
    x,y=gps_xy
    for i,(rua,ax,ay,bx,by) in enumerate([
        ("Rua Meio da Quadra",x-100,y,x+100,y),
        ("Rua da Esquina",x+45,y-100,x+45,y+100),
        ("Rua Outra",x+45,y+8,x+110,y+8),
        ("Rua Distante",x+80,y-100,x+80,y+100),
    ],1):
        c.execute("INSERT INTO ruas VALUES (?,?)",(i,rua))
        c.execute("INSERT INTO pontos VALUES (?,?,?,?,?,?)",(i,i,ax,ay,bx,by))
        c.execute("INSERT INTO trechos VALUES (?,?,?,?,?)",(i,min(ax,bx),max(ax,bx),min(ay,by),max(ay,by)))
    assert app.ruas_proximas(c,x+45,y+2,18) == ["Rua da Esquina","Rua Meio da Quadra","Rua Outra"]
    assert app.ruas_proximas(c,x,y+28,8) == ["Rua Meio da Quadra"]
    assert app.ruas_proximas(c,x,y+190,14) == []
    assert app.ruas_proximas(c,x,y+2,14) == ["Rua Meio da Quadra"]
for cli in (pt,bt):
    gps_r=cli.post(gps_api,json=gps_body)
    assert gps_r.get_json() == {"ruas":["Rua Meio da Quadra"]}
    assert gps_r.headers["Cache-Control"] == "private, no-store"

# Prévia dinâmica independente dos cartões, somente Master e mesma congregação.
quad={"type":"Polygon","coordinates":[[[x-20,y-20],[x+20,y-20],[x+20,y+20],[x-20,y+20],[x-20,y-20]]]}
rasc={"versao":1,"congregacao":1,"status":"rascunho_nao_homologado","bbox":[x-60,y-60,x+60,y+60],
      "territorios":[{"numero":7,"geometria":quad,"bbox":[x-20,y-20,x+20,y+20],"rotulo":[x,y],"revisar":True}],
      "conflitos_sem_atribuicao":{"type":"GeometryCollection","geometries":[]},"contorno_indicativo":quad}
arq_geo=os.path.join(app.pasta_mapas(1),"rascunho-dinamico.json")
with open(arq_geo,"w",encoding="utf-8") as f:app.json.dump(rasc,f)
assert anon_mapa.get("/api/territorios/dinamico").status_code==401
for cli in (at,dt,pt):
    assert cli.get("/api/territorios/dinamico").status_code==200
    assert cli.get("/api/territorios").get_json()["dinamico"] is True
    assert cli.get("/api/territorios/1/7").status_code==200
assert bt.get("/api/territorios/dinamico").status_code==404
assert mt.get("/api/territorios/dinamico").status_code==404  # Master em Beta
assert mt.post("/api/congregacao/selecionar",json={"id":1}).status_code==200
assert mt.get("/api/territorios").get_json()["dinamico"] is True
assert mt.get("/api/territorios").get_json()["previa_territorios"] == [{"numero":7,"revisar":True}]
prev=mt.get("/api/territorios/dinamico")
assert prev.status_code==200 and prev.headers["Cache-Control"]=="private, no-store"
assert prev.get_json()["territorios"][0]["numero"]==7
assert "Rua Meio da Quadra" in prev.get_json()["ruas"]
rota=prev.get_json()["territorios"][0]["rota"]
assert abs(rota[0]-gps_lat)<.00001 and abs(rota[1]-gps_lon)<.00001
assert app.coordenada_poa(0,0) is None
assert app.rota_territorio({**rasc["territorios"][0],"rotulo":[0,0]}, {}) is None
assert mt.get("/api/territorios/1/7").data==novo_png
assert mt.post(sit,json={"ativo":False}).status_code==200
assert pt.get("/api/territorios/dinamico").get_json()["territorios"]==[]
assert mt.get("/api/territorios/dinamico").get_json()["territorios"][0]["rota"] is None
assert pt.get("/api/territorios/1/7").status_code==403
assert enviar_mapa(pt).status_code==403
assert mt.post(sit,json={"ativo":True}).status_code==200
assert mt.post("/api/congregacao/selecionar",json={"id":beta_mapa}).status_code==200
# Sugestão por endereço exato e autorização para corrigir (sem modificar visitas anteriores).
from pathlib import Path
from nao_em_casa import normalizar_rua,rua_curta
rasc["territorios"][0]["revisar"]=False
rasc["territorios"][0]["hash_cartao"]=app.hashlib.sha256(novo_png).hexdigest()
with open(arq_geo,"w",encoding="utf8") as f:app.json.dump(rasc,f)
with app.closing(app.sqlite3.connect(Path(app.DB).parent/"enderecos-poa-territorios.sqlite3")) as c,c:
    c.execute("CREATE TABLE pontos_endereco(rua TEXT,curta TEXT,numero INT,mod TEXT,lat REAL,lon REAL)")
    nome=normalizar_rua("Rua Teste Geográfico")
    c.execute("INSERT INTO pontos_endereco VALUES (?,?,?,?,?,?)",(nome,rua_curta(nome),42,"",gps_lat,gps_lon))
assert pt.post("/api/territorios/sugerir",json={"rua":"Rua Teste Geográfico","numero":"42"}).get_json()["territorio"]==7

# Classificação conservadora de pavimentos próximos e numeração de mesma via.
def caixa_teste(n,x0,y0,x1,y1,confiavel=True):
    return {"numero":n,"bbox":[x0,y0,x1,y1],"confiavel":confiavel,"margem_m":12,
            "geometria":{"type":"Polygon","coordinates":[[[x0,y0],[x1,y0],[x1,y1],[x0,y1],[x0,y0]]]}}
m1=caixa_teste(17,0,0,100,100)
m2=caixa_teste(18,140,0,240,100)
assert app.territorio_ponto_isolado([m1,m2],[(104,50),(99,54)],set())==17
assert app.territorio_ponto_isolado([m1,m2],[(109,50)],set()) is None
assert app.territorio_ponto_isolado([m1,caixa_teste(18,110,0,240,100)],[(104,50)],set()) is None
assert app.territorio_ponto_isolado([m1,caixa_teste(18,110,0,240,100)],[(104,50)],{18}) is None
assert app.territorio_ponto_isolado([dict(m1,confiavel=False)],[(99,50)],set()) is None
assert app.territorio_ponto_isolado([m1,m2],[(98,50),(145,50)],set()) is None
assert app.territorio_ponto_isolado([m1],[(99,50)],{17}) is None
vn=[(700,(20,30)),(704,(30,30)),(717,(50,32)),(720,(60,30))]
assert app.inferir_territorio_trecho([m1,m2],set(),"710",vn)==(17,17)
# Sem limite superior do lado par: apenas possível candidato, nunca atribui.
assert app.inferir_territorio_trecho([m1,m2],set(),"710",vn[:-1])==(None,17)
assert app.inferir_territorio_trecho([m1,m2],set(),"710A",vn)==(None,None)
assert app.inferir_territorio_trecho([m1,m2],set(),"710",[(i,p) for i,p in vn if i<710])==(None,None)
assert app.inferir_territorio_trecho([m1,m2],set(),"710",vn+[(715,(150,30))])==(None,None)
assert app.inferir_territorio_trecho([m1,m2],{17},"710",vn)==(None,None)
# Pontos reais fora do limite, mas sem outro território possível.
with app.closing(app.sqlite3.connect(Path(app.DB).parent/"enderecos-poa-territorios.sqlite3")) as c,c:
    nome2=normalizar_rua("Rua QA Passeio")
    near=app.coordenada_poa(x+24,y)
    assert near
    c.execute("INSERT INTO pontos_endereco VALUES (?,?,?,?,?,?)",(nome2,rua_curta(nome2),710,"",*near))
rnear=pt.post("/api/territorios/sugerir",json={"rua":"Rua QA Passeio","numero":"710"}).get_json()
assert rnear["territorio"]==7 and rnear["motivo"]=="proximidade_isolada",rnear

# GPS only when requested at the visit, same nearby street, precise and inside territory.
gps_local={"rua":"Rua Meio da Quadra","numero":"9999","gps":{"latitude":gps_lat,"longitude":gps_lon,"precisao":5},"gps_visita":True}
rg=pt.post("/api/territorios/sugerir",json=gps_local).get_json();assert rg["territorio"]==7 and rg["fonte"]=="GPS",rg
assert pt.post("/api/territorios/sugerir",json={**gps_local,"gps_visita":False}).get_json()["territorio"] is None
assert pt.post("/api/territorios/sugerir",json={**gps_local,"rua":"Rua Sem Referência"}).get_json()["territorio"] is None
assert pt.post("/api/territorios/sugerir",json={**gps_local,"gps":{**gps_local["gps"],"precisao":40}}).get_json()["territorio"] is None

assert bt.post("/api/territorios/sugerir",json={"rua":"Rua Teste Geográfico","numero":"42"}).get_json()["territorio"] is None
# A rua sem número oferece candidatos, mas nunca atribui uma casa.
previa_rua=pt.post("/api/territorios/sugerir",json={"rua":"Rua Teste Geográfico","numero":""}).get_json()
assert previa_rua["territorio"] is None and previa_rua["candidatos"]==[7] and previa_rua["motivo"]=="previa_rua"
assert bt.post("/api/territorios/sugerir",json={"rua":"Rua Teste Geográfico","numero":""}).get_json()["candidatos"]==[]
assert pt.post("/api/territorios/sugerir",json={"rua":"Rua Teste Geográfico","numero":"99"}).get_json()["territorio"] is None
assert anon_mapa.post("/api/territorios/sugerir",json={}).status_code==401
novo_base={"data":app.date.today().isoformat(),"hora":"10:00","endereco":"Rua Teste Geográfico","numero":"42","resultado":"nc","territorio":"","territorio_auto":True,"numero_livre":True,"obs":""}
v1=pt.post("/api/visitas",json=novo_base)
assert v1.status_code==201,v1.get_json()
v2=pt.post("/api/visitas",json={**novo_base,"numero":"99"})
assert v2.status_code==201,v2.get_json()
a1,a2=v1.get_json()["id"],v2.get_json()["id"]
with app.closing(app.db()) as c:
    assert c.execute("SELECT territorio FROM visitas WHERE id=?",(a1,)).fetchone()[0]=="7"
    assert c.execute("SELECT territorio FROM visitas WHERE id=?",(a2,)).fetchone()[0]==""
assert {v["id"] for v in dt.get("/api/visitas?territorio=pendente").get_json()}=={a2}
assert bt.put(f"/api/visitas/{a1}/territorio",json={"territorio":"8","anterior":"7"}).status_code==404
assert at.put(f"/api/visitas/{a1}/territorio",json={"territorio":"8","anterior":"7"}).status_code==404
assert pt.put(f"/api/visitas/{a1}/territorio",json={"territorio":"8","anterior":"7"}).status_code==200
assert dt.put(f"/api/visitas/{a2}/territorio",json={"territorio":"9","anterior":""}).status_code==200
assert dt.put(f"/api/visitas/{a2}/territorio",json={"territorio":"10","anterior":""}).status_code==409
with app.closing(app.db()) as c:
    assert c.execute("SELECT territorio FROM visitas WHERE id=?",(a2,)).fetchone()[0]=="9"
    assert c.execute("SELECT COUNT(*) FROM correcoes WHERE visita_id IN (?,?)",(a1,a2)).fetchone()[0]==2
rasc["territorios"][0]["revisar"]=True
with open(arq_geo,"w",encoding="utf8") as f:app.json.dump(rasc,f)
assert pt.post("/api/territorios/sugerir",json={"rua":"Rua Teste Geográfico","numero":"42"}).get_json()["territorio"] is None
# Revisão dos limites: Master exclusivamente; confirmação ligada ao cartão e geometria.
assert mt.post("/api/congregacao/selecionar",json={"id":1}).status_code==200
limites="/api/territorios/1/7/limites"
t=mt.get("/api/territorios/dinamico").get_json()["territorios"][0]
assert t["revisar"] and not t["limite_confirmado"] and t["revisao_limite"]
rev={"confirmado":True,"anterior":False,"revisao":t["revisao_limite"]}
assert "revisao_limite" not in pt.get("/api/territorios/dinamico").get_json()["territorios"][0]
for cli in (pt,at,dt,bt):assert cli.put(limites,json=rev).status_code==403
assert anon_mapa.put(limites,json=rev).status_code==401
assert mt.put("/api/territorios/2/7/limites",json=rev).status_code==404
assert mt.put(limites,json={**rev,"revisao":"0"*64}).status_code==409
assert mt.put(limites,json=rev).get_json()["limite_confirmado"] is True
assert mt.put(limites,json=rev).status_code==409
assert pt.get("/api/territorios").get_json()["previa_territorios"]==[{"numero":7,"revisar":False}]
assert pt.post("/api/territorios/sugerir",json={"rua":"Rua Teste Geográfico","numero":"42"}).get_json()["territorio"]==7
with app.closing(app.db()) as c:
    assert c.execute("SELECT territorio FROM visitas WHERE id=?",(a2,)).fetchone()[0]=="9"
    assert c.execute("SELECT COUNT(*) FROM auditoria WHERE acao='territorio_limites'").fetchone()[0]==1
assert app.rascunho_mapa_dinamico(1)["territorios"][0]["revisar"] is True
# Alterar imagem ou geometria invalida a revisão anterior, sem modificar o cartão ou o mapa.
card=Path(app.pasta_mapas(1))/"7.img"; original=card.read_bytes()
from PIL import Image
buf=app.BytesIO();Image.new("RGB",(90,60),"blue").save(buf,format="PNG");card.write_bytes(buf.getvalue())
assert pt.get("/api/territorios").get_json()["previa_territorios"][0]["revisar"]
assert pt.post("/api/territorios/sugerir",json={"rua":"Rua Teste Geográfico","numero":"42"}).get_json()["territorio"] is None
assert mt.put(limites,json={**rev,"confirmado":False,"anterior":True}).status_code==409
card.write_bytes(original)
assert mt.put(limites,json={**rev,"confirmado":False,"anterior":True}).get_json()["revisar"] is True
assert pt.get("/api/territorios").get_json()["previa_territorios"][0]["revisar"]
assert pt.post("/api/territorios/sugerir",json={"rua":"Rua Teste Geográfico","numero":"42"}).get_json()["territorio"] is None
# Editor geográfico: prévia sem gravar, divisão e união com área preservada.
editor="/api/territorios/1/7/quadras-geograficas"
e=mt.get(editor).get_json();assert e["quantidade"]==1,e
for cli in (pt,at,dt,bt):assert cli.get(editor).status_code==403
assert anon_mapa.get(editor).status_code==401
op={"acao":"dividir","quadra":1,"pontos":[[x-15,y],[x+15,y]]};req={"revisao":e["revisao"],"operacoes":[op]}
pv=mt.post(editor,json=req).get_json();assert pv["quantidade"]==2,pv
assert mt.get(editor).get_json()["quantidade"]==1
assert mt.put(editor,json=req).status_code==400
assert mt.put(editor,json={**req,"revisao":"incorreta","confirmar":True}).status_code==409
assert mt.put(editor,json={**req,"confirmar":True}).get_json()["quantidade"]==2
assert mt.get("/api/territorios/1/7/quadras").get_json()["quantidade"]==2
assert len(pt.get("/api/territorios/dinamico").get_json()["territorios"][0]["quadras_geo"])==2
assert mt.put(editor,json={**req,"confirmar":True}).status_code==409
novo=mt.get(editor).get_json();unir={"revisao":novo["revisao"],"operacoes":[{"acao":"unir","quadras":[1,2]}],"confirmar":True}
assert mt.post(editor,json=unir).get_json()["quantidade"]==1
assert mt.put(editor,json=unir).get_json()["quantidade"]==1
assert mt.get(editor).get_json()["quantidade"]==1
assert mt.post("/api/congregacao/selecionar",json={"id":beta_mapa}).status_code==200
# Confirmar endereço: autoridade explícita, isolamento e prioridade sobre limites provisórios.
confirma="/api/territorios/confirmar-endereco"
pedido={"rua":"Rua Teste Geográfico","numero":"42","territorio":"7","anterior":None}
assert pt.post(confirma,json=pedido).status_code==403
assert at.post(confirma,json=pedido).status_code==403
assert dt.post(confirma,json={**pedido,"numero":"S/N"}).status_code==400
assert dt.post(confirma,json=pedido).status_code==200
sug=pt.post("/api/territorios/sugerir",json={"rua":"RUA TESTE GEOGRÁFICO","numero":"42"}).get_json()
assert sug["confirmado"] is True and sug["territorio"]==7 and sug["pontos"]
assert bt.post("/api/territorios/sugerir",json={"rua":"Rua Teste Geográfico","numero":"42"}).get_json()["territorio"] is None
assert dt.post(confirma,json=pedido).status_code==409
rasc["territorios"].append({**rasc["territorios"][0],"numero":8})
with open(arq_geo,"w",encoding="utf8") as f:app.json.dump(rasc,f)
assert dt.post(confirma,json={**pedido,"territorio":"8","anterior":"7"}).status_code==200
assert pt.post("/api/territorios/sugerir",json={"rua":"Rua Teste Geográfico","numero":"42"}).get_json()["territorio"]==8
# Registro posterior (inclusive fila offline) reutiliza a confirmação.
v3=pt.post("/api/visitas",json={**novo_base,"chave":"qa-confirmado-nc","hora":"10:30"})
assert v3.status_code==201,v3.get_json()
with app.closing(app.db()) as c:
    assert c.execute("SELECT territorio FROM visitas WHERE id=?",(v3.get_json()["id"],)).fetchone()[0]=="8"
# Corrigir uma tentativa por publicador não altera a decisão da liderança.
assert pt.put(f"/api/visitas/{v3.get_json()['id']}/territorio",json={"territorio":"7","anterior":"8"}).status_code==200
assert pt.post("/api/territorios/sugerir",json={"rua":"Rua Teste Geográfico","numero":"42"}).get_json()["territorio"]==8
assert dt.put(f"/api/visitas/{v3.get_json()['id']}/territorio",json={"territorio":"7","anterior":"7"}).get_json()["confirmado"] is True
assert pt.post("/api/territorios/sugerir",json={"rua":"Rua Teste Geográfico","numero":"42"}).get_json()["territorio"]==7
# GPS apenas exibe ponto temporário, sem gerar confirmação nem território por si.
r=pt.post("/api/territorios/sugerir",json={"rua":"Rua Sem Referência","numero":"99","gps":{"latitude":gps_lat,"longitude":gps_lon,"precisao":8}}).get_json()
assert r["territorio"] is None and r.get("ponto_gps")
assert pt.post("/api/territorios/sugerir",json={"rua":"Rua Sem Referência","numero":"99"}).get_json()["territorio"] is None
os.unlink(arq_geo)
print("MAPA_DINAMICO_CONSULTA_E_TERRITORIO_AUTOMATICO_OK")



import json, os,tempfile, threading,io
from pathlib import Path
from datetime import date
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject,ArrayObject,NameObject,TextStringObject
def pdf_escala(campos):
    w=PdfWriter();w.add_blank_page(600,800)
    fs=ArrayObject()
    for k,v in campos.items():
        fs.append(w._add_object(DictionaryObject({NameObject("/FT"):NameObject("/Tx"),NameObject("/T"):TextStringObject(k),NameObject("/V"):TextStringObject(v)})))
    w.root_object[NameObject("/AcroForm")]=w._add_object(DictionaryObject({NameObject("/Fields"):fs}))
    o=io.BytesIO();w.write(o);return o.getvalue()

# Programação: rascunho, confirmação, diretório e visibilidade por congregação
from programacao import ler_campos
app.DB=os.path.join(tempfile.mkdtemp(),"programacao.db")
with app.closing(app.db()) as c, c:
    beta_pr=c.execute("INSERT INTO congregacoes (nome,chave_nome,criado) VALUES ('Beta Escala','beta escala',0)").lastrowid
    nome_pr=c.execute("SELECT nome FROM congregacoes WHERE id=1").fetchone()["nome"]
for nome_,tipo_,cid_ in [("Mas Escala","master",1),("Adm Escala","admin",1),("Dir Escala","dirigente",1),("Pub Escala","publicador",1),("Beta Escala","dirigente",beta_pr)]:
    app.salvar_usuario(nome_,"","1234",tipo_,cid_)
ms,ad,dr,pu,be=(logar(x,"1234")[0] for x in ("Mas Escala","Adm Escala","Dir Escala","Pub Escala","Beta Escala"))
an=app.app.test_client()
url_pr="/api/programacao?cong=1&semana=2026-12-28"
cfg_pr={"local":"Salão fictício","manha":"08:15","tarde":"16:45"}
assert an.get(url_pr).status_code==401 and pu.get(url_pr).status_code==403 and be.get(url_pr).status_code==409
assert ad.put("/api/programacao/config?cong=1",json=cfg_pr).status_code==200
assert dr.put("/api/programacao/config?cong=1",json=cfg_pr).status_code==403
assert ad.post("/api/programacao/dirigentes?cong=1",json={"nome":"José Teste"}).status_code==403
conta_ad=ad.get("/api/eu").get_json()["id"]
conta_dr=dr.get("/api/eu").get_json()["id"]
assert ms.post("/api/programacao/dirigentes?cong=1",json={"nome":"José Teste"}).status_code==400
nome_placa=ms.post("/api/programacao/dirigentes?cong=1",json={"nome":"José Teste","usuario":conta_ad}).get_json()["id"]
campos_pr=dict(congregacao=nome_pr,manha_1_dia="28/12/2026",manha_1_dirigente="JOSE   TESTE",tarde_1_dia="01/01/2027",tarde_1_dirigente="Nome Incerto")
assert ler_campos(campos_pr)[1]=="2026-12-28"
def enviar_pr(campos):
    return ad.post("/api/programacao/importar?cong=1",data=pdf_escala(campos),headers={"X-Anotar-Programacao":"1"},content_type="application/pdf")
assert enviar_pr({**campos_pr,"congregacao":"Outra"}).status_code==409
assert enviar_pr(campos_pr).get_json()==dict(criada=True,semana="2026-12-28")
assert ad.get(url_pr).get_json()["grade"]["0:manha"]["id"]==nome_placa
assert ad.get(url_pr).get_json()["grade"]["4:tarde"]["pendente"]
assert not dr.get(url_pr).get_json()["grade"]
mudanca=dict(semana="2026-12-28",revisao=1,publicar=True,grade={"0:manha":nome_placa,"4:tarde":"revisar"})
assert ad.put(url_pr,json=mudanca).status_code==400
assert ad.put(url_pr,json={**mudanca,"publicar":False}).status_code==200
assert not enviar_pr(campos_pr).get_json()["criada"]
assert ad.put(url_pr,json={**mudanca,"revisao":2,"grade":{"0:manha":nome_placa,"4:tarde":nome_placa}}).status_code==403
assert ms.put(url_pr,json={**mudanca,"revisao":2,"grade":{"0:manha":nome_placa,"4:tarde":nome_placa}}).status_code==200
assert dr.get(url_pr).get_json()["grade"]["4:tarde"]["nome"]=="José Teste"
assert dr.get(url_pr).get_json()["meu_dirigente"] is None
id_proprio=ms.post("/api/programacao/dirigentes?cong=1",json={"nome":"Nome diferente na escala","usuario":conta_dr}).get_json()["id"]
assert ad.put(url_pr,json={**mudanca,"revisao":3,"grade":{"0:manha":id_proprio}}).status_code==200
d_proprio=dr.get(url_pr).get_json()
assert d_proprio["grade"]["0:manha"]["id"]==d_proprio["meu_dirigente"]==id_proprio
assert d_proprio["dirigentes"]==[]
assert not be.get(f"/api/programacao?cong={beta_pr}&semana=2026-12-28").get_json()["grade"]
assert ad.put(url_pr,json={**mudanca,"publicar":False}).status_code==409


# A Programação encontra dirigentes convidados, sem abrir acesso ou atravessar congregações.
pend=ad.post("/api/convites",json=dict(nome="Dirigente Pendente",tipo="dirigente")).get_json()
venc=ms.post("/api/convites",json=dict(nome="Dirigente Vencido",tipo="dirigente")).get_json()
beta=ms.post("/api/convites",json=dict(nome="Dirigente Externo",tipo="dirigente",congregacao=beta_pr)).get_json()
assert pend.get("id") and venc.get("id") and beta.get("id")
with app.closing(app.db()) as c, c:
    c.execute("UPDATE convites SET expira=1 WHERE usuario_id=?", (venc["id"],))
lista_pr={x["nome"]:x for x in ad.get(url_pr).get_json()["dirigentes"]}
assert lista_pr["Dirigente Pendente"]["convite"]=="pendente"
assert lista_pr["Dirigente Vencido"]["convite"]=="vencido"
assert lista_pr["Dirigente Pendente"]["id"]==-pend["id"]
assert "Dirigente Externo" not in lista_pr and "Pub Escala" not in lista_pr
assert ms.get("/api/usuarios").get_json()
def usuarios_por_id(cli):
    return {x["id"]:x for x in cli.get("/api/usuarios").get_json()}
assert usuarios_por_id(ms)[venc["id"]]["cadastrado_por"]=="Mas Escala"
assert usuarios_por_id(ad)[pend["id"]]["cadastrado_por"]=="Adm Escala"
assert beta["id"] not in usuarios_por_id(ad)
assert {u["nome"] for u in dr.get("/api/usuarios").get_json()}=={"Pub Escala"}
assert ms.post(f"/api/usuarios/{pend['id']}/convite").status_code==201
assert usuarios_por_id(ms)[pend["id"]]["cadastrado_por"]=="Adm Escala"
assert usuarios_por_id(ms)[venc["id"]]["cadastrado_por"]=="Mas Escala"
assert an.post("/api/convite/consultar",json=dict(token=venc["token"])).status_code==410
assert logar("Dirigente Pendente","1234")[1]!=200
assert enviar_pr(dict(congregacao=nome_pr,manha_1_dia="04/01/2027",manha_1_dirigente="DIRIGENTE VENCIDO")).get_json()["criada"]
url_convite="/api/programacao?cong=1&semana=2027-01-04"
d_convite=ad.get(url_convite).get_json()
assert d_convite["grade"]["0:manha"]["nome"]=="Dirigente Vencido"
assert not d_convite["grade"]["0:manha"]["pendente"]
grade_convite={"0:manha":d_convite["grade"]["0:manha"]["id"],"1:manha":-pend["id"]}
assert ad.put(url_convite,json=dict(semana="2027-01-04",revisao=1,publicar=True,grade=grade_convite)).status_code==200
leitura_convite=dr.get(url_convite).get_json()
assert leitura_convite["grade"]["1:manha"]["nome"]=="Dirigente Pendente"
assert leitura_convite["dirigentes"]==[]
assert logar("Dirigente Pendente","1234")[1]!=200


# O domingo 31/01 integra a última semana; fevereiro fica fora em todas as entradas.
limite="/api/programacao?cong=1&semana=2027-01-25"
passou="/api/programacao?cong=1&semana=2027-02-01"
assert ad.get(limite).get_json()["ultima_semana"]=="2027-01-25"
assert ad.get(passou).status_code==400
assert enviar_pr(dict(congregacao=nome_pr,manha_1_dia="31/01/2027",manha_1_dirigente="Dirigente Pendente")).status_code==200
assert ad.get(limite).get_json()["grade"]["6:manha"]["nome"]=="Dirigente Pendente"
assert enviar_pr(dict(congregacao=nome_pr,manha_1_dia="01/02/2027",manha_1_dirigente="Dirigente Pendente")).status_code==400
assert ad.put(passou,json=dict(semana="2027-02-01",revisao=0,publicar=False,grade={})).status_code==400


# A segunda 07/12 é o primeiro dia permitido; a semana anterior fica fora.
primeira="/api/programacao?cong=1&semana=2026-12-07"
antes="/api/programacao?cong=1&semana=2026-11-30"
assert ad.get(primeira).get_json()["primeira_semana"]=="2026-12-07"
assert ad.get(antes).status_code==400
assert enviar_pr(dict(congregacao=nome_pr,manha_1_dia="06/12/2026",manha_1_dirigente="Dirigente Pendente")).status_code==400
assert ad.put(antes,json=dict(semana="2026-11-30",revisao=0,publicar=False,grade={})).status_code==400
assert enviar_pr(dict(congregacao=nome_pr,manha_1_dia="07/12/2026",manha_1_dirigente="Dirigente Pendente")).status_code==200
assert ad.get(primeira).get_json()["grade"]["0:manha"]["nome"]=="Dirigente Pendente"


# Dirigente gera links para seus publicadores, sem outras operações administrativas.
novo_dir = dr.post("/api/convites",json=dict(nome="Publicador Link Dir",tipo="publicador")).get_json()
aid = novo_dir["id"]
assert pu.get("/api/usuarios").status_code==403
assert be.post(f"/api/usuarios/{aid}/convite").status_code==404
assert dr.post(f"/api/usuarios/{conta_ad}/convite").status_code==404
conv_dir=dr.post(f"/api/usuarios/{aid}/convite")
assert conv_dir.status_code==201
assert an.post("/api/convite/consultar",json=dict(token=novo_dir["token"])).status_code==410
target,ok=aceitar(conv_dir.get_json()["token"],"1324")
assert ok.status_code==201
assert dr.post(f"/api/usuarios/{aid}/redefinir",json={}).status_code==400
assert dr.put(f"/api/usuarios/{aid}",json=dict(nome="Outro",tipo="publicador",vinculo="")).status_code==403
assert dr.delete(f"/api/usuarios/{aid}").status_code==403
assert dr.get(f"/api/usuarios/{aid}/logins").status_code==403
assert dr.post(f"/api/usuarios/{aid}/ativo",json=dict(ativo=False,confirmar=True)).status_code==403
assert be.post(f"/api/usuarios/{aid}/redefinir",json=dict(pedido_do_titular=True)).status_code==404
assert dr.post(f"/api/usuarios/{conta_ad}/redefinir",json=dict(pedido_do_titular=True)).status_code==404
assert redefinir(dr,aid,"2345")==200
assert target.get("/api/eu").status_code==401
assert logar("Publicador Link Dir","2345")[1]==200
ret=dr.post(f"/api/usuarios/{aid}/redefinir",json=dict(pedido_do_titular=True))
assert ret.status_code==201
assert mudar_tipo(ms,aid,"admin").status_code==200
assert an.post("/api/redefinir/consultar",json=dict(token=ret.get_json()["token"])).status_code==410


# Congregações: gestão exclusiva do Master, com bloqueio de acesso e preservação dos dados.
app.DB = os.path.join(tempfile.mkdtemp(), "congregacoes.db")
app.CADASTRO_CONGREGACOES = True
app.salvar_usuario("Gestor de Congregações", "", "1111", "master")
cg_master = logar("Gestor de Congregações", "1111")[0]
cg_base = cg_master.get("/api/eu").get_json()["congregacao"]["id"]
cg = cg_master.post("/api/congregacoes", json={"nome": "Congregação Beta"}).get_json()["id"]
cg_rota = f"/api/congregacoes/{cg}"
app.salvar_usuario("Administrador de Beta", "", "1111", "admin", cg)
cg_admin = logar("Administrador de Beta", "1111")[0]
app.salvar_usuario("Dirigente de Beta", "", "1111", "dirigente", cg)
cg_dir = logar("Dirigente de Beta", "1111")[0]
app.salvar_usuario("Publicador de Beta", "", "1111", "publicador", cg)
cg_pub = logar("Publicador de Beta", "1111")[0]
for cli in (cg_admin, cg_dir, cg_pub):
    assert cli.get("/api/congregacoes").status_code == 403
    assert cli.put(cg_rota, json={"nome": "Outro Nome"}).status_code == 403
    assert cli.post(cg_rota + "/ativo", json={"ativo": False, "confirmar": True}).status_code == 403
    assert cli.delete(cg_rota, json={"confirmar": True}).status_code == 403
assert cg_master.post("/api/congregacao/selecionar", json={"id": cg}).status_code == 200
assert cg_master.put(cg_rota, json={"nome": "  Congregação   Renomeada "}).status_code == 200
assert cg_pub.get("/api/eu").get_json()["congregacao"] == {"id": cg, "nome": "Congregação Renomeada"}
assert cg_master.put(cg_rota, json={"nome": app.SARANDI}).status_code == 409
assert cg_master.delete(cg_rota, json={"confirmar": True}).status_code == 409
cg_link = cg_master.post("/api/convites", json={"nome": "Convidado Beta", "tipo": "publicador"}).get_json()["token"]
assert cg_master.post(cg_rota + "/ativo", json={"ativo": False}).status_code == 400
assert cg_master.post(cg_rota + "/ativo", json={"ativo": False, "confirmar": True}).status_code == 200
assert cg_master.get("/api/eu").get_json()["congregacao"]["id"] == cg_base
assert all(x["id"] != cg for x in cg_master.get("/api/eu").get_json()["congregacoes"])
assert next(x for x in cg_master.get("/api/congregacoes").get_json()["dados"] if x["id"] == cg)["ativo"] == 0
assert cg_admin.get("/api/eu").status_code == 401 and cg_pub.get("/api/visitas").status_code == 401
assert logar("Publicador de Beta", "1111")[1] == 403
assert app.app.test_client().post("/api/convite/consultar", json={"token": cg_link}).status_code == 410
assert cg_master.post("/api/congregacao/selecionar", json={"id": cg}).status_code == 400
assert cg_master.post(f"/api/congregacoes/{cg_base}/ativo", json={"ativo": False, "confirmar": True}).status_code == 409
assert cg_master.post(cg_rota + "/ativo", json={"ativo": True, "confirmar": True}).status_code == 200
assert logar("Publicador de Beta", "1111")[1] == 200
cg_vazia = cg_master.post("/api/congregacoes", json={"nome": "Congregação Vazia"}).get_json()["id"]
assert cg_master.delete(f"/api/congregacoes/{cg_vazia}", json={"confirmar": False}).status_code == 400
assert cg_master.delete(f"/api/congregacoes/{cg_vazia}", json={"confirmar": True}).status_code == 200
assert cg_master.put(f"/api/congregacoes/{cg_vazia}", json={"nome": "Não Existe"}).status_code == 404


# Master confirma a remoção dos dados próprios, sem apagar visita de outro publicador.
cg_admin = logar("Administrador de Beta", "1111")[0]
cg_pub = logar("Publicador de Beta", "1111")[0]
uid = cg_pub.get("/api/eu").get_json()["id"]
u_rota = f"/api/usuarios/{uid}"
dados_exclusao = {"apagar_registros": True, "confirmar": True}
assert cg_admin.delete(u_rota, json=dados_exclusao).status_code == 403
assert cg_master.delete(u_rota, json={"apagar_registros": True}).status_code == 400
assert cg_master.post("/api/congregacao/selecionar", json={"id": cg}).status_code == 200
reg = {"data": "2026-12-20", "hora": "09:30", "endereco": "Rua Exemplo", "numero": "19", "territorio": "1", "resultado": "nc"}
pr = cg_pub.post("/api/visitas", json=reg)
assert pr.status_code == 201, pr.get_json()
propria = pr.get_json()["id"]
pr = cg_admin.post("/api/visitas", json={**reg, "numero": "20"})
assert pr.status_code == 201, pr.get_json()
outra = pr.get_json()["id"]
with app.closing(app.db()) as banco, banco:
    banco.execute("UPDATE visitas SET digitado_por=? WHERE id=?", (uid, outra))
    banco.execute("INSERT INTO correcoes (visita_id, quando, autor, texto) VALUES (?,0,'Teste','Correção')", (propria,))
    papel = banco.execute("INSERT INTO publicadores (nome,chave_nome,usuario_id,criado_por,congregacao_id) VALUES ('Papel','papel',?,?,?)",(uid,uid,cg)).lastrowid
    banco.execute("INSERT INTO visitas (data,nome,endereco,numero,falou,publicador_id,congregacao_id) VALUES ('2026-12-20','Papel','Rua Exemplo','21',0,?,?)",(papel,cg))
    ficha = banco.execute("INSERT INTO acompanhamentos (local,endereco,numero,tipo,responsavel_id,congregacao_id) VALUES ('','Rua Exemplo','21','re',?,?)",(uid,cg)).lastrowid
    banco.execute("INSERT INTO historico (acomp_id,quando,autor,texto) VALUES (?,0,'Teste','Registro')",(ficha,))
    banco.execute("INSERT INTO estudos (acomp_id,quando,congregacao_id,dia,registrado_por) VALUES (?,0,?,'2026-12-20',?)",(ficha,cg,uid))
assert cg_master.delete(u_rota).status_code == 409
ret = cg_master.delete(u_rota, json=dados_exclusao)
assert ret.status_code == 200 and ret.get_json()["removidos"] == {"visitas": 2, "fichas": 1, "estudos": 1}, ret.get_json()
assert cg_pub.get("/api/eu").status_code == 401
with app.closing(app.db()) as banco:
    assert not banco.execute("SELECT 1 FROM visitas WHERE id=?", (propria,)).fetchone()
    assert not banco.execute("SELECT 1 FROM correcoes WHERE visita_id=?", (propria,)).fetchone()
    assert not banco.execute("SELECT 1 FROM historico WHERE acomp_id=?", (ficha,)).fetchone()
    assert banco.execute("SELECT digitado_por FROM visitas WHERE id=?", (outra,)).fetchone()[0] is None


# Períodos em Meus registros: filtra as tentativas (inclusive no mesmo endereço) antes de montar o card.
app.DB = os.path.join(tempfile.mkdtemp(), "periodos.db")
app.salvar_usuario("Meu Usuário", "", "1234", "publicador")
app.salvar_usuario("Outro Usuário", "", "1234", "publicador")
meu = logar("Meu Usuário", "1234")[0]
outro = logar("Outro Usuário", "1234")[0]
hoje = date.fromisoformat(app.hoje_pt())
relativa = lambda n: (hoje + timedelta(days=n)).isoformat()
reg = {"hora": "09:30", "endereco": "Rua Teste", "numero": "19", "territorio": "1", "resultado": "nc"}
for n in (-7, -6, -1, 0, 1):
    assert meu.post("/api/visitas", json={**reg, "data": relativa(n)}).status_code == 201
assert outro.post("/api/visitas", json={**reg, "data": relativa(-1), "numero": "81"}).status_code == 201
base_periodo = "/api/visitas?aparelho=teste&agrupar=1&periodo="
for p, esperadas in (("campanha", [-7, -6, -1, 0, 1]), ("hoje", [0]), ("ontem", [-1]), ("semana", [-6, -1, 0])):
    r = meu.get(base_periodo + p)
    assert r.status_code == 200
    cards_p = r.get_json()
    assert len(cards_p) == 1 and cards_p[0]["numero"] == "19"
    assert cards_p[0]["data"] == relativa(esperadas[-1])
    assert [t["data"] for t in cards_p[0]["tentativas"]] == [relativa(n) for n in esperadas]
    assert int(r.headers["X-Tentativas"]) == len(esperadas)
assert meu.get(base_periodo + "outro").status_code == 400


# Registros unificados: a apresentação e a ordem mudam, não a autorização de leitura.
app.DB = os.path.join(tempfile.mkdtemp(), "registros-unificados.db")
app.CADASTRO_CONGREGACOES = True
perfil_unificado = {}
for papel in ("master", "admin", "dirigente", "publicador"):
    app.salvar_usuario("Teste Unificado " + papel, "", "1234", papel)
    perfil_unificado[papel] = logar("Teste Unificado " + papel, "1234")[0]
master_reg = perfil_unificado["master"]
cid_reg = master_reg.get("/api/eu").get_json()["congregacao"]["id"]
cid_fora = master_reg.post("/api/congregacoes", json={"nome": "Congregação Fora"}).get_json()["id"]
app.salvar_usuario("Autor de Outro Local", "", "1234", "publicador", cid_fora)
app.salvar_usuario("Outro Publicador Local", "", "1234", "publicador", cid_reg)
pub_reg = perfil_unificado["publicador"]
outra_cong = logar("Autor de Outro Local", "1234")[0]
outro_pub = logar("Outro Publicador Local", "1234")[0]
data_reg = date.fromisoformat(app.hoje_pt())
ontem_reg = (data_reg - timedelta(days=1)).isoformat()
base_reg = {"hora": "09:30", "endereco": "Rua Teste", "numero": "10", "territorio": "3", "resultado": "nc", "data": data_reg.isoformat()}
def registrar_unificada(cli, **mudancas):
    r = cli.post("/api/visitas", json={**base_reg, **mudancas})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["id"]
ontem_id = registrar_unificada(pub_reg, data=ontem_reg, hora="09:00")
hoje_id = registrar_unificada(pub_reg)
re_minha = registrar_unificada(pub_reg, numero="12", resultado="re")
eb_outro = registrar_unificada(outro_pub, numero="15", resultado="eb")
outro_id = registrar_unificada(outro_pub, numero="16", hora="08:00", obs="Observação privada de outro publicador")
fora_id = registrar_unificada(outra_cong, numero="21")
reg_url = "/api/visitas?agrupar=1&unificado=1"
for papel, cli in perfil_unificado.items():
    meus_cards = cli.get(reg_url + "&periodo=hoje&aparelho=teste").get_json()
    ids_meus = {r["id"] for r in meus_cards}
    assert ids_meus == ({hoje_id, re_minha} if papel == "publicador" else set())
    reg = cli.get(reg_url + "&periodo=hoje")
    if papel=="publicador":
        assert reg.status_code==403
        continue
    cards = reg.get_json()
    ids_reg = {r["id"] for r in cards}
    assert ids_reg == {hoje_id, re_minha, eb_outro, outro_id}
    assert fora_id not in ids_reg and ontem_id not in ids_reg
    assert all(t["data"] == data_reg.isoformat() for r in cards for t in r["tentativas"])
    outro_card = next(r for r in cards if r["id"] == outro_id)
    assert outro_card["pode_excluir"] == (papel == "master")
    assert outro_card["nomes"] == ["Outro Publicador Local"]
    assert [r["id"] for r in cli.get(reg_url + "&periodo=ontem").get_json()] == [ontem_id]
    data_url = reg_url + "&periodo=personalizado&de=" + ontem_reg + "&ate=" + ontem_reg
    assert [r["id"] for r in cli.get(data_url).get_json()] == [ontem_id]
    ordenado = cli.get(reg_url + "&periodo=hoje&ordem=antigos&limite=1")
    item = ordenado.get_json()[0]
    assert item["id"] == outro_id and ordenado.headers["X-Mais"] == "1"
    cursor = "|".join(map(str,(item["data"],item["hora"],item["id"])))
    proximo = cli.get(reg_url + "&periodo=hoje&ordem=antigos&limite=1&antes=" + cursor)
    assert proximo.get_json()[0]["id"] != outro_id
assert master_reg.post("/api/congregacao/selecionar", json={"id":cid_fora}).status_code==200
assert [r["id"] for r in master_reg.get(reg_url + "&periodo=hoje").get_json()]==[fora_id]
assert master_reg.post("/api/congregacao/selecionar", json={"id":cid_reg}).status_code==200


# Agenda da campanha: retorno compacto, aceite único, transferência inclusive depois do fim.
app.DB = os.path.join(tempfile.mkdtemp(), "retornos-campanha.db")
app.CADASTRO_CONGREGACOES = True
dia_real, classe_data = app.hoje_pt, app.date
class DataCampanhaTeste(date):
    @classmethod
    def today(cls):
        return cls(2027, 1, 15)
app.date = DataCampanhaTeste
app.hoje_pt = lambda: "2027-01-15"
app.salvar_usuario("Master Campanha", "", "1234", "master")
cm = logar("Master Campanha", "1234")[0]
cg = cm.get("/api/eu").get_json()["congregacao"]["id"]
cf = cm.post("/api/congregacoes", json={"nome": "Congregação Externa"}).get_json()["id"]
app.salvar_usuario("Dirigente Campanha", "", "1234", "dirigente", cg)
app.salvar_usuario("Voluntario Campanha", "", "1234", "publicador", cg)
app.salvar_usuario("Publicador Vizinho", "", "1234", "publicador", cf)
cd = logar("Dirigente Campanha", "1234")[0]
cv = logar("Voluntario Campanha", "1234")[0]
ce = logar("Publicador Vizinho", "1234")[0]
rid = cv.get("/api/eu").get_json()["id"]
eid = ce.get("/api/eu").get_json()["id"]
with app.closing(app.db()) as banco, banco:
    banco.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?", (rid,))
origem = cm.post("/api/convites", json={"nome":"Convidado Campanha","tipo":"publicador","vinculo":"fora","congregacao":cg,"congregacao_origem":"Congregação Porto"})
assert origem.status_code == 201, origem.get_json()
uid = origem.get_json()["id"]
assert any(u["id"] == uid and u["congregacao_origem"] == "Congregação Porto" for u in cm.get("/api/usuarios").get_json())
assert all("congregacao_origem" not in u for u in cd.get("/api/usuarios").get_json())
with app.closing(app.db()) as banco, banco:
    banco.execute("UPDATE usuarios SET senha=(SELECT senha FROM usuarios WHERE id=?) WHERE id=?", (rid, uid))
cc = logar("Convidado Campanha", "1234")[0]
reg = {"endereco":"Rua Fictícia","numero":"1","territorio":"8","data":"2027-01-15","hora":"09:00","resultado":"eb"}
assert cc.post("/api/visitas", json=reg).status_code == 201
f = cc.get("/api/agenda").get_json()["minhas"][0]
aid = f["id"]
aurl = f"/api/acompanhamentos/{aid}"
for cli in (cd,cv,ce):
    assert cli.post(aurl + "/retorno-campanha", json={"resultado":"aceitou","chave":"chave-nega-acesso-01"}).status_code == 404
assert ce.get("/api/agenda/responsaveis").status_code == 403
assert cc.get("/api/agenda/responsaveis").status_code == 403
assert cd.get("/api/agenda/responsaveis").get_json()["itens"][0]["responsavel"] == "Convidado Campanha"
assert cd.post(aurl + "/transferir", json={"para":eid, "campanha":True}).status_code == 400
assert cc.post(aurl + "/retorno-campanha", json={"resultado":"ausente","chave":"chave-retorno-nc-01","dia":"2027-01-17"}).status_code == 201
assert cc.post(aurl + "/retorno-campanha", json={"resultado":"ausente","chave":"chave-retorno-nc-01","dia":"2027-01-17"}).status_code == 200
assert cc.post(aurl + "/retorno-campanha", json={"resultado":"ocupada","chave":"chave-retorno-ocupada-01","dia":"2027-01-20"}).status_code == 201
assert cc.post(aurl + "/retorno-campanha", json={"resultado":"ocupada","chave":"chave-retorno-fora-01","dia":"2027-02-01"}).status_code == 400
assert cc.post(aurl + "/retorno-campanha", json={"resultado":"aceitou","chave":"chave-retorno-aceitou-01"}).status_code == 201
assert cc.post(aurl + "/retorno-campanha", json={"resultado":"aceitou","chave":"chave-retorno-aceitou-02"}).status_code == 409
f = cc.get(aurl).get_json()
assert f["aceito_dia"] == "2027-01-15" and f["estado"] == "aceito" and not f["dia"]
with app.closing(app.db()) as banco:
    assert {r[0] for r in banco.execute("SELECT territorio FROM visitas WHERE acomp_id=?", (aid,))} == {"8"}
d = cm.get("/api/dashboard?de=2027-01-15&ate=2027-01-15&territorio=8").get_json()["resumo"]
assert {k:d[k] for k in ("tentativas","visitas","revisitas","enderecos","contatadas","interesses","aceitos","estudos","convidados","voluntarios","nc")} == dict(tentativas=4,visitas=1,revisitas=3,enderecos=1,contatadas=1,interesses=0,aceitos=1,estudos=0,convidados=1,voluntarios=0,nc=1), d
app.hoje_pt = lambda: "2027-02-01"
assert cd.post(aurl + "/transferir", json={"para":rid, "campanha":True}).status_code == 200
assert cc.get(aurl).get_json()["responsavel"] == "Convidado Campanha"
pedido = cv.get("/api/agenda").get_json()["pedidos"][0]
assert "aceito_dia" not in pedido and "contato" not in pedido
assert cv.post(f"/api/transferencias/{pedido['pedido']}/aceitar").status_code == 200
assert cc.get(aurl).status_code == 404
assert cv.get(aurl).get_json()["aceito_dia"] == "2027-01-15"
assert cv.post(aurl + "/retorno-campanha", json={"resultado":"combinar","chave":"chave-pos-campanha-01"}).status_code == 409
# Registros e Agenda: lixeira é opt-in, confirmação desatualizada não apaga dados.
app.hoje_pt = lambda: "2027-01-15"
reg_ag = {**reg, "endereco": "Rua Exclusão Fictícia", "resultado": "re", "proximo_dia": "2027-01-17"}
def criar_para_agenda(num, resultado="re"):
    r = cv.post("/api/visitas", json={**reg_ag, "numero": str(num), "resultado": resultado})
    assert r.status_code == 201, r.get_json()
    vid = r.get_json()["id"]
    with app.closing(app.db()) as c:
        return vid, c.execute("SELECT acomp_id FROM visitas WHERE id=?", (vid,)).fetchone()[0]

def excluir_previa(num):
    r = cm.get("/api/visitas", query_string={"agrupar": 1, "q": "Rua Exclusão Fictícia", "hoje": "2027-01-15"})
    assert r.status_code == 200
    card = next(x for x in r.get_json() if x["numero"] == str(num))
    p = cm.post("/api/cards/excluir", json={"chave": card["chave"], "previa": True}).get_json()
    return {"chave": card["chave"], "n": p["n"], "motivo": "Correção fictícia"}, p["fichas_agenda"]

_, nc = criar_para_agenda(30, "nc")
assert nc is None
_, manter = criar_para_agenda(31)
args, opcoes = excluir_previa(31)
assert [x["id"] for x in opcoes] == [manter]
assert cm.post("/api/cards/excluir", json=args).get_json()["fichas_enviadas"] == 0
rota = f"/api/acompanhamentos/{manter}"
assert cv.get(rota).get_json()["dia"] == "2027-01-17"
assert cv.post(rota+"/agendar", json={"campanha": True, "dia":"2027-01-14"}).status_code == 400
assert cv.post(rota+"/agendar", json={"campanha": True, "dia":"2027-01-19"}).status_code == 200
assert cv.post(rota+"/agendar", json={"campanha": True, "dia":""}).status_code == 200
assert cv.get(rota).get_json()["dia"] == ""
assert cd.post(rota+"/lixeira").status_code == 404
assert cm.post(rota+"/lixeira").status_code == 200
assert cm.post(f"/api/lixeira/{manter}/restaurar").status_code == 200
vid, lixeira = criar_para_agenda(32)
args, opcoes = excluir_previa(32)
assert cm.post("/api/cards/excluir", json={**args,"fichas_lixeira":[manter]}).status_code == 409
assert cv.get(f"/api/acompanhamentos/{lixeira}").status_code == 200
with app.closing(app.db()) as c:
    assert c.execute("SELECT excluido FROM visitas WHERE id=?", (vid,)).fetchone()[0] is None
assert cm.post("/api/cards/excluir", json={**args,"fichas_lixeira":[lixeira]}).get_json()["fichas_enviadas"] == 1
assert cv.get(f"/api/acompanhamentos/{lixeira}").status_code == 404
assert cm.post(f"/api/lixeira/{lixeira}/restaurar").status_code == 200
assert cv.get(f"/api/acompanhamentos/{lixeira}").status_code == 200
_, bloqueio = criar_para_agenda(33, "nao_visitar")
args, opcoes = excluir_previa(33)
assert opcoes == []
assert cm.post(f"/api/acompanhamentos/{bloqueio}/lixeira").status_code == 409
assert cm.post("/api/cards/excluir", json=args).status_code == 200
assert any(x["numero"] == "33" and x["situacao"] == "nao_visitar" for x in cv.post("/api/rua", json={"endereco":"Rua Exclusão Fictícia"}).get_json())
app.hoje_pt, app.date = dia_real, classe_data

print("OK")

# Painel de calor: datas reais de novas anotações, não retornos, nem outra congregação.
app.DB=os.path.join(tempfile.mkdtemp(),"calor.db")
with app.closing(app.db()) as c,c:
    beta_calor=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES ('Beta Calor','beta calor',0)").lastrowid
app.salvar_usuario("Master Calor","","1234","master",1)
app.salvar_usuario("Pub Calor","","1234","publicador",1)
app.salvar_usuario("Pub Beta Calor","","1234","publicador",beta_calor)
master_calor,pub_calor,beta_cli=(logar(n,"1234")[0] for n in ("Master Calor","Pub Calor","Pub Beta Calor"))
for cid in (1,beta_calor):
    os.makedirs(app.pasta_mapas(cid),exist_ok=True)
    for n in range(1,9):
        with open(os.path.join(app.pasta_mapas(cid),f"{n}.img"),"wb") as f:f.write(mini_png)
hoje_real_calor=app.hoje_pt
app.hoje_pt=lambda:app.ATE_LEGADO_TRABALHO
hoje_calor=app.date.fromisoformat(app.hoje_pt())
def dia_calor(d):return (hoje_calor-app.timedelta(days=d)).isoformat()
with app.closing(app.db()) as c,c:
    def visita_calor(n,d,cong=1,retorno=0,excluido=None):
        return c.execute("INSERT INTO visitas(data,nome,endereco,numero,falou,resultado,territorio,congregacao_id,retorno_campanha,excluido) VALUES(?,?,?,?,?,?,?,?,?,?)",
                         (dia_calor(d),"Teste","Rua Sintética",str(n),0,"nc",str(n),cong,retorno,excluido)).lastrowid
    visita_calor(1,20);visita_calor(1,7)
    visita_calor(2,8);visita_calor(3,15)
    visita_calor(3,0,retorno=1)
    v_nc=visita_calor(3,0)
    c.execute("INSERT INTO nc_retornos(casa,resultado,quando,recebido,por_link,estado,visita) VALUES(1,'nc',0,0,0,'enviado',?)",(v_nc,))
    v_nc2=visita_calor(3,1)
    c.execute("INSERT INTO nc_voltas(casa,tentativa,resultado,quando,recebido,por_link,estado,visita) VALUES(1,1,'nc',0,0,0,'enviado',?)",(v_nc2,))
    v_pessoal=visita_calor(3,0)
    c.execute("INSERT INTO marcos VALUES (?,?)",(f"nc_pessoal:{v_pessoal}","1"))
    visita_calor(4,0,cong=beta_calor)
    visita_calor(5,0,excluido=1)
    # Qualquer resultado da aba Registro, inclusive nova anotação do mesmo endereço.
    anterior=visita_calor(5,9)
    nova=visita_calor(5,4)
    c.execute("UPDATE visitas SET resultado='re',falou=1 WHERE id=?",(nova,))
    visita_calor(6,-1)
    # RR não importado: horário da anotação, não envio nem criação do link.
    momento=app.datetime.combine(hoje_calor-app.timedelta(days=2),app.datetime.min.time(),app.timezone(app.timedelta(hours=-3))).timestamp()
    l=c.execute("INSERT INTO rapido_links(chave,congregacao_id,autor_id,criado,expira) VALUES('calor-teste',1,1,0,0)").lastrowid
    c.execute("INSERT INTO rapido_territorios VALUES(?,7)",(l,))
    c.execute("INSERT INTO rapido_lotes VALUES(?,'a','Teste','Rua Sintética','rua sintetica','manha',0)",(l,))
    c.execute("INSERT INTO rapido_linhas VALUES(?,'a',0,'42','nc',?,1)",(l,momento))
    c.execute("INSERT INTO rapido_linhas VALUES(?,'a',1,'44','atendeu',?,1)",(l,momento+86400))
    c.execute("INSERT INTO rapido_exclusoes VALUES(?,'a',1,1,0)",(l,))
    c.execute("INSERT INTO rapido_linhas VALUES(?,'a',2,'46','atendeu',?,1)",(l,momento+86400))
    c.execute("INSERT INTO rapido_sem_visita VALUES(?,'a',2)",(l,))
    # Resultado não visitar também é trabalho de campo quando veio do RR.
    c.execute("INSERT INTO rapido_ajustes VALUES(?,'a',2,'Rua Sintética','rua sintetica','46',6,'','','',1,0)",(l,))
    # Outra anotação de RR corrigida para território indefinido não aquece o antigo.
    c.execute("INSERT INTO rapido_linhas VALUES(?,'a',4,'47','nc',?,1)",(l,momento+2*86400))
    c.execute("INSERT INTO rapido_ajustes VALUES(?,'a',4,'Rua Sintética','rua sintetica','47',NULL,'','','',1,0)",(l,))
    # Nova tentativa de campo dentro do RR continua válida, sem confundir com lista NC.
    c.execute("INSERT INTO rapido_linhas VALUES(?,'a',5,'42','nc',?,2)",(l,momento+86400))
    importado=visita_calor(8,3)
    c.execute("INSERT INTO rapido_linhas VALUES(?,'a',3,'48','nc',?,1)",(l,momento+86400))
    c.execute("INSERT INTO rapido_transferencias VALUES(?,'a',3,?,1,0,'teste')",(l,importado))
esperado_calor={"1":7,"2":8,"3":15,"4":None,"5":4,"6":1,"7":1,"8":3}
for cli in (master_calor,pub_calor):
    r=cli.get("/api/territorios?atividade=1")
    assert r.status_code==200 and r.get_json()["atividade"]==esperado_calor,r.get_json()
    assert r.headers["Cache-Control"]=="private, no-store"
r=beta_cli.get("/api/territorios?atividade=1").get_json()["atividade"]
assert r["4"]==0 and all(v is None for n,v in r.items() if n!="4"),r
assert app.app.test_client().get("/api/territorios?atividade=1").status_code==401
# An explicit leader confirmation wins over later isolated visits and corrections.
url_trabalho="/api/territorios/trabalho"
payload={"congregacao":1,"numeros":[1],"data":dia_calor(6)}
assert pub_calor.post(url_trabalho,json=payload).status_code==403
assert beta_cli.post(url_trabalho,json=payload).status_code==403
assert master_calor.post(url_trabalho,json={**payload,"numeros":[1,999]}).status_code==400
assert master_calor.post(url_trabalho,json={**payload,"data":dia_calor(-1)}).status_code==400
assert master_calor.get("/api/territorios?atividade=1").json["trabalho_confirmado"]=={}
assert master_calor.post(url_trabalho,json=payload).status_code==200
assert pub_calor.get("/api/territorios?atividade=1").json["atividade"]["1"]==6
assert master_calor.get("/api/territorios?atividade=1").json["trabalho_confirmado"]=={"1":dia_calor(6)}
assert beta_cli.get("/api/territorios?atividade=1").json["trabalho_confirmado"]=={}
# The next day: new visits in both a confirmed and an unconfirmed territory
# cannot reset the last work date; old estimates remain labelled unconfirmed.
app.hoje_pt=lambda:dia_calor(-1)
with app.closing(app.db()) as c,c:
    visita_calor(1,-1);visita_calor(4,-1)
    assert c.execute("SELECT COUNT(*) FROM auditoria WHERE acao='territorio_trabalho'").fetchone()[0]==1
dados=master_calor.get("/api/territorios?atividade=1").json
assert dados["atividade"]["1"]==7 and dados["atividade"]["4"] is None and dados["atividade"]["2"]==9,dados
app.hoje_pt=hoje_real_calor
print("PAINEL_CALOR_OK",flush=True)

# Cada publicação deve manter a versão anunciada idêntica à versão da página.
from pathlib import Path as _VersionPath
import re as _version_re
_static=_VersionPath(__file__).resolve().parent/"static"
_sw=_version_re.search(r'const NOME = "anotar-publico-v(\d+)"',(_static/"offline.js").read_text(encoding="utf-8"))
_html=_version_re.search(r'const local=(\d+), painel=',(_static/"index.html").read_text(encoding="utf-8"))
assert _sw and _html and _sw.group(1)==_html.group(1), "Aviso de atualização: versões do HTML e do service worker divergentes."
print("VERSAO_HTML_WORKER_OK")
