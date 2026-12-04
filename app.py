import mimetypes
import os
import re
import sqlite3
import time
import unicodedata
from collections import Counter
from contextlib import closing
from datetime import date, timedelta

from flask import Flask, jsonify, request

mimetypes.add_type("application/manifest+json", ".webmanifest")
app = Flask(__name__, static_folder="static", static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 20_000  # um registro real tem poucos KB; pedido maior é recusado (413)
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
    congregacao TEXT,
    aparelho TEXT,
    criado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)"""


def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute(SCHEMA)
    cols = {r[1] for r in c.execute("PRAGMA table_info(visitas)")}
    for col, tipo in (("chave", "TEXT"), ("visita", "INTEGER"), ("congregacao", "TEXT"), ("aparelho", "TEXT")):  # bancos criados antes dessas colunas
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


def rua_limpa(txt):
    """Como titulo_limpo, e a palavra Avenida (de qualquer jeito) vira Av."""
    return titulo_limpo(re.sub(r"\bavenida\b", "Av.", txt, flags=re.I))


def validar(j):
    """Confere o corpo do pedido. Devolve (valores prontos para o banco, None) ou (None, mensagem de erro)."""
    campos = {k: str(j.get(k, "")).strip() for k in ("data", "endereco", "numero", "obs")}
    nomes = j.get("nomes")
    nomes = [re.sub(r"\s+", " ", str(n)).strip() for n in nomes[:10]] if isinstance(nomes, list) else []
    nomes = [n for n in nomes if n]
    congregacao = re.sub(r"\s+", " ", str(j.get("congregacao") or "")).strip()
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
    visita = j.get("visita")  # 1ª, 2ª ou 3ª visita do dia
    if type(visita) is not int or visita not in (1, 2, 3):
        return None, "Visita do dia inválida."
    if not congregacao:
        return None, "Informe a congregação da saída de campo."
    if len(campos["endereco"]) > 160 or len(campos["obs"]) > 1000 or any(len(n) > 80 for n in nomes) or len(congregacao) > 60:
        return None, "Algum campo está longo demais."
    return (
        campos["data"],
        "\n".join(titulo_limpo(n) for n in nomes),
        rua_limpa(campos["endereco"]),
        campos["numero"],
        int(j["falou"]),
        campos["obs"],
        visita,
        titulo_limpo(congregacao) if congregacao else "",
    ), None


def _chave_cong(txt):
    """Congregação sem acento nem maiúscula: 'sarandí' e 'Sarandi' são a mesma."""
    return "".join(ch for ch in unicodedata.normalize("NFD", txt.casefold()) if unicodedata.category(ch) != "Mn")


def _congregacoes(c):
    """Congregações já usadas, sem repetir; vale a grafia mais usada de cada uma. {chave: grafia}"""
    grafias = {}
    for (g,) in c.execute("SELECT congregacao FROM visitas WHERE congregacao <> ''"):
        grafias.setdefault(_chave_cong(g), Counter())[g] += 1
    return {k: v.most_common(1)[0][0] for k, v in grafias.items()}


def com_grafia_existente(c, valores):
    """Quem digita 'sarandi' onde já existe 'Sarandí' fica com a que já está na lista."""
    return (*valores[:-1], _congregacoes(c).get(_chave_cong(valores[-1]), valores[-1]))


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.get("/api/visitas")
def listar():
    with closing(db()) as c:
        meu = request.args.get("aparelho", "")[:64]  # código anônimo do aparelho: só os registros enviados por ele
        if meu:  # dias do mais novo para o mais antigo; dentro do dia, do primeiro ao último feito
            rows = c.execute(
                "SELECT id, data, nome, endereco, numero, falou, obs, visita, congregacao FROM visitas WHERE aparelho=? ORDER BY data DESC, id ASC",
                (meu,),
            ).fetchall()
        else:  # lista geral em páginas: ?limite=N (padrão 50, máx. 1000) devolve os N mais recentes
            limite = min(max(request.args.get("limite", 50, type=int), 1), 1000)
            rows = c.execute(
                "SELECT id, data, nome, endereco, numero, falou, obs, visita, congregacao FROM visitas ORDER BY data DESC, id DESC LIMIT ?", (limite,)
            ).fetchall()
        total, atendidos = c.execute("SELECT COUNT(*), COALESCE(SUM(falou), 0) FROM visitas" + (" WHERE aparelho=?" if meu else ""), (meu,) if meu else ()).fetchone()
    resp = jsonify(
        [
            {
                "id": r["id"],
                "data": r["data"],
                "nomes": [titulo_limpo(n) for n in r["nome"].split("\n")],  # também arruma registros antigos
                "endereco": rua_limpa(r["endereco"]),  # também arruma registros antigos
                "numero": r["numero"],
                "falou": bool(r["falou"]),
                "obs": r["obs"],
                "visita": r["visita"],
                "congregacao": titulo_limpo(r["congregacao"] or ""),
            }
            for r in rows
        ]
    )
    resp.headers["X-Total"], resp.headers["X-Atendidos"] = str(total), str(atendidos)  # totais reais, mesmo com a lista cortada
    return resp


@app.get("/api/ruas")
def ruas():
    """Ruas já registradas, as mais usadas primeiro: alimentam a sugestão enquanto a pessoa digita."""
    with closing(db()) as c:
        conta = Counter(rua_limpa(r[0]) for r in c.execute("SELECT endereco FROM visitas"))
    return jsonify([r for r, _ in sorted(conta.items(), key=lambda x: (-x[1], x[0]))][:300])


@app.get("/api/congregacoes")
def congregacoes():
    """Congregações já digitadas por qualquer pessoa, em ordem alfabética, sem repetir: alimentam a lista ao lado do nome."""
    with closing(db()) as c:
        return jsonify(sorted(_congregacoes(c).values(), key=_chave_cong))


ENVIOS = {}  # ip -> horários dos últimos envios


def muitos_envios(ip, max_por_min=30):
    """shortcut: memória do processo (zera ao reiniciar; atrás de proxy todos têm o mesmo IP), serve para 1 worker; usar Redis/nginx limit_req se crescer."""
    agora = time.time()
    ENVIOS[ip] = recentes = [t for t in ENVIOS.get(ip, []) if agora - t < 60]
    recentes.append(agora)
    return len(recentes) > max_por_min


@app.post("/api/visitas")
def criar():
    if muitos_envios(request.remote_addr):
        return jsonify(erro="Muitos envios seguidos. Aguarde um minuto."), 429
    j = request.get_json(silent=True) or {}
    valores, erro = validar(j)
    if erro:
        return jsonify(erro=erro), 400
    chave = str(j.get("chave") or "")[:64] or None
    try:
        with closing(db()) as c, c:
            novo = c.execute(
                "INSERT INTO visitas (data, nome, endereco, numero, falou, obs, visita, congregacao, aparelho, chave) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (*com_grafia_existente(c, valores), str(j.get("aparelho") or "")[:64], chave),
            ).lastrowid
    except sqlite3.IntegrityError:  # o mesmo envio chegou duas vezes: já está salvo
        with closing(db()) as c:
            return jsonify(ok=True, id=c.execute("SELECT id FROM visitas WHERE chave=?", (chave,)).fetchone()["id"]), 200
    return jsonify(ok=True, id=novo), 201


if __name__ == "__main__":
    # 0.0.0.0 deixa o celular na mesma rede Wi-Fi abrir o site pelo IP do PC
    app.run(host="0.0.0.0", port=5000)
