"""Only invitation metadata is stored; training annotations never leave the browser."""
from contextlib import closing
import re
import secrets
import time

from flask import jsonify

DDL = (
    """CREATE TABLE IF NOT EXISTS treino_links (
        chave TEXT PRIMARY KEY, tipo TEXT NOT NULL CHECK (tipo IN ('rapido','nc')),
        criada INTEGER NOT NULL, expira INTEGER NOT NULL, encerrada INTEGER)""",
)

NOME = "Publicador de Treinamento"
CONG = "Congregação de Treinamento"


def registrar(app, db, exige, corpo, localizar, sugerir):
    def resp(d, status=200):
        r = jsonify(d)
        r.status_code = status
        r.headers["Cache-Control"] = "private, no-store"
        return r

    @app.get("/api/treinamento")
    @exige("master")
    def treino_listar():
        with closing(db()) as c:
            rows = c.execute("""SELECT chave,tipo,expira FROM treino_links
                WHERE encerrada IS NULL AND expira>? ORDER BY criada DESC, rowid DESC""",
                (int(time.time()),)).fetchall()
        return resp({"links": [dict(r) for r in rows]})

    @app.post("/api/treinamento")
    @exige("master")
    def treino_criar():
        j = corpo()
        tipo = j.get("tipo")
        if tipo not in ("rapido", "nc"):
            return resp({"erro": "Escolha o tipo de treinamento."}, 400)
        agora = int(time.time())
        chave, expira = secrets.token_urlsafe(32), agora + 7 * 86400
        with closing(db()) as c, c:
            c.execute("INSERT INTO treino_links VALUES (?,?,?,?,NULL)", (chave, tipo, agora, expira))
        return resp({"chave": chave, "tipo": tipo, "expira": expira}, 201)

    @app.post("/api/treinamento/encerrar")
    @exige("master")
    def treino_encerrar():
        chave = corpo().get("chave")
        if not valida_chave(chave):
            return resp({"erro": "Link inválido."}, 400)
        with closing(db()) as c, c:
            c.execute("UPDATE treino_links SET encerrada=? WHERE chave=? AND encerrada IS NULL",
                      (int(time.time()), chave))
        return resp({"ok": True})

    def valida_chave(k):
        return isinstance(k, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", k)

    @app.post("/api/treinamento/publico/<acao>")
    def treino_publico(acao):
        j = corpo()
        chave, tipo = j.get("chave"), j.get("tipo")
        r = None
        if valida_chave(chave) and tipo in ("rapido", "nc"):
            with closing(db()) as c:
                r = c.execute("""SELECT expira FROM treino_links WHERE chave=? AND tipo=?
                    AND encerrada IS NULL AND expira>?""", (chave, tipo, int(time.time()))).fetchone()
        if not r:
            return resp({"erro": "Este treinamento venceu ou foi encerrado."}, 410)
        if acao == "validar":
            if set(j) != {"chave", "tipo"}:
                return resp({"erro": "O treino não recebe anotações."}, 400)
            v = dict(nome=NOME, congregacao=CONG, territorio="Treino 01", expira=r["expira"])
            if tipo == "nc":
                casas = [dict(id=i+1, rua="Rua de Treinamento " + letra, numero=str(10*(i%5+1)),
                              territorio="Treino 0" + str(i//5+1), unidade="")
                         for i, letra in enumerate("AAAAABBBBBCCCCCDDDDD")]
                v["listas"] = [dict(id=1,nome=NOME,expira=r["expira"],casas=casas)]
            return resp(v)
        if acao == "localizar" and tipo == "rapido":
            resposta = app.make_response(localizar())
            resposta.headers["Cache-Control"] = "private, no-store"
            return resposta
        if acao == "ruas" and tipo == "rapido":
            termo = j.get("termo")
            termo = termo.strip()[:80] if isinstance(termo, str) else ""
            return resp({"ruas": sugerir(termo) if len(termo) >= 3 else []})
        return resp({"erro": "O treino não recebe anotações."}, 404)
