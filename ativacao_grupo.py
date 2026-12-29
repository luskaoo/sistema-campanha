"""Ativação presencial de publicadores. O QR inicia, mas nunca libera uma conta."""
import os
import re
import secrets
import time
from contextlib import closing
from datetime import date

from flask import g, jsonify, request, send_file
from werkzeug.security import generate_password_hash

BASE = "/api/ativacao-grupo"
MODELO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ativacao_grupo.html")
DURACAO = 90 * 60
PEDIDOS_MAX = 250
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)
DIA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
DDL = (
    """CREATE TABLE IF NOT EXISTS ativacao_grupos (
        id INTEGER PRIMARY KEY AUTOINCREMENT, token TEXT UNIQUE NOT NULL,
        congregacao_id INTEGER NOT NULL, criado_por INTEGER NOT NULL,
        inicio TEXT NOT NULL, fim TEXT NOT NULL, expira REAL NOT NULL,
        encerrado INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS ativacao_grupo_elegiveis (
        grupo_id INTEGER NOT NULL, usuario_id INTEGER NOT NULL, PRIMARY KEY(grupo_id, usuario_id))""",
    """CREATE TABLE IF NOT EXISTS ativacao_grupo_pedidos (
        id INTEGER PRIMARY KEY AUTOINCREMENT, grupo_id INTEGER NOT NULL, usuario_id INTEGER,
        segredo TEXT UNIQUE NOT NULL, codigo TEXT NOT NULL,
        estado TEXT NOT NULL DEFAULT 'aguardando', UNIQUE(grupo_id, codigo))""",
    "CREATE INDEX IF NOT EXISTS ix_ag_pedidos_usuario ON ativacao_grupo_pedidos(usuario_id, estado)",
)
ATIVA = """NOT EXISTS (SELECT 1 FROM congregacoes_inativas i WHERE i.congregacao_id=cg.id)"""
ELEGIVEL = """u.tipo='publicador' AND u.senha='' AND u.ativo=1
              AND (u.vinculo IN ('sarandi','publicador') OR (u.vinculo='fora'
              AND u.chegada<>'' AND u.saida<>'' AND u.chegada<=? AND u.saida>=?))"""
GRUPO = """SELECT s.*,cg.nome AS congregacao FROM ativacao_grupos s
           JOIN congregacoes cg ON cg.id=s.congregacao_id
           JOIN usuarios m ON m.id=s.criado_por AND m.tipo='master' AND m.ativo=1"""
FECHADO = "Esse QR foi encerrado ou venceu. Peça ajuda ao Master."
ESPERE = "Teu pedido ainda não foi liberado. Mostra o código ao Master."


