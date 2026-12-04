import mimetypes
import os
import re
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import date, timedelta

from flask import Flask, jsonify, request

mimetypes.add_type("application/manifest+json", ".webmanifest")
app = Flask(__name__, static_folder="static", static_url_path="")
DB = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "dados.db"))

# "nome" guarda de 1 a 3 nomes separados por quebra de linha (não precisa mudar o banco)
SCHEMA = """CREATE TABLE IF NOT EXISTS visitas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    data TEXT NOT NULL,
    nome TEXT NOT NULL,
    endereco TEXT NOT NULL,
    numero TEXT NOT NULL,
    falou INTEGER NOT NULL,
    obs TEXT NOT NULL DEFAULT '',
    chave TEXT,
    visita INTEGER,
    criado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)"""


def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute(SCHEMA)
    cols = {r[1] for r in c.execute("PRAGMA table_info(visitas)")}
    for col, tipo in (("chave", "TEXT"), ("visita", "INTEGER")):  # bancos criados antes dessas colunas
        if col not in cols:
            c.execute(f"ALTER TABLE visitas ADD COLUMN {col} {tipo}")
    # chave = código do envio: reenviar o mesmo registro (resposta perdida) não duplica
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_visitas_chave ON visitas(chave)")
    return c


MINUSCULAS = {"de", "da", "do", "das", "dos", "e"}
SIGLAS = {"br", "rs", "rsc", "rst", "ers", "vrs"}  # rodovias e siglas ficam em maiúsculas
ROMANO = re.compile(r"(?:X{0,3})(?:IX|IV|V?I{0,3})", re.I)  # I a XXXIX: João XXIII, Pio XII


def _palavra(p, primeira):
    if not primeira and p.lower() in MINUSCULAS:
        return p.lower()
    if len(p) > 1 and ROMANO.fullmatch(p):
        return p.upper()
    # cada parte depois de hífen ou apóstrofo também leva maiúscula: José-Maria, D'Ávila
    partes = re.split(r"(['’-])", p)
    return "".join(x.upper() if x.lower() in SIGLAS else x[:1].upper() + x[1:].lower() for x in partes)


def titulo_limpo(txt):
    """Espaços arrumados e inicial maiúscula em cada palavra, exceto de/da/do/das/dos/e (a não ser que seja a primeira)."""
    palavras = re.sub(r"\s+", " ", txt).strip().split(" ")
    return " ".join(_palavra(p, i == 0) for i, p in enumerate(palavras))


def validar(j):
    """Confere o corpo do pedido. Devolve (valores prontos para o banco, None) ou (None, mensagem de erro)."""
    campos = {k: str(j.get(k, "")).strip() for k in ("data", "endereco", "numero", "obs")}
    nomes = j.get("nomes")
    nomes = [re.sub(r"\s+", " ", str(n)).strip() for n in nomes] if isinstance(nomes, list) else []
    nomes = [n for n in nomes if n]
    try:
        dia = date.fromisoformat(campos["data"])
    except ValueError:
        return None, "Data inválida."
    if dia > date.today() + timedelta(days=1):  # +1 dia: tolera o fuso horário do servidor
        return None, "A data não pode ser no futuro."
    if not nomes or not campos["endereco"] or not campos["numero"]:
        return None, "Preencha nome, endereço e número."
    if campos["numero"] != "S/N" and not re.fullmatch(r"\d{1,8}", campos["numero"], re.ASCII):
        return None, "Número inválido: use só números ou marque Sem número."
    if len(nomes) > 3:
        return None, "No máximo 3 nomes."
    if not isinstance(j.get("falou"), bool):
        return None, "Marque se conseguiu falar com o morador."
    visita = j.get("visita")  # 1ª, 2ª ou 3ª visita do dia; vazio só em registros antigos
    if visita is not None and (type(visita) is not int or visita not in (1, 2, 3)):
        return None, "Visita do dia inválida."
    if len(campos["endereco"]) > 160 or len(campos["obs"]) > 1000 or any(len(n) > 80 for n in nomes):
        return None, "Algum campo está longo demais."
    return (
        campos["data"],
        "\n".join(titulo_limpo(n) for n in nomes),
        titulo_limpo(campos["endereco"]),
        campos["numero"],
        int(j["falou"]),
        campos["obs"],
        visita,
    ), None


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.get("/api/visitas")
def listar():
    with closing(db()) as c:
        rows = c.execute(
            "SELECT id, data, nome, endereco, numero, falou, obs, visita FROM visitas ORDER BY data DESC, id DESC"
        ).fetchall()
    return jsonify(
        [
            {
                "id": r["id"],
                "data": r["data"],
                "nomes": [titulo_limpo(n) for n in r["nome"].split("\n")],  # também arruma registros antigos
                "endereco": titulo_limpo(r["endereco"]),  # também arruma registros antigos
                "numero": r["numero"],
                "falou": bool(r["falou"]),
                "obs": r["obs"],
                "visita": r["visita"],
            }
            for r in rows
        ]
    )


@app.get("/api/ruas")
def ruas():
    """Ruas já registradas, as mais usadas primeiro: alimentam a sugestão enquanto a pessoa digita."""
    with closing(db()) as c:
        conta = Counter(titulo_limpo(r[0]) for r in c.execute("SELECT endereco FROM visitas"))
    return jsonify([r for r, _ in sorted(conta.items(), key=lambda x: (-x[1], x[0]))][:300])


@app.post("/api/visitas")
def criar():
    j = request.get_json(silent=True) or {}
    valores, erro = validar(j)
    if erro:
        return jsonify(erro=erro), 400
    chave = str(j.get("chave") or "")[:64] or None
    try:
        with closing(db()) as c, c:
            novo = c.execute(
                "INSERT INTO visitas (data, nome, endereco, numero, falou, obs, visita, chave) VALUES (?,?,?,?,?,?,?,?)",
                (*valores, chave),
            ).lastrowid
    except sqlite3.IntegrityError:  # o mesmo envio chegou duas vezes: já está salvo
        with closing(db()) as c:
            return jsonify(ok=True, id=c.execute("SELECT id FROM visitas WHERE chave=?", (chave,)).fetchone()["id"]), 200
    return jsonify(ok=True, id=novo), 201


@app.put("/api/visitas/<int:vid>")
def editar(vid):
    valores, erro = validar(request.get_json(silent=True) or {})
    if erro:
        return jsonify(erro=erro), 400
    with closing(db()) as c, c:
        achou = c.execute(
            "UPDATE visitas SET data=?, nome=?, endereco=?, numero=?, falou=?, obs=?, visita=? WHERE id=?", (*valores, vid)
        ).rowcount
    return (jsonify(ok=True), 200) if achou else (jsonify(erro="Registro não encontrado."), 404)


@app.delete("/api/visitas/<int:vid>")
def apagar(vid):
    with closing(db()) as c, c:
        achou = c.execute("DELETE FROM visitas WHERE id=?", (vid,)).rowcount
    return (jsonify(ok=True), 200) if achou else (jsonify(erro="Registro não encontrado."), 404)


if __name__ == "__main__":
    # 0.0.0.0 deixa o celular na mesma rede Wi-Fi abrir o site pelo IP do PC
    app.run(host="0.0.0.0", port=5000)
