/* Lead list and account detail workspace. */

import { api } from "../lib/api.js";
import { esc, icon, qs, setBusy, toast } from "../lib/dom.js";
import { showConfirm } from "../lib/alert.js";
import { formatDate, formatNumber, titleCase, truncate } from "../lib/format.js";

const STAGES = [
  "discovered", "qualified", "contacted", "replied", "meeting", "won", "lost",
];
const SIGNAL_TYPES = [
  "hiring", "expansion", "technology", "news", "procurement", "operational", "other",
];
const STAGE_TONES = {
  qualified: "success",
  contacted: "accent",
  replied: "accent",
  meeting: "accent",
  won: "success",
  lost: "danger",
};

const state = {
  accounts: [],
  products: [],
  total: 0,
  q: "",
  stage: "",
  selectedId: null,
  detail: null,
  detailLoading: false,
  detailError: "",
  openForm: null,
  workspace: null,
};

function badge(text, tone = "") {
  return `<span class="lf-badge${tone ? ` lf-badge--${tone}` : ""}">${esc(text)}</span>`;
}

function safeHref(value) {
  const text = String(value == null ? "" : value).trim();
  return /^https?:\/\//i.test(text) ? text : "";
}

function stageBadge(stage) {
  return badge(titleCase(stage || "discovered"), STAGE_TONES[stage] || "");
}

function scoreTone(score) {
  if (score >= 70) return "success";
  if (score >= 45) return "accent";
  if (score > 0) return "warning";
  return "";
}

function textField({ name, label, value = "", type = "text", placeholder = "", required = false, min = null, max = null }) {
  return `
    <label class="lf-field">
      <span class="lf-label">${esc(label)}${required ? ' <span class="lf-required">*</span>' : ""}</span>
      <input class="lf-input" type="${esc(type)}" name="${esc(name)}"
        value="${esc(value)}" placeholder="${esc(placeholder)}"
        ${required ? "required" : ""}
        ${min == null ? "" : `min="${esc(min)}"`}
        ${max == null ? "" : `max="${esc(max)}"`}>
    </label>`;
}

function textareaField({ name, label, value = "", rows = 3, placeholder = "" }) {
  return `
    <label class="lf-field">
      <span class="lf-label">${esc(label)}</span>
      <textarea class="lf-textarea" name="${esc(name)}" rows="${rows}"
        placeholder="${esc(placeholder)}">${esc(value)}</textarea>
    </label>`;
}

function selectField({ name, label, value, options }) {
  return `
    <label class="lf-field">
      <span class="lf-label">${esc(label)}</span>
      <select class="lf-select" name="${esc(name)}">
        ${options.map(([optionValue, optionLabel]) => (
          `<option value="${esc(optionValue)}"${String(optionValue) === String(value) ? " selected" : ""}>${esc(optionLabel)}</option>`
        )).join("")}
      </select>
    </label>`;
}

function formError() {
  return `<div class="lf-form-error" role="alert" hidden></div>`;
}

function showFormError(form, message) {
  const box = form?.querySelector(".lf-form-error");
  if (!box) return;
  box.hidden = false;
  box.textContent = message || "Could not save this item.";
}

function loadingBlock(label = "Loading") {
  return `
    <div class="lf-loading" aria-label="${esc(label)}" aria-busy="true">
      <div class="lf-skeleton"></div>
      <div class="lf-skeleton"></div>
    </div>`;
}

function errorBlock(message, retry = true) {
  return `
    <div class="lf-error-box" role="alert">
      <div class="lf-error-title">Leads could not load</div>
      <p>${esc(message || "The local server did not respond.")}</p>
      ${retry ? '<button type="button" class="lf-btn lf-btn--primary" data-action="retry">Retry</button>' : ""}
    </div>`;
}

function emptyBlock(title, body) {
  return `
    <div class="lf-empty">
      <div class="lf-empty-title">${esc(title)}</div>
      <p>${esc(body)}</p>
    </div>`;
}

function stats() {
  const qualified = state.accounts.filter((item) => item.stage === "qualified").length;
  const average = state.accounts.length
    ? Math.round(state.accounts.reduce((sum, item) => sum + Number(item.lead_score || 0), 0) / state.accounts.length)
    : 0;
  const signals = state.accounts.reduce((sum, item) => sum + Number(item.signal_count || 0), 0);
  return `
    <div class="lf-leads-stats">
      <div class="lf-setup-stat"><span class="lf-setup-stat-icon">${icon("database", 18)}</span><div><strong>${formatNumber(state.total)}</strong><span>Leads in view</span></div></div>
      <div class="lf-setup-stat"><span class="lf-setup-stat-icon">${icon("check", 18)}</span><div><strong>${formatNumber(qualified)}</strong><span>Qualified</span></div></div>
      <div class="lf-setup-stat"><span class="lf-setup-stat-icon">${icon("spark", 18)}</span><div><strong>${formatNumber(average)}</strong><span>Average score</span></div></div>
      <div class="lf-setup-stat"><span class="lf-setup-stat-icon">${icon("target", 18)}</span><div><strong>${formatNumber(signals)}</strong><span>Signals</span></div></div>
    </div>`;
}

