# LeadForge Step 1 — Foundation and AI settings

**Status:** implemented and verified locally. Step 2 continues in
[`LEADFORGE_STEP2.md`](LEADFORGE_STEP2.md).

Step 1 establishes the new application foundation without removing the legacy
job-search workflow. The old dashboard and its API remain available at `/`.
The new settings surface is at `/settings`.

## What was built

- A versioned SQLite migration layer with a pre-migration backup.
- The LeadForge domain tables: workspaces, products, ICPs, campaigns, accounts,
  contacts, signals, activities, and suppressions. A read-only `leads` view
  exposes each account as its lead; `accounts` remains the single write model.
- Additive `workspace_id` and `account_id` columns on the existing `jobs` table.
- A backward-compatible import that links legacy jobs to deduplicated accounts.
- Workspace-scoped data access helpers and a server-side ownership check.
- An OpenAI REST client with retries, timeouts, structured JSON validation,
  masked errors, and a JSONL usage log.
- Provider-ordered web search fallbacks for Serper, Bright Data, Google Places,
  and optional OpenAI web search.
- A deterministic fallback pitch builder that imports `bi_advisor.PLAYBOOK`
  directly and does not invent results.
- Global settings and secret handling: non-secret values in
  `profile/settings.json`, secrets only in `.env`.
- A new `/settings` UI in vanilla ES modules with Midnight, Ivory, and Signal
  themes, persisted before first paint.
- Loopback-only binding, exact-origin CORS, security headers, and safe static
  file serving.

## Preserved exactly

The following assets were not edited. Automated tests pin their content:

| Asset | Count / behavior | Test |
|---|---|---|
| `config.ORG_CATEGORIES` | 93 entries, SHA-256 `e4baafd7…98ed4` | `test_org_categories_unchanged` |
| `bi_advisor.PLAYBOOK` | 24 entries, SHA-256 `d72e7927…3c3d` | `test_playbook_unchanged` |
| `collectors.brightdata_maps._is_junk()` | Article/domain/name rejection behavior | `test_junk_filter_still_works` |

## Database migration

The live database was migrated from schema version 0 to version 3. Version 1
creates the foundation and backfills legacy jobs; version 2 preserves the old
`letter` -> `bi_recommendation` upgrade and legacy job indexes; version 3 adds
the read-only `leads` view over the account record.

- Backup before version 1: `backups/jobs-20261213-052233-066861.db`
- Backup before version 2: `backups/jobs-20261213-054026-949181.db`
- Backup before version 3: `backups/jobs-20261213-054647-846213.db`
- Backup row count: 190 jobs
- Post-migration row count: 190 jobs
- Accounts / leads: 90 / 90
- Jobs linked to accounts: 114
- Jobs with no company value: 76 (left unlinked rather than guessing)
- Workspaces: 1 default workspace
- `PRAGMA integrity_check`: `ok`

The migration is additive and idempotent. Re-running it does not create
duplicate accounts or rewrite job rows. New databases get the same schema
without a backup step.

### Deduplication rules

- A domain match is authoritative within a workspace.
- Without a domain, normalized business name + normalized location is used.
- Business names strip accents, punctuation, `&`, and trailing legal suffixes
  such as `ltd`, `limited`, `inc`, `plc`, and `group`.
- Locations remove `Kenya` so `Nairobi` and `Nairobi, Kenya` match.
- Unique partial indexes enforce both rules at the database level.

## Files added

