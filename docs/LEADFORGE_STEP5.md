# LeadForge Step 5 - Contacts, signals, and suppression

**Status:** implemented and verified locally. Step 6 continues in
[`LEADFORGE_STEP6.md`](LEADFORGE_STEP6.md).

Step 5 adds the human and intent evidence layers around an account: contacts,
buying signals, suppression lists, and an enrichment action that uses the AI
client only when a key is configured. The account detail UI arrives in Step 6.

## What was built

- Manual contact create/read/update/delete APIs.
- Primary-contact handling per account.
- Manual signal create/list/delete with fingerprint deduplication.
- Workspace-scoped suppression entries by email or domain.
- `suppressed` flags on contact payloads and a suppression check endpoint.
- `POST /api/accounts/{id}/enrich`:
  - finds contacts through the structured contact prompt;
  - searches public results and asks for documented signals;
  - persists/dedupes both and records an enrichment activity.
- No fabricated contacts or signals: unavailable providers return structured
  errors and zero records.

## API surface

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/accounts/{id}/contacts` | List contacts with suppression state |
| `POST` | `/api/accounts/{id}/contacts` | Create a manual contact |
| `GET` | `/api/contacts/{id}` | Read a contact |
| `PUT` | `/api/contacts/{id}` | Update a contact |
| `DELETE` | `/api/contacts/{id}` | Delete a contact |
| `GET` | `/api/accounts/{id}/signals` | List signals |
| `POST` | `/api/accounts/{id}/signals` | Create a signal (deduplicated) |
| `DELETE` | `/api/signals/{id}` | Delete a signal |
| `GET` | `/api/suppressions` | List suppressions |
| `POST` | `/api/suppressions` | Add an email/domain suppression |
| `POST` | `/api/suppressions/check` | Check an email/domain |
| `DELETE` | `/api/suppressions/{id}` | Remove a suppression |
| `POST` | `/api/accounts/{id}/enrich` | Run contact and signal enrichment |

All item routes enforce workspace ownership. Contact email values are normalized
and validated; invalid emails are rejected. Suppression checks derive the email
domain automatically.

## Contact rules

- At least one of name, role, or email is required.
- Email is unique per account when present (case-insensitive).
- Setting `is_primary` clears the previous primary contact in that account.
- `email_status` is restricted to `verified`, `inferred`, `unverified`,
  `invalid`, or `unknown`.
- A suppression match is returned as metadata; it does not delete the contact.
  Later outreach stages must block sending when `suppressed` is true.

## Signal rules

- `signal_type` is one of `hiring`, `expansion`, `technology`, `news`,
  `procurement`, `operational`, or `other`.
- A description or evidence is required.
- Fingerprints use `type | normalized description | source URL`; duplicates
  return the existing signal.
- Freshness and type weights feed the Step 4 intent score.

## Enrichment behavior

`POST /api/accounts/{id}/enrich` respects `enable_contact_finder` and
`enable_signal_collector` from Settings. The contact prompt receives the account
description as website text. Signal collection searches public results first,
then passes them to the structured signal prompt. When no OpenAI or search
provider is configured, the response contains errors and the account is not
changed with invented data.

## Files

| File | Purpose |
|---|---|
| `enrichment.py` | Contact/signal normalization, persistence, suppression, enrichment |
| `api/contacts.py` | Contact, signal, suppression, and enrichment handlers |
| `web_app.py` | Route registration |
| `tests/test_contacts.py` | CRUD, primary contact, dedupe, suppression, isolation, fake enrichment |
| `tests/test_http.py` | Contact/signal/suppression HTTP routes |

## Verification

```text
python -m unittest discover -s tests -v
Ran 57 tests in 40.760s
OK
```

The fake-provider enrichment test verifies that contacts and signals are
persisted once, deduplicated on a second run, and that workspace isolation is
enforced. Live OpenAI enrichment remains blocked until a key is configured.

## Deferred to later stages

- Full account detail and contact/signal UI (Step 6).
- Human review of inferred emails and contact roles.
- Pitch generation and draft outreach.
- Background enrichment queues and rate limiting for large batches.