function filterBar() {
  return `
    <form class="lf-leads-toolbar" id="lead-filter-form">
      <div class="lf-leads-search">
        ${icon("search", 16)}
        <input class="lf-input" type="search" name="q" value="${esc(state.q)}"
          placeholder="Search name, domain, category, or location" aria-label="Search leads">
      </div>
      <select class="lf-select lf-leads-stage" name="stage" aria-label="Filter by stage">
        <option value="">All stages</option>
        ${STAGES.map((stage) => (
          `<option value="${stage}"${state.stage === stage ? " selected" : ""}>${titleCase(stage)}</option>`
        )).join("")}
      </select>
      <button type="submit" class="lf-btn lf-btn--sm">${icon("search", 14)} Filter</button>
      <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="refresh">${icon("refresh", 14)} Refresh</button>
    </form>`;
}

function listItem(account) {
  const selected = account.id === state.selectedId ? " is-selected" : "";
  return `
    <button type="button" class="lf-lead-item${selected}" data-action="select" data-id="${esc(account.id)}">
      <span class="lf-lead-item-top">
        <strong>${esc(account.name)}</strong>
        <span class="lf-lead-score lf-lead-score--${scoreTone(account.lead_score)}">${formatNumber(account.lead_score)}</span>
      </span>
      <span class="lf-lead-item-meta">
        ${stageBadge(account.stage)}
        ${account.domain ? `<span>${esc(account.domain)}</span>` : ""}
        ${account.location ? `<span>${esc(account.location)}</span>` : ""}
      </span>
      <span class="lf-lead-item-counts">
        <span>${formatNumber(account.job_count || 0)} jobs</span>
        <span>${formatNumber(account.signal_count || 0)} signals</span>
        <span>${formatNumber(account.contact_count || 0)} contacts</span>
      </span>
    </button>`;
}

function accountList() {
  if (!state.accounts.length) {
    return emptyBlock("No leads match", "Adjust the search or import/discover businesses from Workspace setup.");
  }
  return `<div class="lf-lead-list">${state.accounts.map(listItem).join("")}</div>`;
}

function contactForm() {
  return `
    <form class="lf-inline-form" id="contact-form">
      <div class="lf-form-head"><strong>Add contact</strong><span class="lf-muted">Manual records are allowed without a provider.</span></div>
      ${formError()}
      <div class="lf-row">
        ${textField({ name: "name", label: "Name", placeholder: "Jane Doe" })}
        ${textField({ name: "role", label: "Role", placeholder: "Operations director" })}
      </div>
      <div class="lf-row">
        ${textField({ name: "email", label: "Email", type: "email", placeholder: "jane@business.co.ke" })}
        ${textField({ name: "phone", label: "Phone", placeholder: "+254…" })}
      </div>
      ${textField({ name: "linkedin_url", label: "LinkedIn URL", placeholder: "https://…" })}
      <label class="lf-check"><input type="checkbox" name="is_primary"><span>Primary contact</span></label>
      <div class="lf-actions">
        <button type="submit" class="lf-btn lf-btn--primary lf-btn--sm">${icon("plus", 14)} Add contact</button>
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="cancel-form">Cancel</button>
      </div>
    </form>`;
}

function contactsCard(detail) {
  const account = detail.account;
  const contacts = detail.contacts || [];
  const items = contacts.length ? `<div class="lf-detail-list">${contacts.map((contact) => `
    <article class="lf-detail-row${contact.suppressed ? " is-suppressed" : ""}">
      <div class="lf-detail-row-main">
        <div class="lf-detail-row-title">
          ${esc(contact.name || contact.email || "Unnamed contact")}
          ${contact.is_primary ? badge("Primary", "accent") : ""}
          ${contact.suppressed ? badge("Suppressed", "danger") : ""}
          ${contact.email_status ? badge(titleCase(contact.email_status)) : ""}
        </div>
        <div class="lf-detail-row-meta">
          ${contact.role ? `<span>${esc(contact.role)}</span>` : ""}
          ${contact.email ? `<a href="mailto:${esc(contact.email)}">${esc(contact.email)}</a>` : ""}
          ${contact.phone ? `<span>${esc(contact.phone)}</span>` : ""}
        </div>
        ${contact.suppressed && contact.suppression_reason ? `<div class="lf-detail-warning">Suppression: ${esc(contact.suppression_reason)}</div>` : ""}
      </div>
      <div class="lf-detail-actions">
        ${!contact.is_primary ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="primary-contact" data-id="${esc(contact.id)}">Make primary</button>` : ""}
        ${contact.email && !contact.suppressed ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="suppress-contact" data-id="${esc(contact.id)}">Suppress</button>` : ""}
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="delete-contact" data-id="${esc(contact.id)}">${icon("trash", 14)}</button>
      </div>
    </article>`).join("")}</div>` : emptyBlock("No contacts yet", "Add a contact manually or run enrichment when an OpenAI key is configured.");
  return `
    <section class="lf-card lf-detail-card" id="contacts-card">
      <div class="lf-card-head">
        <div><div class="lf-card-title">${icon("database", 16)} Contacts</div><div class="lf-card-desc">People, roles, and contactability.</div></div>
        <button type="button" class="lf-btn lf-btn--sm" data-action="add-contact">${icon("plus", 14)} Add contact</button>
      </div>
      <div class="lf-card-body">
        ${state.openForm === "contact" ? contactForm() : ""}
        ${items}
        ${account.domain && contacts.some((contact) => !contact.suppressed) ? `<div class="lf-card-foot"><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="suppress-domain">Suppress ${esc(account.domain)}</button><span class="lf-hint">Prevents outreach to every contact at this domain.</span></div>` : ""}
      </div>
    </section>`;
}

