# LeadForge Step 2 - Workspace setup

**Status:** implemented and verified locally. Step 3 continues in
[`LEADFORGE_STEP3.md`](LEADFORGE_STEP3.md).

Step 2 gives the workspace a usable starting point: what the business sells, who
it should target, and which campaign will eventually run discovery. The legacy
dashboard remains at `/`; the new setup surface is at `/setup`.

## What was built

- Workspace-scoped CRUD APIs for products, ICPs, and campaigns.
- A vanilla ES-module `/setup` page using the existing LeadForge shell and all
  three themes.
- Server-side ownership checks on every item route.
- Product validation, feature lists, active/archive lifecycle, and pricing text.
- ICP category/location/signal/disqualifier lists, configurable qualification
  threshold, and one default ICP per workspace.
- Campaign ICP selection, target count, status lifecycle, and provider
  selection.
- Automatic campaign timestamps when a campaign moves to `running` or a terminal
  status.
- Safe deletion rules: products archive; running campaigns must be paused or
  cancelled before deletion.

## API surface

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/products` | List products for the current workspace |
| `POST` | `/api/products` | Create a product |
| `GET` | `/api/products/{id}` | Read one product |
| `PUT` | `/api/products/{id}` | Update a product |
| `DELETE` | `/api/products/{id}` | Archive a product |
| `GET` | `/api/icps` | List ICPs with campaign counts |
| `POST` | `/api/icps` | Create an ICP |
| `GET` | `/api/icps/{id}` | Read one ICP |
| `PUT` | `/api/icps/{id}` | Update an ICP |
| `DELETE` | `/api/icps/{id}` | Delete an ICP (campaigns keep their account links) |
| `GET` | `/api/campaigns` | List campaigns with ICP names |
| `POST` | `/api/campaigns` | Create a campaign |
| `GET` | `/api/campaigns/{id}` | Read one campaign |
| `PUT` | `/api/campaigns/{id}` | Update a campaign |
| `DELETE` | `/api/campaigns/{id}` | Delete a campaign unless it is running |

All routes resolve the workspace from `X-Workspace-Id`, the query string, or the
JSON body. Item routes use `require_workspace_entity()` before reading or
changing a record.

## Data rules

- Product and ICP names are normalized with `normalization.normalize_name()`.
- List fields accept either a JSON array or comma/newline-separated text.
- Duplicate list values are removed case-insensitively.
- ICP thresholds must be between `0` and `100`. The global default remains `45`.
- Setting an ICP as default clears the previous default in the same workspace.
- Campaign providers are limited to `openai`, `serper`, `brightdata`,
  `google_places`, and `csv`; an empty list means "use the global fallback order".
- Campaign status is one of `draft`, `running`, `paused`, `completed`, `failed`,
  or `cancelled`.
- Product deletion is an archive (`active = 0`), so historical references remain.

## Files

| File | Purpose |
|---|---|
| `api/setup.py` | Products, ICPs, campaigns handlers and validation |
| `web_app.py` | Route registration and `PUT`/`DELETE` handling |
| `web/setup.html` | Setup page shell and navigation |
| `web/setup.js` | Page entry point |
| `web/views/setup.js` | Setup UI state, forms, lists, and actions |
| `web/setup.css` | Setup-specific components |
| `web/lib/dom.js` | Added product, target, send, and edit icons |
| `web/settings.html` | Added setup navigation and Step 2 version label |
| `tests/test_setup.py` | API CRUD, ICP default, campaign lifecycle, isolation |
| `tests/test_http.py` | Setup static files and HTTP `POST`/`PUT`/`DELETE` |

## Verification

```text
python -m unittest discover -s tests -v
Ran 39 tests in 10.528s
OK
```

Playwright smoke test against a temporary copy of the live database:

- `/setup` loads with the workspace name and three setup stats.
- Product, ICP, and campaign creation all return success.
- The campaign shows its ICP, target, status, provider chip, and creation date.
- Midnight and Ivory themes render, and the theme persists.
- Mobile viewport has no horizontal overflow.
- No browser console errors or page errors were recorded.

### Screenshots

- [Midnight setup](screenshots/step2-setup-midnight.png)
- [Ivory setup](screenshots/step2-setup-ivory.png)
- [Mobile setup](screenshots/step2-setup-mobile.png)

## Deferred to later stages

- Campaign execution and account discovery.
- Fit/intent scoring and qualification.
- Contact finding, signal collection, and suppression checks.
- Pitch generation, draft review, and sending integrations.
- CSV import UI.
- Full LeadForge shell/navigation promotion (Step 6).
- Product usage links to campaigns (products are not yet attached to a campaign
  row; later scoring/pitch stages will use the active product catalog).
