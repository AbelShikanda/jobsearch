/* Workspace knowledge base: upload, extraction status, retrieval preview. */
import { icon } from "../../lib/dom.js";
import { formatNumber, relativeTime, titleCase } from "../../lib/format.js";
import {
  badge, emptyState, errorBlock, formError, loadingBlock, openModal, pageHead,
  queryParams, showFormError, statusBadge, textField, workspaceLine,
} from "./shared.js";
import { showAlert, showConfirm } from "../../lib/alert.js";

const ALLOWED = ["pdf", "docx", "txt", "md", "markdown", "csv", "json"];
const MAX_BYTES = 8 * 1024 * 1024;
const CATEGORIES = [
  ["professional_profile", "Professional Profile"],
  ["work_experience", "Work Experience"],
  ["technical_capabilities", "Technical Capabilities"],
  ["certifications", "Certifications"],
  ["projects", "Projects"],
  ["case_studies", "Case Studies"],
  ["business_information", "Business Information"],
  ["product_documentation", "Product Documentation"],
  ["service_documentation", "Service Documentation"],
  ["other", "Other"],
];

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function matchPercent(item) {
  const direct = Number(item?.match_percent);
  if (Number.isFinite(direct) && direct > 0) return Math.round(direct);
  const score = Number(item?.score);
  if (Number.isFinite(score) && score > 0 && score <= 1) {
    return Math.max(1, Math.min(100, Math.round(score * 100)));
  }
  return 0;
}

function bytes(value) {
  const size = Number(value || 0);
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

function documentRow(doc) {
  return `<tr>
    <td><button type="button" class="lf-table-primary lf-link-button" data-view-document="${escapeText(doc.id)}">
      <span>${escapeText(doc.filename)}</span><small>${escapeText(doc.category ? titleCase(doc.category) : "Other")} · ${escapeText(doc.file_type?.toUpperCase() || "")} · ${bytes(doc.size_bytes)}</small>
    </button></td>
    <td>${statusBadge(doc.processing_status)}${doc.error ? `<small class="lf-text-danger">${escapeText(doc.error)}</small>` : ""}</td>
    <td><span class="lf-table-cell-main">${escapeText(doc.summary ? doc.summary.slice(0, 150) : "No summary generated")}</span></td>
    <td><span class="lf-table-cell-main">${escapeText(relativeTime(doc.uploaded_at))}</span><small>${formatNumber(doc.metadata?.chunk_count || 0)} excerpts</small></td>
    <td class="lf-table-actions">
      <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-view-document="${escapeText(doc.id)}">View</button>
      <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-reprocess-document="${escapeText(doc.id)}">${icon("refresh", 13)} Reprocess</button>
      <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-delete-document="${escapeText(doc.id)}">${icon("trash", 13)}</button>
    </td>
  </tr>`;
}

function uploadForm() {
  return `<form class="lf-upload-form" id="knowledge-upload">${formError()}
    <div class="lf-upload-drop" id="knowledge-drop">
      ${icon("database", 22)}
      <div><strong>Upload a document</strong><span>CV, resume, PDF, DOCX, TXT, Markdown, business profile, case study, certification, portfolio, or capability statement.</span></div>
      <label class="lf-btn lf-btn--sm">Choose file<input type="file" name="file" id="knowledge-file" accept=".pdf,.docx,.txt,.md,.markdown,.csv,.json" hidden></label>
    </div>
    <div class="lf-row">
      <label class="lf-field"><span class="lf-label">Knowledge category</span>
        <select class="lf-select" name="category">${CATEGORIES.map(([value, label]) => `<option value="${value}">${label}</option>`).join("")}</select>
      </label>
      <div class="lf-upload-file" id="knowledge-file-name">No file selected</div>
    </div>
    <div class="lf-form-actions"><button type="submit" class="lf-btn lf-btn--primary" disabled>${icon("plus", 14)} Upload & process</button><span class="lf-hint">Maximum 8 MB per file. Files are stored privately inside this workspace.</span></div>
  </form>`;
}

function readFileBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      resolve(result.includes(",") ? result.slice(result.indexOf(",") + 1) : result);
    };
    reader.onerror = () => reject(new Error("Could not read that file."));
    reader.readAsDataURL(file);
  });
}

