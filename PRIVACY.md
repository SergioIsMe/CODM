# Auto-Collect — Privacy Policy

**Effective date: 13 December 2026**  
**Telegram bot:** @auto_rewardbot  
**Maintainer:** [SergioIsMe](https://github.com/SergioIsMe)

## 1. Purpose

Auto-Collect is an unofficial, personal project for managing eligible free gaming rewards and delivering status notifications to its configured owner. The current implementation is not a public multi-user service.

## 2. Data processed

The configured gaming Player ID, account country and store region are used to identify the owner's gaming account and request eligible rewards when the store integration is enabled. Store responses may contain account details, reward availability and transaction identifiers, which the workflow processes temporarily. The configured Telegram Chat ID and bot API token are used to send notifications. Notification content includes a generic result, reward category when available, and timestamp.

The original notification workflow does not retrieve incoming Telegram messages. If the optional Telegram control panel is deployed, the controller retrieves message and button-press updates from Telegram on a schedule; it checks the sender against the configured owner and processes supported commands, settings and time values. Other updates are ignored. The project does not intentionally retain message text or maintain a chat-message archive. It does not request gaming passwords, payment card details or payment credentials.

## 3. Purpose and sharing

The workflow uses these data to perform configured tasks, report results and diagnose failures. GitHub Actions executes the workflow; the game store operator processes reward requests; Telegram processes delivery of bot messages. If enabled, Cloudflare Workers and D1 provide the optional Telegram controller, which stores the selected schedule, notification preference, on/off state, last dispatch date and status, and a numeric Telegram update cursor for duplicate prevention. These services have their own privacy policies and retention practices. The project does not intentionally sell data or use them for advertising.

## 4. Storage and security

Account configuration and bot credentials are stored using GitHub Actions Secrets. The workflow temporarily stores store responses during execution, removes the temporary file on normal cleanup, and does not intentionally publish raw responses. Generic execution logs and summaries may be visible in the public GitHub repository and retained according to GitHub's settings. Historical upstream repository content is not affected by these safeguards. Telegram messages remain subject to Telegram's storage and deletion controls. The optional controller stores settings and dispatch state in a D1 database, not chat history. Its API credentials are stored in Worker secrets.

## 5. Control and deletion

The owner can stop the workflow, delete its GitHub Secrets, remove workflow runs where GitHub permits, revoke the bot token through BotFather, delete Telegram messages, and, if the optional controller is deployed, stop the scheduled controller, remove any legacy webhook, Worker secrets and its database. Deletion from this project does not necessarily remove copies retained by third-party providers.

## 6. Contact and changes

For questions about this project, contact the maintainer through the [GitHub profile](https://github.com/SergioIsMe). Do not post account identifiers, tokens, passwords or other private data in public issues. This policy will be updated if the project's data processing or functionality changes.

Auto-Collect is not affiliated with or endorsed by Activision, Coda Payments, Telegram or GitHub.
