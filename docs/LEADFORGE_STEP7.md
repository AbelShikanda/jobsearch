# LeadForge Step 7 - Pitch drafts

**Status:** implemented and verified locally. Step 8 continues in
[`LEADFORGE_STEP8.md`](LEADFORGE_STEP8.md).

Step 7 adds draft-only pitch generation to the lead detail. OpenAI is the primary
writer; if no key is configured or its output is missing a required part, the
deterministic `bi_advisor.PLAYBOOK` fallback produces the same five-section
structure. No message is sent from this stage.

## What was built

- `pitching.py`: prompt/structured generation, validation, PLAYBOOK fallback,
  activity persistence, and draft retrieval.
- Product Offer and Custom Build styles.
- Five required email sections:
  1. Hook
  2. Identified business pain
  3. Proposed solution
  4. Value or proof
  5. Clear call to action
- Email subject + body, SMS, WhatsApp, and LinkedIn variants.
- Drafts saved as `activities.type = 'pitch_draft'` with structured metadata.
- Lead detail pitch card with style/product controls, generation, channel
  previews, evidence used, and copy buttons.
- Draft-only flags in both UI and API response. No send path.

## API surface

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/accounts/{id}/pitches` | Latest saved drafts for an account |
| `POST` | `/api/accounts/{id}/pitch` | Generate and persist a draft |
| `GET` | `/api/pitches/{id}` | Read one draft |

`POST /api/accounts/{id}/pitch` body:

```json
{"style": "product_offer", "product_id": "optional-product-id",
 "campaign_id": "optional-campaign-id"}
```

`style` is `product_offer` or `custom_build`. If no product is selected or
supplied, the first active workspace product is used. The response includes
`draft_only: true`.

## Generation behavior

1. If OpenAI is available, the pitch prompt and strict pitch schema are used.
2. The result is accepted only when:
   - the style matches;
   - subject, email body, SMS, WhatsApp, and LinkedIn are non-empty;
   - all five section markers are present in the email body.
3. Otherwise the deterministic fallback runs. It imports `PLAYBOOK` directly,
   frames missing evidence as a hypothesis, and never invents customers or
   results.
4. The draft is persisted as an activity with `fallback`, `provider`,
   `product_id`, `evidence_used`, and provider errors in metadata.

The lead detail displays the latest draft and saves older drafts in the activity
history. Copy buttons use the browser clipboard and never transmit content.

## Files

| File | Purpose |
|---|---|
| `pitching.py` | Generation, validation, fallback, persistence, retrieval |
| `api/pitches.py` | Pitch API handlers |
| `api/accounts.py` | Includes recent pitches in account detail |
| `web_app.py` | Pitch route registration |
| `web/views/leads.js` | Pitch form, channel previews, copy actions |
| `web/leads.css` | Pitch draft layout |
| `tests/test_pitching.py` | Valid/invalid OpenAI output, fallback, persistence, isolation |
| `tests/test_http.py` | Pitch HTTP routes and fallback |

## Verification

```text
python -m unittest discover -s tests -v
Ran 63 tests in 12.821s
OK
```

Playwright smoke test against a temporary copy of the live database:

- Generated a Custom Build draft with no OpenAI key.
- UI showed the **PLAYBOOK fallback** badge.
- All five email sections were present.
- SMS, WhatsApp, and LinkedIn cards rendered (3 channel cards).
- Draft was saved and shown on the lead detail.
- No browser console errors or page errors were recorded.

### Screenshots

- [Midnight pitch draft](screenshots/step7-pitch-midnight.png)
- [Ivory pitch draft](screenshots/step7-pitch-ivory.png)
- [Mobile pitch draft](screenshots/step7-pitch-mobile.png)

## Deferred to later stages

- Outreach activity logging and stage progression.
- Draft review/edit workflow before copy or export.
- Sending integrations (explicitly out of scope until a later stage).
- Background generation queues for large batches.
- Live OpenAI pitch verification, which needs a configured key.
