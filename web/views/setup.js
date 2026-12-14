/* Workspace setup: products, ICPs, and campaigns. */

import { api } from "../lib/api.js";
import { esc, icon, qs, setBusy, toast } from "../lib/dom.js";
import { showConfirm } from "../lib/alert.js";
import { formatDate, formatNumber, titleCase, truncate } from "../lib/format.js";

const PRODUCT_TYPES = ["service", "product", "skill"];
const CAMPAIGN_STATUSES = [
  "draft", "running", "paused", "completed", "failed", "cancelled",
];
const PROVIDERS = [
  ["openai", "OpenAI"],
  ["serper", "Serper"],
  ["brightdata", "Bright Data"],
  ["google_places", "Google Places"],
  ["csv", "Manual CSV"],
];
const STATUS_TONES = {
  running: "accent",
  completed: "success",
  paused: "warning",
  failed: "danger",
  cancelled: "danger",
};

function settingValue(data, key, fallback = "") {
  return data && data[key] != null ? data[key] : fallback;
}

function selected(value, current) {
  return String(value) === String(current) ? " selected" : "";
}

function checked(value) {
  return value ? " checked" : "";
}

function textField({
  name,
  label,
  value = "",
  type = "text",
  placeholder = "",
  hint = "",
  required = false,
  min = null,
  max = null,
  autocomplete = "off",
}) {
  return `
    <label class="lf-field">
      <span class="lf-label">${esc(label)}${required ? ' <span class="lf-required">*</span>' : ""}</span>
      <input class="lf-input" type="${esc(type)}" name="${esc(name)}"
        value="${esc(value)}" placeholder="${esc(placeholder)}"
        autocomplete="${esc(autocomplete)}"${required ? " required" : ""}
        ${min == null ? "" : `min="${esc(min)}"`}
        ${max == null ? "" : `max="${esc(max)}"`}>
      ${hint ? `<span class="lf-hint">${esc(hint)}</span>` : ""}
    </label>`;
}

function textareaField({
  name,
  label,
  value = "",
  hint = "",
  rows = 3,
  placeholder = "",
}) {
  return `
    <label class="lf-field">
      <span class="lf-label">${esc(label)}</span>
      <textarea class="lf-textarea" name="${esc(name)}" rows="${rows}"
        placeholder="${esc(placeholder)}">${esc(value)}</textarea>
      ${hint ? `<span class="lf-hint">${esc(hint)}</span>` : ""}
    </label>`;
}

function selectField({ name, label, value, options, hint = "" }) {
  return `
    <label class="lf-field">
      <span class="lf-label">${esc(label)}</span>
      <select class="lf-select" name="${esc(name)}">
        ${options.map(([optionValue, optionLabel]) => (
          `<option value="${esc(optionValue)}"${selected(optionValue, value)}>${esc(optionLabel)}</option>`
        )).join("")}
      </select>
      ${hint ? `<span class="lf-hint">${esc(hint)}</span>` : ""}
    </label>`;
}

function switchField({ name, title, description, checked: isChecked }) {
  return `
    <label class="lf-switch">
      <input type="checkbox" name="${esc(name)}"${checked(isChecked)}>
      <span class="lf-switch-track" aria-hidden="true"></span>
      <span class="lf-switch-text">
        <span class="lf-switch-title">${esc(title)}</span>
        <span class="lf-switch-desc">${esc(description)}</span>
      </span>
    </label>`;
}

function emptyState(title, body) {
  return `
    <div class="lf-empty lf-setup-empty">
      <div class="lf-empty-title">${esc(title)}</div>
      <p>${esc(body)}</p>
    </div>`;
}

function chips(values) {
  if (!Array.isArray(values) || !values.length) return "";
  return `<div class="lf-chip-row">${values.map((value) => (
    `<span class="lf-chip">${esc(value)}</span>`
  )).join("")}</div>`;
}

function errorBox(message) {
  return `<div class="lf-form-error" role="alert" hidden></div>`;
}

function showFormError(form, message) {
  const box = form?.querySelector(".lf-form-error");
  if (!box) return;
  box.hidden = false;
  box.textContent = message || "Could not save this item.";
}

