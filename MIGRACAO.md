# Congregações separadas: migração, backup e reversão

Versão do banco: **3** (antes: 2). Tudo o que existe hoje vira da **Congregação Sarandi** (id 1).
O Master continua global (sem congregação própria) e escolhe a congregação no seletor do cabeçalho.

## O que muda
- Novo perfil **Admin** (admin local): gere usuários e convites de Dirigente/Publicador só da própria congregação. Não cria congregações, não vê outra congregação, não é global.
- Visitas, fichas, publicadores sem acesso, uniões de cards, convites e auditoria ganham `congregacao_id`. As consultas passam por views (`vivas`, `fichas_vivas`) que só enxergam a congregação do pedido; sem congregação definida, nada aparece. Triggers impedem gravar sem congregação ou trocar uma linha de congregação.
- Convite grava perfil e congregação no servidor ao ser gerado. Quem aceita só informa a senha.
- Redefinição de senha por link (30 min, uso único, só o hash fica no banco) no lugar de "trocar a senha de outra pessoa". A troca da própria senha não mudou.
- Histórico de login (data/hora de entrada e saída) a partir da implantação; "Sessão ativa" na lista de usuários.
- Lixeira da agenda (Master): restaurar ou excluir de vez, com auditoria sem dados da ficha.
- Cadastro de novas congregações fica **desligado** até `ANOTAR_CADASTRO_CONGREGACOES=1` no servidor (ligue só depois de conferir a migração).

## Como migrar (automático)
Ao subir o app novo, o primeiro acesso ao banco roda a migração (transação única). Antes de qualquer mudança, o app copia o banco para `dados.antes-v3.db` (mesma pasta do `dados.db`; a cópia mais antiga é a que vale e nunca é sobrescrita). Esse arquivo é ignorado pelo Git (`*.db`).

Conferência depois de migrar (substitua o caminho): contagens de `usuarios`, `visitas`, `acompanhamentos`, `historico`, `transferencias`, `acessos`, `unioes`, `correcoes`, `auditoria`, `convites`, `publicadores` devem ser iguais às do backup; `PRAGMA user_version` = 3; `SELECT COUNT(*) FROM visitas WHERE congregacao_id IS NOT 1` = 0. O teste `test_app.py` faz essa conferência numa cópia fictícia.

## Backup manual extra (recomendado antes de publicar no VPS)
```powershell
Copy-Item dados.db dados.manual-antes-v3.db
```
No VPS (Linux): `cp dados.db dados.manual-antes-v3.db` com o serviço parado.

## Reversão
1. Parar o app.
2. Restaurar o backup: `dados.antes-v3.db` (ou o manual) por cima de `dados.db`.
3. Voltar o código: `git revert` do commit desta mudança (ou `git checkout <commit anterior> -- app.py static/`).
4. Subir o app antigo. Tudo o que foi feito **depois** da migração (convites, visitas novas, lixeira) fica só no banco novo: se precisar mantê-lo, exporte antes de restaurar.

## Lixeira: retenção sugerida
Sugestão: excluir de vez o que passar de **90 dias** na lixeira. Não há exclusão automática; só o Master global exclui, com confirmação.

## Pontos em aberto
- Rodar a migração numa cópia do banco **real do VPS** antes de publicar (a cópia do banco local tinha só 4 contas e nenhum registro).
- Decidir a data de ligar o cadastro de congregações e o prazo de retenção da lixeira.
- O Master vê uma congregação por vez (seletor); relatórios/exportações de várias congregações juntas não existem.
