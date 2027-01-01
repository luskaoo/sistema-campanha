"""Piloto privado do Mural da campanha: somente Master, no contexto de Sarandi."""
import os
import base64
import binascii
import secrets
import shutil
import time
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from threading import Thread

from flask import g, jsonify, request, send_file
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge
from werkzeug.wsgi import get_input_stream

from mural_midia import ErroMidia, TAM_MAX, aceita_video, compactar

BASE = "/api/mural"
ATE = date(2027, 1, 31)
REACOES = {"coracao", "palmas", "alegria", "maos", "oracao", "joinha"}
REACOES_ANTIGAS = {"estrela", "abraco"}
COTA = 512 * 1024**2
RESTANTE_MINIMO = 256 * 1024**2
PROCESSANDO_MAX = 300
MAX_FOTOS = 5
MAX_LEGENDA = 500
MAX_ENVIO_ALBUM = 20 * 1024**2
LIMITE_MASTER_PADRAO = 50
LIMITE_USUARIO_PADRAO = 12
LIMITE_POSTAGENS_MAX = 10000
DDL = (
    """CREATE TABLE IF NOT EXISTS mural_config (
       id INTEGER PRIMARY KEY CHECK(id=1),
       limite_master INTEGER NOT NULL CHECK(limite_master BETWEEN 0 AND 10000),
       limite_usuario INTEGER NOT NULL CHECK(limite_usuario BETWEEN 0 AND 10000))""",
    """CREATE TABLE IF NOT EXISTS mural_posts (
       id INTEGER PRIMARY KEY AUTOINCREMENT, congregacao_id INTEGER NOT NULL,
       usuario_id INTEGER NOT NULL, criado REAL NOT NULL, tipo TEXT NOT NULL,
       arquivo TEXT NOT NULL UNIQUE, estado TEXT NOT NULL DEFAULT 'processando',
       erro TEXT NOT NULL DEFAULT '', bytes INTEGER NOT NULL DEFAULT 0,
       oculto INTEGER NOT NULL DEFAULT 0, compartilhamentos INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS mural_albuns (
       post_id INTEGER PRIMARY KEY REFERENCES mural_posts(id), fotos INTEGER NOT NULL CHECK(fotos BETWEEN 2 AND 5))""",
    "CREATE INDEX IF NOT EXISTS ix_mural_feed ON mural_posts(congregacao_id, id)",
    """CREATE TABLE IF NOT EXISTS mural_reacoes (
       post_id INTEGER NOT NULL, usuario_id INTEGER NOT NULL, reacao TEXT NOT NULL,
       PRIMARY KEY(post_id,usuario_id))""",
    """CREATE TABLE IF NOT EXISTS mural_visualizacoes (
       post_id INTEGER NOT NULL, usuario_id INTEGER NOT NULL, PRIMARY KEY(post_id,usuario_id))""",
    """CREATE TABLE IF NOT EXISTS mural_comentarios (
       id INTEGER PRIMARY KEY AUTOINCREMENT, post_id INTEGER NOT NULL,
       usuario_id INTEGER NOT NULL, criado REAL NOT NULL, texto TEXT NOT NULL,
       oculto INTEGER NOT NULL DEFAULT 0)""",
    "CREATE INDEX IF NOT EXISTS ix_mural_com_post ON mural_comentarios(post_id,id)",
    """CREATE TABLE IF NOT EXISTS mural_denuncias (
       post_id INTEGER NOT NULL, comentario_id INTEGER NOT NULL DEFAULT 0,
       usuario_id INTEGER NOT NULL, criado REAL NOT NULL, resolvido INTEGER NOT NULL DEFAULT 0,
       PRIMARY KEY(post_id,comentario_id,usuario_id))""",
)
FOTO_MIME = "image/jpeg"
VIDEO_MIME = "video/mp4"


def somente_leitura():
    return datetime.now(timezone(timedelta(hours=-3))).date() > ATE


def id_valido(pid):
    return type(pid) is int and 0 < pid < 2**63