def registrar(app, db, exige, corpo, resumo, chave_nome, senha_valida,
              abrir_sessao, auditar, muitos_envios, public_url):
    @app.after_request
    def cabecalhos_ativacao(resp):
        if request.path == "/ativacao" or request.path == BASE or request.path.startswith(BASE + "/"):
            resp.headers["Cache-Control"] = "no-store, private"
            resp.headers["Referrer-Policy"] = "no-referrer"
            resp.headers["X-Frame-Options"] = "DENY"
        return resp

    @app.get("/ativacao")
    def pagina_ativacao():
        return send_file(MODELO, mimetype="text/html", conditional=False, etag=False)

    def falha(msg, status):
        return jsonify(erro=msg), status

    def token_valido(token):
        return isinstance(token, str) and TOKEN.fullmatch(token)

    def periodo(j):
        cid, inicio = j.get("congregacao_id"), j.get("inicio")
        fim = j.get("fim") or inicio
        if type(cid) is not int or not 0 < cid < 2**63:
            raise ValueError
        if not all(isinstance(v, str) and DIA.fullmatch(v) for v in (inicio, fim)):
            raise ValueError
        a, b = date.fromisoformat(inicio), date.fromisoformat(fim)
        if b < a or (b - a).days > 90:
            raise ValueError
        return cid, inicio, fim

    def filtros(j):
        nome, origem, privilegio = (j.get(k, "") for k in ("nome", "origem", "privilegio"))
        if not all(isinstance(v, str) for v in (nome, origem, privilegio)) or len(nome)>80 or len(origem)>100:
            raise ValueError
        if privilegio not in ("", "anciao", "servo", "pioneiro", "publicador"):
            raise ValueError
        vinculo = j.get("vinculo", "fora")
        if vinculo not in ("todos", "sarandi", "publicador", "fora"):
            raise ValueError
        return chave_nome(nome.strip()), chave_nome(origem.strip()), privilegio, vinculo

    def elegiveis(c, cid, inicio, fim, filtros_ag):
        nome, origem, privilegio, vinculo = filtros_ag
        rows = c.execute(
            f"SELECT u.id,u.nome,u.privilegio,u.congregacao_origem,u.vinculo FROM usuarios u WHERE u.congregacao_id=? AND {ELEGIVEL} ORDER BY u.chave_nome,u.id",
            (cid, fim, inicio),
        )
        return [r for r in rows if (not nome or nome in chave_nome(r["nome"])) and
                (not origem or origem in chave_nome(r["congregacao_origem"] or "")) and
                (not privilegio or privilegio == r["privilegio"]) and
                (vinculo == "todos" or vinculo == r["vinculo"])]

    def publico(c, token):
        if not token_valido(token):
            return None
        return c.execute(
            GRUPO + f" WHERE s.token=? AND s.encerrado=0 AND s.expira>? AND {ATIVA}",
            (resumo(token), time.time()),
        ).fetchone()

    def do_master(c, gid):
        if not 0 < gid < 2**63:
            return None
        return c.execute(GRUPO + " WHERE s.id=? AND s.criado_por=?", (gid, g.eu["id"])).fetchone()

    def conta_pendente(c, s, uid):
        return c.execute(
            f"""SELECT u.id,u.nome,u.tipo FROM usuarios u
                JOIN ativacao_grupo_elegiveis e ON e.usuario_id=u.id
                WHERE e.grupo_id=? AND u.id=? AND u.congregacao_id=? AND {ELEGIVEL}""",
            (s["id"], uid, s["congregacao_id"], s["fim"], s["inicio"]),
        ).fetchone()

    def pedido(c, s, segredo):
        if not token_valido(segredo):
            return None
        return c.execute(
            "SELECT * FROM ativacao_grupo_pedidos WHERE grupo_id=? AND segredo=?",
            (s["id"], resumo(segredo)),
        ).fetchone()

    def dados(s):
        return {k: s[k] for k in ("id", "congregacao", "congregacao_id", "inicio", "fim", "expira")}

    def grupo_ativo(c, s):
        return not s["encerrado"] and s["expira"] > time.time() and c.execute(
            f"SELECT 1 FROM congregacoes cg WHERE cg.id=? AND {ATIVA}", (s["congregacao_id"],)
        ).fetchone() is not None

    @app.post(BASE + "/prever")
    @exige("master")
    def prever_ativacao_grupo():
        try:
            j = corpo()
            cid, inicio, fim = periodo(j)
            filtros_ag = filtros(j)
        except ValueError:
            return falha("Confira a congregação e as datas.", 400)
        with closing(db()) as c:
            if not c.execute(f"SELECT 1 FROM congregacoes cg WHERE cg.id=? AND {ATIVA}", (cid,)).fetchone():
                return falha("Congregação indisponível.", 400)
            contas = elegiveis(c, cid, inicio, fim, filtros_ag)
            return jsonify(total=len(contas), participantes=[{"id":u["id"],"nome":u["nome"]} for u in contas])

    @app.post(BASE)
    @exige("master")
    def criar_ativacao_grupo():
        try:
            j = corpo()
            cid, inicio, fim = periodo(j)
            filtros_ag = filtros(j)
        except ValueError:
            return falha("Confira a congregação e as datas.", 400)
        if muitos_envios(f"ag-criar:{g.eu['id']}", 12):
            return falha("Aguarde um minuto e tente de novo.", 429)
        agora = time.time()
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            cg = c.execute(f"SELECT nome FROM congregacoes cg WHERE cg.id=? AND {ATIVA}", (cid,)).fetchone()
            if not cg:
                return falha("Congregação indisponível.", 400)
            contas = elegiveis(c, cid, inicio, fim, filtros_ag)
            conferidos = j.get("conferidos")
            if conferidos is not None:
                if not isinstance(conferidos,list) or len(conferidos)>10000 or any(type(uid) is not int or uid<1 for uid in conferidos):
                    return falha("Confira os participantes novamente.",400)
                if len(conferidos)!=len(contas) or set(conferidos)!={u["id"] for u in contas}:
                    return falha("A lista mudou. Confira os participantes novamente.",409)
            if not contas:
                return falha("Nenhum publicador pendente nesse período.", 400)
            for tabela in ("ativacao_grupo_pedidos", "ativacao_grupo_elegiveis"):
                c.execute(f"DELETE FROM {tabela} WHERE grupo_id IN (SELECT id FROM ativacao_grupos WHERE expira<?)", (agora - 86400,))
            c.execute("DELETE FROM ativacao_grupos WHERE expira<?", (agora - 86400,))
            token = secrets.token_urlsafe(32)
            expira = agora + DURACAO
            gid = c.execute(
                """INSERT INTO ativacao_grupos (token,congregacao_id,criado_por,inicio,fim,expira)
                   VALUES (?,?,?,?,?,?)""", (resumo(token), cid, g.eu["id"], inicio, fim, expira)
            ).lastrowid
            c.executemany("INSERT INTO ativacao_grupo_elegiveis (grupo_id,usuario_id) VALUES (?,?)",
                          ((gid, u["id"]) for u in contas))
            auditar(c, "ativacao_grupo_criar", f"Grupo {gid} criado para {len(contas)} cadastros pendentes.", cong=cid)
        return jsonify(id=gid, congregacao=cg["nome"], congregacao_id=cid, inicio=inicio, fim=fim,
                       total=len(contas), expira=expira, link=f"{public_url}/ativacao#grupo={token}"), 201

    @app.get(BASE)
    @exige("master")
    def listar_ativacao_grupo():
        cid = g.cong if request.args.get("escopo") == "atual" else None
        with closing(db()) as c:
            grupos = c.execute(
                GRUPO + f" WHERE s.criado_por=? AND s.encerrado=0 AND s.expira>? AND {ATIVA}"
                + (" AND s.congregacao_id=?" if cid is not None else "") + " ORDER BY s.id DESC",
                (g.eu["id"], time.time(), *([cid] if cid is not None else [])),
            ).fetchall()
            return jsonify(grupos=[dados(s) for s in grupos])

    @app.get(BASE + "/<int:gid>")
    @exige("master")
    def ver_ativacao_grupo(gid):
        with closing(db()) as c:
            s = do_master(c, gid)
            if not s:
                return falha("QR não encontrado.", 404)
            if not grupo_ativo(c, s):
                return falha(FECHADO, 410)
            rows = c.execute(
                """SELECT p.id,p.codigo,p.estado,u.nome FROM ativacao_grupo_pedidos p
                   JOIN usuarios u ON u.id=p.usuario_id WHERE p.grupo_id=?
                   AND u.congregacao_id=? ORDER BY p.id""", (gid, s["congregacao_id"]),
            ).fetchall()
            total = c.execute("SELECT COUNT(*) FROM ativacao_grupo_elegiveis WHERE grupo_id=?", (gid,)).fetchone()[0]
            return jsonify(**dados(s), total=total, pedidos=[dict(p) for p in rows])

    @app.post(BASE + "/<int:gid>/liberar")
    @exige("master")
    def liberar_ativacao_grupo(gid):
        ids = corpo().get("pedidos")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 100 or any(type(x) is not int or not 0 < x < 2**63 for x in ids):
            return falha("Selecione os pedidos que conferiste.", 400)
        ids = list(dict.fromkeys(ids))
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            s = do_master(c, gid)
            if not s or not grupo_ativo(c, s):
                return falha(FECHADO, 410)
            uids = set()
            for pid in ids:
                p = c.execute("SELECT usuario_id FROM ativacao_grupo_pedidos WHERE grupo_id=? AND id=? AND estado='aguardando'",
                              (gid, pid)).fetchone()
                if not p or not conta_pendente(c, s, p["usuario_id"]):
                    return falha("Um pedido não está mais disponível. Atualiza a lista.", 409)
                uid = p["usuario_id"]
                ja = c.execute(
                    """SELECT 1 FROM ativacao_grupo_pedidos p JOIN ativacao_grupos s ON s.id=p.grupo_id
                       WHERE p.usuario_id=? AND p.estado='liberado' AND s.encerrado=0 AND s.expira>?""",
                    (uid, time.time()),
                ).fetchone()
                if uid in uids or ja:
                    return falha("Há mais de um pedido para a mesma conta. Confere o código do celular e libera só um.", 409)
                uids.add(uid)
            c.executemany("UPDATE ativacao_grupo_pedidos SET estado='liberado' WHERE grupo_id=? AND id=?",
                          ((gid, pid) for pid in ids))
            auditar(c, "ativacao_grupo_liberar", f"{len(ids)} pedidos liberados no grupo {gid}.", cong=s["congregacao_id"])
        return jsonify(total=len(ids))

    @app.post(BASE + "/<int:gid>/encerrar")
    @exige("master")
    def encerrar_ativacao_grupo(gid):
        if not request.is_json:
            return falha("Confirma o encerramento no Anotar.", 400)
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            s = do_master(c, gid)
            if not s:
                return falha("QR não encontrado.", 404)
            if not s["encerrado"]:
                c.execute("UPDATE ativacao_grupos SET encerrado=1 WHERE id=?", (gid,))
                c.execute("DELETE FROM ativacao_grupo_pedidos WHERE grupo_id=?", (gid,))
                c.execute("DELETE FROM ativacao_grupo_elegiveis WHERE grupo_id=?", (gid,))
                auditar(c, "ativacao_grupo_encerrar", f"Grupo {gid} encerrado.", cong=s["congregacao_id"])
        return jsonify(ok=True)

    @app.post(BASE + "/solicitar")
    def solicitar_ativacao_grupo():
        j = corpo()
        nome, token = j.get("nome"), j.get("token")
        if not token_valido(token):
            return falha(FECHADO, 410)
        if not isinstance(nome, str) or not 2 <= len(nome.strip()) <= 160 or not chave_nome(nome):
            return falha("Digite teu nome completo.", 400)
        if muitos_envios(f"ag-pedido-ip:{request.remote_addr}", 120):
            return falha("Aguarde um pouco e tente de novo.", 429)
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            s = publico(c, token)
            if not s:
                return falha(FECHADO, 410)
            if muitos_envios(f"ag-pedido-grupo:{s['id']}", 100) or c.execute(
                "SELECT COUNT(*) FROM ativacao_grupo_pedidos WHERE grupo_id=?", (s["id"],)
            ).fetchone()[0] >= PEDIDOS_MAX:
                return falha("Limite de pedidos atingido. Peça ajuda ao Master.", 429)
            candidatos = c.execute(
                f"""SELECT u.id FROM usuarios u JOIN ativacao_grupo_elegiveis e ON e.usuario_id=u.id
                    WHERE e.grupo_id=? AND u.congregacao_id=? AND u.chave_nome=? AND {ELEGIVEL} LIMIT 2""",
                (s["id"], s["congregacao_id"], chave_nome(nome), s["fim"], s["inicio"]),
            ).fetchall()
            uid = candidatos[0]["id"] if len(candidatos) == 1 else None
            segredo = secrets.token_urlsafe(32)
            while True:
                codigo = f"{secrets.randbelow(10**6):06d}"
                if not c.execute("SELECT 1 FROM ativacao_grupo_pedidos WHERE grupo_id=? AND codigo=?",
                                 (s["id"], codigo)).fetchone():
                    break
            # A resposta não indica se o nome existe e o nome digitado não é guardado.
            c.execute("INSERT INTO ativacao_grupo_pedidos (grupo_id,usuario_id,segredo,codigo) VALUES (?,?,?,?)",
                      (s["id"], uid, resumo(segredo), codigo))
        return jsonify(pedido=segredo, codigo=codigo), 201

    @app.post(BASE + "/estado")
    def estado_ativacao_grupo():
        j = corpo()
        with closing(db()) as c:
            s = publico(c, j.get("token"))
            if not s:
                return jsonify(estado="encerrado")
            p = pedido(c, s, j.get("pedido"))
            if p and p["estado"] == "liberado" and conta_pendente(c, s, p["usuario_id"]):
                return jsonify(estado="liberado")
            if p and p["estado"] == "concluido":
                return jsonify(estado="encerrado")
            return jsonify(estado="aguardando")

    @app.post(BASE + "/finalizar")
    def finalizar_ativacao_grupo():
        j = corpo()
        senha = j.get("senha")
        if not senha_valida(senha):
            return falha("A senha precisa ter 4 números.", 400)
        if senha != j.get("confirmacao"):
            return falha("As senhas não são iguais.", 400)

        def pode(c):
            s = publico(c, j.get("token"))
            if not s:
                return None, None, None
            p = pedido(c, s, j.get("pedido"))
            u = conta_pendente(c, s, p["usuario_id"]) if p and p["estado"] == "liberado" else None
            return s, p, u

        with closing(db()) as c:
            s, p, u = pode(c)
            if not s:
                return falha(FECHADO, 410)
            if not u:
                return falha(ESPERE, 409)
            sessao = request.cookies.get("sessao", "")
            outro = c.execute(
                "SELECT 1 FROM sessoes WHERE token=? AND expira>? AND usuario_id<>?",
                (resumo(sessao), time.time(), u["id"]),
            ).fetchone() if sessao else None
            if outro:
                return falha("Já há outra conta aberta neste navegador. Usa teu próprio celular ou outro navegador.", 409)
        if muitos_envios(f"ag-finalizar:{p['id']}", 8):
            return falha("Aguarde um minuto e tente de novo.", 429)
        credencial = generate_password_hash(senha)
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            s, p, u = pode(c)
            if not s:
                return falha(FECHADO, 410)
            if not u:
                return falha(ESPERE, 409)
            feito = c.execute(
                "UPDATE usuarios SET senha=?,erros=0,ultimo_erro=0 WHERE id=? AND senha='' AND ativo=1",
                (credencial, u["id"]),
            )
            if feito.rowcount != 1:
                return falha(ESPERE, 409)
            c.execute("UPDATE convites SET usado=1 WHERE usuario_id=? AND usado=0", (u["id"],))
            c.execute("UPDATE ativacao_grupo_pedidos SET estado='concluido' WHERE id=?", (p["id"],))
            auditar(c, "ativacao_grupo_concluir", f"Cadastro ativado pelo grupo {s['id']}.",
                    cong=s["congregacao_id"], autor=(u["id"], u["nome"]))
        resposta = abrir_sessao(u)
        if not isinstance(resposta, tuple):
            resposta.status_code = 201
        return resposta
