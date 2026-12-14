"""Workspace knowledge extraction, chunking, and retrieval.

Documents are stored under ``data/knowledge/<workspace>/<document>/``.  The
database keeps metadata, the extracted text, compact summaries, and paragraph
sized chunks.  Retrieval is deliberately lexical and workspace-scoped: no
document from another workspace can leak into a prompt or a review result.
"""
from __future__ import annotations

import io
import json
import re
from pathlib import Path

import config
import normalization

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".markdown", ".csv", ".json"}
MAX_TEXT_CHARS = 2_000_000
CHUNK_SIZE = 1200
CHUNK_OVERLAP = 180

CATEGORIES = (
    "professional_profile",
    "work_experience",
    "technical_capabilities",
    "certifications",
    "projects",
    "case_studies",
    "business_information",
    "product_documentation",
    "service_documentation",
    "other",
)

CATEGORY_LABELS = {
    "professional_profile": "Professional Profile",
    "work_experience": "Work Experience",
    "technical_capabilities": "Technical Capabilities",
    "certifications": "Certifications",
    "projects": "Projects",
    "case_studies": "Case Studies",
    "business_information": "Business Information",
    "product_documentation": "Product Documentation",
    "service_documentation": "Service Documentation",
    "other": "Other",
}

_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "your", "you",
    "our", "are", "was", "were", "will", "have", "has", "had", "not", "but",
    "can", "all", "any", "into", "their", "they", "them", "its", "who",
    "what", "when", "where", "how", "why", "also", "more", "than", "then",
    "there", "these", "those", "been", "being", "about", "after", "before",
    "over", "under", "within", "without", "using", "used", "use", "per",
}


class KnowledgeError(ValueError):
    pass


def safe_filename(filename: str) -> str:
    name = Path(str(filename or "")).name
    name = re.sub(r"[\x00-\x1f<>:\"/\\|?*]+", "-", name).strip(" .")
    if not name:
        raise KnowledgeError("A valid file name is required")
    return name[:180]


def file_extension(filename: str) -> str:
    return Path(str(filename or "")).suffix.lower()


def validate_upload(filename: str, raw: bytes) -> str:
    ext = file_extension(filename)
    if ext not in ALLOWED_EXTENSIONS:
        raise KnowledgeError(
            "Unsupported file type. Upload PDF, DOCX, TXT, Markdown, CSV, or JSON."
        )
    if not raw:
        raise KnowledgeError("The uploaded file is empty")
    if len(raw) > config.MAX_UPLOAD_BYTES:
        raise KnowledgeError(
            f"File is too large. Maximum size is {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
        )
    return ext


