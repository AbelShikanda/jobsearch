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

## Quick start

No personal resume or profile is shipped with this project. Each user builds their
own through the web UI.

```bash
python -m venv venv
.\venv\Scripts\Activate.ps1   # Windows
pip install -r requirements.txt

cp .env.example .env
# edit .env and add your SERPER_API_KEY / BRIGHTDATA_API_KEY (optional)

.\venv\Scripts\python.exe web_app.py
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
