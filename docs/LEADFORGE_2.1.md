# LeadForge 2.1 — Unified Dashboard, Workspaces, Knowledge & Intelligence

LeadForge 2.1 is an incremental upgrade of the existing LeadForge implementation.
The original business logic, database, collectors, scoring, contacts, signals,
pitch drafting, suppression checks, pipeline stages, and legacy job evidence
were preserved.

## 1. Audit: legacy dashboard → unified application

The previous dashboard was a separate job-search surface with its own
navigation, run controls, settings flags, reports, and organization views. The
audit identified the following useful functionality and destinations:

| Legacy view / feature | New destination | Status |
|---|---|---|
| `/` leads list and account detail | Accounts & Results / account detail | Migrated and extended |
| `/pipeline` drag board | Sales Pipeline | Migrated |
| `/setup` products | Products & Services | Migrated, extended with benefits, target customers, industry relevance, links, pitch |
| `/setup` ICPs | Ideal Customer Profiles | Migrated |
| `/setup` campaigns and discovery | Campaigns + Discover Businesses | Migrated, extended with research jobs and review |
| `/setup` scoring/import | Scoring & Insights + Accounts & Results CSV import | Migrated |
| `/settings` AI/provider configuration | Settings → AI Configuration / Discovery Sources | Migrated |
| `/settings` sender identity | Settings → Email & Sender Identity + workspace sender identity | Migrated |
| `/settings` suppressions | Settings → Suppression Management | Migrated |
| `/settings` notifications | Settings → Notifications | Added |
| Legacy flags (`/api/flags`) | Settings → Legacy & Advanced | Preserved, now reachable from the unified app |
| Legacy profile/targeting (`/api/profile`) | Settings → Legacy & Advanced | Preserved |
| Legacy pipeline run (`/api/run`, status, logs) | Settings → Legacy & Advanced | Preserved |
| Legacy reports (`/api/reports`, `/api/report`) | Reports & Analytics | Migrated |
| Legacy job evidence and organization stats | Reports & Analytics + account detail job evidence | Preserved |
| Legacy dashboard navigation | Removed from the new shell | Retired |

The `/legacy` and `/index.html` routes remain reachable only for compatibility
with old bookmarks; no unified page links to them. The unified shell is the
single source of truth for normal operations.

## 2. Database changes

Migration 4 (`workspace_v2`) is additive. Existing accounts, contacts,
campaigns, products, ICPs, jobs, activities, and scores are untouched.

New tables:

- `workspace_documents`
- `knowledge_chunks`
- `skills`
- `research_jobs`
- `research_sources`
- `review_queue`
- `saved_views`
- `notifications`

Additive columns:

- `workspaces`: description, icon, color, sender identity, default location,
  default flag, archive timestamp.
- `products`: benefits, target customers, industry relevance, linked skills,
  linked documents, sales pitch.
- `accounts`: qualification status, private notes, archive timestamp.
- `campaigns`: summary JSON.

New indexes cover workspace + stage/score/domain/name, categories, locations,
created date, qualification state, activities by type/date, document status,
knowledge chunks, research jobs, review queue, saved views, and notifications.

## 3. Backend architecture

New API modules:

- `api/overview.py` — date-ranged KPI, sparkline, performance, distribution,
  categories, pipeline, activity, knowledge, and intelligence summaries.
- `api/search.py` — grouped global search.
- `api/skills.py` — skill CRUD.
- `api/knowledge.py` — upload, extraction status, retrieval search, capability
  matching, reprocess, delete.
- `api/intelligence.py` — research job orchestration, progress, pause/resume/
  cancel, review queue, accept/reject/duplicate/edit/request-research, promotion.
- `api/notifications.py` — topbar notifications.
- `api/system.py` — diagnostics, backups/restore, logs, legacy flags/profile/run.
- `api/accounts.py` — server-side filtering, pagination, facets, saved views,
  bulk operations, CSV export, edit, create, classification.
- `api/workspaces.py` — workspace CRUD, archive/restore, switch validation, stats.

Core services:

- `knowledge.py` — safe private file storage, PDF/DOCX/TXT/Markdown/CSV/JSON
  text extraction, deterministic summaries, paragraph chunking, lexical
  workspace-scoped retrieval grouped by document with exact matching excerpts,
  and capability matching with readable match percentages.
- `scoring.py` — deterministic scoring now optionally includes capability match
  evidence from skills and products.
- `pitching.py` / `llm/prompts.py` — pitch prompts now receive retrieved,
  workspace-scoped evidence. Drafts remain draft-only.
- `workspaces.py` — independent workspace lifecycle and statistics.
- `llm/client.py` — OpenAI-compatible client with provider selection, optional
  request throttling, and OpenCode-compatible session headers.

