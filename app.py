import getpass
import hashlib
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import sys
import tempfile
import time
import unicodedata
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from io import BytesIO

from registro_rapido import DDL as RAPIDO_DDL, registrar as registrar_rapido
from nao_em_casa import DDL as NC_DDL, registrar as registrar_nc
from treinamento import DDL as TREINO_DDL, registrar as registrar_treino
from ativacao_grupo import DDL as ATIVACAO_DDL, registrar as registrar_ativacao_grupo
from mural import DDL as MURAL_DDL, registrar as registrar_mural
from flask import Flask, g, has_app_context, jsonify, request, send_file
from werkzeug.security import check_password_hash, generate_password_hash

mimetypes.add_type("application/manifest+json", ".webmanifest")
app = Flask(__name__, static_folder="static", static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = 20_000  # um registro real tem poucos KB; pedido maior é recusado (413)
DB = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "dados.db"))
# endereço que vai nos convites (em produção: https://anotar.fgc.app.br). Vazio: o navegador usa o endereço que está aberto.
# Nunca vem do cabeçalho Host, que quem faz o pedido escolhe.
PUBLIC_URL = os.environ.get("ANOTAR_PUBLIC_URL", "").strip().rstrip("/")
# cadastro de novas congregações: só depois de conferida a migração e o isolamento, ligue com ANOTAR_CADASTRO_CONGREGACOES=1
CADASTRO_CONGREGACOES = os.environ.get("ANOTAR_CADASTRO_CONGREGACOES", "") == "1"
# vídeo do tutorial: fica fora de static/ e do Git; só sai pela rota /api/tutorial, para quem está logado
TUTORIAL = os.environ.get("ANOTAR_TUTORIAL", "").strip() or os.path.join(os.path.dirname(os.path.abspath(__file__)), "privado", "tutorial-anotar.mp4")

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

PUBLICADORES_DDL = """CREATE TABLE IF NOT EXISTS publicadores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        nome TEXT NOT NULL,
        chave_nome TEXT NOT NULL,
        usuario_id INTEGER,
        criado_por INTEGER NOT NULL,
        congregacao_id INTEGER,
        UNIQUE (congregacao_id, chave_nome)
    )"""
UNIOES_DDL = "CREATE TABLE IF NOT EXISTS unioes (congregacao_id INTEGER NOT NULL, de TEXT NOT NULL, para TEXT NOT NULL, PRIMARY KEY (congregacao_id, de))"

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
    PUBLICADORES_DDL,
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
    # o Master uniu dois cards: o card "de" passa a ser o card "para" (a chave do card só vale dentro da congregação)
    UNIOES_DDL,
    # ações do Master (exclusões, uniões, contas). Nunca guarda senha nem link de convite
    "CREATE TABLE IF NOT EXISTS auditoria (id INTEGER PRIMARY KEY AUTOINCREMENT, quando REAL NOT NULL, autor_id INTEGER NOT NULL, autor TEXT NOT NULL, acao TEXT NOT NULL, detalhe TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS congregacoes (id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, chave_nome TEXT NOT NULL UNIQUE, criado REAL NOT NULL)",
    "CREATE TABLE IF NOT EXISTS congregacoes_inativas (congregacao_id INTEGER PRIMARY KEY)",
    # histórico de acesso: só datas e horas (nunca senha, token, IP ou local). saiu fica vazio enquanto a sessão vale
    "CREATE TABLE IF NOT EXISTS logins (id INTEGER PRIMARY KEY AUTOINCREMENT, usuario_id INTEGER NOT NULL, entrou REAL NOT NULL, saiu REAL, motivo TEXT NOT NULL DEFAULT '')",
    "CREATE INDEX IF NOT EXISTS ix_logins_usuario ON logins(usuario_id, entrou)",
    # link de redefinição de senha: só o hash do token fica aqui. usado=1 depois de trocada a senha
    # estudo bíblico realizado: uma linha por dia de estudo (reenviar o mesmo dia não duplica)
    "CREATE TABLE IF NOT EXISTS estudos (id INTEGER PRIMARY KEY AUTOINCREMENT, acomp_id INTEGER NOT NULL, congregacao_id INTEGER, dia TEXT NOT NULL, registrado_por INTEGER NOT NULL, quando REAL NOT NULL, UNIQUE (acomp_id, dia))",
    # marcos: desde quando cada dado passou a ser registrado (o painel mostra)
    "CREATE TABLE IF NOT EXISTS marcos (chave TEXT PRIMARY KEY, valor TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS redefinicoes (token TEXT PRIMARY KEY, usuario_id INTEGER NOT NULL, criado_por INTEGER NOT NULL, expira REAL NOT NULL, usado INTEGER NOT NULL DEFAULT 0)",
)
TIPOS = ("master", "admin", "dirigente", "publicador")  # master: global; admin: gere uma congregação
LIDERANCA = ("master", "admin", "dirigente")  # veem os registros da congregação e lançam em nome de outros
GESTAO = ("master", "admin")  # gerem usuários (admin: só da própria congregação, abaixo dele)
LINKS_USUARIOS = (*GESTAO, "dirigente")  # Dirigente: só publicadores da mesma congregação
REDEFINICAO = 30 * 60
MAX_ERROS, BLOQUEIO = 5, 15 * 60  # senha de 4 números: sem trava, dá para testar todas
SESSAO = 90 * 24 * 3600
CONVITE = 48 * 3600
PODE_CONVIDAR = {"master": ("admin", "dirigente", "publicador"), "admin": ("dirigente", "publicador"), "dirigente": ("publicador",)}  # master nunca sai de convite


# colunas que vieram depois: bancos antigos ganham na abertura, sem perder nada
NOVAS = {
    "visitas": (("chave", "TEXT"), ("visita", "INTEGER"), ("aparelho", "TEXT"), ("usuario_id", "INTEGER"), ("hora", "TEXT NOT NULL DEFAULT ''"),
                ("complemento", "TEXT NOT NULL DEFAULT ''"), ("publicador_id", "INTEGER"), ("digitado_por", "INTEGER"), ("resultado", "TEXT NOT NULL DEFAULT ''"),
                ("acomp_id", "INTEGER"), ("grupo", "INTEGER"), ("bloco", "TEXT NOT NULL DEFAULT ''"), ("apto", "TEXT NOT NULL DEFAULT ''"),
                ("card", "TEXT"), ("excluido", "REAL"), ("congregacao_id", "INTEGER"), ("territorio", "TEXT NOT NULL DEFAULT ''"), ("retorno_campanha", "INTEGER NOT NULL DEFAULT 0"), ("retorno_opcao", "TEXT NOT NULL DEFAULT ''")),
    "historico": (("visita_id", "INTEGER"),),
    # lixeira: a ficha sai da agenda e das consultas, mas nada é apagado até o Master excluir de vez
    "acompanhamentos": (("bloco", "TEXT NOT NULL DEFAULT ''"), ("apto", "TEXT NOT NULL DEFAULT ''"), ("congregacao_id", "INTEGER"),
                        ("lixeira", "REAL"), ("lixeira_por", "INTEGER"), ("lixeira_por_nome", "TEXT NOT NULL DEFAULT ''"), ("aceito_dia", "TEXT NOT NULL DEFAULT ''")),
    # vinculo: '' (não informado), 'sarandi' ou 'fora'. Conta com senha '' é convite ainda não aceito. congregacao_id vazio: só o master (global)
    "usuarios": (("vinculo", "TEXT NOT NULL DEFAULT ''"), ("ativo", "INTEGER NOT NULL DEFAULT 1"), ("congregacao_id", "INTEGER"), ("congregacao_origem", "TEXT NOT NULL DEFAULT ''"), ("privilegio", "TEXT NOT NULL DEFAULT ''"), ("chegada", "TEXT NOT NULL DEFAULT ''"), ("saida", "TEXT NOT NULL DEFAULT ''"), ("telefone_revisar", "INTEGER NOT NULL DEFAULT 0")),
    "convites": (("usuario_id", "INTEGER"), ("congregacao_id", "INTEGER")),
    "publicadores": (("congregacao_id", "INTEGER"),),
    # congregacao_id da sessão: a que o master escolheu no seletor; login_id liga a sessão ao histórico de acesso
    "sessoes": (("congregacao_id", "INTEGER"), ("login_id", "INTEGER")),
    "auditoria": (("congregacao_id", "INTEGER"),),
}
VERSAO = 3  # 2: identidade do local com bloco e apartamento separados; 3: congregações, lixeira da agenda e histórico de acesso
SARANDI = "Congregação Sarandi"


def copia_antes(c):
    """Banco que já existe e é de versão anterior: guarda uma cópia ao lado (dados.antes-v3.db) ANTES de qualquer mudança. Reverter = devolver esse arquivo."""
    if DB == ":memory:" or c.execute("PRAGMA user_version").fetchone()[0] >= VERSAO or not c.execute("SELECT 1 FROM sqlite_master WHERE name='usuarios'").fetchone():
        return
    copia = os.path.splitext(DB)[0] + ".antes-v3.db"
    if not os.path.exists(copia):  # a cópia mais antiga é a que vale
        with closing(sqlite3.connect(copia)) as destino:
            c.backup(destino)


def db():
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    copia_antes(c)
    # as consultas de visitas e fichas passam pelas views "vivas" e "fichas_vivas", que só enxergam a congregação do pedido:
    # sem congregação definida, cong() é vazio e nada aparece (bloqueado por padrão)
    c.create_function("cong", 0, lambda: g.get("cong") if has_app_context() else None)
    c.execute(SCHEMA)
    for tabela in (*SCHEMA_CONTAS, *RAPIDO_DDL, *NC_DDL, *TREINO_DDL, *ATIVACAO_DDL, *MURAL_DDL):
        c.execute(tabela)
    if not c.execute("SELECT 1 FROM marcos WHERE chave='estudos_desde'").fetchone():  # primeira vez com a tabela de estudos
        c.execute("INSERT INTO marcos (chave, valor) VALUES ('estudos_desde', ?)", (hoje_pt(),))
        c.commit()  # migrar abre a própria transação
    for tabela, cols in NOVAS.items():
        tem = {r[1] for r in c.execute(f"PRAGMA table_info({tabela})")}
        for col, tipo in cols:
            if col not in tem:
                c.execute(f"ALTER TABLE {tabela} ADD COLUMN {col} {tipo}")
    # chave = código do envio: reenviar o mesmo registro (resposta perdida) não duplica, nem recria o que foi excluído
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_visitas_chave ON visitas(chave)")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_acomp_local_cong ON acompanhamentos(congregacao_id, local) WHERE estado='ativo' AND local<>'' AND lixeira IS NULL")
    # Índices parciais: mesmos filtros das views; não alteram registros ou a migração.
    c.execute("CREATE INDEX IF NOT EXISTS ix_visitas_vivas_cong_data ON visitas(congregacao_id,data,hora,id) WHERE excluido IS NULL")
    c.execute("CREATE INDEX IF NOT EXISTS ix_fichas_vivas_cong_local ON acompanhamentos(congregacao_id,local,id) WHERE lixeira IS NULL")
    c.execute("CREATE INDEX IF NOT EXISTS ix_correcoes_visita ON correcoes(visita_id,id)")
    versao = c.execute("PRAGMA user_version").fetchone()[0]
    if versao < VERSAO:
        migrar(c, versao)
    return c


def migrar(c, versao):
    """Leva o banco à versão atual numa transação só (a cópia de segurança já foi feita por copia_antes)."""
    c.execute("BEGIN IMMEDIATE")
    try:
        if c.execute("PRAGMA user_version").fetchone()[0] >= VERSAO:  # outro processo migrou enquanto esperávamos
            c.rollback()
            return
        if versao < 2:
            for f in c.execute("SELECT * FROM acompanhamentos WHERE local<>''").fetchall():
                try:  # nome antigo do local para o novo formato; se colidir, fica como está e o Master une
                    c.execute("UPDATE acompanhamentos SET local=? WHERE id=?", (ident(f), f["id"]))
                except sqlite3.IntegrityError:
                    pass
        # 3: tudo o que existe vira da Congregação Sarandi; o master continua global (sem congregação)
        sar = c.execute("SELECT id FROM congregacoes ORDER BY id LIMIT 1").fetchone()
        sar = sar["id"] if sar else c.execute("INSERT INTO congregacoes (nome, chave_nome, criado) VALUES (?,?,?)", (SARANDI, chave_nome(SARANDI), time.time())).lastrowid
        if "UNIQUE (congregacao_id, chave_nome)" not in c.execute("SELECT sql FROM sqlite_master WHERE name='publicadores'").fetchone()[0]:
            c.execute("DROP INDEX IF EXISTS ix_acomp_local")
            c.execute("ALTER TABLE publicadores RENAME TO publicadores_v2")
            c.execute(PUBLICADORES_DDL)
            c.execute("INSERT INTO publicadores (id, nome, chave_nome, usuario_id, criado_por, congregacao_id) SELECT id, nome, chave_nome, usuario_id, criado_por, COALESCE(congregacao_id, ?) FROM publicadores_v2", (sar,))
            c.execute("DROP TABLE publicadores_v2")
        if "congregacao_id" not in {r[1] for r in c.execute("PRAGMA table_info(unioes)")}:
            c.execute("ALTER TABLE unioes RENAME TO unioes_v2")
            c.execute(UNIOES_DDL)
            c.execute("INSERT INTO unioes (congregacao_id, de, para) SELECT ?, de, para FROM unioes_v2", (sar,))
            c.execute("DROP TABLE unioes_v2")
        for t in ("visitas", "acompanhamentos", "convites", "auditoria"):
            c.execute(f"UPDATE {t} SET congregacao_id=? WHERE congregacao_id IS NULL", (sar,))
        c.execute("UPDATE usuarios SET congregacao_id=? WHERE congregacao_id IS NULL AND tipo<>'master'", (sar,))
        c.execute("DROP VIEW IF EXISTS vivas")
        c.execute("CREATE VIEW vivas AS SELECT * FROM visitas WHERE excluido IS NULL AND congregacao_id = cong()")  # exclusão é lógica
        c.execute("DROP VIEW IF EXISTS fichas_vivas")
        c.execute("CREATE VIEW fichas_vivas AS SELECT * FROM acompanhamentos WHERE lixeira IS NULL AND congregacao_id = cong()")
        for t in ("visitas", "acompanhamentos", "publicadores"):  # no banco também: nada nasce sem congregação nem muda de uma para outra
            c.execute(f"CREATE TRIGGER IF NOT EXISTS {t}_cong_ins BEFORE INSERT ON {t} WHEN NEW.congregacao_id IS NULL BEGIN SELECT RAISE(ABORT, 'congregacao obrigatoria'); END")
            c.execute(f"CREATE TRIGGER IF NOT EXISTS {t}_cong_upd BEFORE UPDATE OF congregacao_id ON {t} WHEN NEW.congregacao_id IS NOT OLD.congregacao_id BEGIN SELECT RAISE(ABORT, 'congregacao nao muda'); END")
        c.execute(f"PRAGMA user_version={VERSAO}")
        c.commit()
    except BaseException:
        c.rollback()
        raise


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


def numero_normalizado(numero):
    n = " ".join(str(numero or "").strip().split())
    if n.upper() in ("S/N", "SN"):
        return "S/N"
    if not 1 <= len(n) <= 60 or not any(ch.isalnum() for ch in n):
        return ""
    if not all(ch.isalnum() or ch in " .,/\\#-ºª()+&'" for ch in n):
        return ""
    if n.isascii() and n.isdigit() and len(n) > 8:
        return ""
    return n


def validar(j, nome, sem_hora=False, numero_livre=False):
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
    if not numero_livre and campos["numero"] != "S/N" and not re.fullmatch(r"\d{1,8}", campos["numero"], re.ASCII):
        return None, "Número inválido: use só números ou marque Sem número."
    campos["numero"] = numero_normalizado(campos["numero"])
    if not campos["numero"]:
        return None, "Confira o número ou use S/N."
    if not isinstance(j.get("falou"), bool):
        return None, "Marque se conseguiu falar com o morador."
    if len(campos["endereco"]) > 160 or len(campos["obs"]) > 1000:
        return None, "Algum campo está longo demais."
    # opcionais: envio antigo vem sem
    # shortcut: visita guardada offline pela versão anterior vem sem a chave; exigir sempre quando não houver mais fila antiga
    territorio = str(j.get("territorio", "")).strip()
    if "territorio" in j and not re.fullmatch(r"[1-9]|[12]\d|30", territorio, re.ASCII):
        return None, "Escolha o território (1 a 30)."
    complemento, bloco, apto = (" ".join(str(j.get(k) or "").split()) for k in ("complemento", "bloco", "apto"))
    if len(complemento) > 60 or len(bloco) > 30 or len(apto) > 30:
        return None, "Complemento, torre/bloco ou apartamento longo demais."
    return {
        "data": campos["data"], "nome": nome, "endereco": rua_limpa(campos["endereco"]), "numero": campos["numero"],
        "falou": int(j["falou"]), "obs": campos["obs"],
        "visita": None,  # número da tentativa: quem dá é o servidor, ao gravar (o que vier no pedido é ignorado)
        "hora": campos["hora"], "complemento": complemento, "bloco": bloco, "apto": apto, "territorio": territorio,
    }, None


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


CONG_ATIVA = "NOT EXISTS (SELECT 1 FROM congregacoes_inativas i WHERE i.congregacao_id=congregacoes.id)"


def contexto(c, u, escolhida=None):
    """Congregação em que a pessoa trabalha agora: a da conta; o master (global) usa a que escolheu no seletor, senão a primeira.
    Vazio = sem congregação definida, e aí nada é permitido."""
    if u["tipo"] == "master":
        r = c.execute(f"SELECT id FROM congregacoes WHERE id=? AND {CONG_ATIVA}", (escolhida,)).fetchone() if escolhida else None
        r = r or c.execute(f"SELECT id FROM congregacoes WHERE {CONG_ATIVA} ORDER BY id LIMIT 1").fetchone()
    else:
        r = c.execute(f"SELECT id FROM congregacoes WHERE id=? AND {CONG_ATIVA}", (u["congregacao_id"],)).fetchone() if u["congregacao_id"] else None
    return r["id"] if r else None


def equipe_registro_rapido():
    return os.environ.get("ANOTAR_RAPIDO_EQUIPE", "1") == "1"


def cadastrar_publicador_rapido(c,nome):
    u = inserir_usuario(c,nome,"","","publicador","",g.cong)
    auditar(c,"novo_usuario",f"Cadastro #{u['id']}: {u['nome']} (Publicador). Registro rápido.")
    return u


def perfil_json(c, u, cong):
    """O que a tela precisa saber de quem entrou: conta e congregação (o master também recebe a lista para o seletor)."""
    d = {"id": u["id"], "nome": u["nome"], "tipo": u["tipo"]}
    r = c.execute("SELECT id, nome FROM congregacoes WHERE id=?", (cong,)).fetchone()
    d["congregacao"] = dict(r) if r else None
    if u["tipo"] == "master":
        d["congregacoes"] = [dict(x) for x in c.execute(f"SELECT id, nome FROM congregacoes WHERE {CONG_ATIVA} ORDER BY id")]
        d["cadastro_congregacoes"] = CADASTRO_CONGREGACOES
    d["localizar_rua"] = os.path.isfile(base_ruas_poa())
    d["registro_rapido"] = u["tipo"] == "master" or equipe_registro_rapido() and u["tipo"] in ("admin","dirigente")
    return d


def exige(*tipos):
    """Só deixa passar quem está logado e, se informado, é de um dos tipos. Define g.cong, a congregação do pedido."""
    def decorar(f):
        @wraps(f)
        def rota(*a, **k):
            with closing(db()) as c:
                r = c.execute(
                    "SELECT u.id, u.nome, u.tipo, u.congregacao_id, s.congregacao_id AS escolhida FROM sessoes s JOIN usuarios u ON u.id = s.usuario_id WHERE s.token=? AND s.expira>? AND u.ativo=1",
                    (resumo(request.cookies.get("sessao", "")), time.time()),
                ).fetchone()
                g.eu = dict(r) if r else None
                g.cong = contexto(c, r, r["escolhida"]) if r else None
            if not g.eu:
                return jsonify(erro="Entre com seu nome e senha."), 401
            if tipos and g.eu["tipo"] not in tipos:
                return jsonify(erro="Sua conta não tem acesso a isso."), 403
            if g.cong is None:  # sem congregação definida, nenhuma operação
                return jsonify(erro="Sua conta ainda não tem congregação. Fale com o master."), 403
            return f(*a, **k)
        return rota
    return decorar


def limpar_expiradas(c):
    """Sessões vencidas saem e o histórico de acesso marca o fim na hora em que venceram."""
    agora = time.time()
    c.execute("UPDATE logins SET saiu=(SELECT expira FROM sessoes WHERE login_id=logins.id), motivo='expirou' WHERE saiu IS NULL AND id IN (SELECT login_id FROM sessoes WHERE expira<?)", (agora,))
    c.execute("DELETE FROM sessoes WHERE expira<?", (agora,))


def encerrar_sessoes(c, uid, motivo, manter=""):
    """Derruba as sessões da conta (menos a de token `manter`) e anota o encerramento no histórico de acesso."""
    c.execute("UPDATE logins SET saiu=?, motivo=? WHERE saiu IS NULL AND id IN (SELECT login_id FROM sessoes WHERE usuario_id=? AND token<>?)", (time.time(), motivo, uid, manter))
    c.execute("DELETE FROM sessoes WHERE usuario_id=? AND token<>?", (uid, manter))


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
                return jsonify(erro="Muitas tentativas. Espere 15 minutos ou peça um link de redefinição ao administrador."), 429
        if not u or not u["senha"] or not check_password_hash(u["senha"], str(j.get("senha") or "")):
            return jsonify(erro="Nome ou senha não conferem."), 401
        c.execute("UPDATE usuarios SET erros=0 WHERE id=?", (u["id"],))
        if not u["ativo"]:
            return jsonify(erro="Sua conta está inativa. Fale com o administrador."), 403
        if u["tipo"] != "master" and not contexto(c, u):
            return jsonify(erro="Sua congregação está indisponível. Fale com o administrador."), 403
    # master ainda com PIN: a tela lembra de trocar, sem forçar nem bloquear o acesso
    return abrir_sessao(u, **({"fraca": True} if u["tipo"] == "master" and senha_valida(j.get("senha")) else {}))


def abrir_sessao(u, **extra):
    """Resposta de quem acabou de entrar: dados da conta e o cookie da sessão. Registra o login (só data e hora)."""
    token, agora = secrets.token_urlsafe(32), time.time()
    with closing(db()) as c, c:
        limpar_expiradas(c)
        conta = c.execute("SELECT id, nome, tipo, congregacao_id FROM usuarios WHERE id=? AND ativo=1", (u["id"],)).fetchone()
        cid = contexto(c, conta) if conta else None
        if not conta or (conta["tipo"] != "master" and cid is None):
            return jsonify(erro="Acesso indisponível. Fale com o administrador."), 403
        login = c.execute("INSERT INTO logins (usuario_id, entrou) VALUES (?,?)", (conta["id"], agora)).lastrowid
        c.execute("INSERT INTO sessoes (token, usuario_id, expira, login_id) VALUES (?,?,?,?)", (resumo(token), conta["id"], agora + SESSAO, login))
        perfil = perfil_json(c, conta, cid)
    resp = jsonify(**perfil, **extra)
    https = request.is_secure or request.headers.get("X-Forwarded-Proto") == "https"  # o PythonAnywhere recebe o HTTPS no proxy
    resp.set_cookie("sessao", token, max_age=SESSAO, httponly=True, samesite="Lax", secure=https)
    return resp


@app.post("/api/sair")
def sair():
    token = resumo(request.cookies.get("sessao", ""))
    with closing(db()) as c, c:
        c.execute("UPDATE logins SET saiu=?, motivo='saiu' WHERE saiu IS NULL AND id=(SELECT login_id FROM sessoes WHERE token=?)", (time.time(), token))
        c.execute("DELETE FROM sessoes WHERE token=?", (token,))
    resp = jsonify(ok=True)
    resp.delete_cookie("sessao")
    return resp


@app.get("/api/eu")
@exige()
def eu():
    with closing(db()) as c:
        return jsonify(perfil_json(c, g.eu, g.cong))


@app.post("/api/congregacao/selecionar")
@exige("master")
def selecionar_congregacao():
    """O seletor do master: vale para esta sessão. A tela recarrega em seguida, então nada da anterior fica visível."""
    cid = corpo().get("id")
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        if type(cid) is not int or not c.execute(f"SELECT 1 FROM congregacoes WHERE id=? AND {CONG_ATIVA}", (cid,)).fetchone():
            return jsonify(erro="Escolha uma congregação ativa."), 400
        c.execute("UPDATE sessoes SET congregacao_id=? WHERE token=?", (cid, resumo(request.cookies.get("sessao", ""))))
    return jsonify(ok=True)


@app.post("/api/congregacoes")
@exige("master")
def criar_congregacao():
    """Só o master global cadastra. O primeiro admin local vem por convite (perfil admin, com a congregação)."""
    if not CADASTRO_CONGREGACOES:
        return jsonify(erro="O cadastro de congregações ainda não foi liberado neste servidor."), 403
    nome = nome_congregacao()
    if not nome:
        return jsonify(erro="Digite o nome da congregação (até 80 letras)."), 400
    try:
        with closing(db()) as c, c:
            cid = c.execute("INSERT INTO congregacoes (nome, chave_nome, criado) VALUES (?,?,?)", (titulo_limpo(nome), chave_nome(nome), time.time())).lastrowid
            auditar(c, "nova_congregacao", f"Congregação cadastrada: {titulo_limpo(nome)}.", cong=cid)
    except sqlite3.IntegrityError:
        return jsonify(erro="Já existe uma congregação com esse nome."), 409
    return jsonify(id=cid, nome=titulo_limpo(nome)), 201


def nome_congregacao():
    nome = corpo().get("nome")
    nome = " ".join(nome.split()) if isinstance(nome, str) else ""
    return titulo_limpo(nome) if 3 <= len(nome) <= 80 else None


@app.get("/api/congregacoes")
@exige("master")
def listar_congregacoes():
    with closing(db()) as c:
        return jsonify(dados=[dict(r) for r in c.execute(f"SELECT id, nome, {CONG_ATIVA} AS ativo FROM congregacoes ORDER BY id")])


@app.put("/api/congregacoes/<int:cid>")
@exige("master")
def renomear_congregacao(cid):
    nome = nome_congregacao()
    if not nome:
        return jsonify(erro="Digite o nome da congregação (3 a 80 letras)."), 400
    try:
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            anterior = c.execute("SELECT nome FROM congregacoes WHERE id=?", (cid,)).fetchone()
            if not anterior:
                return jsonify(erro="Congregação não encontrada."), 404
            if anterior["nome"] != nome:
                c.execute("UPDATE congregacoes SET nome=?, chave_nome=? WHERE id=?", (nome, chave_nome(nome), cid))
                auditar(c, "editar_congregacao", f"Congregação #{cid}: {anterior['nome']} → {nome}.", cong=cid)
    except sqlite3.IntegrityError:
        return jsonify(erro="Já existe uma congregação com esse nome."), 409
    return jsonify(ok=True)


@app.post("/api/congregacoes/<int:cid>/ativo")
@exige("master")
def ativar_congregacao(cid):
    j = corpo()
    ativo = j.get("ativo")
    if type(ativo) is not bool or j.get("confirmar") is not True:
        return jsonify(erro="Confirme a operação."), 400
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute(f"SELECT nome, {CONG_ATIVA} AS ativo FROM congregacoes WHERE id=?", (cid,)).fetchone()
        if not r:
            return jsonify(erro="Congregação não encontrada."), 404
        if bool(r["ativo"]) == ativo:
            return jsonify(ok=True)
        if ativo:
            c.execute("DELETE FROM congregacoes_inativas WHERE congregacao_id=?", (cid,))
        else:
            if not c.execute(f"SELECT 1 FROM congregacoes WHERE id<>? AND {CONG_ATIVA}", (cid,)).fetchone():
                return jsonify(erro="Mantenha pelo menos uma congregação ativa."), 409
            c.execute("INSERT INTO congregacoes_inativas (congregacao_id) VALUES (?)", (cid,))
            for u in c.execute("SELECT id FROM usuarios WHERE congregacao_id=? AND tipo<>'master'", (cid,)).fetchall():
                encerrar_sessoes(c, u["id"], "congregacao_inativa")
            c.execute("UPDATE sessoes SET congregacao_id=NULL WHERE congregacao_id=?", (cid,))
        auditar(c, "reativar_congregacao" if ativo else "inativar_congregacao", f"Congregação #{cid}: {r['nome']}.", cong=cid)
    return jsonify(ok=True)


@app.delete("/api/congregacoes/<int:cid>")
@exige("master")
def excluir_congregacao(cid):
    if corpo().get("confirmar") is not True:
        return jsonify(erro="Confirme a exclusão."), 400
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute("SELECT nome FROM congregacoes WHERE id=?", (cid,)).fetchone()
        if not r:
            return jsonify(erro="Congregação não encontrada."), 404
        if not c.execute(f"SELECT 1 FROM congregacoes WHERE id<>? AND {CONG_ATIVA}", (cid,)).fetchone():
            return jsonify(erro="Mantenha pelo menos uma congregação ativa."), 409
        # Sem cascata: cadastros, histórico (inclusive lixeira), programação e mapas ficam intactos.
        for tabela, coluna in (
            *((t, "congregacao_id") for t in ("usuarios", "convites", "publicadores", "visitas", "acompanhamentos", "estudos", "unioes")),
            *((t, "cong") for t in ("programacao_config", "programacao_dirigentes", "programacao_vinculos", "programacao_semanas")),
        ):
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tabela,)).fetchone():
                if c.execute(f"SELECT 1 FROM {tabela} WHERE {coluna}=? LIMIT 1", (cid,)).fetchone():
                    return jsonify(erro="Esta congregação tem dados vinculados. Inative em vez de excluir."), 409
        if os.path.exists(pasta_mapas(cid)) and os.listdir(pasta_mapas(cid)):
            return jsonify(erro="Esta congregação tem mapas vinculados. Inative em vez de excluir."), 409
        c.execute("UPDATE sessoes SET congregacao_id=NULL WHERE congregacao_id=?", (cid,))
        c.execute("DELETE FROM congregacoes_inativas WHERE congregacao_id=?", (cid,))
        c.execute("DELETE FROM congregacoes WHERE id=?", (cid,))
        auditar(c, "excluir_congregacao", f"Congregação #{cid} excluída: {r['nome']}.", cong=cid)
    return jsonify(ok=True)


def origem_convidado(j, vinculo):
    if "congregacao_origem" not in j:
        return None
    nome = j["congregacao_origem"]
    if not isinstance(nome, str):
        raise ValueError("Informe a congregação de origem como texto.")
    nome = " ".join(nome.split())
    if len(nome) > 100 or (nome and vinculo != "fora"):
        raise ValueError("A congregação de origem vale apenas para convidados (até 100 caracteres).")
    return nome


VINCULOS = {"": "Não informado", "sarandi": "Voluntário (A2 Aprovada)", "publicador": "Publicador (sem A2)", "fora": "Convidado (Fora)"}  # classificação, não é perfil de acesso
PRIVILEGIOS = ("", "anciao", "servo", "pioneiro", "publicador")
CAMPOS_CONVIDADO = ("privilegio", "chegada", "saida")


def dados_convidado(j, anterior=None):
    valores = tuple(j.get(k, anterior[k] if anterior else "") for k in CAMPOS_CONVIDADO)
    privilegio, chegada, saida = valores
    if privilegio not in PRIVILEGIOS:
        raise ValueError("Selecione um privilégio válido.")
    for v in (chegada, saida):
        if not isinstance(v, str) or (v and not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v)):
            raise ValueError("Confira as datas de chegada e saída.")
        if v:
            try:
                __import__("datetime").date.fromisoformat(v)
            except ValueError:
                raise ValueError("Confira as datas de chegada e saída.") from None
    if chegada and saida and chegada > saida:
        raise ValueError("A saída não pode ser antes da chegada.")
    return valores


TEL = re.compile(r"[0-9 ()+-]{0,20}")


def whatsapp(tel):
    """Número no formato do WhatsApp (55 + DDD + número), ou None se não dá para usar. Nunca sugere outro destino."""
    d = re.sub(r"\D", "", str(tel or ""))
    if len(d) in (10, 11):
        d = "55" + d
    return d if len(d) in (12, 13) and d.startswith("55") else None


def auditar(c, acao, detalhe, cong=None, autor=None):
    """Ação administrativa: quem, quando, onde (congregação) e o quê. Nunca senha, link, token nem dados de ficha."""
    autor_id, autor_nome = autor or (g.eu["id"], g.eu["nome"])
    c.execute("INSERT INTO auditoria (quando, autor_id, autor, acao, detalhe, congregacao_id) VALUES (?,?,?,?,?,?)",
              (time.time(), autor_id, autor_nome, acao, detalhe, cong if cong is not None else g.get("cong")))


def masters_ativos(c, menos=0):
    return c.execute("SELECT COUNT(*) FROM usuarios WHERE tipo='master' AND ativo=1 AND senha<>'' AND id<>?", (menos,)).fetchone()[0]


def pode_gerir(u):
    """Master gere todos. Admin gere dirigentes e publicadores da própria congregação (nunca outro admin, nem master, nem a si)."""
    if g.eu["tipo"] == "master":
        return True
    return g.eu["tipo"] == "admin" and u["congregacao_id"] == g.eu["congregacao_id"] and u["tipo"] in ("dirigente", "publicador")


def usuario_gerido(c, uid):
    """A conta, se quem pede administra. Fora do alcance responde como se não existisse."""
    u = c.execute("SELECT * FROM usuarios WHERE id=?", (uid,)).fetchone()
    return u if u and pode_gerir(u) else None


def pode_emitir_link(autor, alvo):
    if autor["tipo"] == "master":
        return True
    if not autor["congregacao_id"] or alvo["congregacao_id"] != autor["congregacao_id"]:
        return False
    return (autor["tipo"] == "admin" and alvo["tipo"] in ("publicador", "dirigente")
            or autor["tipo"] == "dirigente" and alvo["tipo"] == "publicador")


def usuario_para_link(c, uid):
    alvo = c.execute("SELECT * FROM usuarios WHERE id=?", (uid,)).fetchone()
    return alvo if alvo and pode_emitir_link(g.eu, alvo) else None


def classificacao_saida_usuario(valor):
    try:
        dados=json.loads(valor or "{}")
        grupo=dados.get("grupo","");faixa=dados.get("faixa","")
    except (ValueError,TypeError,AttributeError):
        grupo=faixa=""
    grupo=grupo if grupo in ("H","M") else ""
    faixa=faixa if faixa in ("Adulto","Jovem adulto","Adolescente","Criança") else ""
    return {"grupo":grupo,"faixa":faixa,"completa":bool(grupo and faixa)}

@app.get("/api/usuarios")
@exige(*LINKS_USUARIOS)
def usuarios():
    """Na tela Usuários, o Master vê a congregação ativa e sua própria conta global."""
    agora = time.time()
    if g.eu["tipo"] == "dirigente":
        with closing(db()) as c:
            return jsonify([
                {**{k: r[k] for k in ("id", "nome", "tipo", "vinculo", "convite_ate")},
                 **{k: r[k] for k in CAMPOS_CONVIDADO},
                 **({k:r[k] for k in ("telefone","telefone_revisar")} if r["vinculo"] == "fora" else {}),
                 "situacao": "inativo" if not r["ativo"] else "pendente" if not r["senha"] else "ativo",
                 "classificacao":classificacao_saida_usuario(r["classificacao_saida"])}
                for r in c.execute("""SELECT u.id,u.nome,u.tipo,u.vinculo,u.ativo,u.senha,u.privilegio,u.chegada,u.saida,u.telefone,u.telefone_revisar,
                       (SELECT valor FROM marcos WHERE chave='saida_classificacao:'||u.id) AS classificacao_saida,
                       (SELECT MAX(v.expira) FROM convites v WHERE v.usuario_id=u.id AND v.usado=0 AND v.expira>?) AS convite_ate
                       FROM usuarios u WHERE u.tipo='publicador' AND u.congregacao_id=? ORDER BY u.chave_nome""",
                       (agora, g.eu["congregacao_id"]))
            ])
    if g.eu["tipo"] == "master":
        if request.args.get("escopo") == "atual":
            onde, args = "(congregacao_id=? OR id=?)", (g.cong, g.eu["id"])
        else:
            onde, args = "1=1", ()
    else:
        onde, args = "(congregacao_id=? AND (tipo IN ('dirigente','publicador') OR id=?))", (g.eu["congregacao_id"], g.eu["id"])
    with closing(db()) as c:
        convites = dict(c.execute("SELECT usuario_id, MAX(expira) FROM convites WHERE usado=0 AND expira>? AND usuario_id IS NOT NULL GROUP BY usuario_id", (agora,)).fetchall())
        criadores = {int(r["uid"]): r["autor"] for r in c.execute(
            """SELECT CAST(substr(detalhe,11) AS INTEGER) AS uid, autor FROM auditoria
               WHERE acao IN ('novo_usuario','atribuir_autoria_importada') AND detalhe LIKE 'Cadastro #%:%' ORDER BY id""")}
        ultimos_convites = dict(c.execute(
            """SELECT v.usuario_id, u.nome FROM convites v JOIN usuarios u ON u.id=v.criado_por
               WHERE v.usuario_id IS NOT NULL ORDER BY v.expira"""))
        ativas = {r[0] for r in c.execute("SELECT DISTINCT usuario_id FROM sessoes WHERE expira>?", (agora,))}
        ultimo = dict(c.execute("SELECT usuario_id, MAX(entrou) FROM logins GROUP BY usuario_id").fetchall())
        congs = {r["id"]: r["nome"] for r in c.execute("SELECT id, nome FROM congregacoes")}
        return jsonify([
            {**{k: r[k] for k in ("id", "nome", "telefone", "tipo", "vinculo", "congregacao_origem", "telefone_revisar", *CAMPOS_CONVIDADO)},
             "situacao": "inativo" if not r["ativo"] else "pendente" if not r["senha"] else "ativo", "convite_ate": convites.get(r["id"]),
             "cadastrado_por": criadores.get(r["id"]), "convite_registrado_por": ultimos_convites.get(r["id"]) if r["id"] not in criadores else None,
             "classificacao":classificacao_saida_usuario(r["classificacao_saida"]),
             "sessao_ativa": r["id"] in ativas, "ultimo_login": ultimo.get(r["id"]), "tem_whatsapp": bool(not r["telefone_revisar"] and whatsapp(r["telefone"])),
             "congregacao": {"id": r["congregacao_id"], "nome": congs.get(r["congregacao_id"], "")} if r["tipo"] != "master" and r["congregacao_id"] else None}
            for r in c.execute(f"SELECT u.*, (SELECT valor FROM marcos WHERE chave='saida_classificacao:'||u.id) AS classificacao_saida FROM usuarios u WHERE {onde} ORDER BY chave_nome", args)
        ])