function badge(text, tone = "") {
  return `<span class="lf-badge${tone ? ` lf-badge--${tone}` : ""}">${esc(text)}</span>`;
}

function stats(state) {
  const activeProducts = state.products.filter((item) => item.active).length;
  const qualified = state.accounts.filter((item) => item.stage === "qualified").length;
  return `
    <div class="lf-setup-stats">
      <div class="lf-setup-stat">
        <span class="lf-setup-stat-icon">${icon("box", 18)}</span>
        <div><strong>${formatNumber(activeProducts)}</strong><span>Active products</span></div>
      </div>
      <div class="lf-setup-stat">
        <span class="lf-setup-stat-icon">${icon("target", 18)}</span>
        <div><strong>${formatNumber(state.icps.length)}</strong><span>Ideal customer profiles</span></div>
      </div>
      <div class="lf-setup-stat">
        <span class="lf-setup-stat-icon">${icon("send", 18)}</span>
        <div><strong>${formatNumber(state.campaigns.length)}</strong><span>Campaigns</span></div>
      </div>
      <div class="lf-setup-stat">
        <span class="lf-setup-stat-icon">${icon("database", 18)}</span>
        <div><strong>${formatNumber(state.accountTotal)}</strong><span>${formatNumber(qualified)} qualified leads</span></div>
      </div>
    </div>`;
}

function sectionHead(iconName, title, description, kind, addLabel) {
  return `
    <div class="lf-card-head">
      <div>
        <div class="lf-card-title">${icon(iconName, 16)} ${esc(title)}</div>
        <div class="lf-card-desc">${esc(description)}</div>
      </div>
      <button type="button" class="lf-btn lf-btn--sm" data-action="add" data-kind="${kind}">
        ${icon("plus", 14)} ${esc(addLabel)}
      </button>
    </div>`;
}

function productItem(product) {
  const editing = product.__editing ? " is-editing" : "";
  return `
    <article class="lf-setup-item${product.active ? "" : " is-archived"}${editing}">
      <div class="lf-setup-item-main">
        <div class="lf-setup-item-title">
          ${icon("box", 15)}
          <span>${esc(product.name)}</span>
          ${badge(titleCase(product.type))}
          ${product.active ? "" : badge("Archived", "warning")}
        </div>
        <div class="lf-setup-item-meta">
          ${product.pricing ? `<span>${esc(truncate(product.pricing, 90))}</span>` : ""}
          ${product.active ? "" : "<span>Not used for new discovery</span>"}
        </div>
        ${product.description ? `<p class="lf-setup-item-desc">${esc(truncate(product.description, 260))}</p>` : ""}
        ${chips(product.features)}
      </div>
      <div class="lf-setup-actions">
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="edit" data-kind="product" data-id="${esc(product.id)}">
          ${icon("edit", 14)} Edit
        </button>
        ${product.active ? `
          <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="archive-product" data-id="${esc(product.id)}">
            ${icon("trash", 14)} Archive
          </button>` : ""}
      </div>
    </article>`;
}

function productForm(product, state) {
  const isEdit = Boolean(product);
  const value = product || {};
  return `
    <form class="lf-setup-form" id="product-form" data-id="${esc(value.id || "")}">
      <div class="lf-form-head">
        <strong>${isEdit ? "Edit product" : "New product"}</strong>
        <span class="lf-muted">${isEdit ? "Changes apply to future discovery runs." : "What can you offer to a business?"}</span>
      </div>
      ${errorBox()}
      <div class="lf-row">
        ${textField({ name: "name", label: "Name", value: value.name || "", placeholder: "e.g. Operations dashboard", required: true })}
        ${selectField({ name: "type", label: "Type", value: value.type || "service", options: PRODUCT_TYPES.map((item) => [item, titleCase(item)]) })}
      </div>
      ${textareaField({ name: "description", label: "Description", value: value.description || "", rows: 3, placeholder: "What it does, and the problem it solves." })}
      ${textareaField({ name: "features", label: "Features", value: (value.features || []).join("\n"), rows: 3, hint: "One feature per line, or comma-separated.", placeholder: "Daily sales dashboard\nSupplier price tracking" })}
      <div class="lf-row">
        ${textField({ name: "pricing", label: "Pricing", value: value.pricing || "", placeholder: "e.g. From KES 25,000" })}
        <div class="lf-field">
          ${switchField({ name: "active", title: "Active", description: "Use this product in future campaigns.", checked: value.active !== false })}
        </div>
      </div>
      <div class="lf-actions">
        <button type="submit" class="lf-btn lf-btn--primary">${isEdit ? "Save changes" : "Create product"}</button>
        <button type="button" class="lf-btn lf-btn--ghost" data-action="cancel" data-kind="product">Cancel</button>
      </div>
    </form>`;
}