def extract_text(filename: str, raw: bytes) -> tuple[str, str]:
    """Return ``(text, file_type)`` for a supported document."""
    ext = validate_upload(filename, raw)
    try:
        if ext == ".pdf":
            import pdfplumber

            parts: list[str] = []
            with pdfplumber.open(io.BytesIO(raw)) as pdf:
                for page in pdf.pages[:400]:
                    parts.append(page.extract_text() or "")
            text = "\n".join(parts)
        elif ext == ".docx":
            import docx

            document = docx.Document(io.BytesIO(raw))
            parts = [p.text for p in document.paragraphs]
            for table in document.tables:
                for row in table.rows:
                    parts.append(" | ".join(cell.text for cell in row.cells))
            text = "\n".join(parts)
        else:
            text = raw.decode("utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001 - adapters differ by library version
        raise KnowledgeError(f"Could not extract text: {exc}") from exc

    text = re.sub(r"\r\n?", "\n", text or "")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{4,}", "\n\n\n", text).strip()
    if not text:
        raise KnowledgeError("No readable text was found in this document")
    return text[:MAX_TEXT_CHARS], ext.lstrip(".")


def summarize(text: str, max_chars: int = 520) -> str:
    """A deterministic extractive summary; no model call is required."""
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    if not cleaned:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    picked: list[str] = []
    length = 0
    for sentence in sentences:
        sentence = sentence.strip()
        if len(sentence) < 18:
            continue
        if length + len(sentence) > max_chars and picked:
            break
        picked.append(sentence)
        length += len(sentence) + 1
        if length >= max_chars * 0.7:
            break
    summary = " ".join(picked) or cleaned
    return summary[:max_chars].rstrip()


def chunk_text(text: str, size: int = CHUNK_SIZE,
               overlap: int = CHUNK_OVERLAP) -> list[str]:
    cleaned = re.sub(r"\r\n?", "\n", text or "").strip()
    if not cleaned:
        return []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", cleaned) if p.strip()]
    chunks: list[str] = []
    buffer = ""
    for paragraph in paragraphs:
        if len(paragraph) > size:
            if buffer.strip():
                chunks.append(buffer.strip())
                buffer = ""
            start = 0
            while start < len(paragraph):
                end = min(start + size, len(paragraph))
                chunks.append(paragraph[start:end].strip())
                if end >= len(paragraph):
                    break
                start = max(end - overlap, start + 1)
            continue
        candidate = f"{buffer}\n\n{paragraph}".strip() if buffer else paragraph
        if len(candidate) <= size:
            buffer = candidate
        else:
            if buffer:
                chunks.append(buffer.strip())
            buffer = paragraph
    if buffer.strip():
        chunks.append(buffer.strip())
    return [chunk for chunk in chunks if chunk]


def document_root() -> Path:
    root = Path(config.KNOWLEDGE_DIR)
    if not root.is_absolute():
        root = Path(__file__).resolve().parent / root
    return root


def workspace_root(workspace_id: str) -> Path:
    root = (document_root() / normalization.strip_text(workspace_id, 80)).resolve()
    allowed = document_root().resolve()
    if not root.is_relative_to(allowed):
        raise KnowledgeError("Invalid workspace storage path")
    root.mkdir(parents=True, exist_ok=True)
    return root


def save_file(workspace_id: str, document_id: str, filename: str,
              raw: bytes) -> str:
    """Persist an upload and return a path relative to the knowledge root."""
    name = safe_filename(filename)
    folder = (workspace_root(workspace_id) / document_id).resolve()
    if not folder.is_relative_to(document_root().resolve()):
        raise KnowledgeError("Invalid document storage path")
    folder.mkdir(parents=True, exist_ok=True)
    target = (folder / name).resolve()
    if not target.is_relative_to(folder):
        raise KnowledgeError("Invalid document file name")
    target.write_bytes(raw)
    return str(target.relative_to(document_root().resolve()))


def resolve_stored_path(storage_path: str) -> Path:
    root = document_root().resolve()
    target = (root / str(storage_path or "")).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise KnowledgeError("Stored document is unavailable")
    return target


def process_document(conn, workspace_id: str, document_id: str) -> dict:
    """Reprocess an existing stored document and rebuild its chunks."""
    row = conn.execute(
        "SELECT * FROM workspace_documents WHERE id = ? AND workspace_id = ?",
        (document_id, workspace_id),
    ).fetchone()
    if not row:
        raise KnowledgeError("Document not found")
    now = normalization.utc_now_iso()
    conn.execute(
        "UPDATE workspace_documents SET processing_status = 'processing', "
        "error = '', updated_at = ? WHERE id = ? AND workspace_id = ?",
        (now, document_id, workspace_id),
    )
    try:
        path = resolve_stored_path(row["storage_path"])
        raw = path.read_bytes()
        text, file_type = extract_text(row["filename"], raw)
        summary = summarize(text)
        chunks = chunk_text(text)
        metadata = normalization.json_loads(row["metadata"], {})
        if not isinstance(metadata, dict):
            metadata = {}
        metadata.update({
            "chunk_count": len(chunks),
            "character_count": len(text),
            "word_count": len(text.split()),
        })
        from database import transaction

        with transaction(conn):
            conn.execute(
                "DELETE FROM knowledge_chunks WHERE document_id = ? "
                "AND workspace_id = ?",
                (document_id, workspace_id),
            )
            for index, chunk in enumerate(chunks):
                conn.execute(
                    "INSERT INTO knowledge_chunks (id, workspace_id, document_id, "
                    "chunk_index, content, metadata, embedding_reference, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (
                        normalization.new_id(),
                        workspace_id,
                        document_id,
                        index,
                        chunk,
                        normalization.json_dumps({"document_id": document_id,
                                                   "chunk_index": index}),
                        "",
                        now,
                    ),
                )
            conn.execute(
                "UPDATE workspace_documents SET file_type = ?, extracted_text = ?, "
                "summary = ?, processing_status = 'processed', error = '', "
                "metadata = ?, updated_at = ? WHERE id = ? AND workspace_id = ?",
                (
                    file_type,
                    text,
                    summary,
                    normalization.json_dumps(metadata),
                    now,
                    document_id,
                    workspace_id,
                ),
            )
    except Exception as exc:  # noqa: BLE001 - surface extraction errors in UI
        conn.execute(
            "UPDATE workspace_documents SET processing_status = 'failed', "
            "error = ?, updated_at = ? WHERE id = ? AND workspace_id = ?",
            (normalization.strip_text(str(exc), 1000), now, document_id, workspace_id),
        )
        raise
    row = conn.execute(
        "SELECT * FROM workspace_documents WHERE id = ? AND workspace_id = ?",
        (document_id, workspace_id),
    ).fetchone()
    return dict(row)