def inserir_usuario(c, nome, telefone, senha_hash, tipo, vinculo="", congregacao_id=None):
    """Cria a conta na transação de quem chama; IntegrityError se o nome já existe. Senha vazia: convite ainda não aceito."""
    uid = c.execute(
        "INSERT INTO usuarios (nome, chave_nome, telefone, senha, tipo, vinculo, congregacao_id) VALUES (?,?,?,?,?,?,?)",
        (titulo_limpo(nome), chave_nome(nome), telefone, senha_hash, tipo, vinculo, congregacao_id),
    ).lastrowid
    return {"id": uid, "nome": titulo_limpo(nome), "tipo": tipo}


def salvar_usuario(nome, telefone, senha, tipo, congregacao=None):
    """Devolve a conta criada, ou None se já existe alguém com esse nome. Sem congregação, quem não é master fica na primeira (uso local e testes)."""
    try:
        with closing(db()) as c, c:
            if tipo != "master" and congregacao is None:
                congregacao = c.execute(f"SELECT id FROM congregacoes WHERE {CONG_ATIVA} ORDER BY id LIMIT 1").fetchone()["id"]
            return inserir_usuario(c, nome, telefone, generate_password_hash(senha), tipo, "", None if tipo == "master" else congregacao)
    except sqlite3.IntegrityError:
        return None


def novo_convite(c, uid, nome):
    """Gera o link (só o hash fica no banco) e invalida qualquer convite pendente da mesma conta."""
    token, agora = secrets.token_urlsafe(32), time.time()
    c.execute("DELETE FROM convites WHERE expira<?", (agora,))
    c.execute("UPDATE convites SET usado=1 WHERE usuario_id=? AND usado=0", (uid,))
    u = c.execute("SELECT nome, tipo, congregacao_id, telefone, telefone_revisar FROM usuarios WHERE id=?", (uid,)).fetchone()
    c.execute("INSERT INTO convites (token, nome, tipo, criado_por, expira, usuario_id, congregacao_id) VALUES (?,?,?,?,?,?,?)",
              (resumo(token), u["nome"], u["tipo"], g.eu["id"], agora + CONVITE, uid, u["congregacao_id"]))
    return {"token": token, "nome": nome, "id": uid, "expira": agora + CONVITE, "whatsapp": None if u["telefone_revisar"] else whatsapp(u["telefone"]), "link": f"{PUBLIC_URL}/#convite={token}" if PUBLIC_URL else ""}


# Cadastro sem senha, com convite opcional; o acesso só fica liberado depois de aceitar um convite.
# Perfil e congregação ficam gravados aqui, no servidor; quem aceita não escolhe nenhum dos dois
@app.post("/api/convites")
@exige("master", "admin", "dirigente")
def convidar():
    from designacao import FAIXAS, salvar as salvar_classificacao
    j = corpo()
    gerar_link = j.get("gerar_link", True)
    if type(gerar_link) is not bool:
        return jsonify(erro="Escolha se deseja gerar o link de acesso."), 400
    classificacao = j.get("classificacao", {})
    if not isinstance(classificacao, dict):
        return jsonify(erro="Confira a classificação para duplas."), 400
    grupo, faixa = classificacao.get("grupo", ""), classificacao.get("faixa", "")
    if (grupo, faixa) != ("", "") and (grupo not in ("H", "M") or faixa not in FAIXAS):
        return jsonify(erro="Confira grupo e faixa etária."), 400
    nome, tipo, vinculo = " ".join(str(j.get("nome") or "").split()), j.get("tipo"), j.get("vinculo") or ""
    telefone = " ".join(str(j.get("telefone") or "").split())
    if not 2 <= len(nome) <= 80:
        return jsonify(erro="Digite o nome (até 80 letras)."), 400
    if not TEL.fullmatch(telefone):
        return jsonify(erro="Telefone inválido: use só números, com DDD."), 400
    if tipo not in PODE_CONVIDAR[g.eu["tipo"]]:
        return jsonify(erro="Sua conta não pode convidar esse perfil."), 403
    if vinculo not in VINCULOS or (vinculo and g.eu["tipo"] != "master"):
        return jsonify(erro="Escolha o vínculo."), 400
    try:
        origem = origem_convidado(j, vinculo)
        dados = dados_convidado(j)
    except ValueError as e:
        return jsonify(erro=str(e)), 400
    if origem and g.eu["tipo"] != "master":
        return jsonify(erro="Só o Master registra o vínculo e a origem."), 403
    cid = j.get("congregacao", g.cong) if g.eu["tipo"] == "master" else g.eu["congregacao_id"]
    if g.eu["tipo"] != "master" and j.get("congregacao") not in (None, cid):
        return jsonify(erro="Você só convida para a sua congregação."), 403
    try:
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            if type(cid) is not int or not c.execute(f"SELECT 1 FROM congregacoes WHERE id=? AND {CONG_ATIVA}", (cid,)).fetchone():
                return jsonify(erro="Escolha uma congregação ativa."), 400
            u = inserir_usuario(c, nome, telefone, "", tipo, vinculo, cid)
            c.execute("UPDATE usuarios SET congregacao_origem=?,privilegio=?,chegada=?,saida=?,telefone_revisar=? WHERE id=?", (origem or "", *dados, int(bool(telefone) and vinculo == "fora" and not re.fullmatch(r"55[1-9][0-9]9[0-9]{8}", whatsapp(telefone) or "")), u["id"]))
            if grupo and faixa:
                salvar_classificacao(c, "saida_classificacao:"+str(u["id"]), {"grupo": grupo, "faixa": faixa})
            acao_convite = "Convite gerado." if gerar_link else "Cadastro sem convite."
            auditar(c, "novo_usuario", f"Cadastro #{u['id']}: {u['nome']} ({tipo.title()}, {VINCULOS[vinculo]}). {acao_convite}", cong=cid)
            if gerar_link:
                return jsonify(novo_convite(c, u["id"], u["nome"])), 201
            return jsonify(id=u["id"], nome=u["nome"], convite_gerado=False), 201
    except sqlite3.IntegrityError:
        return jsonify(erro="Já existe um usuário com esse nome."), 409


@app.post("/api/usuarios/<int:uid>/convite")
@exige(*LINKS_USUARIOS)
def gerar_convite(uid):
    """Novo link para quem ainda não aceitou. Não reativa conta inativa nem troca a senha de quem já entra."""
    with closing(db()) as c, c:
        u = usuario_para_link(c, uid)
        if not u:
            return jsonify(erro="Usuário não encontrado."), 404
        if not u["ativo"]:
            return jsonify(erro="Conta inativa: reative antes de gerar convite."), 409
        if u["senha"]:
            return jsonify(erro="Essa pessoa já aceitou o convite e entra com a própria senha. Para trocar a senha, gere um link de redefinição."), 409
        auditar(c, "convite", f"Novo convite para {u['nome']} (o anterior, se havia, deixou de valer).", cong=u["congregacao_id"])
        return jsonify(novo_convite(c, uid, u["nome"])), 201


CONVITE_INVALIDO = "Esse convite venceu, já foi usado ou não existe. Peça um novo."


def convite_valido(c, token):
    """O convite ainda não usado nem vencido, de alguém que continua podendo convidar aquele perfil naquela congregação, para conta ativa sem senha."""
    r = c.execute(
        """SELECT COALESCE(a.nome, v.nome) AS nome, COALESCE(a.tipo, v.tipo) AS tipo, v.usuario_id, u.tipo AS de, u.congregacao_id AS de_cong,
                  COALESCE(a.congregacao_id, v.congregacao_id) AS congregacao_id, cg.nome AS cong_nome
           FROM convites v JOIN usuarios u ON u.id = v.criado_por LEFT JOIN usuarios a ON a.id = v.usuario_id
           JOIN congregacoes cg ON cg.id = COALESCE(a.congregacao_id, v.congregacao_id)
           WHERE v.token=? AND u.ativo=1 AND v.usado=0 AND v.expira>? AND (v.usuario_id IS NULL OR (a.ativo=1 AND a.senha=''))
             AND NOT EXISTS (SELECT 1 FROM congregacoes_inativas i WHERE i.congregacao_id=cg.id)""",
        (resumo(token), time.time()),
    ).fetchone()
    if not r or r["tipo"] not in PODE_CONVIDAR.get(r["de"], ()):
        return None
    return r if r["de"] == "master" or r["de_cong"] == r["congregacao_id"] else None


@app.post("/api/convite/consultar")
def consultar_convite():
    with closing(db()) as c:
        convite = convite_valido(c, str(corpo().get("token") or ""))
    return jsonify(nome=convite["nome"], congregacao=convite["cong_nome"]) if convite else (jsonify(erro=CONVITE_INVALIDO), 410)


@app.post("/api/convite/aceitar")
def aceitar_convite():
    j = corpo()
    token, senha = str(j.get("token") or ""), j.get("senha")  # só o token e a senha: perfil e congregação vêm do convite gravado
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
            if convite["usuario_id"]:  # a conta preparada ganha acesso agora
                c.execute("UPDATE usuarios SET senha=?, erros=0 WHERE id=? AND senha=''", (senha_hash, convite["usuario_id"]))
                u = {"id": convite["usuario_id"], "nome": convite["nome"], "tipo": convite["tipo"]}
            else:  # convite de antes do cadastro preparado
                u = inserir_usuario(c, convite["nome"], "", senha_hash, convite["tipo"], "", convite["congregacao_id"])  # nome, perfil e congregação vêm do convite salvo
    except sqlite3.IntegrityError:
        return jsonify(erro="Já existe uma conta com esse nome. Peça um convite com outro nome."), 409
    return abrir_sessao(u), 201


@app.put("/api/usuarios/<int:uid>/senha")
@exige("master", "admin")
def trocar_senha(uid):
    """Só a própria senha, com a senha atual. A de outra pessoa se redefine por link (a pedido dela)."""
    if uid != g.eu["id"]:
        return jsonify(erro="Para trocar a senha de outra pessoa, gere um link de redefinição."), 403
    j = corpo()
    senha = j.get("senha")
    with closing(db()) as c, c:
        u = c.execute("SELECT nome, tipo, senha, ativo, congregacao_id FROM usuarios WHERE id=?", (uid,)).fetchone()
        if u["tipo"] == "master" and not senha_forte(senha):
            return jsonify(erro=SENHA_FRACA), 400
        if u["tipo"] != "master" and not senha_valida(senha):
            return jsonify(erro="A senha precisa ter 4 números."), 400
        if muitos_envios(f"senha {uid}", 5):
            return jsonify(erro="Muitas tentativas. Aguarde um minuto."), 429
        if not check_password_hash(u["senha"], str(j.get("atual") or "")):
            return jsonify(erro="A senha atual não confere."), 400
        c.execute("UPDATE usuarios SET senha=?, erros=0 WHERE id=?", (generate_password_hash(senha), uid))
        # quem estava logado com a senha antiga sai (menos o aparelho de quem está trocando)
        encerrar_sessoes(c, uid, "senha_trocada", manter=resumo(request.cookies.get("sessao", "")))
        auditar(c, "senha", f"{u['nome']} trocou a própria senha.", cong=u["congregacao_id"])
    return jsonify(ok=True)


# redefinição de senha de outra pessoa: link exclusivo da conta, uso único, 30 minutos. Abrir o link não gasta; só salvar a senha nova
@app.post("/api/usuarios/<int:uid>/redefinir")
@exige(*LINKS_USUARIOS)
def gerar_redefinicao(uid):
    """Gere só a pedido da própria pessoa. Substitui qualquer link anterior da conta. Nada é enviado: quem gerou copia ou abre no WhatsApp."""
    if corpo().get("pedido_do_titular") is not True:
        return jsonify(erro="Confirme que a própria pessoa pediu a redefinição."), 400
    if uid == g.eu["id"]:
        return jsonify(erro="Para trocar a sua senha, use a opção da sua linha, com a senha atual."), 400
    if muitos_envios(f"redefinir {g.eu['id']}", 10):
        return jsonify(erro="Muitos links seguidos. Aguarde um minuto."), 429
    with closing(db()) as c, c:
        u = usuario_para_link(c, uid)
        if not u:
            return jsonify(erro="Usuário não encontrado."), 404
        if not u["ativo"] or not u["senha"]:
            return jsonify(erro="Conta sem acesso (convite pendente ou inativa): use o convite ou reative."), 409
        token, agora = secrets.token_urlsafe(32), time.time()
        c.execute("DELETE FROM redefinicoes WHERE usuario_id=? OR expira<?", (uid, agora))  # o link anterior deixa de valer
        c.execute("INSERT INTO redefinicoes (token, usuario_id, criado_por, expira) VALUES (?,?,?,?)", (resumo(token), uid, g.eu["id"], agora + REDEFINICAO))
        auditar(c, "redefinir_link", f"Link de redefinição de senha gerado para {u['nome']} (vale 30 minutos, uso único).", cong=u["congregacao_id"])
    return jsonify(token=token, nome=u["nome"], expira=agora + REDEFINICAO, whatsapp=(None if u["telefone_revisar"] else whatsapp(u["telefone"])),
                   link=f"{PUBLIC_URL}/#redefinir={token}" if PUBLIC_URL else ""), 201


REDEFINICAO_INVALIDA = "Esse link venceu, já foi usado ou não existe. Peça um novo ao seu administrador."


def redefinicao_valida(c, token):
    r = c.execute(
        """SELECT r.usuario_id, u.nome, u.tipo, u.congregacao_id, a.tipo AS autor_tipo, a.congregacao_id AS autor_cong
           FROM redefinicoes r JOIN usuarios u ON u.id=r.usuario_id JOIN usuarios a ON a.id=r.criado_por AND a.ativo=1
           WHERE r.token=? AND r.usado=0 AND r.expira>? AND u.ativo=1 AND u.senha<>''""",
        (resumo(token), time.time()),
    ).fetchone()
    if not r or (r["tipo"] != "master" and not contexto(c, r)):
        return None
    return r if pode_emitir_link({"tipo": r["autor_tipo"], "congregacao_id": r["autor_cong"]}, r) else None


@app.post("/api/redefinir/consultar")
def consultar_redefinicao():
    """Abrir o link só confere: não gasta."""
    if muitos_envios(f"redef-ip {request.remote_addr}", 20):
        return jsonify(erro="Muitas tentativas. Aguarde um minuto."), 429
    with closing(db()) as c:
        r = redefinicao_valida(c, str(corpo().get("token") or ""))
    return jsonify(nome=r["nome"], forte=r["tipo"] == "master") if r else (jsonify(erro=REDEFINICAO_INVALIDA), 410)


@app.post("/api/redefinir/concluir")
def concluir_redefinicao():
    """Troca a senha e gasta o link. Encerra todas as sessões da conta: a pessoa entra de novo com a senha nova. Não mexe em perfil nem congregação."""
    if muitos_envios(f"redef-ip {request.remote_addr}", 20):
        return jsonify(erro="Muitas tentativas. Aguarde um minuto."), 429
    j = corpo()
    token, senha = str(j.get("token") or ""), j.get("senha")
    with closing(db()) as c:
        r = redefinicao_valida(c, token)
    if not r:
        return jsonify(erro=REDEFINICAO_INVALIDA), 410
    if r["tipo"] == "master" and not senha_forte(senha):
        return jsonify(erro=SENHA_FRACA), 400
    if r["tipo"] != "master" and not senha_valida(senha):
        return jsonify(erro="A senha precisa ter 4 números."), 400
    if j.get("confirmacao") != senha:
        return jsonify(erro="As senhas não são iguais."), 400
    senha_hash = generate_password_hash(senha)  # lento: fora da transação
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")  # dois pedidos ao mesmo tempo: só o primeiro gasta o link
        r = redefinicao_valida(c, token)
        if not r:
            return jsonify(erro=REDEFINICAO_INVALIDA), 410
        c.execute("UPDATE redefinicoes SET usado=1 WHERE token=?", (resumo(token),))
        c.execute("UPDATE usuarios SET senha=?, erros=0, ultimo_erro=0 WHERE id=?", (senha_hash, r["usuario_id"]))
        encerrar_sessoes(c, r["usuario_id"], "senha_redefinida")
        auditar(c, "senha_redefinida", f"{r['nome']} redefiniu a senha pelo link.", cong=r["congregacao_id"], autor=(r["usuario_id"], r["nome"]))
    return jsonify(ok=True)


@app.get("/api/usuarios/<int:uid>/logins")
@exige(*GESTAO)
def historico_logins(uid):
    """Datas e horas de entrada e saída. Só do que a pessoa administra (o admin também vê o próprio). Sem IP, senha, token nem local."""
    motivos = {"saiu": "Saiu", "expirou": "Sessão expirou", "senha_trocada": "Senha trocada", "senha_redefinida": "Senha redefinida", "congregacao_inativa": "Congregação inativada", "inativada": "Conta inativada", "excluida": "Conta excluída"}
    with closing(db()) as c, c:
        u = c.execute("SELECT * FROM usuarios WHERE id=?", (uid,)).fetchone()
        if not u or not (pode_gerir(u) or uid == g.eu["id"]):
            return jsonify(erro="Usuário não encontrado."), 404
        limpar_expiradas(c)
        itens = [{"entrou": r["entrou"], "saiu": r["saiu"], "motivo": motivos.get(r["motivo"], "")}
                 for r in c.execute("SELECT entrou, saiu, motivo FROM logins WHERE usuario_id=? ORDER BY entrou DESC LIMIT 100", (uid,))]
    return jsonify(nome=u["nome"], itens=itens)


@app.put("/api/usuarios/<int:uid>/disponibilidade")
@exige("dirigente")
def editar_disponibilidade(uid):
    j = corpo()
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        u = c.execute("""SELECT * FROM usuarios WHERE id=? AND congregacao_id=?
            AND tipo='publicador' AND vinculo='fora'""", (uid, g.eu["congregacao_id"])).fetchone()
        if not u:
            return jsonify(erro="Convidado não encontrado."), 404
        try:
            dados = dados_convidado(j, u)
        except ValueError as e:
            return jsonify(erro=str(e)), 400
        nome = " ".join(str(j.get("nome", u["nome"])).split())
        telefone = " ".join(str(j.get("telefone", u["telefone"])).split())
        if not 2 <= len(nome) <= 80 or not TEL.fullmatch(telefone):
            return jsonify(erro="Confira o nome e o telefone."), 400
        revisar = u["telefone_revisar"] if telefone == u["telefone"] else int(bool(telefone) and not re.fullmatch(r"55[1-9][0-9]9[0-9]{8}", whatsapp(telefone) or ""))
        try:
            c.execute("UPDATE usuarios SET nome=?,chave_nome=?,telefone=?,telefone_revisar=?,privilegio=?,chegada=?,saida=? WHERE id=?",
                      (titulo_limpo(nome),chave_nome(nome),telefone,revisar,*dados,uid))
        except sqlite3.IntegrityError:
            return jsonify(erro="Já existe um usuário com esse nome."), 409
        c.execute("UPDATE convites SET nome=? WHERE usuario_id=? AND usado=0", (titulo_limpo(nome),uid))
        auditar(c, "editar_usuario", f"Cadastro #{uid}: disponibilidade atualizada.", cong=u["congregacao_id"])
    return jsonify(ok=True)


@app.put("/api/usuarios/<int:uid>")
@exige(*GESTAO)
def editar_usuario(uid):
    """Nome, perfil, vínculo e telefone. Mudar o perfil pede confirmação; nunca o próprio, nem deixando o sistema sem master ativo. A congregação não muda."""
    j = corpo()
    nome, tipo, vinculo = " ".join(str(j.get("nome") or "").split()), j.get("tipo"), j.get("vinculo")
    telefone = " ".join(str(j["telefone"]).split()) if "telefone" in j else None
    try:
        origem = origem_convidado(j, vinculo)
    except ValueError as e:
        return jsonify(erro=str(e)), 400
    permitidos = TIPOS if g.eu["tipo"] == "master" else ("dirigente", "publicador")
    if not 2 <= len(nome) <= 80 or tipo not in permitidos or vinculo not in VINCULOS or (telefone is not None and not TEL.fullmatch(telefone)):
        return jsonify(erro="Confira nome, perfil, vínculo e telefone."), 400
    try:
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            u = usuario_gerido(c, uid)
            if not u:
                return jsonify(erro="Usuário não encontrado."), 404
            if (vinculo != u["vinculo"] or origem not in (None, u["congregacao_origem"])) and g.eu["tipo"] != "master":
                return jsonify(erro="Só o master muda o vínculo."), 403
            if tipo != u["tipo"]:
                if uid == g.eu["id"]:  # assim sempre sobra pelo menos um master
                    return jsonify(erro="Você não pode mudar o seu próprio perfil."), 403
                if u["tipo"] == "master" and not masters_ativos(c, uid):
                    return jsonify(erro="O sistema ficaria sem master ativo."), 409
                if tipo == "master" and not u["senha"]:
                    return jsonify(erro="Perfil master só depois que a pessoa aceitar o convite."), 409
                if tipo != "master" and not u["congregacao_id"]:
                    return jsonify(erro="Essa conta é global e não tem congregação. Crie um convite novo na congregação certa."), 409
                if j.get("confirmar") is not True:
                    return jsonify(erro=f"Mudar o perfil de {u['nome']} de {u['tipo'].title()} para {tipo.title()}? Vale na hora.", confirmar=True), 409
            novo_tel = u["telefone"] if telefone is None else telefone
            try:
                dados = dados_convidado(j, u)
            except ValueError as e:
                return jsonify(erro=str(e)), 400
            revisar_tel = u["telefone_revisar"] if novo_tel == u["telefone"] else int(bool(novo_tel) and vinculo == "fora" and not re.fullmatch(r"55[1-9][0-9]9[0-9]{8}", whatsapp(novo_tel) or ""))
            mudou = ["Dados da campanha atualizados"] if dados != tuple(u[k] for k in CAMPOS_CONVIDADO) else []
            mudou += [f"{rot}: {a or '—'} → {b or '—'}" for rot, a, b in (
                ("Nome", u["nome"], titulo_limpo(nome)), ("Perfil", u["tipo"].title(), tipo.title()), ("Vínculo", VINCULOS[u["vinculo"]], VINCULOS[vinculo])) if a != b]
            nova_origem = (u["congregacao_origem"] if origem is None else origem) if vinculo == "fora" else ""
            if nova_origem != u["congregacao_origem"]:
                mudou.append("Congregação de origem atualizada")
            if novo_tel != u["telefone"]:
                mudou.append("Telefone atualizado")  # o número não vai para a auditoria
            if not mudou:
                return jsonify(ok=True)
            c.execute("UPDATE usuarios SET nome=?, chave_nome=?, tipo=?, vinculo=?, telefone=?, congregacao_origem=?,privilegio=?,chegada=?,saida=?,telefone_revisar=? WHERE id=?", (titulo_limpo(nome), chave_nome(nome), tipo, vinculo, novo_tel, nova_origem, *dados, revisar_tel, uid))
            c.execute("UPDATE convites SET nome=?, tipo=? WHERE usuario_id=? AND usado=0", (titulo_limpo(nome), tipo, uid))
            auditar(c, "editar_usuario", f"{u['nome']}: " + "; ".join(mudou), cong=u["congregacao_id"])
    except sqlite3.IntegrityError:
        return jsonify(erro="Já existe um usuário com esse nome."), 409
    return jsonify(ok=True)


def fichas_de(c, uid):
    return [{**resumo_ficha(f, completo=False), "tipo": f["tipo"]} for f in c.execute("SELECT * FROM acompanhamentos WHERE responsavel_id=? AND estado='ativo' AND lixeira IS NULL", (uid,))]


@app.post("/api/usuarios/<int:uid>/ativo")
@exige(*GESTAO)
def ativar_usuario(uid):
    """Inativar encerra as sessões e bloqueia novos acessos (inclusive a fila offline), sem apagar visitas nem autoria. Reativar devolve a mesma conta."""
    j = corpo()
    ativo = j.get("ativo")
    if not isinstance(ativo, bool) or j.get("confirmar") is not True:
        return jsonify(erro="Confirme a ação."), 400
    if uid == g.eu["id"]:
        return jsonify(erro="Você não pode inativar a sua própria conta."), 403
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        u = usuario_gerido(c, uid)
        if not u:
            return jsonify(erro="Usuário não encontrado."), 404
        if not ativo:
            if u["tipo"] == "master" and not masters_ativos(c, uid):
                return jsonify(erro="O sistema ficaria sem master ativo."), 409
            fichas = fichas_de(c, uid)
            if fichas:  # ficha de conta inativa ninguém acompanharia
                return jsonify(erro=f"{u['nome']} responde por {len(fichas)} acompanhamento(s) ativo(s). Transfira antes de inativar.", fichas=fichas), 409
            encerrar_sessoes(c, uid, "inativada")
            c.execute("UPDATE convites SET usado=1 WHERE usuario_id=? AND usado=0", (uid,))
            c.execute("DELETE FROM redefinicoes WHERE usuario_id=?", (uid,))
            c.execute("UPDATE transferencias SET estado='cancelada' WHERE para=? AND estado='pendente'", (uid,))
        c.execute("UPDATE usuarios SET ativo=? WHERE id=?", (int(ativo), uid))
        auditar(c, "ativar" if ativo else "inativar", f"{u['nome']} {'reativado' if ativo else 'inativado'}.", cong=u["congregacao_id"])
    return jsonify(ok=True)


@app.delete("/api/usuarios/<int:uid>")
@exige(*GESTAO)
def excluir_usuario(uid):
    """Só o Master pode confirmar a exclusão dos dados próprios junto com a conta."""
    j = corpo()
    completa = j.get("apagar_registros") is True
    if completa and g.eu["tipo"] != "master":
        return jsonify(erro="Só o Master pode excluir a conta com seus registros."), 403
    if completa and j.get("confirmar") is not True:
        return jsonify(erro="Confirme a exclusão definitiva da conta e dos registros."), 400
    if uid == g.eu["id"]:  # assim sempre sobra pelo menos um master
        return jsonify(erro="Você não pode excluir a sua própria conta."), 403
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        u = usuario_gerido(c, uid)
        if not u:
            return jsonify(erro="Usuário não encontrado."), 404
        if u["tipo"] == "master" and u["ativo"] and u["senha"] and not masters_ativos(c, uid):
            return jsonify(erro="O sistema ficaria sem master ativo."), 409
        motivos = [t for t, sql in (
            ("visitas registradas ou digitadas", "SELECT COUNT(*) FROM visitas WHERE usuario_id=? OR digitado_por=?"),
            ("fichas de papel vinculadas", "SELECT COUNT(*) FROM publicadores WHERE usuario_id=? OR criado_por=?"),
            ("acompanhamentos", "SELECT COUNT(*) FROM acompanhamentos WHERE responsavel_id=?"),
            ("transferências", "SELECT COUNT(*) FROM transferencias WHERE de=? OR para=?"),
        ) if c.execute(sql, (uid,) * sql.count("?")).fetchone()[0]]
        if completa:
            retirados = apagar_dados_usuario(c, uid)
        elif motivos:
            return jsonify(erro=f"{u['nome']} tem histórico ({', '.join(motivos)}). Excluir apagaria a autoria: inative a conta.", pode_inativar=bool(u["ativo"])), 409
        c.execute("DELETE FROM acessos WHERE usuario_id=?", (uid,))
        if completa:
            c.execute("DELETE FROM convites WHERE usuario_id=? OR criado_por=?", (uid, uid))
            c.execute("DELETE FROM redefinicoes WHERE usuario_id=? OR criado_por=?", (uid, uid))
        else:
            c.execute("UPDATE convites SET usado=1 WHERE usuario_id=?", (uid,))
            c.execute("DELETE FROM redefinicoes WHERE usuario_id=?", (uid,))
        encerrar_sessoes(c, uid, "excluida")
        c.execute("DELETE FROM logins WHERE usuario_id=?", (uid,))
        c.execute("DELETE FROM usuarios WHERE id=?", (uid,))
        detalhe = (f"Conta #{uid} e dados próprios excluídos: {retirados['visitas']} visita(s), {retirados['fichas']} ficha(s), "
                   f"{retirados['estudos']} estudo(s).") if completa else f"Conta de {u['nome']} ({u['tipo'].title()}) excluída."
        auditar(c, "excluir_usuario", detalhe, cong=u["congregacao_id"])
    return jsonify(ok=True, removidos=retirados if completa else {})


def apagar_dados_usuario(c, uid):
    """Limpa registros de titularidade da conta; nunca apaga visita anotada para outro publicador."""
    proprie = (uid, uid)
    c.execute(f"DELETE FROM correcoes WHERE visita_id IN (SELECT id FROM visitas WHERE {DA_CONTA})", proprie)
    visitas = c.execute(f"DELETE FROM visitas WHERE {DA_CONTA}", proprie).rowcount
    c.execute("UPDATE visitas SET digitado_por=NULL WHERE digitado_por=?", (uid,))
    c.execute("DELETE FROM publicadores WHERE usuario_id=?", (uid,))
    c.execute("UPDATE publicadores SET criado_por=0 WHERE criado_por=?", (uid,))
    estudos = c.execute("DELETE FROM estudos WHERE registrado_por=?", (uid,)).rowcount
    # O acompanhamento fica com o Master quando ainda há visita ou estudo de outra pessoa.
    c.execute("""UPDATE acompanhamentos SET responsavel_id=? WHERE responsavel_id=? AND (
        EXISTS (SELECT 1 FROM visitas WHERE acomp_id=acompanhamentos.id) OR
        EXISTS (SELECT 1 FROM estudos WHERE acomp_id=acompanhamentos.id))""", (g.eu["id"], uid))
    c.execute("""DELETE FROM marcos WHERE chave IN (
        SELECT 'transferencia_obs:' || a.congregacao_id || ':' || t.id
        FROM transferencias t JOIN acompanhamentos a ON a.id=t.acomp_id
        WHERE a.responsavel_id=? OR t.de=? OR t.para=?)""",(uid,uid,uid))
    for tabela in ("historico", "transferencias", "acessos"):
        c.execute(f"DELETE FROM {tabela} WHERE acomp_id IN (SELECT id FROM acompanhamentos WHERE responsavel_id=?)", (uid,))
    fichas = c.execute("DELETE FROM acompanhamentos WHERE responsavel_id=?", (uid,)).rowcount
    c.execute("UPDATE acompanhamentos SET lixeira_por=NULL, lixeira_por_nome='' WHERE lixeira_por=?", (uid,))
    c.execute("DELETE FROM transferencias WHERE de=? OR para=?", (uid, uid))
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='programacao_vinculos'").fetchone():
        c.execute("DELETE FROM programacao_vinculos WHERE usuario=?", (uid,))
    return {"visitas": visitas, "fichas": fichas, "estudos": estudos}


@app.get("/api/auditoria")
@exige("master")
def auditoria():
    """Todas as congregações (o master é global); ?congregacao=N filtra."""
    cid = request.args.get("congregacao", type=int)
    with closing(db()) as c:
        return jsonify([dict(r) for r in c.execute(
            "SELECT a.quando, a.autor, a.acao, a.detalhe, k.nome AS congregacao FROM auditoria a LEFT JOIN congregacoes k ON k.id=a.congregacao_id "
            "WHERE (? IS NULL OR a.congregacao_id=?) ORDER BY a.id DESC LIMIT 200", (cid, cid))])


def criar_master():
    """python app.py master: cria o primeiro master (global), ou troca a senha se o nome já existe."""
    nome = " ".join(input("Nome do master: ").split())
    senha = getpass.getpass("Senha (8+ caracteres, letras e números; não aparece ao digitar): ")
    if len(nome) < 2 or len(nome) > 80 or not senha_forte(senha):
        sys.exit("Nada feito. " + SENHA_FRACA)
    if not salvar_usuario(nome, "", senha, "master"):
        with closing(db()) as c, c:
            c.execute("UPDATE usuarios SET senha=?, tipo='master', erros=0, ativo=1 WHERE chave_nome=?", (generate_password_hash(senha), chave_nome(nome)))
    print("Pronto. Entre no site com esse nome e senha.")


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.get("/piloto-registro")
@exige("master")
def piloto_registro():
    """Piloto privado, sem endpoints de escrita ou acesso às fichas reais."""
    from pathlib import Path

    from html import escape
    from registro_rapido import MODELO as modelo_rapido

    # Reutiliza o cabeçalho e estilos, sem carregar o JS de envio do Registro rápido.
    layout, separador, _ = modelo_rapido.read_text(encoding="utf-8").partition("</header>")
    if not separador or '<body class="rapido">' not in layout:
        raise RuntimeError("Cabeçalho do Registro rápido não encontrado")
    with closing(db()) as c:
        congregacao = c.execute("SELECT nome FROM congregacoes WHERE id=?", (g.cong,)).fetchone()
    layout = layout.replace(
        "<title>Registro rápido | Anotar</title>", "<title>Piloto | Anotar</title>"
    ).replace(
        '<p class="cong" id="cong-nome" hidden></p>',
        '<p class="cong" id="cong-nome">' + escape(congregacao["nome"] if congregacao else "") + "</p>",
    )
    texto = Path(__file__).with_name("piloto_registro.html").read_text(encoding="utf-8")
    chave = f"{g.eu['id']}:{g.cong}"
    texto = texto.replace("__PILOTO_CHAVE__", chave).replace(
        "__PILOTO_TERRITORIOS__", json.dumps(territorios_registro_rapido(g.cong))
    )
    # O piloto usa o mesmo rodapé do app, só com os destinos do teste e Voltar.
    principal = Path(app.static_folder, "index.html").read_text(encoding="utf-8")
    rodape = principal.split("/* ---------- barra de baixo ---------- */", 1)[1].split(
        "@media (prefers-reduced-motion: reduce)", 1
    )[0]
    rodape = rodape.replace("\nnav {", "\nnav.piloto-tabs {")
    mobile = re.search(r"(?m)^  nav \{ padding-bottom: max\(\.35rem, env\(safe-area-inset-bottom\)\); \}.*?^  #tabs \.tab svg \{[^\n]+", principal, re.S)
    if mobile:
        rodape += "@media(max-width: 540px){" + mobile.group().replace("  nav {", "  nav.piloto-tabs {") + "}"
    botoes = []
    for destino, id_ in (("registrar", "aba-reg"), ("meus", "aba-meus")):
        tab = re.search(r'<button class="tab" data-p="' + destino + r'"[^>]*>\s*(<svg.*?</button>)', principal, re.S)
        atual = ' aria-current="page"' if destino == "registrar" else ""
        if not tab:
            raise RuntimeError("Botão do rodapé não encontrado: " + destino)
        botoes.append(f'<button class="tab" id="{id_}" type="button"{atual}>' + tab[1])
    texto = (texto.replace("__PILOTO_LAYOUT__", layout + separador)
                  .replace("__PILOTO_ESTILO_RODAPE__", rodape)
                  .replace("__PILOTO_BOTOES_RODAPE__", "\n".join(botoes)))
    return app.response_class(texto, mimetype="text/html", headers={"Cache-Control": "private, no-store"})


@app.get("/api/piloto-registro/ruas")
@exige("master")
def piloto_ruas():
    busca = (request.args.get("q") or "").strip()[:80]
    return jsonify(ruas=sugerir_ruas_rapido(busca)[:5] if len(busca) >= 3 else [])


COLUNAS = "id, data, nome, endereco, numero, falou, obs, visita, hora, complemento, bloco, apto, card, usuario_id, publicador_id, digitado_por, acomp_id, resultado, grupo, territorio, retorno_opcao"
# registro sem conta atual (antigo, ou de conta excluída): só o nome gravado identifica quem fez
SEM_CONTA = "(publicador_id IS NULL AND (usuario_id IS NULL OR usuario_id NOT IN (SELECT id FROM usuarios)))"
# visitas feitas pela conta: as dela e as lançadas em papel quando ela ainda não usava o app
DA_CONTA = "usuario_id=? OR publicador_id IN (SELECT id FROM publicadores WHERE usuario_id=?)"


def plano(txt):
    """Forma de comparar textos: sem acento, maiúscula, vírgula ou ponto; Avenida e Av. são iguais."""
    return chave_nome(re.sub(r"[.,]", " ", re.sub(r"\bavenida\b", "av", txt, flags=re.I)))


RESULTADO_SQL = "COALESCE(NULLIF(resultado, ''), CASE WHEN falou THEN 'conversa' ELSE 'nc' END)"


