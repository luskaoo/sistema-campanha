import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

with TemporaryDirectory() as temp:
    os.environ["DB_PATH"] = str(Path(temp) / "isolado.db")
    os.environ["ANOTAR_RAPIDO_EQUIPE"] = "1"
    import app
    from importar_convidados import importar

    def logar(nome):
        cli = app.app.test_client()
        assert cli.post("/api/entrar",json={"nome":nome,"senha":"1234"}).status_code==200
        return cli

    app.salvar_usuario("Master Teste","","1234","master")
    app.salvar_usuario("Dirigente Alfa","","1234","dirigente",1)
    with app.closing(app.db()) as c,c:
        beta=c.execute("INSERT INTO congregacoes (nome,chave_nome,criado) VALUES ('Beta','beta',0)").lastrowid
    app.salvar_usuario("Dirigente Beta","","1234","dirigente",beta)
    master,dirigente,outro=map(logar,("Master Teste","Dirigente Alfa","Dirigente Beta"))
    planilha=Path(temp)/"planilha.xlsx"
    linhas=[["Nome do contato","Fone","Código de grupo","Data inicial","Data final","Situação espiritual"],
       ["Silva, Maria","+55 (51) 99999-0000","G1","2027-01-07","2027-01-14","Pioneiro"],
       ["Pessoa Teste","5133334444","G1","2027-01-07","2027-01-14","Servo ministerial"]]
    with ZipFile(planilha,"w") as z:
        rows=["<row>"+"".join(f'<c r="{col}{i}" t="inlineStr"><is><t>{v}</t></is></c>' for col,v in zip("ABCDEF",row))+"</row>" for i,row in enumerate(linhas,1)]
        z.writestr("xl/worksheets/sheet1.xml","<worksheet><sheetData>"+"".join(rows)+"</sheetData></worksheet>")
    assert importar(planilha,app.SARANDI,False)["novos"]==2
    assert importar(planilha,app.SARANDI,True)["novos"]==2
    assert importar(planilha,app.SARANDI,True)["ja_cadastrados"]==2
    with app.closing(app.db()) as c:
        assert c.execute("SELECT COUNT(*) FROM convites").fetchone()[0]==0
    us={u["nome"]:u for u in master.get("/api/usuarios").json}
    maria=us["Maria Silva"]
    assert (maria["tipo"],maria["vinculo"],maria["situacao"],maria["privilegio"],maria["telefone"])==("publicador","fora","pendente","pioneiro","51999990000")
    assert not us["Pessoa Teste"]["tem_whatsapp"] and us["Pessoa Teste"]["telefone_revisar"]
    uid=maria["id"]
    url=f"/api/usuarios/{uid}/disponibilidade"
    assert outro.put(url,json={"chegada":"2027-01-08"}).status_code==404
    assert dirigente.put(url,json={"chegada":"2027-01-15"}).status_code==400
    assert dirigente.put(url,json={"chegada":"2027-01-08","tipo":"master"}).status_code==200
    for rota in ("/api/registro-rapido/master","/api/nao-em-casa/gestao"):
        assert next(u for u in dirigente.get(rota).json["usuarios"] if u["id"]==uid)["chegada"]=="2027-01-08"
        assert not any(u["id"]==uid for u in outro.get(rota).json["usuarios"])
    assert next(u for u in master.get("/api/usuarios").json if u["id"]==uid)["tipo"]=="publicador"
    # O dirigente não encerra seu próprio link se houver rascunho não enviado.
    rr="/api/registro-rapido"
    link=dirigente.post(rr+"/master",json={"criar":True,"territorio":1,"usuario_id":uid})
    assert link.status_code==201,link.json
    i=link.json["id"]
    with app.closing(app.db()) as c,c:
        c.execute("INSERT INTO rapido_rascunhos(link_id,turno,lote,rua,linhas,rev) VALUES (?,?,?,?,?,1)",
                  (i,"turno","lote","Rua Teste",'[{"numero":"10"}]'))
    assert dirigente.post(rr+f"/master/{i}/encerrar",json={"encerrar":True}).status_code==409
    assert outro.post(rr+f"/master/{i}/encerrar",json={"encerrar":True}).status_code==404
    assert master.post(rr+f"/master/{i}/encerrar",json={"encerrar":True}).status_code==409
    with app.closing(app.db()) as c,c:
        c.execute("DELETE FROM rapido_rascunhos WHERE link_id=?",(i,))
    assert dirigente.post(rr+f"/master/{i}/encerrar",json={"encerrar":True}).status_code==200
print("CONVIDADOS_E_PERMISSOES_OK")
