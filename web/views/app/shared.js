/* Shared markup and form helpers for the unified LeadForge views. */
import { esc, icon } from "../../lib/dom.js";
import { formatDate, formatNumber, relativeTime, titleCase, truncate } from "../../lib/format.js";

export { esc, icon, formatDate, formatNumber, relativeTime, titleCase, truncate };

export function badge(text, tone = "") {
  return `<span class="lf-badge${tone ? ` lf-badge--${tone}` : ""}">${esc(text)}</span>`;
}

export function breadcrumbs(items) {
  return `<nav class="lf-breadcrumbs" aria-label="Breadcrumb">
    ${items.map((item, index) => item.href
      ? `<a href="${esc(item.href)}">${esc(item.label)}</a>`
      : `<span aria-current="page">${esc(item.label)}</span>`).join('<span class="lf-breadcrumb-sep">/</span>')}
  </nav>`;
}

export function pageHead({ eyebrow = "", title, subtitle = "", actions = "", crumbs = [] }) {
  return `
    <div class="lf-page-head lf-page-head--v2">
      <div class="lf-page-head-main">
        ${crumbs.length ? breadcrumbs(crumbs) : ""}
        ${eyebrow ? `<div class="lf-eyebrow">${esc(eyebrow)}</div>` : ""}
        <h1 class="lf-title">${esc(title)}</h1>
        ${subtitle ? `<p class="lf-subtitle">${esc(subtitle)}</p>` : ""}
      </div>
      ${actions ? `<div class="lf-page-actions">${actions}</div>` : ""}
    </div>`;
}

export function card({ title = "", description = "", actions = "", body = "", className = "", id = "", noBodyPad = false }) {
  return `
    <section class="lf-card ${className}" id="${esc(id)}">
      ${title || actions ? `<div class="lf-card-head">
        <div>${title ? `<div class="lf-card-title">${title}</div>` : ""}
        ${description ? `<div class="lf-card-desc">${esc(description)}</div>` : ""}</div>
        ${actions ? `<div class="lf-card-actions">${actions}</div>` : ""}
      </div>` : ""}
      <div class="lf-card-body${noBodyPad ? " lf-card-body--flush" : ""}">${body}</div>
    </section>`;
}

export function emptyState({ title, body, action = "", iconName = "spark", compact = false }) {
  return `<div class="lf-empty${compact ? " lf-empty--compact" : ""}">
    <div class="lf-empty-icon">${icon(iconName, 22)}</div>
    <div class="lf-empty-title">${esc(title)}</div>
    <p>${esc(body)}</p>
    ${action ? `<div class="lf-empty-actions">${action}</div>` : ""}
  </div>`;
}

export function loadingBlock(label = "Loading", rows = 3) {
  return `<div class="lf-loading" aria-label="${esc(label)}" aria-busy="true">
    ${Array.from({ length: rows }, () => '<div class="lf-skeleton"></div>').join("")}
  </div>`;
}

export function errorBlock(title, message, retry = true) {
  return `<div class="lf-error-box" role="alert">
    <div class="lf-error-title">${esc(title)}</div>
    <p>${esc(message || "The local server did not respond.")}</p>
    ${retry ? '<button type="button" class="lf-btn lf-btn--primary" data-retry>Retry</button>' : ""}
  </div>`;
}

export function textField({ name, label, value = "", type = "text", placeholder = "", required = false, min = null, max = null, hint = "", autocomplete = "off", step = null }) {
  return `<label class="lf-field">
    <span class="lf-label">${esc(label)}${required ? ' <span class="lf-required">*</span>' : ""}</span>
    <input class="lf-input" type="${esc(type)}" name="${esc(name)}" value="${esc(value)}"
      placeholder="${esc(placeholder)}" ${required ? "required" : ""}
      ${min == null ? "" : `min="${esc(min)}"`} ${max == null ? "" : `max="${esc(max)}"`}
      ${step == null ? "" : `step="${esc(step)}"`} autocomplete="${esc(autocomplete)}">
    ${hint ? `<span class="lf-hint">${esc(hint)}</span>` : ""}
  </label>`;
}

export function textareaField({ name, label, value = "", rows = 3, placeholder = "", hint = "", required = false }) {
  return `<label class="lf-field">
    <span class="lf-label">${esc(label)}${required ? ' <span class="lf-required">*</span>' : ""}</span>
    <textarea class="lf-textarea" name="${esc(name)}" rows="${rows}" placeholder="${esc(placeholder)}" ${required ? "required" : ""}>${esc(value)}</textarea>
    ${hint ? `<span class="lf-hint">${esc(hint)}</span>` : ""}
  </label>`;
}

