"""Gestão e recebimento de listas: base isolada, sem dados reais."""
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from datetime import datetime, timezone, timedelta
from threading import Thread
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server


def run():
    with TemporaryDirectory(prefix="anotar-nc-gestao-") as tmp:
        os.environ["DB_PATH"]=str(Path(tmp)/"teste.sqlite")
        import app
        base="/api/nao-em-casa"
        with closing(app.db()) as c,c:
            beta=c.execute("INSERT INTO congregacoes(nome,chave_nome,criado) VALUES ('Beta NC','beta nc',0)").lastrowid
        anterior=datetime.now(timezone(timedelta(hours=-3)))-timedelta(hours=1)
        def conta(nome,perfil,cid=1):
            u=app.salvar_usuario(nome,"","senha123",perfil,cid)
            with closing(app.db()) as db,db:db.execute("UPDATE usuarios SET vinculo='sarandi' WHERE id=?",(u["id"],))
            cl=app.app.test_client()
            assert cl.post("/api/entrar",json={"nome":nome,"senha":"senha123"}).status_code==200
            return cl,u["id"]
        master,_=conta("Master NC Gestão","master")
        lider,uid_lider=conta("Dirigente Nome Bem Comprido Para Testar","dirigente")
        pub,uid_pub=conta("Ana NC","publicador")
        admin,uid_admin=conta("Admin NC","admin")
        extra,uid_extra=conta("Extra NC","publicador")
        fora,uid_fora=conta("Outro NC","dirigente",beta)
        with closing(app.db()) as c,c:
            pendente=app.inserir_usuario(c,"Convidado Pendente NC","","","publicador","",1)["id"]
            for ix,uid in enumerate([uid_lider,uid_pub,uid_admin,uid_lider,uid_pub,uid_admin,uid_pub,uid_pub],1):
                c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
                    VALUES(?,?,'Fictício','Rua Teste',?,'nc',0,?,1,?,1)""",(anterior.date().isoformat(),anterior.strftime("%H:%M"),str(100+ix),1 if ix<=4 else (2 if ix<=6 else 3),uid))
            estrangeira=c.execute("INSERT INTO nc_listas(cong,usuario,nome,criada,expira,limite) VALUES(?,?,?,?,?,?)",(beta,uid_fora,"Outra",time.time(),time.time()+7200,1)).lastrowid
        def enviar(cl,ids,conf=True):
            return cl.post(base+"/listas/enviar-anotar",json={"listas":ids,"confirmar":conf})
        req={"usuarios":[uid_lider,uid_pub,pendente],"limite":1,"territorio":1,"horas":4}
        previa=master.post(base+"/gerar",json=req).json["listas"]
        listas={str(l["usuario"]):[{"local":a["local"],"origem":a["origem"]} for a in l["casas"]] for l in previa}
        r=master.post(base+"/gerar",json=dict(req,listas=listas))
        assert r.status_code==201,r.json
        ids=r.json["listas"]
        assert len(ids)==3
        ids_por_usuario=dict(zip(req["usuarios"],ids))
        assert lider.get(base+"/minhas").json=={"listas":[]}
        assert pub.get(base+"/minhas").json=={"listas":[]}
        assert enviar(pub,ids).status_code==403
        assert enviar(master,ids,False).status_code==400
        assert enviar(lider,ids+[estrangeira]).status_code==404
        assert enviar(fora,ids).status_code==404
        assert lider.get(base+"/minhas").json=={"listas":[]}
        assert pub.get(base+"/minhas").json=={"listas":[]}

        server=make_server("127.0.0.1",0,app.app,threaded=True)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        url=f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel="msedge",headless=True)
                for w in (320,390,1024):
                    ctx=browser.new_context(viewport={"width":w,"height":850},is_mobile=w<400,has_touch=w<400,service_workers="block")
                    p=ctx.new_page();p.set_default_timeout(8000)
                    assert p.request.post(url+"/api/entrar",data={"nome":"Master NC Gestão","senha":"senha123"}).ok
                    p.goto(url); (p.locator('#tabs [data-p="nao-em-casa"]').click() if p.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (p.locator("#tab-mais").click(),p.locator('#mais-abas [data-p="nao-em-casa"]').click()))
                    cards=p.locator("#nc-app .nc-card").filter(has=p.locator(".nc-top"))
                    expect(cards).to_have_count(3)
                    expect(p.get_by_role("button",name="Enviar todas pelo Anotar")).to_be_enabled()
                    assert p.evaluate("""() => {
                        const cards=[...document.querySelectorAll('#nc-app .nc-card')].filter(c=>c.querySelector('.nc-top'));
                        return cards.every(c=>{
                          const h=c.querySelector('.nc-top h4').getBoundingClientRect(), a=c.querySelector('.nc-icones').getBoundingClientRect(), b=c.querySelector('.nc-top').getBoundingClientRect();
                          const qtd=c.querySelector('.nc-contagem-lista').getBoundingClientRect(), enc=c.querySelector('.nc-encerrar-lista').getBoundingClientRect(), rod=c.querySelector('.nc-rodape-lista').getBoundingClientRect();
                          const mapa=c.querySelector('.nc-rota-gestao'), info=c.querySelector('.nc-info-lista').getBoundingClientRect();
                          const r=mapa?.getBoundingClientRect();
                          return c.querySelector('.nc-top').children.length===2 &&
                            (!mapa||(r.right<=info.right+1 && Math.abs(r.right-info.right)<2 && r.top>=info.top-1 && r.bottom<=info.bottom+1 && getComputedStyle(mapa).borderTopWidth==='0px')) &&
                            h.right<=qtd.left+1 && Math.abs(qtd.right-b.right)<2 &&
                            a.top>=h.bottom && enc.left>=a.right-1 && enc.right<=rod.right+1 &&
                            Math.abs(enc.top-a.top)<2 && c.querySelectorAll('.nc-icones button').length===4 &&
                            [...c.querySelectorAll('.nc-icones button')].every(btn=>btn.getBoundingClientRect().width>=44 && getComputedStyle(btn).borderTopWidth==='0px');
                        }) && document.documentElement.scrollWidth<=innerWidth;
                    }""")
                    if w==320:
                        p.get_by_role("button",name="Reorganizar todas as listas").click()
                        reorg=p.locator("dialog.nc-modal[open]")
                        expect(reorg).to_contain_text("Reorganizar pendências")
                        expect(reorg.get_by_role("button",name="Reorganizar",exact=True)).to_be_disabled()
                        reorg.get_by_role("button",name="Fechar").click()
                        expect(reorg).to_have_count(0)
                        expect(cards).to_have_count(3)
                        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    p.locator("#nc-abrir-presenca").click()
                    expect(p.locator("#nc-abrir-presenca")).to_have_text("Encerrar lista")
                    p.locator(".nc-lista-presentes label").filter(has_text="Admin Nc").locator("input").check()
                    p.locator(".nc-lista-presentes label").filter(has_text="Extra Nc").locator("input").check()
                    p.get_by_role("button",name="Continuar",exact=True).click()
                    p.get_by_role("button",name="Listas individuais").click()
                    seletor=p.locator(".nc-territorio-abrir")
                    seletor.click()
                    filtro=p.locator("dialog.nc-territorio-modal[open]")
                    expect(filtro).to_be_visible()
                    expect(filtro.get_by_role("button",name="Todos",exact=True)).to_have_attribute("aria-pressed","true")
                    t2=filtro.get_by_role("button",name="Território 2 (2 disponíveis)",exact=True)
                    t3=filtro.get_by_role("button",name="Território 3 (2 disponíveis)",exact=True)
                    t2.click()
                    expect(t2).to_have_attribute("aria-pressed","true")
                    t2.click()
                    expect(filtro.get_by_role("button",name="Aplicar")).to_be_disabled()
                    t2.click();t3.click()
                    expect(filtro.get_by_role("status")).to_contain_text("4 disponíveis")
                    assert filtro.evaluate("d=>d.scrollWidth<=d.clientWidth+2")
                    filtro.get_by_role("button",name="Aplicar").click()
                    expect(seletor).to_have_text("2 territ.")
                    with p.expect_response(lambda r:r.url.endswith("/gerar") and r.request.method=="POST") as resp:
                        p.get_by_role("button",name="Gerar listas",exact=True).click()
                    assert resp.value.request.post_data_json["territorio"]==[2,3]
                    dados=resp.value.json()
                    assert dados["total"]==4
                    assert {a["territorio"] for l in dados["listas"] for a in l["casas"]}=={2,3}
                    p.get_by_role("button",name="Voltar",exact=True).click()
                    seletor.click()
                    expect(t2).to_have_attribute("aria-pressed","true")
                    t2.click()
                    filtro.get_by_role("button",name="Fechar").click()
                    expect(seletor).to_have_text("2 territ.")
                    seletor.click()
                    t2.click()
                    filtro.get_by_role("button",name="Aplicar").click()
                    expect(seletor).to_have_text("T3")
                    expect(p.locator(".nc-previa-pessoa")).to_have_count(0)
                    # O último endereço do território selecionado pode ter sido reservado por outro dirigente.
                    def sem_t3(route):
                        resposta=route.fetch()
                        d=resposta.json()
                        d["disponiveis"]-=d["territorios"].pop("3")
                        route.fulfill(response=resposta,json=d)
                    p.route("**/api/nao-em-casa/gestao",sem_t3)
                    p.get_by_role("button",name="Voltar",exact=True).click()
                    p.get_by_role("button",name="Atualizar",exact=True).click()
                    expect(p.get_by_text("Listas atualizadas.",exact=True)).to_be_visible()
                    p.get_by_role("button",name="Continuar",exact=True).click()
                    expect(seletor).to_have_text("T3")
                    seletor.click()
                    expect(filtro.get_by_role("button",name="Território 3 (0 disponíveis)")).to_have_attribute("aria-pressed","true")
                    expect(filtro.get_by_role("status")).to_contain_text("0 disponíveis")
                    filtro.get_by_role("button",name="Fechar").click()
                    p.unroute("**/api/nao-em-casa/gestao")
                    p.get_by_role("button",name="Voltar",exact=True).click()
                    p.get_by_role("button",name="Atualizar",exact=True).click()
                    expect(p.get_by_text("Listas atualizadas.",exact=True)).to_be_visible()
                    p.get_by_role("button",name="Continuar",exact=True).click()
                    seletor.click()
                    filtro.get_by_role("button",name="Todos",exact=True).click()
                    filtro.get_by_role("button",name="Aplicar").click()
                    expect(seletor).to_have_text("Todos")
                    with p.expect_response(lambda r:r.url.endswith("/gerar") and r.request.method=="POST") as resp:
                        p.get_by_role("button",name="Gerar listas",exact=True).click()
                    assert resp.value.request.post_data_json["territorio"] is None
                    assert resp.value.json()["total"]==5
                    pessoas=p.locator(".nc-previa-pessoa")
                    expect(pessoas).to_have_count(2)
                    assert pessoas.evaluate_all("ns=>ns.every(e=>!e.open)")
                    assert pessoas.evaluate_all("""ns=>ns.every(e=>{
                        const a=e.querySelector('.nc-previa-nome').getBoundingClientRect(), b=e.querySelector('.nc-previa-quantidade').getBoundingClientRect(), c=e.querySelector('summary').getBoundingClientRect();
                        return a.right<=b.left+1 && Math.abs(b.right-c.right)<2;
                    })""")
                    pessoas.first.locator("summary").click()
                    expect(pessoas.first).to_have_js_property("open",True)
                    expect(pessoas.last).to_have_js_property("open",False)
                    p.get_by_role("button",name="Voltar",exact=True).click()
                    p.get_by_role("button",name="Voltar",exact=True).click()
                    if w==1024:
                        p.get_by_role("button",name="Enviar todas pelo Anotar").click()
                        dlg=p.locator("dialog.nc-modal[open]")
                        expect(dlg).to_contain_text("2 lista(s)")
                        expect(dlg).to_contain_text("1 sem acesso ativo")
                        dlg.get_by_role("button",name="Enviar",exact=True).click()
                        expect(dlg).to_be_hidden()
                        expect(cards.locator(".nc-app-enviado")).to_have_count(2)
                        expect(p.get_by_role("button",name="Enviar todas pelo Anotar")).to_be_disabled()
                    ctx.close()
                    turno=master.get("/api/saidas/nc").json
                    assert master.post("/api/saidas/nc",json={"acao":"encerrar","id":turno["id"],"rev":turno["rev"]}).status_code==200

                # O dirigente recebe no modo pessoal e alterna sem misturar a gestão.
                ctx=browser.new_context(viewport={"width":390,"height":850},is_mobile=True,has_touch=True,service_workers="block")
                p=ctx.new_page();p.set_default_timeout(8000)
                assert p.request.post(url+"/api/entrar",data={"nome":"Dirigente Nome Bem Comprido Para Testar","senha":"senha123"}).ok
                p.goto(url);(p.locator('#tabs [data-p="nao-em-casa"]').click() if p.locator('#tabs [data-p="nao-em-casa"]').is_visible() else (p.locator("#tab-mais").click(),p.locator('#mais-abas [data-p="nao-em-casa"]').click()))
                expect(p.get_by_role("button",name="Minhas listas",exact=True)).to_have_attribute("aria-pressed","true")
                expect(p.get_by_role("heading",name="Minha lista",exact=True)).to_be_visible()
                expect(p.locator(".nc-fluxo")).to_have_count(0)
                p.get_by_role("button",name="Gerenciar listas").click()
                expect(p.locator(".nc-fluxo")).to_be_visible()
                expect(p.get_by_role("heading",name="Minha lista",exact=True)).to_have_count(0)
                p.get_by_role("button",name="Minhas listas",exact=True).click()
                expect(p.get_by_role("heading",name="Minha lista",exact=True)).to_be_visible()
                # O dirigente acompanha cada resultado da lista recebida antes de encerrar.
                with closing(app.db()) as c,c:
                    for num in (901,902,903,904):
                        c.execute("""INSERT INTO visitas(data,hora,nome,endereco,numero,resultado,falou,territorio,visita,usuario_id,congregacao_id)
                            VALUES(?,?,'Fictício','Rua Resultado',?,'nc',0,5,1,?,1)""",(anterior.date().isoformat(),anterior.strftime("%H:%M"),str(num),uid_pub))
                req_resultados=dict(usuarios=[uid_pub],limite=4,territorio=5,horas=4)
                pre=master.post(base+"/gerar",json=req_resultados).json["listas"]
                dados={str(uid_pub):[{k:a[k] for k in ("local","origem")} for a in pre[0]["casas"]]}
                lista_r=master.post(base+"/gerar",json=dict(req_resultados,listas=dados)).json["listas"][0]
                assert master.post(base+f"/listas/{lista_r}",json={"acao":"anotar"}).status_code==200
                casas_r=next(l["casas"] for l in pub.get(base+"/minhas").json["listas"] if l["id"]==lista_r)
                for casa,res in zip(casas_r,("nc","atendeu","re")):
                    assert pub.post(base+f"/minhas/{lista_r}",json=dict(casa=casa["id"],resultado=res,quando=time.time()*1000)).status_code==201
                p.get_by_role("button",name="Gerenciar listas").click()
                card_r=p.locator("#nc-app .nc-card").filter(has_text="Ana NC").filter(has=p.locator(".nc-contagem-lista").filter(has_text="4 casas"))
                expect(card_r.locator(".nc-resultados-gestao")).to_contain_text("Não em casa 1")
                expect(card_r.locator(".nc-resultados-gestao")).to_contain_text("Atendeu 1")
                expect(card_r.locator(".nc-resultados-gestao")).to_contain_text("Revisita 1")
                expect(card_r.locator(".nc-resultados-gestao")).to_contain_text("Pendentes 1")
                card_r.get_by_text("Ver endereços e resultados",exact=True).click()
                for numero,res in zip(("901","902","903","904"),("Não em casa","Atendeu","Revisita","Pendente")):
                    expect(card_r.locator(".nc-linha").filter(has_text=numero).locator(".nc-selo")).to_have_text(res)
                pend=card_r.locator(".nc-linha").filter(has_text="904")
                editar=pend.get_by_role("button",name="Alterar Rua Resultado, 904")
                expect(editar).to_be_visible()
                assert pend.locator("select").count()==0
                for largura in (320,390,430):
                    p.set_viewport_size({"width":largura,"height":844})
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    assert editar.evaluate("(e)=>getComputedStyle(e).borderTopWidth==='0px' && e.getBoundingClientRect().width>=44")
                editar.click()
                modal=p.get_by_role("dialog",name="Alterar endereço na lista")
                expect(modal.get_by_role("button",name="Confirmar")).to_be_disabled()
                modal.get_by_role("combobox",name="Ação para o endereço").select_option("retirar")
                expect(modal.get_by_role("button",name="Confirmar")).to_be_enabled()
                modal.get_by_role("button",name="Fechar").click()
                expect(pend.locator(".nc-selo")).to_have_text("Pendente")
                p.get_by_role("button",name="Atualizar",exact=True).click()
                expect(card_r.get_by_text("Rua Resultado, 901",exact=False)).to_be_visible()
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                ctx.close();browser.close()
        finally:
            server.shutdown();thread.join(timeout=5)

        assert [l["id"] for l in lider.get(base+"/minhas").json["listas"]]==[ids_por_usuario[uid_lider]]
        assert {l["id"] for l in pub.get(base+"/minhas").json["listas"]}=={ids_por_usuario[uid_pub],lista_r}
        assert fora.get(base+"/minhas").json=={"listas":[]}
        r=enviar(admin,ids)
        assert r.status_code==200 and r.json==dict(ok=True,enviadas=0,ja_enviadas=2,sem_acesso=1,encerradas=0),r.json
        assert master.post(base+f"/listas/{ids[0]}",json={"acao":"encerrar"}).status_code==200
        assert enviar(admin,ids).json["encerradas"]==1
        assert lider.get(base+"/minhas").json=={"listas":[]}
        # Confirmação real em base isolada: somente os dois territórios solicitados.
        req_multi=dict(usuarios=[uid_pub,uid_lider],limite=10,territorio=[2,3],horas=4)
        pre=master.post(base+"/gerar",json=req_multi).json
        assert pre["total"]==4
        dados={str(l["usuario"]):[{k:a[k] for k in ("local","origem")} for a in l["casas"]] for l in pre["listas"]}
        resposta=master.post(base+"/gerar",json=dict(req_multi,listas=dados))
        assert resposta.status_code==201,resposta.json
        ids_multi=resposta.json["listas"]
        with closing(app.db()) as c:
            salvas=c.execute("SELECT territorio,local FROM nc_casas WHERE lista IN ("+",".join("?" for _ in ids_multi)+")",ids_multi).fetchall()
            assert {r["territorio"] for r in salvas}=={2,3}
            assert len(salvas)==len({r["local"] for r in salvas})==4
        print("GESTAO_NC_LOTE_E_VISOES_320_390_1024_OK")
        print("NC_MULTIPLOS_TERRITORIOS_SELECAO_REFRESH_E_SALVAR_OK")
        print("NC_GESTAO_RESULTADOS_ANTES_ENCERRAR_OK")

if __name__=="__main__":
    run()