function productsSection(state) {
  const editing = state.editing?.kind === "product";
  const editId = editing ? state.editing.id : null;
  const product = editId ? state.products.find((item) => item.id === editId) : null;
  const list = state.products.length
    ? `<div class="lf-setup-list">${state.products.map((item) => productItem({
        ...item,
        __editing: item.id === editId,
      })).join("")}</div>`
    : emptyState("No products yet", "Add the product, service, or skill you want to sell. It will be used to judge fit and write pitches.");
  return `
    <section class="lf-card" id="products-section">
      ${sectionHead("box", "Products", "The offers that can solve a prospect's problem.", "product", "New product")}
      <div class="lf-card-body">
        ${editing ? productForm(product, state) : ""}
        ${list}
      </div>
    </section>`;
}

function icpItem(icp) {
  return `
    <article class="lf-setup-item${icp.is_default ? " is-default" : ""}">
      <div class="lf-setup-item-main">
        <div class="lf-setup-item-title">
          ${icon("target", 15)}
          <span>${esc(icp.name)}</span>
          ${icp.is_default ? badge("Default", "accent") : ""}
          ${badge(`Threshold ${formatNumber(icp.qualification_threshold)}`)}
        </div>
        <div class="lf-setup-item-meta">
          <span>${formatNumber(icp.campaign_count || 0)} campaign${Number(icp.campaign_count) === 1 ? "" : "s"}</span>
          ${icp.locations?.length ? `<span>${esc(icp.locations.join(" · "))}</span>` : ""}
        </div>
        ${chips(icp.categories)}
        ${icp.signals?.length ? `<div class="lf-setup-label">Buying signals</div>${chips(icp.signals)}` : ""}
      </div>
      <div class="lf-setup-actions">
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="edit" data-kind="icp" data-id="${esc(icp.id)}">
          ${icon("edit", 14)} Edit
        </button>
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="delete-icp" data-id="${esc(icp.id)}">
          ${icon("trash", 14)} Delete
        </button>
      </div>
    </article>`;
}

function icpForm(icp) {
  const isEdit = Boolean(icp);
  const value = icp || {};
  return `
    <form class="lf-setup-form" id="icp-form" data-id="${esc(value.id || "")}">
      <div class="lf-form-head">
        <strong>${isEdit ? "Edit ideal customer profile" : "New ideal customer profile"}</strong>
        <span class="lf-muted">Describe the businesses worth pursuing.</span>
      </div>
      ${errorBox()}
      <div class="lf-row">
        ${textField({ name: "name", label: "Name", value: value.name || "", placeholder: "e.g. Nairobi logistics operators", required: true })}
        ${textField({ name: "qualification_threshold", label: "Qualification threshold", value: value.qualification_threshold ?? 45, type: "number", min: 0, max: 100, hint: "0–100; the global default is 45." })}
      </div>
      <div class="lf-row">
        ${textareaField({ name: "categories", label: "Categories", value: (value.categories || []).join("\n"), rows: 2, hint: "Comma or line separated.", placeholder: "logistics\nwarehousing" })}
        ${textareaField({ name: "locations", label: "Locations", value: (value.locations || []).join("\n"), rows: 2, hint: "Comma or line separated.", placeholder: "Nairobi\nMombasa" })}
      </div>
      <div class="lf-row">
        ${textareaField({ name: "signals", label: "Buying signals", value: (value.signals || []).join("\n"), rows: 2, placeholder: "hiring operations staff\nexpanding to a new branch" })}
        ${textareaField({ name: "disqualifiers", label: "Disqualifiers", value: (value.disqualifiers || []).join("\n"), rows: 2, placeholder: "micro business\noutside Kenya" })}
      </div>
      ${switchField({ name: "is_default", title: "Default ICP", description: "Use this profile when a campaign does not choose one.", checked: Boolean(value.is_default) })}
      <div class="lf-actions">
        <button type="submit" class="lf-btn lf-btn--primary">${isEdit ? "Save changes" : "Create ICP"}</button>
        <button type="button" class="lf-btn lf-btn--ghost" data-action="cancel" data-kind="icp">Cancel</button>
      </div>
    </form>`;
}

