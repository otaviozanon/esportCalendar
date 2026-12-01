# Scheduler externo (Cloudflare Worker)

Dispara `update-ics.yml` via `workflow_dispatch` a cada 10 minutos. Substitui o cron do GitHub, que atrasa 5-11h em repos de pouco tráfego.

## Setup (uma vez)

1. Crie uma conta gratuita em https://dash.cloudflare.com/sign-up.
2. Crie um **fine-grained PAT** em https://github.com/settings/personal-access-tokens/new:
   - Repository access: **Only select repositories** → `esportCalendar`
   - Permissions: **Actions → Read and write** (só isso)
   - Expiration: o máximo permitido
3. Neste diretório:

```bash
npx wrangler login
npx wrangler secret put GITHUB_TOKEN     # cole o PAT
npx wrangler secret put MANUAL_KEY       # opcional; sem ela, a URL nao dispara nada
npx wrangler deploy
```

O `deploy` registra o cron `*/10 * * * *` e imprime a URL do Worker.

## Testar

```bash
curl "https://<worker>.<seu-subdominio>.workers.dev/?key=<MANUAL_KEY>"
```

- `{"ok":true,"status":204}` → dispatch aceito pelo GitHub.
- `401`/`403` → PAT inválido, expirado ou sem `Actions: write`.

## Acompanhar

```bash
npx wrangler tail
```

O Worker só loga falhas de dispatch. O custo fica dentro do plano free (144 requisições/dia de 100k).

## Quando o PAT expirar

O GitHub responde `401` e o calendário para de atualizar. Renove o PAT e rode `npx wrangler secret put GITHUB_TOKEN` de novo.