### OpenCode and DeepSeek V4.1 Flash

AI Configuration offers three provider presets:

- **OpenAI** — `https://api.openai.com/v1`
- **OpenCode pay-as-you-go** — `https://opencode.ai/inference/openai/v1`
- **OpenCode Go subscription** — `https://opencode.ai/inference/go/openai/v1`

Create a personal API key or service-account key in the OpenCode Console and
save it as the OpenCode API key. Use `deepseek-v4.1-flash` as the model ID.
LeadForge sends a `User-Agent` identifying itself and the required
`x-opencode-session` header. The existing OpenAI base URL and model fields can
still point at any other OpenAI-compatible gateway.

Campaign and Discover provider checkboxes include **OpenCode research**. It uses
the OpenCode plan selected in AI Configuration. Selecting only web-search
providers disables AI research for that campaign. Selecting both AI providers
uses the configured AI provider.

Reasoning models need room for hidden reasoning plus the JSON answer. The
default maximum is 8000 completion tokens; 12000 is recommended for ten-business
runs of `deepseek-v4.1-flash`. The default request timeout is 120 seconds with
one retry. A response that still hits the token ceiling reports
`LLM_TOKEN_LIMIT` instead of silently retrying and spending the same budget
twice.

Research Sources exposes each provider's configured state and lets the workspace
enable or disable search sources in the fallback list. Campaigns and Discover
keep their per-run source checkboxes. If AI research runs without a web-search
source, that is treated as a valid AI-only run rather than an extra error.

Active research progress is read back from the server when Discover is opened,
so navigating to another page and returning reattaches to the running job.
Recent completed runs with results, and failures younger than ten minutes, stay
visible there.

Only one LeadForge server may run for a profile. A second launch probes the
existing process and exits instead of binding another port. Settings -> Server
shows the active PID, address, and start time, and can restart the server
cleanly: the replacement waits for the old PID to exit and for the port to be
free before starting.

Research records never write directly into `accounts`. The worker performs
research, extraction, deduplication, workspace capability matching, scoring, and
review-queue insertion. Promotion is a separate explicit action.

## 4. Frontend architecture

The unified application is served by `web/app.html`, `web/unified-app.js`,
`web/app.css`, and `web/views/app/*.js`. It uses the existing design tokens and
themes. The legacy `web/app.js` is preserved for the unlinked compatibility
dashboard.

Route map:

- Overview: `/overview`
- Acquisition: `/campaigns`, `/discover`, `/accounts`, `/accounts/:id`, `/pipeline`, `/contacts`
- My Business: `/products`, `/skills`, `/knowledge`, `/icps`, `/workspaces`
- Intelligence: `/intelligence`, `/sources`, `/review`, `/scoring`
- Management: `/reports`, `/settings`, `/help`

The topbar contains global search (`Ctrl/Cmd + K`), workspace switcher,
notifications, theme toggle, New Campaign, and profile menu. The sidebar contains
grouped navigation, active workspace identity, theme control, and user area.

## 5. Workspace isolation

All APIs resolve a workspace from `X-Workspace-Id`, the `workspace_id` query
parameter, or the JSON body, in that order. Workspace-owned rows are re-checked
on item routes. Switching workspaces changes:

- overview metrics
- campaigns, accounts and contacts
- products, skills, and knowledge documents
- ICPs
- saved views and research history
- review queue and AI context
- reports

Archived workspaces are preserved but cannot be selected until restored. The
default workspace cannot be archived.

## 6. Verification

Run the full suite:

```bash
python -m unittest discover -s tests -v
```

New coverage is in `tests/test_upgrade.py`:

- additive schema tables
- unified shell and static assets
- workspace create/edit/switch/isolation/archive
- skills CRUD
- extended product fields
- knowledge upload, search, capability match, reprocess
- overview analytics, server-side account pagination, saved views, CSV export
- review acceptance with contacts/signals/history
- honest provider failure for research
- notifications, system information, legacy flags/profile
- workspace archive/restore and default protection

A Playwright smoke run exercised every route at desktop width with zero console
or page errors, including the three themes and grouped global search.

## 7. Deliberate constraints

- No email, SMS, WhatsApp, or LinkedIn message is sent automatically.
- Provider failures are shown; LeadForge does not invent businesses, contacts,
  experience, or qualifications.
- Uploaded files are stored under the private knowledge directory and are not
  exposed through arbitrary public paths.
- API secrets are stored in `.env`, masked in responses, and never returned.
- The legacy pipeline remains available under Settings → Legacy & Advanced
  until it is explicitly retired by the user.