function icpsSection(state) {
  const editing = state.editing?.kind === "icp";
  const editId = editing ? state.editing.id : null;
  const icp = editId ? state.icps.find((item) => item.id === editId) : null;
  const list = state.icps.length
    ? `<div class="lf-setup-list">${state.icps.map(icpItem).join("")}</div>`
    : emptyState("No ICPs yet", "Define the categories, locations, and buying signals that make a business a good fit.");
  return `
    <section class="lf-card" id="icps-section">
      ${sectionHead("target", "Ideal customer profiles", "The filter that keeps discovery and scoring focused.", "icp", "New ICP")}
      <div class="lf-card-body">
        ${editing ? icpForm(icp) : ""}
        ${list}
      </div>
    </section>`;
}

function campaignStatusBadge(status) {
  return badge(titleCase(status), STATUS_TONES[status] || "");
}

function campaignItem(campaign) {
  return `
    <article class="lf-setup-item">
      <div class="lf-setup-item-main">
        <div class="lf-setup-item-title">
          ${icon("send", 15)}
          <span>${esc(campaign.name)}</span>
          ${campaignStatusBadge(campaign.status)}
        </div>
        <div class="lf-setup-item-meta">
          <span>${campaign.icp_name ? `ICP: ${esc(campaign.icp_name)}` : "No ICP selected"}</span>
          <span>Target ${formatNumber(campaign.target_count || 0)}</span>
          <span>Created ${esc(formatDate(campaign.created_at))}</span>
        </div>
        ${campaign.providers?.length ? chips(campaign.providers.map((provider) => (
          (PROVIDERS.find(([value]) => value === provider) || [provider, provider])[1]
        ))) : `<div class="lf-hint">Uses the global discovery fallback order.</div>`}
      </div>
      <div class="lf-setup-actions">
        <button type="button" class="lf-btn lf-btn--sm" data-action="discover" data-id="${esc(campaign.id)}">
          ${icon("spark", 14)} Discover
        </button>
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-action="edit" data-kind="campaign" data-id="${esc(campaign.id)}">
          ${icon("edit", 14)} Edit
        </button>
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm"
          data-action="delete-campaign" data-id="${esc(campaign.id)}"
          ${campaign.status === "running" ? 'disabled title="Pause or cancel before deleting"' : ""}>
          ${icon("trash", 14)} Delete
        </button>
      </div>
    </article>`;
}

