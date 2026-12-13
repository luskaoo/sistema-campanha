import getpass
import hashlib
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
import time
import unicodedata
from collections import Counter
from contextlib import closing
from datetime import date, timedelta
from functools import wraps

from flask import Flask, g, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

mimetypes.add_type("application/manifest+json", ".webmanifest")
app = Flask(__name__, static_folder="static", static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 20_000  # um registro real tem poucos KB; pedido maior é recusado (413)
DB = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "dados.db"))
# endereço que vai nos convites (em produção: https://anotar.fgc.app.br). Vazio: o navegador usa o endereço que está aberto.
# Nunca vem do cabeçalho Host, que quem faz o pedido escolhe.
PUBLIC_URL = os.environ.get("ANOTAR_PUBLIC_URL", "").strip().rstrip("/")

# "nome" é o publicador logado (registros antigos têm até 3 nomes, um por linha); "visita" é o número da tentativa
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
    aparelho TEXT,
    usuario_id INTEGER,
    hora TEXT NOT NULL DEFAULT '',
    complemento TEXT NOT NULL DEFAULT '',
    publicador_id INTEGER,
    digitado_por INTEGER,
    resultado TEXT NOT NULL DEFAULT '',
    acomp_id INTEGER,
    grupo INTEGER,
    criado TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)"""

# chave_nome: nome sem acento nem maiúscula, é por ele que a pessoa entra
SCHEMA_CONTAS = (
    """CREATE TABLE IF NOT EXISTS usuarios (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nome TEXT NOT NULL,
        chave_nome TEXT NOT NULL UNIQUE,
        telefone TEXT NOT NULL DEFAULT '',
        senha TEXT NOT NULL,
        tipo TEXT NOT NULL,
        erros INTEGER NOT NULL DEFAULT 0,
        ultimo_erro REAL NOT NULL DEFAULT 0
    )""",
    "CREATE TABLE IF NOT EXISTS sessoes (token TEXT PRIMARY KEY, usuario_id INTEGER NOT NULL, expira REAL NOT NULL)",
    # convite de cadastro: só o hash do token é guardado; usado=1 depois de virar conta
    """CREATE TABLE IF NOT EXISTS convites (
        token TEXT PRIMARY KEY,
        nome TEXT NOT NULL,
        tipo TEXT NOT NULL,
        criado_por INTEGER NOT NULL,
        expira REAL NOT NULL,
        usado INTEGER NOT NULL DEFAULT 0
    )""",
    # publicador que anota no papel e não usa o app; usuario_id é preenchido se um dia ganhar conta
    """CREATE TABLE IF NOT EXISTS publicadores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nome TEXT NOT NULL,
        chave_nome TEXT NOT NULL UNIQUE,
        usuario_id INTEGER,
        criado_por INTEGER NOT NULL
    )""",
    # local = rua|número|unidade, vazio quando não dá para identificar a casa; estado: ativo, encerrado, nao_visitar
    """CREATE TABLE IF NOT EXISTS acompanhamentos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        local TEXT NOT NULL,
        endereco TEXT NOT NULL,
        numero TEXT NOT NULL,
        complemento TEXT NOT NULL DEFAULT '',
        tipo TEXT NOT NULL,
        estado TEXT NOT NULL DEFAULT 'ativo',
        responsavel_id INTEGER NOT NULL,
        contato TEXT NOT NULL DEFAULT '',
        telefone TEXT NOT NULL DEFAULT '',
        dia TEXT NOT NULL DEFAULT '',
        hora TEXT NOT NULL DEFAULT ''
    )""",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_acomp_local ON acompanhamentos(local) WHERE estado='ativo' AND local<>''",
    """CREATE TABLE IF NOT EXISTS historico (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        acomp_id INTEGER NOT NULL,
        quando REAL NOT NULL,
        autor TEXT NOT NULL,
        texto TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS transferencias (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        acomp_id INTEGER NOT NULL,
        de INTEGER NOT NULL,
        para INTEGER NOT NULL,
        estado TEXT NOT NULL DEFAULT 'pendente'
    )""",
    "CREATE UNIQUE INDEX IF NOT EXISTS ix_transf_pendente ON transferencias(acomp_id) WHERE estado='pendente'",
    # o que mudou em cada registro corrigido, quem corrigiu e quando
    "CREATE TABLE IF NOT EXISTS correcoes (id INTEGER PRIMARY KEY AUTOINCREMENT, visita_id INTEGER NOT NULL, quando REAL NOT NULL, autor TEXT NOT NULL, texto TEXT NOT NULL)",
    # permissão explícita para ver (não mexer) uma ficha
    "CREATE TABLE IF NOT EXISTS acessos (acomp_id INTEGER NOT NULL, usuario_id INTEGER NOT NULL, PRIMARY KEY (acomp_id, usuario_id))",
)
TIPOS = ("master", "dirigente", "publicador")
MAX_ERROS, BLOQUEIO = 5, 15 * 60  # senha de 4 números: sem trava, dá para testar todas
SESSAO = 90 * 24 * 3600
CONVITE = 48 * 3600
PODE_CONVIDAR = {"master": ("publicador", "dirigente"), "dirigente": ("publicador",)}  # master nunca sai de convite


def db():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.execute(SCHEMA)
    for tabela in SCHEMA_CONTAS:
        c.execute(tabela)
    cols = {r[1] for r in c.execute("PRAGMA table_info(visitas)")}
    for col, tipo in (("chave", "TEXT"), ("visita", "INTEGER"), ("aparelho", "TEXT"), ("usuario_id", "INTEGER"), ("hora", "TEXT NOT NULL DEFAULT ''"), ("complemento", "TEXT NOT NULL DEFAULT ''"), ("publicador_id", "INTEGER"), ("digitado_por", "INTEGER"), ("resultado", "TEXT NOT NULL DEFAULT ''"), ("acomp_id", "INTEGER"), ("grupo", "INTEGER")):  # bancos criados antes dessas colunas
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


def validar(j, nome, sem_hora=False):
    """Confere o corpo do pedido. Devolve (valores prontos para o banco, None) ou (None, mensagem de erro)."""
    campos = {k: str(j.get(k, "")).strip() for k in ("data", "hora", "endereco", "numero", "obs")}
    try:
        dia = date.fromisoformat(campos["data"])
    except ValueError:
        return None, "Data inválida."
    if dia > date.today() + timedelta(days=1):  # +1 dia: tolera o fuso horário do servidor
        return None, "A data não pode ser no futuro."
    # registro guardado offline pela versão antiga (tem "nomes") não tinha hora: aceita para não se perder
    if not (campos["hora"] == "" and ("nomes" in j or sem_hora)) and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", campos["hora"], re.ASCII):
        return None, "Informe a hora da tentativa."
    if not campos["endereco"] or not campos["numero"]:
        return None, "Preencha endereço e número."
    if campos["numero"] != "S/N" and not re.fullmatch(r"\d{1,8}", campos["numero"], re.ASCII):
        return None, "Número inválido: use só números ou marque Sem número."
    if not isinstance(j.get("falou"), bool):
        return None, "Marque se conseguiu falar com o morador."
    if len(campos["endereco"]) > 160 or len(campos["obs"]) > 1000:
        return None, "Algum campo está longo demais."
    complemento = " ".join(str(j.get("complemento") or "").split())  # opcional: envio antigo vem sem
    if len(complemento) > 60:
        return None, "Complemento longo demais."
    return (
        campos["data"],
        nome,
        rua_limpa(campos["endereco"]),
        campos["numero"],
        int(j["falou"]),
        campos["obs"],
        None,  # número da tentativa: quem dá é o servidor, ao gravar (o que vier no pedido é ignorado)
        campos["hora"],
        complemento,
    ), None


def chave_nome(nome):
    """'  JOÃO da  Silva ' e 'joao da silva' são a mesma pessoa."""
    plano = unicodedata.normalize("NFD", " ".join(nome.split()).casefold())
    return "".join(ch for ch in plano if unicodedata.category(ch) != "Mn")


def senha_valida(senha):
    return isinstance(senha, str) and re.fullmatch(r"\d{4}", senha, re.ASCII) is not None


def senha_forte(senha):
    """Exigida de master: 8 ou mais caracteres, com letras e números."""
    return isinstance(senha, str) and 8 <= len(senha) <= 64 and any(c.isalpha() for c in senha) and any(c.isdigit() for c in senha)


SENHA_FRACA = "Senha de master: pelo menos 8 caracteres, com letras e números."


def resumo(token):
    return hashlib.sha256(token.encode()).hexdigest()  # o banco não guarda o token em si


def corpo():
    j = request.get_json(silent=True)  # só aceita JSON: formulário de outro site não passa
    return j if isinstance(j, dict) else {}


def exige(*tipos):
    """Só deixa passar quem está logado e, se informado, é de um dos tipos."""
    def decorar(f):
        @wraps(f)
        def rota(*a, **k):
            with closing(db()) as c:
                g.eu = c.execute(
                    "SELECT u.id, u.nome, u.tipo FROM sessoes s JOIN usuarios u ON u.id = s.usuario_id WHERE s.token=? AND s.expira>?",
                    (resumo(request.cookies.get("sessao", "")), time.time()),
                ).fetchone()
            if not g.eu:
                return jsonify(erro="Entre com seu nome e senha."), 401
            if tipos and g.eu["tipo"] not in tipos:
                return jsonify(erro="Sua conta não tem acesso a isso."), 403
            return f(*a, **k)
        return rota
    return decorar


@app.post("/api/entrar")
def entrar():
    j, agora = corpo(), time.time()
    with closing(db()) as c, c:
        u = c.execute("SELECT * FROM usuarios WHERE chave_nome=?", (chave_nome(str(j.get("nome") or "")),)).fetchone()
        if u:  # a tentativa é contada antes de conferir: pedidos ao mesmo tempo não furam a trava
            livre = c.execute(
                "UPDATE usuarios SET erros=erros+1, ultimo_erro=? WHERE id=? AND (erros<? OR ultimo_erro<?)",
                (agora, u["id"], MAX_ERROS, agora - BLOQUEIO),
            ).rowcount
            c.commit()
            if not livre:
                return jsonify(erro="Muitas tentativas. Espere 15 minutos ou peça uma senha nova ao master."), 429
        if not u or not check_password_hash(u["senha"], str(j.get("senha") or "")):
            return jsonify(erro="Nome ou senha não conferem."), 401
        c.execute("UPDATE usuarios SET erros=0 WHERE id=?", (u["id"],))
    # master ainda com PIN: a tela lembra de trocar, sem forçar nem bloquear o acesso
    return abrir_sessao(u, **({"fraca": True} if u["tipo"] == "master" and senha_valida(j.get("senha")) else {}))


def abrir_sessao(u, **extra):
    """Resposta de quem acabou de entrar: dados da conta e o cookie da sessão."""
    token, agora = secrets.token_urlsafe(32), time.time()
    with closing(db()) as c, c:
        c.execute("DELETE FROM sessoes WHERE expira<?", (agora,))
        c.execute("INSERT INTO sessoes VALUES (?,?,?)", (resumo(token), u["id"], agora + SESSAO))
    resp = jsonify(id=u["id"], nome=u["nome"], tipo=u["tipo"], **extra)
    https = request.is_secure or request.headers.get("X-Forwarded-Proto") == "https"  # o PythonAnywhere recebe o HTTPS no proxy
    resp.set_cookie("sessao", token, max_age=SESSAO, httponly=True, samesite="Lax", secure=https)
    return resp


@app.post("/api/sair")
def sair():
    with closing(db()) as c, c:
        c.execute("DELETE FROM sessoes WHERE token=?", (resumo(request.cookies.get("sessao", "")),))
    resp = jsonify(ok=True)
    resp.delete_cookie("sessao")
    return resp


@app.get("/api/eu")
@exige()
def eu():
    return jsonify(dict(g.eu))


@app.get("/api/usuarios")
@exige("master")
def usuarios():
    with closing(db()) as c:
        return jsonify([dict(r) for r in c.execute("SELECT id, nome, telefone, tipo FROM usuarios ORDER BY chave_nome")])


def inserir_usuario(c, nome, telefone, senha_hash, tipo):
    """Cria a conta na transação de quem chama; IntegrityError se o nome já existe."""
    uid = c.execute(
        "INSERT INTO usuarios (nome, chave_nome, telefone, senha, tipo) VALUES (?,?,?,?,?)",
        (titulo_limpo(nome), chave_nome(nome), telefone, senha_hash, tipo),
    ).lastrowid
    return {"id": uid, "nome": titulo_limpo(nome), "tipo": tipo}


def salvar_usuario(nome, telefone, senha, tipo):
    """Devolve a conta criada, ou None se já existe alguém com esse nome."""
    try:
        with closing(db()) as c, c:
            return inserir_usuario(c, nome, telefone, generate_password_hash(senha), tipo)
    except sqlite3.IntegrityError:
        return None


# contas novas só nascem de convite (ou de "python app.py master" no servidor)
@app.post("/api/convites")
@exige("master", "dirigente")
def convidar():
    j = corpo()
    nome, tipo = " ".join(str(j.get("nome") or "").split()), j.get("tipo")
    if not 2 <= len(nome) <= 80:
        return jsonify(erro="Digite o nome (até 80 letras)."), 400
    if tipo not in PODE_CONVIDAR[g.eu["tipo"]]:
        return jsonify(erro="Sua conta não pode convidar esse perfil."), 403
    token, agora = secrets.token_urlsafe(32), time.time()
    with closing(db()) as c, c:
        if c.execute("SELECT 1 FROM usuarios WHERE chave_nome=?", (chave_nome(nome),)).fetchone():
            return jsonify(erro="Já existe um usuário com esse nome."), 409
        c.execute("DELETE FROM convites WHERE expira<?", (agora,))
        c.execute(
            "INSERT INTO convites (token, nome, tipo, criado_por, expira) VALUES (?,?,?,?,?)",
            (resumo(token), titulo_limpo(nome), tipo, g.eu["id"], agora + CONVITE),
        )
    link = f"{PUBLIC_URL}/#convite={token}" if PUBLIC_URL else ""
    return jsonify(token=token, nome=titulo_limpo(nome), link=link), 201


CONVITE_INVALIDO = "Esse convite venceu, já foi usado ou não existe. Peça um novo."


def convite_valido(c, token):
    """O convite ainda não usado nem vencido, de alguém que continua podendo convidar aquele perfil."""
    r = c.execute(
        "SELECT v.nome, v.tipo, u.tipo AS de FROM convites v JOIN usuarios u ON u.id = v.criado_por WHERE v.token=? AND v.usado=0 AND v.expira>?",
        (resumo(token), time.time()),
    ).fetchone()
    return r if r and r["tipo"] in PODE_CONVIDAR.get(r["de"], ()) else None


@app.post("/api/convite/consultar")
def consultar_convite():
    with closing(db()) as c:
        convite = convite_valido(c, str(corpo().get("token") or ""))
    return jsonify(nome=convite["nome"]) if convite else (jsonify(erro=CONVITE_INVALIDO), 410)


@app.post("/api/convite/aceitar")
def aceitar_convite():
    j = corpo()
    token, senha = str(j.get("token") or ""), j.get("senha")
    with closing(db()) as c:
        if not convite_valido(c, token):
            return jsonify(erro=CONVITE_INVALIDO), 410
    if not senha_valida(senha):
        return jsonify(erro="A senha precisa ter 4 números."), 400
    if j.get("confirmacao") != senha:
        return jsonify(erro="As senhas não são iguais."), 400
    senha_hash = generate_password_hash(senha)  # lento: fora da transação
    try:
        with closing(db()) as c, c:  # consumir e criar valem juntos, ou nenhum vale
            c.execute("BEGIN IMMEDIATE")  # trava a escrita: o segundo pedido ao mesmo tempo já encontra o convite usado
            convite = convite_valido(c, token)
            if not convite:
                return jsonify(erro=CONVITE_INVALIDO), 410
            c.execute("UPDATE convites SET usado=1 WHERE token=?", (resumo(token),))
            u = inserir_usuario(c, convite["nome"], "", senha_hash, convite["tipo"])  # nome e perfil vêm do convite salvo
    except sqlite3.IntegrityError:
        return jsonify(erro="Já existe uma conta com esse nome. Peça um convite com outro nome."), 409
    return abrir_sessao(u), 201


@app.put("/api/usuarios/<int:uid>/senha")
@exige("master")
def trocar_senha(uid):
    j = corpo()
    senha = j.get("senha")
    with closing(db()) as c, c:
        u = c.execute("SELECT tipo, senha FROM usuarios WHERE id=?", (uid,)).fetchone()
        if not u:
            return jsonify(erro="Usuário não encontrado."), 404
        if u["tipo"] == "master" and not senha_forte(senha):
            return jsonify(erro=SENHA_FRACA), 400
        if u["tipo"] != "master" and not senha_valida(senha):
            return jsonify(erro="A senha precisa ter 4 números."), 400
        if uid == g.eu["id"]:  # a própria senha: quem pega o aparelho aberto não troca
            if muitos_envios(f"senha {uid}", 5):
                return jsonify(erro="Muitas tentativas. Aguarde um minuto."), 429
            if not check_password_hash(u["senha"], str(j.get("atual") or "")):
                return jsonify(erro="A senha atual não confere."), 400
        c.execute("UPDATE usuarios SET senha=?, erros=0 WHERE id=?", (generate_password_hash(senha), uid))
        # quem estava logado com a senha antiga sai (menos o aparelho de quem está trocando)
        c.execute("DELETE FROM sessoes WHERE usuario_id=? AND token<>?", (uid, resumo(request.cookies.get("sessao", ""))))
    return jsonify(ok=True)


@app.put("/api/usuarios/<int:uid>/tipo")
@exige("master")
def trocar_tipo(uid):
    tipo = corpo().get("tipo")
    if tipo not in TIPOS:
        return jsonify(erro="Escolha o tipo de conta."), 400
    if uid == g.eu["id"]:  # assim sempre sobra pelo menos um master
        return jsonify(erro="Você não pode mudar o seu próprio tipo."), 403
    with closing(db()) as c, c:
        if not c.execute("UPDATE usuarios SET tipo=? WHERE id=?", (tipo, uid)).rowcount:
            return jsonify(erro="Usuário não encontrado."), 404
    return jsonify(ok=True)


@app.delete("/api/usuarios/<int:uid>")
@exige("master")
def excluir_usuario(uid):
    if uid == g.eu["id"]:  # assim sempre sobra pelo menos um master
        return jsonify(erro="Você não pode excluir a sua própria conta."), 403
    with closing(db()) as c, c:
        n = c.execute("SELECT COUNT(*) FROM acompanhamentos WHERE responsavel_id=? AND estado='ativo'", (uid,)).fetchone()[0]
        if n:  # ficha sem responsável ninguém vê: primeiro a pessoa transfere ou encerra
            return jsonify(erro=f"Essa conta responde por {n} acompanhamento(s). Transfira ou encerre antes de excluir."), 409
        c.execute("UPDATE transferencias SET estado='cancelada' WHERE para=? AND estado='pendente'", (uid,))
        c.execute("DELETE FROM acessos WHERE usuario_id=?", (uid,))
        c.execute("UPDATE publicadores SET usuario_id=NULL WHERE usuario_id=?", (uid,))
        if not c.execute("DELETE FROM usuarios WHERE id=?", (uid,)).rowcount:
            return jsonify(erro="Usuário não encontrado."), 404
        c.execute("DELETE FROM sessoes WHERE usuario_id=?", (uid,))  # os registros feitos continuam na lista
    return jsonify(ok=True)


def criar_master():
    """python app.py master: cria o primeiro master, ou troca a senha se o nome já existe."""
    nome = " ".join(input("Nome do master: ").split())
    senha = getpass.getpass("Senha (8+ caracteres, letras e números; não aparece ao digitar): ")
    if len(nome) < 2 or len(nome) > 80 or not senha_forte(senha):
        sys.exit("Nada feito. " + SENHA_FRACA)
    if not salvar_usuario(nome, "", senha, "master"):
        with closing(db()) as c, c:
            c.execute("UPDATE usuarios SET senha=?, tipo='master', erros=0 WHERE chave_nome=?", (generate_password_hash(senha), chave_nome(nome)))
    print("Pronto. Entre no site com esse nome e senha.")


@app.get("/")
def home():
    return app.send_static_file("index.html")


COLUNAS = "id, data, nome, endereco, numero, falou, obs, visita, hora, complemento, usuario_id, publicador_id, digitado_por, acomp_id, resultado, grupo"
# registro sem conta atual (antigo, ou de conta excluída): só o nome gravado identifica quem fez
SEM_CONTA = "(publicador_id IS NULL AND (usuario_id IS NULL OR usuario_id NOT IN (SELECT id FROM usuarios)))"
# visitas feitas pela conta: as dela e as lançadas em papel quando ela ainda não usava o app
DA_CONTA = "usuario_id=? OR publicador_id IN (SELECT id FROM publicadores WHERE usuario_id=?)"


def plano(txt):
    """Forma de comparar textos: sem acento, maiúscula, vírgula ou ponto; Avenida e Av. são iguais."""
    return chave_nome(re.sub(r"[.,]", " ", re.sub(r"\bavenida\b", "av", txt, flags=re.I)))


def filtros(a):
    """WHERE da lista geral a partir da URL: q (rua/número), de, ate, publicador e falou. ValueError se inválido."""
    onde, args = [], []
    q = plano(a.get("q", "")[:160])
    if q:
        onde.append("instr(plano(endereco || ' ' || numero), ?) > 0")
        args.append(q)
    de, ate = a.get("de", ""), a.get("ate", "")
    for d in (de, ate):
        if d:
            date.fromisoformat(d)
    if de and not ate:  # só a primeira data: aquele dia
        ate = de
    if de:
        onde.append("data >= ?")
        args.append(de)
    if ate:
        onde.append("data <= ?")
        args.append(ate)
    tipo, _, valor = a.get("publicador", "").partition(":")
    if tipo == "id":
        onde.append(DA_CONTA)
        args += [int(valor)] * 2
    elif tipo == "pub":
        onde.append("publicador_id = ?")
        args.append(int(valor))
    elif tipo == "nome":
        onde.append(SEM_CONTA + " AND tem_nome(nome, ?)")
        args.append(valor)
    elif tipo:
        raise ValueError(tipo)
    if a.get("falou") in ("sim", "nao"):
        onde.append("falou = ?")
        args.append(int(a["falou"] == "sim"))
    return onde, args


def onde_sql(partes):
    return " WHERE " + " AND ".join(f"({p})" for p in partes) if partes else ""


def chave_local(r, com_unidades):
    """Visitas do mesmo card. Sem número ou unidade duvidosa não se juntam sozinhas: só pelo "Nova tentativa" (grupo)."""
    local = local_de(r["endereco"], r["numero"], r["complemento"])
    if local and (unidade(r["complemento"]) or (not r["complemento"].strip() and local not in com_unidades)):
        return local
    return f"v{r['grupo'] or r['id']}"


def numeros_com_unidade(rows):
    """Locais "rua|número|" que têm apartamentos: neles, visita sem complemento é duvidosa."""
    return {local_de(r["endereco"], r["numero"], "") for r in rows if unidade(r["complemento"])}


ordem = lambda r: (r["data"], r["hora"], r["id"])


@app.get("/api/visitas")
@exige()
def listar():
    meu = "aparelho" in request.args
    mais = False
    with closing(db()) as c:
        c.create_function("plano", 1, plano, deterministic=True)
        c.create_function("tem_nome", 2, lambda nomes, n: any(chave_nome(x) == n for x in nomes.split("\n")), deterministic=True)
        if meu:  # os da conta, mais os antigos (sem conta) que saíram deste aparelho
            onde = [DA_CONTA + " OR (usuario_id IS NULL AND publicador_id IS NULL AND aparelho<>'' AND aparelho=?)"]
            args = [g.eu["id"], g.eu["id"], request.args.get("aparelho", "")[:64]]
            # dias do mais novo para o mais antigo; dentro do dia, do primeiro ao último feito
            rows = c.execute(f"SELECT {COLUNAS} FROM visitas{onde_sql(onde)} ORDER BY data DESC, hora ASC, id ASC", args).fetchall()
        else:  # lista geral, uma página por vez: ?antes=data|hora|id é o último item que a tela já tem
            try:
                onde, args = filtros(request.args)
                antes = request.args.get("antes", "")
                if antes:
                    d, h, i = antes.split("|")
                    cursor = [d, h, int(i)]
            except ValueError:
                return jsonify(erro="Filtro inválido."), 400
            limite = min(max(request.args.get("limite", 50, type=int), 1), 100)
            partes, valores = (onde + ["(data, hora, id) < (?,?,?)"], args + cursor) if antes else (onde, args)
            rows = c.execute(
                f"SELECT {COLUNAS} FROM visitas{onde_sql(partes)} ORDER BY data DESC, hora DESC, id DESC LIMIT ?", (*valores, limite + 1)
            ).fetchall()
            mais, rows = len(rows) > limite, rows[:limite]
        total, atendidos = c.execute(f"SELECT COUNT(*), COALESCE(SUM(falou), 0) FROM visitas{onde_sql(onde)}", args).fetchone()
    responsaveis = g.eu["tipo"] in ("master", "dirigente")
    with closing(db()) as c:
        nomes = {r["id"]: r["nome"] for r in c.execute("SELECT id, nome FROM usuarios")}
        meus_pubs = {r["id"] for r in c.execute("SELECT id FROM publicadores WHERE usuario_id=?", (g.eu["id"],))}
        fichas = c.execute("SELECT id, local, estado FROM acompanhamentos WHERE estado<>'encerrado'").fetchall()
        libero = {r[0] for r in c.execute("SELECT acomp_id FROM acessos WHERE usuario_id=? UNION SELECT id FROM acompanhamentos WHERE responsavel_id=?", (g.eu["id"], g.eu["id"]))}
    marcados = {e: ({f["id"] for f in fichas if f["estado"] == e}, {f["local"] for f in fichas if f["estado"] == e and f["local"]}) for e in ("ativo", "nao_visitar")}

    def item(r):
        autor = meu or r["usuario_id"] == g.eu["id"] or r["publicador_id"] in meus_pubs
        # visita de um acompanhamento: observações só para quem fez, responde ou recebeu acesso
        ve_obs = autor or (r["acomp_id"] in libero if r["acomp_id"] else responsaveis)
        local = local_de(r["endereco"], r["numero"], r["complemento"])
        tem = lambda e: r["acomp_id"] in marcados[e][0] or local in marcados[e][1]
        digitou = r["digitado_por"]
        em_nome = digitou and (r["publicador_id"] or digitou != r["usuario_id"])
        return {
            "id": r["id"],
            "data": r["data"],
            "nomes": [titulo_limpo(n) for n in r["nome"].split("\n")],  # também arruma registros antigos
            "endereco": rua_limpa(r["endereco"]),  # também arruma registros antigos
            "numero": r["numero"],
            "falou": bool(r["falou"]),
            "obs": r["obs"] if ve_obs else "",
            "visita": r["visita"],
            "hora": r["hora"],
            "complemento": r["complemento"],
            "acompanhado": tem("ativo"),
            "nao_visitar": tem("nao_visitar"),
            "digitado_por": nomes.get(digitou, "conta excluída") if em_nome and (responsaveis or autor or digitou == g.eu["id"]) else "",
        }

    if request.args.get("agrupar"):
        return cards(meu, item)
    resp = jsonify([item(r) for r in rows])
    # totais reais do que foi filtrado, mesmo com a lista em páginas
    resp.headers["X-Total"], resp.headers["X-Atendidos"], resp.headers["X-Mais"] = str(total), str(atendidos), str(int(mais))
    return resp


def cards(meu, item):
    """shortcut: lê todas as visitas a cada pedido; serve para alguns milhares. Se crescer, gravar a chave do local numa coluna."""
    a = request.args
    with closing(db()) as c:
        c.create_function("plano", 1, plano, deterministic=True)
        c.create_function("tem_nome", 2, lambda nomes, n: any(chave_nome(x) == n for x in nomes.split("\n")), deterministic=True)
        todas = c.execute(f"SELECT {COLUNAS} FROM visitas").fetchall()
        if meu:
            onde, args = [DA_CONTA + " OR (usuario_id IS NULL AND publicador_id IS NULL AND aparelho<>'' AND aparelho=?)"], [g.eu["id"], g.eu["id"], a.get("aparelho", "")[:64]]
            antes = ""
        else:
            try:  # "Atendido/Não atendido" vale para o resultado mais recente do local, por isso fica de fora do SQL
                onde, args = filtros({k: v for k, v in a.items() if k != "falou"})
                antes = a.get("antes", "")
                if antes:
                    d, h, i = antes.split("|")
                    antes = (d, h, int(i))
            except ValueError:
                return jsonify(erro="Filtro inválido."), 400
        servem = {r["id"] for r in c.execute(f"SELECT id FROM visitas{onde_sql(onde)}", args)}
        meus_pubs = {r["id"] for r in c.execute("SELECT id FROM publicadores WHERE usuario_id=?", (g.eu["id"],))}
        fichas = c.execute("SELECT id, local FROM acompanhamentos WHERE estado='ativo' AND responsavel_id=?", (g.eu["id"],)).fetchall()
        correcoes = {}
        for x in c.execute("SELECT visita_id, quando, autor, texto FROM correcoes ORDER BY id"):
            correcoes.setdefault(x["visita_id"], []).append({"quando": x["quando"], "autor": x["autor"], "texto": x["texto"]})

    com_unidades = numeros_com_unidade(todas)
    grupos = {}
    for r in sorted(todas, key=ordem):
        grupos.setdefault(chave_local(r, com_unidades), []).append(r)
    hoje_dele = a.get("hoje", "")
    lista = []
    for chave, rows in grupos.items():
        ultima_de_todos = rows[-1]
        if meu:  # em "Meus registros" o card só tem as tentativas da própria pessoa
            rows = [r for r in rows if r["id"] in servem]
        if not rows or not any(r["id"] in servem for r in rows):
            continue
        ultima = rows[-1]
        if not meu and a.get("falou") in ("sim", "nao") and bool(ultima["falou"]) != (a["falou"] == "sim"):
            continue
        lista.append((ordem(ultima), chave, rows, ultima_de_todos))
    lista.sort(key=lambda x: x[0], reverse=True)
    total, tentativas, atendidos = len(lista), sum(len(x[2]) for x in lista), sum(x[2][-1]["falou"] for x in lista)
    mais = False
    if not meu:
        limite = min(max(a.get("limite", 50, type=int), 1), 100)
        if antes:
            lista = [x for x in lista if x[0] < antes]
        mais, lista = len(lista) > limite, lista[:limite]

    saida = []
    for _, chave, rows, ultima_de_todos in lista:
        itens = [{**item(r), **detalhes(r, correcoes, meus_pubs)} for r in rows]
        ultima = itens[-1]
        locais = {local_de(r["endereco"], r["numero"], r["complemento"]) for r in rows} - {""}
        ids = {r["acomp_id"] for r in rows}
        minha_ficha = next((f["id"] for f in fichas if f["id"] in ids or f["local"] in locais), None)
        nao_visitar = any(t["nao_visitar"] for t in itens)
        acompanhado = any(t["acompanhado"] for t in itens)
        e_meu = any(r["usuario_id"] == g.eu["id"] or r["publicador_id"] in meus_pubs for r in rows)
        saida.append({
            **{k: ultima[k] for k in ("id", "data", "hora", "endereco", "numero", "complemento", "falou", "resultado", "nomes", "visita")},
            "chave": chave,
            "tentativas": itens,
            "acompanhado": acompanhado,
            "nao_visitar": nao_visitar,
            "acomp": minha_ficha,
            # o servidor confere de novo no envio: o card pode estar desatualizado
            "pode_tentar": not nao_visitar and (not acompanhado or bool(minha_ficha)) and (e_meu or not ultima_de_todos["falou"]),
            # só diz se o NC continua aberto; quem resolveu e como, não
            "nc_hoje": meu and not nao_visitar and not ultima_de_todos["falou"] and any(r["data"] == hoje_dele for r in rows),
        })
    resp = jsonify(saida)
    resp.headers["X-Total"], resp.headers["X-Tentativas"] = str(total), str(tentativas)
    resp.headers["X-Atendidos"], resp.headers["X-Mais"] = str(atendidos), str(int(mais))
    return resp


def pode_corrigir(c, r, meus_pubs):
    """A própria visita; master e dirigente, também a que digitaram ou a de uma ficha que podem ver."""
    if r["usuario_id"] == g.eu["id"] or r["publicador_id"] in meus_pubs:
        return True
    if g.eu["tipo"] not in ("master", "dirigente"):
        return False
    return bool(ficha_visivel(c, r["acomp_id"])) if r["acomp_id"] else r["digitado_por"] == g.eu["id"]


def detalhes(r, correcoes, meus_pubs):
    """O que cada tentativa do card acrescenta. Sem permissão, só atendido ou não: nunca RE/EB."""
    with closing(db()) as c:
        pode = pode_corrigir(c, r, meus_pubs)
        ve = pode or bool(r["acomp_id"] and ficha_visivel(c, r["acomp_id"])) or (not r["acomp_id"] and g.eu["tipo"] in ("master", "dirigente"))
    return {
        "resultado": (r["resultado"] or ("conversa" if r["falou"] else "nc")) if ve or not r["falou"] else "",
        "pode_corrigir": pode,
        "correcoes": correcoes.get(r["id"], []) if ve else [],
    }


@app.put("/api/visitas/<int:vid>")
@exige()
def corrigir(vid):
    """Corrige uma tentativa, sem criar outra, e deixa escrito o que mudou. Nunca reatribui nem apaga a agenda."""
    j = corpo()
    res = j.get("resultado")
    if res not in RESULTADOS:
        return jsonify(erro="Escolha o resultado da visita."), 400
    j["falou"] = res != "nc"
    with closing(db()) as c, c:
        c.create_function("plano", 1, plano, deterministic=True)
        c.execute("BEGIN IMMEDIATE")
        r = c.execute("SELECT * FROM visitas WHERE id=?", (vid,)).fetchone()
        meus_pubs = {x["id"] for x in c.execute("SELECT id FROM publicadores WHERE usuario_id=?", (g.eu["id"],))}
        if not r or not pode_corrigir(c, r, meus_pubs):
            return jsonify(erro="Registro não encontrado."), 404
        valores, erro = validar(j, r["nome"], sem_hora=not r["hora"])  # ficha de papel continua podendo ficar sem hora
        if erro:
            return jsonify(erro=erro), 400
        v = dict(zip(("data", "nome", "endereco", "numero", "falou", "obs", "visita", "hora", "complemento"), valores))
        v["resultado"], v["visita"] = res, r["visita"]  # o número da tentativa é o original
        antes = {**dict(r), "endereco": rua_limpa(r["endereco"]), "resultado": r["resultado"] or ("conversa" if r["falou"] else "nc")}
        rotulos = {"data": "Data", "hora": "Hora", "endereco": "Endereço", "numero": "Número", "complemento": "Complemento", "resultado": "Resultado", "obs": "Observações"}
        mudou = [k for k in rotulos if v[k] != antes[k]]
        if not mudou:
            return jsonify(ok=True)
        ver = lambda k, x: br(x) if k == "data" else RESULTADOS[x] if k == "resultado" else str(x or "—")
        texto = "; ".join("Observações alteradas" if k == "obs" else f"{rotulos[k]}: {ver(k, antes[k])} → {ver(k, v[k])}" for k in mudou)

        local = local_de(v["endereco"], v["numero"], v["complemento"])
        ficha = c.execute("SELECT * FROM acompanhamentos WHERE id=?", (r["acomp_id"],)).fetchone() if r["acomp_id"] else None
        if not ficha and local:
            ficha = c.execute("SELECT * FROM acompanhamentos WHERE local=? AND estado='ativo'", (local,)).fetchone()
        minha = bool(ficha) and ficha["responsavel_id"] == g.eu["id"]
        mudou_resultado = "resultado" in mudou
        mudou_local = bool({"endereco", "numero", "complemento"} & set(mudou))
        cancelar = mudou_resultado and res == "nao_visitar"
        abrir = mudou_resultado and res in ("re", "eb") and not (ficha and ficha["estado"] == "ativo")
        subir = mudou_resultado and res == "eb" and minha and ficha["tipo"] == "re" and ficha["estado"] == "ativo"
        mover = (
            mudou_local and minha and ficha["id"] == r["acomp_id"]
            and c.execute("SELECT COUNT(*) FROM visitas WHERE acomp_id=?", (ficha["id"],)).fetchone()[0] == 1
            and not c.execute("SELECT 1 FROM acompanhamentos WHERE local=? AND local<>'' AND estado<>'encerrado' AND id<>?", (local, ficha["id"])).fetchone()
        )
        if (mudou_resultado or mudou_local) and (ficha or abrir or cancelar) and j.get("confirmar") is not True:
            efeitos = [t for t, vale in (
                ("os retornos deste endereço serão cancelados", cancelar),
                ("um acompanhamento será aberto, a combinar", abrir),
                ("o acompanhamento passa de RE para EB", subir),
                ("o endereço do acompanhamento também será corrigido", mover),
            ) if vale]
            aviso = "; ".join(efeitos) or "o acompanhamento e a agenda continuam como estão (se precisar, ajuste na ficha)"
            return jsonify(erro=f"Essa correção envolve um acompanhamento: {aviso}. Confirmar?"), 409

        aid = r["acomp_id"]
        if cancelar:
            alvos = {ficha["id"]} if ficha else set()
            if local:
                alvos |= {x["id"] for x in c.execute("SELECT id FROM acompanhamentos WHERE local=? AND estado<>'nao_visitar'", (local,))}
            if not alvos:
                alvos = {abrir_ficha(c, local, v["endereco"], v["numero"], v["complemento"], "re", r["usuario_id"] or g.eu["id"], "nao_visitar")}
            for i in alvos:
                encerrar(c, i, "nao_visitar", "Pediu para não receber visitas (correção). Retornos cancelados.")
            aid = aid or min(alvos)
        elif abrir and not (local and c.execute("SELECT 1 FROM acompanhamentos WHERE local=? AND estado='nao_visitar'", (local,)).fetchone()):
            aid = abrir_ficha(c, local, v["endereco"], v["numero"], v["complemento"], res, r["usuario_id"] or g.eu["id"])
            anotar(c, aid, "Acompanhamento aberto por correção de registro")
        elif subir:
            c.execute("UPDATE acompanhamentos SET tipo='eb' WHERE id=?", (ficha["id"],))
            anotar(c, ficha["id"], "Passou de RE para EB (correção)")
        if mover:
            c.execute("UPDATE acompanhamentos SET local=?, endereco=?, numero=?, complemento=? WHERE id=?", (local, v["endereco"], v["numero"], v["complemento"], ficha["id"]))
        if ficha:
            anotar(c, ficha["id"], f"Visita de {br(r['data'])} corrigida. {texto}")
        v["acomp_id"] = aid
        del v["nome"]
        c.execute(f"UPDATE visitas SET {', '.join(k + '=?' for k in v)} WHERE id=?", (*v.values(), vid))
        c.execute("INSERT INTO correcoes (visita_id, quando, autor, texto) VALUES (?,?,?,?)", (vid, time.time(), g.eu["nome"], texto))
    return jsonify(ok=True)


@app.get("/api/publicadores")
@exige()
def publicadores():
    """Opções do filtro: contas (pelo ID), publicadores sem acesso e nomes gravados em registros antigos."""
    with closing(db()) as c:
        contas = [{"valor": f"id:{r['id']}", "nome": r["nome"]} for r in c.execute("SELECT id, nome FROM usuarios ORDER BY chave_nome")]
        sem = [{"valor": f"pub:{r['id']}", "nome": f"{r['nome']} (sem acesso)"} for r in c.execute("SELECT id, nome FROM publicadores WHERE usuario_id IS NULL ORDER BY chave_nome")]
        antigos = {}
        for r in c.execute("SELECT DISTINCT nome FROM visitas WHERE " + SEM_CONTA):
            for n in r["nome"].split("\n"):
                antigos[chave_nome(n)] = titulo_limpo(n)
    return jsonify(contas + sem + [{"valor": f"nome:{k}", "nome": f"{v} (registros antigos)"} for k, v in sorted(antigos.items()) if k])


@app.get("/api/equipe")
@exige()
def equipe():
    """Nomes para escolher quem fez a visita, quem responde, para quem transferir ou liberar acesso."""
    with closing(db()) as c:
        contas = [dict(r) for r in c.execute("SELECT id, nome, tipo FROM usuarios ORDER BY chave_nome")]
        sem = [dict(r) for r in c.execute("SELECT id, nome FROM publicadores WHERE usuario_id IS NULL ORDER BY chave_nome")] if g.eu["tipo"] != "publicador" else []
    return jsonify(contas=contas, sem_acesso=sem)


@app.post("/api/publicadores")
@exige("master", "dirigente")
def criar_publicador():
    nome = " ".join(str(corpo().get("nome") or "").split())
    if not 2 <= len(nome) <= 80:
        return jsonify(erro="Digite o nome (até 80 letras)."), 400
    with closing(db()) as c, c:
        chave = chave_nome(nome)
        if c.execute("SELECT 1 FROM usuarios WHERE chave_nome=? UNION SELECT 1 FROM publicadores WHERE chave_nome=?", (chave, chave)).fetchone():
            return jsonify(erro="Já existe alguém com esse nome: procure na lista."), 409
        pid = c.execute("INSERT INTO publicadores (nome, chave_nome, criado_por) VALUES (?,?,?)", (titulo_limpo(nome), chave, g.eu["id"])).lastrowid
    return jsonify(id=pid, nome=titulo_limpo(nome)), 201


@app.post("/api/publicadores/<int:pid>/vincular")
@exige("master")
def vincular_publicador(pid):
    """A pessoa passou a usar o app: liga a conta ao cadastro. Nada é reescrito nem transferido."""
    uid = corpo().get("usuario")
    with closing(db()) as c, c:
        if not c.execute("SELECT 1 FROM usuarios WHERE id=?", (uid,)).fetchone():
            return jsonify(erro="Escolha a conta."), 400
        if not c.execute("UPDATE publicadores SET usuario_id=? WHERE id=? AND usuario_id IS NULL", (uid, pid)).rowcount:
            return jsonify(erro="Publicador não encontrado ou já vinculado."), 404
    return jsonify(ok=True)


def unidade(complemento):
    """'Bloco B, Apto. 302' e 'bl b ap 302' são a mesma unidade; ordem ou texto diferente, não."""
    iguais = {"apartamento": "ap", "apto": "ap", "apt": "ap", "bloco": "bl"}
    return " ".join(iguais.get(p, p) for p in re.findall(r"[a-z]+|\d+", chave_nome(complemento)))


@app.post("/api/ultima")  # POST: o endereço não fica no log do servidor
@exige()
def ultima():
    """Última tentativa no mesmo local. Só data, hora e status; na dúvida sobre a unidade, nada."""
    j = corpo()
    rua, numero, comp = (str(j.get(k) or "").strip()[:160] for k in ("endereco", "numero", "complemento"))
    local = local_de(rua, numero, comp)
    if not local:  # sem número não dá para saber qual casa é
        return jsonify({})
    with closing(db()) as c:
        c.create_function("plano", 1, plano, deterministic=True)
        rows = c.execute(
            "SELECT data, hora, falou, complemento FROM visitas WHERE plano(endereco)=? AND ltrim(numero, '0')=? ORDER BY data DESC, hora DESC, id DESC",
            (plano(rua), numero.lstrip("0")),
        ).fetchall()
        fichas = c.execute("SELECT id, estado, responsavel_id FROM acompanhamentos WHERE local=? AND estado<>'encerrado'", (local,)).fetchall()
    resp = {}
    # sem complemento num número que tem unidades: a última tentativa pode ser de qualquer uma delas
    if unidade(comp) or not any(unidade(r["complemento"]) for r in rows):
        r = next((r for r in rows if unidade(r["complemento"]) == unidade(comp)), None)
        if r:
            resp = {"data": r["data"], "hora": r["hora"], "falou": bool(r["falou"])}
    if any(f["estado"] == "nao_visitar" for f in fichas):
        resp["nao_visitar"] = True
    ativa = next((f for f in fichas if f["estado"] == "ativo"), None)
    if ativa:
        resp["acompanhado"] = True
        if ativa["responsavel_id"] == g.eu["id"]:
            resp["meu"] = ativa["id"]
    return jsonify(resp)


@app.get("/api/ruas")
@exige()
def ruas():
    """Ruas já registradas, as mais usadas primeiro: alimentam a sugestão enquanto a pessoa digita."""
    with closing(db()) as c:
        conta = Counter(rua_limpa(r[0]) for r in c.execute("SELECT endereco FROM visitas"))
    return jsonify([r for r, _ in sorted(conta.items(), key=lambda x: (-x[1], x[0]))][:300])


RESULTADOS = {
    "nc": "NC · Não em casa",
    "conversa": "Conversou",
    "re": "RE · Revisitar",
    "eb": "EB · Interesse em estudo bíblico",
    "sem_interesse": "Sem interesse no momento",
    "nao_visitar": "Pediu para não receber visitas",
}
TIPOS_FICHA = {"re": "RE", "eb": "EB (interesse)", "estudo": "Estudo em andamento"}
AVISO_NAO_VISITAR = "O morador pediu para não receber visitas: nenhum retorno foi aberto."


def local_de(rua, numero, complemento):
    """Identifica a casa. Vazio se não dá para ter certeza (sem número)."""
    numero = str(numero).strip()
    if not rua.strip() or not re.fullmatch(r"\d{1,8}", numero, re.ASCII):
        return ""
    return f"{plano(rua)}|{numero.lstrip('0')}|{unidade(complemento)}"


def br(dia, hora=""):
    if not dia:
        return "a combinar"
    return "/".join(reversed(dia.split("-"))) + (f" {hora}" if hora else "")


def ler_compromisso(j, campo_dia="dia", campo_hora="hora"):
    """(dia, hora) do próximo contato: os dois opcionais, mas hora só com dia. ValueError se inválido."""
    dia, hora = (str(j.get(k) or "").strip() for k in (campo_dia, campo_hora))
    if dia:
        date.fromisoformat(dia)
    if hora and (not dia or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", hora, re.ASCII)):
        raise ValueError("compromisso")
    return dia, hora


def ler_contato(j):
    """(nome, telefone) do morador. Só se guarda quando a pessoa concordou."""
    nome, tel = (" ".join(str(j.get(k) or "").split()) for k in ("contato", "contato_tel"))
    if len(nome) > 80 or not re.fullmatch(r"[0-9 ()+-]{0,20}", tel):
        raise ValueError("contato")
    if (nome or tel) and j.get("consentiu") is not True:
        raise ValueError("consentimento")
    return nome, tel


def anotar(c, aid, texto):
    c.execute("INSERT INTO historico (acomp_id, quando, autor, texto) VALUES (?,?,?,?)", (aid, time.time(), g.eu["nome"], texto))


def marcar(c, f, dia, hora):
    """Troca o próximo compromisso, deixando no histórico a data anterior e a nova."""
    if (dia, hora) == (f["dia"], f["hora"]):
        return
    c.execute("UPDATE acompanhamentos SET dia=?, hora=? WHERE id=?", (dia, hora, f["id"]))
    if not dia:
        anotar(c, f["id"], f"Compromisso cancelado (era {br(f['dia'], f['hora'])})")
    else:
        anotar(c, f["id"], f"Reagendado: {br(f['dia'], f['hora'])} → {br(dia, hora)}" if f["dia"] else f"Compromisso marcado: {br(dia, hora)}")


def encerrar(c, aid, estado, texto):
    """Sai da agenda ativa, mas a ficha e o histórico ficam."""
    c.execute("UPDATE acompanhamentos SET estado=?, dia='', hora='' WHERE id=?", (estado, aid))
    c.execute("UPDATE transferencias SET estado='cancelada' WHERE acomp_id=? AND estado='pendente'", (aid,))
    anotar(c, aid, texto)


def abrir_ficha(c, local, rua, numero, comp, tipo, responsavel, estado="ativo"):
    return c.execute(
        "INSERT INTO acompanhamentos (local, endereco, numero, complemento, tipo, estado, responsavel_id) VALUES (?,?,?,?,?,?,?)",
        (local, rua, numero, comp, tipo, estado, responsavel),
    ).lastrowid


def acompanhar(c, j, v, autor_conta, responsavel):
    """Efeito de uma tentativa nos acompanhamentos. Devolve (id da ficha ou None, aviso ou None)."""
    res, local = v["resultado"], local_de(v["endereco"], v["numero"], v["complemento"])
    donos = {g.eu["id"], autor_conta, responsavel}
    f = None
    if type(j.get("acomp")) is int:  # veio da ficha: vale mesmo em casa sem número
        f = c.execute("SELECT * FROM acompanhamentos WHERE id=? AND estado='ativo'", (j["acomp"],)).fetchone()
        if f and f["responsavel_id"] not in donos:
            f = None
    if not f and local:
        f = c.execute("SELECT * FROM acompanhamentos WHERE local=? AND estado='ativo'", (local,)).fetchone()
    quem = f"Tentativa de {v['nome']} em {br(v['data'], v['hora'])}: {RESULTADOS[res]}"
    if v["nome"] != g.eu["nome"]:
        quem += f" (digitada por {g.eu['nome']})"

    if res == "nao_visitar":  # vale para a casa toda, seja de quem for o acompanhamento
        alvos = [f] if f else []
        if local:
            alvos += c.execute("SELECT * FROM acompanhamentos WHERE local=? AND estado<>'nao_visitar' AND id<>?", (local, f["id"] if f else 0)).fetchall()
        for alvo in alvos:
            encerrar(c, alvo["id"], "nao_visitar", quem + ". Retornos cancelados.")
        if alvos:
            return alvos[0]["id"], None
        aid = abrir_ficha(c, local, v["endereco"], v["numero"], v["complemento"], "re", responsavel, "nao_visitar")
        anotar(c, aid, quem)
        return aid, None

    if not f:
        if res not in ("re", "eb"):
            return None, None
        if local and c.execute("SELECT 1 FROM acompanhamentos WHERE local=? AND estado='nao_visitar'", (local,)).fetchone():
            return None, AVISO_NAO_VISITAR
        aid = abrir_ficha(c, local, v["endereco"], v["numero"], v["complemento"], res, responsavel)
        anotar(c, aid, f"Acompanhamento aberto ({TIPOS_FICHA[res]}). {quem}")
        c.execute("UPDATE acompanhamentos SET contato=?, telefone=? WHERE id=?", (*ler_contato(j), aid))
        marcar(c, c.execute("SELECT * FROM acompanhamentos WHERE id=?", (aid,)).fetchone(), *ler_compromisso(j, "proximo_dia", "proximo_hora"))
        return aid, None

    anotar(c, f["id"], quem)
    if f["responsavel_id"] not in donos:  # outra pessoa visitou: fica registrado, sem mexer na ficha
        return f["id"], "Esse endereço já tem acompanhamento com outro publicador." if res in ("re", "eb") else None
    if res == "sem_interesse":
        encerrar(c, f["id"], "encerrado", "Encerrado: sem interesse no momento")
        return f["id"], None
    if res == "eb" and f["tipo"] == "re":
        c.execute("UPDATE acompanhamentos SET tipo='eb' WHERE id=?", (f["id"],))
        anotar(c, f["id"], "Passou de RE para EB (interesse)")
    nome, tel = ler_contato(j)
    if nome or tel:
        c.execute("UPDATE acompanhamentos SET contato=?, telefone=? WHERE id=?", (nome or f["contato"], tel or f["telefone"], f["id"]))
        anotar(c, f["id"], "Contato atualizado")
    dia, hora = ler_compromisso(j, "proximo_dia", "proximo_hora")
    if dia:
        marcar(c, f, dia, hora)
    elif f["dia"] and f["dia"] <= v["data"]:  # o compromisso que havia foi cumprido
        c.execute("UPDATE acompanhamentos SET dia='', hora='' WHERE id=?", (f["id"],))
        anotar(c, f["id"], f"Compromisso de {br(f['dia'], f['hora'])} cumprido")
    return f["id"], None


def resumo_ficha(f, completo=True):
    d = {k: f[k] for k in ("id", "endereco", "numero", "complemento", "dia", "hora")}
    if completo:  # quem ainda não aceitou uma transferência não vê interesse nem contato
        visivel = f["estado"] != "nao_visitar"
        d.update(tipo=f["tipo"], estado=f["estado"], contato=f["contato"] if visivel else "", telefone=f["telefone"] if visivel else "")
    return d


def ficha_visivel(c, aid, agir=False):
    """A ficha, se a pessoa é a responsável (ou, só para ver, tem acesso liberado)."""
    f = c.execute("SELECT * FROM acompanhamentos WHERE id=?", (aid,)).fetchone()
    if f and (f["responsavel_id"] == g.eu["id"] or (not agir and c.execute("SELECT 1 FROM acessos WHERE acomp_id=? AND usuario_id=?", (aid, g.eu["id"])).fetchone())):
        return f
    return None


NAO_ACHOU = "Acompanhamento não encontrado."


@app.get("/api/agenda")
@exige()
def agenda():
    with closing(db()) as c:
        minhas = c.execute("SELECT * FROM acompanhamentos WHERE responsavel_id=? ORDER BY dia, hora, id", (g.eu["id"],)).fetchall()
        outras = c.execute("SELECT a.* FROM acompanhamentos a JOIN acessos x ON x.acomp_id=a.id WHERE x.usuario_id=? ORDER BY a.dia, a.hora", (g.eu["id"],)).fetchall()
        pedidos = c.execute(
            "SELECT t.id AS pedido, u.nome AS de_nome, a.* FROM transferencias t JOIN acompanhamentos a ON a.id=t.acomp_id JOIN usuarios u ON u.id=t.de WHERE t.para=? AND t.estado='pendente'",
            (g.eu["id"],),
        ).fetchall()
    return jsonify(
        minhas=[resumo_ficha(f) for f in minhas],
        compartilhadas=[resumo_ficha(f) for f in outras],
        pedidos=[{**resumo_ficha(p, completo=False), "pedido": p["pedido"], "de": p["de_nome"]} for p in pedidos],
    )


@app.get("/api/acompanhamentos/<int:aid>")
@exige()
def ver_ficha(aid):
    with closing(db()) as c:
        f = ficha_visivel(c, aid)
        if not f:
            return jsonify(erro=NAO_ACHOU), 404
        dono = f["responsavel_id"] == g.eu["id"]
        historico = [dict(r) for r in c.execute("SELECT quando, autor, texto FROM historico WHERE acomp_id=? ORDER BY id DESC", (aid,))]
        pendente = c.execute("SELECT u.nome FROM transferencias t JOIN usuarios u ON u.id=t.para WHERE t.acomp_id=? AND t.estado='pendente'", (aid,)).fetchone()
        acessos = [dict(r) for r in c.execute("SELECT u.id, u.nome FROM acessos x JOIN usuarios u ON u.id=x.usuario_id WHERE x.acomp_id=?", (aid,))] if dono else []
        responsavel = c.execute("SELECT nome FROM usuarios WHERE id=?", (f["responsavel_id"],)).fetchone()
    return jsonify(
        **resumo_ficha(f), dono=dono, historico=historico, acessos=acessos,
        transferindo_para=pendente["nome"] if pendente else "", responsavel=responsavel["nome"] if responsavel else "",
    )


def mexer(aid, agir):
    """Roda `agir(c, ficha, corpo)` numa transação, só para o responsável por uma ficha ativa."""
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        f = ficha_visivel(c, aid, agir=True)
        if not f:
            return jsonify(erro=NAO_ACHOU), 404
        if f["estado"] != "ativo":
            return jsonify(erro="Esse acompanhamento já foi encerrado."), 409
        erro = agir(c, f, corpo())
    return (jsonify(erro=erro), 400) if erro else jsonify(ok=True)


@app.post("/api/acompanhamentos/<int:aid>/agendar")
@exige()
def agendar(aid):
    def agir(c, f, j):
        try:
            marcar(c, f, *ler_compromisso(j))
        except ValueError:
            return "Data ou hora inválida (a hora precisa de um dia)."
    return mexer(aid, agir)


@app.post("/api/acompanhamentos/<int:aid>/estudo")
@exige()
def iniciar_estudo(aid):
    def agir(c, f, j):
        if f["tipo"] != "estudo":
            c.execute("UPDATE acompanhamentos SET tipo='estudo' WHERE id=?", (aid,))
            anotar(c, aid, "Estudo em andamento")
    return mexer(aid, agir)


@app.post("/api/acompanhamentos/<int:aid>/encerrar")
@exige()
def encerrar_ficha(aid):
    def agir(c, f, j):
        motivos = {"sem_interesse": "Encerrado: sem interesse no momento", "outro": "Encerrado pelo responsável", "nao_visitar": "Pediu para não receber visitas. Retornos cancelados."}
        motivo = j.get("motivo")
        if motivo not in motivos:
            return "Escolha o motivo."
        if motivo != "nao_visitar":
            encerrar(c, aid, "encerrado", motivos[motivo])
        else:
            outras = c.execute("SELECT id FROM acompanhamentos WHERE local=? AND local<>'' AND estado<>'nao_visitar' AND id<>?", (f["local"], aid)).fetchall()
            for i in [aid, *(r["id"] for r in outras)]:
                encerrar(c, i, "nao_visitar", motivos[motivo])
    return mexer(aid, agir)


@app.post("/api/acompanhamentos/<int:aid>/transferir")
@exige()
def transferir(aid):
    def agir(c, f, j):
        para = j.get("para")
        if para is None:  # desistiu do pedido
            if c.execute("UPDATE transferencias SET estado='cancelada' WHERE acomp_id=? AND estado='pendente'", (aid,)).rowcount:
                anotar(c, aid, "Pedido de transferência cancelado")
            return
        u = c.execute("SELECT nome FROM usuarios WHERE id=? AND id<>? AND tipo IN ('publicador','dirigente')", (para, g.eu["id"])).fetchone()
        if not u:
            return "Escolha um publicador ou dirigente."
        if c.execute("SELECT 1 FROM transferencias WHERE acomp_id=? AND estado='pendente'", (aid,)).fetchone():
            return "Já existe um pedido esperando resposta."
        c.execute("INSERT INTO transferencias (acomp_id, de, para) VALUES (?,?,?)", (aid, g.eu["id"], para))
        anotar(c, aid, f"Transferência pedida para {u['nome']}")
    return mexer(aid, agir)


@app.post("/api/transferencias/<int:tid>/<decisao>")
@exige()
def responder_transferencia(tid, decisao):
    if decisao not in ("aceitar", "recusar"):
        return jsonify(erro="Resposta inválida."), 400
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        t = c.execute("SELECT * FROM transferencias WHERE id=? AND para=? AND estado='pendente'", (tid, g.eu["id"])).fetchone()
        if not t:
            return jsonify(erro="Esse pedido não está mais disponível."), 404
        aceitou = decisao == "aceitar"
        c.execute("UPDATE transferencias SET estado=? WHERE id=?", ("aceita" if aceitou else "recusada", tid))
        if aceitou:  # a mesma ficha muda de responsável, com o compromisso junto
            c.execute("UPDATE acompanhamentos SET responsavel_id=? WHERE id=?", (g.eu["id"], t["acomp_id"]))
            c.execute("DELETE FROM acessos WHERE acomp_id=?", (t["acomp_id"],))  # o novo responsável decide quem vê
        anotar(c, t["acomp_id"], "Transferência aceita" if aceitou else "Transferência recusada")
    return jsonify(ok=True)


@app.post("/api/acompanhamentos/<int:aid>/acesso")
@exige()
def acesso(aid):
    def agir(c, f, j):
        uid, pode = j.get("usuario"), j.get("pode")
        u = c.execute("SELECT nome FROM usuarios WHERE id=? AND id<>?", (uid, g.eu["id"])).fetchone()
        if not u or not isinstance(pode, bool):
            return "Escolha a pessoa."
        c.execute("INSERT OR IGNORE INTO acessos VALUES (?,?)" if pode else "DELETE FROM acessos WHERE acomp_id=? AND usuario_id=?", (aid, uid))
        anotar(c, aid, f"Acesso {'liberado para' if pode else 'retirado de'} {u['nome']}")
    return mexer(aid, agir)


ENVIOS = {}  # ip -> horários dos últimos envios


def muitos_envios(ip, max_por_min=30):
    """shortcut: memória do processo (zera ao reiniciar; atrás de proxy todos têm o mesmo IP), serve para 1 worker; usar Redis/nginx limit_req se crescer."""
    agora = time.time()
    ENVIOS[ip] = recentes = [t for t in ENVIOS.get(ip, []) if agora - t < 60]
    recentes.append(agora)
    return len(recentes) > max_por_min


@app.post("/api/visitas")
@exige()
def criar():
    if muitos_envios(request.remote_addr):
        return jsonify(erro="Muitos envios seguidos. Aguarde um minuto."), 429
    j = corpo()
    if j.get("usuario") not in (None, g.eu["id"]):  # visita guardada por outra conta neste aparelho: não troca de dono
        return jsonify(erro="Essa visita é de outra conta. Entre com ela para enviar."), 409
    res = j.get("resultado")
    if res is not None:
        if res not in RESULTADOS:
            return jsonify(erro="Escolha o resultado da visita."), 400
        j["falou"] = res != "nc"
    em_nome = str(j.get("em_nome") or "")  # "id:N" (tem conta) ou "pub:N" (sem acesso): ficha de papel
    if em_nome and g.eu["tipo"] not in ("master", "dirigente"):
        return jsonify(erro="Sua conta não pode registrar em nome de outra pessoa."), 403
    valores, erro = validar(j, g.eu["nome"], sem_hora=bool(em_nome))
    if erro:
        return jsonify(erro=erro), 400
    try:
        ler_compromisso(j, "proximo_dia", "proximo_hora")
        ler_contato(j)
    except ValueError as e:
        return jsonify(erro="Marque que a pessoa concordou em guardar o contato." if str(e) == "consentimento" else "Confira o próximo retorno e o contato."), 400
    chave = str(j.get("chave") or "")[:64] or None
    v = dict(zip(("data", "nome", "endereco", "numero", "falou", "obs", "visita", "hora", "complemento"), valores))
    v["resultado"] = res or ("conversa" if v["falou"] else "nc")  # envio antigo não traz o resultado
    with closing(db()) as c, c:  # visita e acompanhamento gravam juntos: reenviar não repete o histórico
        c.create_function("plano", 1, plano, deterministic=True)
        c.execute("BEGIN IMMEDIATE")
        ja = chave and c.execute("SELECT id, visita FROM visitas WHERE chave=?", (chave,)).fetchone()
        if ja:  # o mesmo envio chegou duas vezes: já está salvo
            return jsonify(ok=True, id=ja["id"], visita=ja["visita"]), 200
        autor_conta, publicador = g.eu["id"], None
        if em_nome:
            tipo, _, n = em_nome.partition(":")
            tabela = {"id": "usuarios", "pub": "publicadores"}.get(tipo)
            pessoa = tabela and n.isascii() and n.isdigit() and c.execute(f"SELECT * FROM {tabela} WHERE id=?", (int(n),)).fetchone()
            if not pessoa:
                return jsonify(erro="Escolha quem fez a visita."), 400
            v["nome"] = pessoa["nome"]
            autor_conta, publicador = (pessoa["id"], None) if tipo == "id" else (pessoa["usuario_id"], pessoa["id"])
        responsavel = autor_conta or g.eu["id"]  # quem fez, se usa o app; senão quem está lançando
        if em_nome and j.get("responsavel") is not None:
            if not c.execute("SELECT 1 FROM usuarios WHERE id=?", (j["responsavel"],)).fetchone():
                return jsonify(erro="Escolha quem responde pelo próximo contato."), 400
            responsavel = j["responsavel"]
        local = local_de(v["endereco"], v["numero"], v["complemento"])
        alvo = type(j.get("continua")) is int and not em_nome and c.execute("SELECT * FROM visitas WHERE id=?", (j["continua"],)).fetchone()
        casa = lambda r: (plano(r["endereco"]), r["numero"].lstrip("0"), unidade(r["complemento"]))
        do_card = bool(alvo)
        if not alvo and not em_nome and type(j.get("acomp")) is int:  # veio da agenda: casa sem número continua no card da ficha
            alvo = c.execute(
                "SELECT v.* FROM visitas v JOIN acompanhamentos a ON a.id=v.acomp_id WHERE a.id=? AND a.responsavel_id=? ORDER BY v.data DESC, v.hora DESC, v.id DESC",
                (j["acomp"], g.eu["id"]),
            ).fetchone()
        grupo = []
        if alvo and casa(alvo) == casa(v):  # endereço mudado depois de tocar em "Nova tentativa": vira registro comum
            todas = c.execute("SELECT * FROM visitas").fetchall()
            com_unidades = numeros_com_unidade(todas)
            chave_alvo = chave_local(alvo, com_unidades)
            grupo = [r for r in todas if chave_local(r, com_unidades) == chave_alvo]
            v["grupo"] = alvo["grupo"] or alvo["id"]
        ids = {r["acomp_id"] for r in grupo if r["acomp_id"]}
        fichas = [f for f in c.execute("SELECT * FROM acompanhamentos WHERE estado<>'encerrado'") if f["id"] in ids or (local and f["local"] == local)]
        if not em_nome and v["resultado"] != "nao_visitar":  # ficha de papel já aconteceu; "não visitar" sempre é aceito
            if any(f["estado"] == "nao_visitar" for f in fichas):
                return jsonify(erro="O morador pediu para não receber visitas."), 403
            if any(f["responsavel_id"] != g.eu["id"] for f in fichas):
                return jsonify(erro="Esse endereço já tem acompanhamento: o retorno fica com quem acompanha."), 403
        if grupo and do_card:
            meus_pubs = {r["id"] for r in c.execute("SELECT id FROM publicadores WHERE usuario_id=?", (g.eu["id"],))}
            e_meu = any(r["usuario_id"] == g.eu["id"] or r["publicador_id"] in meus_pubs for r in grupo)
            if not e_meu and max(grupo, key=ordem)["falou"] and v["resultado"] != "nao_visitar":
                return jsonify(erro="Esse local já não está como NC. Atualize a lista."), 403
            if not j.get("acomp"):
                j["acomp"] = next((f["id"] for f in fichas if f["estado"] == "ativo"), None)
        acomp, aviso = acompanhar(c, j, v, autor_conta, responsavel)
        v.update(
            aparelho="" if em_nome else str(j.get("aparelho") or "")[:64],  # ficha de papel não vira "minha" pelo aparelho
            chave=chave, usuario_id=None if publicador else autor_conta, publicador_id=publicador, digitado_por=g.eu["id"], acomp_id=acomp,
        )
        # sequência do local (a mesma regra dos cards): maior número já salvo + 1, sem limite e sem renumerar as antigas.
        # A transação (BEGIN IMMEDIATE) impede que dois envios peguem o mesmo número.
        todas = c.execute("SELECT * FROM visitas").fetchall()
        nova = {**v, "id": 0, "grupo": v.get("grupo")}
        com_unidades = numeros_com_unidade([*todas, nova])
        meu_local = chave_local(nova, com_unidades)
        v["visita"] = 1 + max((r["visita"] or 0 for r in todas if chave_local(r, com_unidades) == meu_local), default=0)
        novo = c.execute(f"INSERT INTO visitas ({', '.join(v)}) VALUES ({','.join('?' * len(v))})", tuple(v.values())).lastrowid
    return jsonify(ok=True, id=novo, visita=v["visita"], **({"aviso": aviso} if aviso else {})), 201


if __name__ == "__main__":
    if sys.argv[1:] == ["master"]:
        criar_master()
        sys.exit()
    # 0.0.0.0 deixa o celular na mesma rede Wi-Fi abrir o site pelo IP do PC
    app.run(host="0.0.0.0", port=5000)