def _terms(text: str, limit: int = 80) -> list[str]:
    words = re.findall(r"[a-zA-Z0-9][a-zA-Z0-9+#.\-]{2,}", (text or "").lower())
    output: list[str] = []
    seen: set[str] = set()
    for word in words:
        word = word.strip(".-")
        if len(word) < 3 or word in _STOPWORDS or word in seen:
            continue
        seen.add(word)
        output.append(word)
        if len(output) >= limit:
            break
    return output


def _overlap(query_terms: list[str], text: str) -> list[str]:
    lowered = (text or "").lower()
    return [term for term in query_terms if term in lowered]


def _match_percent(score) -> int:
    """Turn a 0..1 lexical score into a readable percentage."""
    try:
        value = float(score)
    except (TypeError, ValueError):
        return 0
    if value <= 0:
        return 0
    return max(1, min(100, int(round(value * 100))))


def _lexical_score(query_terms: int, matched_terms: int) -> float:
    if matched_terms <= 0:
        return 0.0
    return round(matched_terms / max(1, min(query_terms, 25)), 3)


def _unique_terms(values) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for value in values or []:
        term = str(value or "").strip().lower()
        if term and term not in seen:
            seen.add(term)
            output.append(term)
    return output


def _snippet(text: str, terms: list[str], max_chars: int = 320) -> str:
    """Return a short excerpt centered on the first matched term."""
    cleaned = re.sub(r"\s+", " ", text or "").strip()
    if not cleaned:
        return ""
    lowered = cleaned.lower()
    positions = [lowered.find(term) for term in terms if term]
    positions = [position for position in positions if position >= 0]
    if not positions:
        excerpt = cleaned[:max_chars].rstrip()
        return excerpt + ("…" if len(cleaned) > max_chars else "")
    index = min(positions)
    start = max(0, index - 90)
    if start > 0:
        space = cleaned.find(" ", start)
        if 0 <= space < index:
            start = space + 1
    end = min(len(cleaned), start + max_chars)
    if end < len(cleaned):
        space = cleaned.rfind(" ", start, end)
        if space > start:
            end = space
    excerpt = cleaned[start:end].strip()
    if start > 0:
        excerpt = "…" + excerpt
    if end < len(cleaned):
        excerpt = excerpt + "…"
    return excerpt