def filtros(a):
    """WHERE da lista geral a partir da URL: q (rua/número), de, ate, publicador, territorio e falou. ValueError se inválido."""
    onde, args = [], []
    q = plano(a.get("q", "")[:160])
    if q:
        m = re.fullmatch(r"(.*\D) ?(\d+)", q)  # "rua 12": o número tem de ser 12, não 120
        if m:
            onde.append("(instr(plano(endereco), ?) > 0 OR (instr(plano(endereco), ?) > 0 AND ltrim(numero, '0') = ?))")
            args += [q, m[1].strip(), m[2].lstrip("0")]
        else:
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
    terr = a.get("territorio", "")
    if terr=="pendente":
        onde.append("territorio = ''")
    elif terr:
        if not re.fullmatch(r"\d{1,6}", terr, re.ASCII):
            raise ValueError(terr)
        onde.append("territorio <> '' AND CAST(territorio AS INTEGER) = ?")  # "07" e "7" são o mesmo território
        args.append(int(terr))
    tipo, _, valor = a.get("publicador", "").partition(":")
    if g.eu["tipo"] == "publicador":  # filtrar por autor revelaria quem fez o registro: o publicador não tem esse filtro
        tipo = ""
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
    if g.eu["tipo"] == "publicador":  # publicador vê a congregação, sem revisita nem estudo bíblico (de ninguém)
        onde.append(f"{RESULTADO_SQL} NOT IN ('re', 'eb')")
    return onde, args


def onde_sql(partes):
    return " WHERE " + " AND ".join(f"({p})" for p in partes) if partes else ""


ordem = lambda r: (r["data"], r["hora"], r["id"])


def resolver(ap, k):
    """Segue as uniões feitas pelo Master até o card que ficou."""
    vistos = set()
    while k in ap and k not in vistos:
        vistos.add(k)
        k = ap[k]
    return k


def ident_por_leitura():
    """Reaproveita normalização durante uma leitura, sem cache entre pedidos ou congregações."""
    cache = {}
    def localizar(r):
        k = tuple(r[x] for x in ("endereco", "numero", "complemento", "bloco", "apto"))
        if k not in cache:
            cache[k] = ident(r)
        return cache[k]
    return localizar


def agrupador(c, identificar=None):
    """Visitas vivas (da mais antiga à mais nova) e a função que diz o card de cada uma.
    Vínculo explícito (card confirmado, "Nova tentativa", união do Master) vale antes do endereço digitado.
    Sem número, ou sem unidade num número que tem unidades, a visita não se junta sozinha."""
    identificar = identificar or ident_por_leitura()
    todas = sorted(c.execute(f"SELECT {COLUNAS} FROM vivas").fetchall(), key=ordem)
    ap = dict(c.execute("SELECT de, para FROM unioes WHERE congregacao_id=?", (g.cong,)).fetchall())
    return todas, chave_dos_cards(todas, ap, identificar)


def chave_dos_cards(todas, ap, identificar):
    """Mesma identidade dos cards para os registros e indicadores."""
    com = {k.rsplit("|", 3)[0] for k in map(identificar, todas) if k and not k.endswith("|||")}

    def chave(r):
        k = r["card"]
        if not k:
            k = identificar(r)
            if not k or (k.endswith("|||") and k[:-3] in com):
                k = f"v{r['grupo'] or r['id']}"
        return resolver(ap, k)
    return chave


def indice_fichas(fichas):
    por_id, por_local = {}, {}
    for i, f in enumerate(fichas):
        por_id[f["id"]] = i
        por_local.setdefault(f["local"], []).append(i)
    def buscar(ids, locais):
        posicoes = {por_id[i] for i in ids if i in por_id}
        for local in locais:
            posicoes.update(por_local.get(local, ()))
        return [fichas[i] for i in sorted(posicoes)]
    return buscar


def situacao(fichas, rows, meus_pubs, local="", identificar=None):
    """O que vale para o card inteiro: bloqueio, acompanhamento e se a pessoa pode registrar nova tentativa.
    fichas: as não encerradas; entram as ligadas a alguma tentativa do card ou ao mesmo endereço."""
    ids = {r["acomp_id"] for r in rows} - {None}
    localizar = identificar or ident
    locais = ({localizar(r) for r in rows} | {local}) - {""}
    doc = fichas(ids, locais) if callable(fichas) else [f for f in fichas if f["id"] in ids or f["local"] in locais]
    minhas = [f["id"] for f in doc if f["estado"] == "ativo" and f["responsavel_id"] == g.eu["id"]]
    estudo_aceito = any(f["estado"] == "aceito" for f in doc)
    nao = any(f["estado"] == "nao_visitar" for f in doc)
    acomp = any(f["estado"] == "ativo" for f in doc)
    e_meu = any(r["usuario_id"] == g.eu["id"] or r["publicador_id"] in meus_pubs for r in rows)
    return {
        "nao_visitar": nao, "acompanhado": acomp, "estudo_aceito": estudo_aceito, "acomp": minhas[0] if minhas else None,
        # o servidor confere de novo no envio: o card pode estar desatualizado
        "pode_tentar": not nao and (not acomp or bool(minhas)) and (e_meu or not (rows and rows[-1]["falou"])),
    }


def quem_e_quem(c):
    """Tipo de cada conta e conta de cada publicador sem acesso: o ícone mostra o perfil de quem fez a visita."""
    tipos = {r["id"]: r["tipo"] for r in c.execute("SELECT id, tipo FROM usuarios")}
    pub = {r["id"]: r["usuario_id"] for r in c.execute("SELECT id, usuario_id FROM publicadores")}
    return lambda r: tipos.get(r["usuario_id"] or pub.get(r["publicador_id"]), "publicador")  # sem conta: pasta


@app.get("/api/piloto-registros")
@exige(*LIDERANCA)
def piloto_registros():
    """Consulta de teste, somente leitura e sempre limitada à congregação da sessão."""
    resposta = app.make_response(listar_visitas(piloto=True))
    resposta.headers["Cache-Control"] = "private, no-store"
    return resposta


@app.get("/api/visitas")
@exige()
def listar():
    return listar_visitas()


def listar_visitas(*, piloto=False):
    meu = not piloto and "aparelho" in request.args
    if not meu and g.eu["tipo"] not in LIDERANCA:
        return jsonify(erro="Registros da congregação disponíveis só para a liderança."), 403
    agrupado = piloto or request.args.get("agrupar")
    if agrupado and not piloto and not meu and request.args.get("unificado") == "1" and request.args.get("resumo_dias") == "1":
        return cards(meu, None, piloto=piloto)
    mais = False
    with closing(db()) as c:
        c.create_function("plano", 1, plano, deterministic=True)
        c.create_function("tem_nome", 2, lambda nomes, n: any(chave_nome(x) == n for x in nomes.split("\n")), deterministic=True)
        if agrupado:
            pass  # cards prepara os filtros e totais próprios; não ler a mesma base duas vezes.
        elif meu:  # os da conta, mais os antigos (sem conta) que saíram deste aparelho
            onde = [DA_CONTA + " OR (usuario_id IS NULL AND publicador_id IS NULL AND aparelho<>'' AND aparelho=?)"]
            args = [g.eu["id"], g.eu["id"], request.args.get("aparelho", "")[:64]]
            # dias do mais novo para o mais antigo; dentro do dia, do primeiro ao último feito
            rows = c.execute(f"SELECT {COLUNAS} FROM vivas{onde_sql(onde)} ORDER BY data DESC, hora ASC, id ASC", args).fetchall()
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
            partes_, valores = (onde + ["(data, hora, id) < (?,?,?)"], args + cursor) if antes else (onde, args)
            rows = c.execute(
                f"SELECT {COLUNAS} FROM vivas{onde_sql(partes_)} ORDER BY data DESC, hora DESC, id DESC LIMIT ?", (*valores, limite + 1)
            ).fetchall()
            mais, rows = len(rows) > limite, rows[:limite]
        if not agrupado:
            total, atendidos = c.execute(f"SELECT COUNT(*), COALESCE(SUM(falou), 0) FROM vivas{onde_sql(onde)}", args).fetchone()
        responsaveis = g.eu["tipo"] in LIDERANCA
        nomes = {r["id"]: r["nome"] for r in c.execute("SELECT id, nome FROM usuarios")}
        meus_pubs = {r["id"] for r in c.execute("SELECT id FROM publicadores WHERE usuario_id=?", (g.eu["id"],))}
        fichas = c.execute("SELECT id, local, estado FROM fichas_vivas WHERE estado<>'encerrado'").fetchall()
        libero = {r[0] for r in c.execute("SELECT acomp_id FROM acessos WHERE usuario_id=? UNION SELECT id FROM fichas_vivas WHERE responsavel_id=?", (g.eu["id"], g.eu["id"]))}
        tipo_autor = quem_e_quem(c)
        do_rapido = {r[0] for r in c.execute(
            """SELECT r.visita_id FROM rapido_transferencias r JOIN vivas v ON v.id=r.visita_id
                UNION SELECT n.visita FROM nc_retornos n JOIN vivas v ON v.id=n.visita WHERE n.por_link=1
                UNION SELECT n.visita FROM nc_voltas n JOIN vivas v ON v.id=n.visita WHERE n.por_link=1"""
        )} if g.eu["tipo"] == "master" else set()
    marcados = {e: ({f["id"] for f in fichas if f["estado"] == e}, {f["local"] for f in fichas if f["estado"] == e and f["local"]}) for e in ("ativo", "nao_visitar")}

    def item(r):
        autor = meu or r["usuario_id"] == g.eu["id"] or r["publicador_id"] in meus_pubs
        alheio = g.eu["tipo"] == "publicador" and not autor  # o que é de outro publicador: só o necessário para achar o endereço
        # A liderança já consulta as tentativas da congregação (vivas limita o escopo).
        # Publicadores continuam vendo só suas próprias observações ou as fichas compartilhadas.
        ve_obs = responsaveis or autor or (r["acomp_id"] is not None and r["acomp_id"] in libero)
        local = ident(r)
        tem = lambda e: r["acomp_id"] in marcados[e][0] or local in marcados[e][1]
        digitou = r["digitado_por"]
        em_nome = digitou and (r["publicador_id"] or digitou != r["usuario_id"])
        d = {
            "id": r["id"],
            "data": r["data"],
            "nomes": [] if alheio else [titulo_limpo(n) for n in r["nome"].split("\n")],  # também arruma registros antigos
            "autor_tipo": "" if alheio else tipo_autor(r),
            "endereco": rua_limpa(r["endereco"]),  # também arruma registros antigos
            "numero": r["numero"],
            "falou": bool(r["falou"]),
            "obs": r["obs"] if ve_obs and not alheio else "",
            "retorno_opcao": r["retorno_opcao"] if ve_obs and not alheio else "",
            "visita": r["visita"],
            "hora": r["hora"],
            "complemento": r["complemento"],
            "bloco": r["bloco"],
            "apto": r["apto"],
            "territorio": r["territorio"],
            "unidade": rotulo_unidade(r),
            "acompanhado": tem("ativo"),
            "nao_visitar": tem("nao_visitar"),
            "digitado_por": nomes.get(digitou, "conta excluída") if em_nome and (responsaveis or autor or digitou == g.eu["id"]) and not alheio else "",
        }
        if r["id"] in do_rapido:
            d["registro_rapido"] = True
        return d

    if agrupado:
        return cards(meu, item, piloto=piloto)
    resp = jsonify([item(r) for r in rows])
    # totais reais do que foi filtrado, mesmo com a lista em páginas
    resp.headers["X-Total"], resp.headers["X-Atendidos"], resp.headers["X-Mais"] = str(total), str(atendidos), str(int(mais))
    return resp


def nc_marcos_pessoais(c):
    """Origens e tentativas de lista, inclusive encerradas; lista ativa impede retorno pessoal."""
    origens={r[0] for r in c.execute("""SELECT a.origem FROM nc_casas a
        JOIN nc_listas l ON l.id=a.lista WHERE l.cong=?""" ,(g.cong,))}
    retornos={r[0] for r in c.execute("""SELECT r.visita FROM nc_retornos r
        JOIN nc_casas a ON a.id=r.casa JOIN nc_listas l ON l.id=a.lista WHERE l.cong=? AND r.visita IS NOT NULL
        UNION SELECT r.visita FROM nc_voltas r JOIN nc_casas a ON a.id=r.casa
        JOIN nc_listas l ON l.id=a.lista WHERE l.cong=? AND r.visita IS NOT NULL""",(g.cong,g.cong))}
    agora=time.time()
    ativas={r[0] for r in c.execute("""SELECT a.origem FROM nc_casas a JOIN nc_listas l ON l.id=a.lista
        WHERE l.cong=? AND a.retirada IS NULL AND l.expira>? AND (l.fechada IS NULL OR l.fechada>?)""",(g.cong,agora,agora))}
    return origens|retornos,ativas


def pode_tentar_nc_pessoal(rows, ultima_id, meus_pubs, marcos, ativas, sit):
    if not rows or rows[-1]["id"]!=ultima_id or resultado_de(rows[-1])!="nc":
        return False
    u=rows[-1]
    return (u["usuario_id"]==g.eu["id"] or u["publicador_id"] in meus_pubs) and not (
        sit["nao_visitar"] or sit["acompanhado"] or sit["estudo_aceito"] or
        u["id"] in marcos or any(r["id"] in ativas for r in rows))


def cards(meu, item, *, piloto=False):
    """shortcut: lê todas as visitas a cada pedido; serve para alguns milhares. Se crescer, gravar a chave do card numa coluna."""
    a = request.args
    with closing(db()) as c:
        c.create_function("plano", 1, plano, deterministic=True)
        c.create_function("tem_nome", 2, lambda nomes, n: any(chave_nome(x) == n for x in nomes.split("\n")), deterministic=True)
        identificar = ident_por_leitura()
        todas, chave = agrupador(c, identificar)
        periodo = a.get("periodo", "")
        unificado = a.get("unificado") == "1"
        parametros = dict(a)
        filtro_resultado = a.get("resultado", "") if unificado and not meu else ""
        if filtro_resultado and filtro_resultado not in RESULTADOS:
            return jsonify(erro="Filtro de resultado inválido."), 400
        de = ate = ""
        try:
            if meu or unificado:
                if periodo not in ("", "campanha", "hoje", "ontem", "semana", "personalizado"):
                    raise ValueError("período")
                if periodo in ("hoje", "ontem", "semana"):
                    hoje = date.fromisoformat(hoje_pt())
                    primeiro = hoje - timedelta(days={"hoje": 0, "ontem": 1, "semana": 6}[periodo])
                    ultimo = primeiro if periodo == "ontem" else hoje
                    de, ate = primeiro.isoformat(), ultimo.isoformat()
                elif unificado and periodo == "personalizado":
                    de, ate = a.get("de", ""), a.get("ate", "") or a.get("de", "")
                    for dia in (de, ate):
                        if dia and date.fromisoformat(dia).isoformat() != dia:
                            raise ValueError("data")
                    if de and ate and de > ate:
                        raise ValueError("data")
                if unificado:
                    parametros.update(de=de, ate=ate)
            if meu:
                # Não aplicar os filtros da congregação à autoria ou ao acesso dos próprios registros.
                onde, args = [DA_CONTA + " OR (usuario_id IS NULL AND publicador_id IS NULL AND aparelho<>'' AND aparelho=?)"], [g.eu["id"], g.eu["id"], a.get("aparelho", "")[:64]]
                if de:
                    onde.append("data >= ?")
                    args.append(de)
                if ate:
                    onde.append("data <= ?")
                    args.append(ate)
                antes = ""
            else:
                # Atendeu/Não em casa usa a última tentativa visível do local no período.
                onde, args = filtros({k: v for k, v in parametros.items() if k != "falou"})
                antes = a.get("antes", "")
                if antes:
                    d, h, i = antes.split("|")
                    antes = (d, h, int(i))
        except ValueError:
            return jsonify(erro="Filtro inválido."), 400
        servem = {r["id"] for r in c.execute(f"SELECT id FROM vivas{onde_sql(onde)}", args)}
        meus_pubs = {r["id"] for r in c.execute("SELECT id FROM publicadores WHERE usuario_id=?", (g.eu["id"],))}
        fichas = c.execute("SELECT id, local, estado, responsavel_id FROM fichas_vivas WHERE estado<>'encerrado'").fetchall()
        buscar_fichas = indice_fichas(fichas)

        grupos = {}
        for r in todas:
            grupos.setdefault(chave(r), []).append(r)
        # Uma visita NC atribuída à lista deixa a fila pessoal para sempre,
        # inclusive depois do encerramento/retirada. O histórico geral fica intacto.
        nc_designadas=set()
        marcos,ativas=set(),set()
        if meu:
            marcos,ativas=nc_marcos_pessoais(c)
            for todos in grupos.values():
                limite=max((ordem(r) for r in todos if r["id"] in marcos),default=None)
                if limite is not None:
                    nc_designadas.update(r["id"] for r in todos if resultado_de(r)=="nc" and ordem(r)<=limite)
        hoje_dele = hoje_pt() if meu and periodo == "hoje" else a.get("hoje", "")
        lista = []
        for k, todos in grupos.items():
            # em "Meus registros" (e sempre para o publicador) o card só tem as tentativas da própria pessoa
            rows = [r for r in todos if r["id"] in servem and r["id"] not in nc_designadas] if meu or g.eu["tipo"] == "publicador" else todos
            if unificado and (de or ate):
                rows = [r for r in rows if (not de or r["data"] >= de) and (not ate or r["data"] <= ate)]
            if not rows or not any(r["id"] in servem for r in rows):
                continue
            ultima = rows[-1]
            if not meu and a.get("falou") in ("sim", "nao") and bool(ultima["falou"]) != (a["falou"] == "sim"):
                continue
            if filtro_resultado:
                # Mesma classificação visível no card, antes da paginação.
                sit = situacao(buscar_fichas, todos, meus_pubs, identificar=identificar)
                atual = ("nao_visitar" if sit["nao_visitar"] else "eb" if sit["estudo_aceito"] else
                         ultima["resultado"] or ("conversa" if ultima["falou"] else "nc"))
                if atual != filtro_resultado:
                    continue
            lista.append((ordem(ultima), k, rows, todos))
        antigos = unificado and a.get("ordem") == "antigos"
        lista.sort(key=lambda x: x[0], reverse=not antigos)
        if antigos:
            lista.sort(key=lambda x: x[0][0], reverse=True)  # dia mais novo em cima; dentro dele, horas crescentes
        # Agrupa o card pela data e pelo turno da última tentativa dentro dos filtros.
        # O detalhe continua trazendo o histórico do endereço, sem duplicar cards entre turnos.
        if unificado and not meu and not piloto:
            def turno(x):
                hora = x[0][1]
                return ("manha" if hora < "12:00" else "tarde") if hora else "sem_hora"
            if a.get("resumo_dias") == "1":
                dias = {}
                for x in lista:
                    d = dias.setdefault(x[0][0], {"dia": x[0][0], "locais": 0, "tentativas": 0, "turnos": {}})
                    t = d["turnos"].setdefault(turno(x), {"turno": turno(x), "locais": 0, "tentativas": 0})
                    for grupo in (d, t):
                        grupo["locais"] += 1
                        grupo["tentativas"] += len(x[2])
                for d in dias.values():
                    d["turnos"] = [d["turnos"][k] for k in ("manha","tarde","sem_hora") if k in d["turnos"]]
                # Contagens iguais não significam conteúdo igual. A revisão é limitada à congregação
                # e não inclui dados pessoais em claro na resposta de resumo.
                revisao = hashlib.sha256()
                for _, k, rows, todos in lista:
                    revisao.update(repr((k, [r["id"] for r in rows], [tuple(r) for r in todos])).encode("utf-8"))
                rev_correcao = c.execute("SELECT MAX(x.id) FROM correcoes x JOIN vivas v ON v.id=x.visita_id").fetchone()[0]
                revisao.update(str(rev_correcao).encode("utf-8"))
                for f in c.execute("SELECT id,estado,contato,telefone,responsavel_id,aceito_dia FROM fichas_vivas ORDER BY id"):
                    revisao.update(repr(tuple(f)).encode("utf-8"))
                return jsonify(dias=list(dias.values()), total=len(lista), tentativas=sum(len(x[2]) for x in lista), revisao=revisao.hexdigest())
            dia_grupo, turno_grupo = a.get("dia_grupo"), a.get("turno_grupo")
            if dia_grupo is not None or turno_grupo is not None:
                try:
                    if not dia_grupo or date.fromisoformat(dia_grupo).isoformat() != dia_grupo or turno_grupo not in (None,"manha","tarde","sem_hora"):
                        raise ValueError()
                except (ValueError, TypeError):
                    return jsonify(erro="Dia ou turno inválido."), 400
                lista = [x for x in lista if x[0][0] == dia_grupo and (turno_grupo is None or turno(x) == turno_grupo)]
        total, tentativas, atendidos = len(lista), sum(len(x[2]) for x in lista), sum(x[2][-1]["falou"] for x in lista)
        mais = False
        if not meu:
            limite = min(max(a.get("limite", 50, type=int), 1), 100)
            if antes:
                lista = [x for x in lista if (x[0][0] < antes[0] or (x[0][0] == antes[0] and x[0][1:] > antes[1:]))] if antigos else [x for x in lista if x[0] < antes]
            mais, lista = len(lista) > limite, lista[:limite]

        # As correções só são necessárias para as tentativas nos cards desta página.
        correcoes = {}
        ids_tentativas = [r["id"] for _, _, rows, _ in lista for r in rows]
        for inicio in range(0, len(ids_tentativas), 500):
            ids = ids_tentativas[inicio:inicio+500]
            for x in c.execute(f"SELECT visita_id, quando, autor, texto FROM correcoes WHERE visita_id IN ({','.join('?' for _ in ids)}) ORDER BY id", ids):
                correcoes.setdefault(x["visita_id"], []).append({"quando": x["quando"], "autor": x["autor"], "texto": x["texto"]})
        master = g.eu["tipo"] == "master"
        contatos_lideranca = unificado and not meu and not piloto and g.eu["tipo"] in LIDERANCA
        contatos = {r["id"]: r for r in c.execute("SELECT id,contato,telefone FROM fichas_vivas WHERE estado IN ('ativo','aceito')")} if contatos_lideranca else {}
        libero_ids = {r[0] for r in c.execute(
            "SELECT a.id FROM fichas_vivas a WHERE a.responsavel_id=? OR EXISTS (SELECT 1 FROM acessos x WHERE x.acomp_id=a.id AND x.usuario_id=?)",
            (g.eu["id"],g.eu["id"]))} if meu else set()
        saida = []
        for _, k, rows, todos in lista:
            itens = [{**item(r), **detalhes(c, r, correcoes, meus_pubs)} for r in rows]
            ultima = itens[-1]
            s = situacao(buscar_fichas, todos, meus_pubs, identificar=identificar)
            if master and not piloto:
                for tentativa, r in zip(itens, rows):
                    tentativa["credito"] = ("pub:" + str(r["publicador_id"]) if r["publicador_id"] else
                                            "id:" + str(r["usuario_id"]) if r["usuario_id"] else "")
            # Em Meus registros, a autoria e os totais continuam individuais. Para a casa
            # anteriormente trabalhada, mostram-se somente resultados comuns de terceiros,
            # sem observações, contatos, ficha, crédito editável ou dados de outras congregações.
            compartilhado = {}
            if meu and unificado:
                ids_proprios = {r["id"] for r in rows}
                outros = [r for r in todos if r["id"] not in ids_proprios and r["id"] not in nc_designadas and ordem(r) > ordem(rows[0])
                          and r["usuario_id"] != g.eu["id"] and r["publicador_id"] not in meus_pubs
                          and resultado_de(r) in ("nc","conversa")]
                publica = lambda r: {"id":r["id"],"data":r["data"],"hora":r["hora"],
                    "resultado":resultado_de(r),"falou":bool(r["falou"]),
                    "nomes":[titulo_limpo(n) for n in r["nome"].split("\n") if n.strip()],
                    "compartilhada":True}
                if outros:
                    compartilhado["tentativas_compartilhadas"] = [publica(r) for r in outros]
                    if ordem(outros[-1]) > ordem(rows[-1]) and resultado_de(rows[-1]) in ("nc","conversa"):
                        compartilhado["ultima_compartilhada"] = publica(outros[-1])
            morador = {}
            if contatos_lideranca and not s["nao_visitar"]:
                # Só a ficha viva explicitamente vinculada ao card. Nunca buscar contato por
                # semelhança de rua/número; se uma união deixar duas fichas, não adivinhar.
                ids = {r["acomp_id"] for r in todos if r["acomp_id"] in contatos}
                if len(ids) == 1:
                    f = contatos[next(iter(ids))]
                    morador = {"morador":{"contato": f["contato"] or "", "telefone": f["telefone"] or ""}}
                elif len(ids) > 1:
                    morador = {"morador":{"ambiguo":True}}
                elif s["estudo_aceito"] or ultima["resultado"] in ("re","eb"):
                    morador = {"morador":{"indisponivel":True}}
            if piloto:
                s["pode_tentar"] = False
                for tentativa in itens:
                    tentativa.update(pode_corrigir=False, pode_excluir=False)
            saida.append({
                **{x: ultima[x] for x in ("id", "data", "hora", "endereco", "numero", "complemento", "bloco", "apto", "territorio", "unidade", "falou", "resultado", "nomes", "autor_tipo", "visita")},
                **s,
                **morador,
                **compartilhado,
                "chave": k,
                "tentativas": itens,
                **({"fichas": sorted({r["acomp_id"] for r in todos if r["acomp_id"] in libero_ids})} if meu else {}),
                # só diz se o NC continua aberto; quem resolveu e como, não
                "pode_tentar_nc_pessoal": bool(meu and not piloto and pode_tentar_nc_pessoal(todos, ultima["id"], meus_pubs, marcos, ativas, s)),
                "nc_hoje": meu and not s["nao_visitar"] and not todos[-1]["falou"] and todos[-1]["id"] not in nc_designadas and any(r["data"] == hoje_dele for r in rows),
                # o que a exclusão do card inteiro atinge, mesmo com filtro ou em "Meus registros"
                "n_total": len(todos) if master else len(rows),
                "pode_excluir": master and not piloto,
                "pode_editar_endereco": not piloto and (master or all(
                    r["usuario_id"] == g.eu["id"] or r["publicador_id"] in meus_pubs for r in todos
                )),
            })
    resp = jsonify(saida)
    resp.headers["X-Total"], resp.headers["X-Tentativas"] = str(total), str(tentativas)
    resp.headers["X-Atendidos"], resp.headers["X-Mais"] = str(atendidos), str(int(mais))
    return resp


def pode_corrigir(c, r, meus_pubs):
    """Publicador: as próprias (inclusive as de papel em nome dele). Dirigente e master: qualquer registro da própria congregação."""
    return g.eu["tipo"] in ("master", "dirigente") or r["usuario_id"] == g.eu["id"] or r["publicador_id"] in meus_pubs


