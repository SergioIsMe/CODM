# Auto-Collect — Telegram controls

The owner-only Cloudflare Worker stores settings and reserves at most one dispatch per Kyiv date in D1. It calls claim.yml after the selected collection time; that workflow runs offline tests and the browser gift workflow, using the owner's explicit adult confirmation and operator authorization. No independent GitHub cron or reminder workflow is active. The manual browser workflow shares its concurrency group with automatic browser collection. The daily gift's own already-claimed state is checked before clicking; ambiguous dispatches are not retried.

## Deploy or update
Publish worker.js in the existing Cloudflare Worker, keeping D1 binding DB, existing secrets and cron triggers unchanged. Source commits do not deploy the Worker. Keep AUTO_COLLECT_CONTROLLER=true and CODM_BROWSER_CLAIM_ALLOWED=true only while operator permission applies. Existing controller dispatch inputs remain compatible with claim.yml. Verify /start shows the new menu and the desired collection time (03:15 Kyiv if configured), with collection enabled. Do not run a second scheduler. No paid or seasonal actions are enabled.

## Pause
Turn collection off in Telegram, or set CODM_BROWSER_CLAIM_ALLOWED=false to stop live browser collection. A pause cannot cancel a job already dispatched. No credentials should be committed.