def group_document_matches(items, text: str, limit: int | None = None) -> list[dict]:
    """Group chunk-level and legacy document matches by document.

    The same document can produce many matching chunks.  Review should show one
    document row with all of the exact excerpts that matched, not the document
    repeated once per chunk.  This helper also upgrades legacy review payloads
    by adding match percentages and snippets at read time.
    """
    query_terms = _terms(text, 90)
    denominator = max(1, min(len(query_terms), 25))
    groups: dict[str, dict] = {}
    seen_matches: dict[str, set[str]] = {}

    for item in items or []:
        if not isinstance(item, dict):
            continue
        document_id = str(item.get("document_id") or item.get("id") or "").strip()
        if not document_id:
            continue
        group = groups.get(document_id)
        if group is None:
            group = {
                "id": document_id,
                "document_id": document_id,
                "filename": item.get("filename") or "Knowledge document",
                "category": item.get("category") or "",
                "matched_terms": [],
                "matches": [],
                "score": 0.0,
                "match_percent": 0,
                "match_count": 0,
                "excerpt": "",
            }
            groups[document_id] = group
            seen_matches[document_id] = set()

        for term in _unique_terms(item.get("matched_terms")):
            if term not in group["matched_terms"]:
                group["matched_terms"].append(term)

        raw_matches = item.get("matches")
        if isinstance(raw_matches, list) and raw_matches:
            candidates = raw_matches
        else:
            candidates = [{
                "excerpt": item.get("excerpt") or item.get("content") or "",
                "content": item.get("content") or item.get("excerpt") or "",
                "matched_terms": item.get("matched_terms") or [],
                "score": item.get("score"),
                "match_percent": item.get("match_percent"),
                "chunk_index": item.get("chunk_index"),
            }]

        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            terms = _unique_terms(candidate.get("matched_terms"))
            for term in terms:
                if term not in group["matched_terms"]:
                    group["matched_terms"].append(term)
            raw_excerpt = candidate.get("content") or candidate.get("excerpt") or ""
            excerpt = _snippet(raw_excerpt, terms) if raw_excerpt else ""
            signature = "|".join([excerpt[:240], ",".join(terms)])
            if signature in seen_matches[document_id]:
                continue
            seen_matches[document_id].add(signature)
            chunk_score = _lexical_score(denominator, len(terms))
            group["matches"].append({
                "chunk_index": candidate.get("chunk_index"),
                "excerpt": excerpt,
                "content": raw_excerpt,
                "matched_terms": terms,
                "matched_count": len(terms),
                "score": chunk_score,
                "match_percent": _match_percent(chunk_score),
            })

    for group in groups.values():
        group["matched_terms"] = group["matched_terms"][:16]
        group["matches"].sort(
            key=lambda match: (
                match.get("match_percent") or 0,
                match.get("matched_count") or 0,
            ),
            reverse=True,
        )
        group["matches"] = group["matches"][:8]
        group["match_count"] = len(group["matches"])
        group["score"] = _lexical_score(denominator, len(group["matched_terms"]))
        group["match_percent"] = _match_percent(group["score"])
        if group["matches"]:
            group["excerpt"] = group["matches"][0]["excerpt"]
            group["content"] = "\n\n".join(
                match["excerpt"] for match in group["matches"]
            )[:1600]
        else:
            group["content"] = ""
        if not group["filename"] and group["matches"]:
            group["filename"] = "Knowledge document"

    output = sorted(
        groups.values(),
        key=lambda group: (
            group.get("match_percent") or 0,
            group.get("match_count") or 0,
        ),
        reverse=True,
    )
    if limit is not None:
        return output[: max(1, int(limit))]
    return output


def _matching_chunks(conn, workspace_id: str, query: str,
                     limit: int = 240) -> list[dict]:
    terms = _terms(query, 12)
    if not terms:
        return []
    clauses = " OR ".join("lower(content) LIKE ?" for _ in terms)
    rows = conn.execute(
        "SELECT c.*, d.filename, d.category FROM knowledge_chunks c "
        "JOIN workspace_documents d ON d.id = c.document_id "
        f"WHERE c.workspace_id = ? AND ({clauses}) LIMIT 240",
        (workspace_id, *[f"%{term}%" for term in terms]),
    ).fetchall()
    scored = []
    for row in rows:
        matched = _overlap(terms, row["content"])
        if not matched:
            continue
        scored.append({
            "id": row["id"],
            "document_id": row["document_id"],
            "filename": row["filename"],
            "category": row["category"],
            "chunk_index": row["chunk_index"],
            "content": row["content"],
            "score": _lexical_score(len(terms), len(matched)),
            "matched_terms": _unique_terms(matched),
            "matched_count": len(matched),
        })
    scored.sort(
        key=lambda item: (item["matched_count"], len(item["content"])),
        reverse=True,
    )
    return scored[: max(1, min(int(limit), 400))]


def search_chunks(conn, workspace_id: str, query: str,
                  limit: int = 8) -> list[dict]:
    """Return raw matching chunks. Prefer ``search_documents`` for display."""
    return _matching_chunks(conn, workspace_id, query, limit=limit)


def search_documents(conn, workspace_id: str, query: str,
                     limit: int = 8) -> list[dict]:
    """Return one grouped result per matching document with exact excerpts."""
    chunks = _matching_chunks(conn, workspace_id, query, limit=240)
    return group_document_matches(chunks, query, limit=limit)