function signalForm() {
  return `
    <form class="lf-inline-form" id="signal-form">
      <div class="lf-form-head"><strong>Add signal</strong><span class="lf-muted">Manual evidence is allowed; source URLs help.</span></div>
      ${formError()}
      <div class="lf-row">
        ${selectField({ name: "signal_type", label: "Type", value: "hiring", options: SIGNAL_TYPES.map((type) => [type, titleCase(type)]) })}
        ${textField({ name: "observed_at", label: "Observed at", type: "date" })}
      </div>
      ${textareaField({ name: "description", label: "Description", rows: 2, placeholder: "What changed?" })}
      ${textareaField({ name: "evidence", label: "Evidence", rows: 2, placeholder: "Short quote or summary" })}
      ${textField({ name: "source_url", label: "Source URL", placeholder: "https://…" })}
      <div class="lf-actions">
        <button type="submit" class="lf-btn lf-btn--primary lf-btn--sm">${icon("plus", 14)} Add signal</button>
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="cancel-form">Cancel</button>
      </div>
    </form>`;
}

function signalsCard(detail) {
  const signals = detail.signals || [];
  const items = signals.length ? `<div class="lf-detail-list">${signals.map((signal) => `
    <article class="lf-detail-row">
      <div class="lf-detail-row-main">
        <div class="lf-detail-row-title">${badge(titleCase(signal.signal_type))}<span>${esc(truncate(signal.description || signal.evidence, 180))}</span></div>
        <div class="lf-detail-row-meta">
          <span>${esc(formatDate(signal.observed_at))}</span>
          <span>Confidence ${formatNumber(Math.round(Number(signal.confidence || 0) * 100))}%</span>
          ${safeHref(signal.source_url) ? `<a href="${esc(safeHref(signal.source_url))}" target="_blank" rel="noreferrer">Source ${icon("external", 12)}</a>` : ""}
        </div>
        ${signal.evidence ? `<div class="lf-detail-evidence">${esc(truncate(signal.evidence, 260))}</div>` : ""}
      </div>
      <div class="lf-detail-actions">
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="delete-signal" data-id="${esc(signal.id)}">${icon("trash", 14)}</button>
      </div>
    </article>`).join("")}</div>` : emptyBlock("No signals yet", "Run enrichment or record a public hiring, expansion, technology, or news signal.");
  return `
    <section class="lf-card lf-detail-card" id="signals-card">
      <div class="lf-card-head">
        <div><div class="lf-card-title">${icon("spark", 16)} Buying signals</div><div class="lf-card-desc">Documented evidence that changes the intent score.</div></div>
        <button type="button" class="lf-btn lf-btn--sm" data-action="add-signal">${icon("plus", 14)} Add signal</button>
      </div>
      <div class="lf-card-body">
        ${state.openForm === "signal" ? signalForm() : ""}
        ${items}
      </div>
    </section>`;
}

function pipelineCard(detail) {
  const account = detail.account;
  const suppressed = (detail.contacts || []).some((contact) => contact.suppressed);
  const followUp = account.next_follow_up ? String(account.next_follow_up).slice(0, 10) : "";
  return `
    <section class="lf-card lf-detail-card" id="pipeline-card">
      <div class="lf-card-head">
        <div><div class="lf-card-title">${icon("target", 16)} Pipeline</div><div class="lf-card-desc">Move the lead and schedule the next touch.</div></div>
        <div class="lf-actions">${stageBadge(account.stage)}${account.next_follow_up ? badge(`Follow-up ${formatDate(account.next_follow_up)}`) : ""}</div>
      </div>
      <div class="lf-card-body">
        ${suppressed ? `<div class="lf-note lf-note--warning">${icon("alert", 15)}<span>A contact at this account is suppressed. Contacted-or-later stages are blocked until the suppression is removed.</span></div>` : ""}
        <form class="lf-pipeline-form" id="stage-form">
          ${formError()}
          <div class="lf-row">
            ${selectField({ name: "stage", label: "Stage", value: account.stage, options: STAGES.map((stage) => [stage, titleCase(stage)]) })}
            ${textField({ name: "next_follow_up", label: "Next follow-up", value: followUp, type: "date" })}
          </div>
          ${textField({ name: "note", label: "Note", placeholder: "What happened, or what is next?" })}
          <div class="lf-actions">
            <button type="submit" class="lf-btn lf-btn--primary lf-btn--sm">${icon("up", 14)} Update stage</button>
            <span class="lf-hint">${account.last_touch ? `Last touch ${esc(formatDate(account.last_touch))}` : "No touch recorded yet."}</span>
          </div>
        </form>
      </div>
    </section>`;
}