export function selectField({ name, label, value, options, hint = "", required = false }) {
  return `<label class="lf-field">
    <span class="lf-label">${esc(label)}${required ? ' <span class="lf-required">*</span>' : ""}</span>
    <select class="lf-select" name="${esc(name)}" ${required ? "required" : ""}>
      ${(options || []).map(([optionValue, optionLabel]) => (
        `<option value="${esc(optionValue)}"${String(optionValue) === String(value) ? " selected" : ""}>${esc(optionLabel)}</option>`
      )).join("")}
    </select>
    ${hint ? `<span class="lf-hint">${esc(hint)}</span>` : ""}
  </label>`;
}

export function switchField({ name, title, description = "", checked = false }) {
  return `<label class="lf-switch">
    <input type="checkbox" name="${esc(name)}" ${checked ? "checked" : ""}>
    <span class="lf-switch-track" aria-hidden="true"></span>
    <span class="lf-switch-text"><strong>${esc(title)}</strong>${description ? `<span>${esc(description)}</span>` : ""}</span>
  </label>`;
}

export function formError() {
  return `<div class="lf-form-error" role="alert" hidden></div>`;
}

export function showFormError(form, message) {
  const box = form?.querySelector(".lf-form-error");
  if (!box) return;
  box.hidden = false;
  box.textContent = message || "Could not save. Check the values and try again.";
  box.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

export function pagination({ page = 1, pageSize = 25, totalPages = 1, total = 0 }) {
  return `<div class="lf-pagination">
    <span class="lf-pagination-meta">Page <strong>${formatNumber(page)}</strong> of <strong>${formatNumber(totalPages)}</strong> · ${formatNumber(total)} matching records</span>
    <div class="lf-pagination-controls">
      <button type="button" class="lf-btn lf-btn--sm" data-page="${Math.max(1, page - 1)}" ${page <= 1 ? "disabled" : ""}>Previous</button>
      <button type="button" class="lf-btn lf-btn--sm" data-page="${Math.min(totalPages, page + 1)}" ${page >= totalPages ? "disabled" : ""}>Next</button>
      <select class="lf-select lf-select--sm" data-page-size aria-label="Rows per page">
        ${[25, 50, 100].map((size) => `<option value="${size}"${size === pageSize ? " selected" : ""}>${size} per page</option>`).join("")}
      </select>
    </div>
  </div>`;
}

export function openModal({ title, body, footer = "", size = "", onMount }) {
  const overlay = document.createElement("div");
  overlay.className = "lf-modal-backdrop";
  overlay.innerHTML = `<div class="lf-modal ${size ? `lf-modal--${size}` : ""}" role="dialog" aria-modal="true" aria-label="${esc(title)}">
    <div class="lf-modal-head">
      <h2>${esc(title)}</h2>
      <button type="button" class="lf-icon-btn lf-icon-btn--sm" data-close-modal aria-label="Close">${icon("x", 16)}</button>
    </div>
    <div class="lf-modal-body">${body}</div>
    ${footer ? `<div class="lf-modal-foot">${footer}</div>` : ""}
  </div>`;
  document.body.append(overlay);
  const close = () => {
    overlay.remove();
    document.removeEventListener("keydown", onKey);
  };
  const onKey = (event) => {
    if (event.key === "Escape") close();
  };
  document.addEventListener("keydown", onKey);
  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) close();
  });
  overlay.querySelector("[data-close-modal]")?.addEventListener("click", close);
  onMount?.(overlay, close);
  return { overlay, close };
}

export function downloadFile(filename, text, mime = "text/csv;charset=utf-8") {
  const blob = new Blob([text], { type: mime });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export function toneForScore(score) {
  const value = Number(score || 0);
  if (value >= 80) return "success";
  if (value >= 60) return "accent";
  if (value >= 40) return "warning";
  return "danger";
}

export function toneForStatus(status) {
  return {
    completed: "success", won: "success", accepted: "success", processed: "success",
    running: "accent", queued: "accent", paused: "warning", pending: "warning",
    failed: "danger", cancelled: "danger", rejected: "danger", lost: "danger",
    duplicate: "muted",
  }[status] || "";
}

export function statusBadge(status) {
  return badge(titleCase(status || "unknown"), toneForStatus(status));
}

export function workspaceLine(ctx) {
  const workspace = ctx.workspace || {};
  return `<div class="lf-workspace-line">
    <span class="lf-dot is-on"></span>
    <span>Workspace</span>
    <strong>${esc(workspace.name || "Default Workspace")}</strong>
    ${workspace.description ? `<span class="lf-muted">· ${esc(truncate(workspace.description, 80))}</span>` : ""}
  </div>`;
}

export function queryParams() {
  return new URLSearchParams(window.location.search);
}

export function categoryOptions(categories) {
  return [["", "All categories"], ...(categories || []).map((item) => [item, item])];
}
