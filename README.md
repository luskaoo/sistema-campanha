# Anotar

```
pip install -r requirements.txt
python app.py master   # cria o primeiro Master
python app.py          # http://localhost:5000
python test_app.py     # testes
```

## Variáveis de ambiente

| Variável | Para quê |
|---|---|
| `ANOTAR_PUBLIC_URL` | Endereço público usado no link de convite. Em produção: `https://anotar.fgc.app.br`. Sem ela (no PC), o link usa o endereço aberto no navegador. |
| `DB_PATH` | Caminho do banco. Padrão: `dados.db` na pasta do app. |
| `ANOTAR_CADASTRO_CONGREGACOES` | `1` libera o cadastro de novas congregações (só o Master). Padrão: desligado. Migração, backup e reversão: ver `MIGRACAO.md`. |

Na VPS, defina no serviço que roda o app (exemplo com systemd) e reinicie:

```
[Service]
Environment=ANOTAR_PUBLIC_URL=https://anotar.fgc.app.br
```