function noteForm() {
  return `
    <form class="lf-inline-form" id="note-form">
      ${formError()}
      <div class="lf-row">
        ${textField({ name: "subject", label: "Subject", placeholder: "Call summary, next step…", required: true })}
        ${textField({ name: "body", label: "Note", placeholder: "What was discussed?" })}
      </div>
      <div class="lf-actions">
        <button type="submit" class="lf-btn lf-btn--primary lf-btn--sm">${icon("plus", 14)} Add note</button>
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="cancel-form">Cancel</button>
      </div>
    </form>`;
}

const ACTIVITY_TONES = {
  stage_change: "accent",
  follow_up: "warning",
  pitch_draft: "success",
  enrichment: "accent",
  discovery: "success",
};

function activitiesCard(detail) {
  const activities = detail.activities || [];
  const items = activities.length ? `<div class="lf-activity-list">${activities.map((activity) => `
    <article class="lf-activity-item">
      <div class="lf-activity-head">
        ${badge(titleCase(activity.type), ACTIVITY_TONES[activity.type] || "")}
        <span>${esc(formatDate(activity.created_at))}</span>
      </div>
      <div class="lf-activity-subject">${esc(activity.subject || "Activity")}</div>
      ${activity.body ? `<div class="lf-activity-body">${esc(truncate(activity.body, 280))}</div>` : ""}
    </article>`).join("")}</div>` : emptyBlock("No activity yet", "Stage changes, enrichment, notes, and pitch drafts will appear here.");
  return `
    <section class="lf-card lf-detail-card" id="activities-card">
      <div class="lf-card-head">
        <div><div class="lf-card-title">${icon("info", 16)} Activity</div><div class="lf-card-desc">A local history of movement on this lead.</div></div>
        <button type="button" class="lf-btn lf-btn--sm" data-action="add-note">${icon("plus", 14)} Add note</button>
      </div>
      <div class="lf-card-body">
        ${state.openForm === "note" ? noteForm() : ""}
        ${items}
      </div>
    </section>`;
}

function pitchCard(detail) {
  const pitches = detail.pitches || [];
  const latest = pitches[0] || null;
  const activeProducts = state.products.filter((product) => product.active);
  const productOptions = [
    ["", "No product — customize the offer"],
    ...activeProducts.map((product) => [product.id, product.name]),
  ];
  const form = `
    <form class="lf-pitch-form" id="pitch-form">
      ${formError()}
      <div class="lf-row">
        ${selectField({
          name: "style",
          label: "Pitch style",
          value: latest?.style || "product_offer",
          options: [
            ["product_offer", "Product offer"],
            ["custom_build", "Custom build"],
          ],
        })}
        ${selectField({
          name: "product_id",
          label: "Product",
          value: latest?.product_id || "",
          options: productOptions,
        })}
      </div>
      <div class="lf-actions">
        <button type="submit" class="lf-btn lf-btn--primary lf-btn--sm">${icon("spark", 14)} ${latest ? "Regenerate draft" : "Generate draft"}</button>
        <span class="lf-hint">Draft only. Nothing is sent from this page.</span>
      </div>
    </form>`;
  if (!latest) {
    return `
      <section class="lf-card lf-detail-card" id="pitch-card">
        <div class="lf-card-head"><div><div class="lf-card-title">${icon("send", 16)} Pitch draft</div><div class="lf-card-desc">Product offer or custom build, with email, SMS, WhatsApp, and LinkedIn variants.</div></div>${badge("Draft only")}</div>
        <div class="lf-card-body">
          ${form}
          ${emptyBlock("No pitch draft yet", "Generate a five-section draft from the product, account, and documented signals.")}
        </div>
      </section>`;
  }
  const channel = (label, key, text) => `
    <div class="lf-pitch-channel">
      <div class="lf-pitch-channel-head">
        <strong>${esc(label)}</strong>
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="copy-pitch" data-channel="${key}">Copy</button>
      </div>
      <pre class="lf-pitch-text">${esc(text || "—")}</pre>
    </div>`;
  return `
    <section class="lf-card lf-detail-card" id="pitch-card">
      <div class="lf-card-head">
        <div><div class="lf-card-title">${icon("send", 16)} Pitch draft</div><div class="lf-card-desc">Latest draft saved to this account's activity history.</div></div>
        <div class="lf-actions">
          ${badge("Draft only")}
          ${badge(latest.fallback ? "PLAYBOOK fallback" : "OpenAI", latest.fallback ? "warning" : "success")}
        </div>
      </div>
      <div class="lf-card-body">
        ${form}
        <div class="lf-pitch-meta">
          <span>${esc(titleCase(latest.style))}</span>
          <span>${esc(formatDate(latest.created_at))}</span>
          ${pitches.length > 1 ? `<span>${formatNumber(pitches.length)} saved drafts</span>` : ""}
        </div>
        ${latest.errors?.length ? `<div class="lf-note lf-note--warning">${icon("alert", 15)}<span>${esc(latest.errors.map((item) => item.message).join(" · "))}</span></div>` : ""}
        <div class="lf-pitch-email">
          <div class="lf-pitch-channel-head"><strong>Email</strong><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="copy-pitch" data-channel="email">Copy email</button></div>
          <div class="lf-pitch-subject">${esc(latest.subject)}</div>
          <pre class="lf-pitch-text lf-pitch-body">${esc(latest.email_body)}</pre>
        </div>
        <div class="lf-pitch-channels">
          ${channel("SMS", "sms", latest.sms)}
          ${channel("WhatsApp", "whatsapp", latest.whatsapp)}
          ${channel("LinkedIn", "linkedin", latest.linkedin)}
        </div>
        ${latest.evidence_used?.length ? `<div class="lf-pitch-evidence"><strong>Evidence used</strong><ul class="lf-reason-list">${latest.evidence_used.map((item) => `<li>${esc(item)}</li>`).join("")}</ul></div>` : ""}
      </div>
    </section>`;
}

