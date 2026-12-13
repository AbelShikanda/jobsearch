# Local Web UI

A simple browser front end for the jobsearch pipeline. No Flask, no npm, no build step —
just Python's standard library plus the packages you already installed for the scraper.

> **LeadForge Step 8:** the leads workspace at `http://127.0.0.1:8000/` now
> supports stage transitions, follow-ups, notes, an activity timeline, and
> draft-only pitch variants; configure products, ICPs, campaigns, discovery,
> imports, and scoring at `/setup`; manage AI providers at `/settings`. The
> legacy job-search dashboard described below is at `/legacy`. See
> [`docs/LEADFORGE_STEP8.md`](docs/LEADFORGE_STEP8.md).

## Run it

```bash
.\venv\Scripts\python.exe web_app.py
# then open http://127.0.0.1:8000/settings
```

Options:

```bash
.\venv\Scripts\python.exe web_app.py --port 8080 --open
```

Stop with `Ctrl+C`.

## What's in it

- **Setup profile** — shown automatically on first run. Asks for your name, email,
  years of experience, target titles, skills, summary, achievements, country/region,
  accepted locations and the search terms sent to job sources. Saves locally to
  `profile/resume_profile.json` plus targeting overrides. No personal details are shipped
  with the project; you can edit these answers any time. You can also upload a
  PDF/DOCX/TXT resume in that screen — it is parsed and prefills the same form.
- **Theme** — dark by default; use the **☀ Light / ☾ Dark** button in the top bar to
  switch. Your choice is remembered in the browser.
- **Dashboard** — totals, applied/unmarked counts, average score, source and score
  bar charts, top organizations, latest jobs.
- **Jobs** — search, source/status/score filters, sorting, score badges, match reasons,
  BI memos, apply links, and applied / ignored / rejected / clear actions written
  straight back to `jobs.db`.
- **Organizations** — grouped companies with their BI improvement memos.
- **Reports** — browse and copy generated `reports/*.txt` files.
- **Profile** — the resume profile and targeting config used for scoring.
- **Flags & settings** — every flag from `config.py` (booleans, numbers, lists,
  secrets) with its current value. Save as defaults to `profile/web_overrides.json`, or
  reset to the `config.py` defaults. Secrets are never written here (they stay in `.env`).
- **Run pipeline** — a complete run form:

  - *Search message*: job search terms, region, country, accepted locations
  - *Sources*: Serper / Bright Data / job-board toggles, term limits, locations,
    radius, organization categories
  - *Qualification*: threshold, minimum salary, scoring weights, blacklists
  - *AI & output*: LLM memo/letter flags and models
  - *Run options*: re-parse resume, dry run, save settings as defaults

  A live console streams the pipeline's output. Run flags are passed to the pipeline
  without editing `config.py`.

## Files

| File | Purpose |
|---|---|
| `install.py` | Cross-platform installer with desktop-shortcut prompt |
| `install.bat` / `install.command` / `install.sh` | Double-click installers for Windows / macOS / Linux |
| `stop_server.py` | Stops the background server started by the shortcut |
| `web_app.py` | Local HTTP server + JSON API + pipeline runner |
| `web/index.html` | Single-page UI shell |
| `web/styles.css` | Styling |
| `web/app.js` | All UI logic and API calls |
| `profile/.gitkeep` | Keeps the private profile directory in git (contents are ignored) |
| `profile/resume_profile.json` | User-built profile (created by Setup / upload) |
| `profile/web_overrides.json` | Saved flag overrides (created only when you click Save) |

## API endpoints

`GET /api/stats`, `/api/jobs`, `/api/organizations`, `/api/reports`,
`/api/report?name=...`, `/api/profile`, `/api/flags`, `/api/run/status`

`POST /api/profile`, `/api/resume/upload`, `/api/action`, `/api/flags`, `/api/reset-flags`, `/api/run`

## Your data

Everything user-owned lives in `profile/`: `resume_profile.json`,
`web_overrides.json`, and any uploaded `resume.pdf/docx/txt`. That directory is
tracked only via `profile/.gitkeep`; all other contents are gitignored and will
never be committed. `jobs.db` and `reports/` also stay local. Generated reports use
whatever name/email you entered in Setup profile.
