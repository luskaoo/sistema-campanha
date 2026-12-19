"""Programação de campo, isolada por congregação; dirigentes da escala não são contas."""
import json
import re
import subprocess
import sys
import unicodedata
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from flask import g, jsonify, request

MAX_PDF = 1024 * 1024
TURNOS = ("manha", "tarde")
DDL = (
    """CREATE TABLE IF NOT EXISTS programacao_config (
       cong INTEGER PRIMARY KEY, local TEXT NOT NULL, manha TEXT NOT NULL, tarde TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS programacao_dirigentes (
       id INTEGER PRIMARY KEY, cong INTEGER NOT NULL, nome TEXT NOT NULL, chave TEXT NOT NULL,
       UNIQUE(cong,chave))""",
    """CREATE TABLE IF NOT EXISTS programacao_semanas (
       cong INTEGER NOT NULL, semana TEXT NOT NULL, revisao INTEGER NOT NULL,
       rascunho TEXT NOT NULL, publicada TEXT, PRIMARY KEY(cong,semana))""",
)


def chave(s):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD",s.casefold())
                            if not unicodedata.combining(c)).split())


def limpo(v, n):
    if not isinstance(v, str):
        raise ValueError("Texto inválido.")
    v = " ".join(v.split())
    if len(v) > n or any(unicodedata.category(c).startswith("C") for c in v):
        raise ValueError("Texto inválido ou muito longo.")
    return v


def segunda(d):
    return d - timedelta(days=d.weekday())


def inicio(v):
    d = date.fromisoformat(v)
    if d.isoformat() != v or d.weekday() != 0 or not 2000 <= d.year <= 2099:
        raise ValueError("Selecione a segunda-feira da semana.")
    return d


def ler_campos(campos):
    """Apenas os campos do formulário de saídas; não extrai textos livres nem executa ações do PDF."""
    cong = limpo(campos.get("congregacao", ""), 100)
    primeira = None
    saidas = {}
    for turno in TURNOS:
        for i in range(1, 15):
            prefixo = f"{turno}_{i}_"
            dia = limpo(campos.get(prefixo + "dia", ""), 18)
            nome = limpo(campos.get(prefixo + "dirigente", ""), 100)
            if not dia and not nome:
                continue
            if not dia:
                raise ValueError("Faltou a data em uma saída do PDF.")
            if not re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}",dia):
                raise ValueError("Data inválida no PDF. Use dia/mês/ano.")
            d = datetime.strptime(dia, "%d/%m/%Y").date()
            sem = segunda(d)
            inicio(sem.isoformat())
            if primeira is not None and primeira != sem:
                raise ValueError("Use um PDF com apenas uma semana.")
            primeira = sem
            k = f"{d.weekday()}:{turno}"
            if k in saidas:
                raise ValueError("Há duas saídas do mesmo turno no mesmo dia. Revise o PDF.")
            saidas[k] = {"origem": nome, "id": None, "pendente": True}
    if not cong or primeira is None:
        raise ValueError("Não encontrei a congregação e as saídas no formulário oficial.")
    return cong, primeira.isoformat(), saidas


def ler_pdf(dados):
    if not dados.startswith(b"%PDF-"):
        raise ValueError("Selecione um arquivo PDF.")
    # O parser roda separadamente, com prazo e limites. O PDF não é salvo nem servido.
    try:
        r = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--ler-pdf"],
                           input=dados, capture_output=True, timeout=6, check=False)
        if r.returncode != 0:
            raise ValueError("Não consegui ler o PDF preenchível. Use o formulário original ou preencha a semana manualmente.")
        return ler_campos(json.loads(r.stdout))
    except subprocess.TimeoutExpired:
        raise ValueError("Não consegui ler o PDF a tempo. Confira se é o formulário oficial.") from None


def preparar(c):
    for sql in DDL:
        c.execute(sql)


def importar(c, cid, semana, grade):
    preparar(c)
    nomes = {r["chave"]: r["id"] for r in c.execute("SELECT id,chave FROM programacao_dirigentes WHERE cong=?", (cid,))}
    for item in grade.values():
        achou = nomes.get(chave(item["origem"]))
        item.update(id=achou, pendente=achou is None)
    return c.execute("INSERT OR IGNORE INTO programacao_semanas VALUES(?,?,1,?,NULL)",
                     (cid,semana,json.dumps(grade,ensure_ascii=False))).rowcount == 1