function jobsCard(detail) {
  const jobs = detail.jobs || [];
  const items = jobs.length ? `<div class="lf-detail-list">${jobs.map((job) => `
    <article class="lf-detail-row">
      <div class="lf-detail-row-main">
        <div class="lf-detail-row-title">${esc(job.title || "Untitled job")} ${badge(`Score ${formatNumber(job.score || 0)}`)}</div>
        <div class="lf-detail-row-meta">
          <span>${esc(job.source || "legacy")}</span>
          ${job.location ? `<span>${esc(job.location)}</span>` : ""}
          <span>${esc(formatDate(job.fetched_at))}</span>
        </div>
      </div>
      ${safeHref(job.url) ? `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="${esc(safeHref(job.url))}" target="_blank" rel="noreferrer">${icon("external", 14)} Open</a>` : ""}
    </article>`).join("")}</div>` : emptyBlock("No job evidence", "Legacy jobs linked to this account will appear here.");
  return `
    <section class="lf-card lf-detail-card">
      <div class="lf-card-head"><div><div class="lf-card-title">${icon("search", 16)} Job evidence</div><div class="lf-card-desc">Linked job records support the intent score.</div></div><span class="lf-badge">${formatNumber(jobs.length)}</span></div>
      <div class="lf-card-body">${items}</div>
    </section>`;
}

function campaignsCard(detail) {
  const campaigns = detail.campaigns || [];
  const items = campaigns.length ? campaigns.map((campaign) => `
    <div class="lf-detail-row">
      <div class="lf-detail-row-main"><div class="lf-detail-row-title">${esc(campaign.name)} ${badge(titleCase(campaign.status), STAGE_TONES[campaign.status] || "")}</div></div>
    </div>`).join("") : emptyBlock("No campaigns", "Attach this account to a campaign from Workspace setup.");
  return `
    <section class="lf-card lf-detail-card">
      <div class="lf-card-head"><div><div class="lf-card-title">${icon("send", 16)} Campaigns</div><div class="lf-card-desc">Where this lead is being worked.</div></div></div>
      <div class="lf-card-body"><div class="lf-detail-list">${items}</div></div>
    </section>`;
}