def match_capabilities(conn, workspace_id: str, text: str,
                       limit: int = 6) -> dict:
    """Match an opportunity against workspace skills, products, and documents."""
    terms = _terms(text, 90)
    if not terms:
        return {"skills": [], "products": [], "documents": [], "reasons": []}

    skills = []
    for row in conn.execute(
        "SELECT * FROM skills WHERE workspace_id = ? AND active = 1", (workspace_id,)
    ).fetchall():
        capabilities = normalization.json_loads(row["capabilities"], [])
        if not isinstance(capabilities, list):
            capabilities = []
        corpus = " ".join([
            row["name"], row["category"], row["description"], row["experience"],
            " ".join(str(item) for item in capabilities),
        ])
        matched = _overlap(terms, corpus)
        if not matched:
            continue
        matched = _unique_terms(matched)
        score = _lexical_score(len(terms), len(matched))
        skills.append({
            "id": row["id"],
            "name": row["name"],
            "category": row["category"],
            "score": score,
            "match_percent": _match_percent(score),
            "matched_terms": matched[:10],
        })
    skills.sort(key=lambda item: item["score"], reverse=True)

    products = []
    for row in conn.execute(
        "SELECT * FROM products WHERE workspace_id = ? AND active = 1", (workspace_id,)
    ).fetchall():
        features = normalization.json_loads(row["features"], [])
        benefits = normalization.json_loads(row["benefits"], [])
        industries = normalization.json_loads(row["industry_relevance"], [])
        if not isinstance(features, list):
            features = []
        if not isinstance(benefits, list):
            benefits = []
        if not isinstance(industries, list):
            industries = []
        corpus = " ".join([
            row["name"], row["type"], row["description"], row["pricing"],
            row["target_customers"], " ".join(str(x) for x in features),
            " ".join(str(x) for x in benefits),
            " ".join(str(x) for x in industries),
        ])
        matched = _overlap(terms, corpus)
        if not matched:
            continue
        matched = _unique_terms(matched)
        score = _lexical_score(len(terms), len(matched))
        products.append({
            "id": row["id"],
            "name": row["name"],
            "type": row["type"],
            "score": score,
            "match_percent": _match_percent(score),
            "matched_terms": matched[:10],
        })
    products.sort(key=lambda item: item["score"], reverse=True)

    documents = search_documents(conn, workspace_id, text, limit=limit)

    reasons: list[str] = []
    for item in skills[:limit]:
        reasons.append(
            f"Skill match: {item['name']} ({item.get('match_percent', 0)}% — "
            f"{', '.join(item['matched_terms'][:4])})"
        )
    for item in products[:limit]:
        reasons.append(
            f"Product/service match: {item['name']} "
            f"({item.get('match_percent', 0)}% — "
            f"{', '.join(item['matched_terms'][:4])})"
        )
    for item in documents[:limit]:
        excerpt_count = item.get("match_count") or 1
        reasons.append(
            f"Knowledge evidence: {item['filename']} "
            f"({item.get('match_percent', 0)}% — "
            f"{', '.join(item['matched_terms'][:4])}; "
            f"{excerpt_count} matching excerpt"
            f"{'s' if excerpt_count != 1 else ''})"
        )
    return {
        "skills": skills[:limit],
        "products": products[:limit],
        "documents": documents[:limit],
        "reasons": reasons,
    }


def retrieval_context(conn, workspace_id: str, text: str,
                      max_chars: int = 4000) -> dict:
    """Return compact, workspace-scoped context for prompts or review."""
    matched = match_capabilities(conn, workspace_id, text, limit=4)
    parts: list[str] = []
    for item in matched["skills"]:
        parts.append(f"Skill: {item['name']} ({item['category']})")
    for item in matched["products"]:
        parts.append(f"Offering: {item['name']} [{item['type']}]")
    for item in matched["documents"]:
        parts.append(f"Evidence [{item['filename']}]: {item['excerpt']}")
    context = "\n\n".join(parts)[:max_chars]
    return {**matched, "context": context}


def document_payload(row) -> dict:
    data = dict(row)
    data["metadata"] = normalization.json_loads(data.get("metadata"), {})
    if not isinstance(data["metadata"], dict):
        data["metadata"] = {}
    data.pop("extracted_text", None)
    return data


def skill_payload(row) -> dict:
    data = dict(row)
    for field in ("capabilities", "project_refs", "document_ids", "product_ids"):
        parsed = normalization.json_loads(data.get(field), [])
        data[field] = parsed if isinstance(parsed, list) else []
    data["active"] = bool(data.get("active"))
    return data


def json_list(value, max_items: int = 40, max_len: int = 200) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, str):
        parts = re.split(r"[\n,]+", value)
    elif isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        raise KnowledgeError("Expected a list or comma-separated text")
    output: list[str] = []
    seen: set[str] = set()
    for item in parts:
        text = normalization.strip_text(item, max_len)
        if not text or text.casefold() in seen:
            continue
        seen.add(text.casefold())
        output.append(text)
    if len(output) > max_items:
        raise KnowledgeError(f"At most {max_items} values are allowed")
    return output