def detalhes(c, r, correcoes, meus_pubs):
    """O que cada tentativa do card acrescenta. Sem permissão, só atendido ou não: nunca RE/EB."""
    pode = pode_corrigir(c, r, meus_pubs)
    ve = pode or g.eu["tipo"] == "admin" or bool(r["acomp_id"] and ficha_visivel(c, r["acomp_id"])) or (not r["acomp_id"] and g.eu["tipo"] in LIDERANCA)
    return {
        "resultado": (r["resultado"] or ("conversa" if r["falou"] else "nc")) if ve or not r["falou"] or g.eu["tipo"] == "publicador" else "",
        "pode_corrigir": pode,
        "pode_excluir": g.eu["tipo"] == "master",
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
        c.execute("BEGIN IMMEDIATE")
        r = c.execute(f"SELECT {COLUNAS} FROM vivas WHERE id=?", (vid,)).fetchone()
        meus_pubs = {x["id"] for x in c.execute("SELECT id FROM publicadores WHERE usuario_id=?", (g.eu["id"],))}
        if not r or not pode_corrigir(c, r, meus_pubs):
            return jsonify(erro="Registro não encontrado."), 404
        atual_resultado = resultado_de(r)
        if "resultado_anterior" in j and j["resultado_anterior"] != atual_resultado:
            return jsonify(erro="O resultado mudou em outra tela. Feche e abra o histórico novamente antes de editar.", recarregar=True), 409
        # Uma interface antiga podia entregar observação vazia à liderança, mesmo se gravada.
        # Exigir a observação lida pelo editor quando ele altera uma anotação alheia vinculada.
        autor = r["usuario_id"] == g.eu["id"] or r["publicador_id"] in meus_pubs
        if "obs" not in j:
            j["obs"] = r["obs"]
        if (("obs_anterior" in j and j["obs_anterior"] != r["obs"]) or
                ("obs_anterior" not in j and not autor and r["acomp_id"] is not None
                 and r["obs"] and str(j["obs"]).strip() != r["obs"])):
            return jsonify(erro="A observação pode ter mudado. Feche e abra o histórico novamente antes de editar.",
                           recarregar=True), 409
        if j.get("so_tentativa") is True:
            # A ficha de tentativa não altera endereço nem sobrescreve uma correção feita em outra tela.
            for campo in ("endereco", "numero", "complemento", "bloco", "apto", "data", "hora", "territorio"):
                j[campo] = r[campo]
        if str(j.get("territorio", "")).strip() == r["territorio"]:
            j.pop("territorio", None)  # não mudou: não confere (registro antigo pode estar vazio ou fora de 1 a 30)
        v, erro = validar(j, r["nome"], sem_hora=not r["hora"], numero_livre=j.get("numero_livre") is True or j.get("numero") == r["numero"])  # ficha de papel continua podendo ficar sem hora
        if erro:
            return jsonify(erro=erro), 400
        v["resultado"], v["visita"] = res, r["visita"]  # o número da tentativa é o original
        if "territorio" not in j:
            v["territorio"] = r["territorio"]
        antes = {**dict(r), "endereco": rua_limpa(r["endereco"]), "resultado": r["resultado"] or ("conversa" if r["falou"] else "nc")}
        rotulos = {"data": "Data", "hora": "Hora", "territorio": "Território", "endereco": "Endereço", "numero": "Número", "bloco": "Torre/Bloco", "apto": "Apartamento",
                   "complemento": "Complemento", "resultado": "Resultado", "obs": "Observações"}
        if j.get("so_tentativa") is True:
            for campo in ("endereco", "numero", "complemento", "bloco", "apto", "data", "hora", "territorio"):
                v[campo] = antes[campo] = r[campo]
        mudou = [k for k in rotulos if v[k] != antes[k]]
        if not mudou:
            return jsonify(ok=True)
        ver = lambda k, x: br(x) if k == "data" else RESULTADOS[x] if k == "resultado" else str(x or "—")
        texto = "; ".join("Observações alteradas" if k == "obs" else f"{rotulos[k]}: {ver(k, antes[k])} → {ver(k, v[k])}" for k in mudou)

        local = ident(v)
        mudou_resultado = "resultado" in mudou
        mudou_local = bool({"endereco", "numero", "complemento", "bloco", "apto"} & set(mudou))
        # mudar o endereço desfaz o vínculo explícito; cair num card que já existe só com confirmação
        v["card"] = None if mudou_local else r["card"]
        juntar = False
        if mudou_local:
            todas, chave = agrupador(c)
            destino = chave({**dict(r), **v})
            juntar = destino != chave(r) and any(chave(x) == destino for x in todas if x["id"] != vid)
        ficha = c.execute("SELECT * FROM fichas_vivas WHERE id=?", (r["acomp_id"],)).fetchone() if r["acomp_id"] else None
        if not ficha and local:
            ficha = c.execute("SELECT * FROM fichas_vivas WHERE local=? AND estado='ativo'", (local,)).fetchone()
        minha = bool(ficha) and ficha["responsavel_id"] == g.eu["id"]
        cancelar = mudou_resultado and res == "nao_visitar"
        abrir = mudou_resultado and res == "re" and not (ficha and ficha["estado"] == "ativo")
        aceitar_estudo = mudou_resultado and res == "eb"
        if aceitar_estudo:
            if local:
                bloqueio = c.execute("SELECT 1 FROM fichas_vivas WHERE local=? AND estado='nao_visitar'", (local,)).fetchone()
                if bloqueio:
                    return jsonify(erro="Este endereço pediu para não receber visitas. Confira o cadastro antes de corrigir."), 400
                if not ficha or ficha["estado"] not in ("ativo","aceito"):
                    ficha = c.execute("SELECT * FROM fichas_vivas WHERE local=? AND estado IN ('ativo','aceito') ORDER BY estado='aceito' DESC,id DESC", (local,)).fetchone()
            if ficha and ficha["estado"] == "nao_visitar":
                return jsonify(erro="Este endereço pediu para não receber visitas. Confira o cadastro antes de corrigir."), 400
            if ficha and ficha["estado"] in ("ativo","aceito") and ficha["responsavel_id"] != g.eu["id"] and g.eu["tipo"] not in ("master","dirigente"):
                return jsonify(erro="O acompanhamento pertence a outro responsável. Solicite a correção ao dirigente ou Master."), 403
            minha = bool(ficha) and ficha["responsavel_id"] == g.eu["id"]
        mover = (
            mudou_local and minha and ficha["id"] == r["acomp_id"]
            and c.execute("SELECT COUNT(*) FROM vivas WHERE acomp_id=?", (ficha["id"],)).fetchone()[0] == 1
            and not c.execute("SELECT 1 FROM fichas_vivas WHERE local=? AND local<>'' AND estado<>'encerrado' AND id<>?", (local, ficha["id"])).fetchone()
        )
        envolve = (mudou_resultado or mudou_local) and (ficha or abrir or cancelar or aceitar_estudo)
        if (envolve or juntar) and j.get("confirmar") is not True:
            efeitos = [t for t, vale in (
                ("os retornos deste endereço serão cancelados", cancelar),
                ("um acompanhamento será aberto, a combinar", abrir),
                ("o estudo será marcado como aceito, mantendo o responsável e encerrando a revisita pendente", aceitar_estudo),
                ("o endereço do acompanhamento também será corrigido", mover),
                ("este endereço já está cadastrado: a tentativa passa para aquele card, com o mesmo número", juntar),
            ) if vale]
            aviso = "; ".join(efeitos) or "o acompanhamento e a agenda continuam como estão (se precisar, ajuste na ficha)"
            return jsonify(erro=f"{'Essa correção envolve um acompanhamento' if envolve else 'Atenção'}: {aviso}. Confirmar?"), 409

        aid = r["acomp_id"]
        if cancelar:
            alvos = {ficha["id"]} if ficha else set()
            if local:
                alvos |= {x["id"] for x in c.execute("SELECT id FROM fichas_vivas WHERE local=? AND estado<>'nao_visitar'", (local,))}
            if not alvos:
                alvos = {abrir_ficha(c, v, "re", r["usuario_id"] or g.eu["id"], "nao_visitar")}
            for i in alvos:
                encerrar(c, i, "nao_visitar", "Pediu para não receber visitas (correção). Retornos cancelados.")
            aid = aid or min(alvos)
        elif abrir and not (local and c.execute("SELECT 1 FROM fichas_vivas WHERE local=? AND estado='nao_visitar'", (local,)).fetchone()):
            aid = abrir_ficha(c, v, res, r["usuario_id"] or g.eu["id"])
            anotar(c, aid, "Acompanhamento aberto por correção de registro")
        elif aceitar_estudo:
            # Correção explícita de resultado segue a mesma regra da confirmação de estudo.
            # Não atribui ao digitador de papel nem sobrescreve contatos já consentidos.
            pub = c.execute("SELECT usuario_id FROM publicadores WHERE id=? AND congregacao_id=?", (r["publicador_id"],g.cong)).fetchone() if r["publicador_id"] else None
            responsavel = r["usuario_id"] or (pub["usuario_id"] if pub else None) or g.eu["id"]
            aid = ficha["id"] if ficha and ficha["estado"] in ("ativo","aceito") else abrir_ficha(c, v, "eb", responsavel)
            c.execute("""UPDATE acompanhamentos SET tipo='eb',estado='aceito',
                aceito_dia=CASE WHEN aceito_dia<>'' THEN aceito_dia ELSE ? END,dia='',hora='' WHERE id=?""",(v["data"],aid))
            anotar(c, aid, "Estudo aceito por correção do registro", vid)
        if mover:
            c.execute("UPDATE acompanhamentos SET local=?, endereco=?, numero=?, complemento=?, bloco=?, apto=? WHERE id=?",
                      (local, v["endereco"], v["numero"], v["complemento"], v["bloco"], v["apto"], ficha["id"]))
        if ficha:
            anotar(c, ficha["id"], f"Visita de {br(r['data'])} corrigida. {texto}")
        v["acomp_id"] = aid
        if mudou_resultado and r["retorno_opcao"]:
            v["retorno_opcao"] = "" # a correção explícita passa a prevalecer sobre o selo anterior
        del v["nome"]
        c.execute(f"UPDATE visitas SET {', '.join(k + '=?' for k in v)} WHERE id=?", (*v.values(), vid))
        c.execute("INSERT INTO correcoes (visita_id, quando, autor, texto) VALUES (?,?,?,?)", (vid, time.time(), g.eu["nome"], texto))
    return jsonify(ok=True)


@app.put("/api/visitas/<int:vid>/territorio")
@exige()
def corrigir_territorio_visita(vid):
    j=corpo()
    terr=j.get("territorio")
    if not isinstance(terr,str) or not re.fullmatch(r"[1-9]|[12]\d|30",terr,re.ASCII):
        return jsonify(erro="Escolha um território ativo."),400
    if os.path.isfile(os.path.join(pasta_mapas(g.cong),f"{terr}.inativo")):
        return jsonify(erro="Este território está inativo."),400
    with closing(db()) as c,c:
        c.execute("BEGIN IMMEDIATE")
        r=c.execute(f"SELECT {COLUNAS} FROM vivas WHERE id=?",(vid,)).fetchone()
        meus_pubs={x["id"] for x in c.execute("SELECT id FROM publicadores WHERE usuario_id=?",(g.eu["id"],))}
        if not r or not pode_corrigir(c,r,meus_pubs):
            return jsonify(erro="Registro não encontrado."),404
        if j.get("anterior")!=r["territorio"]:
            return jsonify(erro="O território mudou. Reabra o registro."),409
        if terr!=r["territorio"]:
            c.execute("UPDATE visitas SET territorio=? WHERE id=? AND congregacao_id=?",(terr,vid,g.cong))
            c.execute("UPDATE nc_casas SET territorio=? WHERE origem=? AND lista IN (SELECT id FROM nc_listas WHERE cong=?)",(int(terr),vid,g.cong))
            c.execute("INSERT INTO correcoes(visita_id,quando,autor,texto) VALUES (?,?,?,?)",(vid,time.time(),g.eu["nome"],f"Território: {r['territorio'] or 'A confirmar'} → {terr}"))
        confirmado=gravar_confirmacao_territorio(c,g.cong,r["endereco"],r["numero"],terr)
    return jsonify(ok=True,confirmado=confirmado)


def autor_territorio_turno(c,r):
    if r["usuario_id"]:return ("conta",r["usuario_id"])
    if r["publicador_id"]:
        p=c.execute("SELECT usuario_id FROM publicadores WHERE id=? AND congregacao_id=?",(r["publicador_id"],g.cong)).fetchone()
        return ("conta",p["usuario_id"]) if p and p["usuario_id"] else ("papel",r["publicador_id"])
    return None


def conflito_geografico_territorio_turno(pontos, mapa, mapas):
    """O turno foi confirmado pela liderança; tolera apenas imprecisão marginal.
    A margem não altera limites nem a identificação automática de um endereço.
    Pontos dentro de outro território ou longe da área escolhida exigem revisão individual.
    """
    for x,y in pontos:
        dentro,distancia=ponto_mapa(x,y,mapa["geometria"])
        if not dentro and distancia>12:
            return True
        for vizinho in mapas:
            if vizinho["numero"]==mapa["numero"]:continue
            x0,y0,x1,y1=vizinho["bbox"]
            if x0<=x<=x1 and y0<=y<=y1 and ponto_mapa(x,y,vizinho["geometria"])[0]:
                return True
    return False


def previa_territorio_turno(c,vid):
    ref=c.execute(f"SELECT {COLUNAS},retorno_campanha FROM vivas WHERE id=?",(vid,)).fetchone()
    if not ref or not ref["hora"] or ref["retorno_campanha"] or ref["retorno_opcao"] or not territorio_confirmavel(g.cong,ref["territorio"]):return None
    autor=autor_territorio_turno(c,ref)
    if not autor:return None
    turno="manha" if ref["hora"]<"12:00" else "tarde";terr=ref["territorio"]
    rows=[r for r in c.execute(f"SELECT {COLUNAS},retorno_campanha FROM vivas WHERE data=? AND hora<>'' AND (hora<'12:00')=? ORDER BY id",(ref["data"],int(turno=="manha"))) if autor_territorio_turno(c,r)==autor and not r["retorno_campanha"] and not r["retorno_opcao"]]
    d=rascunho_mapa_dinamico(g.cong);mapa=next(t for t in d["territorios"] if str(t["numero"])==terr)
    pendentes=[r for r in rows if not r["territorio"]];keys={chave_confirmacao_territorio(g.cong,r["endereco"],r["numero"]) for r in pendentes};keys.discard(None)
    hist={}
    if keys:
        for r in c.execute("SELECT endereco,numero,territorio FROM vivas WHERE territorio<>''"):
            key=chave_confirmacao_territorio(g.cong,r["endereco"],r["numero"])
            if key in keys:hist.setdefault(key,set()).add(r["territorio"])
    aptos=[];conflitos=[];detalhes=[];ja=sum(r["territorio"]==terr for r in rows);cache={};memorias=set()
    def pendencia(r,motivo):
        conflitos.append(r)
        detalhes.append({"endereco":r["endereco"],"numero":r["numero"],"motivo":motivo})
    for r in rows:
        if r["territorio"]:
            if r["territorio"]!=terr:pendencia(r,"Território já informado: "+r["territorio"])
            continue
        key=chave_confirmacao_territorio(g.cong,r["endereco"],r["numero"]);k=key or (r["endereco"],r["numero"])
        if k not in cache:
            m=ler_confirmacao_territorio(c,g.cong,r["endereco"],r["numero"],d)
            try:pts=pontos_territorio_por_endereco(r["endereco"],r["numero"])
            except (OSError,ValueError,TypeError,sqlite3.Error):pts=[]
            cache[k]=("Confirmação anterior em outro território" if m and m["territorio"]!=terr else
                      "Histórico em outro território" if hist.get(key,set())-{terr} else
                      "Referência geográfica divergente" if conflito_geografico_territorio_turno(pts,mapa,d["territorios"]) else None)
        if cache[k]:pendencia(r,cache[k])
        else:
            aptos.append(r)
            if key:memorias.add(key)
    # Vincula a confirmação aos registros e endereços exatos exibidos na prévia.
    assinatura=lambda r:[r["id"],r["territorio"],r["endereco"],r["numero"],r["data"],r["hora"]]
    rev=hashlib.sha256(json.dumps([g.cong,vid,autor,terr,turno,[assinatura(r) for r in aptos],[assinatura(r) for r in conflitos],detalhes,ja],ensure_ascii=False).encode()).hexdigest()
    return {"nome":ref["nome"],"data":ref["data"],"turno":turno,"territorio":terr,"quantidade":len(aptos),"aptos":[{"id":r["id"],"endereco":r["endereco"],"numero":r["numero"],"hora":r["hora"]} for r in aptos],"conflitos":len(conflitos),"detalhes_conflitos":detalhes[:10],"ja":ja,"memorias":len(memorias),"revisao":rev},aptos


@app.route("/api/visitas/<int:vid>/territorio-turno",methods=["GET","PUT"])
@exige("master","dirigente")
def corrigir_territorio_turno(vid):
    with closing(db()) as c,c:
        if request.method=="PUT":c.execute("BEGIN IMMEDIATE")
        p=previa_territorio_turno(c,vid)
        if not p:return mapa_privado(jsonify(disponivel=False))
        info,aptos=p
        if request.method=="GET":return mapa_privado(jsonify(ok=True,disponivel=True,**info))
        j=corpo()
        if j.get("confirmar") is not True or j.get("revisao")!=info["revisao"]:return mapa_privado(jsonify(erro="Os registros mudaram. Confira novamente a prévia.")),409
        selecionados=j.get("ids")
        validos={r["id"] for r in aptos}
        if (not isinstance(selecionados,list) or not selecionados or len(selecionados)>len(validos)
                or any(type(i) is not int or i not in validos for i in selecionados)
                or len(set(selecionados))!=len(selecionados)):
            return mapa_privado(jsonify(erro="Selecione individualmente os endereços a corrigir. Nenhum foi alterado.")),400
        aptos=[r for r in aptos if r["id"] in set(selecionados)]
        terr=info["territorio"];memorias=set()
        for r in aptos:
            c.execute("UPDATE visitas SET territorio=? WHERE id=? AND congregacao_id=? AND territorio=''",(terr,r["id"],g.cong))
            c.execute("UPDATE nc_casas SET territorio=? WHERE origem=? AND lista IN (SELECT id FROM nc_listas WHERE cong=?)",(int(terr),r["id"],g.cong))
            c.execute("INSERT INTO correcoes(visita_id,quando,autor,texto) VALUES (?,?,?,?)",(r["id"],time.time(),g.eu["nome"],f"Território: A confirmar → {terr} (turno confirmado)"))
            if gravar_confirmacao_territorio(c,g.cong,r["endereco"],r["numero"],terr):memorias.add(chave_confirmacao_territorio(g.cong,r["endereco"],r["numero"]))
        if aptos:auditar(c,"territorio_turno",f"{info['nome']}: {info['data']} {info['turno']}; {len(aptos)} registros corrigidos para T{terr}.",cong=g.cong)
    return mapa_privado(jsonify(ok=True,corrigidos=len(aptos),memorias=len(memorias),conflitos=info["conflitos"]))


@app.put("/api/visitas/<int:vid>/publicador")
@exige("master")
def corrigir_publicador_visita(vid):
    """Muda o crédito desta tentativa na congregação ativa, mantendo o digitador e o responsável da ficha."""
    j = corpo()
    if type(j.get("cong")) is not int or j["cong"] != g.cong:
        return jsonify(erro="A congregação selecionada mudou. Reabra Registros."), 409
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute("SELECT nome, usuario_id, publicador_id FROM vivas WHERE id=?", (vid,)).fetchone()
        if not r:
            return jsonify(erro="Tentativa não encontrada."), 404
        anterior = f'pub:{r["publicador_id"]}' if r["publicador_id"] else f'id:{r["usuario_id"]}' if r["usuario_id"] else ""
        if j.get("anterior") != anterior:
            return jsonify(erro="O publicador já mudou. Feche e abra a tentativa para conferir."), 409
        quem = resolver_publicador_papel(c, j.get("publicador"))
        if not quem:
            return jsonify(erro="Escolha um publicador desta congregação."), 400
        nome, uid, pid = quem
        uid = None if pid else uid
        if (nome, uid, pid) == tuple(r):
            return jsonify(ok=True)
        c.execute("UPDATE visitas SET nome=?, usuario_id=?, publicador_id=? WHERE id=? AND congregacao_id=?",
                  (nome, uid, pid, vid, g.cong))
        c.execute("INSERT INTO correcoes (visita_id, quando, autor, texto) VALUES (?,?,?,?)",
                  (vid, time.time(), g.eu["nome"], f'Publicador: {titulo_limpo(r["nome"]) or "não informado"} → {nome}'))
    return jsonify(ok=True)


@app.get("/api/publicadores")
@exige()
def publicadores():
    """Opções do filtro: contas (pelo ID), publicadores sem acesso e nomes gravados em registros antigos."""
    with closing(db()) as c:
        contas = [{"valor": f"id:{r['id']}", "nome": r["nome"]} for r in c.execute("SELECT id, nome FROM usuarios WHERE (senha<>'' OR (ativo=1 AND ?)) AND (congregacao_id=? OR tipo='master') ORDER BY chave_nome", (g.eu["tipo"] in LIDERANCA, g.cong))]
        sem = [{"valor": f"pub:{r['id']}", "nome": f"{r['nome']} (sem acesso)"} for r in c.execute("SELECT id, nome FROM publicadores WHERE usuario_id IS NULL AND congregacao_id=? ORDER BY chave_nome", (g.cong,))]
        antigos = {}
        for r in c.execute("SELECT DISTINCT nome FROM vivas WHERE " + SEM_CONTA):
            for n in r["nome"].split("\n"):
                antigos[chave_nome(n)] = titulo_limpo(n)
    return jsonify(contas + sem + [{"valor": f"nome:{k}", "nome": f"{v} (registros antigos)"} for k, v in sorted(antigos.items()) if k])


@app.get("/api/equipe")
@exige()
def equipe():
    """Nomes para escolher quem fez a visita, quem responde, para quem transferir ou liberar acesso."""
    with closing(db()) as c:
        contas = [dict(r) for r in c.execute("SELECT id, nome, tipo FROM usuarios WHERE ativo=1 AND senha<>'' AND (congregacao_id=? OR tipo='master') ORDER BY chave_nome", (g.cong,))]
        sem = [dict(r) for r in c.execute("SELECT id, nome FROM publicadores WHERE usuario_id IS NULL AND congregacao_id=? ORDER BY chave_nome", (g.cong,))] if g.eu["tipo"] != "publicador" else []
        contas_papel = ([dict(r) for r in c.execute(
            "SELECT id,nome FROM usuarios WHERE ativo=1 AND (congregacao_id=? OR tipo='master') ORDER BY chave_nome", (g.cong,))]
            if g.eu["tipo"] in LIDERANCA else [])
    return jsonify(contas=contas, sem_acesso=sem, contas_papel=contas_papel)


@app.post("/api/publicadores")
@exige(*LIDERANCA)
def criar_publicador():
    nome = " ".join(str(corpo().get("nome") or "").split())
    if not 2 <= len(nome) <= 80:
        return jsonify(erro="Digite o nome (até 80 letras)."), 400
    with closing(db()) as c, c:
        chave = chave_nome(nome)
        if c.execute("SELECT 1 FROM usuarios WHERE chave_nome=? UNION SELECT 1 FROM publicadores WHERE chave_nome=? AND congregacao_id=?", (chave, chave, g.cong)).fetchone():
            return jsonify(erro="Já existe alguém com esse nome: procure na lista."), 409
        pid = c.execute("INSERT INTO publicadores (nome, chave_nome, criado_por, congregacao_id) VALUES (?,?,?,?)", (titulo_limpo(nome), chave, g.eu["id"], g.cong)).lastrowid
    return jsonify(id=pid, nome=titulo_limpo(nome)), 201


@app.post("/api/publicadores/<int:pid>/vincular")
@exige("master")
def vincular_publicador(pid):
    """A pessoa passou a usar o app: liga a conta ao cadastro. Nada é reescrito nem transferido."""
    uid = corpo().get("usuario")
    with closing(db()) as c, c:
        if not c.execute("SELECT 1 FROM usuarios WHERE id=? AND (congregacao_id=? OR tipo='master')", (uid, g.cong)).fetchone():
            return jsonify(erro="Escolha a conta."), 400
        if not c.execute("UPDATE publicadores SET usuario_id=? WHERE id=? AND usuario_id IS NULL AND congregacao_id=?", (uid, pid, g.cong)).rowcount:
            return jsonify(erro="Publicador não encontrado ou já vinculado."), 404
    return jsonify(ok=True)


BLOCO = r"torre|tr|bloco|blc|bl"
APTO = r"apartamento|apto|apt|ap|unidade|unid|un"


def _tokens(txt):
    return " ".join(re.findall(r"[a-z]+|\d+", chave_nome(str(txt or ""))))


def _id(txt, longos, curtos=""):
    """Só o identificador: 'Torre 1', 'T1' e '1' viram '1'; 'Apto 1001' e 'Ap 1001' viram '1001'."""
    t = _tokens(txt)
    curto = rf"|(?:{curtos}) (?=\d)" if curtos else ""
    m = re.fullmatch(rf"(?:(?:{longos}) {curto})?(\S+)", t)
    return m[1] if m else t


def partes(r):
    """(torre/bloco, apartamento, resto) da unidade. Os campos próprios valem primeiro; o que faltar sai do complemento
    só quando a abreviação é inequívoca. "ao" nunca vira apartamento: fica no resto (e vira dúvida para a pessoa confirmar)."""
    resto = _tokens(r["complemento"])
    bloco, apto = _id(r["bloco"], BLOCO, "t|b"), _id(r["apto"], APTO)
    if not bloco and (m := re.search(rf"\b(?:(?:{BLOCO}) (\w+)|[tb] (\d+)\b)", resto)):
        bloco, resto = m[1] or m[2], resto[:m.start()] + resto[m.end():]
    if not apto and (m := re.search(rf"\b(?:{APTO}) (\w+)", resto)):
        apto, resto = m[1], resto[:m.start()] + resto[m.end():]
    return bloco, apto, " ".join(resto.split())


def ident(r):
    """Identidade da casa: rua|número|bloco|apto|resto. Vazia sem número: aí não dá para ter certeza de qual casa é."""
    numero = numero_normalizado(r["numero"])
    if not str(r["endereco"]).strip() or not numero or numero == "S/N":
        return ""
    if re.fullmatch(r"\d{1,8}", numero, re.ASCII):
        numero = numero.lstrip("0")
    else:
        numero = numero.casefold()
    return "|".join((plano(r["endereco"]), numero, *partes(r)))


def rotulo_unidade(r):
    """'Torre 1 · Apto 1001 · fundos', do jeito que a pessoa digitou."""
    b, a = (" ".join(str(r[k] or "").split()) for k in ("bloco", "apto"))
    b = f"Torre/Bloco {b}" if b and (b.isdigit() or len(b) == 1) else b
    a = f"Apto {a}" if a.isdigit() else a
    return " · ".join(x for x in (b, a, r["complemento"]) if x)


def duvida(u, w):
    """Duas unidades no mesmo número que podem ser a mesma: falta unidade, falta o bloco ou há texto solto com o mesmo número."""
    (b, a, r), (b2, a2, r2) = u, w
    if not (b or a or r):
        return bool(b2 or a2 or r2)
    if r or r2:  # mesmo número de unidade no texto solto, sem blocos diferentes
        return (not b or not b2 or b == b2) and bool(set(re.findall(r"\d+", f"{a} {r}")) & set(re.findall(r"\d+", f"{a2} {r2}")))
    return a == a2 and b != b2 and not (b and b2)


def parecidos(todas, chave, nova):
    """Cards da mesma rua e número (ou sem número na mesma rua) que podem ser a unidade digitada de outro jeito. Só o necessário para decidir."""
    k, rua, sn, meu = chave(nova), plano(nova["endereco"]), not ident(nova), partes(nova)
    num = str(nova["numero"]).strip().lstrip("0")
    achados = set()
    for r in todas:
        mesmo = not ident(r) if sn else bool(ident(r)) and r["numero"].lstrip("0") == num
        if mesmo and plano(r["endereco"]) == rua and (sn or duvida(meu, partes(r))) and chave(r) != k:
            achados.add(chave(r))
    saida = []
    for kc in achados:
        rows = [r for r in todas if chave(r) == kc]
        u = rows[-1]
        item = {"chave": kc, "id": u["id"], "endereco": rua_limpa(u["endereco"]), "numero": u["numero"], "unidade": rotulo_unidade(u) or "Sem unidade"}
        if ve_tentativa(rows):
            item.update(tentativas=len(rows), data=u["data"])
        saida.append((u["data"], item))
    return [x for _, x in sorted(saida, key=lambda x: x[0], reverse=True)[:5]]


def ve_tentativa(rows):
    """Publicador só sabe quando e como foi a última tentativa se o card tem registro dele ou se ela foi NC."""
    if g.eu["tipo"] != "publicador" or resultado_de(rows[-1]) == "nc":
        return True
    with closing(db()) as c:
        meus_pubs = {r["id"] for r in c.execute("SELECT id FROM publicadores WHERE usuario_id=?", (g.eu["id"],))}
    return any(r["usuario_id"] == g.eu["id"] or r["publicador_id"] in meus_pubs for r in rows)


def conferir_local(todas, chave, fichas, meus_pubs, nova):
    """Card que já existe para a unidade digitada (última tentativa e o que a pessoa pode fazer), ou parecidos para confirmar."""
    k = chave(nova)
    rows = [r for r in todas if chave(r) == k]
    s = situacao(fichas, rows, meus_pubs, ident(nova))
    resp = {}
    if rows:
        u = rows[-1]
        if ve_tentativa(rows):
            resp.update(data=u["data"], hora=u["hora"], falou=bool(u["falou"]))
        resp.update(existe={"chave": k, "id": u["id"], "pode_tentar": s["pode_tentar"],
                                                                         "meu": any(r["usuario_id"] == g.eu["id"] or r["publicador_id"] in meus_pubs for r in rows)})
    else:
        p = parecidos(todas, chave, nova)
        if p:
            resp["parecidos"] = p
        if "ao" in partes(nova)[2].split():
            resp["dica"] = "“ao” parece erro de digitação de “ap” (apartamento)? Confira antes de salvar."
    if s["nao_visitar"]:
        resp["nao_visitar"] = True
    if s["estudo_aceito"] and not s["nao_visitar"]:
        resp["estudo_aceito"] = True
    if s["acompanhado"]:
        resp["acompanhado"] = True
        if s["acomp"]:
            resp["meu"] = s["acomp"]
    return resp


def dias_desde_contato(c, local, territorio=None):
    """Sinal mínimo, por endereço exato; nunca retorna autor, tipo ou ficha."""
    chave_local = ident(local)
    if not chave_local or str(local["numero"]).strip().strip("0") == "":
        return None
    hoje = date.fromisoformat(hoje_pt())
    inicio = hoje - timedelta(days=14)
    limites = inicio.isoformat(), hoje.isoformat()
    contato = None
    def considerar(row):
        nonlocal contato
        if ident(row) == chave_local and (contato is None or row["data"] > contato):
            contato = row["data"]

    campos = "endereco,numero,complemento,bloco,apto"
    for r in c.execute(f"""SELECT {campos}, data FROM vivas WHERE data BETWEEN ? AND ?
              AND (? IS NULL OR territorio=?)
              AND {RESULTADO_SQL} IN ('conversa','re','eb','sem_interesse','nao_visitar')""",
              (*limites, territorio, str(territorio))):
        considerar(r)
    for r in c.execute("""SELECT f.endereco,f.numero,f.complemento,f.bloco,f.apto,e.dia AS data
              FROM estudos e JOIN fichas_vivas f ON f.id=e.acomp_id
              WHERE e.congregacao_id=cong() AND e.dia BETWEEN ? AND ?
              AND (? IS NULL OR EXISTS(SELECT 1 FROM vivas v WHERE v.acomp_id=f.id AND v.territorio=?))""",
              (*limites, territorio, str(territorio))):
        considerar(r)
    # A rua enviada já conta como contato, mesmo antes da revisão. Não lê rascunhos nem ressuscita exclusões.
    tz = timezone(timedelta(hours=-3))
    de, ate = (datetime.combine(d, datetime.min.time(), tz).timestamp() for d in (inicio, hoje + timedelta(days=1)))
    for r in c.execute("""SELECT COALESCE(a.rua,b.rua) AS endereco, COALESCE(a.numero,v.numero) AS numero,
                    COALESCE(a.bloco,'') AS bloco, COALESCE(a.apto,'') AS apto, COALESCE(a.complemento,'') AS complemento,
                    v.anotado
              FROM rapido_links t JOIN rapido_lotes b ON b.link_id=t.id
              JOIN rapido_linhas v ON (v.link_id,v.lote)=(b.link_id,b.lote)
              LEFT JOIN rapido_territorios rt ON rt.link_id=t.id
              LEFT JOIN rapido_ajustes a ON (a.link_id,a.lote,a.ordem)=(v.link_id,v.lote,v.ordem)
              WHERE t.congregacao_id=cong() AND v.resultado='atendeu' AND v.anotado>=? AND v.anotado<?
                AND (? IS NULL OR COALESCE(a.territorio,rt.numero)=?)
                AND NOT EXISTS(SELECT 1 FROM rapido_exclusoes e WHERE (e.link_id,e.lote,e.ordem)=(v.link_id,v.lote,v.ordem))
                AND NOT EXISTS(SELECT 1 FROM rapido_transferencias e WHERE (e.link_id,e.lote,e.ordem)=(v.link_id,v.lote,v.ordem))""",
              (de, ate, territorio, territorio)):
        considerar(dict(r, data=datetime.fromtimestamp(r["anotado"],tz).date().isoformat()))
    return (hoje - date.fromisoformat(contato)).days if contato else None


@app.post("/api/ultima")  # POST: o endereço não fica no log do servidor
@exige()
def ultima():
    """Este endereço já está cadastrado? Última tentativa (só data, hora e status) ou cards parecidos, para a pessoa confirmar."""
    j = corpo()
    nova = {k: str(j.get(k) or "").strip()[:160] for k in ("endereco", "numero", "complemento", "bloco", "apto")}
    if not nova["endereco"] or not nova["numero"]:
        return jsonify({})
    nova.update(id=0, grupo=None, card=None)
    with closing(db()) as c:
        todas, chave = agrupador(c)
        meus_pubs = {r["id"] for r in c.execute("SELECT id FROM publicadores WHERE usuario_id=?", (g.eu["id"],))}
        fichas = c.execute("SELECT id, local, estado, responsavel_id FROM fichas_vivas WHERE estado<>'encerrado'").fetchall()
        dias = dias_desde_contato(c, nova)
    resposta = conferir_local(todas, chave, fichas, meus_pubs, nova)
    if dias is not None:
        resposta["dias_desde_contato"] = dias
    return mapa_privado(jsonify(resposta))


# Controle global do tutorial para o Master; o arquivo continua fora de static e do Git.
TUTORIAL_LIMITE = 180 * 1024 * 1024
TUTORIAL_PARTE = 768 * 1024


def pasta_tutorial():
    return os.path.join(os.path.dirname(os.path.abspath(DB)), "tutorial-privado")


def tutorial_marco(c, chave):
    r = c.execute("SELECT valor FROM marcos WHERE chave=?", (chave,)).fetchone()
    return r["valor"] if r else ""


def tutorial_gravar(c, chave, valor):
    c.execute("INSERT INTO marcos(chave,valor) VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
              (chave, valor))


def tutorial_publicado(token):
    if not re.fullmatch(r"[A-Za-z0-9_-]{24}", token):
        return None
    return os.path.join(pasta_tutorial(), f"publicado-{token}.mp4")


def tutorial_estado(c):
    atual = tutorial_publicado(tutorial_marco(c, "tutorial_video"))
    caminho = atual if atual and os.path.isfile(atual) else TUTORIAL
    tem_video = os.path.isfile(caminho)
    ativo = tem_video and tutorial_marco(c, "tutorial_ativo") == "1"
    return caminho, {"ativo": ativo, "tem_video": tem_video}


def tutorial_privado(resp):
    resp.headers["Cache-Control"] = "private, no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.get("/api/tutorial/status")
@exige("master")
def tutorial_status():
    with closing(db()) as c:
        _, estado = tutorial_estado(c)
    return tutorial_privado(jsonify(**estado))


@app.get("/api/tutorial")
@exige("master")
def tutorial():
    with closing(db()) as c:
        caminho, estado = tutorial_estado(c)
    if not estado["ativo"]:
        return tutorial_privado(jsonify(erro="O tutorial não está disponível.")), 404
    try:
        # conditional: atende também os trechos (Range).
        return tutorial_privado(send_file(caminho, mimetype="video/mp4", conditional=True, max_age=0))
    except FileNotFoundError:
        return tutorial_privado(jsonify(erro="O tutorial não está disponível.")), 404


# Os vídeos de prática mantêm o mesmo acesso da aba Treinamento.
TREINAMENTO_VIDEOS = {"rapido": "treinamento-registro-rapido-1080-v1.mp4",
                     "nc": "treinamento-nao-em-casa-1080-v1.mp4"}


@app.get("/api/treinamento/video/<tipo>")
@exige("master")
def treinamento_video(tipo):
    nome = TREINAMENTO_VIDEOS.get(tipo)
    if nome:
        try:
            caminho = os.path.join(pasta_tutorial(), nome)
            return tutorial_privado(send_file(caminho, mimetype="video/mp4", conditional=True, max_age=0))
        except FileNotFoundError:
            pass
    return tutorial_privado(jsonify(erro="O vídeo não está disponível.")), 404


@app.post("/api/admin/tutorial/ativo")
@exige("master")
def tutorial_ativar():
    ativo = corpo().get("ativo")
    if type(ativo) is not bool:
        return jsonify(erro="Escolha ativar ou desativar."), 400
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        _, estado = tutorial_estado(c)
        if ativo and not estado["tem_video"]:
            return jsonify(erro="Envie um vídeo antes de ativar."), 409
        tutorial_gravar(c, "tutorial_ativo", "1" if ativo else "0")
        auditar(c, "tutorial", "Tutorial ativado." if ativo else "Tutorial desativado.")
        _, estado = tutorial_estado(c)
    return tutorial_privado(jsonify(**estado))


def tutorial_temporario():
    # Um único envio em andamento por Master. Começar outro descarta só o parcial dele.
    return os.path.join(pasta_tutorial(), f"envio-{g.eu['id']}.parcial")


def tutorial_chave_envio():
    return f"tutorial_envio_{g.eu['id']}"


def tutorial_total_envio(c, token):
    salva = tutorial_marco(c, tutorial_chave_envio())
    identificador, _, resto = salva.partition(":")
    total, _, vence = resto.partition(":")
    if re.fullmatch(r"[A-Za-z0-9_-]{24}", token) and token == identificador and float(vence) > time.time():
        return int(total)
    return 0


@app.post("/api/admin/tutorial/envio")
@exige("master")
def tutorial_iniciar_envio():
    tamanho = corpo().get("tamanho")
    if type(tamanho) is not int or not 24 <= tamanho <= TUTORIAL_LIMITE:
        return jsonify(erro="Escolha um vídeo MP4 de até 180 MB."), 400
    token = secrets.token_urlsafe(18)
    try:
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            os.makedirs(pasta_tutorial(), mode=0o700, exist_ok=True)
            os.close(os.open(tutorial_temporario(), os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600))
            tutorial_gravar(c, tutorial_chave_envio(), f"{token}:{tamanho}:{time.time() + 3600}")
    except OSError:
        return jsonify(erro="Não consegui preparar o armazenamento privado do vídeo."), 503
    return tutorial_privado(jsonify(token=token, parte=TUTORIAL_PARTE))


@app.put("/api/admin/tutorial/envio/<token>/<int:posicao>")
@exige("master")
def tutorial_enviar_parte(token, posicao):
    request.max_content_length = TUTORIAL_PARTE
    if request.mimetype != "application/octet-stream" or not request.content_length or request.content_length > TUTORIAL_PARTE:
        return jsonify(erro="Trecho do vídeo inválido."), 400
    parte = request.get_data(cache=False)
    try:
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            total = tutorial_total_envio(c, token)
            if not total:
                return jsonify(erro="O envio venceu ou foi substituído. Inicie novamente."), 409
            if posicao >= total or posicao % TUTORIAL_PARTE or len(parte) != min(TUTORIAL_PARTE, total - posicao):
                return jsonify(erro="Trecho do vídeo inválido."), 400
            with open(tutorial_temporario(), "r+b") as f:
                f.seek(0, os.SEEK_END)
                tamanho = f.tell()
                if tamanho == posicao:
                    f.write(parte)
                elif tamanho == posicao + len(parte):
                    # Se a resposta anterior se perdeu, a mesma parte pode ser reenviada.
                    f.seek(posicao)
                    if f.read(len(parte)) != parte:
                        return jsonify(erro="O trecho reenviado não confere."), 409
                else:
                    return jsonify(erro="O trecho está fora de ordem. Inicie novamente."), 409
    except OSError:
        return jsonify(erro="Não consegui guardar este trecho do vídeo."), 503
    return tutorial_privado(jsonify(proxima=posicao + len(parte)))


def tutorial_mp4_valido(caminho, total):
    """Confere contêiner MP4 completo (tipo, metadados e mídia), sem carregar o vídeo em memória."""
    caixas = set()
    with open(caminho, "rb") as f:
        pos = 0
        for _ in range(20000):
            if pos == total:
                return {b"ftyp", b"moov", b"mdat"}.issubset(caixas)
            if pos > total - 8:
                break
            f.seek(pos)
            cab = f.read(8)
            tam, tipo = int.from_bytes(cab[:4], "big"), cab[4:]
            cabecalho = 8
            if tam == 1:
                tam = int.from_bytes(f.read(8), "big")
                cabecalho = 16
            elif tam == 0:
                tam = total - pos
            if tam < cabecalho or pos + tam > total or (not pos and (tipo != b"ftyp" or tam < cabecalho + 8)):
                break
            if tipo in (b"ftyp", b"moov", b"mdat") and tam > cabecalho:
                caixas.add(tipo)
            pos += tam
    return False


@app.post("/api/admin/tutorial/envio/<token>/finalizar")
@exige("master")
def tutorial_finalizar_envio(token):
    try:
        with closing(db()) as c, c:
            c.execute("BEGIN IMMEDIATE")
            total = tutorial_total_envio(c, token)
            if not total:
                return jsonify(erro="O envio venceu ou foi substituído. Inicie novamente."), 409
            temp = tutorial_temporario()
            if os.path.getsize(temp) != total:
                return jsonify(erro="O vídeo ainda não foi enviado por inteiro."), 409
            if not tutorial_mp4_valido(temp, total):
                return jsonify(erro="O arquivo não é um vídeo MP4 completo."), 400
            antigo = tutorial_publicado(tutorial_marco(c, "tutorial_video"))
            os.replace(temp, tutorial_publicado(token))
            tutorial_gravar(c, "tutorial_video", token)
            tutorial_gravar(c, "tutorial_ativo", "0")
            c.execute("DELETE FROM marcos WHERE chave=?", (tutorial_chave_envio(),))
            auditar(c, "tutorial", "Novo vídeo enviado. Tutorial desativado até a publicação pelo Master.")
            _, estado = tutorial_estado(c)
    except OSError:
        return jsonify(erro="Não consegui concluir o armazenamento privado do vídeo."), 503
    if antigo:
        try:
            os.unlink(antigo)
        except OSError:
            pass
    return tutorial_privado(jsonify(**estado))


# Mapas privados, fora do diretório público e independentes das versões do código.
MAPA_MAX = 900 * 1024
PAPEIS_MAPA = ("master", "admin", "dirigente")


def pasta_mapas(cid):
    return os.path.join(os.path.dirname(os.path.abspath(DB)), "mapas-territorios", str(cid))


def tipo_mapa(dados):
    if (len(dados) >= 45 and dados[:16] == b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
            and dados.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")):
        return "image/png"
    if len(dados) > 12 and dados.startswith(b"\xff\xd8\xff") and dados.endswith(b"\xff\xd9"):
        return "image/jpeg"
    if (len(dados) >= 20 and dados[:4] == b"RIFF" and dados[8:16] in
            (b"WEBPVP8 ", b"WEBPVP8L", b"WEBPVP8X") and int.from_bytes(dados[4:8], "little") == len(dados) - 8):
        return "image/webp"
    return None


def mapa_privado(resp):
    resp.headers["Cache-Control"] = "private, no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.get("/api/territorios/situacao")
@exige()
def territorios_situacao_registro():
    """Expose only territory numbers and recent activity in the current congregation."""
    try:
        entradas = os.listdir(pasta_mapas(g.cong))
    except FileNotFoundError:
        entradas = []
    inativos = sorted(int(nome.split(".")[0]) for nome in entradas
                     if re.fullmatch(r"[1-9][0-9]{0,2}\.inativo", nome))
    hoje = date.fromisoformat(hoje_pt())
    inicio = hoje - timedelta(days=14)
    tz = timezone(timedelta(hours=-3))
    de, ate = (datetime.combine(d, datetime.min.time(), tz).timestamp()
               for d in (inicio, hoje + timedelta(days=1)))
    with closing(db()) as c:
        # Só o atendimento comum sinaliza território trabalhado. Retornos
        # podem ter resultado interno "conversa", mas não são visitas iniciais.
        recentes = {str(r[0]) for r in c.execute(f"""
            SELECT DISTINCT territorio FROM vivas WHERE data BETWEEN ? AND ?
            AND {RESULTADO_SQL}='conversa' AND retorno_campanha=0 AND acomp_id IS NULL
            """, (inicio.isoformat(), hoje.isoformat()))}
        # Inclui ruas já enviadas por Registro Rápido, sem contar rascunhos,
        # treinamento, exclusões ou registros que já foram transferidos.
        recentes.update(str(r[0]) for r in c.execute("""
            SELECT DISTINCT COALESCE(a.territorio,rt.numero)
            FROM rapido_links t JOIN rapido_lotes b ON b.link_id=t.id
            JOIN rapido_linhas v ON (v.link_id,v.lote)=(b.link_id,b.lote)
            LEFT JOIN rapido_territorios rt ON rt.link_id=t.id
            LEFT JOIN rapido_ajustes a ON (a.link_id,a.lote,a.ordem)=(v.link_id,v.lote,v.ordem)
            WHERE t.congregacao_id=? AND v.resultado='atendeu' AND v.anotado>=? AND v.anotado<?
              AND NOT EXISTS(SELECT 1 FROM rapido_sem_visita e WHERE (e.link_id,e.lote,e.ordem)=(v.link_id,v.lote,v.ordem))
              AND NOT EXISTS(SELECT 1 FROM rapido_exclusoes e WHERE (e.link_id,e.lote,e.ordem)=(v.link_id,v.lote,v.ordem))
              AND NOT EXISTS(SELECT 1 FROM rapido_transferencias e WHERE (e.link_id,e.lote,e.ordem)=(v.link_id,v.lote,v.ordem))
            """, (g.cong, de, ate)))
    recentes = sorted(int(n) for n in recentes if re.fullmatch(r"[1-9][0-9]{0,2}", n))
    return mapa_privado(jsonify(congregacao=g.cong, inativos=inativos, recentes=recentes, dia=hoje.isoformat(), automatico=rascunho_mapa_dinamico(g.cong) is not None))


def rascunho_mapa_dinamico(cid):
    """Mapa de revisão, independente dos cartões em uso e da base de visitas."""
    arquivo = os.path.join(pasta_mapas(cid),"rascunho-dinamico.json")
    try:
        if os.path.getsize(arquivo)>2_000_000:
            return None
        with open(arquivo,encoding="utf-8") as f:
            d=json.load(f)
        if d.get("versao")!=1 or d.get("congregacao")!=cid or d.get("status")!="rascunho_nao_homologado":
            return None
        x0,y0,x1,y1=d["bbox"]
        if not (0<x1-x0<=10000 and 0<y1-y0<=10000) or not 1<=len(d["territorios"])<=999:
            return None
        return d
    except (OSError,ValueError,KeyError,TypeError):
        return None


def estado_limite_territorio(cid, t, salvo=None):
    """Valida apenas a geometria e imagem exatas conferidas pelo Master."""
    n=t["numero"]
    hash_atual=None
    try:
        with open(os.path.join(pasta_mapas(cid),f"{n}.img"),"rb") as f:
            imagem=f.read(MAPA_MAX+1)
        if len(imagem)<=MAPA_MAX and tipo_mapa(imagem):
            hash_atual=hashlib.sha256(imagem).hexdigest()
    except OSError:
        pass
    revisao=hashlib.sha256(json.dumps([cid,n,t["geometria"],hash_atual],sort_keys=True,separators=(",",":")).encode()).hexdigest() if hash_atual else None
    confirmado=bool(revisao and salvo and salvo.get("revisao")==revisao and salvo.get("confirmado") is True)
    revisar=not confirmado and (bool(t.get("revisar")) or hash_atual is None or hash_atual!=t.get("hash_cartao") or bool(salvo))
    return {**t,"revisar":revisar,"limite_confirmado":confirmado,"revisao_limite":revisao}


def base_numeracao_quadras(t, quantidade):
    return hashlib.sha256(json.dumps([t.get("revisao_limite"),t.get("quadras_geo"),quantidade],sort_keys=True,separators=(",",":")).encode()).hexdigest()


def marcas_quadras_validas(t, quantidade, marcas):
    from math import isfinite,hypot
    if not isinstance(quantidade,int) or not 1<=quantidade<=40 or not isinstance(marcas,list) or len(marcas)!=quantidade:
        return False
    if any(not isinstance(p,list) or len(p)!=2 or any(type(x) not in (int,float) or abs(x)>1e12 or not isfinite(x) for x in p) for p in marcas):
        return False
    try:
        from shapely.geometry import shape,Point
        g=shape(t["geometria"])
        return g.is_valid and all(g.covers(Point(p)) for p in marcas) and all(hypot(p[0]-q[0],p[1]-q[1])>=1 for i,p in enumerate(marcas) for q in marcas[:i])
    except (ValueError,TypeError,KeyError):
        return False


def limites_territorios(cid,d,c=None):
    if c is None:
        with closing(db()) as c:
            return limites_territorios(cid,d,c)
    prefixo=f"territorio_limite:{cid}:"
    salvos={}
    for r in c.execute("SELECT chave,valor FROM marcos WHERE chave LIKE ?",(prefixo+"%",)):
        try:
            v=json.loads(r["valor"])
            if isinstance(v,dict):salvos[r["chave"]]=v
        except (ValueError,TypeError):pass
    prefixo_geo=f"territorio_quadras_geo:{cid}:"
    edicoes={}
    for r in c.execute("SELECT chave,valor FROM marcos WHERE chave LIKE ?",(prefixo_geo+"%",)):
        try:
            v=json.loads(r["valor"])
            if isinstance(v,dict):edicoes[r["chave"]]=v
        except (ValueError,TypeError):pass
    resultado=[]
    for t in d["territorios"]:
        atual=estado_limite_territorio(cid,t,salvos.get(prefixo+str(t["numero"])))
        edit=edicoes.get(prefixo_geo+str(t["numero"]))
        if edit and atual["revisao_limite"] and edit.get("base")==atual["revisao_limite"] and isinstance(edit.get("areas"),list):
            atual["quadras_geo"]=edit["areas"]
        m=c.execute("SELECT valor FROM marcos WHERE chave=?",(f"territorio_quadras_marcas:{cid}:{t['numero']}",)).fetchone()
        if m and atual["revisao_limite"] and (num:=quantidade_quadras_salva(c,cid,t["numero"])):
            try:
                v=json.loads(m["valor"])
                if v.get("base")==base_numeracao_quadras(atual,num) and marcas_quadras_validas(atual,num,v.get("marcas")):
                    atual["quadras_marcas"]=v["marcas"]
            except (TypeError,ValueError,AttributeError):pass
        resultado.append(atual)
    return resultado


@app.put("/api/territorios/<int:cid>/<int:numero>/limites")
@exige("master")
def confirmar_limites_territorio(cid,numero):
    if cid!=g.cong or not 1<=numero<=999:
        return mapa_privado(jsonify(erro="Território não encontrado nesta congregação.")),404
    j=corpo()
    if type(j.get("confirmado")) is not bool or type(j.get("anterior")) is not bool or not isinstance(j.get("revisao"),str) or not re.fullmatch(r"[0-9a-f]{64}",j["revisao"]):
        return mapa_privado(jsonify(erro="Abra o mapa e confira os limites.")),400
    with closing(db()) as c,c:
        c.execute("BEGIN IMMEDIATE")
        d=rascunho_mapa_dinamico(cid)
        t=next((t for t in limites_territorios(cid,d,c) if t["numero"]==numero),None) if d else None
        if not t or not t["revisao_limite"] or os.path.isfile(os.path.join(pasta_mapas(cid),f"{numero}.inativo")):
            return mapa_privado(jsonify(erro="Mapa original ou território ativo indisponível.")),404
        if j["revisao"]!=t["revisao_limite"] or j["anterior"]!=t["limite_confirmado"]:
            return mapa_privado(jsonify(erro="Os limites mudaram. Reabra o mapa e confira novamente.")),409
        if j["confirmado"]!=t["limite_confirmado"]:
            valor={"revisao":t["revisao_limite"],"confirmado":j["confirmado"],"autor":g.eu["id"],"quando":time.time()}
            c.execute("INSERT INTO marcos(chave,valor) VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",(f"territorio_limite:{cid}:{numero}",json.dumps(valor)))
            auditar(c,"territorio_limites",f"Território {numero}: "+("limites confirmados" if j["confirmado"] else "revisão reaberta"),cong=cid)
    return mapa_privado(jsonify(ok=True,congregacao=cid,numero=numero,revisar=not j["confirmado"],limite_confirmado=j["confirmado"],revisao_limite=t["revisao_limite"]))


@app.route("/api/territorios/<int:cid>/<int:numero>/quadras-geograficas",methods=["GET","POST","PUT"])
@exige("master")
def editar_quadras_geograficas(cid,numero):
    if cid!=g.cong or not 1<=numero<=999:
        return mapa_privado(jsonify(erro="Território não encontrado nesta congregação.")),404
    from territorio_quadras import editar
    from designacao import estado,ativa
    with closing(db()) as c,c:
        if request.method=="PUT":c.execute("BEGIN IMMEDIATE")
        d=rascunho_mapa_dinamico(cid)
        t=next((t for t in limites_territorios(cid,d,c) if t["numero"]==numero),None) if d else None
        if not t or not t["revisao_limite"] or os.path.isfile(os.path.join(pasta_mapas(cid),f"{numero}.inativo")):
            return mapa_privado(jsonify(erro="Mapa original ou território ativo indisponível.")),404
        turn=estado(c,cid).get("designacao")
        ocupado=bool(ativa(turn) and (str(numero) in turn.get("config",{}) or any(str(k).split(":")[0]==str(numero) for gp in turn.get("grupos",[]) for k in gp.get("quadras",[]))))
        q=quantidade_quadras_salva(c,cid,numero);salvas=t.get("quadras_geo")
        rev=hashlib.sha256(json.dumps([t["revisao_limite"],salvas,q],sort_keys=True,separators=(",",":")).encode()).hexdigest()
        j=corpo() if request.method!="GET" else {}
        if request.method!="GET" and j.get("revisao")!=rev:
            return mapa_privado(jsonify(erro="As quadras mudaram. Reabra o editor.")),409
        if request.method=="PUT" and ocupado:
            return mapa_privado(jsonify(erro="Há uma designação ativa neste território. Encerre-a antes de alterar as quadras.")),409
        ops=[] if request.method=="GET" else j.get("operacoes")
        try:areas=editar(t,cid,salvas,ops)
        except (ValueError,TypeError,KeyError) as e:return mapa_privado(jsonify(erro=str(e) if isinstance(e,ValueError) else "Confira a edição.")),400
        if request.method=="PUT":
            if j.get("confirmar") is not True:return mapa_privado(jsonify(erro="Confirme a prévia antes de salvar.")),400
            valor={"base":t["revisao_limite"],"areas":areas,"autor":g.eu["id"],"quando":time.time()}
            c.execute("INSERT INTO marcos(chave,valor) VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",(f"territorio_quadras_geo:{cid}:{numero}",json.dumps(valor,separators=(",",":"))))
            c.execute("INSERT INTO marcos(chave,valor) VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",(f"territorio_quadras:{cid}:{numero}",str(len(areas))))
            auditar(c,"territorio_quadras_geo",f"Território {numero}: {q if q is not None else 'não configurado'} para {len(areas)} quadras delimitadas.",cong=cid)
        return mapa_privado(jsonify(ok=True,numero=numero,congregacao=cid,quantidade=len(areas),cadastrada=q,revisao=rev,areas=areas,ocupado=ocupado))


@app.route("/api/territorios/<int:cid>/<int:numero>/numeracao",methods=["GET","PUT"])
@exige("master")
def numerar_quadras(cid,numero):
    if cid!=g.cong or not 1<=numero<=999:
        return mapa_privado(jsonify(erro="Território não encontrado.")),404
    from designacao import estado,ativa
    with closing(db()) as c,c:
        if request.method=="PUT":c.execute("BEGIN IMMEDIATE")
        d=rascunho_mapa_dinamico(cid)
        t=next((t for t in limites_territorios(cid,d,c) if t["numero"]==numero),None) if d else None
        if not t or not t["revisao_limite"] or os.path.isfile(os.path.join(pasta_mapas(cid),f"{numero}.inativo")):
            return mapa_privado(jsonify(erro="Mapa indisponível.")),404
        q=quantidade_quadras_salva(c,cid,numero)
        if not q:return mapa_privado(jsonify(erro="Cadastre a quantidade de quadras primeiro.")),400
        base=base_numeracao_quadras(t,q)
        marcas=t.get("quadras_marcas",[])
        rev=hashlib.sha256(json.dumps([base,marcas],separators=(",",":")).encode()).hexdigest()
        ocupado=ativa(estado(c,cid).get("designacao"))
        if request.method=="PUT":
            j=corpo()
            if j.get("revisao")!=rev:return mapa_privado(jsonify(erro="O mapa mudou. Reabra a numeração.")),409
            if ocupado:return mapa_privado(jsonify(erro="Encerre a saída de Campo antes de alterar a numeração.")),409
            novas=j.get("marcas")
            if not marcas_quadras_validas(t,q,novas):
                return mapa_privado(jsonify(erro="Posicione todos os números em locais distintos, dentro do território.")),400
            c.execute("INSERT INTO marcos(chave,valor) VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",(f"territorio_quadras_marcas:{cid}:{numero}",json.dumps({"base":base,"marcas":novas})))
            auditar(c,"territorio_quadras_numeracao",f"Território {numero}: {q} quadras numeradas.",cong=cid)
            marcas=novas
            rev=hashlib.sha256(json.dumps([base,marcas],separators=(",",":")).encode()).hexdigest()
        return mapa_privado(jsonify(ok=True,quantidade=q,marcas=marcas,revisao=rev,ocupado=ocupado))


@app.get("/api/territorios/dinamico")
@exige(*PAPEIS_MAPA, "publicador")
def mapa_dinamico_previa():
    from pathlib import Path
    d=rascunho_mapa_dinamico(g.cong)
    if d is None:
        return mapa_privado(jsonify(erro="Prévia ainda não disponível.")),404
    x0,y0,x1,y1=d["bbox"]
    try:
        with closing(sqlite3.connect(Path(base_ruas_poa()).as_uri()+"?mode=ro&immutable=1",uri=True)) as c:
            ruas={}
            for nome,ax,ay,bx,by in c.execute("""SELECT r.nome,p.ax,p.ay,p.bx,p.by
                 FROM trechos t JOIN pontos p ON p.id=t.id JOIN ruas r ON r.id=p.rua
                 WHERE t.xmin<=? AND t.xmax>=? AND t.ymin<=? AND t.ymax>=? LIMIT 20001""",(x1,x0,y1,y0)):
                ruas.setdefault(nome,[]).append([round(ax,1),round(ay,1),round(bx,1),round(by,1)])
            if sum(map(len,ruas.values()))>20000:
                return mapa_privado(jsonify(erro="A área da prévia é muito grande.")),422
    except sqlite3.Error:
        return mapa_privado(jsonify(erro="Malha de ruas indisponível.")),503
    inativos = {t["numero"] for t in d["territorios"] if os.path.isfile(os.path.join(pasta_mapas(g.cong), f"{t['numero']}.inativo"))}
    visiveis = [t for t in limites_territorios(g.cong,d) if g.eu["tipo"]=="master" or t["numero"] not in inativos]
    if g.eu["tipo"]!="master":
        visiveis=[{k:v for k,v in t.items() if k!="revisao_limite"} for t in visiveis]
    visiveis=[{**t,"rota":None if t["numero"] in inativos else rota_territorio(t,ruas)} for t in visiveis]
    return mapa_privado(jsonify(congregacao=g.cong,bbox=d["bbox"],territorios=visiveis,
        conflitos=d["conflitos_sem_atribuicao"],contorno=d["contorno_indicativo"],ruas=ruas))


# A data anterior a esta versão é apenas estimativa histórica, não confirmação de saída.
# Registros posteriores nunca mudam o relógio do território.
ATE_LEGADO_TRABALHO = "2026-12-27"

def data_trabalho_territorio(c, cid, numero):
    r=c.execute("SELECT valor FROM marcos WHERE chave=?", (f"territorio_trabalho:{cid}:{numero}",)).fetchone()
    if not r:return None
    try:
        dia=json.loads(r[0])["data"]
        return dia if date.fromisoformat(dia).isoformat()==dia and dia<=hoje_pt() else None
    except (ValueError,TypeError,KeyError):return None


def confirmar_trabalho_territorios(c,cid,numeros,dia,autor=None,*,somente_mais_recente=False):
    if not isinstance(numeros,list) or not 1<=len(numeros)<=999 or any(type(n) is not int or not 1<=n<=999 for n in numeros) or len(set(numeros))!=len(numeros):
        raise ValueError("Selecione os territórios trabalhados.")
    if not isinstance(dia,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",dia):
        raise ValueError("Informe a data do trabalho.")
    try:valida=date.fromisoformat(dia)
    except ValueError:raise ValueError("Informe uma data válida.")
    if valida.year<1900 or dia>hoje_pt():raise ValueError("Informe uma data até hoje.")
    pasta=pasta_mapas(cid)
    if any(not os.path.isfile(os.path.join(pasta,f"{n}.img")) or os.path.isfile(os.path.join(pasta,f"{n}.inativo")) for n in numeros):
        raise ValueError("Selecione apenas territórios ativos desta congregação.")
    for n in numeros:
        anterior=data_trabalho_territorio(c,cid,n)
        if anterior==dia or (somente_mais_recente and anterior and anterior>dia):continue
        c.execute("INSERT INTO marcos(chave,valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
                  (f"territorio_trabalho:{cid}:{n}",json.dumps({"data":dia},separators=(",",":"))))
        auditar(c,"territorio_trabalho",f"T{n}: {anterior or 'sem confirmação'} → {dia}.",cong=cid,autor=autor)


@app.post("/api/territorios/trabalho")
@exige(*PAPEIS_MAPA)
def confirmar_trabalho_mapa():
    j=corpo()
    if j.get("congregacao")!=g.cong:return mapa_privado(jsonify(erro="Congregação não encontrada.")),404
    try:
        with closing(db()) as c,c:
            c.execute("BEGIN IMMEDIATE")
            confirmar_trabalho_territorios(c,g.cong,j.get("numeros"),j.get("data"))
        return mapa_privado(jsonify(ok=True))
    except ValueError as e:return mapa_privado(jsonify(erro=str(e))),400


def atividade_painel_territorios(c, numeros):
    """Histórico legado estimado, limitado à data de transição; separado da confirmação."""
    hoje=hoje_pt()
    limite=min(hoje,ATE_LEGADO_TRABALHO)
    dias={}
    def receber(rows):
        for n,d in rows:
            if not d or not re.fullmatch(r"[0-9]{1,3}",str(n or "")):continue
            n=int(n)
            if n not in numeros:continue
            try:idade=(date.fromisoformat(hoje)-date.fromisoformat(d)).days
            except ValueError:continue
            if idade>=0:dias[n]=min(dias.get(n,idade),idade)
    receber(c.execute("""
        SELECT v.territorio,MAX(v.data) FROM vivas v
        WHERE v.data<=? AND date(v.data) IS NOT NULL AND v.retorno_campanha=0
          AND v.id NOT IN (SELECT visita FROM nc_retornos WHERE visita IS NOT NULL
                          UNION SELECT visita FROM nc_voltas WHERE visita IS NOT NULL)
          AND NOT EXISTS(SELECT 1 FROM marcos m WHERE m.chave='nc_pessoal:'||v.id)
        GROUP BY v.territorio
        """,(limite,)))
    receber(c.execute("""
        SELECT CASE WHEN a.lote IS NULL THEN rt.numero ELSE a.territorio END,MAX(date(v.anotado,'unixepoch','-3 hours'))
        FROM rapido_links t JOIN rapido_lotes b ON b.link_id=t.id
        JOIN rapido_linhas v ON (v.link_id,v.lote)=(b.link_id,b.lote)
        LEFT JOIN rapido_territorios rt ON rt.link_id=t.id
        LEFT JOIN rapido_ajustes a ON (a.link_id,a.lote,a.ordem)=(v.link_id,v.lote,v.ordem)
        WHERE t.congregacao_id=? AND date(v.anotado,'unixepoch','-3 hours')<=?
          AND NOT EXISTS(SELECT 1 FROM rapido_exclusoes e WHERE (e.link_id,e.lote,e.ordem)=(v.link_id,v.lote,v.ordem))
          AND NOT EXISTS(SELECT 1 FROM rapido_transferencias e WHERE (e.link_id,e.lote,e.ordem)=(v.link_id,v.lote,v.ordem))
        GROUP BY CASE WHEN a.lote IS NULL THEN rt.numero ELSE a.territorio END
        """,(g.cong,limite)))
    return {str(n):dias.get(n) for n in numeros}


@app.get("/api/territorios")
@exige(*PAPEIS_MAPA, "publicador")
def listar_mapas():
    try:
        entradas = os.listdir(pasta_mapas(g.cong))
    except FileNotFoundError:
        entradas = []
    numeros = sorted(int(x[:-4]) for x in entradas if re.fullmatch(r"[1-9][0-9]{0,2}\.img", x))
    inativos = [n for n in numeros if f"{n}.inativo" in entradas]
    resposta=dict(congregacao=g.cong,numeros=numeros,inativos=inativos)
    if g.eu["tipo"] in ("master","admin","dirigente"):
        with closing(db()) as c:
            quantidades = {str(n): q for n in numeros if (q := quantidade_quadras_salva(c, g.cong, n)) is not None}
            if quantidades or g.eu["tipo"]=="master":
                resposta["quadras"] = quantidades
    if request.args.get("atividade")=="1":
        with closing(db()) as c:
            resposta["atividade"]=atividade_painel_territorios(c,set(numeros))
            resposta["trabalho_confirmado"]={}
            resposta["hoje"]=hoje_pt()
            for n in numeros:
                dia=data_trabalho_territorio(c,g.cong,n)
                if dia:
                    resposta["trabalho_confirmado"][str(n)]=dia
                    resposta["atividade"][str(n)]=(date.fromisoformat(resposta["hoje"])-date.fromisoformat(dia)).days
    previa=rascunho_mapa_dinamico(g.cong)
    if previa:
        resposta["dinamico"]=True
        resposta["previa_territorios"]=[{"numero":t["numero"],"revisar":t["revisar"]} for t in limites_territorios(g.cong,previa) if g.eu["tipo"]=="master" or t["numero"] not in inativos]
    return mapa_privado(jsonify(**resposta))


def quantidade_quadras_salva(c, cid, numero):
    chave = f"territorio_quadras:{cid}:{numero}"
    r = c.execute("SELECT valor FROM marcos WHERE chave=?", (chave,)).fetchone()
    if r and isinstance(r["valor"], str) and re.fullmatch(r"[1-9][0-9]?", r["valor"]):
        n = int(r["valor"])
        return n if 1 <= n <= 40 else None
    return None


def quantidade_quadras_sugerida(cid, numero):
    previa = rascunho_mapa_dinamico(cid)
    if not previa:
        return None
    t = next((t for t in limites_territorios(cid,previa) if t["numero"] == numero), None)
    if t and t.get("quadras_geo"):return len(t["quadras_geo"])
    if not t:
        return None
    try:
        from territorio_quadras import areas_base
        n=len(areas_base(t,cid))
        return n if 1<=n<=40 else None
    except (ValueError,TypeError,KeyError):
        return None


@app.route("/api/territorios/<int:cid>/<int:numero>/quadras", methods=["GET", "PUT"])
@exige("master","admin","dirigente")
def configurar_quadras(cid, numero):
    """Quantidade confirmada pela liderança; metadado do mapa da congregação."""
    if cid != g.cong or not 1 <= numero <= 999 or not os.path.isfile(os.path.join(pasta_mapas(cid), f"{numero}.img")):
        return mapa_privado(jsonify(erro="Território não encontrado nesta congregação.")), 404
    if g.eu["tipo"]!="master" and os.path.isfile(os.path.join(pasta_mapas(cid), f"{numero}.inativo")):
        return mapa_privado(jsonify(erro="Território inativo.")),403
    sugestao = quantidade_quadras_sugerida(cid, numero)
    if request.method == "GET":
        with closing(db()) as c:
            n = quantidade_quadras_salva(c, cid, numero)
        return mapa_privado(jsonify(congregacao=cid, numero=numero, quantidade=n, sugerida=sugestao))
    j = corpo()
    n, anterior = j.get("quantidade"), j.get("anterior")
    if type(n) is not int or not 1 <= n <= 40 or "anterior" not in j or (anterior is not None and (type(anterior) is not int or not 1 <= anterior <= 40)):
        return mapa_privado(jsonify(erro="Informe uma quantidade inteira entre 1 e 40.")), 400
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        atual = quantidade_quadras_salva(c, cid, numero)
        if atual != anterior:
            return mapa_privado(jsonify(erro="A quantidade mudou. Reabra o mapa antes de alterar.", quantidade=atual)), 409
        if atual != n:
            c.execute("INSERT INTO marcos(chave,valor) VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
                      (f"territorio_quadras:{cid}:{numero}", str(n)))
            auditar(c, "territorio_quadras", f"Território {numero}: {atual if atual is not None else 'não configurado'} para {n} quadras.", cong=cid)
    return mapa_privado(jsonify(congregacao=cid, numero=numero, quantidade=n, sugerida=sugestao))


@app.post("/api/territorios/<int:cid>/<int:numero>/situacao")
@exige("master")
def situacao_mapa(cid, numero):
    if cid != g.cong or not 1 <= numero <= 999:
        return jsonify(erro="Território não encontrado nesta congregação."), 404
    ativo = corpo().get("ativo")
    if type(ativo) is not bool:
        return jsonify(erro="Informe a situação do território."), 400
    pasta = pasta_mapas(cid)
    if not os.path.isfile(os.path.join(pasta, f"{numero}.img")):
        return jsonify(erro="Mapa não encontrado."), 404
    marcador = os.path.join(pasta, f"{numero}.inativo")
    if ativo:
        try:
            os.unlink(marcador)
        except FileNotFoundError:
            pass
    else:
        with open(marcador, "ab"):
            pass
    return mapa_privado(jsonify(numero=numero, ativo=ativo))


@app.route("/api/territorios/<int:cid>/<int:numero>", methods=["GET", "POST"])
@exige(*PAPEIS_MAPA, "publicador")
def mapa_territorio(cid, numero):
    if request.method=="POST" and g.eu["tipo"] not in PAPEIS_MAPA:
        return jsonify(erro="Sua conta não tem acesso a isso."),403
    if cid != g.cong or not 1 <= numero <= 999:
        return jsonify(erro="Território não encontrado nesta congregação."), 404
    pasta = pasta_mapas(g.cong)
    caminho = os.path.join(pasta, f"{numero}.img")
    if g.eu["tipo"] != "master" and os.path.isfile(os.path.join(pasta, f"{numero}.inativo")):
        return mapa_privado(jsonify(erro="Este território está inativo.")), 403
    if request.method == "GET":
        try:
            with open(caminho, "rb") as f:
                dados = f.read(MAPA_MAX + 1)
        except FileNotFoundError:
            return jsonify(erro="Mapa não encontrado."), 404
        mime = tipo_mapa(dados) if len(dados) <= MAPA_MAX else None
        if not mime:
            return jsonify(erro="Imagem indisponível."), 404
        return mapa_privado(send_file(BytesIO(dados), mimetype=mime, conditional=False, etag=False))
    # A rota é exclusiva para o uploader do app; o restante da API mantém o limite original.
    if request.headers.get("X-Anotar-Mapa") != "1":
        return jsonify(erro="Envie a imagem pelo Anotar."), 400
    if request.content_length is None or request.content_length > MAPA_MAX:
        return jsonify(erro="Envie uma imagem de até 900 KB."), 413
    request.max_content_length = MAPA_MAX
    dados = request.get_data(cache=False)
    if not tipo_mapa(dados):
        return jsonify(erro="Selecione uma imagem PNG, JPG ou WebP válida."), 415
    os.makedirs(pasta, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=pasta, delete=False) as t:
        temporario = t.name
        t.write(dados)
    try:
        if request.args.get("substituir") == "1":
            os.replace(temporario, caminho)
        else:
            try:
                os.link(temporario, caminho)
            except FileExistsError:
                return jsonify(erro="Este número já tem um mapa. Marque Substituir para atualizar."), 409
    finally:
        if os.path.exists(temporario):
            os.unlink(temporario)
    return mapa_privado(jsonify(numero=numero)), 201


def resultado_de(r):
    return r["resultado"] or ("conversa" if r["falou"] else "nc")


@app.post("/api/rua")  # POST: o endereço não fica no log do servidor
@exige()
def sinais_da_rua():
    """NC e "não visitar" da rua, de qualquer publicador da congregação: só o que identifica a casa.
    Nada de nome, morador, observação, autor, id ou histórico: não dá acesso ao registro nem à ficha."""
    rua = plano(str(corpo().get("endereco") or "")[:160])
    if not rua:
        return jsonify([])
    with closing(db()) as c:  # vivas e fichas_vivas já são só da congregação do pedido
        todas, chave = agrupador(c)
        fichas = c.execute("SELECT id, local, endereco, numero, complemento, bloco, apto FROM fichas_vivas WHERE estado='nao_visitar'").fetchall()
    ruas = {plano(r["endereco"]) for r in [*todas, *fichas]}
    if rua not in ruas:
        rua = re.sub(r" \d+$", "", rua)  # "rua x 10", como se digita na busca
    cards = {}
    for r in todas:
        cards.setdefault(chave(r), []).append(r)
    saida, vistas = [], set()
    item = lambda r, situacao: {"numero": r["numero"], "unidade": rotulo_unidade(r), "situacao": situacao}
    for rows in cards.values():
        if rua not in {plano(r["endereco"]) for r in rows}:
            continue
        u = rows[-1]
        ids, locais = {r["acomp_id"] for r in rows}, {ident(r) for r in rows} - {""}
        doc = {f["id"] for f in fichas if f["id"] in ids or f["local"] in locais}
        vistas |= doc
        if doc or resultado_de(u) == "nao_visitar":  # o pedido vale mais que um NC anterior ou posterior
            saida.append({**item(u, "nao_visitar"), "territorio": u["territorio"]})
        elif resultado_de(u) == "nc":
            saida.append({**item(u, "nc"), "territorio": u["territorio"], "data": u["data"]})
    saida += [{**item(f, "nao_visitar"), "territorio": ""} for f in fichas if f["id"] not in vistas and plano(f["endereco"]) == rua]
    saida.sort(key=lambda x: (x["situacao"] != "nao_visitar", int(x["numero"]) if x["numero"].isdigit() else 10**9, x["unidade"]))
    return jsonify(saida)


def base_ruas_poa():
    return os.path.join(os.path.dirname(os.path.abspath(DB)), "ruas-poa.sqlite3")


def projetar_poa(lat, lon):
    """WGS84/SIRGAS2000 -> TM-POA, igual ao .prj da Prefeitura."""
    from math import cos, radians, sin, sqrt, tan
    a = 6378137.0
    f = 1 / 298.257222101
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)
    p, l = radians(lat), radians(lon + 51)
    s, c = sin(p), cos(p)
    tt, cc, aa = tan(p)**2, ep2*c*c, c*l
    n = a / sqrt(1 - e2*s*s)
    m = a * ((1-e2/4-3*e2**2/64-5*e2**3/256)*p
             -(3*e2/8+3*e2**2/32+45*e2**3/1024)*sin(2*p)
             +(15*e2**2/256+45*e2**3/1024)*sin(4*p)-35*e2**3/3072*sin(6*p))
    x = n * (aa+(1-tt+cc)*aa**3/6+(5-18*tt+tt**2+72*cc-58*ep2)*aa**5/120)
    y = m+n*tan(p)*(aa**2/2+(5-tt+9*cc+4*cc**2)*aa**4/24+
                   (61-58*tt+tt**2+600*cc-330*ep2)*aa**6/720)
    return 300000 + 0.999995*x, 5000000 + 0.999995*y


def distancia_trecho2(x, y, ax, ay, bx, by):
    dx, dy = bx-ax, by-ay
    d = dx*dx+dy*dy
    t = max(0., min(1., ((x-ax)*dx+(y-ay)*dy)/d)) if d else 0.
    return (x-ax-t*dx)**2+(y-ay-t*dy)**2


def ponto_anel(x, y, anel):
    dentro, distancia = False, float("inf")
    for (ax, ay), (bx, by) in zip(anel, anel[1:]):
        distancia = min(distancia, distancia_trecho2(x, y, ax, ay, bx, by))
        if (ay > y) != (by > y) and x < ax + (y-ay)*(bx-ax)/(by-ay):
            dentro = not dentro
    return dentro, distancia**0.5


def ponto_mapa(x, y, geometria):
    """A distância à borda considera os recortes internos, não só o contorno."""
    dentro, distancia = False, float("inf")
    tipo, coordenadas = geometria["type"], geometria["coordinates"]
    if tipo == "Polygon":
        coordenadas = [coordenadas]
    elif tipo != "MultiPolygon":
        return dentro, distancia
    for poligono in coordenadas:
        if not poligono:
            continue
        exterior, d = ponto_anel(x, y, poligono[0])
        distancia = min(distancia, d)
        furo = False
        for anel in poligono[1:]:
            i, d = ponto_anel(x, y, anel)
            furo |= i
            distancia = min(distancia, d)
        dentro |= exterior and not furo
    return dentro, distancia


def coordenada_poa(x,y):
    """Inverte a mesma projeção local usada pelo mapa; sem serviço externo."""
    from math import isfinite,hypot
    if not all(isfinite(v) for v in (x,y)) or not 250000<x<330000 or not 1640000<y<1720000:return None
    lat,lon=-30.,-51.2
    h=1e-5
    for _ in range(5):
        u,v=projetar_poa(lat,lon)
        if hypot(x-u,y-v)<.02:break
        a,b=projetar_poa(lat+h,lon);c,d=projetar_poa(lat,lon+h)
        a,b,c,d=(a-u)/h,(b-v)/h,(c-u)/h,(d-v)/h
        det=a*d-b*c
        if abs(det)<1:return None
        dx,dy=x-u,y-v
        lat+=(d*dx-c*dy)/det;lon+=(a*dy-b*dx)/det
    u,v=projetar_poa(lat,lon)
    return [round(lat,6),round(lon,6)] if hypot(x-u,y-v)<.1 and -30.35<lat<-29.75 and -51.45<lon<-50.9 else None


def rota_territorio(t,ruas):
    """Prefere ponto da malha viária dentro da área; senão o rótulo representativo."""
    try:
        x,y=map(float,t["rotulo"]);x0,y0,x1,y1=t["bbox"];g=t["geometria"]
        if not ponto_mapa(x,y,g)[0]:return None
        melhor=None;dist=float("inf")
        for segs in ruas.values():
            for ax,ay,bx,by in segs:
                if max(ax,bx)<x0 or min(ax,bx)>x1 or max(ay,by)<y0 or min(ay,by)>y1:continue
                dx,dy=bx-ax,by-ay;d=dx*dx+dy*dy
                k=max(0.,min(1.,((x-ax)*dx+(y-ay)*dy)/d)) if d else 0.
                u,v=ax+k*dx,ay+k*dy;ds=(x-u)**2+(y-v)**2
                if ds<dist and ponto_mapa(u,v,g)[0]:melhor=(u,v);dist=ds
        return coordenada_poa(*(melhor or (x,y)))
    except (KeyError,TypeError,ValueError,OverflowError):return None


def pontos_geograficos_endereco(rua, numero, c):
    """Somente número/modificador exato. Não interpola nem usa média ou GPS da rua."""
    from nao_em_casa import normalizar_rua, rua_curta
    m = re.fullmatch(r"\s*([0-9]{1,8})(?:\s*([a-zA-Z]))?\s*", str(numero or ""))
    nome = normalizar_rua(rua)
    if not m or not nome or not int(m[1]):
        return []
    n, mod = int(m[1]), (m[2] or "").casefold()
    registros = c.execute("SELECT rua,lat,lon FROM pontos_endereco WHERE rua=? AND numero=? AND mod=? LIMIT 101",
                              (nome,n,mod)).fetchall()
    if not registros:
        registros = c.execute("SELECT rua,lat,lon FROM pontos_endereco WHERE curta=? AND numero=? AND mod=? LIMIT 101",
                              (rua_curta(nome),n,mod)).fetchall()
    if not registros or len(registros)>100 or len({r[0] for r in registros})!=1:
        return []
    if any(r[1] is None or r[2] is None for r in registros):
        return []
    return [(r[1],r[2]) for r in registros]


def pontos_territorio_por_endereco(rua, numero):
    from pathlib import Path
    base=Path(DB).resolve().parent/"enderecos-poa-territorios.sqlite3"
    if not base.is_file():
        return []
    with closing(sqlite3.connect(base.as_uri()+"?mode=ro&immutable=1",uri=True)) as c:
        return [projetar_poa(lat,lon) for lat,lon in pontos_geograficos_endereco(rua,numero,c)]


def pontos_territorio_por_rua(rua):
    """Prévia por endereços conhecidos da rua, nunca uma atribuição de casa."""
    from pathlib import Path
    from nao_em_casa import normalizar_rua, rua_curta
    from math import isfinite
    nome=normalizar_rua(rua)
    base=Path(DB).resolve().parent/"enderecos-poa-territorios.sqlite3"
    if not nome or not base.is_file():
        return []
    with closing(sqlite3.connect(base.as_uri()+"?mode=ro&immutable=1",uri=True)) as c:
        registros=c.execute("SELECT DISTINCT rua,lat,lon FROM pontos_endereco WHERE rua=? LIMIT 2001",(nome,)).fetchall()
        if not registros:
            registros=c.execute("SELECT DISTINCT rua,lat,lon FROM pontos_endereco WHERE curta=? LIMIT 2001",(rua_curta(nome),)).fetchall()
    if not registros or len(registros)>2000 or len({r[0] for r in registros})!=1:
        return []
    return [projetar_poa(lat,lon) for _,lat,lon in registros
            if lat is not None and lon is not None and isfinite(lat) and isfinite(lon)]


def coordenadas_navegacao(casas, cid):
    """Pontos públicos do IBGE, apenas para endereços já autorizados da lista."""
    from pathlib import Path
    from math import hypot,isfinite
    if not rascunho_mapa_dinamico(cid):
        return {}
    base=Path(DB).resolve().parent/"enderecos-poa-territorios.sqlite3"
    pontos={}
    try:
        if base.is_file():
            with closing(sqlite3.connect(base.as_uri()+"?mode=ro&immutable=1",uri=True)) as c:
                cache={}
                for a in casas:
                    k=(a["rua"],a["numero"])
                    if k not in cache:
                        ps=pontos_geograficos_endereco(*k,c)
                        if ps and all(isfinite(lat) and isfinite(lon) for lat,lon in ps):
                            xy=[projetar_poa(lat,lon) for lat,lon in ps]
                            if all(hypot(x-u,y-v)<=20 for x,y in xy for u,v in xy):
                                # Um ponto verdadeiro; nunca a média de lados opostos da rua.
                                cache[k]=list(ps[0])
                            else:cache[k]=None
                        else:cache[k]=None
                    if cache[k] is not None:pontos[a["id"]]=cache[k]
    except (OSError,ValueError,TypeError,sqlite3.Error):
        pass
    return {"cidade_navegacao":"Porto Alegre, RS, Brasil","pontos_navegacao":pontos}


def sugerir_territorio_geo(mapas, pontos, inativos, precisao=0):
    """Classifica apenas se todos os pontos concordam e se afastam de outras áreas."""
    possiveis, escolhidos = set(), []
    for x,y in pontos:
        internos, proximos = [], []
        for mapa in mapas:
            n = mapa["numero"]
            margem = max(8.,float(mapa["margem_m"])) + precisao
            if "bbox" in mapa:
                x0,y0,x1,y1=mapa["bbox"]
                if not (x0-margem<=x<=x1+margem and y0-margem<=y<=y1+margem):
                    continue
            dentro, distancia = ponto_mapa(x,y,mapa["geometria"])
            if dentro:
                internos.append((n,distancia,margem,mapa["confiavel"]))
                if n not in inativos:
                    possiveis.add(n)
            elif distancia <= margem:
                proximos.append(n)
        if len(internos)==1:
            n,distancia,margem,confiavel=internos[0]
            if n not in inativos and confiavel and distancia>margem and not proximos:
                escolhidos.append(n)
    resultado = escolhidos[0] if pontos and len(escolhidos)==len(pontos) and len(set(escolhidos))==1 else None
    return {"territorio":resultado,"candidatos":sorted(possiveis),
            "motivo":"encontrado" if resultado else "conferir" if possiveis else "indefinido"}



def territorio_ponto_isolado(mapas,pontos,inativos):
    """Aceita pontos junto ao passeio apenas quando a área vizinha está distante."""
    from math import isfinite
    if not pontos or len(pontos)>100:return None
    resultado=set()
    for x,y in pontos:
        if not (isfinite(x) and isfinite(y)):return None
        dist=[]
        for m in mapas:
            x0,y0,x1,y1=m["bbox"]
            if not (x0-25<=x<=x1+25 and y0-25<=y<=y1+25):continue
            dentro,d=ponto_mapa(x,y,m["geometria"])
            if dentro or d<=25:dist.append((m,dentro,d))
        # Um segundo território próximo, mesmo inativo ou preliminar, impede a inferência.
        if len(dist)!=1:return None
        m,dentro,d=dist[0]
        if m["numero"] in inativos or not m["confiavel"] or (not dentro and d>8):return None
        resultado.add(m["numero"])
    return next(iter(resultado)) if len(resultado)==1 else None


def vizinhos_endereco_territorio(rua,numero,c):
    """Somente número simples, mesma via não ambígua, vizinhança curta."""
    from nao_em_casa import normalizar_rua,rua_curta
    from math import isfinite
    nome=normalizar_rua(rua)
    if not nome or not re.fullmatch(r"[0-9]{1,8}",str(numero or "").strip()):return []
    n=int(numero)
    if n<=0:return []
    registros=c.execute("SELECT rua,numero,lat,lon FROM pontos_endereco WHERE rua=? AND numero BETWEEN ? AND ? AND mod='' LIMIT 201",(nome,n-35,n+35)).fetchall()
    if not registros:
        # Não aceitar dois logradouros homônimos, inclusive fora da faixa.
        nomes=c.execute("SELECT DISTINCT rua FROM pontos_endereco WHERE curta=? LIMIT 2",(rua_curta(nome),)).fetchall()
        if len(nomes)!=1:return []
        registros=c.execute("SELECT rua,numero,lat,lon FROM pontos_endereco WHERE rua=? AND numero BETWEEN ? AND ? AND mod='' LIMIT 201",(nomes[0][0],n-35,n+35)).fetchall()
    if len(registros)>200 or any(a is None or b is None or not isfinite(a) or not isfinite(b) for _,_,a,b in registros):return []
    return [(i,projetar_poa(a,b)) for _,i,a,b in registros if type(i) is int and i>0 and i!=n]


def inferir_territorio_trecho(mapas,inativos,numero,vizinhos):
    """Exige concordância dos números próximos e continuidade física.
    Sem números que cercam o alvo do mesmo lado, informa só candidato.
    """
    from math import hypot
    if not re.fullmatch(r"[0-9]{1,8}",str(numero or "").strip()):return None,None
    n=int(numero)
    if not n:return None,None
    por_n={}
    for i,p in vizinhos:por_n.setdefault(i,[]).append(p)
    baixos=sorted((i for i in por_n if i<n),reverse=True)
    altos=sorted(i for i in por_n if i>n)
    if not baixos or not altos:return None,None
    lado_b=[i for i in baixos if i%2==n%2]
    lado_a=[i for i in altos if i%2==n%2]
    auto=bool(lado_b and lado_a)
    lo,hi=(lado_b[0],lado_a[0]) if auto else (baixos[0],altos[0])
    if max(n-lo,hi-n)>30 or hi-lo>50:return None,None
    # Inclui os dois lados da via e um número adicional de cada extremo,
    # quando disponível: se houver outra área, a ambiguidade é preservada.
    proximos={i for i in por_n if lo<=i<=hi}
    proximos.update(baixos[:2]+altos[:2])
    if len(proximos)<3:return None,None
    pts=[p for i in proximos for p in por_n[i]]
    t=territorio_ponto_isolado(mapas,pts,inativos)
    if t is None:return None,None
    if any(hypot(x-u,y-v)>120 for x,y in pts for u,v in pts):return None,None
    # Cada par extremo deve seguir dentro ou junto de uma única área;
    # não interpolar através de uma lacuna, praça ou outro território.
    for x,y in por_n[lo]:
        for u,v in por_n[hi]:
            if hypot(x-u,y-v)>90:return None,None
            amostras=[(x+(u-x)*k/10,y+(v-y)*k/10) for k in range(11)]
            if territorio_ponto_isolado(mapas,amostras,inativos)!=t:return None,None
    return (t,t) if auto else (None,t)


def sugestao_pontos_territorio(mapas,inativos,rua,numero,pontos,base):
    from pathlib import Path
    if pontos:
        r=sugerir_territorio_geo(mapas,pontos,inativos)
        if not r["territorio"]:
            t=territorio_ponto_isolado(mapas,pontos,inativos)
            if t is not None:
                return {"territorio":t,"candidatos":[t],"motivo":"proximidade_isolada","fonte":"IBGE proximidade","provisorio":True,"pontos":pontos}
        return {**r,"fonte":"IBGE","provisorio":True,"pontos":pontos}
    vazio={"territorio":None,"candidatos":[],"motivo":"endereco_nao_encontrado","pontos":[]}
    if not re.fullmatch(r"[0-9]{1,8}",str(numero or "").strip()) or not Path(base).is_file():return vazio
    with closing(sqlite3.connect(Path(base).as_uri()+"?mode=ro&immutable=1",uri=True)) as c:
        vizinhos=vizinhos_endereco_territorio(rua,numero,c)
    t,candidato=inferir_territorio_trecho(mapas,inativos,numero,vizinhos)
    if candidato is None:return vazio
    return {**vazio,"territorio":t,"candidatos":[candidato],"motivo":"trecho_numeracao" if t else "trecho_a_conferir","fonte":"IBGE trecho","provisorio":True}


def chave_confirmacao_territorio(cid, rua, numero):
    """Uma confirmação vale apenas para este endereço exato na congregação."""
    from nao_em_casa import normalizar_rua
    if not isinstance(rua,str) or not isinstance(numero,str) or len(rua)>160 or len(numero)>60:
        return None
    nome=normalizar_rua(rua)
    n=numero_normalizado(numero)
    if not nome or not n or n=="S/N":
        return None
    n=n.casefold()
    if n.isascii() and n.isdigit():
        n=str(int(n))
    return f"territorio_confirmado:{cid}:"+hashlib.sha256(json.dumps([nome,n],ensure_ascii=False).encode("utf8")).hexdigest()


def territorio_confirmavel(cid, terr, mapas=None):
    mapas=mapas or rascunho_mapa_dinamico(cid)
    return bool(mapas and isinstance(terr,str) and re.fullmatch(r"[1-9]|[12]\d|30",terr,re.ASCII)
                and any(str(t["numero"])==terr for t in mapas["territorios"])
                and not os.path.isfile(os.path.join(pasta_mapas(cid),f"{terr}.inativo")))


def ler_confirmacao_territorio(c,cid,rua,numero,mapas=None):
    k=chave_confirmacao_territorio(cid,rua,numero)
    if not k:return None
    r=c.execute("SELECT valor FROM marcos WHERE chave=?",(k,)).fetchone()
    try:
        d=json.loads(r["valor"]) if r else None
        if d and territorio_confirmavel(cid,d.get("territorio"),mapas):return d
    except (ValueError,TypeError,KeyError):
        pass
    return None


def gravar_confirmacao_territorio(c,cid,rua,numero,terr):
    """Somente escolha explícita de liderança; não aprende com anotações comuns."""
    if g.eu["tipo"] not in ("master","dirigente"):
        return False
    k=chave_confirmacao_territorio(cid,rua,numero)
    if not k or not territorio_confirmavel(cid,terr):
        return False
    anterior=ler_confirmacao_territorio(c,cid,rua,numero)
    if anterior and anterior["territorio"]==terr:return True
    valor={"territorio":terr,"quando":time.time(),"autor":g.eu["id"]}
    c.execute("INSERT INTO marcos(chave,valor) VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
              (k,json.dumps(valor,ensure_ascii=False)))
    auditar(c,"confirmar_territorio_endereco",f"{rua}, {numero}: T{anterior['territorio'] if anterior else '?'} → T{terr}",cid)
    return True


@app.post("/api/territorios/confirmar-endereco")
@exige("master","dirigente")
def confirmar_territorio_endereco():
    j=corpo()
    rua,numero,terr=(j.get(k) for k in ("rua","numero","territorio"))
    if not chave_confirmacao_territorio(g.cong,rua,numero):
        return jsonify(erro="Informe um endereço com número identificável."),400
    if not territorio_confirmavel(g.cong,terr):
        return jsonify(erro="Selecione um território ativo do mapa."),400
    with closing(db()) as c,c:
        c.execute("BEGIN IMMEDIATE")
        anterior=ler_confirmacao_territorio(c,g.cong,rua,numero)
        if j.get("anterior")!=(anterior["territorio"] if anterior else None):
            return jsonify(erro="A confirmação mudou. Reabra o mapa para conferir."),409
        if not gravar_confirmacao_territorio(c,g.cong,rua,numero,terr):
            return jsonify(erro="Não foi possível confirmar."),400
    return mapa_privado(jsonify(ok=True,territorio=int(terr),confirmado=True))


def sugestao_territorio_endereco(cid, rua, numero):
    """Sugestão provisória: sem decidir em divisas ou em áreas a revisar."""
    vazio = {"territorio":None,"candidatos":[],"motivo":"indisponivel"}
    d=rascunho_mapa_dinamico(cid)
    if not d:
        return vazio
    try:
        with closing(db()) as c:
            confirmado=ler_confirmacao_territorio(c,cid,rua,numero,d)
        try:pontos=pontos_territorio_por_endereco(rua,numero)
        except (OSError,ValueError,TypeError,sqlite3.Error):pontos=[]
        if confirmado:
            n=int(confirmado["territorio"])
            return {"territorio":n,"candidatos":[n],"motivo":"confirmado","confirmado":True,
                    "fonte":"Confirmação da liderança","pontos":pontos}
        mapas=[]
        inativos=set()
        pasta=pasta_mapas(cid)
        for t in limites_territorios(cid,d):
            n=t["numero"]
            if type(n) is not int or not 1<=n<=30:
                return vazio
            if os.path.isfile(os.path.join(pasta,f"{n}.inativo")):
                inativos.add(n)
            # Mapa substituído perde a elegibilidade, mas continua sendo uma
            # área de incerteza para evitar atribuição indevida ao vizinho.
            path=os.path.join(pasta,f"{n}.img")
            valido=False
            if os.path.isfile(path):
                with open(path,"rb") as f:
                    dados=f.read(MAPA_MAX+1)
                valido=len(dados)<=MAPA_MAX and (hashlib.sha256(dados).hexdigest()==t.get("hash_cartao") or (t.get("limite_confirmado") and estado_limite_territorio(cid,t,{"revisao":t["revisao_limite"],"confirmado":True})["limite_confirmado"]))
            mapas.append({**t,"confiavel":valido and not t["revisar"],"margem_m":20 if t["revisar"] or not valido else 12})
        if not str(numero or "").strip():
            # Pontos da rua fornecem apenas possíveis territórios, pois a mesma
            # via pode atravessar limites, inclusive em trechos sem pontos IBGE.
            pontos_rua=pontos_territorio_por_rua(rua)
            if pontos_rua:
                previa=sugerir_territorio_geo(mapas,pontos_rua,inativos)
                return {**vazio,"candidatos":previa["candidatos"],"motivo":"previa_rua","fonte":"IBGE","provisorio":True}
            return {**vazio,"motivo":"rua_sem_referencia"}
        return sugestao_pontos_territorio(mapas,inativos,rua,numero,pontos,
                 os.path.join(os.path.dirname(os.path.abspath(DB)),"enderecos-poa-territorios.sqlite3"))
    except (OSError,ValueError,KeyError,TypeError,sqlite3.Error):
        return vazio


def sugestao_territorio_gps_visita(cid,rua,numero,ponto,precisao,anterior):
    """GPS temporário solicitado no local; nunca persiste coordenadas ou memoriza a inferência."""
    from pathlib import Path
    from nao_em_casa import normalizar_rua
    from math import hypot
    if not rua.strip() or not numero.strip() or precisao>25 or anterior.get("territorio"):
        return anterior
    try:
        d=rascunho_mapa_dinamico(cid)
        if not d:return anterior
        candidatos=limites_territorios(cid,d)
        inativos={t["numero"] for t in candidatos if os.path.isfile(os.path.join(pasta_mapas(cid),f"{t['numero']}.inativo"))}
        mapas=[{**t,"confiavel":not t["revisar"],"margem_m":20 if t["revisar"] else 12} for t in candidatos]
        r=sugerir_territorio_geo(mapas,[ponto],inativos,precisao)
        if not r["territorio"]:
            return {**anterior,"candidatos":sorted(set(anterior.get("candidatos",[])+r["candidatos"])),"motivo":"gps_limite"}
        n=r["territorio"]
        # Não contradiz dados precisos de outro endereço/território.
        if anterior.get("candidatos") and n not in anterior["candidatos"]:return {**anterior,"motivo":"gps_conflito"}
        if anterior.get("pontos") and any(hypot(p[0]-ponto[0],p[1]-ponto[1])>max(35,precisao+20) for p in anterior["pontos"]):return {**anterior,"motivo":"gps_conflito"}
        with closing(sqlite3.connect(Path(base_ruas_poa()).as_uri()+"?mode=ro&immutable=1",uri=True)) as c:
            ruas=ruas_proximas(c,*ponto,precisao)
        if normalizar_rua(rua) not in {normalizar_rua(n) for n in ruas}:return {**anterior,"motivo":"gps_rua_diferente"}
        return {**anterior,"territorio":n,"candidatos":[n],"fonte":"GPS","motivo":"gps_visita","provisorio":True}
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error):return anterior


@app.post("/api/territorios/sugerir")
@exige()
def sugerir_territorio():
    j=corpo()
    rua,numero=j.get("rua"),j.get("numero")
    if not isinstance(rua,str) or not isinstance(numero,str) or len(rua)>160 or len(numero)>60:
        return mapa_privado(jsonify(territorio=None,candidatos=[],motivo="indefinido"))
    r=sugestao_territorio_endereco(g.cong,rua,numero)
    gps=j.get("gps")
    if isinstance(gps,dict):
        from math import isfinite
        lat,lon,precisao=(gps.get(k) for k in ("latitude","longitude","precisao"))
        if all(type(v) in (int,float) and isfinite(v) for v in (lat,lon,precisao)) and -30.30<=lat<=-29.95 and -51.31<=lon<=-50.98 and 0<=precisao<=70:
            r["ponto_gps"]=projetar_poa(lat,lon)
            r["precisao_gps"]=precisao
            if j.get("gps_visita") is True:
                r=sugestao_territorio_gps_visita(g.cong,rua,numero,r["ponto_gps"],precisao,r)
        else:r["gps_impreciso"]=True
    return mapa_privado(jsonify(r))


def ruas_proximas(c, x, y, precisao):
    raio_inicial = max(15, min(40, precisao + 10))
    perto = {}
    # O GPS pode estar preciso e ainda cair dentro de um predio ou longe do eixo da via.
    # So ampliar quando o raio curto nao encontra nada, preservando a escolha na esquina.
    for raio in (raio_inicial, 75):
        for nome, ax, ay, bx, by in c.execute("""SELECT r.nome, p.ax, p.ay, p.bx, p.by
            FROM trechos t JOIN pontos p ON p.id=t.id JOIN ruas r ON r.id=p.rua
            WHERE t.xmin<=? AND t.xmax>=? AND t.ymin<=? AND t.ymax>=?""",
            (x+raio,x-raio,y+raio,y-raio)):
            d = distancia_trecho2(x, y, ax, ay, bx, by)
            if d <= raio**2:
                perto[nome] = min(d, perto.get(nome, d))
        if perto:
            break
    if not perto:
        return []
    limite = min(perto.values())**0.5 + max(12, min(25, precisao))
    return [nome for nome, d in sorted(perto.items(), key=lambda p: (p[1], p[0])) if d <= limite**2][:3]


@app.post("/api/ruas/localizar")
@exige()
def localizar_ruas():
    return buscar_ruas_por_gps()


def buscar_ruas_por_gps():
    from math import isfinite
    from pathlib import Path
    j = corpo()
    valores = [j.get(k) for k in ("latitude", "longitude", "precisao")]
    if any(type(v) not in (int, float) or not -1e8 < v < 1e8 or not isfinite(v) for v in valores):
        return jsonify(erro="Não foi possível ler a localização."), 400
    lat, lon, precisao = valores
    if not -90 <= lat <= 90 or not -180 <= lon <= 180 or not 0 <= precisao <= 70:
        return jsonify(erro="O GPS está impreciso. Digite a rua ou tente de novo ao ar livre."), 422
    if not (-30.30 <= lat <= -29.95 and -51.31 <= lon <= -50.98):
        return jsonify(ruas=[])
    base = Path(base_ruas_poa())
    if not base.is_file():
        return jsonify(erro="Busca temporariamente indisponível. Digite o nome da rua."), 503
    try:
        with closing(sqlite3.connect(base.as_uri() + "?mode=ro&immutable=1", uri=True)) as c:
            x, y = projetar_poa(lat, lon)
            opcoes = ruas_proximas(c, x, y, precisao)
    except sqlite3.Error:
        return jsonify(erro="Não foi possível buscar as ruas. Digite o nome da rua."), 503
    resp = jsonify(ruas=opcoes)
    resp.headers["Cache-Control"] = "private, no-store"
    return resp


@app.get("/api/ruas")
@exige()
def ruas():
    """Ruas já registradas, as mais usadas primeiro: alimentam a sugestão enquanto a pessoa digita."""
    with closing(db()) as c:
        conta = Counter(rua_limpa(r[0]) for r in c.execute("SELECT endereco FROM vivas"))
    return jsonify([r for r, _ in sorted(conta.items(), key=lambda x: (-x[1], x[0]))][:300])


RESULTADOS = {
    "nc": "NC · Não em casa",
    "conversa": "Atendeu",
    "re": "RE · Revisitar",
    "eb": "EB · Interesse em estudo bíblico",
    "sem_interesse": "Sem interesse no momento",
    "nao_visitar": "Pediu para não receber visitas",
}
CAMPANHA_INICIO, CAMPANHA_FIM = "2026-12-07", "2027-01-31"
RETORNOS_CAMPANHA = {
    "ausente": ("nc", "Não estava em casa"),
    "ocupada": ("conversa", "Pessoa estava ocupada"),
    "combinar": ("conversa", "Combinar outro retorno"),
    "remarcar": ("conversa", "Remarcar"),
    "aceitou": ("conversa", "Aceitou estudar"),
    "nao_agora": ("sem_interesse", "Não quis estudar agora"),
    "nao_visitar": ("nao_visitar", "Pediu para não receber visitas"),
}
TIPOS_FICHA = {"re": "RE", "eb": "EB (interesse)", "estudo": "Estudo em andamento"}
AVISO_NAO_VISITAR = "O morador pediu para não receber visitas: nenhum retorno foi aberto."


def hoje_pt():
    """Data de hoje em Porto Alegre (UTC-3 o ano todo desde 2019, sem horário de verão). Sem tzdata no Windows, por isso não usa zoneinfo."""
    return datetime.now(timezone(timedelta(hours=-3))).date().isoformat()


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


def anotar(c, aid, texto, visita_id=None):
    c.execute("INSERT INTO historico (acomp_id, quando, autor, texto, visita_id) VALUES (?,?,?,?,?)",
              (aid, time.time(), g.eu["nome"], texto, visita_id))


def marcar(c, f, dia, hora):
    """Troca o próximo compromisso, deixando no histórico a data anterior e a nova."""
    if (dia, hora) == (f["dia"], f["hora"]):
        return
    c.execute("UPDATE acompanhamentos SET dia=?, hora=? WHERE id=?", (dia, hora, f["id"]))
    if not dia:
        anotar(c, f["id"], f"Compromisso cancelado (era {br(f['dia'], f['hora'])})")
    else:
        anotar(c, f["id"], f"Reagendado: {br(f['dia'], f['hora'])} → {br(dia, hora)}" if f["dia"] else f"Compromisso marcado: {br(dia, hora)}")


def encerrar(c, aid, estado, texto, visita_id=None):
    """Sai da agenda ativa, mas a ficha e o histórico ficam."""
    c.execute("UPDATE acompanhamentos SET estado=?, dia='', hora='' WHERE id=?", (estado, aid))
    c.execute("UPDATE transferencias SET estado='cancelada' WHERE acomp_id=? AND estado='pendente'", (aid,))
    anotar(c, aid, texto, visita_id)


def abrir_ficha(c, v, tipo, responsavel, estado="ativo"):
    return c.execute(
        "INSERT INTO acompanhamentos (local, endereco, numero, complemento, bloco, apto, tipo, estado, responsavel_id, congregacao_id) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (ident(v), v["endereco"], v["numero"], v["complemento"], v["bloco"], v["apto"], tipo, estado, responsavel, g.cong),
    ).lastrowid


def acompanhar(c, j, v, autor_conta, responsavel, fichas):
    """Efeito de uma tentativa nos acompanhamentos. fichas: as não encerradas do card (por vínculo ou endereço).
    Devolve (id da ficha ou None, aviso ou None)."""
    res, local = v["resultado"], ident(v)
    donos = {g.eu["id"], autor_conta, responsavel}
    f = None
    if type(j.get("acomp")) is int:  # veio da ficha: vale mesmo em casa sem número
        f = c.execute("SELECT * FROM fichas_vivas WHERE id=? AND estado='ativo'", (j["acomp"],)).fetchone()
        if f and f["responsavel_id"] not in donos:
            f = None
    if not f:  # inclusive a de outra grafia do mesmo card
        f = next((x for x in fichas if x["estado"] == "ativo"), None)
    quem = f"Tentativa de {v['nome']} em {br(v['data'], v['hora'])}: {RESULTADOS[res]}"
    if v["nome"] != g.eu["nome"]:
        quem += f" (digitada por {g.eu['nome']})"

    if res == "nao_visitar":  # vale para a casa toda, seja de quem for o acompanhamento
        alvos = {f["id"]: f} if f else {}
        alvos.update({x["id"]: x for x in fichas if x["estado"] != "nao_visitar"})
        if local:
            alvos.update({x["id"]: x for x in c.execute("SELECT * FROM fichas_vivas WHERE local=? AND estado<>'nao_visitar'", (local,))})
        for alvo in alvos.values():
            encerrar(c, alvo["id"], "nao_visitar", quem + ". Retornos cancelados.")
        if alvos:
            return next(iter(alvos)), None
        aid = abrir_ficha(c, v, "re", responsavel, "nao_visitar")
        anotar(c, aid, quem)
        return aid, None

    if res == "eb" and j.get("estudo_aceito") is True:
        if f and f["responsavel_id"] not in donos:
            return f["id"], "Esse endereço já tem acompanhamento com outro publicador."
        ja_aceito = next((x for x in fichas if x["estado"] == "aceito"), None)
        if not f and ja_aceito:
            return ja_aceito["id"], "Já havia um estudo aceito para este endereço."
        aid = f["id"] if f else abrir_ficha(c, v, "eb", responsavel)
        nome, tel = ler_contato(j)
        c.execute("""UPDATE acompanhamentos SET tipo='eb',estado='aceito',aceito_dia=?,dia='',hora='',
                     contato=COALESCE(NULLIF(?,''),contato),telefone=COALESCE(NULLIF(?,''),telefone) WHERE id=?""",
                  (v["data"], nome, tel, aid))
        anotar(c, aid, quem + ". Estudo aceito.")
        return aid, None

    if not f:
        if res not in ("re", "eb"):
            return None, None
        if any(x["estado"] == "nao_visitar" for x in fichas):
            return None, AVISO_NAO_VISITAR
        aid = abrir_ficha(c, v, res, responsavel)
        anotar(c, aid, f"Acompanhamento aberto ({TIPOS_FICHA[res]}). {quem}")
        c.execute("UPDATE acompanhamentos SET contato=?, telefone=? WHERE id=?", (*ler_contato(j), aid))
        marcar(c, c.execute("SELECT * FROM fichas_vivas WHERE id=?", (aid,)).fetchone(), *ler_compromisso(j, "proximo_dia", "proximo_hora"))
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
    dia, hora = ("", "") if res == "nc" else ler_compromisso(j, "proximo_dia", "proximo_hora")
    if dia:
        marcar(c, f, dia, hora)
    elif f["dia"] and f["dia"] <= v["data"]:  # o compromisso que havia foi cumprido
        c.execute("UPDATE acompanhamentos SET dia='', hora='' WHERE id=?", (f["id"],))
        anotar(c, f["id"], f"Compromisso de {br(f['dia'], f['hora'])} cumprido")
    return f["id"], None


def resumo_ficha(f, completo=True):
    d = {k: f[k] for k in ("id", "endereco", "numero", "complemento", "bloco", "apto", "dia", "hora")}
    d["unidade"] = rotulo_unidade(f)
    if completo:  # quem ainda não aceitou uma transferência não vê interesse nem contato
        visivel = f["estado"] != "nao_visitar"
        d.update(tipo=f["tipo"], estado=f["estado"], contato=f["contato"] if visivel else "", telefone=f["telefone"] if visivel else "", aceito_dia=f["aceito_dia"])
    return d


def ficha_visivel(c, aid, agir=False):
    """A ficha, se a pessoa é a responsável (ou, só para ver, tem acesso liberado)."""
    f = c.execute("SELECT * FROM fichas_vivas WHERE id=?", (aid,)).fetchone()
    if f and (f["responsavel_id"] == g.eu["id"] or (not agir and c.execute("SELECT 1 FROM acessos WHERE acomp_id=? AND usuario_id=?", (aid, g.eu["id"])).fetchone())):
        return f
    return None


NAO_ACHOU = "Acompanhamento não encontrado."


def metadados_fichas(c, fichas):
    """Metadados de fichas que o solicitante já tem autorização para consultar."""
    ids = {f["id"] for f in fichas}
    if not ids:
        return {}
    visitas, chave = agrupador(c)
    metas,origens = {},{}
    for v in visitas:
        if v["acomp_id"] in ids:
            origens.setdefault(v["acomp_id"], ", ".join(titulo_limpo(n) for n in v["nome"].split("\n") if n.strip()))
            metas[v["acomp_id"]] = dict(registro_data=v["data"], registro_hora=v["hora"],
                                      territorio=v["territorio"], chave_registro=chave(v))
    for f in fichas:
        if f["id"] not in metas:
            h = c.execute("SELECT MIN(quando) FROM historico WHERE acomp_id=?", (f["id"],)).fetchone()[0]
            dt = datetime.fromtimestamp(h, timezone(timedelta(hours=-3))) if h is not None else None
            metas[f["id"]] = dict(registro_data=dt.date().isoformat() if dt else "",
                                  registro_hora=dt.strftime("%H:%M") if dt else "",
                                  territorio="", chave_registro="")
        info=metas[f["id"]]
        info["registrado_por"]=origens.get(f["id"],"")
        t=c.execute("""SELECT t.id,u.nome FROM transferencias t LEFT JOIN usuarios u ON u.id=t.de
            WHERE t.acomp_id=? AND t.estado='aceita' AND t.para=? ORDER BY t.id DESC LIMIT 1""",(f["id"],f["responsavel_id"])).fetchone()
        if t:
            info["transferido_por"]=t["nome"] or "Publicador"
            info["observacao_transferencia"]=observacao_transferencia(c,t["id"])
    return metas


def observacao_transferencia(c,tid):
    r=c.execute("SELECT valor FROM marcos WHERE chave=?",(f"transferencia_obs:{g.cong}:{tid}",)).fetchone()
    return r["valor"] if r else ""


def guardar_observacao_transferencia(c,tid,obs):
    if obs:
        c.execute("INSERT INTO marcos(chave,valor) VALUES (?,?)",(f"transferencia_obs:{g.cong}:{tid}",obs))


@app.get("/api/agenda")
@exige()
def agenda():
    with closing(db()) as c:
        nomes = dict(c.execute("SELECT id,nome FROM usuarios WHERE congregacao_id=? OR tipo='master'", (g.cong,)))
        minhas = c.execute("""
            SELECT a.*, CASE WHEN t.estado='recusada' THEN COALESCE(u.nome,'Publicador') END AS recusada_por,
                   CASE WHEN t.estado='pendente' THEN COALESCE(u.nome,'Publicador') END AS pendente_para
            FROM fichas_vivas a
            LEFT JOIN transferencias t ON t.id=(
                SELECT MAX(x.id) FROM transferencias x WHERE x.acomp_id=a.id
            ) AND t.de=a.responsavel_id AND a.estado IN ('ativo','aceito')
            LEFT JOIN usuarios u ON u.id=t.para AND u.congregacao_id=a.congregacao_id
            WHERE a.responsavel_id=? ORDER BY a.dia,a.hora,a.id
        """, (g.eu["id"],)).fetchall()
        outras = c.execute("SELECT a.* FROM fichas_vivas a JOIN acessos x ON x.acomp_id=a.id WHERE x.usuario_id=? ORDER BY a.dia, a.hora", (g.eu["id"],)).fetchall()
        pedidos = c.execute(
            "SELECT t.id AS pedido, u.nome AS de_nome, a.* FROM transferencias t JOIN fichas_vivas a ON a.id=t.acomp_id JOIN usuarios u ON u.id=t.de WHERE t.para=? AND t.estado='pendente'",
            (g.eu["id"],),
        ).fetchall()
        metas = metadados_fichas(c, [*minhas, *outras])
    return jsonify(
        campanha_fim=CAMPANHA_FIM, campanha_aberta=CAMPANHA_INICIO <= hoje_pt() <= CAMPANHA_FIM,
        minhas=[{**resumo_ficha(f), **metas[f["id"]], "dono": True, "responsavel": g.eu["nome"],
                 **({"recusada_por": f["recusada_por"]} if f["recusada_por"] else {}),
                 **({"pendente_para": f["pendente_para"]} if f["pendente_para"] else {})} for f in minhas],
        compartilhadas=[{**resumo_ficha(f), **metas[f["id"]], "dono": False, "responsavel": nomes.get(f["responsavel_id"], "")} for f in outras],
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
        historico = [dict(r) for r in c.execute("SELECT quando, autor, texto, visita_id FROM historico WHERE acomp_id=? ORDER BY id DESC", (aid,))]
        retornos = []  # só disponível a quem já pode abrir esta ficha
        if request.args.get("linha") == "1":
            retornos = [dict(r) for r in c.execute("""
                SELECT id, data, hora, nome, obs, resultado, retorno_opcao FROM vivas
                WHERE acomp_id=? AND retorno_campanha=1 ORDER BY data DESC, hora DESC, id DESC
            """, (aid,))]
        pendente = c.execute("SELECT u.nome FROM transferencias t JOIN usuarios u ON u.id=t.para WHERE t.acomp_id=? AND t.estado='pendente'", (aid,)).fetchone()
        acessos = [dict(r) for r in c.execute("SELECT u.id, u.nome FROM acessos x JOIN usuarios u ON u.id=x.usuario_id WHERE x.acomp_id=?", (aid,))] if dono else []
        responsavel = c.execute("SELECT nome FROM usuarios WHERE id=?", (f["responsavel_id"],)).fetchone()
    return jsonify(
        **resumo_ficha(f), dono=dono, historico=historico, retornos=retornos, acessos=acessos, campanha_aberta=CAMPANHA_INICIO <= hoje_pt() <= CAMPANHA_FIM,
        transferindo_para=pendente["nome"] if pendente else "", responsavel=responsavel["nome"] if responsavel else "",
    )


def mexer(aid, agir, estados=("ativo",)):
    """Roda a ação em transação, só para o responsável e nos estados permitidos."""
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        f = ficha_visivel(c, aid, agir=True)
        if not f:
            return jsonify(erro=NAO_ACHOU), 404
        if f["estado"] not in estados:
            return jsonify(erro="Esse acompanhamento já foi encerrado."), 409
        erro = agir(c, f, corpo())
    return (jsonify(erro=erro), 400) if erro else jsonify(ok=True)


@app.post("/api/acompanhamentos/<int:aid>/agendar")
@exige()
def agendar(aid):
    def agir(c, f, j):
        try:
            dia, hora = ler_compromisso(j)
            if j.get("campanha") is True:
                hoje = hoje_pt()
                if not CAMPANHA_INICIO <= hoje <= CAMPANHA_FIM:
                    return "A campanha encerrou. A ficha e o histórico continuam disponíveis."
                if dia and not hoje <= dia <= CAMPANHA_FIM:
                    return "Escolha uma data de hoje até 31/01/2027."
            marcar(c, f, dia, hora)
        except ValueError:
            return "Data ou hora inválida (a hora precisa de um dia)."
    return mexer(aid, agir)


@app.post("/api/acompanhamentos/<int:aid>/retorno-campanha")
@exige()
def retorno_campanha(aid):
    j = corpo()
    opcao = j.get("resultado")
    obs = j.get("obs", "")
    if not isinstance(obs, str) or len(obs) > 1000:
        return jsonify(erro="Observações devem ter até 1000 caracteres."), 400
    codigo = j.get("chave", "")
    if not isinstance(opcao, str) or opcao not in RETORNOS_CAMPANHA or not isinstance(codigo, str) or not re.fullmatch(r"[a-zA-Z0-9-]{15,60}", codigo):
        return jsonify(erro="Escolha o resultado do retorno."), 400
    if opcao == "nao_visitar" and not obs.strip():
        return jsonify(erro="Informe o motivo em Observações."), 400
    try:
        hoje = hoje_pt()
        dia, hora = ler_compromisso(j)
        if dia and (opcao not in ("ausente", "ocupada", "combinar", "remarcar") or not hoje <= dia <= CAMPANHA_FIM):
            raise ValueError()
    except ValueError:
        return jsonify(erro="Escolha uma próxima data dentro da campanha, até 31/01/2027."), 400
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        f = ficha_visivel(c, aid, agir=True)
        if not f:
            return jsonify(erro=NAO_ACHOU), 404
        cod = "rc:" + codigo
        repetido = c.execute("SELECT id,visita FROM visitas WHERE chave=? AND acomp_id=? AND usuario_id=? AND congregacao_id=?", (cod, aid, g.eu["id"], g.cong)).fetchone()
        if repetido:
            return jsonify(ok=True, id=repetido["id"], visita=repetido["visita"])
        if not CAMPANHA_INICIO <= hoje <= CAMPANHA_FIM:
            return jsonify(erro="A campanha terminou. O histórico e a transferência continuam disponíveis."), 409
        if f["estado"] != "ativo":
            return jsonify(erro="Este acompanhamento já saiu das revisitas da campanha."), 409
        todos, chave = agrupador(c)
        ligados = [r for r in todos if r["acomp_id"] == aid or (f["local"] and ident(r) == f["local"])]
        chave_card = chave(ligados[-1]) if ligados else None
        resultado, rotulo = RETORNOS_CAMPANHA[opcao]
        territorio = next((r["territorio"] for r in ligados if r["territorio"]), "")
        anteriores = [r["visita"] or 0 for r in c.execute(f"SELECT {COLUNAS} FROM visitas WHERE congregacao_id=?", (g.cong,)) if chave_card and chave(r) == chave_card]
        tentativa = 1 + max(anteriores, default=0)
        hora_visita = datetime.now(timezone(timedelta(hours=-3))).strftime("%H:%M")
        v = c.execute("""INSERT INTO visitas (data,hora,nome,endereco,numero,bloco,apto,complemento,falou,resultado,chave,visita,
          usuario_id,digitado_por,acomp_id,congregacao_id,territorio,card,obs,retorno_campanha,retorno_opcao)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?)""",
          (hoje,hora_visita,g.eu["nome"],f["endereco"],f["numero"],f["bloco"],f["apto"],f["complemento"],int(resultado!="nc"),resultado,cod,
           tentativa,g.eu["id"],g.eu["id"],aid,g.cong,territorio,chave_card,obs.strip(),opcao)).lastrowid
        if opcao == "nao_visitar":
            fichas = c.execute("SELECT * FROM fichas_vivas WHERE id=? OR (local<>'' AND local=?)", (aid, f["local"])).fetchall()
            for outra in fichas:
                if outra["estado"] != "nao_visitar":
                    encerrar(c, outra["id"], "nao_visitar", "Pediu para não receber visitas. Retornos cancelados.", v if outra["id"] == aid else None)
        elif opcao == "nao_agora":
            encerrar(c, aid, "encerrado", rotulo, v)
        elif opcao == "aceitou":
            c.execute("UPDATE acompanhamentos SET estado='aceito', aceito_dia=?, dia='', hora='' WHERE id=?", (hoje, aid))
            anotar(c, aid, f"Estudo aceito em {br(hoje)}", v)
        else:
            anotar(c, aid, f"Retorno em {br(hoje, hora_visita)}: {rotulo}", v)
            # Preserva retorno futuro já combinado, se não foi trocado.
            if dia or (f["dia"] and f["dia"] <= hoje):
                marcar(c, f, dia, hora)
    return jsonify(ok=True, id=v, visita=tentativa), 201


@app.get("/api/agenda/responsaveis")
@exige(*LIDERANCA)
def responsaveis_agenda():
    """Dirigentes acompanham somente o próprio contexto, sem ler contato ou histórico alheio."""
    with closing(db()) as c:
        rows = c.execute("""
            SELECT f.id, f.endereco, f.numero, f.complemento, f.bloco, f.apto, f.estado, f.aceito_dia, u.nome AS responsavel, u.id AS responsavel_id,
              u.vinculo, destino.nome AS proximo
            FROM fichas_vivas f LEFT JOIN usuarios u ON u.id=f.responsavel_id
              LEFT JOIN transferencias t ON t.acomp_id=f.id AND t.estado='pendente'
              LEFT JOIN usuarios destino ON destino.id=t.para
            WHERE f.estado IN ('ativo','aceito') OR (? AND f.estado='encerrado')
            ORDER BY f.estado,f.endereco,f.numero,f.id
        """, (g.eu["tipo"] == "master",)).fetchall()
        metas = metadados_fichas(c, rows)
        return jsonify(itens=[{**dict(r), **metas[r["id"]], "unidade": rotulo_unidade(r)} for r in rows])


@app.post("/api/acompanhamentos/<int:aid>/estudo")
@exige()
def iniciar_estudo(aid):
    def agir(c, f, j):
        if f["tipo"] != "estudo":
            c.execute("UPDATE acompanhamentos SET tipo='estudo' WHERE id=?", (aid,))
            anotar(c, aid, "Estudo em andamento")
    return mexer(aid, agir)


@app.post("/api/acompanhamentos/<int:aid>/estudo_realizado")
@exige()
def estudo_realizado(aid):
    def agir(c, f, j):
        dia = str(j.get("dia") or hoje_pt()).strip()
        try:
            date.fromisoformat(dia)
        except ValueError:
            return "Data inválida."
        if dia > hoje_pt():
            return "O estudo ainda não aconteceu."
        if c.execute("INSERT OR IGNORE INTO estudos (acomp_id, congregacao_id, dia, registrado_por, quando) VALUES (?,?,?,?,?)", (aid, f["congregacao_id"], dia, g.eu["id"], time.time())).rowcount:
            anotar(c, aid, f"Estudo realizado em {br(dia)}")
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
            outras = c.execute("SELECT id FROM fichas_vivas WHERE local=? AND local<>'' AND estado<>'nao_visitar' AND id<>?", (f["local"], aid)).fetchall()
            for i in [aid, *(r["id"] for r in outras)]:
                encerrar(c, i, "nao_visitar", motivos[motivo])
    return mexer(aid, agir)


@app.post("/api/acompanhamentos/<int:aid>/transferir")
@exige()
def transferir(aid):
    j = corpo()
    para = j.get("para")
    obs=j.get("observacao","")
    if not isinstance(obs,str) or len(obs)>1000:
        return jsonify(erro="Observação muito longa ou inválida."),400
    obs=obs.strip()
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        f = c.execute("SELECT * FROM fichas_vivas WHERE id=? AND estado IN ('ativo','aceito')", (aid,)).fetchone()
        if not f or (f["responsavel_id"] != g.eu["id"] and not (j.get("campanha") is True and g.eu["tipo"] in LIDERANCA)):
            return jsonify(erro=NAO_ACHOU), 404
        if para is None:
            c.execute("""DELETE FROM marcos WHERE chave IN (
                SELECT 'transferencia_obs:' || ? || ':' || id FROM transferencias WHERE acomp_id=? AND estado='pendente')""",(g.cong,aid))
            if c.execute("UPDATE transferencias SET estado='cancelada' WHERE acomp_id=? AND estado='pendente'", (aid,)).rowcount:
                anotar(c, aid, "Pedido de transferência cancelado")
            return jsonify(ok=True)
        u = c.execute("SELECT nome FROM usuarios WHERE id=? AND id<>? AND tipo IN ('publicador','dirigente','admin') AND congregacao_id=? AND ativo=1 AND senha<>''", (para, f["responsavel_id"], g.cong)).fetchone()
        if not u:
            return jsonify(erro="Escolha outra conta ativa da congregação."), 400
        if c.execute("SELECT 1 FROM transferencias WHERE acomp_id=? AND estado='pendente'", (aid,)).fetchone():
            return jsonify(erro="Já existe um pedido esperando resposta."), 400
        tid=c.execute("INSERT INTO transferencias (acomp_id, de, para) VALUES (?,?,?)", (aid, f["responsavel_id"], para)).lastrowid
        guardar_observacao_transferencia(c,tid,obs)
        anotar(c, aid, f"Transferência pedida para {u['nome']}")
    return jsonify(ok=True)


@app.post("/api/transferencias/<int:tid>/<decisao>")
@exige()
def responder_transferencia(tid, decisao):
    if decisao not in ("aceitar", "recusar"):
        return jsonify(erro="Resposta inválida."), 400
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        t = c.execute("""SELECT t.* FROM transferencias t JOIN fichas_vivas f ON f.id=t.acomp_id
            WHERE t.id=? AND t.para=? AND t.estado='pendente' AND f.estado IN ('ativo','aceito') AND f.responsavel_id=t.de""",
            (tid, g.eu["id"])).fetchone()
        if not t:
            return jsonify(erro="Esse pedido não está mais disponível."), 404
        aceitou = decisao == "aceitar"
        c.execute("UPDATE transferencias SET estado=? WHERE id=?", ("aceita" if aceitou else "recusada", tid))
        if aceitou:  # a mesma ficha muda de responsável, com o compromisso junto
            c.execute("UPDATE acompanhamentos SET responsavel_id=? WHERE id=?", (g.eu["id"], t["acomp_id"]))
            c.execute("DELETE FROM acessos WHERE acomp_id=?", (t["acomp_id"],))  # o novo responsável decide quem vê
        anotar(c, t["acomp_id"], "Transferência aceita" if aceitou else "Transferência recusada")
        obs=observacao_transferencia(c,tid)
        if aceitou and obs:
            anotar(c,t["acomp_id"],"Observação da transferência: "+obs)
        elif not aceitou:
            c.execute("DELETE FROM marcos WHERE chave=?",(f"transferencia_obs:{g.cong}:{tid}",))
    return jsonify(ok=True)


@app.post("/api/acompanhamentos/<int:aid>/acesso")
@exige()
def acesso(aid):
    def agir(c, f, j):
        uid, pode = j.get("usuario"), j.get("pode")
        u = c.execute("SELECT nome FROM usuarios WHERE id=? AND id<>? AND congregacao_id=? AND ativo=1 AND senha<>''", (uid, g.eu["id"], g.cong)).fetchone()
        if not u or not isinstance(pode, bool):
            return "Escolha a pessoa."
        c.execute("INSERT OR IGNORE INTO acessos VALUES (?,?)" if pode else "DELETE FROM acessos WHERE acomp_id=? AND usuario_id=?", (aid, uid))
        anotar(c, aid, f"Acesso {'liberado para' if pode else 'retirado de'} {u['nome']}")
    return mexer(aid, agir, estados=("ativo","aceito"))


@app.post("/api/acompanhamentos/<int:aid>/reatribuir")
@exige("master")
def reatribuir(aid):
    """Master passa a ficha para outra conta ativa (ex.: antes de inativar quem responde por ela). Fica no histórico e na auditoria."""
    j=corpo()
    para=j.get("para")
    obs=j.get("observacao","")
    if not isinstance(obs,str) or len(obs)>1000:
        return jsonify(erro="Observação muito longa ou inválida."),400
    obs=obs.strip()
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        f = c.execute("SELECT * FROM fichas_vivas WHERE id=? AND estado='ativo'", (aid,)).fetchone()
        u = c.execute("SELECT id, nome FROM usuarios WHERE id=? AND ativo=1 AND senha<>'' AND (congregacao_id=? OR tipo='master')", (para, g.cong)).fetchone()
        if not f:
            return jsonify(erro=NAO_ACHOU), 404
        if not u or u["id"] == f["responsavel_id"]:
            return jsonify(erro="Escolha outra conta ativa."), 400
        c.execute("UPDATE acompanhamentos SET responsavel_id=? WHERE id=?", (u["id"], aid))
        c.execute("UPDATE transferencias SET estado='cancelada' WHERE acomp_id=? AND estado='pendente'", (aid,))
        c.execute("DELETE FROM acessos WHERE acomp_id=?", (aid,))  # o novo responsável decide quem vê
        tid=c.execute("INSERT INTO transferencias(acomp_id,de,para,estado) VALUES (?,?,?,'aceita')",(aid,f["responsavel_id"],para)).lastrowid
        guardar_observacao_transferencia(c,tid,obs)
        anotar(c, aid, f"Transferido pelo master para {u['nome']}")
        if obs:anotar(c,aid,"Observação da transferência: "+obs)
        auditar(c, "reatribuir", f"Acompanhamento de {lugar_txt(f)} passou para {u['nome']}.")
    return jsonify(ok=True)


def lugar_txt(r):
    u = rotulo_unidade(r)
    return f"{rua_limpa(r['endereco'])}, {r['numero']}" + (f" · {u}" if u else "")


def tentativa_txt(r):
    return f"{r['visita'] or '?'}ª tentativa, {br(r['data'], r['hora'])}, {titulo_limpo(r['nome'].split(chr(10))[0])}"


def vinculos(c, rows):
    """Agenda, RE/EB, transferências e bloqueio ligados às tentativas. Não mudam junto: a revisão é à parte."""
    ids = {r["acomp_id"] for r in rows} - {None}
    locais = {ident(r) for r in rows} - {""}
    fichas = [f for f in c.execute("SELECT a.*, u.nome AS resp FROM fichas_vivas a LEFT JOIN usuarios u ON u.id=a.responsavel_id") if f["id"] in ids or f["local"] in locais]
    txt = []
    for f in fichas:
        if f["estado"] == "ativo":
            txt.append(f"Acompanhamento {TIPOS_FICHA[f['tipo']]} ativo, com {f['resp'] or 'conta excluída'}" + (f", compromisso {br(f['dia'], f['hora'])}" if f["dia"] else ""))
        elif f["estado"] == "nao_visitar":
            txt.append("Pedido para não receber visitas")
        t = c.execute("SELECT u.nome FROM transferencias t JOIN usuarios u ON u.id=t.para WHERE t.acomp_id=? AND t.estado='pendente'", (f["id"],)).fetchone()
        if t:
            txt.append(f"Transferência pendente para {t['nome']}")
    return txt, fichas


def motivo_de(j):
    m = " ".join(str(j.get("motivo") or "").split())[:300]
    return m if len(m) >= 3 else None


@app.post("/api/visitas/<int:vid>/excluir")
@exige("master")
def excluir_tentativa(vid):
    """Exclusão lógica de uma tentativa: o número não é reutilizado e o reenvio da fila não a recria. previa: só diz o que será afetado."""
    j = corpo()
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        todas, chave = agrupador(c)
        r = next((x for x in todas if x["id"] == vid), None)
        if not r:
            return jsonify(erro="Essa tentativa não existe mais (talvez já tenha sido excluída). Atualize a lista."), 404
        resto = [x for x in todas if chave(x) == chave(r) and x["id"] != vid]
        info = {"alvo": f"{lugar_txt(r)} · {tentativa_txt(r)}", "n": 1, "restam": len(resto), "vinculos": vinculos(c, [r])[0]}
        if j.get("previa"):
            return jsonify(info)
        motivo = motivo_de(j)
        if not motivo:
            return jsonify(erro="Escreva o motivo da exclusão."), 400
        c.execute("UPDATE visitas SET excluido=? WHERE id=?", (time.time(), vid))
        auditar(c, "excluir_tentativa", f"{info['alvo']} (registro {vid}). Motivo: {motivo}")
    return jsonify(ok=True, restam=info["restam"])


@app.post("/api/cards/excluir")
@exige("master")
def excluir_card():
    """Todas as tentativas do endereço/unidade. n é a contagem que a pessoa viu: se o conjunto mudou, pede confirmação de novo."""
    j = corpo()
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        todas, chave = agrupador(c)
        rows = [x for x in todas if chave(x) == j.get("chave")]
        if not rows:
            return jsonify(erro="Esse card não existe mais. Atualize a lista."), 404
        avisos, fichas = vinculos(c, rows)
        aptas = sorted((f for f in fichas if f["estado"] != "nao_visitar"), key=lambda f: f["id"])
        info = {"alvo": lugar_txt(rows[-1]), "n": len(rows), "vinculos": avisos, "fichas_agenda": [
            {"id": f["id"], "responsavel": f["resp"] or "Não informado", "compromisso": br(f["dia"], f["hora"]),
             "situacao": "Estudo aceito" if f["aceito_dia"] else "Revisita" if f["estado"] == "ativo" else "Encerrada"}
            for f in aptas
        ]}
        if j.get("previa"):
            return jsonify(info)
        if j.get("n") != len(rows):
            return jsonify(erro=f"O card mudou: agora são {len(rows)} tentativa(s). Confira e confirme de novo.", **info), 409
        motivo = motivo_de(j)
        if not motivo:
            return jsonify(erro="Escreva o motivo da exclusão."), 400
        enviar = j.get("fichas_lixeira", [])
        if not isinstance(enviar, list) or any(type(fid) is not int for fid in enviar):
            return jsonify(erro="Escolha quais fichas mandar à lixeira."), 400
        if enviar and sorted(enviar) != [f["id"] for f in aptas]:
            return jsonify(erro="As fichas vinculadas mudaram. Confira e confirme novamente.", **info), 409
        agora = time.time()
        c.executemany("UPDATE visitas SET excluido=? WHERE id=?", [(agora, r["id"]) for r in rows])
        if enviar:
            for f in aptas:
                mover_ficha_lixeira(c, f)
        auditar(c, "excluir_card", f"{info['alvo']}: {len(rows)} tentativa(s) — " + "; ".join(f"{tentativa_txt(r)} (registro {r['id']})" for r in rows) + f". Motivo: {motivo}")
    return jsonify(ok=True, fichas_enviadas=len(enviar))


def resumo_card(c, k, rows):
    """Para o Master comparar antes de unir: unidade, tentativas (todas) e vínculos."""
    u = rows[-1]
    return {"chave": k, "endereco": rua_limpa(u["endereco"]), "numero": u["numero"], "unidade": rotulo_unidade(u) or "Sem unidade",
            "tentativas": [tentativa_txt(r) + f" · {RESULTADOS.get(r['resultado'] or ('conversa' if r['falou'] else 'nc'))}" for r in rows],
            "vinculos": vinculos(c, rows)[0]}


@app.get("/api/cards/parecidos")
@exige("master")
def cards_parecidos():
    """Outros cards da mesma rua e número (ou sem número na mesma rua): candidatos a duplicado."""
    with closing(db()) as c:
        todas, chave = agrupador(c)
        k = request.args.get("chave", "")
        rows = [x for x in todas if chave(x) == k]
        if not rows:
            return jsonify(erro="Esse card não existe mais. Atualize a lista."), 404
        u, sn = rows[-1], not ident(rows[-1])
        grupos = {}
        for r in todas:
            if chave(r) != k and plano(r["endereco"]) == plano(u["endereco"]) and (not ident(r) if sn else bool(ident(r)) and r["numero"].lstrip("0") == u["numero"].lstrip("0")):
                grupos[chave(r)] = None
        outros = [resumo_card(c, x, [r for r in todas if chave(r) == x]) for x in grupos]
        return jsonify(este=resumo_card(c, k, rows), outros=outros)


@app.put("/api/cards/endereco")
@exige()
def corrigir_endereco_card():
    """Corrige o endereço de todo o card; só o Master pode corrigir seu território."""
    j = corpo()
    k = j.get("chave")
    if not isinstance(k, str) or not k:
        return jsonify(erro="Card inválido."), 400
    corrigir_terr = "territorio" in j
    if corrigir_terr and g.eu["tipo"] not in ("master","dirigente","publicador"):
        return jsonify(erro="Sua conta não pode corrigir o território."), 403
    terr = j.get("territorio")
    if corrigir_terr and (not isinstance(terr, str) or not re.fullmatch(r"[1-9]|[12]\d|30", terr, re.ASCII)):
        return jsonify(erro="Escolha o território (1 a 30)."), 400
    if corrigir_terr and os.path.isfile(os.path.join(pasta_mapas(g.cong),f"{terr}.inativo")):
        return jsonify(erro="Este território está inativo."),400
    campos = ("endereco", "numero", "complemento", "bloco", "apto")
    bruto = {x: " ".join(str(j.get(x) or "").split()) for x in campos}
    if not bruto["endereco"] or len(bruto["endereco"]) > 160:
        return jsonify(erro="Confira a rua."), 400
    novo = {**bruto, "endereco": rua_limpa(bruto["endereco"]), "numero": numero_normalizado(bruto["numero"])}
    if not novo["numero"] or any(len(novo[x]) > lim for x, lim in (("complemento", 60), ("bloco", 30), ("apto", 30))):
        return jsonify(erro="Confira o número e o complemento."), 400
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        todas, chave = agrupador(c)
        rows = [r for r in todas if chave(r) == k]
        if not rows:
            return jsonify(erro="Esse card mudou. Atualize a lista."), 404
        if g.eu["tipo"] != "master":
            meus_pubs = {r["id"] for r in c.execute("SELECT id FROM publicadores WHERE usuario_id=?", (g.eu["id"],))}
            ref_pre = next((r for r in rows if r["id"] == j.get("referencia")),None)
            so_territorio = corrigir_terr and ref_pre and all(novo[x] == (rua_limpa(ref_pre[x]) if x=="endereco" else ref_pre[x]) for x in campos)
            if not (g.eu["tipo"]=="dirigente" and so_territorio) and any(r["usuario_id"] != g.eu["id"] and r["publicador_id"] not in meus_pubs for r in rows):
                return jsonify(erro="Peça ao Master para corrigir o endereço de um card com tentativas de outra pessoa."), 403
        # Não sobrescreve o endereço do card se ele mudou desde que o modal abriu.
        ref = next((r for r in rows if r["id"] == j.get("referencia")), None)
        anterior = j.get("anterior")
        if ref is None or not isinstance(anterior, dict) or any(
            (rua_limpa(ref[x]) if x == "endereco" else ref[x]) != anterior.get(x) for x in campos
        ):
            return jsonify(erro="Esse endereço mudou. Atualize a lista antes de editar."), 409
        if corrigir_terr and ref["territorio"] != anterior.get("territorio"):
            return jsonify(erro="O território mudou. Atualize a lista antes de editar."), 409
        ids = {r["id"] for r in rows}

        def aplicar_territorio():
            # Preserva identidade, ordem, resultado, autoria e ficha. As listas já
            # distribuídas também usam o território corrigido nas novas tentativas.
            if not corrigir_terr:
                return
            mudadas = [r for r in rows if r["territorio"] != terr]
            for r in mudadas:
                c.execute("UPDATE visitas SET territorio=? WHERE id=? AND congregacao_id=?", (terr, r["id"], g.cong))
                c.execute("INSERT INTO correcoes(visita_id,quando,autor,texto) VALUES (?,?,?,?)",
                          (r["id"], time.time(), g.eu["nome"], f"Território: {r['territorio'] or '—'} → {terr}"))
            # Inclui listas e retornos em revisão, sem retirar, reatribuir ou
            # alterar o resultado de nenhuma casa.
            marcas = ",".join("?" for _ in ids)
            c.execute(f"""UPDATE nc_casas SET territorio=? WHERE origem IN ({marcas})
                          AND lista IN (SELECT id FROM nc_listas WHERE cong=?) AND territorio<>?""",
                      (int(terr), *ids, g.cong, int(terr)))
            gravar_confirmacao_territorio(c,g.cong,novo["endereco"],novo["numero"],terr)
            if mudadas:
                auditar(c, "corrigir_territorio_card", f"{len(mudadas)} tentativa(s): {lugar_txt(ref)} → Território {terr}")

        # Uma mudança só de território não desfaz uma união, nem reescreve
        # endereços históricos que tenham grafias distintas dentro deste card.
        if corrigir_terr and all(novo[x] == (rua_limpa(ref[x]) if x == "endereco" else ref[x]) for x in campos):
            aplicar_territorio()
            return jsonify(ok=True, tentativas=len(rows))
        tocadas = [r for r in rows if any(r[x] != novo[x] for x in campos)]
        if not tocadas:
            aplicar_territorio()
            return jsonify(ok=True)
        locais_antigos = {ident(r) for r in rows} - {""}
        local = ident(novo)
        destino = local or f"v{rows[0]['id']}"
        outros = [r for r in todas if r["id"] not in ids]
        if any(chave(r) == destino or (local and ident(r) == local) for r in outros):
            return jsonify(erro="Já existe um card nesse endereço. Confira antes de unir os endereços."), 409
        ap = dict(c.execute("SELECT de, para FROM unioes WHERE congregacao_id=?", (g.cong,)).fetchall())
        if destino in ap and resolver(ap, destino) != k:
            return jsonify(erro="Esse endereço já foi unido a outro card. Confira a união existente."), 409
        fichas = vinculos(c, rows)[1]
        if g.eu["tipo"] != "master" and any(f["responsavel_id"] != g.eu["id"] or f["estado"] == "nao_visitar" for f in fichas):
            return jsonify(erro="Peça ao Master para corrigir o endereço desse acompanhamento."), 403
        ficha_ids = {f["id"] for f in fichas}
        if any(r["acomp_id"] in ficha_ids or (ident(r) in locais_antigos and any(f["local"] == ident(r) for f in fichas)) for r in outros):
            return jsonify(erro="Há acompanhamento compartilhado com outro card. Confira os endereços antes de corrigir."), 409
        if local and (sum(f["estado"] == "ativo" for f in fichas) > 1 or any(
            f["id"] not in ficha_ids for f in c.execute("SELECT id FROM fichas_vivas WHERE local=?", (local,))
        )):
            return jsonify(erro="Já há um acompanhamento nesse endereço. Nada foi alterado."), 409
        if locais_antigos != ({local} if local else set()):
            alvos = locais_antigos | ({local} if local else set())
            if alvos:
                marcas = ",".join("?" for _ in alvos)
                em_lista = c.execute(f"""SELECT 1 FROM nc_casas a JOIN nc_listas l ON l.id=a.lista
                    LEFT JOIN nc_retornos r ON r.casa=a.id
                    WHERE l.cong=? AND a.retirada IS NULL AND a.local IN ({marcas})
                    AND ((l.fechada IS NULL AND l.expira>?) OR r.estado='revisar') LIMIT 1""",
                    (g.cong, *alvos, time.time())).fetchone()
                if em_lista:
                    return jsonify(erro="Esse endereço está numa lista Não em Casa ativa ou aguardando revisão. Resolva a lista antes de corrigir."), 409
        if destino in ap:
            c.execute("DELETE FROM unioes WHERE congregacao_id=? AND de=?", (g.cong, destino))
        sets = ", ".join(x + "=?" for x in campos)
        for r in rows:
            c.execute(f"UPDATE visitas SET {sets}, card=? WHERE id=? AND congregacao_id=?",
                      (*novo.values(), destino, r["id"], g.cong))
            if r in tocadas:
                texto = f"Endereço do card corrigido: {lugar_txt(r)} → {lugar_txt(novo)}"
                c.execute("INSERT INTO correcoes(visita_id, quando, autor, texto) VALUES (?,?,?,?)",
                          (r["id"], time.time(), g.eu["nome"], texto))
        for f in fichas:
            c.execute(f"UPDATE acompanhamentos SET {sets}, local=? WHERE id=? AND congregacao_id=?",
                      (*novo.values(), local, f["id"], g.cong))
            anotar(c, f["id"], "Endereço do card corrigido. Compromisso e responsável preservados.")
        aplicar_territorio()
        auditar(c, "corrigir_endereco_card", f"{len(rows)} tentativa(s): {lugar_txt(rows[-1])} → {lugar_txt(novo)}")
    return jsonify(ok=True, tentativas=len(rows))


@app.post("/api/cards/unir")
@exige("master")
def unir_cards():
    """O card "de" passa a ser o card "para": datas, autores, números, histórico, agenda e bloqueio ficam como estão.
    Com acompanhamento ativo nos dois, o Master resolve antes (nada é encerrado ou transferido sozinho)."""
    j = corpo()
    de, para = j.get("de"), j.get("para")
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        todas, chave = agrupador(c)
        r_de, r_para = ([x for x in todas if chave(x) == k] for k in (de, para))
        if not r_de or not r_para or de == para:
            return jsonify(erro="Algum dos cards mudou. Atualize a lista."), 404
        ativos = [f for f in vinculos(c, r_de)[1] + vinculos(c, r_para)[1] if f["estado"] == "ativo"]
        if len({f["id"] for f in ativos}) > 1:
            return jsonify(erro="Os dois cards têm acompanhamento ativo. Resolva com os responsáveis (encerrar ou transferir) antes de unir."), 409
        c.execute("INSERT OR REPLACE INTO unioes (congregacao_id, de, para) VALUES (?,?,?)", (g.cong, de, para))
        auditar(c, "unir_cards", f"{lugar_txt(r_de[-1])} ({len(r_de)} tentativa(s)) unido a {lugar_txt(r_para[-1])} ({len(r_para)} tentativa(s)).")
    return jsonify(ok=True)


# ---------- lixeira da agenda ----------
RETENCAO_SUGERIDA = 90  # dias: só uma sugestão mostrada ao Master; nada é apagado sozinho (exclusão automática exigiria aprovação)


def mover_ficha_lixeira(c, f):
    aid = f["id"]
    c.execute("UPDATE acompanhamentos SET lixeira=?, lixeira_por=?, lixeira_por_nome=? WHERE id=?", (time.time(), g.eu["id"], g.eu["nome"], aid))
    c.execute("UPDATE transferencias SET estado='cancelada' WHERE acomp_id=? AND estado='pendente'", (aid,))
    anotar(c, aid, "Ficha enviada para a lixeira")
    auditar(c, "lixeira_enviar", f"Ficha {aid} ({f['tipo']}, {f['estado']}) enviada para a lixeira.")


@app.post("/api/acompanhamentos/<int:aid>/lixeira")
@exige()
def mandar_para_lixeira(aid):
    """Responsável ou Master na congregação selecionada; visitas e histórico são preservados."""
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        f = (c.execute("SELECT * FROM fichas_vivas WHERE id=?", (aid,)).fetchone()
             if g.eu["tipo"] == "master" else ficha_visivel(c, aid, agir=True))
        if not f:
            return jsonify(erro=NAO_ACHOU), 404
        if f["estado"] == "nao_visitar":
            return jsonify(erro="O pedido para não receber visitas deve ser preservado."), 409
        mover_ficha_lixeira(c, f)
    return jsonify(ok=True)


@app.get("/api/lixeira")
@exige("master")
def ver_lixeira():
    """Só o Master global. Filtros: congregacao, de/ate (AAAA-MM-DD, dia em que foi para a lixeira) e autor (conta que excluiu)."""
    a = request.args
    cid = g.cong if a.get("escopo") == "atual" else a.get("congregacao", type=int)
    try:
        ini = time.mktime(time.strptime(a["de"], "%Y-%m-%d")) if a.get("de") else None
        fim = time.mktime(time.strptime(a["ate"], "%Y-%m-%d")) + 86400 if a.get("ate") else None
    except ValueError:
        return jsonify(erro="Data inválida."), 400
    with closing(db()) as c:
        rows = c.execute(
            """SELECT f.*, k.nome AS cong_nome FROM acompanhamentos f LEFT JOIN congregacoes k ON k.id=f.congregacao_id
               WHERE f.lixeira IS NOT NULL AND (? IS NULL OR f.congregacao_id=?) AND (? IS NULL OR f.lixeira>=?) AND (? IS NULL OR f.lixeira<?) AND (? IS NULL OR f.lixeira_por=?)
               ORDER BY f.lixeira DESC""",
            (cid, cid, ini, ini, fim, fim, a.get("autor", type=int), a.get("autor", type=int))).fetchall()
        autores = [dict(r) for r in c.execute("SELECT DISTINCT lixeira_por AS id, lixeira_por_nome AS nome FROM acompanhamentos WHERE lixeira IS NOT NULL AND (? IS NULL OR congregacao_id=?) ORDER BY lixeira_por_nome", (cid,cid))]
    return jsonify(retencao_sugerida_dias=RETENCAO_SUGERIDA, autores=autores, itens=[
        {**resumo_ficha(f), "congregacao": f["cong_nome"], "congregacao_id": f["congregacao_id"], "lixeira": f["lixeira"], "por": f["lixeira_por_nome"], "por_id": f["lixeira_por"]} for f in rows])


@app.post("/api/lixeira/<int:aid>/restaurar")
@exige("master")
def restaurar_ficha(aid):
    """Volta para a agenda de quem era. Se já existe ficha ativa no mesmo endereço, avisa em vez de sobrescrever."""
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        f = c.execute("SELECT * FROM acompanhamentos WHERE id=? AND lixeira IS NOT NULL", (aid,)).fetchone()
        if not f:
            return jsonify(erro="Ficha não encontrada na lixeira."), 404
        if f["estado"] == "ativo" and f["local"] and c.execute(
                "SELECT 1 FROM acompanhamentos WHERE congregacao_id=? AND local=? AND estado='nao_visitar' AND lixeira IS NULL", (f["congregacao_id"], f["local"])).fetchone():
            return jsonify(erro="O morador pediu para não receber visitas. A ficha continua na lixeira."), 409
        if f["estado"] == "ativo" and f["local"] and c.execute(
                "SELECT 1 FROM acompanhamentos WHERE congregacao_id=? AND local=? AND estado='ativo' AND lixeira IS NULL AND id<>?", (f["congregacao_id"], f["local"], aid)).fetchone():
            return jsonify(erro="Já existe uma ficha ativa nesse endereço. Resolva ela antes de restaurar esta (nada foi alterado)."), 409
        c.execute("UPDATE acompanhamentos SET lixeira=NULL, lixeira_por=NULL, lixeira_por_nome='' WHERE id=?", (aid,))
        c.execute("INSERT INTO historico (acomp_id, quando, autor, texto) VALUES (?,?,?,?)", (aid, time.time(), g.eu["nome"], "Ficha restaurada da lixeira"))
        auditar(c, "lixeira_restaurar", f"Ficha {aid} ({f['tipo']}, {f['estado']}) restaurada da lixeira.", cong=f["congregacao_id"])
    return jsonify(ok=True)


@app.post("/api/lixeira/<int:aid>/excluir")
@exige("master")
def excluir_ficha_de_vez(aid):
    """Exclusão definitiva: some a ficha, o histórico dela, transferências e acessos. As tentativas de visita ficam (só perdem o vínculo com a ficha).
    A auditoria guarda só o número, o tipo e quem fez: nada de endereço, nome, telefone ou texto da ficha."""
    if corpo().get("confirmar") is not True:
        return jsonify(erro="Confirme a exclusão definitiva."), 400
    with closing(db()) as c, c:
        c.execute("BEGIN IMMEDIATE")
        f = c.execute("SELECT * FROM acompanhamentos WHERE id=? AND lixeira IS NOT NULL", (aid,)).fetchone()
        if not f:
            return jsonify(erro="Ficha não encontrada na lixeira."), 404
        c.execute("""DELETE FROM marcos WHERE chave IN (
            SELECT 'transferencia_obs:' || ? || ':' || id FROM transferencias WHERE acomp_id=?)""",(f["congregacao_id"],aid))
        for sql in ("DELETE FROM historico WHERE acomp_id=?", "DELETE FROM transferencias WHERE acomp_id=?", "DELETE FROM acessos WHERE acomp_id=?",
                    "UPDATE visitas SET acomp_id=NULL WHERE acomp_id=?", "DELETE FROM acompanhamentos WHERE id=?"):
            c.execute(sql, (aid,))
        auditar(c, "lixeira_excluir", f"Ficha {aid} ({f['tipo']}, {f['estado']}) excluída definitivamente.", cong=f["congregacao_id"])
    return jsonify(ok=True)


ENVIOS = {}  # ip -> horários dos últimos envios


def muitos_envios(ip, max_por_min=30):
    """shortcut: memória do processo (zera ao reiniciar; atrás de proxy todos têm o mesmo IP), serve para 1 worker; usar Redis/nginx limit_req se crescer."""
    agora = time.time()
    ENVIOS[ip] = recentes = [t for t in ENVIOS.get(ip, []) if agora - t < 60]
    recentes.append(agora)
    return len(recentes) > max_por_min


def resolver_publicador_papel(c, valor):
    m = re.fullmatch(r"(id|pub):([0-9]{1,15})", valor or "") if isinstance(valor, str) else None
    if not m:
        return None
    tipo, n = m.groups()
    if tipo == "id":
        p = c.execute("SELECT id,nome FROM usuarios WHERE id=? AND ativo=1 AND (congregacao_id=? OR tipo='master')",
                      (int(n), g.cong)).fetchone()
        return (p["nome"], p["id"], None) if p else None
    p = c.execute("SELECT id,nome,usuario_id FROM publicadores WHERE id=? AND congregacao_id=?",
                  (int(n), g.cong)).fetchone()
    return (p["nome"], p["usuario_id"], p["id"]) if p else None


@app.post("/api/visitas")
@exige()
def criar():
    if muitos_envios(request.remote_addr):
        return jsonify(erro="Muitos envios seguidos. Aguarde um minuto."), 429
    j = corpo()
    if j.get("usuario") not in (None, g.eu["id"]):  # visita guardada por outra conta neste aparelho: não troca de dono
        return jsonify(erro="Essa visita é de outra conta. Entre com ela para enviar."), 409
    if j.get("cong") not in (None, g.cong):  # idem para a congregação: guardada com outra selecionada, não vai para esta
        return jsonify(erro="Essa visita foi guardada em outra congregação. Selecione-a para enviar."), 409
    res = j.get("resultado")
    if res is not None:
        if res not in RESULTADOS:
            return jsonify(erro="Escolha o resultado da visita."), 400
        j["falou"] = res != "nc"
    em_nome = str(j.get("em_nome") or "")  # "id:N" (tem conta) ou "pub:N" (sem acesso): ficha de papel
    if em_nome and g.eu["tipo"] not in LIDERANCA:
        return jsonify(erro="Sua conta não pode registrar em nome de outra pessoa."), 403
    if j.get("territorio_auto") is True and rascunho_mapa_dinamico(g.cong) is not None:
        if j.get("territorio_manual") is not True:
            rua,numero=j.get("endereco"),j.get("numero")
            if isinstance(rua,str) and isinstance(numero,str) and len(rua)<=160 and len(numero)<=60:
                r=sugestao_territorio_endereco(g.cong,rua,numero)
                j["territorio"]=str(r["territorio"] or "")
            else:
                j["territorio"]=""
        if j.get("territorio")=="":
            j.pop("territorio",None)  # validação legada aceita ausência; permanece pendente
    v, erro = validar(j, g.eu["nome"], sem_hora=bool(em_nome), numero_livre=j.get("numero_livre") is True)
    if erro:
        return jsonify(erro=erro), 400
    try:
        ler_compromisso(j, "proximo_dia", "proximo_hora")
        ler_contato(j)
    except ValueError as e:
        return jsonify(erro="Marque que a pessoa concordou em guardar o contato." if str(e) == "consentimento" else "Confira o próximo retorno e o contato."), 400
    cod = str(j.get("chave") or "")[:64] or None
    v["resultado"] = res or ("conversa" if v["falou"] else "nc")  # envio antigo não traz o resultado
    with closing(db()) as c, c:  # visita e acompanhamento gravam juntos: reenviar não repete o histórico
        c.execute("BEGIN IMMEDIATE")  # dois envios ao mesmo tempo esperam um pelo outro: o segundo já vê o primeiro
        ja = cod and c.execute("SELECT id, visita FROM visitas WHERE chave=? AND congregacao_id=?", (cod, g.cong)).fetchone()
        if ja:  # o mesmo envio chegou duas vezes (ou foi excluído pelo Master depois): não grava de novo
            return jsonify(ok=True, id=ja["id"], visita=ja["visita"]), 200
        autor_conta, publicador = g.eu["id"], None
        if em_nome:
            escolhido = resolver_publicador_papel(c, em_nome)
            if not escolhido:
                return jsonify(erro="Escolha quem fez a visita."), 400
            v["nome"], autor_conta, publicador = escolhido
        responsavel = autor_conta or g.eu["id"]  # quem fez, se usa o app; senão quem está lançando
        if em_nome and j.get("responsavel") is not None:
            if not c.execute("SELECT 1 FROM usuarios WHERE id=? AND ativo=1 AND senha<>'' AND (congregacao_id=? OR tipo='master')", (j["responsavel"], g.cong)).fetchone():
                return jsonify(erro="Escolha quem responde pelo próximo contato."), 400
            responsavel = j["responsavel"]
        if responsavel != g.eu["id"] and not c.execute("SELECT 1 FROM usuarios WHERE id=? AND ativo=1 AND (congregacao_id=? OR tipo='master')", (responsavel, g.cong)).fetchone():
            responsavel = g.eu["id"]  # conta inativa não recebe acompanhamento novo

        # em qual card a tentativa entra: "Nova tentativa" (continua), ficha da agenda, card confirmado ou o próprio endereço
        todas, chave = agrupador(c)
        nova = {**v, "id": 0, "grupo": None, "card": None}
        casa = lambda r: (plano(r["endereco"]), r["numero"].lstrip("0"), partes(r))
        alvo = type(j.get("continua")) is int and not em_nome and next((r for r in todas if r["id"] == j["continua"]), None)
        anterior_chave = j.get("continua_chave")
        if not alvo and not em_nome and isinstance(anterior_chave, str) and 1 <= len(anterior_chave) <= 64:
            anterior = c.execute("SELECT id FROM vivas WHERE chave=? AND usuario_id=? AND resultado='nc'", (anterior_chave, g.eu["id"])).fetchone()
            if not anterior:
                return jsonify(erro="A primeira tentativa ainda não foi enviada. Confira a fila."), 409
            alvo = next((r for r in todas if r["id"] == anterior["id"]), None)
            if alvo and casa(alvo) != casa(nova):
                return jsonify(erro="Confira o endereço desta nova tentativa."), 400
        do_card = bool(alvo)
        if not alvo and not em_nome and type(j.get("acomp")) is int:  # veio da agenda: casa sem número continua no card da ficha
            daficha = {x[0] for x in c.execute("SELECT v.id FROM vivas v JOIN fichas_vivas a ON a.id=v.acomp_id WHERE a.id=? AND a.responsavel_id=?", (j["acomp"], g.eu["id"]))}
            alvo = next((r for r in reversed(todas) if r["id"] in daficha), None)
        meu = None
        if alvo and casa(alvo) == casa(nova):  # endereço mudado depois de tocar em "Nova tentativa": vira registro comum
            v["grupo"] = nova["grupo"] = alvo["grupo"] or alvo["id"]
            meu = chave(alvo)
        elif isinstance(j.get("card"), str) and j["card"]:  # a pessoa confirmou: "é este endereço"
            doc = [r for r in todas if chave(r) == j["card"]]
            if not doc:
                return jsonify(erro="Esse endereço mudou desde que você confirmou. Confira de novo."), 409
            if plano(doc[-1]["endereco"]) != plano(v["endereco"]) or bool(ident(doc[-1])) != bool(ident(v)):
                return jsonify(erro="O card escolhido é de outro endereço."), 400
            meu, do_card = j["card"], not em_nome
        if meu and chave(nova) != meu:
            v["card"] = meu  # vínculo explícito só desta tentativa: a grafia não vira equivalência para as próximas
        meu = meu or chave(nova)
        grupo = [r for r in todas if chave(r) == meu]
        if not grupo and j.get("distinta") is not True:  # na dúvida não junta sozinho nem impede: pergunta
            p = parecidos(todas, chave, nova)
            if p:
                return jsonify(erro="Confira se é o mesmo endereço.", parecidos=p, **({"dica": "“ao” parece erro de digitação de “ap”."} if "ao" in partes(nova)[2].split() else {})), 409

        local = ident(v)
        ids = {r["acomp_id"] for r in grupo} - {None}
        fichas = [f for f in c.execute("SELECT * FROM fichas_vivas WHERE estado<>'encerrado'") if f["id"] in ids or (local and f["local"] == local)]
        if not em_nome and v["resultado"] != "nao_visitar":  # ficha de papel já aconteceu; "não visitar" sempre é aceito
            if any(f["estado"] == "nao_visitar" for f in fichas):
                return jsonify(erro="O morador pediu para não receber visitas."), 403
            if any(f["responsavel_id"] != g.eu["id"] for f in fichas if f["estado"] == "ativo"):
                return jsonify(erro="Esse endereço já tem acompanhamento: o retorno fica com quem acompanha."), 403
        if j.get("tentar_nc_pessoal") is True:
            # Revalida sob o mesmo BEGIN IMMEDIATE da gravação: lista gerada,
            # tentativa mais recente ou mudança do endereço não passam pela tela antiga.
            meus_pubs={r["id"] for r in c.execute("SELECT id FROM publicadores WHERE usuario_id=?", (g.eu["id"],))}
            marcos,ativas=nc_marcos_pessoais(c)
            sit=situacao(fichas,grupo,meus_pubs)
            if (em_nome or not alvo or type(j.get("continua")) is not int or alvo["id"]!=j["continua"]
                or casa(alvo)!=casa(nova) or alvo["territorio"]!=v["territorio"]
                or (v["data"],v["hora"])<(alvo["data"],alvo["hora"])
                or not pode_tentar_nc_pessoal(grupo,alvo["id"],meus_pubs,marcos,ativas,sit)):
                return jsonify(erro="Este endereço mudou ou já foi encaminhado. Atualize Meus Registros.",recarregar=True),409
        if grupo and do_card:
            meus_pubs = {r["id"] for r in c.execute("SELECT id FROM publicadores WHERE usuario_id=?", (g.eu["id"],))}
            e_meu = any(r["usuario_id"] == g.eu["id"] or r["publicador_id"] in meus_pubs for r in grupo)
            if not e_meu and grupo[-1]["falou"] and v["resultado"] != "nao_visitar":
                return jsonify(erro="Esse local já não está como NC. Atualize a lista."), 403
        acomp, aviso = acompanhar(c, j, v, autor_conta, responsavel, fichas)
        v.update(
            aparelho="" if em_nome else str(j.get("aparelho") or "")[:64],  # ficha de papel não vira "minha" pelo aparelho
            chave=cod, usuario_id=None if publicador else autor_conta, publicador_id=publicador, digitado_por=g.eu["id"], acomp_id=acomp, congregacao_id=g.cong,
        )
        # sequência do card: maior número já dado + 1, contando os excluídos (número nunca se repete) e sem renumerar as antigas
        v["visita"] = 1 + max((r["visita"] or 0 for r in c.execute(f"SELECT {COLUNAS} FROM visitas WHERE congregacao_id=?", (g.cong,)) if chave(r) == meu), default=0)
        novo = c.execute(f"INSERT INTO visitas ({', '.join(v)}) VALUES ({','.join('?' * len(v))})", tuple(v.values())).lastrowid
        if j.get("tentar_nc_pessoal") is True:
            c.execute("INSERT INTO marcos(chave,valor) VALUES (?,?)",(f"nc_pessoal:{novo}","1"))
    return jsonify(ok=True, id=novo, visita=v["visita"], **({"aviso": aviso} if aviso else {})), 201


DASH_MAX_DIAS = 400
DASH_VINCULOS = {"voluntarios": "Publicador local", "convidados": "Convidado", "sem_vinculo": "Sem vínculo informado"}
DASH_CARDS = frozenset((*DASH_VINCULOS, "participantes", "enderecos", "contatadas", "tentativas",
                        "visitas", "revisitas", "nc", "nao_visitar", "interesses", "aceitos", "sem_contato",
                        "conversa", "re", "eb", "sem_interesse"))
DASH_DETALHE_PAGINA = 25
DASH_ORDENS = ("tentativas", "conversas", "revisitas", "interesses", "estudos", "aceitos")


@app.get("/api/dashboard")
@exige("master")
def dashboard():
    """Só o Master global. O resumo é agregado; detalhes mínimos são carregados sob demanda."""
    a, hoje = request.args, hoje_pt()
    detalhe = a.get("detalhe")
    offset_txt = a.get("offset", "0")
    if detalhe is not None and (detalhe not in DASH_CARDS or not re.fullmatch(r"[0-9]{1,9}", offset_txt)):
        return jsonify(erro="Indicador ou página inválida."), 400
    de, ate = a.get("de") or hoje, a.get("ate") or hoje
    terr = a.get("territorio", "")
    ordem = a.get("ordem") or "tentativas"
    try:
        date.fromisoformat(de), date.fromisoformat(ate)
    except ValueError:
        return jsonify(erro="Data inválida."), 400
    if de > ate or (date.fromisoformat(ate) - date.fromisoformat(de)).days > DASH_MAX_DIAS or (terr and not re.fullmatch(r"[1-9]|[12]\d|30", terr, re.ASCII)) or ordem not in DASH_ORDENS:
        return jsonify(erro="Confira o período, o território e a ordem."), 400
    escolha = a.get("cong", "")
    with closing(db()) as c:
        if a.get("escopo") == "atual":
            if escolha and escolha != str(g.cong):
                return jsonify(erro="A congregação selecionada mudou. Reabra o Dashboard."), 409
            cong = g.cong
        elif escolha == "todas":
            cong = None
        else:
            cong = int(escolha) if escolha.isdigit() else g.cong
            if not c.execute("SELECT 1 FROM congregacoes WHERE id=?", (cong,)).fetchone():
                return jsonify(erro="Congregação inválida."), 400
        onde, args = "v.excluido IS NULL", []
        if cong is not None:
            onde += " AND v.congregacao_id=?"
            args.append(cong)
        rows = c.execute(
            f"""SELECT v.id, v.data, v.hora, v.endereco, v.numero, v.complemento, v.bloco, v.apto, v.territorio, v.resultado, v.falou, v.card, v.grupo,
                       v.usuario_id, v.publicador_id, v.acomp_id, v.congregacao_id, v.nome, v.retorno_campanha, v.retorno_opcao,
                       a.lixeira AS lixeira, a.aceito_dia,
                       CASE WHEN ? IN ('aceitos', 'interesses', 're', 'eb') THEN a.contato ELSE '' END AS morador,
                       CASE WHEN ?='nao_visitar' AND v.resultado='nao_visitar' THEN v.obs ELSE '' END AS motivo
                FROM visitas v LEFT JOIN acompanhamentos a ON a.id=v.acomp_id WHERE {onde} ORDER BY v.data, v.hora, v.id""",
            [detalhe, detalhe, *args],
        ).fetchall()
        unioes_dash = {}
        for u in c.execute("SELECT congregacao_id,de,para FROM unioes" + (" WHERE congregacao_id=?" if cong is not None else ""), ([] if cong is None else [cong])):
            unioes_dash.setdefault(u["congregacao_id"], {})[u["de"]] = u["para"]
        tipos = {r[0]: r[1] for r in c.execute("SELECT id, tipo FROM usuarios")}
        vincs = dict(c.execute("SELECT id,vinculo FROM usuarios"))
        papel_conta = dict(c.execute("SELECT id,usuario_id FROM publicadores WHERE usuario_id IS NOT NULL"))
        nomes_cong = {r[0]: r[1] for r in c.execute("SELECT id, nome FROM congregacoes")}
        estudos = c.execute(
            "SELECT e.acomp_id, e.dia, e.congregacao_id FROM estudos e JOIN acompanhamentos a ON a.id=e.acomp_id WHERE a.lixeira IS NULL AND e.dia BETWEEN ? AND ?"
            + (" AND e.congregacao_id=?" if cong is not None else ""),
            (de, ate, *([cong] if cong is not None else [])),
        ).fetchall()

    dentro = lambda d: de <= d <= ate
    no_terr = lambda r: not terr or (r["territorio"] or "").lstrip("0") == terr
    cong_de = lambda r: r["congregacao_id"]
    por_cong = {}
    for r in rows:
        por_cong.setdefault(cong_de(r), []).append(r)
    identificar = ident_por_leitura()
    chaves = {cid: chave_dos_cards(rs, unioes_dash.get(cid, {}), identificar) for cid, rs in por_cong.items()}
    endereco = lambda r: (cong_de(r), chaves[cong_de(r)](r))
    def pessoa(r):  # (quem fez, papel) — quem digitou não conta
        uid = r["usuario_id"] or papel_conta.get(r["publicador_id"])
        if uid:
            return ("u", uid), ("publicador" if tipos.get(uid) == "publicador" else "dirigente")
        if r["publicador_id"]:
            return (cong_de(r), "p", r["publicador_id"]), "publicador"
        return (cong_de(r), "n", r["nome"]), "publicador"  # registro antigo sem conta: pelo nome, só para não contar a mesma pessoa duas vezes
    bruto = lambda r: r["resultado"] or ("conversa" if r["falou"] else "nc")
    # Retornos de versões antigas eram armazenados como conversa, mesmo quando
    # o estudo foi aceito. Identifica somente a tentativa que representa o aceite.
    legados = {}
    for r in rows:
        if (r["acomp_id"] and r["lixeira"] is None and r["retorno_campanha"]
                and not r["retorno_opcao"] and bruto(r) == "conversa" and r["data"] == r["aceito_dia"]):
            legados[(cong_de(r), r["acomp_id"])] = r
    explicitos = {(cong_de(r), r["acomp_id"]) for r in rows if r["acomp_id"] and
                   (r["retorno_opcao"] == "aceitou" or bruto(r) == "eb")}
    aceites_legados = {r["id"] for k, r in legados.items() if k not in explicitos}
    def res_de(r):
        if r["retorno_opcao"] == "aceitou" or r["id"] in aceites_legados:
            return "eb"
        if r["retorno_opcao"] in ("combinar", "remarcar") and bruto(r) == "conversa":
            return "re"
        resultado = bruto(r)
        return resultado if resultado in RESULTADOS else ("conversa" if r["falou"] else "nc")

    # Cada acompanhamento conta uma vez por indicador, na data da primeira marcação.
    # Uma Revisita seguida de Estudo soma nos dois; Estudo direto não soma em interessados.
    primeiros = {"re": {}, "eb": {}}
    for r in rows:
        # Marcos históricos permanecem na primeira RE/EB explícita ou aceite
        # legado. Remarcar uma visita não cria um novo interessado.
        resultado = "eb" if res_de(r) == "eb" else bruto(r)
        if resultado in primeiros and r["lixeira"] is None:
            chave = (cong_de(r), r["acomp_id"]) if r["acomp_id"] else (cong_de(r), "visita", r["id"])
            primeiros[resultado].setdefault(chave, r)
    interesses = [r for r in primeiros["re"].values() if dentro(r["data"]) and no_terr(r)]
    aceitos = [r for r in primeiros["eb"].values() if dentro(r["data"]) and no_terr(r)]

    terr_do_acomp = {}  # território da ficha: o da primeira visita dela
    for r in rows:
        if r["acomp_id"]:
            terr_do_acomp.setdefault(r["acomp_id"], r["territorio"] or "")
    do_territorio = lambda e: not terr or terr_do_acomp.get(e["acomp_id"], "").lstrip("0") == terr
    estudos = [e for e in estudos if do_territorio(e)]
    primeira_visita = {}
    for r in rows:
        if r["acomp_id"] and not r["retorno_campanha"]:
            primeira_visita.setdefault(r["acomp_id"], r["id"])
    def e_revisita(r):
        return bool(r["retorno_campanha"] or (r["acomp_id"] and primeira_visita.get(r["acomp_id"]) != r["id"]))
    def vinculo_de(r):
        uid = r["usuario_id"] or papel_conta.get(r["publicador_id"])
        return {"sarandi": "voluntarios", "publicador": "voluntarios", "fora": "convidados"}.get(vincs.get(uid), "sem_vinculo")

    periodo = [r for r in rows if dentro(r["data"]) and no_terr(r)]
    if detalhe is not None:
        # Nomes e motivos só nos indicadores correspondentes, exclusivos do Master; nunca retorna telefone.
        def credito(r):
            return " / ".join(titulo_limpo(n) for n in r["nome"].splitlines() if n.strip()) or "Publicador não informado"

        def contexto(r, territorio):
            return {"congregacao": nomes_cong.get(cong_de(r), ""), "territorio": territorio}

        def visita_detalhe(r):
            resultado = res_de(r)
            rotulo = {"conversa": "Atendeu", "eb": "Estudo", "re": "Revisita", "nc": "Não em casa",
                      "nao_visitar": "Não visitar"}.get(resultado, RESULTADOS.get(resultado, ""))
            item = dict(titulo=lugar_txt(r), data=r["data"], hora=r["hora"],
                        resultado="Estudo" if detalhe == "aceitos" else rotulo,
                        publicador=credito(r), **contexto(r, r["territorio"]))
            if detalhe in ("aceitos", "interesses", "re", "eb"):
                item.update(morador=r["morador"] or "", vinculo=DASH_VINCULOS[vinculo_de(r)])
            if detalhe == "nao_visitar":
                item["motivo"] = r["motivo"] or ""
            return item

        def agrupar_linhas(registros, ident_do_grupo):
            grupos = {}
            for r in reversed(registros):  # o registro mais recente apresenta o grupo
                k = ident_do_grupo(r)
                if k not in grupos:
                    grupos[k] = [r, 0]
                grupos[k][1] += 1
            return grupos.values()

        ordenar_nome = lambda item: (plano(item["titulo"]), plano(item["congregacao"]))
        if detalhe in DASH_VINCULOS or detalhe == "participantes":
            registros = periodo if detalhe == "participantes" else [r for r in periodo if vinculo_de(r) == detalhe]
            grupos = agrupar_linhas(registros, lambda r: pessoa(r)[0])
            entradas = sorted((dict(titulo=credito(r), data=r["data"], quantidade=n, unidade="tentativa",
                                   vinculo=DASH_VINCULOS[vinculo_de(r)],
                                   congregacao=nomes_cong.get(cong_de(r), "") if pessoa(r)[0][0] != "u" else "")
                               for r, n in grupos), key=ordenar_nome)
        elif detalhe in ("enderecos", "contatadas", "sem_contato"):
            if detalhe == "sem_contato":
                contatadas = {endereco(r) for r in periodo if r["falou"]}
                registros = [r for r in periodo if endereco(r) not in contatadas]
            else:
                registros = periodo if detalhe == "enderecos" else [r for r in periodo if r["falou"]]
            grupos = agrupar_linhas(registros, endereco)
            entradas = [dict(titulo=lugar_txt(r), data=r["data"], quantidade=n,
                             unidade="contato" if detalhe == "contatadas" else "tentativa",
                             **contexto(r, r["territorio"])) for r, n in grupos]
        else:
            registros = (
                interesses if detalhe == "interesses" else aceitos if detalhe == "aceitos" else periodo if detalhe == "tentativas" else
                [r for r in periodo if (e_revisita(r) == (detalhe == "revisitas") if detalhe in ("visitas", "revisitas")
                                        else res_de(r) == detalhe)]
            )
            entradas = [visita_detalhe(r) for r in reversed(registros)]
        offset = int(offset_txt)
        fim = offset + DASH_DETALHE_PAGINA
        resposta = jsonify(indicador=detalhe, total=len(entradas), itens=entradas[offset:fim],
                           proximo=fim if fim < len(entradas) else None)
        resposta.headers["Cache-Control"] = "no-store"
        return resposta

    dias = {}
    def dia(d):
        return dias.setdefault(d, {"enderecos": set(), "contatadas": set(), "pub": set(), "dir": set(),
            "voluntarios": set(), "convidados": set(), "sem_vinculo": set(),
            "res": Counter(), "tentativas": 0, "revisitas": 0, "interesses": 0, "estudos": 0, "aceitos": 0})
    for r in periodo:
        x = dia(r["data"])
        x["enderecos"].add(endereco(r))
        x["tentativas"] += 1
        chave, papel = pessoa(r)
        x["pub" if papel == "publicador" else "dir"].add(chave)
        x[vinculo_de(r)].add(chave)
        if r["falou"]:
            x["contatadas"].add(endereco(r))
        x["revisitas"] += e_revisita(r)
        x["res"][res_de(r)] += 1
    for r in interesses:
        dia(r["data"])["interesses"] += 1
    for e in estudos:
        dia(e["dia"])["estudos"] += 1
    for e in aceitos:
        dia(e["data"])["aceitos"] += 1

    # totais: cada endereço e cada pessoa uma vez no período
    todos_enderecos = {endereco(r) for r in periodo}
    todas_pessoas = {pessoa(r)[0] for r in periodo}
    contato = {endereco(r) for r in periodo if r["falou"]}
    por_vinculo = {k: len({pessoa(r)[0] for r in periodo if vinculo_de(r) == k}) for k in ("voluntarios", "convidados", "sem_vinculo")}
    revisitas = sum(e_revisita(r) for r in periodo)
    resultados = Counter(res_de(r) for r in periodo)
    serie = []
    d0 = date.fromisoformat(de)
    for i in range((date.fromisoformat(ate) - d0).days + 1):
        k = (d0 + timedelta(days=i)).isoformat()
        x = dia(k)
        serie.append({
            "dia": k, "enderecos": len(x["enderecos"]), "contatadas": len(x["contatadas"]), "sem_contato": len(x["enderecos"] - x["contatadas"]), "tentativas": x["tentativas"],
            "visitas": x["tentativas"]-x["revisitas"], "revisitas": x["revisitas"], "aceitos": x["aceitos"],
            "voluntarios": len(x["voluntarios"]), "convidados": len(x["convidados"]), "sem_vinculo": len(x["sem_vinculo"]),
            "participantes": len(x["pub"] | x["dir"]), "publicadores": len(x["pub"]), "dirigentes": len(x["dir"]),
            "nc": x["res"]["nc"], "conversa": x["res"]["conversa"], "re": x["res"]["re"], "eb": x["res"]["eb"], "sem_interesse": x["res"]["sem_interesse"],
            "nao_visitar": x["res"]["nao_visitar"], "interesses": x["interesses"], "estudos": x["estudos"],
        })

    # ranking por território: conta por congregação + número, nunca por pessoa
    rank = {}
    def item(k, r):
        return rank.setdefault(k, {"congregacao": nomes_cong.get(cong_de(r), ""), "territorio": r["territorio"] or "", "tentativas": 0, "conversas": 0, "revisitas": 0, "interesses": 0, "estudos": 0, "aceitos": 0})
    for r in periodo:
        x = item((cong_de(r), r["territorio"] or ""), r)
        x["tentativas"] += 1
        x["conversas"] += res_de(r) == "conversa"
        x["revisitas"] += e_revisita(r)
    for r in interesses:
        item((cong_de(r), r["territorio"] or ""), r)["interesses"] += 1
    for e in estudos:
        t = terr_do_acomp.get(e["acomp_id"], "")
        item((e["congregacao_id"], t), {"congregacao_id": e["congregacao_id"], "territorio": t})["estudos"] += 1
    for e in aceitos:
        item((cong_de(e), e["territorio"] or ""), e)["aceitos"] += 1
    territorios = sorted(rank.values(), key=lambda x: (-x[ordem], x["congregacao"], int(x["territorio"] or 0)))
    territorios = [x for x in territorios if any(x[k] for k in DASH_ORDENS)]

    with closing(db()) as c:
        desde = c.execute("SELECT valor FROM marcos WHERE chave='estudos_desde'").fetchone()[0]
    return jsonify(
        hoje=hoje, de=de, ate=ate, cong=cong, territorio=terr, ordem=ordem, estudos_desde=desde,
        congregacoes=[{"id": k, "nome": v} for k, v in nomes_cong.items()],
        resumo=dict(enderecos=len(todos_enderecos), contatadas=len(contato), sem_contato=len(todos_enderecos - contato), tentativas=len(periodo),
                    visitas=len(periodo)-revisitas, revisitas=revisitas, nc=resultados["nc"], nao_visitar=resultados["nao_visitar"],
                    conversa=resultados["conversa"], re=resultados["re"], eb=resultados["eb"], sem_interesse=resultados["sem_interesse"],
                    participantes=len(todas_pessoas), **por_vinculo, interesses=len(interesses), aceitos=len(aceitos), estudos=len(estudos)),
        dias=serie, territorios=territorios,
    )


# Programação usa o mesmo escopo de conta e congregação do aplicativo.
from programacao import registrar as registrar_programacao
registrar_programacao(app, db, exige, hoje_pt)
def sugerir_ruas_rapido(termo):
    from pathlib import Path
    base = Path(base_ruas_poa())
    if not base.is_file():
        return []
    chaves = plano(termo).split()
    if not chaves:
        return []
    try:
        with closing(sqlite3.connect(base.as_uri() + "?mode=ro&immutable=1", uri=True)) as c:
            opcoes = []
            for (nome,) in c.execute("SELECT DISTINCT nome FROM ruas"):
                normal = plano(nome)
                if all(chave in normal for chave in chaves):
                    opcoes.append((not normal.startswith(" ".join(chaves)), normal, nome))
            return [opcao[2] for opcao in sorted(opcoes)[:5]]
    except sqlite3.Error:
        return []


def territorios_registro_rapido(cid):
    try:
        entradas = set(os.listdir(pasta_mapas(cid)))
    except FileNotFoundError:
        entradas = set()
    numeros = {int(x[:-4]) for x in entradas if re.fullmatch(r"[1-9][0-9]{0,2}\.img", x)}
    # Congregação ainda sem cartões usa a mesma numeração do registro normal.
    return sorted(n for n in (numeros or range(1,31)) if f"{n}.inativo" not in entradas)


def preparar_registros_rapidos(c, linhas):
    r = linhas[-1]
    if not re.fullmatch(r"[0-9]{1,8}", r["numero"]) or not int(r["numero"]):
        return None, "Registros aceita números de 1 a 8 algarismos. Revise o endereço em Alterar; não remova letra nem unidade sem conferir."
    if r["territorio"] not in range(1,31):
        return None, "Informe um território de 1 a 30 em Alterar antes de enviar."
    v = dict(endereco=rua_limpa(r["rua"]),numero=r["numero"],bloco=r["bloco"],apto=r["apto"],
             complemento=r["complemento"],territorio=str(r["territorio"]))
    local = ident(v)
    if not local:
        return None, "Confira o endereço antes de enviar."
    prefixo = local.rsplit("|",3)[0]
    todas, chave = agrupador(c)
    vizinhas = [x for x in todas if (ident(x) or "").rsplit("|",3)[0] == prefixo]
    fichas = [x for x in c.execute("SELECT * FROM fichas_vivas WHERE estado<>'encerrado'")
              if (x["local"] or "").rsplit("|",3)[0] == prefixo]
    if local.endswith("|||") and (any(ident(x) != local for x in vizinhas) or any(x["local"] != local for x in fichas)):
        return None, "Há unidades neste endereço. Confira o bloco, apartamento ou complemento em Alterar."
    iguais = [x for x in vizinhas if ident(x) == local]
    if any(x["numero"] != v["numero"] or (x["territorio"] and str(x["territorio"]).lstrip("0") != v["territorio"]) for x in iguais):
        return None, "Registros já tem este local com número ou território diferente. Confira em Alterar antes de enviar."
    destinos = {chave(x) for x in iguais}
    destino = next(iter(destinos), chave({**v,"card":None,"grupo":None,"id":0}))
    if len(destinos)>1 or any(ident(x)!=local for x in todas if chave(x)==destino):
        return None, "O endereço tem mais de um card possível em Registros. Confira a unidade antes de enviar."
    v["card"] = destino
    v["existentes"] = len(iguais)
    v["nao_visitar"] = any(x["resultado"]=="nao_visitar" for x in linhas)
    v["estado"] = [[x["id"],x["visita"],x["resultado"]] for x in iguais] + [[x["id"],x["estado"],x["local"]] for x in fichas]
    return v, None


def gravar_registros_rapidos(c, linhas, destino):
    _, chave = agrupador(c)
    seq = max((x["visita"] or 0 for x in c.execute(f"SELECT {COLUNAS} FROM visitas WHERE congregacao_id=?",(g.cong,))
               if chave(x)==destino["card"]),default=0)
    ids = []
    for i,r in enumerate(linhas,seq+1):
        t = datetime.fromtimestamp(r["anotado"],timezone(timedelta(hours=-3)))
        res = {"nc":"nc","atendeu":"conversa","nao_visitar":"nao_visitar"}[r["resultado"]]
        v = {k:destino[k] for k in ("endereco","numero","bloco","apto","complemento","territorio","card")}
        v.update(data=t.date().isoformat(),hora=t.strftime("%H:%M"),nome=r["usuario_nome"],usuario_id=r["usuario_id"],falou=int(res!="nc"),
                 resultado=res,visita=i,digitado_por=g.eu["id"],congregacao_id=g.cong)
        if res == "nao_visitar":
            fichas = c.execute("SELECT * FROM fichas_vivas WHERE local=? AND estado<>'encerrado'",(ident(v),)).fetchall()
            if any(f["estado"] != "nao_visitar" for f in fichas) or not fichas:
                v["acomp_id"],_ = acompanhar(c,{},v,None,r["usuario_id"],fichas)
            else:
                v["acomp_id"] = fichas[0]["id"]
        ids.append(c.execute(f"INSERT INTO visitas ({', '.join(v)}) VALUES ({','.join('?' * len(v))})",tuple(v.values())).lastrowid)
    return ids


registrar_rapido(app, db, exige, corpo, resumo, buscar_ruas_por_gps, sugerir_ruas_rapido, territorios_registro_rapido,
                 preparar_registros_rapidos, gravar_registros_rapidos, equipe_registro_rapido, cadastrar_publicador_rapido, dias_desde_contato, muitos_envios)

registrar_ativacao_grupo(app, db, exige, corpo, resumo, chave_nome, senha_valida,
                         abrir_sessao, auditar, muitos_envios, PUBLIC_URL)
registrar_mural(app, db, exige, corpo, chave_nome, lambda: DB, auditar, muitos_envios)

from figurinhas import registrar as registrar_figurinhas
registrar_figurinhas(app, exige, lambda: DB)


def casas_nao_em_casa(c):
    """Os cards e as restrições têm a mesma identidade da tela Registros."""
    identificar = ident_por_leitura()
    todas, chave = agrupador(c, identificar)
    ativos = set(territorios_registro_rapido(g.cong))
    grupos = {}
    for r in todas:
        grupos.setdefault(chave(r), []).append(r)
    fichas = c.execute("""SELECT id,local FROM fichas_vivas
        WHERE estado IN ('nao_visitar','ativo','aceito')""").fetchall()
    locais_bloqueados = {f["local"] for f in fichas if f["local"]}
    ids_bloqueados = {f["id"] for f in fichas}
    papel = dict(c.execute("SELECT id,usuario_id FROM publicadores WHERE congregacao_id=?", (g.cong,)))
    locais_por_unidade = {}
    for r in todas:
        local = identificar(r)
        if local:
            locais_por_unidade.setdefault(local.rsplit("|",3)[0],set()).add(local)
    # Não reutiliza um endereço enquanto outra anotação rápida deste local está na revisão.
    for r in c.execute("""SELECT COALESCE(a.rua,b.rua) AS endereco,COALESCE(a.numero,v.numero) AS numero,
        COALESCE(a.bloco,'') AS bloco,COALESCE(a.apto,'') AS apto,COALESCE(a.complemento,'') AS complemento
        FROM rapido_links t JOIN rapido_lotes b ON b.link_id=t.id
        JOIN rapido_linhas v ON v.link_id=b.link_id AND v.lote=b.lote
        LEFT JOIN rapido_ajustes a ON (a.link_id,a.lote,a.ordem)=(v.link_id,v.lote,v.ordem)
        WHERE t.congregacao_id=?
        AND NOT EXISTS(SELECT 1 FROM rapido_exclusoes e WHERE (e.link_id,e.lote,e.ordem)=(v.link_id,v.lote,v.ordem))
        AND NOT EXISTS(SELECT 1 FROM rapido_transferencias e WHERE (e.link_id,e.lote,e.ordem)=(v.link_id,v.lote,v.ordem))""",(g.cong,)):
        if (local := identificar(r)):
            locais_bloqueados.add(local)
    vistos, fila = set(), {}
    for card, rows in grupos.items():
        r = rows[-1]
        locais = {identificar(t) for t in rows}
        local = identificar(r)
        if not local or str(r["numero"]).strip().strip("0") == "":
            continue
        # Um endereço que aparece em mais de um card não é distribuído automaticamente.
        if local in vistos:
            fila.pop(local,None)
            continue
        vistos.add(local)
        if (locais != {local} or locais & locais_bloqueados or
                any(t["acomp_id"] in ids_bloqueados or resultado_de(t)=="nao_visitar" for t in rows)):
            continue
        if local.endswith("|||") and len(locais_por_unidade.get(local[:-3],()))>1:
            continue
        terr = str(r["territorio"] or "").strip()
        if resultado_de(r)!="nc" or not re.fullmatch(r"[0-9]{1,3}",terr) or int(terr) not in ativos:
            continue
        fila[local] = dict(local=local,origem=r["id"],card=card,rua=r["endereco"],numero=r["numero"],
                          unidade=rotulo_unidade(r),territorio=int(terr),
                          usuario=r["usuario_id"] or papel.get(r["publicador_id"]))
    return fila


def registrar_tentativa_nc(c, lista, casa, atual, res, quando, digitador, detalhes=None):
    origem=c.execute(f"SELECT {COLUNAS} FROM vivas WHERE id=?",(atual["origem"],)).fetchone()
    if not origem or ident(origem)!=casa["local"]:
        return None
    t=datetime.fromtimestamp(quando,timezone(timedelta(hours=-3)))
    data,hora=t.date().isoformat(),t.strftime("%H:%M")
    if (data,hora)<(origem["data"],origem["hora"] or ""):
        return None
    _, chave=agrupador(c)
    seq=max((x["visita"] or 0 for x in c.execute(f"SELECT {COLUNAS} FROM visitas WHERE congregacao_id=?",(g.cong,))
             if chave(x)==atual["card"]),default=0)
    v={k:origem[k] for k in ("endereco","numero","bloco","apto","complemento")}
    v.update(data=data,hora=hora,nome=lista["nome"],territorio=str(origem["territorio"] or casa["territorio"]),visita=seq+1,
             card=atual["card"],resultado="nc" if res=="nc" else "conversa",falou=int(res!="nc"),
             usuario_id=lista["usuario"],digitado_por=digitador,congregacao_id=g.cong)
    if detalhes is not None:
        v["resultado"] = res
        obs = detalhes.get("obs","")
        if not isinstance(obs,str) or len(obs)>1000:
            raise ValueError("Confira as observações.")
        v["obs"] = obs.strip()
        dados = {"estudo_aceito":res=="eb"}
        if res in ("re","eb"):
            try:
                nome,tel=ler_contato(detalhes)
            except ValueError:
                raise ValueError("Confira o WhatsApp e confirme a concordância do morador.")
            dados.update(contato=nome,contato_tel=tel,consentiu=detalhes.get("consentiu") is True)
        if res=="re":
            try:
                dia,hor=ler_compromisso(detalhes,"proximo_dia","proximo_hora")
                if dia and not date.fromisoformat(data)<=date.fromisoformat(dia)<=date(2027,1,31):
                    raise ValueError
            except ValueError:
                raise ValueError("Confira o dia e a hora da próxima visita.")
            dados.update(proximo_dia=dia,proximo_hora=hor)
        fichas=list(c.execute("SELECT * FROM fichas_vivas WHERE congregacao_id=? AND estado<>'encerrado' AND local=?",
                              (g.cong,casa["local"])))
        v["acomp_id"],_=acompanhar(c,dados,v,lista["usuario"],lista["usuario"],fichas)
    return c.execute(f"INSERT INTO visitas ({', '.join(v)}) VALUES ({','.join('?'*len(v))})",tuple(v.values())).lastrowid


def corrigir_tentativa_nc(c, lista, casa, retorno, novo, agora):
    # Corrige somente a última tentativa simples desta lista; não recria visitas,
    # não transfere autoria, não altera horário, fichas nem tentativas anteriores.
    r=c.execute(f"SELECT {COLUNAS} FROM vivas WHERE id=?",(retorno["visita"],)).fetchone()
    antigo="nc" if retorno["resultado"]=="nc" else "conversa"
    if (not r or not autoriza_nc(c,lista,r["usuario_id"]) or ident(r)!=casa["local"]
            or resultado_de(r)!=antigo or r["acomp_id"] is not None or r["retorno_opcao"]):
        return False
    todas,chave=agrupador(c)
    grupo=chave(r)
    if not todas or not any(t["id"]==r["id"] for t in todas):return False
    if [t for t in todas if chave(t)==grupo or ident(t)==casa["local"]][-1]["id"]!=r["id"]:return False
    if c.execute("SELECT 1 FROM fichas_vivas WHERE local=? AND estado IN ('ativo','aceito','nao_visitar')",(casa["local"],)).fetchone():
        return False
    if novo==retorno["resultado"]:return True
    resultado="nc" if novo=="nc" else "conversa"
    c.execute("UPDATE visitas SET resultado=?,falou=? WHERE id=? AND congregacao_id=?",
              (resultado,int(novo!="nc"),r["id"],g.cong))
    rotulos={"nc":"Não em casa","atendeu":"Atendeu"}
    c.execute("INSERT INTO correcoes(visita_id,quando,autor,texto) VALUES(?,?,?,?)",
              (r["id"],agora,g.eu["nome"],"Resultado: "+rotulos[retorno["resultado"]]+" → "+rotulos[novo]+" (lista Não em Casa)"))
    return True


def mapa_designacao_publica(cid,numeros):
    # Only geometry of assigned territories and public street segments nearby.
    from pathlib import Path
    d=rascunho_mapa_dinamico(cid)
    if not d:return None
    ts=[t for t in limites_territorios(cid,d) if t["numero"] in numeros and not os.path.isfile(os.path.join(pasta_mapas(cid),f"{t['numero']}.inativo"))]
    if not ts:return None
    ruas={}
    try:
        with closing(sqlite3.connect(Path(base_ruas_poa()).as_uri()+"?mode=ro&immutable=1",uri=True)) as c:
            for t in ts:
                x0,y0,x1,y1=t["bbox"]
                for nome,ax,ay,bx,by in c.execute("SELECT r.nome,p.ax,p.ay,p.bx,p.by FROM trechos t JOIN pontos p ON p.id=t.id JOIN ruas r ON r.id=p.rua WHERE t.xmin<=? AND t.xmax>=? AND t.ymin<=? AND t.ymax>=? LIMIT 2001",(x1,x0,y1,y0)):
                    ruas.setdefault(nome,[]).append([round(ax,1),round(ay,1),round(bx,1),round(by,1)])
    except (sqlite3.Error,OSError):pass
    return {"territorios":[{"numero":t["numero"],"geometria":t["geometria"],"bbox":t["bbox"],"rota":rota_territorio(t,ruas),**({"quadras_geo":t["quadras_geo"]} if "quadras_geo" in t else {}),**({"quadras_marcas":t["quadras_marcas"]} if "quadras_marcas" in t else {})} for t in ts],"ruas":ruas}

from designacao import registrar as registrar_saidas, autoriza_nc
registrar_saidas(app,db,exige,corpo,inserir_usuario,auditar,titulo_limpo,chave_nome,pasta_mapas,quantidade_quadras_salva,tipo_mapa,MAPA_MAX,mapa_designacao_publica,confirmar_trabalho_territorios)
registrar_nc(app,db,exige,corpo,resumo,casas_nao_em_casa,registrar_tentativa_nc,corrigir_tentativa_nc,base_ruas_poa,projetar_poa,coordenadas_navegacao)

registrar_treino(app, db, exige, corpo, buscar_ruas_por_gps, sugerir_ruas_rapido)

if __name__ == "__main__":
    if sys.argv[1:] == ["master"]:
        criar_master()
        sys.exit()
    # 0.0.0.0 deixa o celular na mesma rede Wi-Fi abrir o site pelo IP do PC
    app.run(host="0.0.0.0", port=5000)
