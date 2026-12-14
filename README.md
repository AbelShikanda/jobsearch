# jobsearch → LeadForge

**[View the LeadForge product showcase →](https://abelshikanda.github.io/jobsearch/)**

[![Product showcase](https://img.shields.io/badge/product%20showcase-live-f5b83d?style=for-the-badge)](https://abelshikanda.github.io/jobsearch/)
[![Latest release](https://img.shields.io/github/v/tag/AbelShikanda/jobsearch?style=for-the-badge&label=release)](https://github.com/AbelShikanda/jobsearch/releases)

This repository is being transformed from a job-scraping pipeline into
**LeadForge 2.3.0**, an AI-assisted customer acquisition and sales-intelligence
platform. The business/account is now the primary lead; job listings are
evidence of buying intent.

The public link above is a static, client-facing product display published with
GitHub Pages. The working application still runs locally with Python and SQLite.
See [`docs/GITHUB_PAGES.md`](docs/GITHUB_PAGES.md) for the deployment workflow,
first-time setup, and how future updates are published.

Versions are automated with [`semantic-release`](https://semantic-release.gitbook.io/semantic-release/).
Every push to `master` runs the **Release and deploy** workflow: Conventional
Commits decide the next version, `config.py`, `README.md`, `site/index.html`, and
`CHANGELOG.md` are updated, a `vX.Y.Z` tag and GitHub Release are created, and
the refreshed showcase is deployed to GitHub Pages. See
[`docs/VERSIONING.md`](docs/VERSIONING.md) for commit rules and release details.

LeadForge is also an **installable PWA**. The web app serves a manifest, service
worker, and branded icons; opening it in Chrome or Edge prompts to install it to
the desktop/taskbar (or Home Screen on mobile). The installer replaces legacy
`JobSearch` shortcuts with a branded `LeadForge` launcher, and the in-app
**Settings → App & Updates** page shows install status, version history, and
user-controlled updates. When a new version is detected on startup, LeadForge
creates a notification and offers **Update app now** — nothing is applied
automatically until you choose it. See [`docs/PWA.md`](docs/PWA.md).

**LeadForge 2.3.0 is complete:** one unified dashboard now covers workspace
management, overview analytics, discovery campaigns with live research progress,
server-side account search/filtering, saved views, knowledge upload and
workspace-scoped retrieval, skills, products, ICPs, AI Intelligence, review and
promotion, reports, and organised settings. Multiple unrelated workspaces keep
their accounts, offerings, knowledge, ICPs, campaigns, reports, and AI context
isolated. The legacy job-search dashboard remains reachable at `/legacy` for
compatibility only; no unified navigation links to it. Live provider calls remain
opt-in because no keys are bundled.

- Unified dashboard: `http://127.0.0.1:8000/overview`
- Discover Businesses: `http://127.0.0.1:8000/discover`
- Accounts & Results: `http://127.0.0.1:8000/accounts`
- Knowledge Base: `http://127.0.0.1:8000/knowledge`
- AI Intelligence: `http://127.0.0.1:8000/intelligence`
- Review & Processing: `http://127.0.0.1:8000/review`
- Settings: `http://127.0.0.1:8000/settings`
- AI providers: OpenAI, OpenCode pay-as-you-go, or OpenCode Go. In Settings →
  AI Configuration, choose the preset, save an OpenCode Console key, and use
  `deepseek-v4.1-flash` as the model. OpenCode base URLs are
  `https://opencode.ai/inference/openai/v1` (pay-as-you-go) and
  `https://opencode.ai/inference/go/openai/v1` (Go).
- Legacy dashboard (compatibility only): `http://127.0.0.1:8000/legacy`
- Public product showcase: <https://abelshikanda.github.io/jobsearch/>
- GitHub Pages deployment guide: [`docs/GITHUB_PAGES.md`](docs/GITHUB_PAGES.md)
- Semantic versioning and release guide: [`docs/VERSIONING.md`](docs/VERSIONING.md)
- PWA install, icons, and update guide: [`docs/PWA.md`](docs/PWA.md)
- 2.1 migration and audit notes: [`docs/LEADFORGE_2.1.md`](docs/LEADFORGE_2.1.md)
- Previous final audit and release notes: [`docs/LEADFORGE_STEP10.md`](docs/LEADFORGE_STEP10.md)
- Step 1 notes: [`docs/LEADFORGE_STEP1.md`](docs/LEADFORGE_STEP1.md)
- Step 2 notes: [`docs/LEADFORGE_STEP2.md`](docs/LEADFORGE_STEP2.md)
- Step 3 notes: [`docs/LEADFORGE_STEP3.md`](docs/LEADFORGE_STEP3.md)
- Step 4 notes: [`docs/LEADFORGE_STEP4.md`](docs/LEADFORGE_STEP4.md)
- Step 5 notes: [`docs/LEADFORGE_STEP5.md`](docs/LEADFORGE_STEP5.md)
- Step 6 notes: [`docs/LEADFORGE_STEP6.md`](docs/LEADFORGE_STEP6.md)
- Step 7 notes: [`docs/LEADFORGE_STEP7.md`](docs/LEADFORGE_STEP7.md)
- Step 8 notes: [`docs/LEADFORGE_STEP8.md`](docs/LEADFORGE_STEP8.md)
- Step 9 notes: [`docs/LEADFORGE_STEP9.md`](docs/LEADFORGE_STEP9.md)
- Themes: Midnight (default), Ivory, Signal
- No emails, SMS, WhatsApp, or LinkedIn messages are sent automatically.

The sections below describe the legacy job-search pipeline, which is still
functional during the migration.

## Stack
- Python 3.14
- Playwright (headless Chromium scraping)
- pydantic (data models)
- python-dotenv (config)
- beautifulsoup4 / lxml (parsing)
- httpx / requests (HTTP clients)
- pdfplumber / pdfminer.six / python-docx (resume parsing)
- SQLite (storage)
- `semantic-release` (Node.js 22, release workflow only)

## Install (Windows / macOS / Linux)

No personal resume or profile is shipped with this project. Each user builds their
own through the web UI.

After downloading or cloning the project, run the installer for your OS:

| OS | Double-click / run |
|---|---|
| Windows | `install.bat` |
| macOS | `install.command` |
| Linux | `install.sh` (or `bash install.sh`) |

Or, from a terminal in the project folder: `python install.py` (use `python3` on
macOS/Linux). The installer creates the virtual environment, installs dependencies
and Chromium for the scraper, then **asks whether to create a desktop shortcut**.

The shortcut starts the server in the background, opens the browser at
`http://127.0.0.1:8000`, and **shows no command window**:

- Windows: `JobSearch.vbs` on the Desktop (uses `WScript.Shell` with a hidden window)
- macOS: `JobSearch.app` on the Desktop (AppleScript app; no Terminal window)
- Linux: `JobSearch.desktop` on the Desktop (`Terminal=false`)

To stop the hidden server, run `python stop_server.py`.

### Manual start (any OS)

```bash
python -m venv venv
# Windows: .\venv\Scripts\python.exe -m pip install -r requirements.txt
# macOS/Linux: ./venv/bin/python -m pip install -r requirements.txt
python -m playwright install chromium

cp .env.example .env
# edit .env and add your SERPER_API_KEY / BRIGHTDATA_API_KEY (optional)

# Windows: .\venv\Scripts\python.exe web_app.py --open
# macOS/Linux: ./venv/bin/python web_app.py --open
# open http://127.0.0.1:8000 and complete "Setup profile" first
# LeadForge AI settings: http://127.0.0.1:8000/settings
```

The first LeadForge startup backs up `jobs.db` to `backups/`, applies the
additive schema migration, and seeds a default workspace. Legacy jobs are kept
and linked to deduplicated accounts where a company name is available. Add
provider keys through `/settings`; they are written to `.env` and are never
returned by the API.

The setup form asks for your name, email, years of experience, target titles,
skills, summary, achievements, country/region, accepted locations and the search
terms the scraper sends out. It writes `profile/resume_profile.json` locally (gitignored)
and applies your targeting settings to every run.

You can also **upload your resume in the web UI** (Setup profile → *Already have a
resume?*). A PDF, DOCX or TXT file is parsed and the fields are filled in for you to
review and edit. Alternatively, drop your own `resume.pdf` / `resume.docx` /
`resume.txt` into the `profile/` directory and run `python parse_resume.py`.
Everything you add inside `profile/` is gitignored — the directory itself is
tracked only through `profile/.gitkeep`. A resume is optional, and an existing
user-built profile is never overwritten by a missing resume.
See `WEB_README.md` for the full UI reference.

## Pipeline stages
1. **Fetch** — BrightData Maps + Serper API collectors; Kenyan job boards via Playwright
2. **Dedupe** — fingerprint-based dedup against previously seen jobs
3. **Filter** — hard Kenya / on-site filter
4. **Score & qualify** — score against resume profile; apply threshold
5. **BI memos** — per-organization recommendations for real orgs (BrightData source)
6. **Persist & report** — save to SQLite; send report

## Config
Copy `.env.example` to `.env` and fill in your API keys. Never commit `.env`.