def montar(c,cid,semana,editor):
    preparar(c)
    linha = c.execute("SELECT revisao,rascunho,publicada FROM programacao_semanas WHERE cong=? AND semana=?", (cid,semana)).fetchone()
    cfg = c.execute("SELECT local,manha,tarde FROM programacao_config WHERE cong=?", (cid,)).fetchone()
    nomes = [dict(x) for x in c.execute("SELECT id,nome,chave FROM programacao_dirigentes WHERE cong=? ORDER BY chave", (cid,))]
    por_id = {n["id"]:n["nome"] for n in nomes}
    por_chave = {n["chave"]:n["id"] for n in nomes}
    grade = json.loads(linha["rascunho"] if editor else linha["publicada"] or "{}") if linha else {}
    for item in grade.values():
        if editor and item.get("pendente") and item["origem"]:
            id_ = por_chave.get(chave(item["origem"]))
            if id_:
                item.update(id=id_,pendente=False)
        item["nome"] = por_id.get(item["id"], "")
    return dict(congregacao=cid, semana=semana, configuracao=dict(cfg) if cfg else dict(local="",manha="",tarde=""),
                publicada=bool(linha and linha["publicada"] is not None),
                revisao=(linha["revisao"] if linha else 0) if editor else None, grade=grade,
                dirigentes=[dict(id=n["id"],nome=n["nome"]) for n in nomes] if editor else [],
                escolha=[dict(id=n["id"],nome=n["nome"]) for n in nomes])