| File | Purpose |
|---|---|
| `normalization.py` | Domain, name, location, email, slug, and JSON helpers |
| `migrations.py` | Schema versions 1-3, legacy-job backfill, old `letter` compatibility, and the `leads` view |
| `database.py` | Connections, backups, transactions, activity writes |
| `workspaces.py` | Default workspace and ownership resolution |
| `settings_store.py` | Settings validation, `.env` writer, masked public view |
| `llm/client.py` | OpenAI-compatible transport, retries, structured output |
| `llm/prompts.py` | Discovery, contact, signal, and pitch prompts/schemas |
| `llm/web_search.py` | Serper / Bright Data / Google Places / OpenAI search |
| `llm/fallbacks.py` | `PLAYBOOK`-backed deterministic pitch fallback |
| `api/common.py` | API errors, request context, validation helpers |
| `api/router.py` | Regex router for new API routes |
| `api/settings.py` | Settings GET/POST and LLM connection test |
| `api/workspaces.py` | Workspace list endpoint |
| `web/tokens.css` | Three complete theme token sets |
| `web/components.css` | Shared shell, cards, forms, buttons, toasts, responsive rules |
| `web/theme-boot.js` | Pre-paint theme application |
| `web/lib/dom.js` | Escaping, icons, toasts, busy states |
| `web/lib/api.js` | Fetch wrapper and workspace header |
| `web/lib/format.js` | Date, number, and text formatting |
| `web/lib/theme.js` | Theme cycling and persistence |
| `web/views/settings.js` | Settings view |
| `web/settings.html` | New settings page shell |
| `web/settings.js` | Settings entry module |
| `web/assets/leadforge-logo.svg` | Custom logo mark |
| `web/assets/favicon.svg` | Favicon |
| `tests/test_foundation.py` | Migration, normalization, settings, LLM, router tests |
| `tests/test_http.py` | Static/API, CORS, and secret-leak tests |

## Files modified

| File | Change |
|---|---|
| `config.py` | Appended LeadForge/OpenAI/provider constants; legacy values untouched |
| `models.py` | Added domain dataclasses and constants; existing `Job` unchanged |
| `storage.py` | Delegates schema creation to `database`; saves new jobs with a workspace |
| `web_app.py` | New router, settings page, static serving, CORS/security, migration startup |
| `.env.example` | Added OpenAI, Google Places, Hunter, and LeadForge defaults |
| `.gitignore` | Added `backups/` and `logs/` |

## New API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/settings/global` | Non-secret settings, masked secret status, provider status |
| `POST` | `/api/settings/global` | Save settings, replace/clear secrets |
| `POST` | `/api/settings/llm/test` | Small live OpenAI connection test |
| `GET` | `/api/workspaces` | Workspaces and current account counts |

The legacy endpoints remain unchanged: `/api/stats`, `/api/jobs`,
`/api/organizations`, `/api/reports`, `/api/report`, `/api/profile`,
`/api/flags`, `/api/run/status`, `/api/profile` (POST), `/api/resume/upload`,
`/api/action`, `/api/flags` (POST), `/api/reset-flags`, and `/api/run`.

## Settings and secret handling

- `profile/settings.json` stores non-secret settings only. It is gitignored by
  the existing `profile/*` rule.
- `.env` stores secrets. Values are written atomically and existing comments and
  unrelated keys are preserved.
- `GET /api/settings/global` returns `configured`, a masked preview, and the
  environment variable name. It never returns the value.
- Saving a blank secret keeps the existing value. Clearing a secret removes its
  line from `.env` and clears the process environment.
- The settings UI never places a secret into an input value or HTML.

## AI behavior

- Primary provider: OpenAI-compatible REST via `requests`.
- Defaults: `gpt-4o` for discovery, `gpt-4o-mini` for pitch and enrichment.
- Timeouts and retries are configurable (1–180 seconds, 0–5 retries).
- Structured calls request JSON Schema mode and fall back once to JSON mode.
  Returned JSON is validated locally before use.
- Auth, rate-limit, timeout, connection, and malformed-response errors are
  mapped to explicit API codes. API keys are redacted from messages.
- Usage metadata is appended to `logs/llm_usage.jsonl`; prompts, responses, and
  keys are not logged.
- If no provider is configured, discovery returns an honest empty result with
  an error. It never fabricates businesses or contacts.
- Pitch fallback uses `bi_advisor.PLAYBOOK`. It frames claims as hypotheses or
  common starting points and labels the result as a fallback.
- No email, SMS, WhatsApp, or LinkedIn message is sent in this stage.

## UI and themes

- `/` remains the legacy 8-view dashboard.
- `/settings` is the new LeadForge settings surface.
- Themes: **Midnight** (default), **Ivory** (warm editorial), **Signal**
  (high-contrast mono). The theme is stored in `localStorage` under `lf-theme`
  and applied by `theme-boot.js` before CSS paints.
