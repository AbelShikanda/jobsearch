"""Deterministic fallbacks for AI-dependent features.

The sector playbook is imported directly from ``bi_advisor.PLAYBOOK`` so its
content is never copied or silently modified.  Fallbacks are allowed to be
less specific, but they must never invent a company fact or result.
"""
from __future__ import annotations

from bi_advisor import PLAYBOOK

GENERIC_PLAYBOOK = {
    "pain": "manual record-keeping and limited visibility across day-to-day operations",
    "data": [
        "Daily transactions reconciled by shift",
        "Customer requests and their resolution time",
        "Supplier price history for the top inputs",
    ],
    "bi": [
        "Daily operations dashboard covering revenue, volume, and top items",
        "Supplier price tracker that flags unusual changes",
        "Inbound order or enquiry pipeline with a clear owner",
    ],
    "quick": "a focused operations dashboard built on the data already available",
}


def playbook_for(category: str) -> dict | None:
    key = (category or "").strip().lower()
    if not key:
        return None
    if key in PLAYBOOK:
        return PLAYBOOK[key]
    for name, entry in PLAYBOOK.items():
        if name in key or key in name:
            return entry
    return None


def _field(obj, name: str, default=""):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def fallback_pitch(
    *,
    style: str = "product_offer",
    account=None,
    product=None,
    signals: list | None = None,
    sender: dict | None = None,
) -> dict:
    """Build a five-section pitch without an LLM.

    Claims are deliberately framed as hypotheses or common starting points.
    The function does not invent evidence, customers, or results.
    """
    style = "custom_build" if style == "custom_build" else "product_offer"
    name = _field(account, "name", "your business") or "your business"
    category = _field(account, "category", "")
    location = _field(account, "location", "")
    playbook = playbook_for(category) or GENERIC_PLAYBOOK

    product_name = _field(product, "name", "")
    product_description = _field(product, "description", "")
    evidence: list[str] = []
    for signal in signals or []:
        description = _field(signal, "description", "")
        if description:
            evidence.append(description.strip())
    evidence = evidence[:3]

    if style == "product_offer":
        solution = (
            f"{product_name}: {product_description}".strip(": ")
            if product_name
            else f"a focused solution for {playbook['bi'][0]}"
        )
        hook = (
            f"I am reaching out because {name} operates in {category or 'a sector'} "
            f"where {playbook['pain']} is a common operational constraint."
        )
    else:
        solution = (
            f"a tailored build around your current workflow, starting with "
            f"{playbook['bi'][0]}"
        )
        hook = (
            f"I noticed {name} is active in {category or 'its market'}"
            + (f" around {location}" if location else "")
            + ", and I have been looking at how businesses in this sector manage "
            f"{playbook['pain']}."
        )

    evidence_text = (
        "; ".join(evidence)
        if evidence
        else "No verified buying signal is recorded yet, so this is a hypothesis "
             "to validate in a short conversation."
    )

    email_body = (
        f"Hook: {hook}\n\n"
        f"Identified business pain: The playbook for this sector points to "
        f"{playbook['pain']}. We would confirm whether this is a real constraint "
        f"for {name} before proposing scope.\n\n"
        f"Proposed solution: {solution}.\n\n"
        f"Value or proof: A typical starting point for a similar business is "
        f"{playbook['quick']}. We would measure your baseline first and agree a "
        f"realistic target rather than promise a number up front. Evidence on "
        f"record: {evidence_text}\n\n"
        f"Clear call to action: Would a 20-minute call next week be useful to "
        f"validate the problem and decide whether a first step is worth pursuing?"
    )

    sender_name = (sender or {}).get("name") or "The LeadForge user"
    subject = (
        f"{product_name} for {name}" if product_name
        else f"A practical next step for {name}"
    )
    sms = (
        f"Hi, I'm {sender_name}. I work with {category or 'local'} businesses on "
        f"{playbook['pain'].split(',')[0]}. Would a short call be useful?"
    )
    whatsapp = (
        f"Hi, I'm {sender_name}. I am researching how {name} handles "
        f"{playbook['pain']}. If it is useful, I can share one practical idea for "
        f"{playbook['bi'][0]}. Would you be open to a brief chat?"
    )
    linkedin = (
        f"Hi — I work on {playbook['bi'][0]} for {category or 'growing'} "
        f"businesses. I would value a short conversation about how {name} "
        f"currently handles this. Open to connecting?"
    )

    return {
        "style": style,
        "subject": subject[:160],
        "email_body": email_body,
        "sms": sms[:320],
        "whatsapp": whatsapp[:600],
        "linkedin": linkedin[:500],
        "evidence_used": evidence,
        "fallback": True,
    }


def discovery_unavailable_message(providers: list[str] | None = None) -> str:
    names = ", ".join(providers or []) or "none"
    return (
        "No discovery provider is configured. Add an OpenAI, Serper, Bright Data, "
        f"or Google Places key in Settings, or import a CSV. Configured providers: {names}."
    )


def empty_discovery_result(reason: str) -> dict:
    """Return an honest empty result instead of fabricated businesses."""
    return {"businesses": [], "error": reason, "fallback": True}
