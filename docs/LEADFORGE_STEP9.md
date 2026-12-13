# LeadForge Step 9 - Pipeline board

**Status:** implemented and verified locally. Step 10 is the final
hardening/release pass.

Step 9 adds a pipeline board at `/pipeline`. Leads are grouped by stage and can
be moved with drag-and-drop or opened for the full evidence/detail view. Every
move uses the Step 8 stage endpoint, so suppression gates and activity logging
still apply.

## What was built

- `/pipeline` page in the LeadForge shell.
- Seven stage columns: discovered, qualified, contacted, replied, meeting, won,
  lost.
- Lead cards with score, domain, location, contact/signal counts, and next
  follow-up.
- Drag-and-drop between columns, with server-side stage validation.
- Click-through to the full lead detail (`/#account-id`).
- Pipeline stats: leads, qualified, in conversation, won.
- Horizontal board scrolling on desktop and narrow columns on mobile.
- Pipeline navigation added to Leads, Workspace setup, and AI configuration.

## Behavior

- Dropping a card calls `POST /api/accounts/{id}/stage`.
- If a contact at the account is suppressed, the API returns `409 SUPPRESSED`;
  the board shows the error toast and leaves the data unchanged.
- A successful move reloads the board and records a `stage_change` activity.
- The board is a view over `/api/accounts`; no duplicate pipeline table exists.

## Files

| File | Purpose |
|---|---|
| `web/pipeline.html` | Pipeline shell and navigation |
| `web/pipeline.js` | Page entry point |
| `web/views/pipeline.js` | Board grouping, drag/drop, and data loading |
| `web/pipeline.css` | Board, column, and card styling |
| `web_app.py` | `/pipeline` static routes |
| `web/leadforge.html`, `web/setup.html`, `web/settings.html` | Pipeline nav links |
| `tests/test_http.py` | `/pipeline` static checks |

## Verification

```text
python -m unittest discover -s tests -v
Ran 68 tests in 12.984s
OK
```

Playwright smoke test against a temporary copy of the live database:

- `/pipeline` rendered 7 columns and 90 lead cards.
- Dragging a discovered card to Qualified called the stage endpoint and showed
  `Moved to Qualified.`
- The board re-rendered after the move.
- Mobile pipeline viewport had no horizontal page overflow; the board itself
  scrolls horizontally.
- No browser console errors or page errors were recorded.
- `/legacy` still opens the original dashboard.

### Screenshots

- [Midnight pipeline board](screenshots/step9-pipeline-midnight.png)
- [Mobile pipeline board](screenshots/step9-pipeline-mobile.png)

## Deferred to later stages

- Final hardening, live-key checks, and release notes (Step 10).
- Board filtering by campaign or owner.
- Bulk stage updates.
- Reminder notifications for follow-up dates.
- Sending integrations; the product remains draft-only.
