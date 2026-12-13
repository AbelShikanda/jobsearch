# LeadForge Step 4 - Deterministic lead scoring

**Status:** implemented and verified locally. Step 5 continues in
[`LEADFORGE_STEP5.md`](LEADFORGE_STEP5.md).

Step 4 turns discovered accounts into ranked leads. Scoring is deterministic,
stored on the account, and explainable: every point has a human-readable reason.
No LLM is used to calculate the score.

## Formula

```text
lead_score = round((0.6 * fit_score) + (0.4 * intent_score))
```

The weights come from Settings (`fit_weight`, `intent_weight`) and the
qualification threshold is `45` by default. An ICP can override the threshold
with its own `qualification_threshold`. Both scores are bounded to `0-100`.

## Fit score

Fit starts at zero and adds:

- `+40` when the account matches one of the ICP categories
  (name/category/location/description text is searched case-insensitively).
- `+25` when the account matches one of the ICP locations.
- `+20` when the ICP has no categories, or `+10` when it has no locations.
- `+40` baseline when no ICP exists.
- `+10` for a website domain.
- `+10` for a description of at least 20 characters.
- Up to `+10` from discovery confidence.

An ICP disqualifier match forces fit and intent to zero and records the matching
rule. Fit is capped at 100.

## Intent score

Intent starts at zero and adds:

- Documented signals using `signal_weight_<type>` (hiring, expansion,
  technology, news, procurement, operational, other), multiplied by confidence
  and a freshness factor.
- `+15` per linked legacy job, capped at `+45`.
- Up to `+15` from the best linked legacy job score.
- The signal/job component is capped at 70, then clamped to 100.

Freshness is `1.0` for the last 14 days, `0.85` up to 30 days, `0.6` up to the
configured freshness window (default 90 days), and `0.25` after that.

## Persistence and stages

Scoring writes `fit_score`, `intent_score`, `lead_score`, JSON `reasons`, and
`updated_at`. Accounts in `discovered` or `qualified` move to `qualified` when
they meet the threshold. Later human stages (`contacted`, `replied`, `meeting`,
`won`, `lost`) are never regressed by a rescore.

## API surface

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/accounts` | List accounts with counts, reasons, and scores |
| `GET` | `/api/accounts/{id}` | Account detail with jobs, signals, contacts, campaigns |
| `POST` | `/api/accounts/{id}/score` | Score one account; optional `icp_id` |
| `POST` | `/api/accounts/score` | Score all accounts, a campaign, or explicit IDs |

`POST /api/accounts/score` accepts:

```json
{"campaign_id": "optional-id", "icp_id": "optional-id",
 "account_ids": ["optional", "ids"]}
```

With `campaign_id`, linked accounts are scored and the campaign's ICP is used
unless `icp_id` is provided.

The `/setup` page now includes a **Leads and scoring** section showing the top 20
accounts, their scores, stages, evidence counts, and the first reasons. The
**Rescore workspace** action runs the scoring endpoint and refreshes the list.

## Files

| File | Purpose |
|---|---|
| `scoring.py` | Fit/intent calculation, persistence, and account context loading |
| `api/accounts.py` | Account list/detail and scoring handlers |
| `web_app.py` | Account and scoring routes |
| `web/views/setup.js` | Leads/scoring section and rescore action |
| `web/setup.css` | Score list, score number, and four-stat layout |
| `tests/test_scoring.py` | Formula, threshold, disqualifier, persistence, isolation |
| `tests/test_http.py` | Account list and scoring endpoint |

## Verification

```text
python -m unittest discover -s tests -v
Ran 51 tests in 10.700s
OK
```

Playwright smoke test against a temporary copy of the live database:

- Imported two CSV rows, then rescored the workspace.
- **92 accounts scored; 16 qualified.**
- The first account showed `Score 65`, `Qualified`, one job evidence record, and
  reasons for category and location matches.
- No browser console errors or page errors were recorded.
- Mobile viewport has no horizontal overflow.

### Screenshots

- [Midnight leads/scoring](screenshots/step4-scoring-midnight.png)
- [Ivory leads/scoring](screenshots/step4-scoring-ivory.png)
- [Mobile leads/scoring](screenshots/step4-scoring-mobile.png)

## Deferred to later stages

- Contact finding and signal collection.
- Full lead list/detail/pipeline shell (Step 6).
- Pitch generation and draft review.
- Background scoring for very large workspaces.
