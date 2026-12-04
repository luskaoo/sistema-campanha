import os
import tempfile
from datetime import date, timedelta

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
import app  # noqa: E402

c = app.app.test_client()
limite, app.muitos_envios = app.muitos_envios, lambda ip: False  # os testes enviam muito mais que 30 por minuto
ok = {"data": "2026-12-03", "nomes": ["ana", " bia  DE  souza "], "endereco": "  rUA  dOs   aNDRADAS ", "numero": "10", "falou": True, "visita": 2, "congregacao": "sarandi", "obs": "<b>x</b>"}

assert c.post("/api/visitas", json=ok).status_code == 201
assert c.post("/api/visitas", json={**ok, "data": "x"}).status_code == 400
assert c.post("/api/visitas", json={**ok, "nomes": [" ", ""]}).status_code == 400
assert c.post("/api/visitas", json={**ok, "nomes": ["a", "b", "c", "d"]}).status_code == 400
assert c.post("/api/visitas", json={**ok, "falou": None}).status_code == 400
# data no futuro é recusada; amanhã passa (fuso do servidor)
assert c.post("/api/visitas", json={**ok, "data": "2099-01-01"}).status_code == 400
assert c.post("/api/visitas", json={**ok, "data": (date.today() + timedelta(days=1)).isoformat()}).status_code == 201
# visita do dia: 1, 2 ou 3
for ruim in (None, 0, 4, "2", True, 1.5):
    assert c.post("/api/visitas", json={**ok, "visita": ruim}).status_code == 400, ruim
assert c.post("/api/visitas", json={k: v for k, v in ok.items() if k != "visita"}).status_code == 400
assert c.post("/api/visitas", json={**ok, "visita": 3}).status_code == 201
assert c.get("/api/visitas").get_json()[0]["visita"] in (1, 2, 3)
# saída de campo: lista de congregações sem repetir, mesma grafia para a mesma congregação
for ruim in ("", "  ", None):
    assert c.post("/api/visitas", json={**ok, "congregacao": ruim}).status_code == 400, ruim
assert c.post("/api/visitas", json={k: v for k, v in ok.items() if k != "congregacao"}).status_code == 400
assert c.post("/api/visitas", json={**ok, "congregacao": "sarandi"}).status_code == 201
assert c.post("/api/visitas", json={**ok, "congregacao": " SARANDI "}).status_code == 201
assert c.post("/api/visitas", json={**ok, "congregacao": "vila dos  comerciários"}).status_code == 201
assert c.get("/api/congregacoes").get_json() == ["Sarandi", "Vila dos Comerciários"]
assert c.post("/api/visitas", json={**ok, "congregacao": "x" * 61}).status_code == 400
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
assert primeiro["nomes"] == ["Ana", "Bia de Souza"]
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
# meus registros: só os do aparelho, dia mais novo primeiro, e dentro do dia do primeiro ao último feito
for n, d in (("A", "2026-12-02"), ("B", "2026-12-03"), ("C", "2026-12-03")):
    assert c.post("/api/visitas", json={**ok, "nomes": [n], "data": d, "aparelho": "meu-1"}).status_code == 201
assert c.post("/api/visitas", json={**ok, "nomes": ["Z"], "aparelho": "outro"}).status_code == 201
meus = c.get("/api/visitas?aparelho=meu-1").get_json()
assert [(x["nomes"][0], x["data"]) for x in meus] == [("B", "2026-12-03"), ("C", "2026-12-03"), ("A", "2026-12-02")]
assert "aparelho" not in meus[0] and c.get("/api/visitas?aparelho=nunca").get_json() == []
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
