# LeadForge Step 6 - Leads shell and account detail

**Status:** implemented and verified locally. Step 7 continues in
[`LEADFORGE_STEP7.md`](LEADFORGE_STEP7.md).

Step 6 promotes the new LeadForge shell to `/` and moves the legacy job-search
dashboard to `/legacy`. The workspace now opens on a usable lead list and
account detail, with the evidence and contact/signal actions from earlier stages.

## What was built

- New `/` and `/accounts` leads shell in vanilla ES modules.
- Searchable, stage-filtered lead list with score, location, job, signal, and
  contact counts.
- Account detail:
  - lead score, fit score, intent score, stage, and deterministic reasons;
  - linked legacy job evidence with source links;
  - contacts with primary/suppressed state, add/delete, primary switching, and
    email suppression;
  - buying signals with type, evidence, source URL, and add/delete;
  - campaign memberships;
  - rescore and enrichment actions.
- Full navigation between Leads, Workspace setup, AI configuration, and the
  legacy dashboard.
- Legacy compatibility:
  - `/legacy` and `/legacy.html` serve the old dashboard;
  - `/index.html`, `/styles.css`, `/app.js`, and legacy API endpoints remain;
  - `/api/stats` still reports the original 190 jobs.
- Mobile navigation wraps instead of clipping; lead list/detail stack at narrow
  widths.
- Root URL now serves the new shell, while all legacy routes continue to work.

## Routes

| Route | Purpose |
|---|---|
| `/` | LeadForge leads workspace |
| `/accounts` | Same leads workspace (bookmark-friendly) |
| `/legacy`, `/legacy.html` | Legacy job-search dashboard |
| `/setup` | Products, ICPs, campaigns, import, scoring |
| `/settings` | AI providers and global settings |

The lead UI consumes the Step 4/5 APIs:

- `GET /api/accounts`
- `GET /api/accounts/{id}`
- `POST /api/accounts/{id}/score`
- `POST /api/accounts/{id}/enrich`
- contact, signal, and suppression routes.

## Files

| File | Purpose |
|---|---|
| `web/leadforge.html` | New shell and navigation |
| `web/leadforge.js` | Leads page entry point |
| `web/views/leads.js` | Lead list, filters, detail, contacts, signals, actions |
| `web/leads.css` | Leads list/detail/score layout |
| `web/components.css` | Mobile navigation wrapping fix |
| `web/setup.html`, `web/settings.html` | Promoted nav and `/legacy` links |
| `web_app.py` | `/` promotion and `/legacy` static route |
| `tests/test_http.py` | Root, accounts, shell, and legacy promotion checks |

## Verification

```text
python -m unittest discover -s tests -v
Ran 58 tests in 15.619s
OK
```

Playwright smoke test against a temporary copy of the live database:

- `/` opened the new leads shell with 90 accounts.
- Selected account detail loaded with score, reasons, and job evidence.
- Added a contact and a signal through the UI.
- Rescored the account (57; fit 65, intent 45).
- Ran enrichment with no provider keys; it honestly returned provider errors
  rather than inventing contacts or signals.
- `/legacy` still opened `JobSearch — Local Dashboard` with its 8 nav items.
- Ivory theme rendered; mobile viewport had no horizontal page overflow.
- No browser console errors or page errors were recorded.

### Screenshots

- [Midnight leads shell](screenshots/step6-leads-midnight.png)
- [Ivory leads shell](screenshots/step6-leads-ivory.png)
- [Mobile lead list/detail](screenshots/step6-leads-mobile.png)

## Deferred to later stages

- Pitch generation, draft review, and channel variants.
- Campaign execution/draft outreach from the lead detail.
- Account stage transitions and follow-up scheduling.
- Background enrichment/queueing and provider live-key verification.
