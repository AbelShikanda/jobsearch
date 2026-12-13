# LeadForge Step 3 - Discovery and CSV import

**Status:** implemented and verified locally. Step 4 continues in
[`LEADFORGE_STEP4.md`](LEADFORGE_STEP4.md).

Step 3 turns the workspace setup into accounts. A campaign can discover
businesses through OpenAI first and the configured provider fallbacks next. A
manual CSV import is always available, including when no provider key exists.

## What was built

- `discovery.py`: provider-ordered discovery, candidate normalization, junk
  filtering, deduplication, account upsert, campaign links, and activity records.
- OpenAI discovery through the existing structured JSON client.
- Serper, Bright Data, Google Places, and OpenAI web-search fallback support.
- Manual CSV parsing with flexible header aliases and row-level errors.
- No invented data: empty providers return structured errors instead of fake
  businesses.
- `/setup` import card with local file reading, campaign attachment, and row
  counts.
- `/setup` campaign action for running discovery with the configured providers.
- Accounts are created with `stage = discovered`, scores at `0`, source
  evidence, and reasons. Scoring is Step 4.

## API surface

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/campaigns/{id}/discover` | Run OpenAI/provider discovery and persist accounts |
| `POST` | `/api/import/csv` | Import CSV text, optionally attaching rows to a campaign |

Discovery body: `{"limit": 10}` (1-50). CSV body:
`{"csv": "name,website\nAcme,acme.co.ke", "campaign_id": "optional-id"}`.
The CSV limit is 2,000 rows or 2,000,000 characters.

## Discovery behavior

1. If an OpenAI key is configured, the structured discovery prompt is used.
2. If OpenAI is unavailable or returns no usable businesses, the campaign's
   provider list is tried, then the global fallback order from Settings.
3. Search results become lower-confidence candidates; directory/article hosts
   and list-style titles are rejected.
4. Candidates are deduplicated by domain, or by normalized name + location when
   no domain exists.
5. Existing accounts are enriched only where fields are blank.
6. A `campaign_accounts` link and an `activities` record are written.

## CSV headers

Accepted aliases are case-insensitive:

- Name: `name`, `company`, `business`, `account`, `organization`
- Website: `website`, `url`, `domain`, `site`, `web`
- Category: `category`, `industry`, `sector`
- Location: `location`, `city`, `country`, `region`
- Description: `description`, `notes`, `about`, `summary`
- Source: `source_url`, `source`, `evidence_url`

Rows without a business name are reported as errors and skipped. A missing
website is allowed; deduplication then uses the normalized name and location.

## Files

| File | Purpose |
|---|---|
| `discovery.py` | Discovery, candidate normalization, upsert, and CSV parser |
| `api/discovery.py` | Discovery and CSV API handlers |
| `web_app.py` | Route registration |
| `web/views/setup.js` | Import card and Discover campaign action |
| `web/setup.css` | File-input and import styling |
| `tests/test_discovery.py` | Engine, CSV, deduplication, and API tests |
| `tests/test_http.py` | HTTP discovery/import routes |

## Verification

```text
python -m unittest discover -s tests -v
Ran 45 tests in 8.206s
OK
```

Playwright smoke test against a temporary database:

- Created a product, ICP, and campaign.
- Loaded a CSV file through the browser file input.
- Imported two rows (2 created, 0 existing) and attached them to the campaign.
- No browser console errors or page errors were recorded.
- Setup page remains responsive at a 390px viewport.

### Screenshots

- [Midnight setup with import](screenshots/step3-setup-midnight.png)
- [Ivory setup with import](screenshots/step3-setup-ivory.png)
- [Mobile setup with import](screenshots/step3-setup-mobile.png)

## Deferred to later stages

- Fit/intent scoring and qualification (Step 4).
- Contact finding, signal collection, and suppression checks.
- Account list/detail shell and pipeline views (Step 6).
- Pitch generation and channel variants.
- Provider-specific live tests, which require keys.
- Retry/background queues for very large discovery runs.