function campaignForm(campaign, state) {
  const isEdit = Boolean(campaign);
  const value = campaign || {};
  const icpOptions = [["", "No ICP — use the default"], ...state.icps.map((icp) => [icp.id, icp.name])];
  return `
    <form class="lf-setup-form" id="campaign-form" data-id="${esc(value.id || "")}">
      <div class="lf-form-head">
        <strong>${isEdit ? "Edit campaign" : "New campaign"}</strong>
        <span class="lf-muted">Discovery runs read this setup before finding accounts.</span>
      </div>
      ${errorBox()}
      <div class="lf-row">
        ${textField({ name: "name", label: "Name", value: value.name || "", placeholder: "e.g. Nairobi logistics — Q1", required: true })}
        ${selectField({ name: "icp_id", label: "Ideal customer profile", value: value.icp_id || "", options: icpOptions, hint: state.icps.length ? "" : "Create an ICP first to narrow the search." })}
      </div>
      <div class="lf-row">
        ${selectField({ name: "status", label: "Status", value: value.status || "draft", options: CAMPAIGN_STATUSES.map((item) => [item, titleCase(item)]) })}
        ${textField({ name: "target_count", label: "Target accounts", value: value.target_count ?? 0, type: "number", min: 0, max: 100000, hint: "A planning target, not a hard limit." })}
      </div>
      <div class="lf-field">
        <span class="lf-label">Discovery providers</span>
        <div class="lf-check-grid">
          ${PROVIDERS.map(([provider, label]) => `
            <label class="lf-check">
              <input type="checkbox" name="providers" value="${esc(provider)}"
                ${checked((value.providers || []).includes(provider))}>
              <span>${esc(label)}</span>
            </label>`).join("")}
        </div>
        <span class="lf-hint">Leave all unchecked to use the global fallback order from Settings.</span>
      </div>
      <div class="lf-actions">
        <button type="submit" class="lf-btn lf-btn--primary">${isEdit ? "Save changes" : "Create campaign"}</button>
        <button type="button" class="lf-btn lf-btn--ghost" data-action="cancel" data-kind="campaign">Cancel</button>
      </div>
    </form>`;
}

function campaignsSection(state) {
  const editing = state.editing?.kind === "campaign";
  const editId = editing ? state.editing.id : null;
  const campaign = editId ? state.campaigns.find((item) => item.id === editId) : null;
  const list = state.campaigns.length
    ? `<div class="lf-setup-list">${state.campaigns.map(campaignItem).join("")}</div>`
    : emptyState("No campaigns yet", "A campaign combines an ICP, a target, and the discovery providers you want to use.");
  return `
    <section class="lf-card" id="campaigns-section">
      ${sectionHead("send", "Campaigns", "The container for a discovery run and its target list.", "campaign", "New campaign")}
      <div class="lf-card-body">
        ${editing ? campaignForm(campaign, state) : ""}
        ${list}
      </div>
    </section>`;
}

function scoreTone(score) {
  if (score >= 70) return "success";
  if (score >= 45) return "accent";
  if (score > 0) return "warning";
  return "";
}

function accountItem(account) {
  const reasons = (account.reasons || []).slice(0, 2);
  return `
    <article class="lf-setup-item lf-score-item">
      <div class="lf-setup-item-main">
        <div class="lf-setup-item-title">
          ${icon("database", 15)}
          <span>${esc(account.name)}</span>
          ${badge(`Score ${formatNumber(account.lead_score)}`, scoreTone(account.lead_score))}
          ${account.stage === "qualified" ? badge("Qualified", "success") : badge(titleCase(account.stage))}
        </div>
        <div class="lf-setup-item-meta">
          ${account.domain ? `<span>${esc(account.domain)}</span>` : ""}
          ${account.category ? `<span>${esc(account.category)}</span>` : ""}
          ${account.location ? `<span>${esc(account.location)}</span>` : ""}
          <span>${formatNumber(account.job_count || 0)} job evidence</span>
          <span>${formatNumber(account.signal_count || 0)} signals</span>
        </div>
        ${reasons.length ? `<ul class="lf-score-reasons">${reasons.map((reason) => (
          `<li>${esc(reason)}</li>`
        )).join("")}</ul>` : `<div class="lf-hint">Not scored yet. Run scoring to see fit and intent reasons.</div>`}
      </div>
      <div class="lf-score-number" aria-label="Lead score ${esc(account.lead_score)}">
        <strong>${formatNumber(account.lead_score)}</strong>
        <span>/ 100</span>
      </div>
    </article>`;
}

