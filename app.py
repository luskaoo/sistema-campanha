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
    for col, tipo in (("chave", "TEXT"), ("visita", "INTEGER"), ("aparelho", "TEXT"), ("usuario_id", "INTEGER"), ("hora", "TEXT NOT NULL DEFAULT ''"), ("complemento", "TEXT NOT NULL DEFAULT ''")):  # bancos criados antes dessas colunas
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


def validar(j, nome):
    """Confere o corpo do pedido. Devolve (valores prontos para o banco, None) ou (None, mensagem de erro)."""
    campos = {k: str(j.get(k, "")).strip() for k in ("data", "hora", "endereco", "numero", "obs")}
    try:
        dia = date.fromisoformat(campos["data"])
    except ValueError:
        return None, "Data inválida."
    if dia > date.today() + timedelta(days=1):  # +1 dia: tolera o fuso horário do servidor
        return None, "A data não pode ser no futuro."
    # registro guardado offline pela versão antiga (tem "nomes") não tinha hora: aceita para não se perder
    if not (campos["hora"] == "" and "nomes" in j) and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", campos["hora"], re.ASCII):
        return None, "Informe a hora da tentativa."
    if not campos["endereco"] or not campos["numero"]:
        return None, "Preencha endereço e número."
    if campos["numero"] != "S/N" and not re.fullmatch(r"\d{1,8}", campos["numero"], re.ASCII):
        return None, "Número inválido: use só números ou marque Sem número."
    if not isinstance(j.get("falou"), bool):
        return None, "Marque se conseguiu falar com o morador."
    visita = j.get("visita")  # tentativa: da primeira à quinta
    if type(visita) is not int or visita not in (1, 2, 3, 4, 5):
        return None, "Escolha qual foi a tentativa."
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
        visita,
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
    return jsonify(token=token, nome=titulo_limpo(nome)), 201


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


COLUNAS = "id, data, nome, endereco, numero, falou, obs, visita, hora, complemento, usuario_id"
# registro sem conta atual (antigo, ou de conta excluída): só o nome gravado identifica quem fez
SEM_CONTA = "(usuario_id IS NULL OR usuario_id NOT IN (SELECT id FROM usuarios))"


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
        onde.append("usuario_id = ?")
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


@app.get("/api/visitas")
@exige()
def listar():
    meu = "aparelho" in request.args
    mais = False
    with closing(db()) as c:
        c.create_function("plano", 1, plano, deterministic=True)
        c.create_function("tem_nome", 2, lambda nomes, n: any(chave_nome(x) == n for x in nomes.split("\n")), deterministic=True)
        if meu:  # os da conta, mais os antigos (sem conta) que saíram deste aparelho
            onde = ["usuario_id=? OR (usuario_id IS NULL AND aparelho<>'' AND aparelho=?)"]
            args = [g.eu["id"], request.args.get("aparelho", "")[:64]]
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
    ve_tudo = meu or g.eu["tipo"] in ("master", "dirigente")
    resp = jsonify(
        [
            {
                "id": r["id"],
                "data": r["data"],
                "nomes": [titulo_limpo(n) for n in r["nome"].split("\n")],  # também arruma registros antigos
                "endereco": rua_limpa(r["endereco"]),  # também arruma registros antigos
                "numero": r["numero"],
                "falou": bool(r["falou"]),
                # observações: só quem registrou e os responsáveis
                "obs": r["obs"] if ve_tudo or r["usuario_id"] == g.eu["id"] else "",
                "visita": r["visita"],
                "hora": r["hora"],
                "complemento": r["complemento"],
            }
            for r in rows
        ]
    )
    # totais reais do que foi filtrado, mesmo com a lista em páginas
    resp.headers["X-Total"], resp.headers["X-Atendidos"], resp.headers["X-Mais"] = str(total), str(atendidos), str(int(mais))
    return resp


@app.get("/api/publicadores")
@exige()
def publicadores():
    """Opções do filtro: contas atuais (pelo ID) e nomes gravados em registros sem conta."""
    with closing(db()) as c:
        contas = [{"valor": f"id:{r['id']}", "nome": r["nome"]} for r in c.execute("SELECT id, nome FROM usuarios ORDER BY chave_nome")]
        antigos = {}
        for r in c.execute("SELECT DISTINCT nome FROM visitas WHERE " + SEM_CONTA):
            for n in r["nome"].split("\n"):
                antigos[chave_nome(n)] = titulo_limpo(n)
    return jsonify(contas + [{"valor": f"nome:{k}", "nome": f"{v} (registros antigos)"} for k, v in sorted(antigos.items()) if k])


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
    if not rua or not re.fullmatch(r"\d{1,8}", numero, re.ASCII):  # sem número não dá para saber qual casa é
        return jsonify({})
    with closing(db()) as c:
        c.create_function("plano", 1, plano, deterministic=True)
        rows = c.execute(
            "SELECT data, hora, falou, complemento FROM visitas WHERE plano(endereco)=? AND ltrim(numero, '0')=? ORDER BY data DESC, hora DESC, id DESC",
            (plano(rua), numero.lstrip("0")),
        ).fetchall()
    # sem complemento num número que tem unidades: pode ser qualquer uma delas
    if not unidade(comp) and any(unidade(r["complemento"]) for r in rows):
        return jsonify({})
    r = next((r for r in rows if unidade(r["complemento"]) == unidade(comp)), None)
    return jsonify({"data": r["data"], "hora": r["hora"], "falou": bool(r["falou"])} if r else {})


@app.get("/api/ruas")
@exige()
def ruas():
    """Ruas já registradas, as mais usadas primeiro: alimentam a sugestão enquanto a pessoa digita."""
    with closing(db()) as c:
        conta = Counter(rua_limpa(r[0]) for r in c.execute("SELECT endereco FROM visitas"))
    return jsonify([r for r, _ in sorted(conta.items(), key=lambda x: (-x[1], x[0]))][:300])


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
    valores, erro = validar(j, g.eu["nome"])
    if erro:
        return jsonify(erro=erro), 400
    chave = str(j.get("chave") or "")[:64] or None
    try:
        with closing(db()) as c, c:
            novo = c.execute(
                "INSERT INTO visitas (data, nome, endereco, numero, falou, obs, visita, hora, complemento, aparelho, chave, usuario_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (*valores, str(j.get("aparelho") or "")[:64], chave, g.eu["id"]),
            ).lastrowid
    except sqlite3.IntegrityError:  # o mesmo envio chegou duas vezes: já está salvo
        with closing(db()) as c:
            return jsonify(ok=True, id=c.execute("SELECT id FROM visitas WHERE chave=?", (chave,)).fetchone()["id"]), 200
    return jsonify(ok=True, id=novo), 201


if __name__ == "__main__":
    if sys.argv[1:] == ["master"]:
        criar_master()
        sys.exit()
    # 0.0.0.0 deixa o celular na mesma rede Wi-Fi abrir o site pelo IP do PC
    app.run(host="0.0.0.0", port=5000)
