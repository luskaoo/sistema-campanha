
"""Importação local da lista já aprovada. Não gera convites nem altera contas existentes."""
import argparse
from collections import Counter
from datetime import date, timedelta
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import app


def ler(arquivo):
    with ZipFile(arquivo) as z:
        def xml(nome):
            return ET.fromstring(z.read("xl/" + nome))
        strings = (["".join(t.text or "" for t in r.findall(".//{*}t"))
                    for r in xml("sharedStrings.xml")] if "xl/sharedStrings.xml" in z.namelist() else [])
        linhas = []
        for row in xml("worksheets/sheet1.xml").findall(".//{*}row"):
            d = {}
            for c in row:
                v = c.findtext("{*}v") or ""
                if c.get("t") == "s":
                    v = strings[int(v)]
                elif c.get("t") == "inlineStr":
                    v = "".join(t.text or "" for t in c.findall(".//{*}t"))
                d[re.sub(r"\d", "", c.attrib["r"])] = v.strip()
            if d.get("A"):
                linhas.append(d)
    cab = linhas.pop(0)
    assert [app.chave_nome(cab.get(k, "")) for k in "ABDEF"] == [app.chave_nome(k) for k in
            ("Nome do contato","Fone","Data inicial","Data final","Situação espiritual")], "Cabeçalho inesperado."
    privilegios = {app.chave_nome(n): v for n, v in
                   (("Ancião","anciao"),("Servo","servo"),("Servo ministerial","servo"),
                    ("Publicador","publicador"),("Pioneiro","pioneiro"))}
    dados = []
    for i,d in enumerate(linhas,2):
        try:
            nome = d["A"]
            if "," in nome:
                sobrenome, primeiro = nome.split(",",1)
                if not primeiro.strip() or not sobrenome.strip() or "," in primeiro:
                    raise ValueError()
                nome = primeiro.strip() + " " + sobrenome.strip()
            nome = app.titulo_limpo(" ".join(nome.split()))
            if not 2 <= len(nome) <= 80:
                raise ValueError()
            tel = re.sub(r"\D", "", d.get("B",""))
            if tel.startswith("55") and len(tel) in (12,13):
                tel=tel[2:]
            revisar = bool(d.get("B")) and not re.fullmatch(r"[1-9][0-9]9[0-9]{8}",tel)
            if not app.TEL.fullmatch(tel):
                raise ValueError()
            dias = []
            for k in "DE":
                x = d.get(k,"")
                if x.isdecimal():
                    x=(date(1899,12,30)+timedelta(days=int(x))).isoformat()
                dias.append(x)
            campos = app.dados_convidado(dict(privilegio=privilegios[app.chave_nome(d["F"])],chegada=dias[0],saida=dias[1]))
            if not all(campos):
                raise ValueError()
            dados.append((nome,tel,int(revisar),*campos))
        except (ValueError,KeyError,OverflowError):
            raise ValueError(f"Revise a linha {i} da planilha.") from None
    if not dados or len({app.chave_nome(d[0]) for d in dados}) != len(dados):
        raise ValueError("A lista está vazia ou contém nomes repetidos.")
    return dados


def importar(arquivo, congregacao, aplicar):
    dados = ler(arquivo)
    resultado = Counter()
    with app.closing(app.db()) as c:
        c.execute("BEGIN IMMEDIATE")
        # Congregaçao precisa existir: nunca usar a primeira como destino por padrão.
        cong = c.execute(f"SELECT id FROM congregacoes WHERE chave_nome=? AND {app.CONG_ATIVA}",
                         (app.chave_nome(congregacao),)).fetchone()
        if not cong:
            raise ValueError("Congregação ativa não encontrada.")
        cid = cong["id"]
        for nome,tel,revisar,priv,chegada,saida in dados:
            existente=c.execute("SELECT congregacao_id,tipo,vinculo FROM usuarios WHERE chave_nome=? LIMIT 1",
                                (app.chave_nome(nome),)).fetchone()
            if existente:
                igual=tuple(existente)==(cid,"publicador","fora")
                resultado["ja_cadastrados" if igual else "conflitos_preservados"]+=1
                continue
            u=app.inserir_usuario(c,nome,tel,"","publicador","fora",cid)
            c.execute("UPDATE usuarios SET privilegio=?,chegada=?,saida=?,telefone_revisar=? WHERE id=?",
                      (priv,chegada,saida,revisar,u["id"]))
            resultado["novos"]+=1
            resultado["sem_telefone"]+=not bool(tel)
            resultado["telefone_a_revisar"]+=revisar
        if aplicar:
            if resultado["novos"]:
                app.auditar(c,"importar_convidados",f"{resultado['novos']} convidados cadastrados pela lista aprovada.",
                            cong=cid,autor=(0,"Importação de convidados"))
            c.commit()
        else:
            c.rollback()
    return resultado


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("arquivo")
    p.add_argument("congregacao")
    p.add_argument("--aplicar",action="store_true")
    a=p.parse_args()
    print(dict(importar(a.arquivo,a.congregacao,a.aplicar)))