function scoringSection(state) {
  const qualified = state.accounts.filter((item) => item.stage === "qualified").length;
  const list = state.accounts.length
    ? `<div class="lf-setup-list">${state.accounts.slice(0, 20).map(accountItem).join("")}</div>`
    : emptyState("No accounts yet", "Run discovery or import a CSV, then score the workspace to see fit and intent reasons.");
  return `
    <section class="lf-card" id="scoring-section">
      <div class="lf-card-head">
        <div>
          <div class="lf-card-title">${icon("spark", 16)} Leads and scoring</div>
          <div class="lf-card-desc">Fit and intent are deterministic; the score uses 60% fit and 40% intent by default.</div>
        </div>
        <div class="lf-actions">
          ${state.accounts.length ? badge(`${formatNumber(qualified)} / ${formatNumber(state.accountTotal)} qualified`, "success") : ""}
          <button type="button" class="lf-btn lf-btn--sm" data-action="score-all"
            ${state.accounts.length ? "" : "disabled"}>
            ${icon("refresh", 14)} Rescore workspace
          </button>
        </div>
      </div>
      <div class="lf-card-body">
        ${list}
        ${state.accountTotal > state.accounts.length ? `<div class="lf-hint lf-setup-more">Showing ${formatNumber(state.accounts.length)} of ${formatNumber(state.accountTotal)} accounts. The full lead workspace arrives in Step 6.</div>` : ""}
      </div>
    </section>`;
}

function importSection(state) {
  const campaignOptions = [
    ["", "No campaign — save to the workspace only"],
    ...state.campaigns.map((campaign) => [campaign.id, campaign.name]),
  ];
  return `
    <section class="lf-card" id="import-section">
      <div class="lf-card-head">
        <div>
          <div class="lf-card-title">${icon("database", 16)} Import businesses</div>
          <div class="lf-card-desc">Manual CSV is always available, even when no discovery provider is configured.</div>
        </div>
        <span class="lf-badge">Fallback</span>
      </div>
      <div class="lf-card-body">
        <form class="lf-setup-form" id="import-form">
          <div class="lf-form-head">
            <strong>Import a CSV</strong>
            <span class="lf-muted">Use a name/company column; website, category, location, and description are optional.</span>
          </div>
          ${errorBox()}
          <div class="lf-row">
            <label class="lf-field">
              <span class="lf-label">CSV file</span>
              <input class="lf-input" type="file" id="import-file" accept=".csv,text/csv">
              <span class="lf-hint">The file is read locally and posted to the local server.</span>
            </label>
            ${selectField({ name: "campaign_id", label: "Attach to campaign", value: "", options: campaignOptions })}
          </div>
          <textarea class="lf-textarea" name="csv" rows="6" required
            placeholder="name,website,category,location,description&#10;Acme Logistics,acme.co.ke,logistics,Nairobi,Public listing"></textarea>
          <div class="lf-actions">
            <button type="submit" class="lf-btn lf-btn--primary">${icon("up", 14)} Import rows</button>
            <span class="lf-hint">Up to 2,000 rows. Existing accounts are enriched rather than duplicated.</span>
          </div>
        </form>
      </div>
    </section>`;
}

function markup(state) {
  return `
    ${stats(state)}
    <div class="lf-setup-stack">
      ${productsSection(state)}
      ${icpsSection(state)}
      ${campaignsSection(state)}
      ${importSection(state)}
      ${scoringSection(state)}
    </div>`;
}

function loadingMarkup() {
  return `
    <div class="lf-loading" aria-label="Loading workspace setup" aria-busy="true">
      <div class="lf-skeleton"></div>
      <div class="lf-skeleton"></div>
      <div class="lf-skeleton"></div>
    </div>`;
}

function errorMarkup(error) {
  return `
    <div class="lf-error-box" role="alert">
      <div class="lf-error-title">Workspace setup could not load</div>
      <p>${esc(error?.message || "The local server did not respond.")}</p>
      <button type="button" class="lf-btn lf-btn--primary" id="setup-retry">Retry</button>
    </div>`;
}

async function fetchState() {
  const [products, icps, campaigns, accounts, workspaces] = await Promise.all([
    api("/api/products"),
    api("/api/icps"),
    api("/api/campaigns"),
    api("/api/accounts?limit=50"),
    api("/api/workspaces").catch(() => null),
  ]);
  const workspace = workspaces?.workspaces?.find(
    (item) => item.id === workspaces.current_workspace_id,
  ) || workspaces?.workspaces?.[0] || null;
  return {
    products: products.products || [],
    icps: icps.icps || [],
    campaigns: campaigns.campaigns || [],
    accounts: accounts.accounts || [],
    accountTotal: Number(accounts.total || 0),
    workspace,
    editing: null,
  };
}

