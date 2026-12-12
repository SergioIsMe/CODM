# CODM AUTO GIFT — personal fork

A personal adaptation of [Andres6936/CODM](https://github.com/Andres6936/CODM), with original attribution to [Nexora (sadisticblooper)](https://github.com/sadisticblooper/CODM-Daily-Claim).

## Status

Live store access is disabled by default. The upstream script uses store endpoints; their availability and permission for automated use have not been verified. Obtain written permission from the store operator before enabling live access. Never bypass CAPTCHA, access restrictions or reward limits.

## Offline checks

In GitHub, open **Actions → CODM AUTO GIFT → Run workflow**. This runs the tests without making requests to the store while live access is disabled. The tests check URL validation, daily reward eligibility and the one-reward limit. They do not verify real gift delivery.

## Configuration

Only after store authorization, configure account values in **Settings → Secrets and variables → Actions**. Repository secrets are CODM_USERNAME (your own Player ID), CODM_COUNTRY (actual account country, two uppercase letters), CODM_REGION (actual supported store region). Do not commit account identifiers or passwords. Live access requires explicit permission and the repository authorization flag; do not enable it merely to test the script.

## Schedule and privacy

06:30 UTC every day (08:30 Kyiv standard time, 09:30 Kyiv summer time if DST applies). GitHub can delay scheduled runs or disable inactive public-repository schedules. Actions uses read-only repository permissions, prevents overlapping runs, and publishes only a generic status, not raw server responses. Old upstream output and history remain unchanged. A failed claim is not retried within the same run; review manually and disable the workflow if needed. No paid purchases, game launch, or CAPTCHA handling. The actual store integration is untested.

## Original attribution

[Andres6936/CODM](https://github.com/Andres6936/CODM) and [Nexora](https://github.com/sadisticblooper/CODM-Daily-Claim). No additional license is asserted for upstream code.
