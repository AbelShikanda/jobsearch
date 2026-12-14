"""Workspace knowledge base: upload, extraction, retrieval, reprocessing."""
from __future__ import annotations

import base64
import binascii
import shutil
from pathlib import Path

import config
import knowledge
import normalization
from api.common import (
    ApiError,
    RequestContext,
    optional_str,
    require_object,
    require_str,
    require_workspace_entity,
    resolve_workspace,
)


def _document(ctx: RequestContext, document_id: str) -> dict:
    row = require_workspace_entity(ctx, "workspace_documents", document_id)
    return knowledge.document_payload(row)


def list_documents(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    category = normalization.strip_text(ctx.query_one("category"), 80)
    status = normalization.strip_text(ctx.query_one("status"), 40)
    query = normalization.strip_text(ctx.query_one("q"), 120)
    clauses = ["workspace_id = ?"]
    values: list = [workspace_id]
    if category:
        clauses.append("category = ?")
        values.append(category)
    if status:
        clauses.append("processing_status = ?")
        values.append(status)
    if query:
        clauses.append("(filename LIKE ? OR summary LIKE ? OR extracted_text LIKE ?)")
        like = f"%{query}%"
        values.extend([like, like, like])
    rows = ctx.conn.execute(
        "SELECT id, workspace_id, filename, stored_name, file_type, size_bytes, "
        "summary, category, processing_status, error, metadata, uploaded_at, "
        "updated_at FROM workspace_documents WHERE " + " AND ".join(clauses) +
        " ORDER BY uploaded_at DESC",
        values,
    ).fetchall()
    documents = [knowledge.document_payload(row) for row in rows]
    counts = {
        row["processing_status"]: row["count"]
        for row in ctx.conn.execute(
            "SELECT processing_status, COUNT(*) AS count FROM workspace_documents "
            "WHERE workspace_id = ? GROUP BY processing_status",
            (workspace_id,),
        ).fetchall()
    }
    return {
        "ok": True,
        "documents": documents,
        "counts": counts,
        "categories": [
            {"id": key, "label": label}
            for key, label in knowledge.CATEGORY_LABELS.items()
        ],
    }


def upload_document(ctx: RequestContext) -> tuple[int, dict]:
    payload = require_object(ctx.body)
    workspace_id = resolve_workspace(ctx)
    filename = require_str(payload, "filename", 255)
    content = payload.get("content")
    if not isinstance(content, str) or not content:
        raise ApiError(400, "INVALID_FIELD", "content is required (base64)",
                       {"field": "content"})
    try:
        raw = base64.b64decode(content, validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(400, "INVALID_FILE", "content is not valid base64") from None
    try:
        knowledge.validate_upload(filename, raw)
        text, file_type = knowledge.extract_text(filename, raw)
    except knowledge.KnowledgeError as exc:
        raise ApiError(400, "INVALID_FILE", str(exc)) from exc

    category = optional_str(payload, "category", "other", 80) or "other"
    if category not in knowledge.CATEGORIES:
        raise ApiError(
            400, "INVALID_FIELD",
            "category must be one of: " + ", ".join(knowledge.CATEGORIES),
            {"field": "category"},
        )
    document_id = normalization.new_id()
    now = normalization.utc_now_iso()
    try:
        storage_path = knowledge.save_file(workspace_id, document_id, filename, raw)
    except (knowledge.KnowledgeError, OSError) as exc:
        raise ApiError(500, "STORAGE_ERROR", str(exc)) from exc

    summary = knowledge.summarize(text)
    chunks = knowledge.chunk_text(text)
    metadata = {
        "chunk_count": len(chunks),
        "character_count": len(text),
        "word_count": len(text.split()),
    }
    from database import transaction

    with transaction(ctx.conn):
        ctx.conn.execute(
            "INSERT INTO workspace_documents (id, workspace_id, filename, "
            "stored_name, file_type, size_bytes, storage_path, extracted_text, "
            "summary, category, processing_status, error, metadata, uploaded_at, "
            "updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                document_id, workspace_id, knowledge.safe_filename(filename),
                knowledge.safe_filename(filename), file_type, len(raw),
                storage_path, text, summary, category, "processed", "",
                normalization.json_dumps(metadata), now, now,
            ),
        )
        for index, chunk in enumerate(chunks):
            ctx.conn.execute(
                "INSERT INTO knowledge_chunks (id, workspace_id, document_id, "
                "chunk_index, content, metadata, embedding_reference, created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    normalization.new_id(), workspace_id, document_id, index,
                    chunk,
                    normalization.json_dumps({"document_id": document_id,
                                               "chunk_index": index}),
                    "", now,
                ),
            )
    return 201, {"ok": True, "document": _document(ctx, document_id)}