function payloadFor(form) {
  const data = new FormData(form);
  if (form.id === "product-form") {
    return {
      name: data.get("name"),
      type: data.get("type"),
      description: data.get("description"),
      features: data.get("features"),
      pricing: data.get("pricing"),
      active: data.get("active") === "on",
    };
  }
  if (form.id === "icp-form") {
    return {
      name: data.get("name"),
      qualification_threshold: Number(data.get("qualification_threshold") || 45),
      categories: data.get("categories"),
      locations: data.get("locations"),
      signals: data.get("signals"),
      disqualifiers: data.get("disqualifiers"),
      is_default: data.get("is_default") === "on",
    };
  }
  return {
    name: data.get("name"),
    icp_id: data.get("icp_id") || "",
    status: data.get("status"),
    target_count: Number(data.get("target_count") || 0),
    providers: data.getAll("providers"),
  };
}

const ENDPOINTS = {
  "product-form": "/api/products",
  "icp-form": "/api/icps",
  "campaign-form": "/api/campaigns",
};

const KIND_BY_FORM = {
  "product-form": "product",
  "icp-form": "icp",
  "campaign-form": "campaign",
};

async function refresh(root, state) {
  const next = await fetchState();
  Object.assign(state, next);
  root.innerHTML = markup(state);
}

async function discoverCampaign(root, state, button) {
  const id = button.dataset.id;
  const campaign = state.campaigns.find((item) => item.id === id);
  if (!campaign) return;
  const confirmed = await showConfirm(
    `Run discovery for "${campaign.name}"? Configured providers may make external requests.`,
    { title: "Run campaign discovery", okLabel: "Run discovery" },
  );
  if (!confirmed) return;

  setBusy(button, true, "Discovering.");
  try {
    const result = await api(`/api/campaigns/${encodeURIComponent(id)}/discover`, {
      method: "POST",
      body: { limit: 10 },
      timeout: 60000,
    });
    const total = Number(result.created || 0) + Number(result.existing || 0);
    if (total > 0) {
      toast(
        `${formatNumber(result.created || 0)} new, ${formatNumber(result.existing || 0)} existing via ${result.provider || "discovery"}.`,
        "success",
        7000,
      );
    } else {
      const first = result.errors?.[0]?.message || "No usable businesses were returned.";
      toast(`No businesses found. ${first}`, "warning", 9000);
    }
    await refresh(root, state);
  } catch (error) {
    setBusy(button, false);
    toast(error.message || "Discovery failed.", "danger");
  }
}

async function importCsv(root, state, form) {
  const button = form.querySelector('button[type="submit"]');
  const csv = form.querySelector('textarea[name="csv"]')?.value || "";
  if (!csv.trim()) {
    showFormError(form, "Choose a CSV file or paste rows first.");
    return;
  }
  const campaignId = form.querySelector('select[name="campaign_id"]')?.value || "";
  setBusy(button, true, "Importing.");
  try {
    const result = await api("/api/import/csv", {
      method: "POST",
      body: { csv, campaign_id: campaignId },
      timeout: 60000,
    });
    const errors = Array.isArray(result.errors) ? result.errors.length : 0;
    toast(
      `${formatNumber(result.created || 0)} created, ${formatNumber(result.existing || 0)} existing${errors ? `, ${formatNumber(errors)} skipped` : ""}.`,
      errors ? "warning" : "success",
      8000,
    );
    await refresh(root, state);
  } catch (error) {
    setBusy(button, false);
    showFormError(form, error.message || "CSV import failed.");
  }
}

