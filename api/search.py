"""Grouped global search across workspace entities."""
from __future__ import annotations

import normalization
from api.common import RequestContext, resolve_workspace


def _like(value: str) -> str:
    return f"%{value}%"


def global_search(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    query = normalization.strip_text(ctx.query_one("q"), 120)
    if len(query) < 2:
        return {"ok": True, "query": query, "groups": [], "total": 0}
    like = _like(query)
    limit = 6

    accounts = []
    for row in ctx.conn.execute(
        "SELECT id, name, domain, category, location, lead_score, stage "
        "FROM accounts WHERE workspace_id = ? AND archived_at IS NULL AND "
        "(name LIKE ? OR domain LIKE ? OR category LIKE ? OR location LIKE ?) "
        "ORDER BY lead_score DESC, name COLLATE NOCASE LIMIT ?",
        (workspace_id, like, like, like, like, limit),
    ).fetchall():
        accounts.append({
            "id": row["id"], "title": row["name"], "subtitle": " · ".join(
                part for part in (row["domain"], row["category"], row["location"])
                if part
            ),
            "meta": f"Score {row['lead_score']} · {row['stage']}",
            "href": f"/accounts/{row['id']}",
        })

    contacts = []
    for row in ctx.conn.execute(
        "SELECT c.id, c.name, c.email, c.role, c.account_id, a.name AS account_name "
        "FROM contacts c JOIN accounts a ON a.id = c.account_id "
        "WHERE c.workspace_id = ? AND (c.name LIKE ? OR c.email LIKE ? "
        "OR c.role LIKE ? OR a.name LIKE ?) "
        "ORDER BY c.is_primary DESC, c.name COLLATE NOCASE LIMIT ?",
        (workspace_id, like, like, like, like, limit),
    ).fetchall():
        contacts.append({
            "id": row["id"],
            "title": row["name"] or row["email"] or "Unnamed contact",
            "subtitle": " · ".join(part for part in
                                   (row["role"], row["account_name"], row["email"])
                                   if part),
            "meta": "Contact",
            "href": f"/accounts/{row['account_id']}#contacts",
        })

    campaigns = [
        {
            "id": row["id"], "title": row["name"],
            "subtitle": " · ".join(part for part in
                                   (row["icp_name"], row["status"]) if part),
            "meta": "Campaign", "href": f"/campaigns?campaign={row['id']}",
        }
        for row in ctx.conn.execute(
            "SELECT c.id, c.name, c.status, i.name AS icp_name FROM campaigns c "
            "LEFT JOIN icps i ON i.id = c.icp_id WHERE c.workspace_id = ? "
            "AND (c.name LIKE ? OR i.name LIKE ?) "
            "ORDER BY c.created_at DESC LIMIT ?",
            (workspace_id, like, like, limit),
        ).fetchall()
    ]

    products = [
        {
            "id": row["id"], "title": row["name"],
            "subtitle": " · ".join(part for part in
                                   (row["type"], row["pricing"]) if part),
            "meta": "Product / service", "href": f"/products?product={row['id']}",
        }
        for row in ctx.conn.execute(
            "SELECT id, name, type, pricing FROM products WHERE workspace_id = ? "
            "AND active = 1 AND (name LIKE ? OR description LIKE ? "
            "OR target_customers LIKE ?) "
            "ORDER BY name COLLATE NOCASE LIMIT ?",
            (workspace_id, like, like, like, limit),
        ).fetchall()
    ]

    skills = [
        {
            "id": row["id"], "title": row["name"],
            "subtitle": " · ".join(part for part in
                                   (row["category"], row["proficiency"]) if part),
            "meta": "Skill", "href": f"/skills?skill={row['id']}",
        }
        for row in ctx.conn.execute(
            "SELECT id, name, category, proficiency FROM skills "
            "WHERE workspace_id = ? AND active = 1 AND (name LIKE ? "
            "OR category LIKE ? OR description LIKE ? OR capabilities LIKE ?) "
            "ORDER BY name COLLATE NOCASE LIMIT ?",
            (workspace_id, like, like, like, like, limit),
        ).fetchall()
    ]

    documents = [
        {
            "id": row["id"], "title": row["filename"],
            "subtitle": " · ".join(part for part in
                                   (row["category"], row["processing_status"],
                                    row["file_type"]) if part),
            "meta": "Knowledge document",
            "href": f"/knowledge?document={row['id']}",
        }
        for row in ctx.conn.execute(
            "SELECT id, filename, category, processing_status, file_type "
            "FROM workspace_documents WHERE workspace_id = ? "
            "AND (filename LIKE ? OR summary LIKE ? OR extracted_text LIKE ?) "
            "ORDER BY uploaded_at DESC LIMIT ?",
            (workspace_id, like, like, like, limit),
        ).fetchall()
    ]

    groups = [
        {"key": "accounts", "label": "Accounts & businesses", "items": accounts},
        {"key": "contacts", "label": "Contacts", "items": contacts},
        {"key": "campaigns", "label": "Campaigns", "items": campaigns},
        {"key": "products", "label": "Products & services", "items": products},
        {"key": "skills", "label": "Skills", "items": skills},
        {"key": "documents", "label": "Knowledge documents", "items": documents},
    ]
    groups = [group for group in groups if group["items"]]
    total = sum(len(group["items"]) for group in groups)
    return {
        "ok": True,
        "query": query,
        "workspace_id": workspace_id,
        "groups": groups,
        "total": total,
    }