async function viewDocument(ctx, doc) {
  let detail;
  try {
    detail = (await ctx.api(`/api/knowledge/${encodeURIComponent(doc.id)}`)).document;
  } catch (error) {
    showAlert(error.message);
    return;
  }
  const chunks = detail.chunks || [];
  openModal({
    title: detail.filename,
    size: "lg",
    body: `<div class="lf-document-detail">
      <div class="lf-document-meta">
        ${statusBadge(detail.processing_status)}
        ${badge(titleCase(detail.category || "other"))}
        <span>${escapeText(detail.file_type?.toUpperCase() || "")}</span>
        <span>${bytes(detail.size_bytes)}</span>
        <span>Uploaded ${escapeText(relativeTime(detail.uploaded_at))}</span>
      </div>
      ${detail.error ? `<div class="lf-inline-note lf-inline-note--warning">${escapeText(detail.error)}</div>` : ""}
      <form class="lf-form lf-mt" id="document-edit-form">${formError()}
        <div class="lf-row">
          <label class="lf-field"><span class="lf-label">Knowledge category</span>
            <select class="lf-select" name="category">${CATEGORIES.map(([value, label]) => `<option value="${value}"${detail.category === value ? " selected" : ""}>${label}</option>`).join("")}</select>
          </label>
        </div>
        ${textareaField({ name: "summary", label: "Corrected summary", value: detail.summary || "", rows: 3, hint: "Reviewers may correct the extracted summary. The original file and extracted text are preserved." })}
        <div class="lf-form-actions"><button class="lf-btn lf-btn--sm" type="submit">Save corrections</button></div>
      </form>
      <div class="lf-form-section-title">Retrieval excerpts (${formatNumber(chunks.length)})</div>
      <div class="lf-chunk-list">${chunks.length ? chunks.slice(0, 12).map((chunk) => `<div class="lf-chunk"><span>#${formatNumber(chunk.chunk_index + 1)}</span><p>${escapeText(chunk.content)}</p></div>`).join("") : `<div class="lf-hint">No excerpts were indexed.</div>`}</div>
      <details class="lf-advanced"><summary>Full extracted text</summary><pre class="lf-extracted-text">${escapeText((detail.extracted_text || "").slice(0, 20000))}</pre></details>
    </div>`,
    onMount(overlay, close) {
      const form = overlay.querySelector("#document-edit-form");
      form?.addEventListener("submit", async (event) => {
        event.preventDefault();
        const values = new FormData(form);
        try {
          await ctx.api(`/api/knowledge/${encodeURIComponent(doc.id)}`, {
            method: "PUT",
            body: { category: values.get("category"), summary: values.get("summary") },
          });
          close();
          await ctx.renderRoute();
        } catch (error) {
          showFormError(form, error.message);
        }
      });
    },
  });
}

export async function renderKnowledge(root, ctx) {
  const params = queryParams();
  const query = new URLSearchParams(params);
  root.innerHTML = loadingBlock("Loading knowledge base", 2);
  let payload;
  try {
    payload = await ctx.api(`/api/knowledge?${query.toString()}`);
  } catch (error) {
    root.innerHTML = errorBlock("Knowledge base could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderKnowledge(root, ctx), { once: true });
    return;
  }
  const docs = payload.documents || [];
  const counts = payload.counts || {};
  root.innerHTML = `
    ${pageHead({
      eyebrow: "My Business",
      title: "Knowledge Base",
      subtitle: "Upload the evidence the intelligence engine may use: your background, capabilities, services, certifications, and case studies. Nothing here is fabricated into a claim.",
      actions: `<span class="lf-badge">${formatNumber(docs.length)} documents</span><span class="lf-badge">${formatNumber(counts.processed || 0)} processed</span>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Knowledge Base" }],
    })}
    ${workspaceLine(ctx)}
    <div class="lf-knowledge-layout">
      <div class="lf-card lf-span-2">
        <div class="lf-card-head"><div><div class="lf-card-title">${icon("lock", 16)} Workspace documents</div><div class="lf-card-desc">Every document is isolated to this workspace and retrievable only by its intelligence engine.</div></div></div>
        <div class="lf-card-body">
          ${uploadForm()}
          <form class="lf-toolbar lf-mt" id="knowledge-filter">
            <div class="lf-filter-search">${icon("search", 15)}<input class="lf-input" type="search" name="q" value="${escapeText(params.get("q") || "")}" placeholder="Search document names, summaries, and extracted text…"></div>
            <select class="lf-select lf-select--sm" name="category"><option value="">All categories</option>${CATEGORIES.map(([value, label]) => `<option value="${value}"${params.get("category") === value ? " selected" : ""}>${label}</option>`).join("")}</select>
            <select class="lf-select lf-select--sm" name="status"><option value="">Any status</option>${["processed", "processing", "pending", "failed"].map((status) => `<option value="${status}"${params.get("status") === status ? " selected" : ""}>${titleCase(status)}</option>`).join("")}</select>
            <button class="lf-btn lf-btn--sm" type="submit">Filter</button>
            ${Object.keys(Object.fromEntries(params)).length ? `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/knowledge">Clear</a>` : ""}
          </form>
          ${docs.length ? `<div class="lf-table-scroll lf-mt"><table class="lf-data-table">
            <thead><tr><th>Document</th><th>Status</th><th>Summary</th><th>Uploaded</th><th></th></tr></thead>
            <tbody>${docs.map(documentRow).join("")}</tbody>
          </table></div>` : emptyState({
            title: "No documents uploaded yet.",
            body: "Upload your CV, portfolio, or business capability statement to help LeadForge understand what you offer.",
            action: `<button type="button" class="lf-btn lf-btn--primary" id="focus-upload">Upload Document</button>`,
            iconName: "lock",
          })}
        </div>
      </div>
      <aside class="lf-knowledge-aside">
        <div class="lf-card"><div class="lf-card-body">
          <div class="lf-card-title">${icon("info", 15)} How retrieval works</div>
          <ul class="lf-check-list">
            <li>Text is extracted and split into indexed excerpts.</li>
            <li>Skills, products, and excerpts are matched by workspace.</li>
            <li>Only relevant context is selected for an opportunity.</li>
            <li>No other workspace can retrieve these documents.</li>
            <li>If evidence is missing, the AI must not claim experience.</li>
          </ul>
        </div></div>
        <div class="lf-card"><div class="lf-card-body">
          <div class="lf-card-title">${icon("spark", 15)} Try capability search</div>
          <form id="knowledge-search" class="lf-form">${textField({ name: "q", label: "Business need or opportunity text", placeholder: "needs a Django API and automation" })}<button class="lf-btn lf-btn--sm" type="submit">Find matching evidence</button></form>
          <div id="knowledge-search-results"></div>
        </div></div>
      </aside>
    </div>`;

  const form = root.querySelector("#knowledge-upload");
  const fileInput = root.querySelector("#knowledge-file");
  const fileName = root.querySelector("#knowledge-file-name");
  const submit = form?.querySelector('button[type="submit"]');
  let selectedFile = null;
  fileInput?.addEventListener("change", () => {
    selectedFile = fileInput.files?.[0] || null;
    if (fileName) fileName.textContent = selectedFile ? `${selectedFile.name} · ${bytes(selectedFile.size)}` : "No file selected";
    if (submit) submit.disabled = !selectedFile;
  });
  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!selectedFile) return;
    const ext = selectedFile.name.split(".").pop()?.toLowerCase();
    if (!ALLOWED.includes(ext)) {
      showFormError(form, "Unsupported file type. Upload PDF, DOCX, TXT, Markdown, CSV, or JSON.");
      return;
    }
    if (selectedFile.size > MAX_BYTES) {
      showFormError(form, "File is too large. Maximum size is 8 MB.");
      return;
    }
    submit.disabled = true;
    submit.textContent = "Uploading…";
    try {
      const content = await readFileBase64(selectedFile);
      const values = new FormData(form);
      await ctx.api("/api/knowledge", {
        method: "POST",
        body: { filename: selectedFile.name, content, category: values.get("category") },
        timeout: 120000,
      });
      await renderKnowledge(root, ctx);
      await ctx.refreshShell();
    } catch (error) {
      showFormError(form, error.message);
      submit.disabled = false;
      submit.textContent = "Upload & process";
    }
  });
  root.querySelector("#focus-upload")?.addEventListener("click", () => fileInput?.click());
  root.querySelector("#knowledge-drop")?.addEventListener("click", (event) => {
    if (!event.target.closest("label")) fileInput?.click();
  });
  root.querySelector("#knowledge-filter")?.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const next = new URLSearchParams();
    for (const [key, value] of values.entries()) if (String(value).trim()) next.set(key, String(value));
    ctx.navigate(`/knowledge${next.toString() ? `?${next.toString()}` : ""}`);
  });

  root.querySelectorAll("[data-view-document]").forEach((button) => {
    button.addEventListener("click", () => {
      const doc = docs.find((item) => item.id === button.dataset.viewDocument);
      if (doc) viewDocument(ctx, doc);
    });
  });
  root.querySelectorAll("[data-reprocess-document]").forEach((button) => {
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        await ctx.api(`/api/knowledge/${encodeURIComponent(button.dataset.reprocessDocument)}/reprocess`, { method: "POST", body: {} });
        await renderKnowledge(root, ctx);
      } catch (error) {
        showAlert(error.message);
        button.disabled = false;
      }
    });
  });
  root.querySelectorAll("[data-delete-document]").forEach((button) => {
    button.addEventListener("click", async () => {
      const doc = docs.find((item) => item.id === button.dataset.deleteDocument);
      if (!doc) return;
      const confirmed = await showConfirm(`Delete “${doc.filename}” and its indexed excerpts?`, {
        title: "Delete document", okLabel: "Delete", kind: "danger",
      });
      if (!confirmed) return;
      try {
        await ctx.api(`/api/knowledge/${encodeURIComponent(doc.id)}`, { method: "DELETE" });
        await renderKnowledge(root, ctx);
        await ctx.refreshShell();
      } catch (error) {
        showAlert(error.message);
      }
    });
  });
  const searchForm = root.querySelector("#knowledge-search");
  searchForm?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const query = new FormData(searchForm).get("q");
    const box = root.querySelector("#knowledge-search-results");
    box.innerHTML = `<div class="lf-hint">Searching workspace evidence…</div>`;
    try {
      const result = await ctx.api(`/api/knowledge/search?q=${encodeURIComponent(query)}`);
      box.innerHTML = (result.results || []).length
        ? result.results.map((item) => {
            const percent = matchPercent(item);
            const terms = (item.matched_terms || []).slice(0, 10).join(", ");
            const matches = Array.isArray(item.matches) && item.matches.length
              ? item.matches
              : [{ excerpt: item.content || item.excerpt || "", matched_terms: item.matched_terms || [] }];
            return `<div class="lf-search-evidence">
              <div class="lf-search-evidence-head"><strong>${escapeText(item.filename)}</strong><span>${escapeText(item.category ? titleCase(item.category) : "")}${percent ? ` · ${percent}% match` : ""}${matches.length > 1 ? ` · ${matches.length} matching excerpts` : ""}</span></div>
              ${terms ? `<div class="lf-search-match-terms">Matched: ${escapeText(terms)}</div>` : ""}
              ${matches.slice(0, 6).map((match) => `<p class="lf-search-snippet">${escapeText(match.excerpt || match.content || "")}</p>`).join("")}
            </div>`;
          }).join("")
        : `<div class="lf-hint">No matching excerpts in this workspace.</div>`;
    } catch (error) {
      box.innerHTML = `<div class="lf-hint lf-text-danger">${escapeText(error.message)}</div>`;
    }
  });
  if (params.get("upload") === "1") fileInput?.click();
  const focusId = params.get("document");
  if (focusId) {
    const doc = docs.find((item) => item.id === focusId);
    if (doc) viewDocument(ctx, doc);
  }
}