async function deleteItem(root, state, button) {
  const { action, id } = button.dataset;
  const messages = {
    "archive-product": "Archive this product? It stays in history but will not be used for new discovery.",
    "delete-icp": "Delete this ICP? Campaigns using it will lose the ICP link.",
    "delete-campaign": "Delete this campaign? Its account links will be removed.",
  };
  if (!messages[action]) return;
  const confirmed = await showConfirm(messages[action], {
    title: action === "archive-product" ? "Archive product" : "Delete item",
    okLabel: action === "archive-product" ? "Archive" : "Delete",
    kind: action === "archive-product" ? "warning" : "danger",
  });
  if (!confirmed) return;

  const endpoints = {
    "archive-product": `/api/products/${encodeURIComponent(id)}`,
    "delete-icp": `/api/icps/${encodeURIComponent(id)}`,
    "delete-campaign": `/api/campaigns/${encodeURIComponent(id)}`,
  };
  setBusy(button, true, "Working.");
  try {
    await api(endpoints[action], { method: "DELETE" });
    await refresh(root, state);
    toast(
      action === "archive-product" ? "Product archived." : "Item deleted.",
      "success",
    );
  } catch (error) {
    setBusy(button, false);
    toast(error.message || "Could not complete that action.", "danger");
  }
}

function bind(root, state) {
  root.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-action]");
    if (!button || !root.contains(button)) return;
    const { action, kind, id } = button.dataset;

    if (action === "add") {
      state.editing = { kind, id: null };
      root.innerHTML = markup(state);
      qs(`#${kind}-form`, root)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      return;
    }
    if (action === "edit") {
      state.editing = { kind, id };
      root.innerHTML = markup(state);
      qs(`#${kind}-form`, root)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
      return;
    }
    if (action === "cancel") {
      state.editing = null;
      root.innerHTML = markup(state);
      return;
    }
    if (action === "discover") {
      await discoverCampaign(root, state, button);
      return;
    }
    if (action === "score-all") {
      setBusy(button, true, "Scoring.");
      try {
        const result = await api("/api/accounts/score", {
          method: "POST",
          body: {},
          timeout: 60000,
        });
        await refresh(root, state);
        toast(
          `${formatNumber(result.scored || 0)} scored; ${formatNumber(result.qualified || 0)} qualified.`,
          "success",
        );
      } catch (error) {
        setBusy(button, false);
        toast(error.message || "Scoring failed.", "danger");
      }
      return;
    }
    if (action.startsWith("archive-") || action.startsWith("delete-")) {
      await deleteItem(root, state, button);
    }
  });

  root.addEventListener("submit", async (event) => {
    const form = event.target.closest("form");
    if (!form) return;
    if (form.id === "import-form") {
      event.preventDefault();
      await importCsv(root, state, form);
      return;
    }
    if (!ENDPOINTS[form.id]) return;
    event.preventDefault();

    const button = form.querySelector('button[type="submit"]');
    setBusy(button, true, "Saving.");
    try {
      const editing = state.editing;
      const kind = KIND_BY_FORM[form.id];
      const base = ENDPOINTS[form.id];
      const isEdit = Boolean(editing && editing.kind === kind && editing.id);
      const path = isEdit ? `${base}/${encodeURIComponent(editing.id)}` : base;
      await api(path, {
        method: isEdit ? "PUT" : "POST",
        body: payloadFor(form),
      });
      state.editing = null;
      await refresh(root, state);
      toast(isEdit ? "Changes saved." : "Created.", "success");
    } catch (error) {
      setBusy(button, false);
      showFormError(form, error.message);
    }
  });

  root.addEventListener("change", async (event) => {
    if (event.target.id !== "import-file") return;
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      const textarea = qs('#import-form textarea[name="csv"]', root);
      if (textarea) textarea.value = text;
      toast(`Loaded ${file.name}.`, "success", 3000);
    } catch (error) {
      toast(error.message || "Could not read that file.", "danger");
    }
  });
}

export async function renderSetup(root) {
  if (!root) return;
  root.innerHTML = loadingMarkup();
  let state;
  try {
    state = await fetchState();
  } catch (error) {
    root.innerHTML = errorMarkup(error);
    qs("#setup-retry", root)?.addEventListener("click", () => renderSetup(root));
    return;
  }

  const workspaceName = qs("#lf-workspace-name");
  if (workspaceName && state.workspace) {
    workspaceName.textContent = state.workspace.name;
  }

  root.innerHTML = markup(state);
  bind(root, state);
}