function detailView() {
  if (state.detailLoading && !state.detail) {
    return `<div class="lf-lead-detail">${loadingBlock("Loading account")}</div>`;
  }
  if (state.detailError) {
    return `<div class="lf-lead-detail">${errorBlock(state.detailError)}</div>`;
  }
  if (!state.detail) {
    return `<div class="lf-lead-detail">${emptyBlock("Select a lead", "Choose a business from the list to inspect its evidence and contacts.")}</div>`;
  }
  const account = state.detail.account;
  const reasons = account.reasons || [];
  return `
    <div class="lf-lead-detail">
      <section class="lf-card lf-lead-hero">
        <div class="lf-lead-hero-main">
          <div class="lf-eyebrow">${esc(account.category || "Business lead")}</div>
          <h2>${esc(account.name)}</h2>
          <div class="lf-lead-hero-meta">
            ${stageBadge(account.stage)}
            ${account.domain ? `<a href="https://${esc(account.domain)}" target="_blank" rel="noreferrer">${esc(account.domain)} ${icon("external", 12)}</a>` : ""}
            ${account.location ? `<span>${esc(account.location)}</span>` : ""}
            <span>${formatNumber(account.job_count || 0)} jobs</span>
            <span>${formatNumber(account.signal_count || 0)} signals</span>
            <span>${formatNumber(account.contact_count || 0)} contacts</span>
          </div>
          ${account.description ? `<p class="lf-lead-description">${esc(truncate(account.description, 600))}</p>` : ""}
        </div>
        <div class="lf-lead-hero-score">
          <div class="lf-lead-score-big lf-lead-score--${scoreTone(account.lead_score)}">${formatNumber(account.lead_score)}</div>
          <span>lead score / 100</span>
          <div class="lf-lead-score-parts"><span>Fit ${formatNumber(account.fit_score)}</span><span>Intent ${formatNumber(account.intent_score)}</span></div>
        </div>
      </section>

      <div class="lf-actions lf-lead-actions">
        <button type="button" class="lf-btn lf-btn--primary lf-btn--sm" data-action="score-current">${icon("refresh", 14)} Rescore</button>
        <button type="button" class="lf-btn lf-btn--sm" data-action="enrich-current">${icon("spark", 14)} Enrich now</button>
        ${account.domain ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="suppress-domain">Suppress domain</button>` : ""}
      </div>

      ${pipelineCard(state.detail)}

      <section class="lf-card lf-detail-card">
        <div class="lf-card-head"><div><div class="lf-card-title">${icon("info", 16)} Why this score</div><div class="lf-card-desc">Deterministic reasons stored with the lead.</div></div></div>
        <div class="lf-card-body">
          ${reasons.length ? `<ul class="lf-reason-list">${reasons.map((reason) => `<li>${esc(reason)}</li>`).join("")}</ul>` : `<div class="lf-hint">Run scoring to generate reasons.</div>`}
        </div>
      </section>

      <div class="lf-detail-grid">
        ${contactsCard(state.detail)}
        ${signalsCard(state.detail)}
      </div>
      ${pitchCard(state.detail)}
      ${jobsCard(state.detail)}
      ${campaignsCard(state.detail)}
      ${activitiesCard(state.detail)}
    </div>`;
}

function markup() {
  return `
    ${stats()}
    ${filterBar()}
    <div class="lf-leads-layout">
      <aside class="lf-leads-list-panel" aria-label="Lead list">${accountList()}</aside>
      ${detailView()}
    </div>`;
}

async function fetchList() {
  const params = new URLSearchParams();
  params.set("limit", "200");
  if (state.q) params.set("q", state.q);
  if (state.stage) params.set("stage", state.stage);
  const payload = await api(`/api/accounts?${params.toString()}`);
  state.accounts = payload.accounts || [];
  state.total = Number(payload.total || 0);
}

async function fetchDetail(accountId) {
  state.detailLoading = true;
  state.detailError = "";
  render();
  try {
    state.detail = await api(`/api/accounts/${encodeURIComponent(accountId)}`);
    state.detailError = "";
  } catch (error) {
    state.detail = null;
    state.detailError = error.message || "Account could not load.";
  } finally {
    state.detailLoading = false;
    render();
  }
}

function selectAccount(accountId, { push = true } = {}) {
  if (!accountId) return;
  state.selectedId = accountId;
  state.detail = null;
  state.openForm = null;
  if (push && window.location.hash !== `#${accountId}`) {
    window.location.hash = accountId;
    return;
  }
  fetchDetail(accountId);
}

async function reload({ list = true, detail = true } = {}) {
  try {
    if (list) await fetchList();
    if (!state.accounts.some((item) => item.id === state.selectedId)) {
      state.selectedId = state.accounts[0]?.id || null;
      if (state.selectedId) {
        window.history.replaceState(null, "", `#${state.selectedId}`);
      } else {
        window.history.replaceState(null, "", window.location.pathname);
      }
    }
    if (detail && state.selectedId) {
      await fetchDetail(state.selectedId);
    } else {
      state.detail = null;
      render();
    }
  } catch (error) {
    render();
    toast(error.message || "Could not refresh leads.", "danger");
  }
}

async function actionScore(button) {
  const id = state.selectedId;
  if (!id) return;
  setBusy(button, true, "Scoring.");
  try {
    const result = await api(`/api/accounts/${encodeURIComponent(id)}/score`, {
      method: "POST",
      body: {},
      timeout: 60000,
    });
    toast(`Score ${result.lead_score}; fit ${result.fit_score}, intent ${result.intent_score}.`, "success");
    await reload();
  } catch (error) {
    setBusy(button, false);
    toast(error.message || "Scoring failed.", "danger");
  }
}

async function actionEnrich(button) {
  const id = state.selectedId;
  if (!id) return;
  const confirmed = await showConfirm("Run enrichment? This may call your configured AI and search providers.", {
    title: "Run enrichment", okLabel: "Run enrichment",
  });
  if (!confirmed) return;
  setBusy(button, true, "Enriching.");
  try {
    const result = await api(`/api/accounts/${encodeURIComponent(id)}/enrich`, {
      method: "POST",
      body: {},
      timeout: 90000,
    });
    const errors = result.errors?.length || 0;
    toast(
      `${formatNumber(result.contacts?.created || 0)} contacts, ${formatNumber(result.signals?.created || 0)} signals${errors ? `, ${errors} provider errors` : ""}.`,
      errors ? "warning" : "success",
      8000,
    );
    await reload();
  } catch (error) {
    setBusy(button, false);
    toast(error.message || "Enrichment failed.", "danger");
  }
}

async function actionSuppress(button, domainOverride = "") {
  const domain = domainOverride || state.detail?.account?.domain || "";
  if (!domain) {
    toast("This account has no domain to suppress.", "warning");
    return;
  }
  const confirmed = await showConfirm(`Suppress ${domain}? Outreach to every contact at this domain will be flagged.`, {
    title: "Suppress domain", okLabel: "Suppress",
  });
  if (!confirmed) return;
  setBusy(button, true, "Saving.");
  try {
    await api("/api/suppressions", {
      method: "POST",
      body: { domain, reason: "Suppressed from lead detail" },
    });
    toast(`${domain} suppressed.`, "success");
    await reload();
  } catch (error) {
    setBusy(button, false);
    toast(error.message || "Could not add suppression.", "danger");
  }
}

