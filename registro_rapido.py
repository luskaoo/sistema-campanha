from pathlib import Path
from functools import wraps
from flask import g, jsonify, request, send_file
import re
import json
import secrets
import sqlite3
import time
import unicodedata
from contextlib import closing
from datetime import datetime, timezone, timedelta

HORAS_PERMITIDAS = (1, 2, 4, 8, 12, 24)
FUSO = timezone(timedelta(hours=-3))
MODELO = Path(__file__).with_name("registro_rapido.html")
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
LOTE = re.compile(r"[a-f0-9]{32}")
NUMERO = re.compile(r"[0-9]{1,10}[A-Za-z]?")
MAX_LINHAS = 80

DDL = (
    """CREATE TABLE IF NOT EXISTS rapido_links (
        id INTEGER PRIMARY KEY, chave TEXT UNIQUE NOT NULL, congregacao_id INTEGER NOT NULL,
        autor_id INTEGER NOT NULL, criado REAL NOT NULL, expira REAL NOT NULL, revogado INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS rapido_lotes (
        link_id INTEGER NOT NULL, lote TEXT NOT NULL, nome TEXT NOT NULL, rua TEXT NOT NULL, rua_chave TEXT NOT NULL, turno TEXT NOT NULL,
        enviado REAL NOT NULL, PRIMARY KEY (link_id, lote))""",
    """CREATE TABLE IF NOT EXISTS rapido_linhas (
        link_id INTEGER NOT NULL, lote TEXT NOT NULL, ordem INTEGER NOT NULL, numero TEXT NOT NULL,
        resultado TEXT NOT NULL CHECK (resultado IN ('nc', 'atendeu')), anotado REAL NOT NULL, tentativa INTEGER NOT NULL,
        PRIMARY KEY (link_id, lote, ordem))""",
    "CREATE TABLE IF NOT EXISTS rapido_destinatarios (link_id INTEGER PRIMARY KEY, nome TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS rapido_territorios (
        link_id INTEGER PRIMARY KEY REFERENCES rapido_links(id) ON DELETE CASCADE,
        numero INTEGER NOT NULL CHECK (numero BETWEEN 1 AND 999))""",
    "CREATE INDEX IF NOT EXISTS rapido_links_cong ON rapido_links(congregacao_id, criado)",
    """CREATE TABLE IF NOT EXISTS rapido_sem_visita (
        link_id INTEGER NOT NULL, lote TEXT NOT NULL, ordem INTEGER NOT NULL,
        PRIMARY KEY (link_id, lote, ordem))""",
    """CREATE TABLE IF NOT EXISTS rapido_exclusoes (
        link_id INTEGER NOT NULL, lote TEXT NOT NULL, ordem INTEGER NOT NULL, por INTEGER NOT NULL, quando REAL NOT NULL,
        PRIMARY KEY (link_id, lote, ordem))""",
    """CREATE TABLE IF NOT EXISTS rapido_ajustes (
        link_id INTEGER NOT NULL, lote TEXT NOT NULL, ordem INTEGER NOT NULL,
        rua TEXT NOT NULL, rua_chave TEXT NOT NULL, numero TEXT NOT NULL, territorio INTEGER,
        complemento TEXT NOT NULL, bloco TEXT NOT NULL, apto TEXT NOT NULL,
        por INTEGER NOT NULL, quando REAL NOT NULL, PRIMARY KEY (link_id,lote,ordem))""",
    """CREATE TABLE IF NOT EXISTS rapido_transferencias (
        link_id INTEGER NOT NULL, lote TEXT NOT NULL, ordem INTEGER NOT NULL, visita_id INTEGER NOT NULL UNIQUE,
        por INTEGER NOT NULL, quando REAL NOT NULL, confirmacao TEXT NOT NULL,
        PRIMARY KEY (link_id,lote,ordem))""",
    """CREATE TABLE IF NOT EXISTS rapido_relatorios (
        link_id INTEGER NOT NULL, turno TEXT NOT NULL, nome TEXT NOT NULL, observacao TEXT NOT NULL, enviado REAL NOT NULL,
        PRIMARY KEY(link_id,turno))""",
    """CREATE TABLE IF NOT EXISTS rapido_reenvios (
        chave TEXT PRIMARY KEY, link_id INTEGER NOT NULL REFERENCES rapido_links(id) ON DELETE CASCADE)""",
    "CREATE INDEX IF NOT EXISTS rapido_reenvios_link ON rapido_reenvios(link_id)",
    """CREATE TABLE IF NOT EXISTS rapido_usuarios_link (
        link_id INTEGER PRIMARY KEY, usuario_id INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS rapido_usuarios_turno (
        link_id INTEGER NOT NULL, turno TEXT NOT NULL, usuario_id INTEGER NOT NULL, por INTEGER NOT NULL, quando REAL NOT NULL,
        PRIMARY KEY(link_id,turno))""",
    """CREATE TABLE IF NOT EXISTS rapido_rascunhos (
        link_id INTEGER NOT NULL, turno TEXT NOT NULL, lote TEXT NOT NULL, rua TEXT NOT NULL,
        linhas TEXT NOT NULL, rev INTEGER NOT NULL, PRIMARY KEY(link_id,turno,lote))""",
    "CREATE INDEX IF NOT EXISTS rapido_turno ON rapido_lotes(link_id, turno, rua_chave)",
)

def registrar(app, db, exige, corpo, resumo, localizar_ruas, sugerir_ruas, territorios_cong, preparar_registros, gravar_registros, equipe_liberada, novo_usuario, dias_desde_contato, muitos_envios):
    def resposta(body, status=200):
        r = jsonify(body)
        r.status_code = status
        return privado(r)

    def painel(f):
        @exige("master", "admin", "dirigente")
        @wraps(f)
        def rota(*args, **kwargs):
            if g.eu["tipo"] != "master" and not equipe_liberada():
                return resposta({"erro": "O Registro rápido ainda está em teste com o Master."}, 403)
            return f(*args, **kwargs)
        return rota

    def usuario(c, ident):
        if type(ident) is not int or not 0 < ident < 2**63:
            return None
        return c.execute("""SELECT id,nome FROM usuarios WHERE id=? AND congregacao_id=? AND ativo=1
                            AND tipo IN ('publicador','dirigente','admin')""", (ident,g.cong)).fetchone()

    def privado(r):
        r.headers["Cache-Control"] = "private, no-store"
        r.headers["Referrer-Policy"] = "no-referrer"
        r.headers["X-Robots-Tag"] = "noindex, nofollow"
        return r

    def pagina():
        return privado(send_file(MODELO, mimetype="text/html", conditional=False, etag=False))

    def texto(v, maximo):
        if not isinstance(v, str):
            return ""
        v = " ".join(v.split())
        return v if 1 <= len(v) <= maximo and v.isprintable() else ""

    def link(c, agora, aceitar_expirado=False, aceitar_encerrado=False):
        auth = request.headers.get("Authorization", "")
        chave = auth[7:] if auth.startswith("Bearer ") else ""
        if request.method == "POST":
            dados = request.get_json(silent=True)
            convite = dados.get("convite") if isinstance(dados, dict) else None
            if convite is not None:
                if not isinstance(convite, str) or (chave and chave != convite):
                    return None
                chave = convite
        if not TOKEN.fullmatch(chave):
            return None
        return c.execute("""SELECT l.id, l.criado, l.expira, l.revogado, d.nome AS destinatario, rt.numero AS territorio, c.nome AS congregacao, l.congregacao_id FROM rapido_links l
                LEFT JOIN rapido_territorios rt ON rt.link_id=l.id
                LEFT JOIN rapido_destinatarios d ON d.link_id=l.id
                JOIN congregacoes c ON c.id=l.congregacao_id JOIN usuarios u ON u.id=l.autor_id
                LEFT JOIN rapido_usuarios_link ul ON ul.link_id=l.id
                LEFT JOIN usuarios alvo ON alvo.id=ul.usuario_id AND alvo.ativo=1 AND alvo.congregacao_id=l.congregacao_id
                WHERE (l.chave=? OR l.id=(SELECT link_id FROM rapido_reenvios WHERE chave=?)) AND (? OR revogado=0) AND (? OR l.expira>?) AND u.ativo=1
                AND (u.tipo='master' OR (? AND u.tipo IN ('admin','dirigente') AND u.congregacao_id=l.congregacao_id))
                AND (ul.usuario_id IS NULL OR alvo.id IS NOT NULL)
                AND NOT EXISTS (SELECT 1 FROM congregacoes_inativas x WHERE x.congregacao_id=c.id)""",
                (resumo(chave), resumo(chave), int(aceitar_encerrado), int(aceitar_expirado), agora, int(equipe_liberada()))).fetchone()

    def iso(v):
        return datetime.fromtimestamp(v, tz=FUSO).isoformat(timespec="seconds")

    def invalido():
        return resposta({"erro": "Este link venceu ou foi encerrado. Peça outro ao responsável."}, 410)

    @app.get("/registro-rapido")
    def rapido_publico():
        return pagina()

    @app.get("/registro-rapido/master")
    @painel
    def rapido_master():
        return pagina()

    # Correções são sobrepostas apenas na revisão; não renumeram voltas nem alteram lotes já enviados.
    pendentes_sql = """
      WITH pendentes AS (
        SELECT v.link_id,v.lote,v.ordem,l.turno,l.nome,l.enviado,v.anotado,v.tentativa,
          u.id AS usuario_id,u.nome AS usuario_nome,
          COALESCE(a.rua,l.rua) AS rua,COALESCE(a.rua_chave,l.rua_chave) AS rua_chave,
          COALESCE(a.numero,v.numero) AS numero,CASE WHEN a.lote IS NULL THEN rt.numero ELSE a.territorio END AS territorio,
          COALESCE(a.complemento,'') AS complemento, COALESCE(a.bloco,'') AS bloco, COALESCE(a.apto,'') AS apto,
          CASE WHEN sv.lote IS NULL THEN v.resultado ELSE 'nao_visitar' END AS resultado
        FROM rapido_links t JOIN rapido_lotes l ON l.link_id=t.id
        JOIN rapido_linhas v ON v.link_id=l.link_id AND v.lote=l.lote
        LEFT JOIN rapido_territorios rt ON rt.link_id=t.id
        LEFT JOIN rapido_usuarios_link ul ON ul.link_id=t.id
        LEFT JOIN rapido_usuarios_turno ut ON ut.link_id=t.id AND ut.turno=l.turno
        LEFT JOIN usuarios u ON u.id=COALESCE(ut.usuario_id,ul.usuario_id) AND u.congregacao_id=t.congregacao_id
          AND u.ativo=1 AND u.tipo IN ('publicador','dirigente','admin')
        LEFT JOIN rapido_sem_visita sv ON (sv.link_id,sv.lote,sv.ordem)=(v.link_id,v.lote,v.ordem)
        LEFT JOIN rapido_ajustes a ON (a.link_id,a.lote,a.ordem)=(v.link_id,v.lote,v.ordem)
        WHERE t.congregacao_id=?
          AND NOT EXISTS (SELECT 1 FROM rapido_exclusoes e WHERE (e.link_id,e.lote,e.ordem)=(v.link_id,v.lote,v.ordem))
          AND NOT EXISTS (SELECT 1 FROM rapido_transferencias e WHERE (e.link_id,e.lote,e.ordem)=(v.link_id,v.lote,v.ordem))
      ) """
    campos_card = ("rua_chave", "numero", "territorio", "complemento", "bloco", "apto")
    particao = ",".join(campos_card)
    igualdade = " AND ".join(k+" IS ?" for k in campos_card)

    def ler_card(c, ident, lote, ordem):
        alvo = c.execute(pendentes_sql+"SELECT * FROM pendentes WHERE link_id=? AND lote=? AND ordem=?",
                         (g.cong,ident,lote,ordem)).fetchone()
        if alvo is None:
            return []
        return [dict(r) for r in c.execute(pendentes_sql+"SELECT * FROM pendentes WHERE "+igualdade+
                " ORDER BY anotado,link_id,lote,ordem", (g.cong,*(alvo[k] for k in campos_card)))]

    def normal_rua(rua):
        return "".join(x for x in unicodedata.normalize("NFD", rua) if not unicodedata.combining(x)).lower()

    def versao(linhas, destino=None):
        return resumo(json.dumps([g.cong,linhas,destino],sort_keys=True,ensure_ascii=False))

    def entrada_card(j):
        l, o = j.get("lote"), j.get("ordem")
        return (l,o) if isinstance(l,str) and LOTE.fullmatch(l) and type(o) is int and 0 <= o < MAX_LINHAS else None

    @app.get("/api/registro-rapido/master")
    @painel
    def rapido_lista():
        with closing(db()) as c:
            cong = c.execute("SELECT nome FROM congregacoes WHERE id=?", (g.cong,)).fetchone()["nome"]
            links = [dict(r, pode_encerrar=g.eu["tipo"]=="master" or r["autor_id"]==g.eu["id"]) for r in c.execute("""SELECT l.id, l.autor_id, l.criado, l.expira, d.nome AS destinatario, rt.numero AS territorio, ul.usuario_id IS NOT NULL AS pode_reenviar FROM rapido_links l
                LEFT JOIN rapido_territorios rt ON rt.link_id=l.id
                LEFT JOIN rapido_destinatarios d ON d.link_id=l.id
                LEFT JOIN rapido_usuarios_link ul ON ul.link_id=l.id
                LEFT JOIN usuarios alvo ON alvo.id=ul.usuario_id AND alvo.ativo=1 AND alvo.congregacao_id=l.congregacao_id
                WHERE l.congregacao_id=? AND l.revogado=0 AND l.expira>? AND (ul.usuario_id IS NULL OR alvo.id IS NOT NULL)
                ORDER BY l.id DESC""", (g.cong,time.time()))]
            envios = []
            for r in c.execute(pendentes_sql+"SELECT *,COUNT(*) OVER (PARTITION BY "+particao+
                    ") AS total_endereco FROM pendentes ORDER BY enviado DESC,link_id DESC,ordem LIMIT 200", (g.cong,)):
                envios.append(dict(r, enviado=iso(r["enviado"]), anotado=iso(r["anotado"])))
            relatorios = [dict(r,enviado=iso(r["enviado"])) for r in c.execute("""SELECT r.nome,r.observacao,r.enviado,
                    rt.numero AS territorio
                FROM rapido_relatorios r JOIN rapido_links t ON t.id=r.link_id
                LEFT JOIN rapido_territorios rt ON rt.link_id=t.id
                WHERE t.congregacao_id=? ORDER BY r.enviado DESC LIMIT 100""",(g.cong,))]
            usuarios = [dict(r) for r in c.execute("""SELECT id,nome,tipo,vinculo,privilegio,chegada,saida,senha='' AS pendente
                FROM usuarios WHERE congregacao_id=? AND ativo=1 AND tipo IN ('publicador','dirigente','admin')
                ORDER BY chave_nome""", (g.cong,))]
        return resposta({"usuarios": usuarios, "master":g.eu["tipo"]=="master", "congregacao": cong, "links": links, "envios": envios, "relatorios": relatorios,
                         "territorios": territorios_cong(g.cong)})

    @app.post("/api/registro-rapido/master")
    @painel
    def rapido_criar():
        j = corpo()
        if j.get("criar") is not True:
            return resposta({"erro": "Pedido inválido."}, 400)
        territorio = j.get("territorio")
        if type(territorio) is not int or territorio not in territorios_cong(g.cong):
            return resposta({"erro": "Escolha um território ativo desta congregação."}, 400)
        uid = j.get("usuario_id")
        if "nome" in j or type(uid) is not int or uid<=0:
            return resposta({"erro": "Selecione o usuário do convite."},400)
        horas = j.get("horas", 8)
        if type(horas) is not int or horas not in HORAS_PERMITIDAS:
            return resposta({"erro": "Escolha um prazo de validade da lista."}, 400)
        agora = time.time()
        expira = agora + horas * 3600
        chave = secrets.token_urlsafe(32)
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("""SELECT COUNT(*) FROM rapido_links WHERE congregacao_id=?
                    AND expira>? AND revogado=0""", (g.cong, agora)).fetchone()[0] >= 20:
                return resposta({"erro": "Encerre um dos links ativos antes de criar outro."}, 429)
            alvo = usuario(c,uid)
            if not alvo:
                return resposta({"erro": "Selecione um usuário ativo desta congregação."},400)
            ident = c.execute("INSERT INTO rapido_links(chave,congregacao_id,autor_id,criado,expira) VALUES (?,?,?,?,?)",
                              (resumo(chave), g.cong, g.eu["id"], agora, expira)).lastrowid
            c.execute("INSERT INTO rapido_territorios VALUES (?,?)", (ident,territorio))
            if alvo:
                c.execute("INSERT INTO rapido_destinatarios VALUES (?,?)", (ident,alvo["nome"]))
                c.execute("INSERT INTO rapido_usuarios_link VALUES (?,?)", (ident,alvo["id"]))
        return resposta({"id": ident, "chave": chave, "expira": expira, "territorio": territorio}, 201)

    @app.post("/api/registro-rapido/master/usuarios")
    @painel
    def rapido_cadastrar_usuario():
        j = corpo()
        nome = texto(j.get("nome"),80)
        if len(nome) < 2:
            return resposta({"erro":"Informe o nome do publicador."},400)
        try:
            with closing(db()) as c, c:
                c.execute("BEGIN IMMEDIATE")
                u = novo_usuario(c,nome)
        except sqlite3.IntegrityError:
            return resposta({"erro":"Não foi possível criar esse nome. Confira se a pessoa já está cadastrada."},409)
        return resposta(u,201)

    @app.post("/api/registro-rapido/master/<int:ident>/reenviar")
    @painel
    def rapido_reenviar(ident):
        if corpo().get("reenviar") is not True:
            return resposta({"erro": "Pedido inválido."}, 400)
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            convite = c.execute("""SELECT l.expira,d.nome AS destinatario,rt.numero AS territorio FROM rapido_links l
                JOIN usuarios u ON u.id=l.autor_id AND u.ativo=1
                  AND (u.tipo='master' OR (? AND u.tipo IN ('admin','dirigente') AND u.congregacao_id=l.congregacao_id))
                LEFT JOIN rapido_usuarios_link ul ON ul.link_id=l.id
                LEFT JOIN usuarios alvo ON alvo.id=ul.usuario_id AND alvo.ativo=1 AND alvo.congregacao_id=l.congregacao_id
                LEFT JOIN rapido_destinatarios d ON d.link_id=l.id
                LEFT JOIN rapido_territorios rt ON rt.link_id=l.id
                WHERE l.id=? AND l.congregacao_id=? AND l.revogado=0 AND l.expira>? AND alvo.id IS NOT NULL""", (int(equipe_liberada()),ident,g.cong,time.time())).fetchone()
            if not convite:
                return resposta({"erro":"Este convite não está mais disponível."},404)
            if c.execute("SELECT COUNT(*) FROM rapido_reenvios WHERE link_id=?",(ident,)).fetchone()[0] >= 12:
                return resposta({"erro":"Este convite atingiu o limite de novas cópias. Use um link já compartilhado ou gere outro convite."},429)
            nova = secrets.token_urlsafe(32)
            c.execute("INSERT INTO rapido_reenvios VALUES (?,?)",(resumo(nova),ident))
        return resposta({"id":ident,"chave":nova,**dict(convite)},201)


    def progresso(c,ident):
        ativo=c.execute("""SELECT t.id,t.expira,t.revogado,rt.numero AS territorio,COALESCE(u.nome,d.nome) AS nome
            FROM rapido_links t LEFT JOIN rapido_territorios rt ON rt.link_id=t.id
            LEFT JOIN rapido_destinatarios d ON d.link_id=t.id
            LEFT JOIN rapido_usuarios_link ul ON ul.link_id=t.id
            LEFT JOIN usuarios u ON u.id=ul.usuario_id AND u.congregacao_id=t.congregacao_id AND u.ativo=1
            WHERE t.id=? AND t.congregacao_id=?""",(ident,g.cong)).fetchone()
        if not ativo:
            return None,[],[]
        notas=[dict(r) for r in c.execute("""SELECT COALESCE(a.rua,b.rua) AS rua,COALESCE(a.numero,v.numero) AS numero,
              CASE WHEN sv.ordem IS NULL THEN v.resultado ELSE 'nao_visitar' END AS resultado,v.anotado,
              v.tentativa,CASE WHEN tr.ordem IS NULL THEN 'recebida' ELSE 'registros' END AS estado
            FROM rapido_lotes b JOIN rapido_linhas v ON v.link_id=b.link_id AND v.lote=b.lote
            LEFT JOIN rapido_ajustes a ON (a.link_id,a.lote,a.ordem)=(v.link_id,v.lote,v.ordem)
            LEFT JOIN rapido_sem_visita sv ON (sv.link_id,sv.lote,sv.ordem)=(v.link_id,v.lote,v.ordem)
            LEFT JOIN rapido_transferencias tr ON (tr.link_id,tr.lote,tr.ordem)=(v.link_id,v.lote,v.ordem)
            WHERE b.link_id=? AND NOT EXISTS(SELECT 1 FROM rapido_exclusoes e WHERE (e.link_id,e.lote,e.ordem)=(v.link_id,v.lote,v.ordem))
            ORDER BY v.anotado,v.lote,v.ordem""",(ident,))]
        drafts=[dict(r) for r in c.execute("""SELECT turno,lote,rua,linhas,rev FROM rapido_rascunhos r
            WHERE link_id=? AND linhas<>'[]' AND NOT EXISTS(SELECT 1 FROM rapido_lotes l WHERE l.link_id=r.link_id AND l.lote=r.lote)
            ORDER BY turno,lote""",(ident,))]
        return ativo,notas,drafts

    @app.post("/api/registro-rapido/master/<int:ident>/progresso")
    @exige("master")
    def rapido_progresso(ident):
        j=corpo()
        concluir=j.get("concluir") is True
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE" if concluir else "BEGIN")
            ativo,notas,drafts=progresso(c,ident)
            if not ativo:
                return resposta({"erro":"Link não encontrado."},404)
            disponivel=not ativo["revogado"] and ativo["expira"]>time.time()
            assinatura=resumo(json.dumps([ident,notas,drafts],sort_keys=True,ensure_ascii=False))
            if not concluir:
                itens=notas+[dict(x,rua=d["rua"],tentativa=1,estado="rascunho")
                              for d in drafts for x in json.loads(d["linhas"])]
                return resposta({"nome":ativo["nome"] or "Link antigo","territorio":ativo["territorio"],
                    "assinatura":assinatura,"total":len(itens),"rascunhos":sum(x["estado"]=="rascunho" for x in itens),
                    "pode_concluir":bool(disponivel and itens),
                    "itens":[dict(x,anotado=iso(x["anotado"])) for x in itens[-250:]]})
            if not disponivel or not (notas or drafts):
                return resposta({"erro":"Este link não está ativo ou ainda não recebeu anotações."},409)
            if j.get("assinatura")!=assinatura:
                return resposta({"erro":"As anotações mudaram. Fecha e abre Visualizar novamente."},409)
            if drafts and not c.execute("""SELECT 1 FROM rapido_usuarios_link k JOIN usuarios u
                 ON u.id=k.usuario_id AND u.congregacao_id=? AND u.ativo=1 WHERE k.link_id=?""",(g.cong,ident)).fetchone():
                return resposta({"erro":"O usuário deste link não está mais disponível."},409)
            agora=time.time()
            lotes=[]
            linhas=[]
            pedidos=[]
            for d in drafts:
                rua_chave=normal_rua(d["rua"])
                for i,x in enumerate(json.loads(d["linhas"])):
                    ja=c.execute("""SELECT 1 FROM rapido_lotes b JOIN rapido_linhas v ON b.link_id=v.link_id AND b.lote=v.lote
                       WHERE b.link_id=? AND b.turno=? AND b.rua_chave=? AND v.numero=?""",
                       (ident,d["turno"],rua_chave,x["numero"])).fetchone()
                    if ja:
                        return resposta({"erro":"Há um endereço duplicado entre rascunho e envios. Confira no celular antes de concluir."},409)
                    res=x["resultado"]
                    linhas.append((ident,d["lote"],i,x["numero"],"atendeu" if res=="nao_visitar" else res,x["anotado"],1))
                    if res=="nao_visitar":
                        pedidos.append((ident,d["lote"],i))
                lotes.append((ident,d["lote"],ativo["nome"],d["rua"],rua_chave,d["turno"],agora))
            c.executemany("INSERT INTO rapido_lotes VALUES (?,?,?,?,?,?,?)",lotes)
            c.executemany("INSERT INTO rapido_linhas VALUES (?,?,?,?,?,?,?)",linhas)
            c.executemany("INSERT INTO rapido_sem_visita VALUES (?,?,?)",pedidos)
            c.execute("UPDATE rapido_links SET revogado=1 WHERE id=?",(ident,))
            c.execute("DELETE FROM rapido_rascunhos WHERE link_id=?",(ident,))
        return resposta({"ok":True,"recuperadas":len(linhas)})

    @app.post("/api/registro-rapido/rascunho")
    def rapido_rascunho():
        j=corpo()
        lote,turno,rev=j.get("lote"),j.get("turno"),j.get("rev")
        rua,linhas=texto(j.get("rua"),150),j.get("linhas")
        if (not rua or not isinstance(lote,str) or not LOTE.fullmatch(lote) or not isinstance(turno,str)
                or not LOTE.fullmatch(turno) or type(rev) is not int or not 0 < rev < 2**53
                or not isinstance(linhas,list) or len(linhas)>MAX_LINHAS):
            return resposta({"erro":"Confira o rascunho."},400)
        agora=time.time()
        numeros=set(); dados=[]
        for v in linhas:
            if not isinstance(v,dict):
                return resposta({"erro":"Confira as anotações."},400)
            n,res,quando=texto(v.get("numero"),11).upper(),v.get("resultado"),v.get("quando")
            if (not NUMERO.fullmatch(n) or n in numeros or res not in ("nc","atendeu","nao_visitar")
                    or type(quando) not in (float,int) or not 0<quando<1e13):
                return resposta({"erro":"Confira as anotações."},400)
            numeros.add(n);dados.append(dict(numero=n,resultado=res,anotado=quando/1000))
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            l=link(c,agora)
            if not l:
                return invalido()
            if not l["destinatario"] or not c.execute("SELECT 1 FROM rapido_usuarios_link WHERE link_id=?",(l["id"],)).fetchone():
                return resposta({"ok":True,"legado":True})
            if c.execute("SELECT 1 FROM rapido_lotes WHERE link_id=? AND lote=?",(l["id"],lote)).fetchone():
                return resposta({"ok":True})
            c.execute("""DELETE FROM rapido_rascunhos WHERE link_id IN
                (SELECT id FROM rapido_links WHERE expira<?)""",(agora-48*3600,))
            limite=c.execute("""SELECT COUNT(*) FROM rapido_rascunhos
              WHERE link_id=? AND (turno<>? OR lote<>?)""",(l["id"],turno,lote)).fetchone()[0]
            if limite>=20:
                return resposta({"erro":"O link atingiu o limite de rascunhos."},429)
            for v in dados:
                v["anotado"]=min(agora,max(l["criado"],v["anotado"]))
            c.execute("""INSERT INTO rapido_rascunhos(link_id,turno,lote,rua,linhas,rev)
                VALUES(?,?,?,?,?,?)
                ON CONFLICT(link_id,turno,lote) DO UPDATE SET rua=excluded.rua,linhas=excluded.linhas,rev=excluded.rev
                WHERE excluded.rev>rapido_rascunhos.rev""",
                (l["id"],turno,lote,rua,json.dumps(dados,separators=(",",":")),rev))
        return resposta({"ok":True})
    @app.post("/api/registro-rapido/master/<int:ident>/encerrar")
    @painel
    def rapido_encerrar(ident):
        if corpo().get("encerrar") is not True:
            return resposta({"erro": "Pedido inválido."}, 400)
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            master = g.eu["tipo"] == "master"
            alvo = c.execute("SELECT 1 FROM rapido_links WHERE id=? AND congregacao_id=? AND (? OR autor_id=?)",
                             (ident, g.cong, int(master), g.eu["id"])).fetchone()
            if not alvo:
                return resposta({"erro": "Link não encontrado."}, 404)
            pendente = c.execute("""SELECT 1 FROM rapido_rascunhos r WHERE r.link_id=? AND r.linhas<>'[]'
                AND NOT EXISTS (SELECT 1 FROM rapido_lotes b WHERE b.link_id=r.link_id AND b.lote=r.lote) LIMIT 1""", (ident,)).fetchone()
            if pendente:
                instrucao = "Abra Visualizar e use Concluir turno." if master else "Peça ao publicador para enviar ou ao Master para concluir o turno."
                return resposta({"erro": "Há anotações não enviadas. " + instrucao}, 409)
            c.execute("UPDATE rapido_links SET revogado=1 WHERE id=?", (ident,))
        return resposta({"ok": True})

    @app.post("/api/registro-rapido/master/<int:ident>/excluir")
    @exige("master")
    def rapido_excluir(ident):
        j = corpo()
        lote, ordem = j.get("lote"), j.get("ordem")
        todo = j.get("escopo") == "endereco"
        total = j.get("total")
        if todo and (type(total) is not int or total < 1):
            return resposta({"erro": "Confira o total de tentativas antes de excluir."}, 400)
        if (j.get("confirmar") is not True or not isinstance(lote, str) or not LOTE.fullmatch(lote)
                or type(ordem) is not int or not 0 <= ordem < MAX_LINHAS):
            return resposta({"erro": "Confirme a exclusão da tentativa."}, 400)
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            alvo = c.execute("""SELECT b.rua_chave, v.numero, rt.numero AS territorio
                FROM rapido_linhas v JOIN rapido_links l ON l.id=v.link_id
                JOIN rapido_lotes b ON b.link_id=v.link_id AND b.lote=v.lote
                LEFT JOIN rapido_territorios rt ON rt.link_id=v.link_id
                WHERE v.link_id=? AND v.lote=? AND v.ordem=? AND l.congregacao_id=?""",
                (ident, lote, ordem, g.cong)).fetchone()
            if not alvo:
                return resposta({"erro": "Tentativa não encontrada."}, 404)
            linhas = [(ident, lote, ordem)]
            if todo:
                linhas = [(v["link_id"],v["lote"],v["ordem"]) for v in ler_card(c,ident,lote,ordem)]
                if len(linhas) != total:
                    return resposta({"erro": "A lista mudou. Atualize os envios e confirme novamente."}, 409)
            agora = time.time()
            c.executemany("INSERT OR IGNORE INTO rapido_exclusoes VALUES (?,?,?,?,?)",
                          [(*linha,g.eu["id"],agora) for linha in linhas])
        return resposta({"ok": True, "excluidas": len(linhas)})

    @app.post("/api/registro-rapido/master/<int:ident>/card")
    @painel
    def rapido_card(ident):
        j = corpo()
        ancora = entrada_card(j)
        acao = j.get("acao")
        if ancora is None or acao not in ("revisar", "alterar", "prever", "enviar", "associar"):
            return resposta({"erro":"Pedido inválido."},400)
        if acao in ("revisar","alterar") and g.eu["tipo"] != "master":
            return resposta({"erro":"Só o Master pode corrigir o endereço."},403)
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE" if acao in ("alterar","enviar","associar") else "BEGIN")
            linhas = ler_card(c,ident,*ancora)
            if not linhas:
                if acao == "enviar" and isinstance(j.get("versao"),str) and c.execute(
                    """SELECT 1 FROM rapido_transferencias r JOIN rapido_links t ON t.id=r.link_id
                       WHERE r.link_id=? AND r.lote=? AND r.ordem=? AND r.confirmacao=? AND t.congregacao_id=?""",
                    (ident,*ancora,j["versao"],g.cong)).fetchone():
                    return resposta({"ok":True,"ja_enviado":True})
                return resposta({"erro":"Card não encontrado. Atualize os envios."},404)
            if acao == "associar":
                v = next(v for v in linhas if (v["link_id"],v["lote"],v["ordem"]) == (ident,*ancora))
                alvo = usuario(c,j.get("usuario_id"))
                if not alvo:
                    return resposta({"erro":"Selecione um usuário ativo desta congregação."},400)
                if v["usuario_id"] is not None:
                    return resposta({"erro":"Este turno já foi vinculado. Atualize os envios."},409)
                c.execute("INSERT OR REPLACE INTO rapido_usuarios_turno VALUES (?,?,?,?,?)",
                          (ident,v["turno"],alvo["id"],g.eu["id"],time.time()))
                return resposta({"ok":True,"nome":alvo["nome"]})
            atual = linhas[-1]
            if acao == "revisar":
                return resposta({"versao":versao(linhas),"total":len(linhas),
                    "endereco":{k:atual[k] for k in ("rua","numero","territorio","complemento","bloco","apto")}})
            if acao == "alterar":
                if j.get("versao") != versao(linhas):
                    return resposta({"erro":"O card mudou. Feche e abra novamente."},409)
                rua, num = texto(j.get("rua"),150), texto(j.get("numero"),11).upper()
                terr = j.get("territorio")
                if not rua or not NUMERO.fullmatch(num) or (terr is not None and
                        (type(terr) is not int or (terr != atual["territorio"] and terr not in territorios_cong(g.cong)))):
                    return resposta({"erro":"Confira a rua, o número e o território."},400)
                campos = []
                for k,maximo in (("complemento",60),("bloco",30),("apto",30)):
                    original = j.get(k,"")
                    if not isinstance(original,str) or (original.strip() and not texto(original,maximo)):
                        return resposta({"erro":"Confira o complemento, bloco e apartamento."},400)
                    campos.append(texto(original,maximo))
                alvo = (normal_rua(rua),num,terr,*campos)
                antes = tuple(atual[k] for k in campos_card)
                if alvo != antes and c.execute(pendentes_sql+"SELECT 1 FROM pendentes WHERE "+igualdade+" LIMIT 1",
                                              (g.cong,*alvo)).fetchone():
                    return resposta({"erro":"Já existe outro card neste endereço e território. Nada foi unido."},409)
                c.executemany("INSERT OR REPLACE INTO rapido_ajustes VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    [(v["link_id"],v["lote"],v["ordem"],rua,*alvo,g.eu["id"],time.time()) for v in linhas])
                return resposta({"ok":True})
            destino, erro = preparar_registros(c,linhas)
            if erro:
                return resposta({"erro":erro},409)
            if any(v["usuario_id"] is None for v in linhas):
                return resposta({"erro":"Vincule as tentativas sem usuário antes de enviar para Registros.","vinculo_pendente":True},409)
            revisao = versao(linhas,destino)
            if acao == "prever":
                envios = [{k:v[k] for k in ("nome","usuario_nome","resultado","tentativa")} | {"quando":iso(v["anotado"])} for v in linhas]
                return resposta({"versao":revisao,"destino":destino,"tentativas":envios})
            if j.get("confirmar") is not True or j.get("versao") != revisao:
                return resposta({"erro":"A lista ou o destino mudou. Confira a prévia novamente."},409)
            ids = gravar_registros(c,linhas,destino)
            c.executemany("INSERT INTO rapido_transferencias VALUES (?,?,?,?,?,?,?)",
                [(v["link_id"],v["lote"],v["ordem"],vid,g.eu["id"],time.time(),revisao) for v,vid in zip(linhas,ids)])
            return resposta({"ok":True,"total":len(ids)})

    @app.route("/api/registro-rapido/validar", methods=["GET", "POST"])
    def rapido_validar():
        with closing(db()) as c:
            ativo = link(c,time.time())
        return resposta({"ok": True, "congregacao": ativo["congregacao"], **({"nome": ativo["destinatario"]} if ativo["destinatario"] else {})}) if ativo else invalido()

    @app.post("/api/registro-rapido/localizar")
    def rapido_localizar():
        with closing(db()) as c:
            if not link(c,time.time()):
                return invalido()
        return privado(app.make_response(localizar_ruas()))

    @app.post("/api/registro-rapido/ruas")
    def rapido_sugerir():
        with closing(db()) as c:
            if not link(c,time.time()):
                return invalido()
        termo = texto(corpo().get("termo"), 80)
        return resposta({"ruas": sugerir_ruas(termo) if len(termo) >= 3 else []})

    @app.post("/api/registro-rapido/contato-recente")
    def rapido_contato_recente():
        j = corpo()
        rua, numero = texto(j.get("rua"), 150), texto(j.get("numero"), 8)
        with closing(db()) as c:
            ativo = link(c, time.time())
            if not ativo:
                return invalido()
            if not rua or not ativo["territorio"] or not re.fullmatch(r"[0-9]{1,8}", numero):
                return resposta({})
            if muitos_envios(("rr-contato", ativo["id"]), 45):
                return resposta({}, 429)
            g.cong = ativo["congregacao_id"]
            dias = dias_desde_contato(c, dict(endereco=rua, numero=numero, complemento="", bloco="", apto=""), ativo["territorio"])
        return resposta({"dias_desde_contato": dias} if dias is not None else {})

    @app.post("/api/registro-rapido/relatorio")
    def rapido_relatorio():
        j = corpo()
        turno, obs = j.get("turno"), j.get("observacao")
        if (not isinstance(turno,str) or not LOTE.fullmatch(turno) or not isinstance(obs,str)
                or not 0 < len(obs.strip()) <= 600 or len(obs) > 600
                or any(not ch.isprintable() and ch not in "\n\r\t" for ch in obs)):
            return resposta({"erro":"Confira a observação (até 600 caracteres)."},400)
        agora = time.time()
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            convite = link(c,agora,aceitar_expirado=True)
            if convite is None:
                return invalido()
            args = (convite["id"],turno)
            ja = c.execute("SELECT observacao FROM rapido_relatorios WHERE link_id=? AND turno=?",args).fetchone()
            if ja:
                if ja["observacao"] == obs.strip():
                    return resposta({"ok":True,"ja_enviado":True})
                return resposta({"erro":"Já foi enviada uma observação para este turno."},409)
            if convite["expira"] <= agora:
                return invalido()
            pessoa = c.execute("SELECT nome FROM rapido_lotes WHERE link_id=? AND turno=? ORDER BY enviado LIMIT 1",args).fetchone()
            if pessoa is None:
                return resposta({"erro":"Envie as anotações deste turno primeiro."},409)
            c.execute("INSERT INTO rapido_relatorios VALUES (?,?,?,?,?)",(*args,pessoa["nome"],obs.strip(),agora))
        return resposta({"ok":True},201)

    @app.post("/api/registro-rapido/enviar")
    def rapido_enviar():
        j = corpo()
        nome, rua = texto(j.get("nome"), 80), texto(j.get("rua"), 150)
        lote, linhas, turno = j.get("lote"), j.get("linhas"), j.get("turno")
        if not rua or not isinstance(lote, str) or not LOTE.fullmatch(lote) or not isinstance(turno,str) or not LOTE.fullmatch(turno) or not isinstance(linhas,list) or not 1 <= len(linhas) <= MAX_LINHAS:
            return resposta({"erro": "Confira o nome, a rua e as casas anotadas."}, 400)
        com_resultado = []
        numeros = set()
        for v in linhas:
            if not isinstance(v, dict):
                return resposta({"erro": "Confira o número e o resultado de cada casa."}, 400)
            n, res, quando = texto(v.get("numero"), 11).upper(), v.get("resultado"), v.get("quando")
            if not NUMERO.fullmatch(n) or res not in ("nc", "atendeu", "nao_visitar") or type(quando) not in (int, float) or not 0 < quando < 1e13:
                return resposta({"erro": "Confira o número e o resultado de cada casa."}, 400)
            if n in numeros:
                return resposta({"erro": "O número " + n + " aparece mais de uma vez. Corrija antes de enviar."}, 400)
            numeros.add(n)
            com_resultado.append((n,res,quando/1000))
        agora = time.time()
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            l = link(c, agora, aceitar_expirado=True, aceitar_encerrado=True)
            if not l:
                return invalido()
            anterior_lote=c.execute("SELECT turno,rua_chave FROM rapido_lotes WHERE link_id=? AND lote=?", (l["id"],lote)).fetchone()
            if anterior_lote:
                if l["revogado"]:
                    gravadas=[(r["numero"],r["resultado"]) for r in c.execute("""SELECT v.numero,
                          CASE WHEN sv.ordem IS NULL THEN v.resultado ELSE 'nao_visitar' END AS resultado
                      FROM rapido_linhas v LEFT JOIN rapido_sem_visita sv ON (sv.link_id,sv.lote,sv.ordem)=(v.link_id,v.lote,v.ordem)
                      WHERE v.link_id=? AND v.lote=? ORDER BY v.ordem""",(l["id"],lote))]
                    if (anterior_lote["turno"]!=turno or anterior_lote["rua_chave"]!=normal_rua(rua) or
                            gravadas!=[(n,res) for n,res,_ in com_resultado]):
                        return resposta({"erro":"O link foi encerrado com uma versão diferente. As anotações continuam neste celular."},409)
                return resposta({"ok": True, "ja_enviado": True})
            if l["revogado"] or l["expira"] <= agora:
                return invalido()
            nome = l["destinatario"] or nome
            if not nome:
                return resposta({"erro": "Informe teu nome."}, 400)
            if c.execute("SELECT COUNT(*) FROM rapido_lotes WHERE link_id=?", (l["id"],)).fetchone()[0] >= 300:
                return resposta({"erro": "Este link atingiu o limite. Peça outro ao responsável."}, 429)
            rua_chave = "".join(x for x in unicodedata.normalize("NFD", rua) if not unicodedata.combining(x)).lower()
            gravar = []
            pedidos = []
            for i, (n, res, quando) in enumerate(com_resultado):
                anterior = c.execute("""SELECT v.resultado, v.tentativa FROM rapido_lotes x
                    JOIN rapido_linhas v ON v.link_id=x.link_id AND v.lote=x.lote
                    WHERE x.link_id=? AND x.turno=? AND x.rua_chave=? AND v.numero=?
                    ORDER BY v.tentativa DESC LIMIT 1""", (l["id"],turno,rua_chave,n)).fetchone()
                if anterior and (anterior["resultado"] != "nc" or anterior["tentativa"] >= 4 or j.get("retorno") is not True):
                    return resposta({"erro": "A casa " + n + " já foi anotada. Use Tentar de novo para uma nova tentativa."}, 409)
                if anterior is None and j.get("retorno") is True:
                    return resposta({"erro": "Esta casa não tem tentativa anterior."}, 409)
                tentativa = anterior["tentativa"]+1 if anterior else 1
                if res == "nao_visitar":
                    pedidos.append((l["id"],lote,i))
                gravar.append((l["id"],lote,i,n,"atendeu" if res == "nao_visitar" else res,min(agora,max(l["criado"],quando)),tentativa))
            c.execute("INSERT INTO rapido_lotes VALUES (?,?,?,?,?,?,?)", (l["id"],lote,nome,rua,rua_chave,turno,agora))
            c.executemany("INSERT INTO rapido_linhas VALUES (?,?,?,?,?,?,?)", gravar)
            c.execute("DELETE FROM rapido_rascunhos WHERE link_id=? AND turno=? AND lote=?",(l["id"],turno,lote))
            c.executemany("INSERT INTO rapido_sem_visita VALUES (?,?,?)", pedidos)
        return resposta({"ok": True}, 201)
