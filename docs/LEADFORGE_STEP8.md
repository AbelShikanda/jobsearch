# LeadForge Step 8 - Pipeline actions and activity history

**Status:** implemented and verified locally. Step 9 continues in
[`LEADFORGE_STEP9.md`](LEADFORGE_STEP9.md).

Step 8 adds the human workflow around a scored lead: stage changes, follow-up
dates, notes, an activity timeline, and a server-side suppression gate before a
lead can move into an outreach stage. Everything remains local and draft-only.

## What was built

- Stage updates for `discovered`, `qualified`, `contacted`, `replied`, `meeting`,
  `won`, and `lost`.
- Optional note and next follow-up date on a stage change.
- Separate follow-up update endpoint.
- Note creation for calls, emails, or other context.
- Activity timeline in the lead detail:
  - stage changes;
  - follow-ups;
  - notes;
  - enrichment;
  - discovery;
  - pitch drafts.
- Suppression enforcement: moving a lead to `contacted`, `replied`, `meeting`,
  or `won` is blocked when the primary/contact email matches a workspace
  suppression. The API returns `409 SUPPRESSED` and the UI shows the form error.
- `last_touch` is updated on stage changes and manual notes.
- Account detail now includes the 30 most recent activities.

## API surface

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/accounts/{id}/activities` | Recent activity timeline |
| `POST` | `/api/accounts/{id}/activities` | Add a note/activity |
| `POST` | `/api/accounts/{id}/stage` | Change stage, note, and follow-up |
| `POST` | `/api/accounts/{id}/follow-up` | Set or clear the next follow-up |

Example stage update:

```json
{"stage": "contacted", "note": "Called the office; asked for a recap.",
 "next_follow_up": "2026-12-20"}
```

## UI

The lead detail now has:

- a **Pipeline** card with stage, next follow-up, note, and update action;
- a suppression warning when a contact at the account is suppressed;
- an **Activity** card with the timeline and an inline note form;
- stage badge and follow-up badge in the pipeline header.

## Files

| File | Purpose |
|---|---|
| `api/activities.py` | Stage, follow-up, note, and timeline handlers |
| `api/accounts.py` | Includes activities in account detail |
| `web_app.py` | Activity/stage/follow-up route registration |
| `web/views/leads.js` | Pipeline and activity UI |
| `web/leads.css` | Timeline and pipeline styling |
| `tests/test_activities.py` | Stage, follow-up, note, suppression, isolation |
| `tests/test_http.py` | Stage, activity, and suppression HTTP routes |

## Verification

```text
python -m unittest discover -s tests -v
Ran 68 tests in 12.834s
OK
```

Playwright smoke test against a temporary copy of the live database:

- Added a contact and a signal to a lead.
- Rescored the lead.
- Generated a draft-only Custom Build pitch; all five sections and 3 channel
  cards were present.
- Changed the stage to **Contacted** with a note and follow-up date.
- Added a manual note; the activity timeline grew from 3 to 4 items.
- `/legacy` still opened the JobSearch dashboard; no browser console errors.

### Screenshots

- [Midnight pipeline/activity](screenshots/step8-pipeline-midnight.png)
- [Ivory pipeline/activity](screenshots/step8-pipeline-ivory.png)
- [Mobile pipeline/activity](screenshots/step8-pipeline-mobile.png)

## Deferred to later stages

- Kanban/pipeline board (Step 9).
- Explicit send workflows (out of scope; drafts only).
- Follow-up reminders/notifications.
- Background activity processing.