async function actionPrimary(button) {
  const id = button.dataset.id;
  setBusy(button, true, "Saving.");
  try {
    await api(`/api/contacts/${encodeURIComponent(id)}`, {
      method: "PUT",
      body: { is_primary: true },
    });
    toast("Primary contact updated.", "success");
    await reload({ list: false });
  } catch (error) {
    setBusy(button, false);
    toast(error.message || "Could not update contact.", "danger");
  }
}

async function actionDelete(button, endpoint, message) {
  const confirmed = await showConfirm(message, {
    title: "Confirm delete", okLabel: "Delete", kind: "danger",
  });
  if (!confirmed) return;
  setBusy(button, true, "Deleting.");
  try {
    await api(endpoint, { method: "DELETE" });
    toast("Deleted.", "success");
    await reload();
  } catch (error) {
    setBusy(button, false);
    toast(error.message || "Could not delete.", "danger");
  }
}

async function actionSuppressContact(button) {
  const contact = state.detail?.contacts?.find((item) => item.id === button.dataset.id);
  if (!contact?.email) return;
  const confirmed = await showConfirm(`Suppress ${contact.email}?`, {
    title: "Suppress contact", okLabel: "Suppress",
  });
  if (!confirmed) return;
  setBusy(button, true, "Saving.");
  try {
    await api("/api/suppressions", {
      method: "POST",
      body: { email: contact.email, reason: "Suppressed from contact list" },
    });
    toast(`${contact.email} suppressed.`, "success");
    await reload({ list: false });
  } catch (error) {
    setBusy(button, false);
    toast(error.message || "Could not add suppression.", "danger");
  }
}

async function submitContact(form) {
  if (!state.selectedId) return;
  const data = new FormData(form);
  const button = form.querySelector('button[type="submit"]');
  setBusy(button, true, "Saving.");
  try {
    await api(`/api/accounts/${encodeURIComponent(state.selectedId)}/contacts`, {
      method: "POST",
      body: {
        name: data.get("name"),
        role: data.get("role"),
        email: data.get("email"),
        phone: data.get("phone"),
        linkedin_url: data.get("linkedin_url"),
        is_primary: data.get("is_primary") === "on",
      },
    });
    state.openForm = null;
    toast("Contact added.", "success");
    await reload();
  } catch (error) {
    setBusy(button, false);
    showFormError(form, error.message);
  }
}

async function submitSignal(form) {
  if (!state.selectedId) return;
  const data = new FormData(form);
  const button = form.querySelector('button[type="submit"]');
  setBusy(button, true, "Saving.");
  try {
    await api(`/api/accounts/${encodeURIComponent(state.selectedId)}/signals`, {
      method: "POST",
      body: {
        signal_type: data.get("signal_type"),
        description: data.get("description"),
        evidence: data.get("evidence"),
        source_url: data.get("source_url"),
        observed_at: data.get("observed_at") || "",
      },
    });
    state.openForm = null;
    toast("Signal added.", "success");
    await reload();
  } catch (error) {
    setBusy(button, false);
    showFormError(form, error.message);
  }
}

async function copyText(text) {
  if (!text) return false;
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (error) {
    try {
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.append(area);
      area.select();
      const copied = document.execCommand("copy");
      area.remove();
      return copied;
    } catch (fallbackError) {
      return false;
    }
  }
}

async function actionCopy(button) {
  const pitch = state.detail?.pitches?.[0];
  if (!pitch) return;
  const channel = button.dataset.channel;
  const text = channel === "email"
    ? `Subject: ${pitch.subject}\n\n${pitch.email_body}`
    : pitch[channel] || "";
  const copied = await copyText(text);
  toast(copied ? "Copied to clipboard." : "Could not copy.", copied ? "success" : "danger");
}

async function submitStage(form) {
  if (!state.selectedId) return;
  const data = new FormData(form);
  const button = form.querySelector('button[type="submit"]');
  setBusy(button, true, "Saving.");
  try {
    await api(`/api/accounts/${encodeURIComponent(state.selectedId)}/stage`, {
      method: "POST",
      body: {
        stage: data.get("stage"),
        note: data.get("note"),
        next_follow_up: data.get("next_follow_up") || "",
      },
    });
    toast("Stage updated.", "success");
    await reload();
  } catch (error) {
    setBusy(button, false);
    showFormError(form, error.message);
  }
}

async function submitNote(form) {
  if (!state.selectedId) return;
  const data = new FormData(form);
  const button = form.querySelector('button[type="submit"]');
  setBusy(button, true, "Saving.");
  try {
    await api(`/api/accounts/${encodeURIComponent(state.selectedId)}/activities`, {
      method: "POST",
      body: {
        type: "note",
        subject: data.get("subject"),
        body: data.get("body"),
      },
    });
    state.openForm = null;
    toast("Note added.", "success");
    await reload();
  } catch (error) {
    setBusy(button, false);
    showFormError(form, error.message);
  }
}