- The settings page exposes OpenAI, fallback providers, fallback order,
  enrichment defaults, and a read-only workspace summary.
- Controls that would do nothing were not added. The stage note explicitly
  states that discovery/scoring/pitch execution arrives in later stages.

### Screenshots

- [Midnight](screenshots/step1-settings-midnight.png)
- [Ivory](screenshots/step1-settings-ivory.png)
- [Signal](screenshots/step1-settings-signal.png)
- [Mobile](screenshots/step1-settings-mobile.png)

## Security

- Server binds only to `127.0.0.1` or `localhost`; other hosts are rejected at
  startup.
- `Access-Control-Allow-Origin` is set only for the exact local origin. There is
  no wildcard. Cross-origin `POST` and `OPTIONS` requests are rejected.
- Static files are resolved inside `web/` and restricted by an extension
  allowlist. Path traversal and unknown extensions return 404.
- Responses include `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, a restrictive
  `Permissions-Policy`, and `Cache-Control: no-store`.
- Request bodies are limited to 2 MB and must be JSON objects.
- Errors do not include API keys or full provider payloads.

## Verification results

### Automated suite

```text
python -m unittest discover -s tests -v
Ran 33 tests in 6.743s
OK
```

Coverage includes:

- Legacy job preservation, backup creation, idempotent migration, and old
  `letter` -> `bi_recommendation` compatibility.
- Account deduplication by domain and by name + location; the `leads` view
  exposes the same account IDs and scores.
- Workspace isolation and server-side ownership rejection.
- Preserved `ORG_CATEGORIES`, `PLAYBOOK`, and `_is_junk()`.
- Settings validation, secret masking, `.env` preservation, clearing, and the
  defined precedence when a value and a clear request target the same secret.
- LLM success, retry, auth failure, timeout, unavailable state, structured
  output, invalid JSON, and no-provider search behavior.
- `PLAYBOOK`-backed fallback pitch with the five required sections and all three
  channel variants; honest empty discovery results.
- Static serving, API responses, cross-origin rejection, exact-origin CORS, and
  secret non-disclosure.

### Browser smoke test (Playwright + Chrome)

Verified against a copy of the live database:

- `/settings` renders and loads all modules.
- Provider strip shows 6 providers.
- Workspace summary shows 90 accounts.
- Midnight, Ivory, and Signal render; theme survives a reload.
- Invalid timeout shows a visible, specific validation error.
- Saving a synthetic key stores it, returns it masked, and never places it in
  the DOM or page content.
- Clearing the key disables the clear control after save.
- Fallback order reorders and persists.
- Mobile viewport (390 px) has no horizontal overflow.
- Legacy `/` still loads with its 8 navigation items.

### Live server check

`http://127.0.0.1:8000/settings` returns 200. The live API reports one
workspace with 90 accounts, and the legacy `/api/stats` endpoint still reports
190 jobs.

## Checkpoint status

| Check | Result |
|---|---|
| Database backs up before migration | Pass |
| Legacy jobs preserved | Pass (190 → 190) |
| Legacy dashboard and endpoints work | Pass |
| Workspace isolation and ownership validation | Pass |
| Settings/secrets never leak through API or DOM | Pass |
| Three themes render and persist | Pass |
| OpenAI transport retries, validates, and redacts errors | Pass with a mocked HTTP server |
| Live OpenAI connection test | **Blocked: no `OPENAI_API_KEY` is configured** |
| Live discovery-provider test | **Deferred: no provider keys configured** |

The live LLM check is intentionally blocked until the user adds a key through
`/settings`. The key must not be pasted into chat. After saving it, click
**Test connection** on `/settings`.

## Run

```powershell
.\venv\Scripts\python.exe web_app.py --port 8000
```

Open `http://127.0.0.1:8000/settings`.

## Deferred to later stages

- Full LeadForge shell and navigation promotion (Step 6).
- Campaign creation and discovery execution.
- Fit/intent scoring engine and score reasons.
- Contact finding, signal collection, and suppression checks.
- Pitch generation UI, draft review, and sending integrations.
- CSV import UI.
- Branding updates to installer shortcuts and legacy page.
