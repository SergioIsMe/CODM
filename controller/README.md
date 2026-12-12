# Auto-Collect v2 — Telegram controls

This component is optional and is not deployed by committing the source. The existing GitHub schedule is unchanged until the owner sets repository variable AUTO_COLLECT_CONTROLLER=true. Store authorization remains required and CODM_AUTOMATION_ALLOWED must remain enabled only with operator permission.

## Deploy
1. Create a Cloudflare Workers Free account and a D1 database named auto-collect. Apply schema.sql to it.
2. Deploy worker.js with a D1 binding named DB and cron trigger */5 * * * * (UTC).
3. Set secrets TELEGRAM_BOT_TOKEN, OWNER_ID (your private Telegram numeric ID), WEBHOOK_SECRET (random 32+ URL-safe characters), GITHUB_TOKEN (fine-grained token restricted to this repository with Actions: Read and write and Metadata: Read; no other repository permissions). Never commit these values.
4. Register the Telegram webhook at https://YOUR-WORKER.workers.dev/telegram using the official setWebhook method, passing WEBHOOK_SECRET as secret_token and allowed_updates ["message","callback_query"]. Perform this from a trusted local terminal or deployment environment, not a public log or URL. Do not paste credentials in chat.
5. Send /start to @auto_rewardbot and verify the menu works. Initial state is disabled. Check the database and scheduled trigger; no store requests are required for this check.
6. Once the controller is verified, set GitHub repository variable AUTO_COLLECT_CONTROLLER to true to disable the original scheduled claim. Confirm the new variable before enabling collection in Telegram. If the gift was already requested today, enable on the next reward day to avoid a redundant request.
7. Enable collection in the menu. GitHub's permission gate still applies. A scheduled dispatch is at most once per Kyiv calendar day, after the configured time. Time choices are 03:00–23:59. Delays can occur. A paused controller cannot cancel a job already dispatched; direct manual runs from GitHub remain separate. An ambiguous dispatch is not retried automatically.

The menu only accepts commands and button presses from the configured owner in their private chat. It stores only settings, last dispatch date and status, not message contents. Generic notifications can be disabled; the explicit Telegram-only test remains available. Reward labels use ordinary emoji until custom emoji IDs are configured. No paid service is required within provider free quotas.

## Rollback
Pause the controller, remove its cron and webhook (deleteWebhook), then remove or set AUTO_COLLECT_CONTROLLER=false to restore the original schedule if desired. Revoke unused tokens. Do not enable both schedulers simultaneously.

Deployment and real end-to-end behavior are not yet verified.