def registrar(app, db, exige, hoje_pt):
    lideres = ("master","admin","dirigente")
    editores = ("master","admin")

    def erro(t,status=400):
        return jsonify(erro=t),status

    def resposta(d):
        r = jsonify(d)
        r.headers["Cache-Control"] = "private, no-store"
        return r

    def mesmo_contexto():
        return request.args.get("cong",type=int) == g.cong

    @app.get("/api/programacao")
    @exige(*lideres)
    def programacao_semanal():
        if not mesmo_contexto():
            return erro("A congregação mudou. Atualize a página.",409)
        try:
            editor = g.eu["tipo"] in editores
            escolha = request.args.get("semana")
            with closing(db()) as c:
                preparar(c)
                if escolha:
                    semana = inicio(escolha).isoformat()
                else:
                    atual = segunda(date.fromisoformat(hoje_pt())).isoformat()
                    filtro = "" if editor else " AND publicada IS NOT NULL"
                    prox = c.execute("SELECT semana FROM programacao_semanas WHERE cong=? AND semana>=?"
                                     + filtro + " ORDER BY semana LIMIT 1",(g.cong,atual)).fetchone()
                    semana = prox["semana"] if prox else atual
                return resposta(montar(c,g.cong,semana,editor))
        except ValueError as e:
            return erro(str(e))

    @app.post("/api/programacao/dirigentes")
    @exige("master")
    def programacao_cadastrar_dirigente():
        if not mesmo_contexto():
            return erro("A congregação mudou. Atualize a página.",409)
        j = request.get_json(silent=True)
        try:
            nome = limpo(j.get("nome") if isinstance(j,dict) else "",100)
            if not nome:
                raise ValueError("Informe o nome do dirigente.")
            with closing(db()) as c, c:
                preparar(c)
                c.execute("INSERT OR IGNORE INTO programacao_dirigentes(cong,nome,chave) VALUES(?,?,?)",
                          (g.cong,nome,chave(nome)))
                linha = c.execute("SELECT id,nome FROM programacao_dirigentes WHERE cong=? AND chave=?",
                                  (g.cong,chave(nome))).fetchone()
                return resposta(dict(linha))
        except ValueError as e:
            return erro(str(e))

    @app.put("/api/programacao/config")
    @exige(*editores)
    def programacao_salvar_config():
        if not mesmo_contexto():
            return erro("A congregação mudou. Atualize a página.",409)
        j = request.get_json(silent=True)
        try:
            if not isinstance(j,dict):
                raise ValueError("Informe os dados do local e dos horários.")
            local, manha, tarde = (limpo(j.get(k),200) for k in ("local","manha","tarde"))
            if not local or not all(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",h) for h in (manha,tarde)) or manha >= tarde:
                raise ValueError("Confira o local e os horários da manhã e da tarde.")
            with closing(db()) as c, c:
                preparar(c)
                c.execute("""INSERT INTO programacao_config VALUES(?,?,?,?) ON CONFLICT(cong)
                             DO UPDATE SET local=excluded.local,manha=excluded.manha,tarde=excluded.tarde""",
                          (g.cong,local,manha,tarde))
            return resposta(dict(ok=True))
        except ValueError as e:
            return erro(str(e))

    @app.post("/api/programacao/importar")
    @exige(*editores)
    def programacao_importar_pdf():
        if not mesmo_contexto():
            return erro("A congregação mudou. Atualize a página.",409)
        if request.headers.get("X-Anotar-Programacao") != "1":
            return erro("Importe pelo menu Programação.")
        if request.content_length is None or request.content_length > MAX_PDF:
            return erro("Escolha um PDF de até 1 MB.",413)
        request.max_content_length = MAX_PDF
        try:
            nome, semana, grade = ler_pdf(request.get_data(cache=False))
            chave_cong = lambda n: re.sub(r"^congregacao\s+", "", chave(n))
            with closing(db()) as c, c:
                cong = c.execute("SELECT nome FROM congregacoes WHERE id=?",(g.cong,)).fetchone()
                if not cong or chave_cong(nome) != chave_cong(cong["nome"]):
                    return erro("A congregação do PDF não corresponde à congregação selecionada.",409)
                criada = importar(c,g.cong,semana,grade)
            return resposta(dict(criada=criada,semana=semana))
        except ValueError as e:
            return erro(str(e))

    @app.put("/api/programacao")
    @exige(*editores)
    def programacao_salvar_semana():
        if not mesmo_contexto():
            return erro("A congregação mudou. Atualize a página.",409)
        j = request.get_json(silent=True)
        try:
            if not isinstance(j,dict) or type(j.get("revisao")) is not int or type(j.get("publicar")) is not bool:
                raise ValueError("Atualize a tela e tente novamente.")
            semana = inicio(limpo(j.get("semana"), 10)).isoformat()
            valores = j.get("grade")
            if not isinstance(valores,dict) or len(valores)>14:
                raise ValueError("Escala inválida.")
            with closing(db()) as c, c:
                preparar(c)
                c.execute("BEGIN IMMEDIATE")
                linha = c.execute("SELECT revisao,rascunho FROM programacao_semanas WHERE cong=? AND semana=?",(g.cong,semana)).fetchone()
                rev = linha["revisao"] if linha else 0
                if rev != j["revisao"]:
                    return erro("A escala mudou em outra tela. Reabra a semana antes de editar.",409)
                anterior = json.loads(linha["rascunho"]) if linha else {}
                permitidos = {r["id"] for r in c.execute("SELECT id FROM programacao_dirigentes WHERE cong=?",(g.cong,))}
                grade = {}
                for k, v in valores.items():
                    if not re.fullmatch(r"[0-6]:(manha|tarde)",k):
                        raise ValueError("Turno inválido.")
                    orig = anterior.get(k,{}).get("origem","")
                    if v == "revisar":
                        if not anterior.get(k,{}).get("pendente"):
                            raise ValueError("Turno sem pendência.")
                        grade[k] = dict(origem=orig,id=None,pendente=True)
                    elif type(v) is int and v in permitidos:
                        grade[k] = dict(origem=orig,id=v,pendente=False)
                    elif v is not None:
                        raise ValueError("Escolha um dirigente desta congregação.")
                if j["publicar"]:
                    if any(x["pendente"] for x in grade.values()):
                        raise ValueError("Revise os nomes marcados antes de publicar.")
                    if not c.execute("SELECT 1 FROM programacao_config WHERE cong=?",(g.cong,)).fetchone():
                        raise ValueError("Configure o local e os horários antes de publicar.")
                dados = json.dumps(grade,ensure_ascii=False)
                c.execute("""INSERT INTO programacao_semanas VALUES(?,?,?,?,?)
                     ON CONFLICT(cong,semana) DO UPDATE SET revisao=excluded.revisao,rascunho=excluded.rascunho,
                     publicada=COALESCE(excluded.publicada,programacao_semanas.publicada)""",
                     (g.cong,semana,rev+1,dados,dados if j["publicar"] else None))
            return resposta(dict(ok=True))
        except ValueError as e:
            return erro(str(e))


if __name__ == "__main__" and sys.argv[1:] == ["--ler-pdf"]:
    from io import BytesIO
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS,(256*1024*1024,256*1024*1024))
        resource.setrlimit(resource.RLIMIT_CPU,(4,5))
    except ImportError:  # Windows nos testes
        pass
    from pypdf import PdfReader
    try:
        r = PdfReader(BytesIO(sys.stdin.buffer.read(MAX_PDF+1)), strict=False)
        if r.is_encrypted:
            raise ValueError()
        campos = r.get_form_text_fields() or {}
        validos = {k:str(v or "")[:250] for k,v in campos.items()
                   if k == "congregacao" or re.fullmatch(r"(?:manha|tarde)_\d{1,2}_(?:dia|dirigente)",k)}
        sys.stdout.buffer.write(json.dumps(validos,ensure_ascii=False).encode("utf-8"))
    except Exception:
        sys.exit(1)