def registrar(app, db, exige, corpo, chave_nome, db_path, auditar, muitos_envios):
    def erro(mensagem, status):
        return jsonify(erro=mensagem), status

    def tem_acesso(c):
        return bool(c.execute("SELECT 1 FROM congregacoes WHERE id=?", (g.cong,)).fetchone())

    def area(criar, cid):
        pasta = Path(db_path()).resolve().parent / "mural-privado" / str(cid)
        if criar:
            pasta.parent.mkdir(mode=0o700, exist_ok=True)
            pasta.mkdir(mode=0o700, exist_ok=True)
        if pasta.is_symlink() or pasta.parent.is_symlink():
            raise OSError("Pasta de mídia inválida")
        return pasta

    def caminhos(pasta, chave, tipo):
        ext = ".webp" if tipo=="figurinha" else ".jpg" if tipo == "foto" else ".mp4"
        return pasta / (chave + ".original"), pasta / (chave + ext), pasta / (chave + (".mini.webp" if tipo=="figurinha" else ".mini.jpg"))

    def apagar(*arquivos):
        for f in arquivos:
            try:
                f.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                app.logger.warning("Não foi possível limpar mídia temporária do mural.")

    def arquivos_do_post(pasta, chave, tipo, quantidade):
        return [caminhos(pasta, chave if i == 1 else f"{chave}-{i}", tipo)
                for i in range(1, quantidade+1)]

    def expire(c):
        # Não mexe em mídia publicada.
        limite = time.time() - PROCESSANDO_MAX
        antigas = c.execute("""SELECT p.id,p.congregacao_id,p.arquivo,p.tipo,COALESCE(a.fotos,1) AS fotos
                   FROM mural_posts p LEFT JOIN mural_albuns a ON a.post_id=p.id
                   WHERE p.estado='processando' AND p.criado<?""", (limite,)).fetchall()
        for p in antigas:
            feitos = c.execute("UPDATE mural_posts SET estado='falhou',erro=? WHERE id=? AND estado='processando'",
                               ("O processamento foi interrompido. Tenta enviar de novo.", p["id"]))
            if feitos.rowcount:
                for trio in arquivos_do_post(area(False, p["congregacao_id"]), p["arquivo"], p["tipo"], p["fotos"]):
                    apagar(*trio)

    def processar(pid, arquivos, tipo):
        estado, msg, total = "falhou", "", 0
        i = 1
        try:
            for i, (caminho, midia, miniatura) in enumerate(arquivos, 1):
                compactar(caminho, tipo, midia, miniatura)
                total += midia.stat().st_size + miniatura.stat().st_size
                apagar(caminho)
            estado = "pronto"
        except ErroMidia as exc:
            msg = ("Foto " + str(i) + ": " if len(arquivos) > 1 else "") + str(exc)
        except Exception:
            app.logger.warning("Falha ao processar mídia do Mural.", exc_info=True)
            msg = "Não consegui processar este arquivo. Tenta outro."
        finally:
            for caminho, _, _ in arquivos:
                apagar(caminho)
        with app.app_context(), closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            atual = c.execute("SELECT estado FROM mural_posts WHERE id=?", (pid,)).fetchone()
            if not atual or atual["estado"] != "processando":
                for _, midia, miniatura in arquivos:
                    apagar(midia, miniatura)
                return
            salvos = c.execute("SELECT COALESCE(SUM(bytes),0) FROM mural_posts WHERE estado='pronto'").fetchone()[0]
            if estado == "pronto" and total + salvos > COTA:
                estado, msg = "falhou", "O limite de espaço do Mural foi atingido."
            if estado != "pronto":
                total = 0
                for _, midia, miniatura in arquivos:
                    apagar(midia, miniatura)
            c.execute("UPDATE mural_posts SET estado=?,erro=?,bytes=? WHERE id=?", (estado,msg,total,pid))

    @app.after_request
    def privado(r):
        if request.path == BASE or request.path.startswith(BASE + "/"):
            r.headers["Cache-Control"] = "no-store, private"
            r.headers["X-Content-Type-Options"] = "nosniff"
            r.headers["Vary"] = "Cookie"
            r.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        return r

    def moderacao():
        return g.eu["tipo"] == "master" and request.args.get("modo") == "moderacao"

    def buscar(c, pid, *, ocultos=False, pronto=True):
        if not id_valido(pid):
            return None
        sql = "SELECT * FROM mural_posts WHERE id=? AND congregacao_id=?"
        if pronto:
            sql += " AND estado='pronto'"
        if not ocultos:
            sql += " AND oculto=0"
        return c.execute(sql, (pid, g.cong)).fetchone()

    def chave_legenda(pid):
        return f"mural_legenda:{g.cong}:{pid}"

    def legenda_valida(texto):
        if not isinstance(texto, str):
            raise ValueError("Informe uma legenda de até 500 caracteres.")
        texto = texto.replace("\r\n", "\n").replace("\r", "\n").strip()
        if len(texto) > MAX_LEGENDA or any(ord(ch) < 32 and ch not in "\n\t" for ch in texto) or any(0xD800 <= ord(ch) <= 0xDFFF for ch in texto):
            raise ValueError("Informe uma legenda de até 500 caracteres, sem caracteres inválidos.")
        return texto

    def legenda_upload():
        bruto = request.headers.get("X-Mural-Legenda", "")
        if not bruto:
            return ""
        if not bruto.isascii() or len(bruto) > 2700:
            raise ValueError("Legenda inválida ou muito longa.")
        try:
            return legenda_valida(base64.b64decode(bruto, validate=True).decode("utf-8"))
        except (binascii.Error, UnicodeError) as exc:
            raise ValueError("Legenda inválida.") from exc

    def ler_legenda(c, pid):
        r = c.execute("SELECT valor FROM marcos WHERE chave=?", (chave_legenda(pid),)).fetchone()
        return r[0] if r else ""

    def salvar_legenda(c, pid, texto):
        # A chave exclusiva de post/congregação preserva o esquema e a mídia existente.
        if texto:
            c.execute("INSERT INTO marcos(chave,valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", (chave_legenda(pid), texto))
        else:
            c.execute("DELETE FROM marcos WHERE chave=?", (chave_legenda(pid),))

    def contagem(c, tabela, pid):
        return c.execute(f"SELECT COUNT(*) FROM {tabela} WHERE post_id=?", (pid,)).fetchone()[0]

    def totais_reacoes(c, ids):
        totais = {pid: {} for pid in ids}
        if not totais:
            return totais
        marcadores = ",".join("?" for _ in totais)
        rows = c.execute(
            f"""SELECT post_id,reacao,COUNT(*) AS quantidade FROM mural_reacoes
                WHERE post_id IN ({marcadores}) GROUP BY post_id,reacao""", tuple(totais)
        )
        for r in rows:
            if r["reacao"] in REACOES or r["reacao"] in REACOES_ANTIGAS:
                totais[r["post_id"]][r["reacao"]] = r["quantidade"]
        return totais

    def limiar_json(c, limite, *, interacao=True):
        if not tem_acesso(c):
            return erro("Selecione uma congregação para abrir o Mural.", 403)
        if interacao and somente_leitura():
            return erro("A campanha terminou. O Mural fica aberto só para consulta.", 409)
        if not request.is_json:
            return erro("Pedido inválido.", 400)
        if muitos_envios(f"mural:{limite}:{g.eu['id']}", limite):
            return erro("Aguarde um pouco e tente de novo.", 429)
        return None

    def limites(c):
        r = c.execute("SELECT limite_master,limite_usuario FROM mural_config WHERE id=1").fetchone()
        return dict(r) if r else {"limite_master":LIMITE_MASTER_PADRAO,"limite_usuario":LIMITE_USUARIO_PADRAO}

    def postagens_24h(c, uid):
        return c.execute("SELECT COUNT(*) FROM mural_posts WHERE usuario_id=? AND criado>?",
                         (uid, time.time()-86400)).fetchone()[0]

    def admin_limites(c):
        return {**limites(c), "usadas_master":postagens_24h(c,g.eu["id"]),
                "espaco_usado":c.execute("SELECT COALESCE(SUM(bytes),0) FROM mural_posts WHERE estado='pronto'").fetchone()[0],
                "espaco_total":COTA}

    @app.get(BASE+"/admin/limites")
    @exige("master")
    def mural_admin_limites():
        with closing(db()) as c:
            return jsonify(admin_limites(c))

    @app.post(BASE+"/admin/limites")
    @exige("master")
    def mural_admin_salvar_limites():
        if not request.is_json:
            return erro("Pedido inválido.",400)
        j=corpo()
        m,u=j.get("limite_master"),j.get("limite_usuario")
        if any(type(v) is not int or not 0<=v<=LIMITE_POSTAGENS_MAX for v in (m,u)):
            return erro("Informa limites inteiros de 0 a 10000.",400)
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            antes=limites(c)
            c.execute("""INSERT INTO mural_config(id,limite_master,limite_usuario) VALUES(1,?,?)
                      ON CONFLICT(id) DO UPDATE SET limite_master=excluded.limite_master,limite_usuario=excluded.limite_usuario""",(m,u))
            if (m,u)!=(antes["limite_master"],antes["limite_usuario"]):
                auditar(c,"mural_configurar_limites",f"Limites em 24h: Master {antes['limite_master']} -> {m}; demais {antes['limite_usuario']} -> {u}.")
            return jsonify(admin_limites(c))

    @app.get(BASE)
    @exige()
    def mural_listar():
        modo = moderacao()
        bruto = request.args.get("antes", "")
        if bruto and (not bruto.isascii() or not bruto.isdigit() or len(bruto) > 19 or not id_valido(int(bruto))):
            return erro("Continuação inválida.", 400)
        cursor = int(bruto) if bruto else 2**63 - 1
        with closing(db()) as c, c:
            if not tem_acesso(c):
                return erro("O piloto do Mural está disponível somente na Sarandi.", 403)
            expire(c)
            cond = """p.estado='pronto' AND (p.oculto=1 OR EXISTS(SELECT 1 FROM mural_denuncias d
                       WHERE d.post_id=p.id AND d.resolvido=0) OR EXISTS(
                           SELECT 1 FROM mural_comentarios mc WHERE mc.post_id=p.id AND mc.oculto=1))""" if modo else (
                       "p.oculto=0 AND (p.estado='pronto' OR p.usuario_id=? OR ?=1)")
            args = (g.eu["id"], g.cong, cursor)
            if not modo:
                args += (g.eu["id"], int(g.eu["tipo"] == "master"))
            rows = c.execute(
                f"""SELECT p.id,p.usuario_id,p.criado,p.tipo,p.estado,p.erro,p.oculto,COALESCE(a.fotos,1) AS fotos,
                   p.compartilhamentos,COALESCE(u.nome,'Conta removida') AS autor, COALESCE(ml.valor,'') AS legenda,
                   (SELECT COUNT(*) FROM mural_visualizacoes v WHERE v.post_id=p.id) AS visualizacoes,
                   (SELECT COUNT(*) FROM mural_comentarios m WHERE m.post_id=p.id AND m.oculto=0) AS comentarios,
                   (SELECT COUNT(*) FROM mural_denuncias d WHERE d.post_id=p.id AND d.resolvido=0) AS denuncias,
                   (SELECT r.reacao FROM mural_reacoes r WHERE r.post_id=p.id AND r.usuario_id=?) AS reacao
                   FROM mural_posts p LEFT JOIN usuarios u ON u.id=p.usuario_id
                   LEFT JOIN mural_albuns a ON a.post_id=p.id
                   LEFT JOIN marcos ml ON ml.chave='mural_legenda:'||p.congregacao_id||':'||p.id
                   WHERE p.congregacao_id=? AND p.id<? AND {cond}
                   ORDER BY p.id DESC LIMIT 13""", args
            ).fetchall()
            visiveis = rows[:12]
            reacoes = totais_reacoes(c, [r["id"] for r in visiveis])
            posts = []
            for r in visiveis:
                p = dict(r)
                p["reacoes"] = reacoes[p["id"]]
                p["curtidas"] = sum(p["reacoes"].values())
                p["oculto"] = bool(p["oculto"])
                autor_id = p.pop("usuario_id")
                p["pode_excluir"] = bool(not p["oculto"] and p["estado"] in ("pronto", "falhou") and
                                         (autor_id == g.eu["id"] or g.eu["tipo"] == "master"))
                p["pode_editar_legenda"] = bool(not modo and not somente_leitura() and not p["oculto"] and p["estado"] == "pronto" and autor_id == g.eu["id"])
                suffix = "?modo=moderacao" if modo else ""
                for campo in ("midia","miniatura"):
                    p[campo] = f"{BASE}/{p['id']}/{campo}{suffix}" if p["estado"] == "pronto" else None
                posts.append(p)
            return jsonify(posts=posts, proximo=posts[-1]["id"] if len(rows)>12 else None,
                           somente_leitura=somente_leitura(), video=aceita_video())

    @app.post(BASE)
    @exige()
    def mural_publicar():
        tipo = request.headers.get("X-Mural-Tipo", "")
        tamanho = request.content_length
        if tipo not in TAM_MAX:
            return erro("Escolha uma foto ou um vídeo.", 400)
        if tipo == "video" and not aceita_video():
            return erro("Vídeos indisponíveis no momento.", 503)
        if tamanho is None:
            return erro("Não consegui confirmar o tamanho do arquivo.", 411)
        try:
            legenda = legenda_upload()
        except ValueError as exc:
            return erro(str(exc), 400)
        partes = request.headers.get("X-Mural-Fotos")
        teto = TAM_MAX[tipo]
        tamanhos = [tamanho]
        if partes is not None:
            itens = partes.split(",")
            if (tipo != "foto" or not 2 <= len(itens) <= MAX_FOTOS or
                    any(not x.isascii() or not x.isdigit() or not 1 <= len(x) <= 8 for x in itens)):
                return erro("Escolha de 2 a 5 fotos ou um vídeo separado.", 400)
            tamanhos = [int(x) for x in itens]
            if sum(tamanhos) != tamanho:
                return erro("Não consegui confirmar o tamanho das fotos.", 400)
            teto = MAX_ENVIO_ALBUM
        if tamanho <= 0 or tamanho > teto or any(not 0 < z <= TAM_MAX[tipo] for z in tamanhos):
            return erro("Limite: 12 MB por foto, 20 MB por álbum ou 80 MB por vídeo.", 413)
        if muitos_envios(f"mural:envio:{g.eu['id']}", 10):
            return erro("Aguarde um pouco e tente de novo.", 429)
        chave = secrets.token_hex(16)
        with closing(db()) as c, c:
            if not tem_acesso(c):
                return erro("O piloto do Mural está disponível somente na Sarandi.", 403)
            if somente_leitura():
                return erro("A campanha terminou. O Mural fica aberto só para consulta.", 409)
            c.execute("BEGIN IMMEDIATE")
            expire(c)
            if c.execute("SELECT 1 FROM mural_posts WHERE estado='processando'").fetchone():
                return erro("Outra mídia está sendo preparada. Aguarde e tente de novo.", 409)
            cfg=limites(c)
            limite=cfg["limite_master" if g.eu["tipo"]=="master" else "limite_usuario"]
            if limite and postagens_24h(c,g.eu["id"]) >= limite:
                return erro(f"O limite de {limite} publicações nas últimas 24 horas foi atingido.",429)
            usados = c.execute("SELECT COALESCE(SUM(bytes),0) FROM mural_posts WHERE estado='pronto'").fetchone()[0]
            if usados >= COTA:
                return erro("O limite de espaço do Mural foi atingido.", 409)
            try:
                pasta = area(True, g.cong)
                if shutil.disk_usage(pasta).free < RESTANTE_MINIMO+tamanho:
                    return erro("O Mural está sem espaço agora.", 503)
            except OSError:
                return erro("Não consegui reservar espaço no Mural.", 503)
            pid = c.execute(
                "INSERT INTO mural_posts(congregacao_id,usuario_id,criado,tipo,arquivo) VALUES (?,?,?,?,?)",
                (g.cong, g.eu["id"], time.time(), tipo, chave)
            ).lastrowid
            if legenda:
                salvar_legenda(c, pid, legenda)
            if len(tamanhos) > 1:
                c.execute("INSERT INTO mural_albuns(post_id,fotos) VALUES (?,?)", (pid,len(tamanhos)))
        arquivos = arquivos_do_post(pasta, chave, tipo, len(tamanhos))
        try:
            stream = get_input_stream(request.environ, max_content_length=teto)
            for restante, (original, _, _) in zip(tamanhos, arquivos):
                with os.fdopen(os.open(original, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600), "wb") as dest:
                    while restante:
                        bloco = stream.read(min(restante, 64*1024))
                        if not bloco:
                            raise BadRequest()
                        dest.write(bloco)
                        restante -= len(bloco)
            Thread(target=processar, args=(pid, arquivos, tipo), daemon=True).start()
        except (OSError, BadRequest, RequestEntityTooLarge, RuntimeError):
            for trio in arquivos:
                apagar(*trio)
            with closing(db()) as c, c:
                c.execute("UPDATE mural_posts SET estado='falhou',erro=? WHERE id=?",
                          ("Não consegui receber o arquivo inteiro. Tenta de novo.", pid))
            return erro("Não consegui receber o arquivo inteiro. Tenta de novo.", 400)
        return jsonify(id=pid, estado="processando"), 201

    @app.get(BASE + "/<int:pid>/midia")
    @app.get(BASE + "/<int:pid>/miniatura")
    @exige()
    def mural_midia(pid):
        mini = request.path.endswith("/miniatura")
        with closing(db()) as c:
            if not tem_acesso(c):
                return erro("Mídia indisponível.", 404)
            p = buscar(c, pid, ocultos=moderacao())
            if not p:
                return erro("Mídia indisponível.", 404)
            q = request.args.get("foto","1")
            if q not in ("1","2","3","4","5"):
                return erro("Mídia indisponível.", 404)
            foto = int(q)
            if foto > 1:
                album = c.execute("SELECT fotos FROM mural_albuns WHERE post_id=?", (pid,)).fetchone()
                if p["tipo"] != "foto" or not album or foto > album["fotos"]:
                    return erro("Mídia indisponível.", 404)
        chave = p["arquivo"] if foto == 1 else f"{p['arquivo']}-{foto}"
        _, midia, miniatura = caminhos(area(False, p["congregacao_id"]), chave, p["tipo"])
        arquivo = miniatura if mini else midia
        if not arquivo.is_file() or arquivo.is_symlink():
            return erro("Mídia indisponível.", 404)
        if not mini and p["tipo"]=="figurinha" and request.args.get("compartilhar")=="1":
            from io import BytesIO
            from figurinhas import exportar_mural_branco
            try:fmt,dados=exportar_mural_branco(arquivo.read_bytes())
            except (OSError,ValueError):return erro("Não consegui preparar o compartilhamento.",422)
            resp=send_file(BytesIO(dados),mimetype="video/mp4" if fmt=="mp4" else FOTO_MIME,as_attachment=request.args.get("baixar")=="1",download_name=f"anotar-mural-{pid}.{fmt}",conditional=False,max_age=0)
            resp.headers["Cache-Control"]="private, no-store"
            return resp
        mime = "image/webp" if p["tipo"]=="figurinha" else FOTO_MIME if mini or p["tipo"] == "foto" else VIDEO_MIME
        nome = f"anotar-mural-{pid}" + (f"-foto-{foto}" if foto > 1 else "") + (".webp" if mime=="image/webp" else ".jpg" if mime == FOTO_MIME else ".mp4")
        return send_file(arquivo, mimetype=mime, conditional=True, etag=False,
                         as_attachment=request.args.get("baixar")=="1", download_name=nome)

    @app.get(BASE + "/<int:pid>/reacoes")
    @exige()
    def mural_listar_reacoes(pid):
        with closing(db()) as c, c:
            if not tem_acesso(c) or not buscar(c,pid,ocultos=moderacao()):
                return erro("Publicação indisponível.",404)
            rows=c.execute(
                """SELECT COALESCE(u.nome,'Conta removida') AS nome,r.reacao
                   FROM mural_reacoes r LEFT JOIN usuarios u ON u.id=r.usuario_id
                   WHERE r.post_id=? ORDER BY LOWER(nome),r.usuario_id""",(pid,)
            )
            return jsonify(reacoes=[dict(r) for r in rows
                                     if r["reacao"] in REACOES or r["reacao"] in REACOES_ANTIGAS])

    @app.post(BASE + "/<int:pid>/reacao")
    @exige()
    def mural_reagir(pid):
        j = corpo()
        r = j.get("reacao")
        if "reacao" not in j or (r is not None and (not isinstance(r,str) or r not in REACOES)):
            return erro("Escolha uma figurinha.",400)
        with closing(db()) as c,c:
            problema = limiar_json(c, 60)
            if problema:
                return problema
            c.execute("BEGIN IMMEDIATE")
            if not buscar(c,pid):
                return erro("Publicação indisponível.",404)
            if r is None:
                c.execute("DELETE FROM mural_reacoes WHERE post_id=? AND usuario_id=?",(pid,g.eu["id"]))
            else:
                c.execute("""INSERT INTO mural_reacoes VALUES (?,?,?) ON CONFLICT(post_id,usuario_id)
                           DO UPDATE SET reacao=excluded.reacao""", (pid,g.eu["id"],r))
            totais = totais_reacoes(c,[pid])[pid]
            return jsonify(curtidas=sum(totais.values()),reacao=r,reacoes=totais)

    @app.get(BASE + "/<int:pid>/visualizacoes")
    @exige("master")
    def mural_visualizacoes(pid):
        with closing(db()) as c:
            if not tem_acesso(c):
                return erro("Selecione uma congregação para abrir o Mural.", 403)
            if not buscar(c, pid, ocultos=moderacao()):
                return erro("Publicação indisponível.", 404)
            rows = c.execute(
                """SELECT COALESCE(u.nome,'Conta removida') AS nome
                   FROM mural_visualizacoes v LEFT JOIN usuarios u ON u.id=v.usuario_id
                   WHERE v.post_id=? ORDER BY nome COLLATE NOCASE, v.usuario_id""", (pid,)
            ).fetchall()
            return jsonify(pessoas=[r["nome"] for r in rows])

    @app.post(BASE + "/<int:pid>/visualizar")
    @app.post(BASE + "/<int:pid>/compartilhar")
    @exige()
    def mural_contar(pid):
        with closing(db()) as c,c:
            problema = limiar_json(c, 90, interacao=False)
            if problema:
                return problema
            c.execute("BEGIN IMMEDIATE")
            p = buscar(c,pid)
            if not p:
                return erro("Publicação indisponível.",404)
            if request.path.endswith("/visualizar"):
                c.execute("INSERT OR IGNORE INTO mural_visualizacoes VALUES (?,?)",(pid,g.eu["id"]))
                return jsonify(visualizacoes=contagem(c,"mural_visualizacoes",pid))
            c.execute("UPDATE mural_posts SET compartilhamentos=compartilhamentos+1 WHERE id=?",(pid,))
            return jsonify(compartilhamentos=p["compartilhamentos"]+1)

    @app.get(BASE + "/<int:pid>/comentarios")
    @app.post(BASE + "/<int:pid>/comentarios")
    @exige()
    def mural_comentar(pid):
        escrita = request.method == "POST"
        modo = moderacao() and not escrita
        with closing(db()) as c,c:
            if escrita:
                problema = limiar_json(c, 35)
                if problema:
                    return problema
                texto = corpo().get("texto")
                if not isinstance(texto,str) or not 1 <= len(texto.strip()) <= 500:
                    return erro("Escreva um comentário de até 500 caracteres.",400)
                c.execute("BEGIN IMMEDIATE")
            if not tem_acesso(c):
                return erro("Publicação indisponível.",404)
            if not buscar(c,pid,ocultos=modo):
                return erro("Publicação indisponível.",404)
            if escrita:
                if contagem(c,"mural_comentarios",pid) >= 100:
                    return erro("Este post atingiu o limite de comentários.",409)
                c.execute("INSERT INTO mural_comentarios(post_id,usuario_id,criado,texto) VALUES (?,?,?,?)",
                          (pid,g.eu["id"],time.time(),texto.strip()))
                return jsonify(ok=True),201
            incluir = "" if modo else " AND m.oculto=0"
            rows = c.execute(
                f"""SELECT m.id,m.texto,m.criado,m.oculto,COALESCE(u.nome,'Conta removida') AS autor,
                   (SELECT COUNT(*) FROM mural_denuncias d WHERE d.post_id=m.post_id AND d.comentario_id=m.id AND d.resolvido=0) AS denuncias
                   FROM mural_comentarios m LEFT JOIN usuarios u ON u.id=m.usuario_id
                   WHERE m.post_id=? {incluir} ORDER BY m.id LIMIT 100""",(pid,)
            ).fetchall()
            return jsonify(comentarios=[dict(m) for m in rows])

    @app.put(BASE + "/<int:pid>/legenda")
    @exige()
    def mural_editar_legenda(pid):
        with closing(db()) as c, c:
            problema = limiar_json(c, 25)
            if problema:
                return problema
            j = corpo()
            try:
                texto = legenda_valida(j.get("legenda"))
                anterior = legenda_valida(j.get("anterior"))
            except ValueError as exc:
                return erro(str(exc), 400)
            c.execute("BEGIN IMMEDIATE")
            p = buscar(c, pid)
            if not p or p["usuario_id"] != g.eu["id"]:
                return erro("Publicação indisponível para edição.", 404)
            atual = ler_legenda(c, pid)
            if atual != anterior:
                return erro("A legenda mudou. Atualize o Mural antes de editar novamente.", 409)
            if atual != texto:
                salvar_legenda(c, pid, texto)
                auditar(c, "mural_legenda", f"Legenda da publicação {pid} atualizada.", cong=g.cong)
            return jsonify(ok=True, legenda=texto)

    @app.post(BASE + "/<int:pid>/excluir")
    @exige()
    def mural_excluir(pid):
        # Remoção recuperável: mantém mídia e histórico somente na moderação.
        with closing(db()) as c, c:
            problema = limiar_json(c, 25, interacao=False)
            if problema:
                return problema
            if corpo().get("confirmar") is not True:
                return erro("Confirme a exclusão da publicação.", 400)
            c.execute("BEGIN IMMEDIATE")
            p = buscar(c, pid, ocultos=True, pronto=False)
            if not p or p["estado"] not in ("pronto", "falhou") or (p["usuario_id"] != g.eu["id"] and g.eu["tipo"] != "master"):
                return erro("Publicação indisponível.", 404)
            if not p["oculto"]:
                c.execute("UPDATE mural_posts SET oculto=1 WHERE id=?", (pid,))
                c.execute("UPDATE mural_denuncias SET resolvido=1 WHERE post_id=? AND comentario_id=0", (pid,))
                auditar(c,"mural_exclusao",f"Publicação {pid} removida do Mural.",cong=g.cong)
            return jsonify(ok=True)

    @app.post(BASE + "/<int:pid>/denunciar")
    @app.post(BASE + "/<int:pid>/comentarios/<int:cid>/denunciar")
    @app.post(BASE + "/<int:pid>/moderacao")
    @app.post(BASE + "/<int:pid>/comentarios/<int:cid>/moderacao")
    @exige("master")
    def mural_moderar(pid,cid=0):
        moderar = request.path.endswith("/moderacao")
        with closing(db()) as c,c:
            problema = limiar_json(c, 25, interacao=False)
            if problema:
                return problema
            c.execute("BEGIN IMMEDIATE")
            p = buscar(c,pid,ocultos=moderar,pronto=not moderar)
            m = None
            if cid:
                if not id_valido(cid):
                    return erro("Comentário indisponível.",404)
                m=c.execute("SELECT id,oculto FROM mural_comentarios WHERE id=? AND post_id=?",(cid,pid)).fetchone()
            if not p or (cid and (not m or (m["oculto"] and not moderar))):
                return erro("Conteúdo indisponível.",404)
            if moderar:
                j = corpo()
                oculto = j.get("oculto")
                if type(oculto) is not bool:
                    return erro("Escolha ocultar ou restaurar.",400)
                if cid:
                    c.execute("UPDATE mural_comentarios SET oculto=? WHERE id=? AND post_id=?",(oculto,cid,pid))
                else:
                    c.execute("UPDATE mural_posts SET oculto=? WHERE id=?",(oculto,pid))
                if oculto or j.get("limpar_denuncias") is True:
                    c.execute("UPDATE mural_denuncias SET resolvido=1 WHERE post_id=? AND comentario_id=?",(pid,cid))
                auditar(c,"mural_moderacao",f"Publicação {pid}; comentário {cid}; oculto {int(oculto)}.",cong=g.cong)
            else:
                c.execute("""INSERT INTO mural_denuncias(post_id,comentario_id,usuario_id,criado) VALUES (?,?,?,?)
                             ON CONFLICT(post_id,comentario_id,usuario_id) DO UPDATE SET resolvido=0,criado=excluded.criado""",
                          (pid,cid,g.eu["id"],time.time()))
            return jsonify(ok=True)
