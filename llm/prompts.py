"""Prompt and JSON-schema definitions for LeadForge's AI features.

Prompts are intentionally explicit that unknown values must remain empty.
The model is never asked to invent a business, a contact, a signal, or a
customer result.
"""
from __future__ import annotations

import json

SYSTEM_JSON = (
    "You are LeadForge's business research engine. You return only valid JSON "
    "matching the requested schema. Never invent a business, person, email "
    "address, phone number, statistic, customer, testimonial, or result. If a "
    "value is unknown, use an empty string or an empty list. Prefer verified, "
    "publicly available information and include source URLs when available. "
    "Do not include markdown fences or commentary outside the JSON object."
)

DISCOVERY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["businesses"],
    "properties": {
        "businesses": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "name", "website", "industry", "location", "description",
                    "evidence_urls", "confidence",
                ],
                "properties": {
                    "name": {"type": "string"},
                    "website": {"type": "string"},
                    "industry": {"type": "string"},
                    "location": {"type": "string"},
                    "description": {"type": "string"},
                    "evidence_urls": {
                        "type": "array",
                        "items": {"type": "string"},
                    },
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
        },
    },
}

CONTACT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["contacts"],
    "properties": {
        "contacts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "name", "role", "email", "email_status", "phone",
                    "whatsapp", "linkedin_url", "source", "confidence",
                ],
                "properties": {
                    "name": {"type": "string"},
                    "role": {"type": "string"},
                    "email": {"type": "string"},
                    "email_status": {
                        "type": "string",
                        "enum": ["verified", "inferred", "unverified", "invalid", "unknown"],
                    },
                    "phone": {"type": "string"},
                    "whatsapp": {"type": "string"},
                    "linkedin_url": {"type": "string"},
                    "source": {"type": "string"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
        },
    },
}

SIGNAL_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["signals"],
    "properties": {
        "signals": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "signal_type", "description", "evidence", "source_url",
                    "observed_at", "confidence",
                ],
                "properties": {
                    "signal_type": {
                        "type": "string",
                        "enum": [
                            "hiring", "expansion", "technology", "news",
                            "procurement", "operational", "other",
                        ],
                    },
                    "description": {"type": "string"},
                    "evidence": {"type": "string"},
                    "source_url": {"type": "string"},
                    "observed_at": {"type": "string"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
            },
        },
    },
}

PITCH_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "style", "subject", "email_body", "sms", "whatsapp", "linkedin",
        "evidence_used",
    ],
    "properties": {
        "style": {"type": "string", "enum": ["product_offer", "custom_build"]},
        "subject": {"type": "string"},
        "email_body": {"type": "string"},
        "sms": {"type": "string"},
        "whatsapp": {"type": "string"},
        "linkedin": {"type": "string"},
        "evidence_used": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
}


def discovery_prompt(
    *,
    categories: list[str],
    locations: list[str],
    icp: dict | None,
    exclusions: list[str] | None,
    count: int,
) -> str:
    return (
        "Find real businesses that match the following target profile. Only "
        "return businesses you can support with at least one public source URL. "
        "Do not return directories, category pages, articles, or fabricated "
        "companies.\n\n"
        f"Categories: {json.dumps(categories, ensure_ascii=False)}\n"
        f"Locations: {json.dumps(locations, ensure_ascii=False)}\n"
        f"ICP: {json.dumps(icp or {}, ensure_ascii=False)}\n"
        f"Exclusions: {json.dumps(exclusions or [], ensure_ascii=False)}\n"
        f"Desired count: {int(count)}\n\n"
        "Return the JSON object described by the schema. Use an empty string "
        "for unknown values and an empty list for unknown evidence."
    )


def contact_prompt(*, account: dict, website_text: str = "") -> str:
    return (
        "Research publicly available decision-makers for this business. Only "
        "include people and contact details you can support with a public "
        "source. Never guess an email address and label it verified. If you "
        "infer an email pattern, mark email_status as 'inferred'. If you are "
        "unsure, use 'unknown'.\n\n"
        f"Business: {json.dumps(account, ensure_ascii=False)}\n"
        f"Website text (may be empty): {website_text[:6000]}\n\n"
        "Return the JSON object described by the schema."
    )


def signal_prompt(*, account: dict, search_results: list[dict] | None = None) -> str:
    return (
        "Identify buying-intent signals for this business. A signal must be "
        "supported by a public source URL and a short evidence quote or "
        "summary. Relevant signal types are hiring, expansion, technology, "
        "news, procurement, operational, and other. Do not infer a signal from "
        "the business category alone.\n\n"
        f"Business: {json.dumps(account, ensure_ascii=False)}\n"
        f"Search results: {json.dumps(search_results or [], ensure_ascii=False)}\n\n"
        "Return the JSON object described by the schema."
    )


def pitch_prompt(
    *,
    style: str,
    account: dict,
    product: dict | None,
    signals: list[dict] | None,
    sender: dict | None,
    knowledge_context: str = "",
) -> str:
    style_text = (
        "a direct product offer for an existing product or service"
        if style == "product_offer"
        else "a custom-build proposal tailored to this specific business"
    )
    return (
        f"Write {style_text}. The email body must contain exactly five "
        "sections in this order: Hook, Identified business pain, Proposed "
        "solution, Value or proof, Clear call to action. Use only the facts "
        "provided below. Do not invent company problems, testimonials, "
        "results, statistics, or customer names. If evidence is missing, keep "
        "the claim modest and explicitly framed as a hypothesis. Keep the "
        "email under 220 words. Also produce concise SMS, WhatsApp, and "
        "LinkedIn variations.\n\n"
        f"Style: {style}\n"
        f"Business: {json.dumps(account, ensure_ascii=False)}\n"
        f"Product/service: {json.dumps(product or {}, ensure_ascii=False)}\n"
        f"Documented signals: {json.dumps(signals or [], ensure_ascii=False)}\n"
        f"Sender: {json.dumps(sender or {}, ensure_ascii=False)}\n"
        f"Workspace evidence (only use claims supported here): "
        f"{knowledge_context or 'No relevant workspace evidence was retrieved.'}\n\n"
        "Return the JSON object described by the schema."
    )
