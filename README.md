# jobsearch

Python job-scraping pipeline that aggregates Kenyan job listings from multiple sources,
deduplicates them, scores/qualifies them against a resume profile, writes BI
recommendations per organization, and persists results to SQLite.

## Stack
- Python 3.14
- Playwright (headless Chromium scraping)
- pydantic (data models)
- python-dotenv (config)
- beautifulsoup4 / lxml (parsing)
- httpx / requests (HTTP clients)
- pdfplumber / pdfminer.six / python-docx (resume parsing)
- SQLite (storage)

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
```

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