async function submitPitch(form) {
  if (!state.selectedId) return;
  const data = new FormData(form);
  const button = form.querySelector('button[type="submit"]');
  setBusy(button, true, "Drafting.");
  try {
    const result = await api(`/api/accounts/${encodeURIComponent(state.selectedId)}/pitch`, {
      method: "POST",
      body: {
        style: data.get("style"),
        product_id: data.get("product_id"),
      },
      timeout: 90000,
    });
    toast(
      result.pitch?.fallback
        ? "Draft generated from the PLAYBOOK fallback."
        : "Draft generated with OpenAI.",
      "success",
    );
    await reload({ list: false });
  } catch (error) {
    setBusy(button, false);
    showFormError(form, error.message);
  }
}

function bind(root) {
  root.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-action]");
    if (!button || !root.contains(button)) return;
    const { action, id } = button.dataset;
    if (action === "select") {
      selectAccount(id);
      return;
    }
    if (action === "retry" || action === "refresh") {
      await reload();
      return;
    }
    if (action === "add-contact") {
      state.openForm = "contact";
      render();
      qs("#contact-form", root)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      return;
    }
    if (action === "add-signal") {
      state.openForm = "signal";
      render();
      qs("#signal-form", root)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      return;
    }
    if (action === "add-note") {
      state.openForm = "note";
      render();
      qs("#note-form", root)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      return;
    }
    if (action === "cancel-form") {
      state.openForm = null;
      render();
      return;
    }
    if (action === "score-current") {
      await actionScore(button);
      return;
    }
    if (action === "enrich-current") {
      await actionEnrich(button);
      return;
    }
    if (action === "suppress-domain") {
      await actionSuppress(button);
      return;
    }
    if (action === "suppress-contact") {
      await actionSuppressContact(button);
      return;
    }
    if (action === "copy-pitch") {
      await actionCopy(button);
      return;
    }
    if (action === "primary-contact") {
      await actionPrimary(button);
      return;
    }
    if (action === "delete-contact") {
      await actionDelete(button, `/api/contacts/${encodeURIComponent(id)}`, "Delete this contact?");
      return;
    }
    if (action === "delete-signal") {
      await actionDelete(button, `/api/signals/${encodeURIComponent(id)}`, "Delete this signal?");
    }
  });

  root.addEventListener("submit", async (event) => {
    const form = event.target.closest("form");
    if (!form) return;
    if (form.id === "lead-filter-form") {
      event.preventDefault();
      const data = new FormData(form);
      state.q = String(data.get("q") || "").trim();
      state.stage = String(data.get("stage") || "");
      state.selectedId = null;
      await reload();
      return;
    }
    if (form.id === "contact-form") {
      event.preventDefault();
      await submitContact(form);
      return;
    }
    if (form.id === "signal-form") {
      event.preventDefault();
      await submitSignal(form);
    }
    if (form.id === "pitch-form") {
      event.preventDefault();
      await submitPitch(form);
    }
    if (form.id === "stage-form") {
      event.preventDefault();
      await submitStage(form);
    }
    if (form.id === "note-form") {
      event.preventDefault();
      await submitNote(form);
    }
  });

  window.addEventListener("hashchange", () => {
    const id = decodeURIComponent(window.location.hash.replace(/^#/, ""));
    if (id && id !== state.selectedId) {
      state.selectedId = id;
      state.detail = null;
      fetchDetail(id);
    }
  });
}

function render() {
  const root = qs("#leads-root");
  if (!root) return;
  root.innerHTML = markup();
}

function setWorkspaceName() {
  const node = qs("#lf-workspace-name");
  if (node && state.workspace) node.textContent = state.workspace.name;
}

async function loadInitial(root) {
  root.innerHTML = loadingBlock("Loading leads");
  try {
    const [list, workspaces, products] = await Promise.all([
      api("/api/accounts?limit=200"),
      api("/api/workspaces").catch(() => null),
      api("/api/products").catch(() => ({ products: [] })),
    ]);
    state.accounts = list.accounts || [];
    state.products = products.products || [];
    state.total = Number(list.total || 0);
    state.workspace = workspaces?.workspaces?.find(
      (item) => item.id === workspaces.current_workspace_id,
    ) || workspaces?.workspaces?.[0] || null;
    setWorkspaceName();

    const hashId = decodeURIComponent(window.location.hash.replace(/^#/, ""));
    state.selectedId = state.accounts.some((item) => item.id === hashId)
      ? hashId
      : state.accounts[0]?.id || null;
    if (state.selectedId) {
      window.history.replaceState(null, "", `#${state.selectedId}`);
      state.detail = await api(`/api/accounts/${encodeURIComponent(state.selectedId)}`);
    }
    root.innerHTML = markup();
    bind(root);
  } catch (error) {
    root.innerHTML = errorBlock(error.message || "The local server did not respond.");
    root.querySelector('[data-action="retry"]')?.addEventListener(
      "click", () => renderLeads(root), { once: true },
    );
  }
}

export async function renderLeads(root) {
  if (!root) return;
  await loadInitial(root);
}