def get_document(ctx: RequestContext) -> dict:
    document = _document(ctx, ctx.path_params["id"])
    row = require_workspace_entity(
        ctx, "workspace_documents", ctx.path_params["id"]
    )
    chunks = ctx.conn.execute(
        "SELECT id, chunk_index, content, metadata, created_at FROM knowledge_chunks "
        "WHERE document_id = ? AND workspace_id = ? ORDER BY chunk_index LIMIT 100",
        (row["id"], ctx.workspace_id),
    ).fetchall()
    document["extracted_text"] = row["extracted_text"]
    document["chunks"] = [dict(chunk) for chunk in chunks]
    return {"ok": True, "document": document}


def update_document(ctx: RequestContext) -> dict:
    row = require_workspace_entity(
        ctx, "workspace_documents", ctx.path_params["id"]
    )
    payload = require_object(ctx.body)
    category = optional_str(payload, "category", row["category"], 80) or "other"
    if category not in knowledge.CATEGORIES:
        raise ApiError(
            400, "INVALID_FIELD",
            "category must be one of: " + ", ".join(knowledge.CATEGORIES),
            {"field": "category"},
        )
    summary = optional_str(payload, "summary", row["summary"], 2000)
    ctx.conn.execute(
        "UPDATE workspace_documents SET category = ?, summary = ?, updated_at = ? "
        "WHERE id = ? AND workspace_id = ?",
        (category, summary, normalization.utc_now_iso(), row["id"],
         ctx.workspace_id),
    )
    return {"ok": True, "document": _document(ctx, row["id"])}


def delete_document(ctx: RequestContext) -> dict:
    row = require_workspace_entity(
        ctx, "workspace_documents", ctx.path_params["id"]
    )
    ctx.conn.execute(
        "DELETE FROM workspace_documents WHERE id = ? AND workspace_id = ?",
        (row["id"], ctx.workspace_id),
    )
    try:
        folder = (knowledge.document_root().resolve() /
                  str(ctx.workspace_id) / str(row["id"])).resolve()
        if folder.is_relative_to(knowledge.document_root().resolve()):
            shutil.rmtree(folder, ignore_errors=True)
    except OSError:
        pass
    return {"ok": True, "deleted": row["id"]}


def reprocess_document(ctx: RequestContext) -> dict:
    resolve_workspace(ctx)
    try:
        document = knowledge.process_document(
            ctx.conn, ctx.workspace_id, ctx.path_params["id"]
        )
    except knowledge.KnowledgeError as exc:
        raise ApiError(400, "REPROCESS_FAILED", str(exc)) from exc
    return {"ok": True, "document": knowledge.document_payload(document)}


def search_documents(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    query = normalization.strip_text(
        ctx.query_one("q") or ctx.query_one("query"), 300
    )
    if not query:
        return {"ok": True, "results": [], "query": ""}
    try:
        limit = int(ctx.query_one("limit", "10"))
    except ValueError:
        limit = 10
    results = knowledge.search_documents(
        ctx.conn, workspace_id, query, limit=max(1, min(limit, 30))
    )
    return {"ok": True, "results": results, "query": query}


def capabilities(ctx: RequestContext) -> dict:
    workspace_id = resolve_workspace(ctx)
    text = normalization.strip_text(
        ctx.query_one("q") or ctx.query_one("text"), 2000
    )
    if not text:
        raise ApiError(400, "MISSING_FIELD", "q is required", {"field": "q"})
    return {
        "ok": True,
        "workspace_id": workspace_id,
        **knowledge.match_capabilities(ctx.conn, workspace_id, text),
    }
